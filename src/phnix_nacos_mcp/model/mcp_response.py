from typing import Any, Optional

from pydantic import BaseModel, SerializationInfo, field_serializer, field_validator
from v2.nacos.ai.model.ai_response import QueryMcpServerResponse
from v2.nacos.ai.model.mcp.mcp import McpServerDetailInfo

from phnix_nacos_mcp.model.mcp_param import PhnixMcpServerDetailInfo


class PhnixQueryMcpServerResponse(QueryMcpServerResponse):
    """Response for MCP server query requests."""

    @field_validator("mcpServerDetailInfo", mode="before")
    @classmethod
    def _convert_mcp_server_detail_info(cls, value: Any) -> Any:
        if value is None or isinstance(value, PhnixMcpServerDetailInfo):
            return value
        if isinstance(value, BaseModel):
            value = dict(value)
        if isinstance(value, dict):
            return PhnixMcpServerDetailInfo.model_validate(value)
        return value

    @field_serializer("mcpServerDetailInfo")
    def _serialize_mcp_server_detail_info(
        self, value: Optional[McpServerDetailInfo], info: SerializationInfo
    ) -> Any:
        if value is None:
            return None
        return value.model_dump(by_alias=info.by_alias, exclude_none=info.exclude_none)
