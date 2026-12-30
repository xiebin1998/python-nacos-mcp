from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.routing import Route

from phnix_nacos_mcp.auth.broker import McpOAuthBroker
from phnix_nacos_mcp.auth.provider import BaseAuthProvider
from phnix_nacos_mcp.auth.store import TokenStore


class BaseAuthConfig(ABC):
    """Polymorphic auth configuration entry point for PhnixNacosMCP."""

    @abstractmethod
    def build_auth_kwargs(self) -> dict[str, Any]:
        """Return FastMCP auth / auth_server_provider / token_verifier kwargs."""
        ...

    def setup(self, mcp: FastMCP) -> None:
        """Register extra HTTP routes after FastMCP initialization."""
        return

    def wrap_app(self, app: Starlette) -> Starlette:
        return app


@dataclass
class OAuthAuthConfig(BaseAuthConfig):
    providers: Sequence[BaseAuthProvider]
    issuer_url: str
    resource_server_url: str | None = None
    scopes: list[str] = field(default_factory=lambda: ["mcp:tools"])
    required_scopes: list[str] | None = None
    store: TokenStore | None = None
    access_token_ttl: int = 3600
    refresh_token_ttl: int = 30 * 24 * 3600
    auth_code_ttl: int = 300
    login_txn_ttl: int = 600
    dcr_enabled: bool = True
    allowed_redirect_uri_prefixes: list[str] | None = None
    static_clients: Sequence[OAuthClientInformationFull] | None = None

    def __post_init__(self) -> None:
        self.broker = McpOAuthBroker(
            issuer_url=self.issuer_url,
            providers=self.providers,
            scopes=self.scopes,
            store=self.store,
            access_token_ttl=self.access_token_ttl,
            refresh_token_ttl=self.refresh_token_ttl,
            auth_code_ttl=self.auth_code_ttl,
            login_txn_ttl=self.login_txn_ttl,
            dcr_enabled=self.dcr_enabled,
            allowed_redirect_uri_prefixes=self.allowed_redirect_uri_prefixes,
            static_clients=self.static_clients,
            required_scopes=self.required_scopes,
        )

    def build_auth_kwargs(self) -> dict[str, Any]:
        return {
            "auth": self.broker.build_auth_settings(self.resource_server_url),
            "auth_server_provider": self.broker,
        }

    def setup(self, mcp: FastMCP) -> None:
        self.broker.register_routes(mcp)
        for provider in self.broker.providers:
            provider.register_routes(mcp, self.broker)

    def wrap_app(self, app: Starlette) -> Starlette:
        from urllib.parse import urlparse

        from mcp.server.auth.routes import build_resource_metadata_url

        resource_url = self.resource_server_url or self.issuer_url
        prm_path = urlparse(str(build_resource_metadata_url(AnyHttpUrl(resource_url)))).path
        prm_route = self.broker.build_protected_resource_route(resource_url)
        replaced_prm = False

        for index, route in enumerate(app.routes):
            if not isinstance(route, Route):
                continue
            if route.path == "/.well-known/oauth-authorization-server":
                app.routes[index] = self.broker.build_metadata_route()
            elif route.path == prm_path or route.path.startswith("/.well-known/oauth-protected-resource"):
                app.routes[index] = prm_route
                replaced_prm = True

        if not replaced_prm:
            app.routes.insert(0, prm_route)
        return app


@dataclass
class TokenAuthConfig(BaseAuthConfig):
    token_verifier: TokenVerifier
    resource_server_url: str
    issuer_url: str | None = None
    required_scopes: list[str] | None = None

    def build_auth_kwargs(self) -> dict[str, Any]:
        return {
            "auth": AuthSettings(
                issuer_url=AnyHttpUrl(self.issuer_url or self.resource_server_url),
                resource_server_url=AnyHttpUrl(self.resource_server_url),
                required_scopes=self.required_scopes,
            ),
            "token_verifier": self.token_verifier,
        }
