import json
import logging
from contextlib import AbstractAsyncContextManager
from importlib import metadata
from typing import Any, Callable, Literal

import jsonref
from mcp import Tool, types
from mcp.server import Server
from mcp.server.lowlevel.server import LifespanResultT, RequestT, lifespan
from nacos_mcp_wrapper.server.nacos_settings import NacosSettings
from nacos_mcp_wrapper.server.utils import compare, get_first_non_loopback_ip, jsonref_default, pkg_version
from v2.nacos import (
    ClientConfigBuilder,
    DeregisterInstanceParam,
    GRPCConfig,
    NacosException,
    NacosNamingService,
    RegisterInstanceParam,
)
from v2.nacos.common.nacos_exception import NOT_FOUND
from v2.nacos.ai.model.ai_param import GetMcpServerParam, SubscribeMcpServerParam
from v2.nacos.ai.model.mcp.mcp import (
    McpEndpointSpec,
    McpServerBasicInfo,
    McpServerDetailInfo,
    McpServerRemoteServiceConfig,
    McpServiceRef,
    McpToolMeta,
)
from v2.nacos.ai.model.mcp.registry import ServerVersionDetail

from phnix_nacos_mcp.model.mcp_param import (
    PhnixMcpTool,
    PhnixMcpToolSpecification,
    PhnixReleaseMcpServerParam,
)
from phnix_nacos_mcp.nacos_ai_service import PhnixNacosAIService
from phnix_nacos_mcp.settings import NacosConfig

logger = logging.getLogger(__name__)

TRANSPORT_MAP = {
    "stdio": "stdio",
    "sse": "mcp-sse",
    "streamable-http": "mcp-streamable",
}
HTTP_TRANSPORTS = {"mcp-sse", "mcp-streamable"}


