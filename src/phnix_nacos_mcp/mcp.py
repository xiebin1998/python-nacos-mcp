import logging
from contextlib import AbstractAsyncContextManager
from typing import Any, Callable, Collection, Literal

from mcp import stdio_server
from mcp.server import FastMCP
from mcp.server.auth.provider import OAuthAuthorizationServerProvider, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp.server import lifespan_wrapper
from mcp.server.fastmcp.tools import Tool
from mcp.server.lowlevel.server import LifespanResultT, lifespan as default_lifespan
from mcp.server.streamable_http import EventStore
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Icon
from nacos_mcp_wrapper.server.nacos_settings import NacosSettings
from starlette.applications import Starlette

from phnix_nacos_mcp.auth.config import BaseAuthConfig
from phnix_nacos_mcp.server import PhnixNacosServer
from phnix_nacos_mcp.settings import NacosConfig

logger = logging.getLogger(__name__)


class PhnixNacosMCP(FastMCP):
    def __init__(
        self,
        name: str | None = None,
        version: str | None = None,
        nacos_settings: NacosSettings | NacosConfig | None = None,
        instructions: str | None = None,
        website_url: str | None = None,
        icons: list[Icon] | None = None,
        auth_server_provider: OAuthAuthorizationServerProvider[Any, Any, Any]
        | None = None,
        token_verifier: TokenVerifier | None = None,
        event_store: EventStore | None = None,
        retry_interval: int | None = None,
        *,
        tools: list[Tool] | None = None,
        debug: bool = False,
        log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO",
        host: str = "127.0.0.1",
        port: int = 8000,
        mount_path: str = "/",
        sse_path: str = "/sse",
        message_path: str = "/messages/",
        streamable_http_path: str = "/mcp",
        json_response: bool = False,
        stateless_http: bool = False,
        warn_on_duplicate_resources: bool = True,
        warn_on_duplicate_tools: bool = True,
        warn_on_duplicate_prompts: bool = True,
        dependencies: Collection[str] = (),
        lifespan: (
            Callable[
                [FastMCP[LifespanResultT]],
                AbstractAsyncContextManager[LifespanResultT],
            ]
            | None
        ) = None,
        auth: AuthSettings | None = None,
        transport_security: TransportSecuritySettings | None = None,
        auth_config: BaseAuthConfig | None = None,
    ):
        if auth_config is not None:
            if auth is not None or auth_server_provider is not None or token_verifier is not None:
                raise ValueError(
                    "auth_config 不能与 auth、auth_server_provider、token_verifier 同时传入"
                )
            auth_kwargs = auth_config.build_auth_kwargs()
            auth = auth_kwargs.get("auth")
            auth_server_provider = auth_kwargs.get("auth_server_provider")
            token_verifier = auth_kwargs.get("token_verifier")

        super().__init__(
            name=name,
            instructions=instructions,
            website_url=website_url,
            icons=icons,
            auth_server_provider=auth_server_provider,
            token_verifier=token_verifier,
            event_store=event_store,
            retry_interval=retry_interval,
            tools=tools,
            debug=debug,
            log_level=log_level,
            host=host,
            port=port,
            mount_path=mount_path,
            sse_path=sse_path,
            message_path=message_path,
            streamable_http_path=streamable_http_path,
            json_response=json_response,
            stateless_http=stateless_http,
            warn_on_duplicate_resources=warn_on_duplicate_resources,
            warn_on_duplicate_tools=warn_on_duplicate_tools,
            warn_on_duplicate_prompts=warn_on_duplicate_prompts,
            dependencies=dependencies,
            lifespan=lifespan,
            auth=auth,
            transport_security=transport_security,
        )

        if isinstance(nacos_settings, NacosConfig):
            nacos_settings = nacos_settings.to_nacos_settings()

        self._mcp_server = PhnixNacosServer(
            name=name or "FastMCP",
            nacos_settings=nacos_settings,
            version=version,
            instructions=instructions,
            website_url=website_url,
            icons=icons,
            lifespan=(
                lifespan_wrapper(self, self.settings.lifespan)
                if self.settings.lifespan
                else default_lifespan
            ),
        )
        self._setup_handlers()

        self._auth_config = auth_config
        if auth_config is not None:
            auth_config.setup(self)

    def sse_app(self, mount_path: str | None = None) -> Starlette:
        app = super().sse_app(mount_path)
        return self._auth_config.wrap_app(app) if self._auth_config is not None else app

    def streamable_http_app(self) -> Starlette:
        app = super().streamable_http_app()
        return self._auth_config.wrap_app(app) if self._auth_config is not None else app

    async def shutdown(self) -> None:
        await self._mcp_server.shutdown()

    async def run_stdio_async(self) -> None:
        """Run the server using stdio transport."""
        try:
            async with stdio_server() as (read_stream, write_stream):
                await self._mcp_server.register_to_nacos("stdio")
                await self._mcp_server.run(
                    read_stream,
                    write_stream,
                    self._mcp_server.create_initialization_options(),
                )
        finally:
            await self.shutdown()

    async def run_sse_async(self, mount_path: str | None = None) -> None:
        """Run the server using SSE transport."""
        import uvicorn

        try:
            starlette_app = self.sse_app(mount_path)
            await self._mcp_server.register_to_nacos(
                "sse", self.settings.port, self.settings.sse_path
            )
            config = uvicorn.Config(
                starlette_app,
                host=self.settings.host,
                port=self.settings.port,
                log_level=self.settings.log_level.lower(),
            )
            server = uvicorn.Server(config)
            await server.serve()
        finally:
            await self.shutdown()

    async def run_streamable_http_async(self) -> None:
        """Run the server using StreamableHTTP transport."""
        import uvicorn

        try:
            starlette_app = self.streamable_http_app()
            await self._mcp_server.register_to_nacos(
                "streamable-http",
                self.settings.port,
                self.settings.streamable_http_path,
            )
            config = uvicorn.Config(
                starlette_app,
                host=self.settings.host,
                port=self.settings.port,
                log_level=self.settings.log_level.lower(),
            )
            server = uvicorn.Server(config)
            await server.serve()
        finally:
            await self.shutdown()
