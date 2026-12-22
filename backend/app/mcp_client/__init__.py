"""Optional outbound MCP client registry & allowlist-enforced connector."""
from .client import discover_server_capabilities, invoke_external_tool
from .registry import (
    create_external_server,
    list_external_servers,
    serialize_external_server,
    update_external_server,
)

__all__ = [
    "create_external_server",
    "discover_server_capabilities",
    "invoke_external_tool",
    "list_external_servers",
    "serialize_external_server",
    "update_external_server",
]
