import base64
import hashlib
import json
import os
import secrets
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

import httpx
from mcp import types
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.transport_security import TransportSecuritySettings
from starlette.testclient import TestClient

from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP
from phnix_nacos_mcp.auth import (
    AuthUser,
    BaseAuthProvider,
    CustomPasswordAuth,
    DingTalkAuth,
    LoginContext,
    OAuthAuthConfig,
    TokenAuthConfig,
    get_current_user,
    get_upstream_token,
)


class StubTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return None


async def noop_password_auth(u: str, p: str) -> AuthUser | None:
    return None


def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def make_dingtalk_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1.0/oauth2/userAccessToken":
            body = json.loads(request.content.decode())
            assert body["clientId"] == "ding-app-key"
            assert body["clientSecret"] == "ding-app-secret"
            assert body["grantType"] == "authorization_code"
            if body["code"] != "good-ding-code":
                return httpx.Response(400, json={"errorCode": "invalid_grant", "message": "bad code"})
            return httpx.Response(
                200,
                json={
                    "accessToken": "dt-upstream-access",
                    "refreshToken": "dt-upstream-refresh",
                    "expireIn": 7200,
                },
            )
        if path == "/v1.0/contact/users/me":
            assert request.headers.get("x-acs-dingtalk-access-token") == "dt-upstream-access"
            return httpx.Response(200, json={"unionId": "union-1001", "openId": "open-1", "nick": "张三"})
        raise AssertionError(f"unexpected request: {request.url}")

    return httpx.MockTransport(handler)


def build_server(auth_config, transport_security=None) -> PhnixNacosMCP:
    mcp = PhnixNacosMCP(
        name="test-auth-mcp",
        version="1.0.0",
        nacos_settings=NacosConfig(),
        host="127.0.0.1",
        port=18001,
        auth_config=auth_config,
        transport_security=transport_security
        or TransportSecuritySettings(enable_dns_rebinding_protection=False),
        json_response=True,
        stateless_http=True,
    )

    @mcp.tool(description="返回当前登录用户与上游凭证状态")
    def whoami() -> dict:
        user = get_current_user()
        return {
            "user_id": user.user_id,
            "display_name": user.display_name,
            "has_upstream": bool(get_upstream_token()),
        }

    return mcp


def open_client(mcp: PhnixNacosMCP) -> TestClient:
    return TestClient(mcp.streamable_http_app(), base_url="http://localhost:18001")


def register_client(
    client: TestClient,
    redirect_uri: str = "http://client.local/callback",
    auth_method: str = "none",
) -> dict:
    resp = client.post(
        "/register",
        json={
            "redirect_uris": [redirect_uri],
            "token_endpoint_auth_method": auth_method,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def start_authorize(
    client: TestClient,
    client_id: str,
    redirect_uri: str = "http://client.local/callback",
    challenge: str | None = None,
) -> str:
    verifier, challenge_value = make_pkce()
    challenge = challenge or challenge_value
    resp = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "client-state-1",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.text
    return resp.headers["location"], verifier  # type: ignore[return-value]


def exchange_code(
    client: TestClient,
    client_id: str,
    code: str,
    verifier: str,
    redirect_uri: str = "http://client.local/callback",
):
    return client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )


def extract_meta_redirect(html_text: str) -> str:
    from html.parser import HTMLParser

    class _MetaParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.url: str | None = None

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attrs_dict = dict(attrs)
            if tag == "meta" and (attrs_dict.get("http-equiv") or "").lower() == "refresh" and self.url is None:
                content = attrs_dict.get("content") or ""
                if "url=" in content:
                    self.url = content.split("url=", 1)[1].strip("'\"")

    parser = _MetaParser()
    parser.feed(html_text)
    assert parser.url, f"meta refresh redirect not found: {html_text[:200]}"
    return parser.url


def mcp_request(client: TestClient, token: str, method: str, params: dict | None = None, req_id: int = 1):
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    body = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers=headers)


def call_whoami(client: TestClient, token: str) -> dict:
    init_resp = mcp_request(
        client,
        token,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test-client", "version": "1.0"},
        },
        req_id=1,
    )
    assert init_resp.status_code == 200, init_resp.text
    call_resp = mcp_request(
        client,
        token,
        "tools/call",
        {"name": "whoami", "arguments": {}},
        req_id=2,
    )
    assert call_resp.status_code == 200, call_resp.text
    payload = call_resp.json()["result"]
    if "structuredContent" in payload:
        return payload["structuredContent"]
    return json.loads(payload["content"][0]["text"])


