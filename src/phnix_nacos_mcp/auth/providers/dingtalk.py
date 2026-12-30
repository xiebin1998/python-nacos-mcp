import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import AnyHttpUrl, ValidationError
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from phnix_nacos_mcp.auth.broker import McpOAuthBroker
from phnix_nacos_mcp.auth.models import AuthUser, LoginContext
from phnix_nacos_mcp.auth.provider import BaseAuthProvider

logger = logging.getLogger(__name__)


class DingTalkAuth(BaseAuthProvider):
    """DingTalk OAuth 2.0 identity provider adapted to MCP OAuth 2.1."""

    name = "dingtalk"
    display_name = "钉钉登录"

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        *,
        scope: str = "openid",
        timeout: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
        callback_url: str | None = None,
        authorize_url: str = "https://login.dingtalk.com/oauth2/auth",
        token_url: str = "https://api.dingtalk.com/v1.0/oauth2/userAccessToken",
        userinfo_url: str = "https://api.dingtalk.com/v1.0/contact/users/me",
    ):
        self.client_id = client_id or os.environ.get("DINGTALK_CLIENT_ID") or os.environ.get("DINGTALK_APP_KEY")
        self.client_secret = (
            client_secret or os.environ.get("DINGTALK_CLIENT_SECRET") or os.environ.get("DINGTALK_APP_SECRET")
        )
        if not self.client_id or not self.client_secret:
            raise ValueError(
                "DingTalkAuth 需要 client_id / client_secret，"
                "或设置环境变量 DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET"
            )
        cb = (callback_url or "").strip() or (os.environ.get("DINGTALK_CALLBACK_URL") or "").strip() or None
        if cb is not None:
            cb = self._validate_callback_url(cb)
        self.callback_url = cb
        self.scope = scope
        self.timeout = timeout
        self._http_client = http_client
        self.authorize_url = authorize_url
        self.token_url = token_url
        self.userinfo_url = userinfo_url

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._http_client is not None:
            yield self._http_client
        else:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                yield client

    async def start_login(self, ctx: LoginContext) -> Response:
        url = str(
            httpx.URL(
                self.authorize_url,
                params={
                    "client_id": self.client_id,
                    "response_type": "code",
                    "redirect_uri": ctx.callback_url,
                    "scope": self.scope,
                    "state": ctx.txn_id,
                    "prompt": "consent",
                },
            )
        )
        return RedirectResponse(url=url, status_code=302)

    @staticmethod
    def _validate_callback_url(url: str) -> str:
        try:
            parsed = AnyHttpUrl(url)
        except ValidationError as exc:
            raise ValueError(f"callback_url 不是合法的 URL: {url!r}") from exc
        is_local = parsed.host in ("localhost", "::1") or (parsed.host or "").startswith("127.0.0.1")
        if parsed.scheme != "https" and not is_local:
            raise ValueError("callback_url 非 localhost 地址必须使用 HTTPS")
        if parsed.query or parsed.fragment:
            raise ValueError("callback_url 不能包含 query 或 fragment 参数")
        return url

    def register_routes(self, mcp: FastMCP, broker: McpOAuthBroker) -> None:
        callback_path = urlparse(broker.callback_url(self.name)).path or "/"
        mcp.custom_route(callback_path, methods=["GET"], name=f"phnix_oauth_{self.name}_callback")(
            self._make_callback_handler(broker)
        )

    def _make_callback_handler(self, broker: McpOAuthBroker):
        async def callback(request: Request) -> Response:
            params = request.query_params
            if params.get("error"):
                error_code = params.get("error", "")
                desc = params.get("error_description") or ""
                return broker.login_error_response(f"钉钉授权失败：{error_code} {desc}".strip())

            code = params.get("code")
            txn_id = params.get("state")
            if not code or not txn_id:
                return broker.login_error_response("钉钉回调缺少 code 或 state 参数")
            if not await broker.has_login_txn(txn_id):
                return broker.login_error_response("登录会话已过期或不存在，请返回客户端重新发起登录")

            try:
                async with self._client() as client:
                    token_resp = await client.post(
                        self.token_url,
                        json={
                            "clientId": self.client_id,
                            "clientSecret": self.client_secret,
                            "code": code,
                            "grantType": "authorization_code",
                        },
                    )
                    token_data = self._parse_json(token_resp)
                    if token_data is None or not token_data.get("accessToken"):
                        logger.warning(
                            "DingTalk token exchange failed: status=%s errorCode=%s message=%s",
                            token_resp.status_code,
                            (token_data or {}).get("errorCode") or (token_data or {}).get("code"),
                            (token_data or {}).get("message"),
                        )
                        return broker.login_error_response("钉钉授权码兑换 Token 失败，请重新登录")

                    access_token = token_data["accessToken"]
                    user_resp = await client.get(
                        self.userinfo_url,
                        headers={"x-acs-dingtalk-access-token": access_token},
                    )
                    user_data = self._parse_json(user_resp)
            except httpx.HTTPError as exc:
                logger.warning("DingTalk OAuth HTTP error: %s", type(exc).__name__)
                return broker.login_error_response("连接钉钉授权服务失败，请稍后重试")

            if user_data is None or user_resp.status_code >= 400:
                logger.warning(
                    "DingTalk userinfo failed: status=%s keys=%s",
                    user_resp.status_code,
                    sorted(user_data.keys()) if isinstance(user_data, dict) else None,
                )
                return broker.login_error_response("获取钉钉用户信息失败，请重新登录")

            user_id = (
                user_data.get("unionId")
                or user_data.get("union_id")
                or user_data.get("openId")
                or user_data.get("open_id")
            )
            if not user_id:
                logger.warning("DingTalk userinfo missing user id fields, keys=%s", sorted(user_data.keys()))
                return broker.login_error_response("钉钉用户信息中缺少用户唯一标识")

            nick = user_data.get("nick") or user_data.get("name") or str(user_id)
            user = AuthUser(
                user_id=str(user_id),
                username=str(user_id),
                display_name=str(nick),
                provider=self.name,
            )

            upstream_expires_at = None
            expire_in = token_data.get("expireIn")
            if isinstance(expire_in, (int, float)):
                upstream_expires_at = time.time() + float(expire_in)

            return await broker.complete_login(
                txn_id,
                user,
                upstream_token=access_token,
                upstream_refresh_token=token_data.get("refreshToken"),
                upstream_expires_at=upstream_expires_at,
            )

        return callback

    @staticmethod
    def _parse_json(resp: httpx.Response) -> dict | None:
        try:
            data = resp.json()
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
