import logging
import re
import secrets
import time
from collections.abc import Sequence
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.routes import build_metadata, build_resource_metadata_url, cors_middleware, validate_issuer_url
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.fastmcp import FastMCP
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken, ProtectedResourceMetadata
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from phnix_nacos_mcp.auth.models import (
    AuthSession,
    AuthTransaction,
    AuthUser,
    LoginContext,
    McpAccessToken,
    McpAuthorizationCode,
    McpRefreshToken,
)
from phnix_nacos_mcp.auth.pages import render_error_page, render_provider_picker_page, render_success_page
from phnix_nacos_mcp.auth.provider import BaseAuthProvider
from phnix_nacos_mcp.auth.store import InMemoryTokenStore, TokenStore

logger = logging.getLogger(__name__)

_PROVIDER_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class McpOAuthBroker(OAuthAuthorizationServerProvider[McpAuthorizationCode, McpRefreshToken, McpAccessToken]):
    """Single OAuth 2.1 authorization server skeleton for MCP clients."""

    def __init__(
        self,
        issuer_url: str,
        providers: Sequence[BaseAuthProvider],
        *,
        scopes: Sequence[str] | None = None,
        store: TokenStore | None = None,
        access_token_ttl: int = 3600,
        refresh_token_ttl: int = 30 * 24 * 3600,
        auth_code_ttl: int = 300,
        login_txn_ttl: int = 600,
        dcr_enabled: bool = True,
        allowed_redirect_uri_prefixes: Sequence[str] | None = None,
        static_clients: Sequence[OAuthClientInformationFull] | None = None,
        required_scopes: Sequence[str] | None = None,
    ):
        if not providers:
            raise ValueError("OAuthAuthConfig.providers 至少需要配置一个登录身份源")
        names: set[str] = set()
        for provider in providers:
            if not _PROVIDER_NAME_RE.match(provider.name or ""):
                raise ValueError(f"身份源 name 只能包含字母、数字、下划线、短横线: {provider.name!r}")
            if provider.name in names:
                raise ValueError(f"身份源 name 重复: {provider.name}")
            names.add(provider.name)

        issuer_url = issuer_url.rstrip("/")
        validate_issuer_url(AnyHttpUrl(issuer_url))
        if access_token_ttl <= 0 or refresh_token_ttl <= 0 or auth_code_ttl <= 0 or login_txn_ttl <= 0:
            raise ValueError("Token 和授权码的有效期必须为正整数")

        self.issuer_url = issuer_url
        self.providers = list(providers)
        self._provider_map = {p.name: p for p in self.providers}
        self.scopes = list(scopes) if scopes else ["mcp:tools"]
        self.required_scopes = list(required_scopes) if required_scopes is not None else None
        self.store: TokenStore = store or InMemoryTokenStore()
        self.access_token_ttl = access_token_ttl
        self.refresh_token_ttl = refresh_token_ttl
        self.auth_code_ttl = auth_code_ttl
        self.login_txn_ttl = login_txn_ttl
        self.dcr_enabled = dcr_enabled
        self.allowed_redirect_uri_prefixes = (
            list(allowed_redirect_uri_prefixes) if allowed_redirect_uri_prefixes else None
        )
        self._static_clients = {
            c.client_id: c for c in (static_clients or []) if c.client_id
        }

    def build_auth_settings(self, resource_server_url: str | None = None) -> AuthSettings:
        return AuthSettings(
            issuer_url=AnyHttpUrl(self.issuer_url),
            resource_server_url=AnyHttpUrl(resource_server_url or self.issuer_url),
            required_scopes=self.required_scopes,
            client_registration_options=ClientRegistrationOptions(
                enabled=self.dcr_enabled,
                valid_scopes=self.scopes,
                default_scopes=self.scopes,
            ),
            revocation_options=RevocationOptions(enabled=True),
        )

    def register_routes(self, mcp: FastMCP) -> None:
        mcp.custom_route("/oauth/login/{txn_id}", methods=["GET"], name="phnix_oauth_login")(self._handle_login_page)

    def build_metadata_route(self) -> Route:
        options = ClientRegistrationOptions(
            enabled=self.dcr_enabled,
            valid_scopes=self.scopes,
            default_scopes=self.scopes,
        )
        metadata = build_metadata(
            AnyHttpUrl(self.issuer_url),
            None,
            options,
            RevocationOptions(enabled=True),
        )
        metadata.token_endpoint_auth_methods_supported = [
            "none",
            "client_secret_post",
            "client_secret_basic",
        ]
        payload = metadata.model_dump(mode="json", exclude_none=True)
        payload["issuer"] = self.issuer_url

        async def handle_metadata(request: Request) -> Response:
            return JSONResponse(
                payload,
                headers={"Cache-Control": "public, max-age=3600"},
            )

        return Route(
            "/.well-known/oauth-authorization-server",
            endpoint=cors_middleware(handle_metadata, ["GET", "OPTIONS"]),
            methods=["GET", "OPTIONS"],
        )

    def build_protected_resource_route(self, resource_server_url: str) -> Route:
        resource = resource_server_url.rstrip("/")
        metadata = ProtectedResourceMetadata(
            resource=AnyHttpUrl(resource),
            authorization_servers=[AnyHttpUrl(self.issuer_url)],
            scopes_supported=self.required_scopes or self.scopes,
        )
        payload = metadata.model_dump(mode="json", exclude_none=True)
        payload["resource"] = resource
        payload["authorization_servers"] = [self.issuer_url]

        async def handle_metadata(request: Request) -> Response:
            return JSONResponse(
                payload,
                headers={"Cache-Control": "public, max-age=3600"},
            )

        well_known_path = urlparse(str(build_resource_metadata_url(AnyHttpUrl(resource)))).path
        return Route(
            well_known_path,
            endpoint=cors_middleware(handle_metadata, ["GET", "OPTIONS"]),
            methods=["GET", "OPTIONS"],
        )

    def callback_url(self, provider_name: str) -> str:
        provider = self._provider_map.get(provider_name)
        if provider is not None and provider.callback_url:
            return provider.callback_url
        return f"{self.issuer_url}/oauth/callback/{provider_name}"

    async def _handle_login_page(self, request: Request) -> Response:
        txn_id = request.path_params.get("txn_id", "")
        txn = await self.store.get_txn(txn_id)
        if txn is None:
            return render_error_page("登录会话已过期或不存在，请返回客户端重新发起授权")

        selected = request.query_params.get("provider")
        if selected:
            provider = self._provider_map.get(selected)
            if provider is None:
                return render_error_page("不支持的登录方式", status_code=400)
        elif len(self.providers) == 1:
            provider = self.providers[0]
        else:
            return render_provider_picker_page(
                txn_id,
                [(p.name, p.display_name) for p in self.providers],
            )

        ctx = LoginContext(txn_id=txn_id, callback_url=self.callback_url(provider.name))
        try:
            return await provider.start_login(ctx)
        except Exception:
            logger.exception("Failed to start login for provider %s", provider.name)
            return render_error_page("发起登录失败，请稍后重试或查看服务端日志", status_code=500)

    async def has_login_txn(self, txn_id: str) -> bool:
        return await self.store.get_txn(txn_id) is not None

    def login_error_response(self, message: str, status_code: int = 400) -> Response:
        return render_error_page(message, status_code=status_code)

    async def complete_login(
        self,
        txn_id: str,
        user: AuthUser,
        *,
        upstream_token: str | None = None,
        upstream_refresh_token: str | None = None,
        upstream_expires_at: float | None = None,
    ) -> Response:
        txn = await self.store.pop_txn(txn_id)
        if txn is None:
            return render_error_page("登录状态已失效或已被使用，请重新发起登录")

        now = time.time()
        session = AuthSession(
            session_id=secrets.token_urlsafe(24),
            client_id=txn.client.client_id or "",
            scopes=txn.scopes,
            user=user,
            resource=txn.params.resource,
            upstream_token=upstream_token,
            upstream_refresh_token=upstream_refresh_token,
            upstream_expires_at=upstream_expires_at,
        )
        await self.store.save_session(session)

        code_value = secrets.token_urlsafe(32)
        auth_code = McpAuthorizationCode(
            code=code_value,
            scopes=txn.scopes,
            expires_at=now + self.auth_code_ttl,
            client_id=session.client_id,
            code_challenge=txn.params.code_challenge,
            redirect_uri=txn.params.redirect_uri,
            redirect_uri_provided_explicitly=txn.params.redirect_uri_provided_explicitly,
            resource=txn.params.resource,
            session_id=session.session_id,
        )
        await self.store.save_code(code_value, auth_code)

        redirect_to = construct_redirect_uri(
            str(txn.params.redirect_uri),
            code=code_value,
            state=txn.params.state,
        )
        return render_success_page(
            redirect_to,
            user_display_name=user.display_name or user.username,
        )

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        client = await self.store.get_client(client_id)
        if client is None:
            client = self._static_clients.get(client_id)
        return client

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        if not (client_info.scope or "").strip():
            client_info.scope = " ".join(self.scopes)
        if self.allowed_redirect_uri_prefixes is not None:
            for uri in client_info.redirect_uris or []:
                if not any(str(uri).startswith(prefix) for prefix in self.allowed_redirect_uri_prefixes):
                    raise RegistrationError(
                        error="invalid_redirect_uri",
                        error_description="redirect_uri is not in the allowed prefixes",
                    )
        await self.store.save_client(client_info)

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        txn_id = secrets.token_urlsafe(32)
        scopes = params.scopes or self.scopes
        txn = AuthTransaction(
            client=client,
            params=params,
            scopes=scopes,
            expires_at=time.time() + self.login_txn_ttl,
        )
        await self.store.save_txn(txn_id, txn)
        return f"{self.issuer_url}/oauth/login/{txn_id}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> McpAuthorizationCode | None:
        return await self.store.pop_code(authorization_code)

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: McpAuthorizationCode
    ) -> OAuthToken:
        session = await self.store.get_session(authorization_code.session_id)
        if session is None or session.client_id != (client.client_id or ""):
            raise TokenError(error="invalid_grant", error_description="session does not exist")

        self._rotate_tokens(session)
        await self.store.save_session(session)
        return self._to_oauth_token(session)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> McpRefreshToken | None:
        session = await self.store.get_session_by_refresh_token(refresh_token)
        if session is None or session.refresh_token != refresh_token or session.client_id != (client.client_id or ""):
            return None
        if session.refresh_expires_at < time.time():
            return None
        return McpRefreshToken(
            token=refresh_token,
            client_id=session.client_id,
            scopes=session.scopes,
            expires_at=int(session.refresh_expires_at),
            session_id=session.session_id,
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: McpRefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        session = await self.store.get_session(refresh_token.session_id)
        if session is None or session.client_id != (client.client_id or ""):
            raise TokenError(error="invalid_grant", error_description="session does not exist")
        if session.refresh_expires_at < time.time():
            raise TokenError(error="invalid_grant", error_description="refresh token expired")

        session.scopes = scopes or session.scopes
        self._rotate_tokens(session)
        await self.store.save_session(session)
        return self._to_oauth_token(session)

    async def load_access_token(self, token: str) -> McpAccessToken | None:
        session = await self.store.get_session_by_access_token(token)
        if session is None or session.access_token != token or session.access_expires_at < time.time():
            return None
        return McpAccessToken(
            token=token,
            client_id=session.client_id,
            scopes=session.scopes,
            expires_at=int(session.access_expires_at),
            resource=session.resource,
            session_id=session.session_id,
            user=session.user,
            upstream_token=session.upstream_token,
        )

    async def revoke_token(self, token: McpAccessToken | McpRefreshToken) -> None:
        await self.store.delete_session(token.session_id)

    def _rotate_tokens(self, session: AuthSession) -> None:
        now = time.time()
        session.access_token = secrets.token_urlsafe(32)
        session.refresh_token = secrets.token_urlsafe(32)
        session.access_expires_at = now + self.access_token_ttl
        session.refresh_expires_at = now + self.refresh_token_ttl

    def _to_oauth_token(self, session: AuthSession) -> OAuthToken:
        return OAuthToken(
            access_token=session.access_token,
            token_type="Bearer",
            expires_in=self.access_token_ttl,
            scope=" ".join(session.scopes),
            refresh_token=session.refresh_token,
        )