class PhnixNacosServer(Server[LifespanResultT, RequestT]):
    def __init__(
        self,
        name: str,
        nacos_settings: NacosSettings | NacosConfig | None = None,
        version: str | None = None,
        instructions: str | None = None,
        website_url: str | None = None,
        icons: list[types.Icon] | None = None,
        lifespan: Callable[
            [Server[LifespanResultT, RequestT]],
            AbstractAsyncContextManager[LifespanResultT],
        ] = lifespan,
    ):
        super().__init__(
            name=name,
            version=version or pkg_version("mcp"),
            instructions=instructions,
            website_url=website_url,
            icons=icons,
            lifespan=lifespan,
        )
        if isinstance(nacos_settings, NacosConfig):
            nacos_settings = nacos_settings.to_nacos_settings()
        self._nacos_settings = nacos_settings or NacosSettings()
        if not self._nacos_settings.NAMESPACE:
            self._nacos_settings.NAMESPACE = "public"
        if self._nacos_settings.SERVICE_IP is None:
            self._nacos_settings.SERVICE_IP = get_first_non_loopback_ip()

        config_builder = (
            ClientConfigBuilder()
            .server_address(self._nacos_settings.SERVER_ADDR)
            .namespace_id(self._nacos_settings.NAMESPACE)
            .grpc_config(GRPCConfig(grpc_timeout=60000))
        )
        if self._nacos_settings.ACCESS_KEY is not None:
            config_builder.access_key(self._nacos_settings.ACCESS_KEY)
        if self._nacos_settings.SECRET_KEY is not None:
            config_builder.secret_key(self._nacos_settings.SECRET_KEY)
        if self._nacos_settings.USERNAME is not None:
            config_builder.username(self._nacos_settings.USERNAME)
        if self._nacos_settings.PASSWORD is not None:
            config_builder.password(self._nacos_settings.PASSWORD)
        if self._nacos_settings.APP_CONN_LABELS is not None:
            config_builder.app_conn_labels(self._nacos_settings.APP_CONN_LABELS)
        if self._nacos_settings.CREDENTIAL_PROVIDER is not None:
            config_builder.credentials_provider(self._nacos_settings.CREDENTIAL_PROVIDER)

        self._ai_client_config = config_builder.build()
        self._nacos_ai_service: PhnixNacosAIService | None = None
        self._nacos_naming_service: NacosNamingService | None = None
        self._registered_instance: DeregisterInstanceParam | None = None
        self._subscription_registered = False
        self._type: str | None = None

        self._tmp_tools: dict[str, Tool] = {}
        self._tools_meta: dict[str, McpToolMeta] = {}
        self._tmp_tools_list_handler = None

    async def _list_tmp_tools(self) -> list[Tool]:
        return [
            tool
            for tool in self._tmp_tools.values()
            if self.is_tool_enabled(tool.name)
        ]

    def is_tool_enabled(self, tool_name: str) -> bool:
        tool_meta = self._tools_meta.get(tool_name)
        return tool_meta is None or tool_meta.enabled is not False

    async def init_tools_tmp(self) -> None:
        response = await self.request_handlers[types.ListToolsRequest](None)
        result = response.root
        if isinstance(result, types.ListToolsResult):
            for tool in result.tools:
                self._tmp_tools[tool.name] = tool
        self._tmp_tools_list_handler = self.request_handlers[types.ListToolsRequest]
        for tool in self._tmp_tools.values():
            tool.inputSchema = json.loads(
                json.dumps(
                    jsonref.JsonRef.replace_refs(tool.inputSchema),
                    default=jsonref_default,
                )
            )

    def check_tools_compatible(self, server_detail_info: McpServerDetailInfo) -> bool:
        if not server_detail_info.toolSpec or not server_detail_info.toolSpec.tools:
            return True
        nacos_tools = {
            tool.name: tool
            for tool in server_detail_info.toolSpec.tools
            if tool.name is not None
        }
        local_tools = {
            name: {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.inputSchema,
            }
            for name, tool in self._tmp_tools.items()
        }
        if nacos_tools.keys() != local_tools.keys():
            return False
        return all(
            compare(
                nacos_tools[name].model_dump_json(exclude_none=True),
                json.dumps(local_tools[name], ensure_ascii=False),
            )
            for name in nacos_tools
        )

    def check_compatible(self, server_detail_info: McpServerDetailInfo) -> tuple[bool, str]:
        if server_detail_info.version != self.version:
            return False, f"version mismatch: local={self.version}, remote={server_detail_info.version}"
        if server_detail_info.protocol != self._type:
            return False, f"protocol mismatch: local={self._type}, remote={server_detail_info.protocol}"
        if types.ListToolsRequest in self.request_handlers and not self.check_tools_compatible(
            server_detail_info
        ):
            return False, "tools are not compatible with the existing MCP definition"
        remote_config = server_detail_info.remoteServerConfig
        if self._type in HTTP_TRANSPORTS and remote_config is not None:
            service_ref = remote_config.serviceRef
            if not self.is_service_ref_same(service_ref):
                return False, "service reference is not compatible"
        return True, ""

    def is_service_ref_same(self, service_ref: McpServiceRef | None) -> bool:
        if service_ref is None:
            return False
        return all(
            (
                not expected
                or expected == actual
            )
            for expected, actual in (
                (self._nacos_settings.SERVICE_NAME, service_ref.serviceName),
                (self._nacos_settings.SERVICE_GROUP, service_ref.groupName),
                (self._nacos_settings.NAMESPACE, service_ref.namespaceId),
            )
        )

    def get_register_service_name(self) -> str:
        return self._nacos_settings.SERVICE_NAME or f"{self.name}::{self.version}"

    async def _get_ai_service(self) -> PhnixNacosAIService:
        if self._nacos_ai_service is None:
            self._nacos_ai_service = await PhnixNacosAIService.create_ai_service(
                self._ai_client_config
            )
        return self._nacos_ai_service

    async def get_mcp_server(self, param: GetMcpServerParam):
        try:
            return await (await self._get_ai_service()).get_mcp_server(param)
        except NacosException as exc:
            if exc.error_code != NOT_FOUND:
                raise
            logger.info(
                "MCP service not found: %s, version=%s",
                param.mcp_name,
                param.version,
            )
            return None

    async def release_mcp_server(self, param: PhnixReleaseMcpServerParam):
        return await (await self._get_ai_service()).release_mcp_server(param)

    async def subscribe(self) -> None:
        await (await self._get_ai_service()).subscribe_mcp_server(
            SubscribeMcpServerParam(
                mcp_name=self.name,
                version=self.version,
                subscribe_callback=self._subscribe_call_back,
            )
        )
        self._subscription_registered = True

    def update_tools(self, server_detail_info: McpServerDetailInfo):
        def update_args_description(
            local_args: dict[str, Any], nacos_args: dict[str, Any]
        ):
            for key in local_args:
                if key in nacos_args and "description" in nacos_args[key]:
                    local_args[key]["description"] = nacos_args[key]["description"]

        tool_spec = server_detail_info.toolSpec
        if tool_spec is None:
            return
        self._tools_meta = tool_spec.toolsMeta or {}
        for tool in tool_spec.tools or []:
            if tool.name not in self._tmp_tools:
                continue
            local_tool = self._tmp_tools[tool.name]
            if tool.description is not None:
                local_tool.description = tool.description
            if tool.inputSchema and "properties" in tool.inputSchema:
                update_args_description(
                    local_tool.inputSchema.get("properties", {}),
                    tool.inputSchema.get("properties", {}),
                )

    async def _subscribe_call_back(
        self,
        mcp_id: str,
        namespace_id: str,
        mcp_name: str,
        mcp_server_detail_info: McpServerDetailInfo,
    ):
        logger.info(
            "MCP server changed: id=%s, namespace=%s, name=%s",
            mcp_id,
            namespace_id,
            mcp_name,
        )
        self.update_tools(mcp_server_detail_info)

    def _instance_params(
        self, service_name: str, group_name: str, port: int
    ) -> tuple[RegisterInstanceParam, DeregisterInstanceParam]:
        service_port = self._nacos_settings.SERVICE_PORT or port
        metadata_version = metadata.version("nacos-mcp-wrapper-python")
        service_metadata = {
            "source": f"nacos-mcp-wrapper-python-{metadata_version}",
            **(self._nacos_settings.SERVICE_META_DATA or {}),
        }
        service_ip = self._nacos_settings.SERVICE_IP or "127.0.0.1"
        register = RegisterInstanceParam(
            group_name=group_name,
            service_name=service_name,
            ip=service_ip,
            port=service_port,
            ephemeral=self._nacos_settings.SERVICE_EPHEMERAL,
            metadata=service_metadata,
        )
        deregister = DeregisterInstanceParam(
            group_name=group_name,
            service_name=service_name,
            ip=service_ip,
            port=service_port,
            ephemeral=self._nacos_settings.SERVICE_EPHEMERAL,
        )
        return register, deregister

    async def _register_instance(
        self, service_name: str, group_name: str, port: int
    ) -> None:
        if not self._nacos_settings.SERVICE_REGISTER or self._type not in HTTP_TRANSPORTS:
            return
        if self._nacos_naming_service is None:
            self._nacos_naming_service = await NacosNamingService.create_naming_service(
                self._ai_client_config
            )
        register, deregister = self._instance_params(service_name, group_name, port)
        await self._nacos_naming_service.register_instance(request=register)
        self._registered_instance = deregister

    async def register_to_nacos(
        self,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        port: int = 8000,
        path: str = "/sse",
    ):
        self._type = TRANSPORT_MAP[transport]
        try:
            server_detail_info = await self.get_mcp_server(
                GetMcpServerParam(mcp_name=self.name, version=self.version)
            )
            if types.ListToolsRequest in self.request_handlers:
                await self.init_tools_tmp()
                self.list_tools()(self._list_tmp_tools)

            if server_detail_info is not None:
                is_compatible, error_msg = self.check_compatible(server_detail_info)
                if not is_compatible:
                    raise NacosException(
                        f"MCP server is not compatible: {self.name}, "
                        f"version={self.version}, reason={error_msg}"
                    )
                if types.ListToolsRequest in self.request_handlers:
                    self.update_tools(server_detail_info)
                remote_config = server_detail_info.remoteServerConfig
                service_ref = remote_config.serviceRef if remote_config is not None else None
                if service_ref is None or not service_ref.serviceName:
                    raise NacosException(
                        f"MCP server serviceRef is incomplete: {self.name}, "
                        f"version={self.version}"
                    )
                await self._register_instance(
                    service_ref.serviceName,
                    service_ref.groupName or "DEFAULT_GROUP",
                    port,
                )
                await self.subscribe()
                logger.info("MCP server registered: %s, version=%s", self.name, self.version)
                return

            tool_specification = None
            if types.ListToolsRequest in self.request_handlers:
                tool_specification = PhnixMcpToolSpecification(
                    tools=[
                        PhnixMcpTool(
                            name=tool.name,
                            description=tool.description,
                            inputSchema=tool.inputSchema,
                            outputSchema=tool.outputSchema,
                        )
                        for tool in self._tmp_tools.values()
                    ]
                )

            version_detail = ServerVersionDetail(
                version=self.version,
                is_latest=True,
            )
            server_spec = McpServerBasicInfo(
                name=self.name,
                version=self.version,
                versionDetail=version_detail,
                description=self.instructions or self.name,
            )
            endpoint_spec = McpEndpointSpec()
            if self._type == "stdio":
                server_spec.protocol = self._type
                server_spec.frontProtocol = self._type
            else:
                endpoint_spec.type = "REF"
                endpoint_spec.data = {
                    "serviceName": self.get_register_service_name(),
                    "groupName": self._nacos_settings.SERVICE_GROUP or "DEFAULT_GROUP",
                    "namespaceId": self._nacos_settings.NAMESPACE,
                }
                server_spec.remoteServerConfig = McpServerRemoteServiceConfig(
                    exportPath=path
                )
                server_spec.protocol = self._type
                server_spec.frontProtocol = self._type

            await self.release_mcp_server(
                PhnixReleaseMcpServerParam(
                    server_spec=server_spec,
                    tool_spec=tool_specification,
                    mcp_endpoint_spec=endpoint_spec,
                )
            )
            await self._register_instance(
                self.get_register_service_name(),
                self._nacos_settings.SERVICE_GROUP or "DEFAULT_GROUP",
                port,
            )
            await self.subscribe()
            logger.info("MCP server registered: %s, version=%s", self.name, self.version)
        except Exception:
            logger.exception("Failed to register MCP server: %s", self.name)
            await self.shutdown()
            raise

    async def shutdown(self) -> None:
        if self._subscription_registered and self._nacos_ai_service is not None:
            try:
                await self._nacos_ai_service.unsubscribe_mcp_server(
                    SubscribeMcpServerParam(
                        mcp_name=self.name,
                        version=self.version,
                        subscribe_callback=self._subscribe_call_back,
                    )
                )
            except Exception:
                logger.exception("Failed to unsubscribe MCP server: %s", self.name)
            finally:
                self._subscription_registered = False

        if self._registered_instance is not None and self._nacos_naming_service is not None:
            try:
                await self._nacos_naming_service.deregister_instance(
                    request=self._registered_instance
                )
            except Exception:
                logger.exception("Failed to deregister MCP instance: %s", self.name)
            finally:
                self._registered_instance = None

        if self._nacos_naming_service is not None:
            try:
                await self._nacos_naming_service.shutdown()
            except Exception:
                logger.exception("Failed to close Nacos naming client: %s", self.name)
            finally:
                self._nacos_naming_service = None

        if self._nacos_ai_service is not None:
            try:
                await self._nacos_ai_service.shutdown()
            except Exception:
                logger.exception("Failed to close Nacos AI client: %s", self.name)
            finally:
                self._nacos_ai_service = None
