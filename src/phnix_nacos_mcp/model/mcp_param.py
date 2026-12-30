from typing import Any, Dict, List, Optional

from pydantic import BaseModel, SerializationInfo, field_serializer, field_validator
from v2.nacos.ai.model.ai_param import ReleaseMcpServerParam, SubscribeMcpServerParam
from v2.nacos.ai.model.ai_request import ReleaseMcpServerRequest
from v2.nacos.ai.model.mcp.mcp import McpServerDetailInfo, McpTool, McpToolSpecification


def _to_phnix_model(model_cls: type[BaseModel], value: Any) -> Any:
    if value is None or isinstance(value, model_cls):
        return value
    if isinstance(value, BaseModel):
        return model_cls.model_validate(dict(value))
    if isinstance(value, dict):
        return model_cls.model_validate(value)
    return value


def _dump_value(value: Any, info: SerializationInfo) -> Any:
    if value is None:
        return None
    return value.model_dump(by_alias=info.by_alias, exclude_none=info.exclude_none)


class PhnixMcpTool(McpTool):
    """Definition of a tool provided by MCP server with output schema."""

    outputSchema: Optional[Dict[str, Any]] = None


class PhnixMcpToolSpecification(McpToolSpecification):
    """Complete specification of tools provided by MCP server."""

    @field_validator("tools", mode="before")
    @classmethod
    def _convert_tools(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        return [_to_phnix_model(PhnixMcpTool, item) for item in value]

    @field_serializer("tools")
    def _serialize_tools(
        self, value: Optional[List[McpTool]], info: SerializationInfo
    ) -> Any:
        if value is None:
            return None
        return [_dump_value(item, info) for item in value]


class PhnixReleaseMcpServerParam(ReleaseMcpServerParam):
    """Parameter model for releasing/publishing MCP server."""

    @field_validator("tool_spec", mode="before")
    @classmethod
    def _convert_tool_spec(cls, value: Any) -> Any:
        return _to_phnix_model(PhnixMcpToolSpecification, value)


class PhnixReleaseMcpServerRequest(ReleaseMcpServerRequest):
    """Request for releasing/publishing a new MCP server to the registry."""

    @field_validator("toolSpecification", mode="before")
    @classmethod
    def _convert_tool_specification(cls, value: Any) -> Any:
        return _to_phnix_model(PhnixMcpToolSpecification, value)

    @field_serializer("toolSpecification")
    def _serialize_tool_specification(
        self, value: Optional[McpToolSpecification], info: SerializationInfo
    ) -> Any:
        return _dump_value(value, info)


class PhnixMcpServerDetailInfo(McpServerDetailInfo):
    """Detailed information about an MCP server including Phnix tool specs."""

    @field_validator("toolSpec", mode="before")
    @classmethod
    def _convert_tool_spec(cls, value: Any) -> Any:
        return _to_phnix_model(PhnixMcpToolSpecification, value)

    @field_serializer("toolSpec")
    def _serialize_tool_spec(
        self, value: Optional[McpToolSpecification], info: SerializationInfo
    ) -> Any:
        return _dump_value(value, info)


class PhnixSubscribeMcpServerParam(SubscribeMcpServerParam):
    """Parameter model for subscribing to MCP server changes."""
