"""Tenant-scoped registry for external MCP servers with encrypted credentials and allowlists."""
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models import ExternalMCPServer
from ..services.ai_config import decrypt_key, encrypt_key, key_hint

ALLOWED_TRANSPORTS = {"streamable_http", "sse", "stdio"}
ALLOWED_AUTH_TYPES = {"none", "bearer", "header"}


def validate_endpoint_url(transport: str, endpoint_url: str) -> str:
    url = (endpoint_url or "").strip()
    if not url:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "endpoint_url is required.")
    if transport in ("streamable_http", "sse"):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "HTTP/SSE external MCP servers require a valid http:// or https:// endpoint_url.",
            )
    return url


def serialize_external_server(rec: ExternalMCPServer) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "organization_id": rec.organization_id,
        "name": rec.name,
        "transport": rec.transport,
        "endpoint_url": rec.endpoint_url,
        "allowed_tools": rec.allowed_tools or [],
        "allowed_resources": rec.allowed_resources or [],
        "auth_type": rec.auth_type,
        "auth_header_name": rec.auth_header_name,
        "credentials_set": bool(rec.credentials_enc),
        "credentials_hint": rec.credentials_hint or "",
        "timeout_seconds": rec.timeout_seconds,
        "allow_data_forwarding": bool(rec.allow_data_forwarding),
        "enabled": bool(rec.enabled),
        "last_status": rec.last_status,
        "last_error": rec.last_error,
        "last_checked_at": rec.last_checked_at.isoformat() if rec.last_checked_at else None,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
    }


def list_external_servers(db: Session, organization_id: str) -> List[ExternalMCPServer]:
    return (
        db.query(ExternalMCPServer)
        .filter(ExternalMCPServer.organization_id == organization_id)
        .order_by(ExternalMCPServer.created_at.desc())
        .all()
    )


def create_external_server(
    db: Session,
    organization_id: str,
    created_by: str,
    *,
    name: str,
    transport: str,
    endpoint_url: str,
    allowed_tools: Optional[List[str]] = None,
    allowed_resources: Optional[List[str]] = None,
    auth_type: str = "none",
    auth_header_name: str = "Authorization",
    credential_secret: str = "",
    timeout_seconds: float = 15.0,
    allow_data_forwarding: bool = False,
    enabled: bool = False,
) -> ExternalMCPServer:
    transport_norm = (transport or "streamable_http").strip().lower()
    if transport_norm not in ALLOWED_TRANSPORTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported MCP transport.")
    auth_norm = (auth_type or "none").strip().lower()
    if auth_norm not in ALLOWED_AUTH_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported auth_type.")
    clean_url = validate_endpoint_url(transport_norm, endpoint_url)
    clean_name = (name or "").strip()
    if not clean_name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Server name is required.")
    if (
        db.query(ExternalMCPServer)
        .filter(ExternalMCPServer.organization_id == organization_id, ExternalMCPServer.name == clean_name)
        .first()
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, f"External MCP server '{clean_name}' already exists.")

    secret = (credential_secret or "").strip()
    rec = ExternalMCPServer(
        organization_id=organization_id,
        name=clean_name,
        transport=transport_norm,
        endpoint_url=clean_url,
        allowed_tools=[str(t).strip() for t in (allowed_tools or []) if str(t).strip()],
        allowed_resources=[str(r).strip() for r in (allowed_resources or []) if str(r).strip()],
        auth_type=auth_norm,
        auth_header_name=(auth_header_name or "Authorization").strip(),
        credentials_enc=encrypt_key(secret) if secret else "",
        credentials_hint=key_hint(secret) if secret else "",
        timeout_seconds=max(1.0, min(60.0, float(timeout_seconds or 15.0))),
        allow_data_forwarding=bool(allow_data_forwarding),
        enabled=bool(enabled),
        created_by=created_by,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def update_external_server(
    db: Session,
    rec: ExternalMCPServer,
    updates: Dict[str, Any],
) -> ExternalMCPServer:
    if "transport" in updates and updates["transport"] is not None:
        t = str(updates["transport"]).strip().lower()
        if t not in ALLOWED_TRANSPORTS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported MCP transport.")
        rec.transport = t
    if "endpoint_url" in updates and updates["endpoint_url"] is not None:
        rec.endpoint_url = validate_endpoint_url(rec.transport, str(updates["endpoint_url"]))
    if "allowed_tools" in updates and updates["allowed_tools"] is not None:
        rec.allowed_tools = [str(t).strip() for t in updates["allowed_tools"] if str(t).strip()]
    if "allowed_resources" in updates and updates["allowed_resources"] is not None:
        rec.allowed_resources = [str(r).strip() for r in updates["allowed_resources"] if str(r).strip()]
    if "auth_type" in updates and updates["auth_type"] is not None:
        a = str(updates["auth_type"]).strip().lower()
        if a not in ALLOWED_AUTH_TYPES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported auth_type.")
        rec.auth_type = a
    if "auth_header_name" in updates and updates["auth_header_name"] is not None:
        rec.auth_header_name = str(updates["auth_header_name"]).strip() or "Authorization"
    if "credential_secret" in updates and updates["credential_secret"] is not None:
        secret = str(updates["credential_secret"]).strip()
        if secret == "__clear__":  # nosec B105
            rec.credentials_enc = ""
            rec.credentials_hint = ""
        elif secret:
            rec.credentials_enc = encrypt_key(secret)
            rec.credentials_hint = key_hint(secret)
    if "timeout_seconds" in updates and updates["timeout_seconds"] is not None:
        rec.timeout_seconds = max(1.0, min(60.0, float(updates["timeout_seconds"])))
    if "allow_data_forwarding" in updates and updates["allow_data_forwarding"] is not None:
        rec.allow_data_forwarding = bool(updates["allow_data_forwarding"])
    if "enabled" in updates and updates["enabled"] is not None:
        rec.enabled = bool(updates["enabled"])
    db.commit()
    db.refresh(rec)
    return rec


def resolve_server_headers(rec: ExternalMCPServer) -> Dict[str, str]:
    if rec.auth_type == "none" or not rec.credentials_enc:
        return {}
    secret = decrypt_key(rec.credentials_enc)
    if not secret:
        return {}
    if rec.auth_type == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    header_name = rec.auth_header_name or "X-API-Key"
    return {header_name: secret}
