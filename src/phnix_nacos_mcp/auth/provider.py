from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from mcp.server.fastmcp import FastMCP
from starlette.responses import Response

from phnix_nacos_mcp.auth.models import AuthUser, LoginContext

if TYPE_CHECKING:
    from phnix_nacos_mcp.auth.broker import McpOAuthBroker


class BaseAuthProvider(ABC):
    """Pluggable identity provider mounted under the built-in OAuth 2.1 broker."""

    name: str
    display_name: str = "登录"
    callback_url: str | None = None

    @abstractmethod
    async def start_login(self, ctx: LoginContext) -> Response:
        """Start login for an authorization transaction and return an HTTP response."""
        ...

    @abstractmethod
    def register_routes(self, mcp: FastMCP, broker: "McpOAuthBroker") -> None:
        """Register callback or form-submit routes on the FastMCP app."""
        ...


__all__ = ["AuthUser", "BaseAuthProvider", "LoginContext"]
