"""Authentication, RBAC and Tenant-Isolation for MCP Server."""
import logging
from typing import Any, Mapping, Optional, Tuple

from sqlalchemy.orm import Session

from ..deps import (
    get_user_org_membership,
    verify_audit_access,
    verify_finding_access,
)
from ..models import Audit, Finding, OrganizationMember, User
from ..security import decode_token

logger = logging.getLogger("tradeloom.mcp.auth")
audit_logger = logging.getLogger("tradeloom.mcp.audit")


class MCPAuthenticationError(Exception):
    """Raised when authentication credentials are missing, invalid, or expired."""


class MCPAuthorizationError(Exception):
    """Raised when user lacks permission or attempts cross-tenant access."""


class MCPResourceNotFoundError(Exception):
    """Raised when an audit or finding is not found or masked for tenant privacy."""


def extract_token_from_context(
    auth_token: Optional[str] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Extract bearer token from argument or HTTP request headers."""
    if auth_token and auth_token.strip():
        token = auth_token.strip()
        if token.lower().startswith("bearer "):
            token = token.split(" ", 1)[1].strip()
        return token

    if headers:
        # Case-insensitive header lookup
        auth_hdr = headers.get("authorization") or headers.get("Authorization")
        if auth_hdr and auth_hdr.lower().startswith("bearer "):
            return auth_hdr.split(" ", 1)[1].strip()

        key_hdr = (
            headers.get("x-tradeloom-key")
            or headers.get("X-Tradeloom-Key")
            or headers.get("x-api-key")
            or headers.get("X-API-Key")
        )
        if key_hdr and key_hdr.strip():
            return key_hdr.strip()

    return None


def safe_extract_headers(ctx: Any) -> Optional[Mapping[str, str]]:
    """Safely extract request headers from MCP Context without raising if called out-of-band."""
    if ctx is None:
        return None
    try:
        return getattr(ctx, "headers", None)
    except Exception:
        return None


def resolve_mcp_auth(
    db: Session,
    auth_token: Optional[str] = None,
    ctx_headers: Optional[Mapping[str, str]] = None,
) -> Tuple[User, OrganizationMember]:
    """Authenticate remote MCP caller and resolve active tenant membership."""
    token = extract_token_from_context(auth_token, ctx_headers)
    if not token:
        raise MCPAuthenticationError(
            "Authentication required: Missing bearer token. Please provide Authorization: Bearer <token> "
            "header or the auth_token parameter."
        )

    try:
        payload = decode_token(token, "access")
    except Exception as exc:
        logger.warning("MCP token decode failed: %s", exc)
        raise MCPAuthenticationError("Invalid or expired authentication token.") from exc

    user_id = payload.get("sub", "")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise MCPAuthenticationError("User associated with token not found or disabled.")

    target_org_id = None
    if ctx_headers:
        target_org_id = ctx_headers.get("x-organization-id") or ctx_headers.get("X-Organization-Id")

    try:
        membership = get_user_org_membership(user, db, org_id=target_org_id)
    except Exception as exc:
        raise MCPAuthorizationError("User has no active membership in the target organization.") from exc

    return user, membership


def verify_mcp_audit(
    db: Session,
    user: User,
    audit_id: str,
    min_role: Optional[str] = None,
    expected_org_id: Optional[str] = None,
) -> Tuple[Audit, OrganizationMember]:
    """Verify audit exists and belongs strictly to user's authorized organization."""
    try:
        audit, membership = verify_audit_access(db, user, audit_id, min_role=min_role)
    except Exception as exc:
        detail = getattr(exc, "detail", str(exc))
        status_code = getattr(exc, "status_code", 400)
        if status_code == 404 or "not found" in str(detail).lower():
            raise MCPResourceNotFoundError(f"Audit '{audit_id}' not found or access denied.") from exc
        elif status_code == 403 or "insufficient" in str(detail).lower():
            raise MCPAuthorizationError(f"Insufficient permissions for audit '{audit_id}': {detail}") from exc
        raise MCPAuthorizationError(f"Access error for audit '{audit_id}': {detail}") from exc

    if expected_org_id and audit.organization_id != expected_org_id:
        raise MCPResourceNotFoundError(f"Audit '{audit_id}' not found or access denied.")
    return audit, membership


def verify_mcp_finding(
    db: Session,
    user: User,
    finding_id: str,
    min_role: Optional[str] = None,
    expected_org_id: Optional[str] = None,
) -> Tuple[Finding, Audit, OrganizationMember]:
    """Verify finding exists and belongs strictly to user's authorized organization."""
    try:
        finding, audit, membership = verify_finding_access(db, user, finding_id, min_role=min_role)
    except Exception as exc:
        detail = getattr(exc, "detail", str(exc))
        status_code = getattr(exc, "status_code", 400)
        if status_code == 404 or "not found" in str(detail).lower():
            raise MCPResourceNotFoundError(f"Finding '{finding_id}' not found or access denied.") from exc
        elif status_code == 403 or "insufficient" in str(detail).lower():
            raise MCPAuthorizationError(f"Insufficient permissions for finding '{finding_id}': {detail}") from exc
        raise MCPAuthorizationError(f"Access error for finding '{finding_id}': {detail}") from exc

    if expected_org_id and audit.organization_id != expected_org_id:
        raise MCPResourceNotFoundError(f"Finding '{finding_id}' not found or access denied.")
    return finding, audit, membership


def log_mcp_tool_call(
    tool_name: str,
    user_id: Optional[str],
    org_id: Optional[str],
    target_id: Optional[str],
    status: str,
    details: Optional[str] = None,
) -> None:
    """Audit log all MCP tool executions."""
    audit_logger.info(
        "MCP_INVOCATION tool=%s user=%s org=%s target=%s status=%s details=%s",
        tool_name,
        user_id or "anonymous",
        org_id or "unknown",
        target_id or "none",
        status,
        details or "ok",
    )
