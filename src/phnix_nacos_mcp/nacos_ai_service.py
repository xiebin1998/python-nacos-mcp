import asyncio
from contextlib import suppress

import v2.nacos.ai.nacos_ai_service as ai_service_module
from v2.nacos import NacosException, ClientConfig
from v2.nacos.ai.model.ai_constant import AIConstants
from v2.nacos.ai.model.ai_param import GetMcpServerParam, ReleaseMcpServerParam
from v2.nacos.ai.nacos_ai_service import NacosAIService
from v2.nacos.common.nacos_exception import INVALID_PARAM

from phnix_nacos_mcp.ai_grpc_client_proxy import PhnixAIGRPCClientProxy
from phnix_nacos_mcp.model.mcp_param import PhnixMcpServerDetailInfo


class PhnixNacosAIService(NacosAIService):

    def __init__(self, client_config: ClientConfig):
        # Parent __init__ hardcodes AIGRPCClientProxy and spawns its redo task; swap it so
        # all holders bind to our proxy once and no orphaned redo task logs disconnect warnings.
        original_proxy_cls = ai_service_module.AIGRPCClientProxy
        ai_service_module.AIGRPCClientProxy = PhnixAIGRPCClientProxy
        try:
            super().__init__(client_config)
        finally:
            ai_service_module.AIGRPCClientProxy = original_proxy_cls

    async def shutdown(self) -> None:
        try:
            await super().shutdown()
        finally:
            listen_task = self.grpc_client_proxy.redo_service._listen_task
            listen_task.cancel()
            with suppress(asyncio.CancelledError):
                await listen_task

    @staticmethod
    async def create_ai_service(client_config: ClientConfig) -> 'PhnixNacosAIService':
        ai_service = PhnixNacosAIService(client_config)
        await ai_service.start()
        return ai_service

    async def get_mcp_server(self, param: GetMcpServerParam) -> PhnixMcpServerDetailInfo:
        if not param.mcp_name or len(param.mcp_name) == 0:
            raise NacosException(INVALID_PARAM, "mcpName is required")

        detail = await self.grpc_client_proxy.query_mcp_server(param.mcp_name, param.version)
        if not isinstance(detail, PhnixMcpServerDetailInfo):
            return PhnixMcpServerDetailInfo.model_validate(dict(detail))
        return detail

    async def release_mcp_server(self, param: ReleaseMcpServerParam) -> str:
        if not param.server_spec:
            raise NacosException(INVALID_PARAM, "serverSpec is required")
        if not param.server_spec.name or len(param.server_spec.name) == 0:
            raise NacosException(INVALID_PARAM, "serverSpec.name is required")
        version_detail = param.server_spec.versionDetail
        if not version_detail or not version_detail.version or len(version_detail.version) == 0:
            raise NacosException(INVALID_PARAM, "serverSpec.versionDetail.version is required")

        endpoint_spec = param.mcp_endpoint_spec
        if endpoint_spec is not None and endpoint_spec.type == AIConstants.MCP_ENDPOINT_TYPE_REF:
            data = endpoint_spec.data
            if data is None:
                data = {}
                endpoint_spec.data = data
            if "namespaceId" not in data:
                data["namespaceId"] = self.namespace_id
            elif data["namespaceId"] != self.namespace_id:
                raise NacosException(INVALID_PARAM, "mcpEndpointSpec.data.namespaceId is not match")

        return await self.grpc_client_proxy.release_mcp_server(
            param.server_spec, param.tool_spec, endpoint_spec
        )
