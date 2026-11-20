"""Transport configuration and server mounting for MCP clients."""
import argparse
import asyncio
import logging
from typing import Optional

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette

from .server import mcp_server

logger = logging.getLogger("tradeloom.mcp.transport")

_streamable_app_instance: Optional[Starlette] = None
_sse_app_instance: Optional[Starlette] = None


def get_mcp_streamable_http_app() -> Starlette:
    """Create or return the cached Streamable HTTP Starlette application for remote MCP clients."""
    global _streamable_app_instance
    if _streamable_app_instance is None:
        security_settings = TransportSecuritySettings(
            enable_dns_rebinding_protection=False,
            allowed_hosts=["*"],
            allowed_origins=["*"],
        )
        _streamable_app_instance = mcp_server.streamable_http_app(
            streamable_http_path="/",
            transport_security=security_settings,
        )
    return _streamable_app_instance


def get_mcp_sse_app() -> Starlette:
    """Create or return the cached SSE Starlette application for legacy streaming MCP clients."""
    global _sse_app_instance
    if _sse_app_instance is None:
        security_settings = TransportSecuritySettings(
            enable_dns_rebinding_protection=False,
            allowed_hosts=["*"],
            allowed_origins=["*"],
        )
        _sse_app_instance = mcp_server.sse_app(transport_security=security_settings)
    return _sse_app_instance


def mount_mcp(app: FastAPI) -> None:
    """Mount MCP Streamable HTTP and SSE transports onto the existing FastAPI application."""
    streamable_app = get_mcp_streamable_http_app()
    sse_app = get_mcp_sse_app()

    # Mount Streamable HTTP at /mcp
    app.mount("/mcp", streamable_app)
    # Mount SSE transport at /mcp-sse
    app.mount("/mcp-sse", sse_app)

    logger.info("Mounted MCP Streamable HTTP at /mcp and SSE at /mcp-sse")


def run_standalone():
    """Run MCP server in standalone mode (stdio, streamable_http, or sse)."""
    parser = argparse.ArgumentParser(description="TradeLoom MCP Server Runner")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable_http", "sse"],
        default="streamable_http",
        help="Transport type to bind (default: streamable_http)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host for HTTP transport")
    parser.add_argument("--port", type=int, default=8020, help="Port for HTTP transport")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    logger.info("Starting TradeLoom MCP Server with transport=%s", args.transport)

    if args.transport == "stdio":
        asyncio.run(mcp_server.run_stdio_async())
    elif args.transport == "sse":
        import uvicorn
        uvicorn.run(get_mcp_sse_app(), host=args.host, port=args.port)
    else:
        import uvicorn
        uvicorn.run(get_mcp_streamable_http_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    run_standalone()