class DingTalkOAuthTests(unittest.TestCase):
    def make_server(self):
        dingtalk = DingTalkAuth(
            client_id="ding-app-key",
            client_secret="ding-app-secret",
            http_client=httpx.AsyncClient(transport=make_dingtalk_transport()),
        )
        return build_server(
            OAuthAuthConfig(
                providers=[dingtalk],
                issuer_url="http://localhost:18001",
                resource_server_url="http://localhost:18001/mcp",
            )
        )

    def test_discovery_and_unauthorized_metadata(self):
        mcp = self.make_server()
        with open_client(mcp) as client:
            meta = client.get("/.well-known/oauth-authorization-server")
            self.assertEqual(meta.status_code, 200)
            body = meta.json()
            self.assertEqual(body["issuer"], "http://localhost:18001")
            self.assertEqual(body["authorization_endpoint"], "http://localhost:18001/authorize")
            self.assertEqual(body["token_endpoint"], "http://localhost:18001/token")
            self.assertEqual(body["registration_endpoint"], "http://localhost:18001/register")
            self.assertIn("none", body["token_endpoint_auth_methods_supported"])
            self.assertIn("S256", body["code_challenge_methods_supported"])

            prm = client.get("/.well-known/oauth-protected-resource/mcp")
            self.assertEqual(prm.status_code, 200)
            self.assertEqual(prm.json()["resource"], "http://localhost:18001/mcp")
            self.assertEqual(prm.json()["authorization_servers"], ["http://localhost:18001"])
            self.assertEqual(prm.json()["scopes_supported"], ["mcp:tools"])

            unauth = mcp_request(client, "bad-token", "tools/list")
            self.assertEqual(unauth.status_code, 401)
            self.assertIn("resource_metadata=", unauth.headers.get("www-authenticate", ""))

            no_token = client.get("/mcp")
            self.assertEqual(no_token.status_code, 401)

    def test_full_dingtalk_flow_pkce_refresh_revoke(self):
        mcp = self.make_server()
        with open_client(mcp) as client:
            reg = register_client(client)
            client_id = reg["client_id"]
            self.assertIsNone(reg.get("client_secret"))

            internal_url, verifier = start_authorize(client, client_id)
            self.assertTrue(internal_url.startswith("http://localhost:18001/oauth/login/"))

            ding_redirect = client.get(internal_url, follow_redirects=False)
            self.assertEqual(ding_redirect.status_code, 302)
            ding_loc = ding_redirect.headers["location"]
            parsed_ding = urlparse(ding_loc)
            self.assertEqual(parsed_ding.hostname, "login.dingtalk.com")
            ding_qs = parse_qs(parsed_ding.query)
            self.assertEqual(ding_qs["client_id"], ["ding-app-key"])
            self.assertEqual(ding_qs["redirect_uri"], ["http://localhost:18001/oauth/callback/dingtalk"])
            self.assertEqual(ding_qs["response_type"], ["code"])
            txn_id = ding_qs["state"][0]

            callback = client.get(
                "/oauth/callback/dingtalk",
                params={"code": "good-ding-code", "state": txn_id},
                follow_redirects=False,
            )
            self.assertEqual(callback.status_code, 200, callback.text)
            self.assertIn("Phnix MCP 授权成功", callback.text)
            self.assertIn("张三", callback.text)
            cb_loc = urlparse(extract_meta_redirect(callback.text))
            self.assertEqual(cb_loc.scheme + "://" + cb_loc.netloc + cb_loc.path, "http://client.local/callback")
            cb_qs = parse_qs(cb_loc.query)
            self.assertEqual(cb_qs["state"], ["client-state-1"])
            mcp_code = cb_qs["code"][0]

            token_resp = exchange_code(client, client_id, mcp_code, verifier)
            self.assertEqual(token_resp.status_code, 200, token_resp.text)
            tokens = token_resp.json()
            self.assertEqual(tokens["token_type"], "Bearer")
            access_token = tokens["access_token"]
            refresh_token = tokens["refresh_token"]
            self.assertTrue(refresh_token)

            replay = exchange_code(client, client_id, mcp_code, verifier)
            self.assertEqual(replay.status_code, 400)
            self.assertEqual(replay.json()["error"], "invalid_grant")

            info = call_whoami(client, access_token)
            self.assertEqual(info, {"user_id": "union-1001", "display_name": "张三", "has_upstream": True})

            refresh_resp = client.post(
                "/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": client_id,
                },
            )
            self.assertEqual(refresh_resp.status_code, 200, refresh_resp.text)
            new_tokens = refresh_resp.json()
            new_access = new_tokens["access_token"]
            new_refresh = new_tokens["refresh_token"]
            self.assertNotEqual(new_access, access_token)
            self.assertNotEqual(new_refresh, refresh_token)

            self.assertEqual(mcp_request(client, access_token, "tools/list").status_code, 401)
            old_refresh_resp = client.post(
                "/token",
                data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id},
            )
            self.assertEqual(old_refresh_resp.status_code, 400)

            self.assertEqual(call_whoami(client, new_access)["user_id"], "union-1001")

            revoke_resp = client.post(
                "/revoke",
                data={"token": new_access, "client_id": client_id, "client_secret": ""},
            )
            self.assertEqual(revoke_resp.status_code, 200)
            self.assertEqual(mcp_request(client, new_access, "tools/list").status_code, 401)
            self.assertEqual(
                client.post(
                    "/token",
                    data={"grant_type": "refresh_token", "refresh_token": new_refresh, "client_id": client_id},
                ).status_code,
                400,
            )

    def test_default_callback_url_ignores_unset_env(self):
        env = {k: v for k, v in os.environ.items() if k != "DINGTALK_CALLBACK_URL"}
        with mock.patch.dict(os.environ, env, clear=True):
            dingtalk = DingTalkAuth(client_id="ding-app-key", client_secret="ding-app-secret")
            self.assertIsNone(dingtalk.callback_url)

    def test_custom_callback_url_param(self):
        custom_cb = "http://localhost:18001/auth/dt/cb"
        dingtalk = DingTalkAuth(
            client_id="ding-app-key",
            client_secret="ding-app-secret",
            http_client=httpx.AsyncClient(transport=make_dingtalk_transport()),
            callback_url=custom_cb,
        )
        mcp = build_server(
            OAuthAuthConfig(
                providers=[dingtalk],
                issuer_url="http://localhost:18001",
                resource_server_url="http://localhost:18001/mcp",
            )
        )
        with open_client(mcp) as client:
            client_id = register_client(client)["client_id"]
            internal_url, verifier = start_authorize(client, client_id)
            ding_loc = client.get(internal_url, follow_redirects=False).headers["location"]
            ding_qs = parse_qs(urlparse(ding_loc).query)
            self.assertEqual(ding_qs["redirect_uri"], [custom_cb])
            txn_id = ding_qs["state"][0]

            missing = client.get("/oauth/callback/dingtalk", follow_redirects=False)
            self.assertEqual(missing.status_code, 404)

            cb = client.get(custom_cb, params={"code": "good-ding-code", "state": txn_id}, follow_redirects=False)
            self.assertEqual(cb.status_code, 200, cb.text)
            self.assertIn("Phnix MCP 授权成功", cb.text)
            cb_parsed = urlparse(extract_meta_redirect(cb.text))
            self.assertEqual(f"{cb_parsed.scheme}://{cb_parsed.netloc}{cb_parsed.path}", "http://client.local/callback")
            mcp_code = parse_qs(cb_parsed.query)["code"][0]
            token_resp = exchange_code(client, client_id, mcp_code, verifier)
            self.assertEqual(token_resp.status_code, 200, token_resp.text)
            info = call_whoami(client, token_resp.json()["access_token"])
            self.assertEqual(info["user_id"], "union-1001")

    def test_callback_url_env_and_priority(self):
        with mock.patch.dict(os.environ, {"DINGTALK_CALLBACK_URL": "http://localhost:18001/env/dt-cb"}):
            from_env = DingTalkAuth(client_id="ding-app-key", client_secret="ding-app-secret")
            self.assertEqual(from_env.callback_url, "http://localhost:18001/env/dt-cb")

            override = DingTalkAuth(
                client_id="ding-app-key",
                client_secret="ding-app-secret",
                callback_url="http://localhost:18001/arg/dt-cb",
            )
            self.assertEqual(override.callback_url, "http://localhost:18001/arg/dt-cb")

            blank_arg = DingTalkAuth(
                client_id="ding-app-key",
                client_secret="ding-app-secret",
                callback_url="   ",
            )
            self.assertEqual(blank_arg.callback_url, "http://localhost:18001/env/dt-cb")

    def test_callback_url_validation(self):
        for bad in (
            "http://mcp.example.com/oauth/cb",
            "not-a-url",
            "http://localhost:18001/oauth/cb?foo=bar",
            "http://localhost:18001/oauth/cb#frag",
        ):
            with self.subTest(callback_url=bad), self.assertRaises(ValueError):
                DingTalkAuth(
                    client_id="ding-app-key",
                    client_secret="ding-app-secret",
                    callback_url=bad,
                )

    def test_wrong_pkce_rejected(self):
        mcp = self.make_server()
        with open_client(mcp) as client:
            client_id = register_client(client)["client_id"]
            internal_url, _ = start_authorize(client, client_id)
            ding_loc = client.get(internal_url, follow_redirects=False).headers["location"]
            txn_id = parse_qs(urlparse(ding_loc).query)["state"][0]
            cb = client.get(
                "/oauth/callback/dingtalk",
                params={"code": "good-ding-code", "state": txn_id},
                follow_redirects=False,
            )
            mcp_code = parse_qs(urlparse(extract_meta_redirect(cb.text)).query)["code"][0]
            bad = exchange_code(client, client_id, mcp_code, "wrong-verifier-value-012345678901234567890123456")
            self.assertEqual(bad.status_code, 400)
            self.assertEqual(bad.json()["error"], "invalid_grant")

    def test_dingtalk_error_and_forged_state(self):
        mcp = self.make_server()
        with open_client(mcp) as client:
            forged = client.get(
                "/oauth/callback/dingtalk",
                params={"code": "good-ding-code", "state": "forged-state"},
            )
            self.assertEqual(forged.status_code, 400)

            denied = client.get(
                "/oauth/callback/dingtalk",
                params={"error": "access_denied"},
            )
            self.assertEqual(denied.status_code, 400)

            bad_code_url, _ = start_authorize(client, register_client(client)["client_id"])
            ding_loc = client.get(bad_code_url, follow_redirects=False).headers["location"]
            txn_id = parse_qs(urlparse(ding_loc).query)["state"][0]
            bad_cb = client.get(
                "/oauth/callback/dingtalk",
                params={"code": "bad-code", "state": txn_id},
            )
            self.assertEqual(bad_cb.status_code, 400)

    def test_qoder_oauth_flow_simulation(self):
        import re

        mcp = self.make_server()
        redirect_uri = "http://127.0.0.1:54321/oauth/callback"
        with open_client(mcp) as client:
            head = client.head("/mcp")
            self.assertEqual(head.status_code, 401)
            www_auth = head.headers.get("www-authenticate", "")
            match = re.search(r'resource_metadata=(?:"([^"]+)"|([^\s,]+))', www_auth)
            assert match is not None, www_auth
            prm_url = match.group(1) or match.group(2)

            prm = client.get(prm_url)
            self.assertEqual(prm.status_code, 200)
            prm_body = prm.json()
            self.assertEqual(prm_body["resource"], "http://localhost:18001/mcp")

            def discover_as_strict(issuer: str) -> dict:
                # Mirrors Qoder MCP SDK qJe: candidate issuer must equal metadata.issuer verbatim.
                path = urlparse(issuer).path
                if path in ("", "/"):
                    candidates = [
                        f"{urlparse(issuer).scheme}://{urlparse(issuer).netloc}/.well-known/oauth-authorization-server"
                    ]
                else:
                    trimmed = path.rstrip("/")
                    origin = f"{urlparse(issuer).scheme}://{urlparse(issuer).netloc}"
                    candidates = [
                        f"{origin}/.well-known/oauth-authorization-server{trimmed}",
                        f"{origin}/.well-known/openid-configuration{trimmed}",
                        f"{origin}{trimmed}/.well-known/openid-configuration",
                    ]
                for url in candidates:
                    resp = client.get(url)
                    if resp.status_code != 200:
                        continue
                    meta = resp.json()
                    self.assertTrue(
                        meta["issuer"] == issuer or (issuer.endswith("/") and meta["issuer"] == issuer[:-1]),
                        f"IssuerMismatchError: expected {issuer}, received {meta['issuer']}",
                    )
                    return meta
                raise AssertionError(f"AS metadata not found for {issuer}")

            auth_servers = prm_body["authorization_servers"]
            self.assertEqual(auth_servers, ["http://localhost:18001"])
            as_meta = discover_as_strict(auth_servers[0])
            self.assertEqual(as_meta["scopes_supported"], ["mcp:tools"])

            # Qoder FD loses registrationUrl when merging WWW-Authenticate discovery, so it re-discovers
            # from origin derived via new URL(e.issuer).origin.
            origin_issuer = "http://localhost:18001"
            reg_meta = discover_as_strict(origin_issuer)

            dcr_resp = client.post(
                reg_meta["registration_endpoint"],
                json={
                    "client_name": "Qoder (demo)",
                    "redirect_uris": [redirect_uri],
                    "grant_types": ["authorization_code", "refresh_token"],
                    "response_types": ["code"],
                    "token_endpoint_auth_method": "none",
                    "scope": "mcp:tools",
                },
            )
            self.assertEqual(dcr_resp.status_code, 201, dcr_resp.text)
            client_info = dcr_resp.json()
            self.assertFalse(client_info.get("client_secret"))
            client_id = client_info["client_id"]

            verifier, challenge = make_pkce()
            state = "qoder-16byte-base64url-state"
            # Mirrors oQi: append params onto authorization_endpoint and append resource.
            auth_url = (
                f"{as_meta['authorization_endpoint']}?response_type=code"
                f"&client_id={client_id}&redirect_uri={redirect_uri}"
                f"&state={state}&code_challenge={challenge}&code_challenge_method=S256"
                f"&scope=mcp%3Atools&resource=http%3A%2F%2Flocalhost%3A18001%2Fmcp"
            )
            # Mirrors app.asar tTt validation on authUrl.
            parsed_auth = urlparse(auth_url)
            self.assertIn(parsed_auth.scheme, ("http", "https"))
            state_values = parse_qs(parsed_auth.query).get("state", [])
            self.assertEqual(len(state_values), 1)
            self.assertTrue(state_values[0])

            r1 = client.get(auth_url, follow_redirects=False)
            self.assertEqual(r1.status_code, 302, r1.text)
            r2 = client.get(r1.headers["location"], follow_redirects=False)
            self.assertEqual(r2.status_code, 302)
            ding_url = r2.headers["location"]
            self.assertEqual(urlparse(ding_url).hostname, "login.dingtalk.com")
            txn_id = parse_qs(urlparse(ding_url).query)["state"][0]

            r3 = client.get(
                "/oauth/callback/dingtalk",
                params={"code": "good-ding-code", "state": txn_id},
                follow_redirects=False,
            )
            self.assertEqual(r3.status_code, 200, r3.text)
            self.assertIn("Phnix MCP 授权成功", r3.text)
            cb_url = extract_meta_redirect(r3.text)
            cb_parsed = urlparse(cb_url)
            self.assertEqual(f"{cb_parsed.scheme}://{cb_parsed.netloc}{cb_parsed.path}", redirect_uri)
            cb_qs = parse_qs(cb_parsed.query)
            # Mirrors Myc(callbackUrl, expected_state)
            self.assertEqual(cb_qs["state"], [state])

            # Mirrors cQi token exchange (form-urlencoded, resource param, no client_secret for public client)
            token_resp = client.post(
                as_meta["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": cb_qs["code"][0],
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                    "client_id": client_id,
                    "resource": "http://localhost:18001/mcp",
                },
                headers={"Accept": "application/json, application/x-www-form-urlencoded"},
            )
            self.assertEqual(token_resp.status_code, 200, token_resp.text)
            tokens = token_resp.json()
            self.assertEqual(tokens["token_type"], "Bearer")
            self.assertTrue(tokens["access_token"])
            self.assertTrue(tokens["refresh_token"])
            self.assertEqual(call_whoami(client, tokens["access_token"])["user_id"], "union-1001")

            # Empty scope string in DCR must fall back to default scopes instead of failing validate_scope.
            empty_scope_reg = client.post(
                "/register",
                json={
                    "redirect_uris": [redirect_uri],
                    "grant_types": ["authorization_code", "refresh_token"],
                    "response_types": ["code"],
                    "token_endpoint_auth_method": "none",
                    "scope": "",
                },
            )
            self.assertEqual(empty_scope_reg.status_code, 201, empty_scope_reg.text)
            es_client_id = empty_scope_reg.json()["client_id"]
            es_login, _ = start_authorize(client, es_client_id, redirect_uri=redirect_uri)
            self.assertTrue(es_login.startswith("http://localhost:18001/oauth/login/"), es_login)


