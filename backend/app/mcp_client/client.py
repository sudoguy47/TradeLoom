"""Allowlist- and timeout-enforced outbound MCP client connector."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from mcp.client.session import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from ..models import ExternalMCPServer
from .registry import resolve_server_headers

logger = logging.getLogger("tradeloom.mcp_client")


class ExternalMCPPolicyError(Exception):
    """Raised when an outbound MCP invocation violates security policy or allowlists."""


async def _open_http_session_and_run(server: ExternalMCPServer, callback):
    headers = resolve_server_headers(server)
    timeout = float(server.timeout_seconds or 15.0)
    if server.transport == "sse":
        async with sse_client(server.endpoint_url, headers=headers, timeout=timeout) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await callback(session)

    async with httpx.AsyncClient(headers=headers, timeout=timeout) as http_client:
        async with streamable_http_client(server.endpoint_url, http_client=http_client) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await callback(session)


async def discover_server_capabilities(db: Session, server: ExternalMCPServer) -> Dict[str, Any]:
    """Discover tools & resources from a configured external MCP server without trusting tools automatically."""
    if server.transport == "stdio":
        server.last_status = "unsupported_remote_discovery"
        server.last_error = "Interactive stdio servers cannot be probed over network discovery."
        server.last_checked_at = datetime.now(timezone.utc)
        db.commit()
        return {"ok": False, "status": server.last_status, "error": server.last_error}

    async def _discover(session: ClientSession):
        tools_res = await session.list_tools()
        res_res = await session.list_resources()
        discovered_tools = [t.name for t in (tools_res.tools or [])]
        discovered_resources = [str(r.uri) for r in (res_res.resources or [])]
        return discovered_tools, discovered_resources

    try:
        tools, resources = await asyncio.wait_for(
            _open_http_session_and_run(server, _discover),
            timeout=float(server.timeout_seconds or 15.0),
        )
        allow_tools = set(server.allowed_tools or [])
        allow_resources = set(server.allowed_resources or [])
        server.last_status = "reachable"
        server.last_error = ""
        server.last_checked_at = datetime.now(timezone.utc)
        db.commit()
        return {
            "ok": True,
            "status": "reachable",
            "discovered_tools": tools,
            "allowlisted_tools": [t for t in tools if t in allow_tools],
            "untrusted_tools": [t for t in tools if t not in allow_tools],
            "discovered_resources": resources,
            "allowlisted_resources": [r for r in resources if r in allow_resources],
        }
    except Exception as exc:  # noqa: BLE001
        server.last_status = "unavailable"
        server.last_error = str(exc)[:300]
        server.last_checked_at = datetime.now(timezone.utc)
        db.commit()
        logger.warning("External MCP server '%s' discovery failed: %s", server.name, exc)
        return {
            "ok": False,
            "status": "unavailable",
            "error": server.last_error,
        }


async def invoke_external_tool(
    server: ExternalMCPServer,
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    *,
    contains_confidential_data: bool = False,
) -> Dict[str, Any]:
    """Invoke an allowlisted tool on an enabled external MCP server under strict policy checks."""
    if not server.enabled:
        raise ExternalMCPPolicyError(f"External MCP server '{server.name}' is disabled.")
    if tool_name not in set(server.allowed_tools or []):
        raise ExternalMCPPolicyError(
            f"Tool '{tool_name}' is not in the allowlist for external MCP server '{server.name}'."
        )
    if contains_confidential_data and not server.allow_data_forwarding:
        raise ExternalMCPPolicyError(
            f"External MCP server '{server.name}' is not permitted to receive confidential document/audit data."
        )
    if server.transport == "stdio":
        raise ExternalMCPPolicyError("Direct stdio tool execution from API worker is disabled.")

    async def _call(session: ClientSession):
        result = await session.call_tool(tool_name, arguments or {})
        return {"ok": True, "server": server.name, "tool": tool_name, "content": result.model_dump()}

    try:
        return await asyncio.wait_for(
            _open_http_session_and_run(server, _call),
            timeout=float(server.timeout_seconds or 15.0),
        )
    except ExternalMCPPolicyError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("External MCP tool '%s' call failed on '%s': %s", tool_name, server.name, exc)
        return {"ok": False, "status": "unavailable", "error": str(exc)[:300]}
