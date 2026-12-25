"""Transport configuration and server mounting for MCP clients."""
import argparse
import asyncio
import json
import logging
import os
from typing import Optional
from urllib.parse import urlparse

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import text
from starlette.applications import Starlette

from ..config import get_settings
from ..database import SessionLocal
from .auth import extract_token_from_context, validate_bearer_credential
from .policy import MCP_PERMISSION_POLICY
from .server import mcp_server

_PROTECTED_METHODS = {"tools/call", "resources/read", "prompts/get"}


def _public_base(scope: dict, headers: dict) -> str:
    settings = get_settings()
    if settings.MCP_PUBLIC_URL:
        return settings.MCP_PUBLIC_URL.rstrip("/")
    proto = headers.get("x-forwarded-proto") or scope.get("scheme") or "https"
    host = headers.get("host") or "localhost"
    return f"{proto}://{host}"


class RemoteMCPAuthMiddleware:
    """HTTP-edge guard for remote MCP transports.

    - Enforces the configured request-body cap (413).
    - When `MCP_REQUIRE_HTTP_AUTH` is on, JSON-RPC `tools/call`/`resources/read`
      requests must carry a valid Bearer credential (MCP PAT or dashboard JWT);
      failures get 401 + `WWW-Authenticate` pointing at the protected-resource
      metadata. `initialize`/`tools/list`/`ping` stay reachable for discovery;
      every tool still re-authenticates and re-authorizes internally.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)

        settings = get_settings()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}

        body = b""
        while True:
            message = await receive()
            if message.get("type") != "http.request":
                break
            body += message.get("body", b"") or b""
            if not message.get("more_body"):
                break

        cap = max(1, settings.MCP_MAX_REQUEST_BODY_MB) * 1024 * 1024
        if len(body) > cap:
            return await self._reject(send, 413, None, f"Request body exceeds the {settings.MCP_MAX_REQUEST_BODY_MB} MB MCP limit.", headers, scope)

        methods = set()
        request_id = None
        try:
            parsed = json.loads(body) if body else None
            items = parsed if isinstance(parsed, list) else [parsed] if isinstance(parsed, dict) else []
            for item in items:
                if isinstance(item, dict):
                    if isinstance(item.get("method"), str):
                        methods.add(item["method"])
                    if request_id is None:
                        request_id = item.get("id")
        except Exception:
            methods = set()

        if settings.MCP_REQUIRE_HTTP_AUTH and methods & _PROTECTED_METHODS:
            token = extract_token_from_context(headers=headers)
            valid = False
            if token:
                db = SessionLocal()
                try:
                    valid = validate_bearer_credential(
                        db, token, allow_jwt=settings.MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP
                    )
                finally:
                    db.close()
            if not valid:
                base = _public_base(scope, headers)
                www = (
                    f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource", '
                    'scope="read write"'
                )
                return await self._reject(
                    send, 401, request_id,
                    "Authentication required: provide a valid Authorization: Bearer token "
                    "(MCP personal access token or dashboard JWT).",
                    headers, scope, extra_headers=[(b"www-authenticate", www.encode("latin-1"))],
                )

        replay_state = {"sent": False}

        async def replay():
            # Body exactly once, then defer to the original receive channel
            # (disconnect semantics preserved for the SDK transport).
            if not replay_state["sent"]:
                replay_state["sent"] = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)

    @staticmethod
    async def _reject(send, status_code, request_id, message, headers, scope, extra_headers=None):
        payload = json.dumps({
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32001 if status_code == 401 else -32600, "message": message},
        }).encode("utf-8")
        response_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode("latin-1")),
        ] + (extra_headers or [])
        await send({"type": "http.response.start", "status": status_code, "headers": response_headers})
        await send({"type": "http.response.body", "body": payload})

logger = logging.getLogger("tradeloom.mcp.transport")

_streamable_app_instance: Optional[Starlette] = None
_sse_app_instance: Optional[Starlette] = None


def _build_transport_security() -> TransportSecuritySettings:
    settings = get_settings()
    enable_protection = settings.MCP_ENABLE_DNS_REBINDING_PROTECTION or settings.is_production
    allowed_hosts = [h.strip() for h in settings.MCP_ALLOWED_HOSTS.split(",") if h.strip()] or ["localhost", "127.0.0.1"]
    # Auto-allow the deployed public host so production DNS-rebinding checks do
    # not reject the Render hostname out of the box.
    for candidate in (
        os.environ.get("RENDER_EXTERNAL_HOSTNAME"),
        urlparse(settings.MCP_PUBLIC_URL or "").hostname,
        urlparse(settings.APP_PUBLIC_URL or "").hostname,
    ):
        if candidate and candidate not in allowed_hosts:
            allowed_hosts.append(candidate)
    allowed_origins = [o.strip() for o in settings.MCP_ALLOWED_ORIGINS.split(",") if o.strip()] or ["http://localhost:3000"]
    if not enable_protection:
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=False,
            allowed_hosts=["*"],
            allowed_origins=["*"],
        )
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )


def get_mcp_streamable_http_app() -> Starlette:
    """Create or return the cached Streamable HTTP Starlette application for remote MCP clients."""
    global _streamable_app_instance
    if _streamable_app_instance is None:
        settings = get_settings()
        inner = mcp_server.streamable_http_app(
            streamable_http_path="/",
            transport_security=_build_transport_security(),
            max_request_body_size=max(1, settings.MCP_MAX_REQUEST_BODY_MB) * 1024 * 1024,
            max_sessions=1000,
        )
        _streamable_app_instance = RemoteMCPAuthMiddleware(inner)
    return _streamable_app_instance


def get_mcp_sse_app() -> Starlette:
    """Create or return the cached SSE Starlette application for legacy streaming MCP clients."""
    global _sse_app_instance
    if _sse_app_instance is None:
        _sse_app_instance = RemoteMCPAuthMiddleware(mcp_server.sse_app(transport_security=_build_transport_security()))
    return _sse_app_instance


def register_mcp_meta_routes(app: FastAPI) -> None:
    """Discovery + readiness routes (added once, outside the /mcp mount)."""

    @app.get("/.well-known/oauth-protected-resource")
    async def protected_resource_metadata():
        # Discovery only — TradeLoom has NO OAuth authorization server yet.
        # Remote clients authenticate with a Bearer MCP PAT (or dashboard JWT).
        # See docs/MCP_INTEGRATION.md §4/§12.
        request_base = get_settings().MCP_PUBLIC_URL.rstrip("/")
        return {
            "resource": request_base or None,
            "authorization_servers": [],
            "bearer_methods_supported": ["header"],
            "scopes_supported": ["read", "write"],
            "token_endpoint_note": "No OAuth token endpoint; mint/revoke MCP PATs via /api/v1/mcp/tokens with a dashboard session.",  # nosec B105 -- informational text, not a credential
        }

    @app.get("/api/v1/mcp/health")
    async def mcp_health():
        db_status = "error"
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            db_status = "ok"
        except Exception:
            logger.exception("MCP health DB check failed")
        finally:
            db.close()
        try:
            tools = await mcp_server.list_tools()
            tool_count = len(tools)
        except Exception:
            tool_count = len(MCP_PERMISSION_POLICY)
        settings = get_settings()
        return {
            "ok": db_status == "ok",
            "service": "tradeloom-mcp",
            "db": db_status,
            "transport": "streamable_http",
            "endpoint": "/mcp/",
            "tools": tool_count,
            "http_auth_required": settings.MCP_REQUIRE_HTTP_AUTH,
            "dashboard_jwt_over_http": settings.MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP,
            "storage_persistent": settings.STORAGE_IS_PERSISTENT,
            "rate_limit_backend": settings.RATE_LIMIT_BACKEND,
        }


def mount_mcp(app: FastAPI) -> None:
    """Mount MCP Streamable HTTP and SSE transports onto the existing FastAPI application."""
    streamable_app = get_mcp_streamable_http_app()
    sse_app = get_mcp_sse_app()

    # Mount Streamable HTTP at /mcp
    app.mount("/mcp", streamable_app)
    # Mount SSE transport at /mcp-sse
    app.mount("/mcp-sse", sse_app)
    register_mcp_meta_routes(app)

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
