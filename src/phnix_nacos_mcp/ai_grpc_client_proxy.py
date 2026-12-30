from v2.nacos import NacosException
from v2.nacos.ai.model.ai_request import QueryMcpServerRequest
from v2.nacos.ai.model.ai_response import ReleaseMcpServerResponse
from v2.nacos.ai.model.mcp.mcp import McpEndpointSpec, McpServerBasicInfo, McpToolSpecification
from v2.nacos.ai.remote.ai_grpc_client_proxy import AIGRPCClientProxy
from v2.nacos.common.nacos_exception import SERVER_ERROR, SERVER_NOT_IMPLEMENTED
from v2.nacos.transport.ability import AbilityKey
from v2.nacos.transport.grpc_util import GrpcUtils

from phnix_nacos_mcp.model.mcp_param import (
    PhnixMcpServerDetailInfo,
    PhnixMcpToolSpecification,
    PhnixReleaseMcpServerRequest,
)
from phnix_nacos_mcp.model.mcp_response import PhnixQueryMcpServerResponse

# GrpcUtils.parse hardcodes GrpcUtils.remote_type and upstream McpTool drops outputSchema,
# so register our QueryMcpServerResponse subclass to preserve outputSchema during parsing.
GrpcUtils.remote_type["QueryMcpServerResponse"] = PhnixQueryMcpServerResponse


class PhnixAIGRPCClientProxy(AIGRPCClientProxy):

    async def query_mcp_server(self, mcp_name: str, version: str | None) -> PhnixMcpServerDetailInfo:
        if not self.is_ability_supported_by_server(AbilityKey.SERVER_MCP_REGISTRY):
            raise NacosException(SERVER_NOT_IMPLEMENTED,
                                 "Request Nacos server version is too low, not support mcp registry feature.")

        request = QueryMcpServerRequest(
            namespaceId=self.namespace_id,
            mcpName=mcp_name,
            version=version,
        )

        response = await self.request_ai_server(request, PhnixQueryMcpServerResponse)
        mcp_server_detail_info = response.mcpServerDetailInfo
        if mcp_server_detail_info is None:
            raise NacosException(SERVER_ERROR, f"MCP server detail is empty: {mcp_name}")
        if not isinstance(mcp_server_detail_info, PhnixMcpServerDetailInfo):
            return PhnixMcpServerDetailInfo.model_validate(dict(mcp_server_detail_info))
        return mcp_server_detail_info

    async def release_mcp_server(self, server_spec: McpServerBasicInfo,
                                 tool_spec: McpToolSpecification | None,
                                 endpoint_spec: McpEndpointSpec | None):
        version_detail = server_spec.versionDetail
        version = version_detail.version if version_detail is not None else None
        self.logger.info(
            f"[{self.uuid}] release mcp server: {server_spec.name}, version {version}")
        if not self.is_ability_supported_by_server(AbilityKey.SERVER_MCP_REGISTRY):
            raise NacosException(SERVER_NOT_IMPLEMENTED,
                                 "Request Nacos server version is too low, not support mcp registry feature.")

        phnix_tool_spec: PhnixMcpToolSpecification | None = None
        if tool_spec is not None:
            if isinstance(tool_spec, PhnixMcpToolSpecification):
                phnix_tool_spec = tool_spec
            else:
                phnix_tool_spec = PhnixMcpToolSpecification.model_validate(dict(tool_spec))

        request = PhnixReleaseMcpServerRequest(
            namespaceId=self.namespace_id,
            mcpName=server_spec.name,
            serverSpecification=server_spec,
            toolSpecification=phnix_tool_spec,
            endpointSpecification=endpoint_spec,
        )

        response = await self.request_ai_server(request, ReleaseMcpServerResponse)
        return response.mcpId
