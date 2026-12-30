"""
Phnix Nacos MCP - A wrapper for Nacos MCP server registration and management.
"""

from phnix_nacos_mcp.mcp import PhnixNacosMCP
from phnix_nacos_mcp.server import PhnixNacosServer
from phnix_nacos_mcp.settings import NacosConfig

__version__ = "1.0.0"
__all__ = ["NacosConfig", "PhnixNacosMCP", "PhnixNacosServer"]