class CustomAndTokenAuthTests(unittest.TestCase):
    def test_custom_password_login_flow(self):
        async def check_password(username: str, password: str) -> AuthUser | None:
            if username == "alice" and password == "secret-123":
                return AuthUser(user_id="u-alice", username="alice", display_name="Alice")
            return None

        mcp = build_server(
            OAuthAuthConfig(
                providers=[CustomPasswordAuth(check_password, title="CRM 登录")],
                issuer_url="http://localhost:18001",
            )
        )
        with open_client(mcp) as client:
            client_id = register_client(client, redirect_uri="https://client.example.com/cb")["client_id"]
            login_url, verifier = start_authorize(
                client, client_id, redirect_uri="https://client.example.com/cb"
            )
            form_resp = client.get(login_url)
            self.assertEqual(form_resp.status_code, 200)
            self.assertIn("CRM 登录", form_resp.text)

            txn_id = login_url.rstrip("/").split("/")[-1]
            bad = client.post(
                f"/oauth/custom/custom/submit?txn={txn_id}",
                data={"username": "alice", "password": "wrong"},
            )
            self.assertEqual(bad.status_code, 401)
            self.assertIn("用户名或密码错误", bad.text)

            ok = client.post(
                f"/oauth/custom/custom/submit?txn={txn_id}",
                data={"username": "alice", "password": "secret-123"},
                follow_redirects=False,
            )
            self.assertEqual(ok.status_code, 200)
            self.assertIn("Phnix MCP 授权成功", ok.text)
            mcp_code = parse_qs(urlparse(extract_meta_redirect(ok.text)).query)["code"][0]
            tokens = exchange_code(
                client, client_id, mcp_code, verifier, redirect_uri="https://client.example.com/cb"
            ).json()
            info = call_whoami(client, tokens["access_token"])
            self.assertEqual(info["user_id"], "u-alice")
            self.assertFalse(info["has_upstream"])

    def test_multiple_providers_show_picker(self):
        async def noop_auth(u: str, p: str) -> AuthUser | None:
            return AuthUser(user_id=u, username=u)

        dingtalk = DingTalkAuth(client_id="k", client_secret="s")
        custom = CustomPasswordAuth(noop_auth, name="crm", title="CRM 登录")
        mcp = build_server(
            OAuthAuthConfig(
                providers=[dingtalk, custom],
                issuer_url="http://localhost:18001",
            )
        )
        with open_client(mcp) as client:
            client_id = register_client(client)["client_id"]
            login_url, _ = start_authorize(client, client_id)
            picker = client.get(login_url)
            self.assertEqual(picker.status_code, 200)
            self.assertIn("钉钉登录", picker.text)
            self.assertIn("CRM 登录", picker.text)

            picked = client.get(login_url, params={"provider": "dingtalk"}, follow_redirects=False)
            self.assertEqual(picked.status_code, 302)
            self.assertEqual(urlparse(picked.headers["location"]).hostname, "login.dingtalk.com")

            invalid = client.get(login_url, params={"provider": "unknown"})
            self.assertEqual(invalid.status_code, 400)

    def test_custom_subclassed_provider(self):
        from starlette.requests import Request
        from starlette.responses import RedirectResponse, Response

        class DemoOAuth(BaseAuthProvider):
            name = "demo"
            display_name = "演示登录"

            async def start_login(self, ctx: LoginContext) -> Response:
                return RedirectResponse(
                    f"{ctx.callback_url}?demo_code=xyz&state={ctx.txn_id}", status_code=302
                )

            def register_routes(self, mcp, broker) -> None:
                async def cb(request: Request) -> Response:
                    if request.query_params.get("demo_code") != "xyz":
                        return broker.login_error_response("bad demo code")
                    return await broker.complete_login(
                        request.query_params.get("state", ""),
                        AuthUser(user_id="demo-user", username="demo"),
                    )

                mcp.custom_route(
                    f"/oauth/callback/{self.name}", methods=["GET"], name="demo_callback"
                )(cb)

        mcp = build_server(
            OAuthAuthConfig(providers=[DemoOAuth()], issuer_url="http://localhost:18001")
        )
        with open_client(mcp) as client:
            client_id = register_client(client)["client_id"]
            login_url, verifier = start_authorize(client, client_id)
            to_callback = client.get(login_url, follow_redirects=False)
            self.assertEqual(to_callback.status_code, 302)
            self.assertEqual(urlparse(to_callback.headers["location"]).path, "/oauth/callback/demo")
            done = client.get(to_callback.headers["location"], follow_redirects=False)
            self.assertEqual(done.status_code, 200)
            done_url = extract_meta_redirect(done.text)
            self.assertTrue(done_url.startswith("http://client.local/callback?"))
            mcp_code = parse_qs(urlparse(done_url).query)["code"][0]
            tokens = exchange_code(client, client_id, mcp_code, verifier).json()
            self.assertEqual(call_whoami(client, tokens["access_token"])["user_id"], "demo-user")

    def test_token_auth_config_compatible_with_static_tokens(self):
        class StaticVerifier(TokenVerifier):
            async def verify_token(self, token: str) -> AccessToken | None:
                if token == "static-ok-token":
                    return AccessToken(token=token, client_id="dev", scopes=["read"])
                return None

        mcp = build_server(
            TokenAuthConfig(
                token_verifier=StaticVerifier(),
                resource_server_url="http://localhost:18001/mcp",
            )
        )
        with open_client(mcp) as client:
            self.assertEqual(mcp_request(client, "bad", "tools/list").status_code, 401)
            self.assertEqual(mcp_request(client, "static-ok-token", "tools/list").status_code, 200)

    def test_config_validation(self):
        with self.assertRaises(ValueError):
            PhnixNacosMCP(
                name="conflict",
                auth_config=TokenAuthConfig(
                    token_verifier=StubTokenVerifier(),
                    resource_server_url="http://localhost:1/mcp",
                ),
                token_verifier=StubTokenVerifier(),
            )

        with self.assertRaises(ValueError):
            OAuthAuthConfig(providers=[], issuer_url="http://localhost:18001")

        with self.assertRaises(ValueError):
            OAuthAuthConfig(
                providers=[DingTalkAuth(client_id="a", client_secret="b")],
                issuer_url="http://public.example.com",
            )

        with self.assertRaises(ValueError):
            OAuthAuthConfig(
                providers=[
                    CustomPasswordAuth(noop_password_auth, name="dup"),
                    CustomPasswordAuth(noop_password_auth, name="dup"),
                ],
                issuer_url="http://localhost:18001",
            )

    def test_redirect_uri_allowlist_enforced_on_dcr(self):
        dingtalk = DingTalkAuth(client_id="k", client_secret="s")
        mcp = build_server(
            OAuthAuthConfig(
                providers=[dingtalk],
                issuer_url="http://localhost:18001",
                allowed_redirect_uri_prefixes=["https://trusted.example.com/"],
            )
        )
        with open_client(mcp) as client:
            resp = client.post(
                "/register",
                json={
                    "redirect_uris": ["https://evil.example.com/cb"],
                    "token_endpoint_auth_method": "none",
                },
            )
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()["error"], "invalid_redirect_uri")


class TokenStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_session_rotation_and_delete_clean_indexes(self):
        import time

        from phnix_nacos_mcp.auth import InMemoryTokenStore
        from phnix_nacos_mcp.auth.models import AuthSession

        store = InMemoryTokenStore()
        session = AuthSession(
            session_id="s1",
            client_id="c1",
            scopes=["mcp:tools"],
            user=AuthUser(user_id="u1", username="u1"),
            access_token="at-1",
            refresh_token="rt-1",
            access_expires_at=time.time() + 60,
            refresh_expires_at=time.time() + 600,
        )
        await store.save_session(session)

        loaded = await store.get_session_by_access_token("at-1")
        assert loaded is not None
        loaded.scopes.append("mutated-outside")
        again = await store.get_session("s1")
        assert again is not None
        self.assertEqual(again.scopes, ["mcp:tools"])

        session.access_token = "at-2"
        session.refresh_token = "rt-2"
        await store.save_session(session)
        self.assertIsNone(await store.get_session_by_access_token("at-1"))
        self.assertIsNone(await store.get_session_by_refresh_token("rt-1"))
        self.assertIsNotNone(await store.get_session_by_access_token("at-2"))

        await store.delete_session("s1")
        self.assertIsNone(await store.get_session_by_access_token("at-2"))
        self.assertIsNone(await store.get_session_by_refresh_token("rt-2"))


class RealClientEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_mcp_oauth_client_end_to_end(self):
        import asyncio
        import socket

        import uvicorn
        from mcp import ClientSession
        from mcp.client.auth.oauth2 import OAuthClientProvider
        from mcp.client.streamable_http import streamablehttp_client
        from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
        from pydantic import AnyUrl

        class MemoryStorage:
            def __init__(self) -> None:
                self.tokens: OAuthToken | None = None
                self.client_info: OAuthClientInformationFull | None = None

            async def get_tokens(self) -> OAuthToken | None:
                return self.tokens

            async def set_tokens(self, tokens: OAuthToken) -> None:
                self.tokens = tokens

            async def get_client_info(self) -> OAuthClientInformationFull | None:
                return self.client_info

            async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
                self.client_info = client_info

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        base_url = f"http://127.0.0.1:{port}"
        dingtalk = DingTalkAuth(
            client_id="ding-app-key",
            client_secret="ding-app-secret",
            http_client=httpx.AsyncClient(transport=make_dingtalk_transport()),
        )
        mcp = PhnixNacosMCP(
            name="e2e-auth-mcp",
            version="1.0.0",
            nacos_settings=NacosConfig(),
            host="127.0.0.1",
            port=port,
            auth_config=OAuthAuthConfig(
                providers=[dingtalk],
                issuer_url=base_url,
                resource_server_url=f"{base_url}/mcp",
            ),
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
            json_response=True,
            stateless_http=True,
        )

        @mcp.tool(description="返回当前登录用户")
        def e2e_user() -> str:
            return get_current_user().user_id

        server = uvicorn.Server(
            uvicorn.Config(mcp.streamable_http_app(), host="127.0.0.1", port=port, log_level="error")
        )
        serve_task = asyncio.create_task(server.serve())
        try:
            for _ in range(100):
                if server.started:
                    break
                await asyncio.sleep(0.05)
            self.assertTrue(server.started, "uvicorn did not start in time")

            callback_results: list[tuple[str, str | None]] = []

            async def redirect_handler(auth_url: str) -> None:
                async with httpx.AsyncClient(follow_redirects=False, timeout=10.0) as http:
                    r1 = await http.get(auth_url)
                    self.assertEqual(r1.status_code, 302)
                    r2 = await http.get(r1.headers["location"])
                    self.assertEqual(r2.status_code, 302)
                    ding_url = r2.headers["location"]
                    self.assertEqual(urlparse(ding_url).hostname, "login.dingtalk.com")
                    txn_id = parse_qs(urlparse(ding_url).query)["state"][0]
                    r3 = await http.get(
                        f"{base_url}/oauth/callback/dingtalk",
                        params={"code": "good-ding-code", "state": txn_id},
                    )
                    self.assertEqual(r3.status_code, 200)
                    self.assertIn("Phnix MCP 授权成功", r3.text)
                    cb_qs = parse_qs(urlparse(extract_meta_redirect(r3.text)).query)
                    callback_results.append((cb_qs["code"][0], cb_qs["state"][0]))

            async def callback_handler() -> tuple[str, str | None]:
                return callback_results.pop(0)

            oauth = OAuthClientProvider(
                server_url=f"{base_url}/mcp",
                client_metadata=OAuthClientMetadata(
                    redirect_uris=[AnyUrl("http://127.0.0.1/callback")],
                    client_name="phnix-e2e-client",
                    token_endpoint_auth_method="none",
                    grant_types=["authorization_code", "refresh_token"],
                    response_types=["code"],
                    scope="mcp:tools",
                ),
                storage=MemoryStorage(),
                redirect_handler=redirect_handler,
                callback_handler=callback_handler,
            )

            async with (
                streamablehttp_client(f"{base_url}/mcp", auth=oauth) as (read_stream, write_stream, _),
                ClientSession(read_stream, write_stream) as session,
            ):
                await session.initialize()
                tools = await session.list_tools()
                self.assertIn("e2e_user", [t.name for t in tools.tools])
                result = await session.call_tool("e2e_user", {})
                self.assertFalse(result.isError)
                content = result.content[0]
                assert isinstance(content, types.TextContent)
                self.assertEqual(content.text, "union-1001")
        finally:
            server.should_exit = True
            await asyncio.wait_for(serve_task, timeout=10)


if __name__ == "__main__":
    unittest.main()
