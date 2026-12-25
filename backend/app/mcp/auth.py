"""Authentication, RBAC and Tenant-Isolation for MCP Server.

Two credential types are accepted, always derived server-side (never from a
user/org id supplied in tool arguments):

* MCP personal access tokens (`tlmcp_…`, hashed at rest, org-bound, scoped,
  expiring, revocable — see `app/models.py:MCPAccessToken`). **Required over
  HTTP** unless `MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP=true` (local dev only).
* Dashboard JWT access tokens (existing behaviour; imply read+write scopes) —
  accepted for REST and local/stdio MCP compatibility, refused over HTTP by
  default so a full-power dashboard session token is never the agent credential.

HTTP headers take precedence over the deprecated `auth_token` tool argument
(retained only for local/stdio clients and direct in-process test calls).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, List, Mapping, Optional, Tuple

from sqlalchemy.orm import Session

from ..deps import (
    get_user_org_membership,
    verify_audit_access,
    verify_finding_access,
)
from ..models import Audit, Finding, MCPAccessToken, OrganizationMember, User
from ..security import MCP_TOKEN_PREFIX, decode_token, hash_token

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
    """Extract bearer token, preferring HTTP headers over the tool argument.

    Header-first matters: over remote HTTP the credential must come from the
    transport header, never from LLM-visible tool arguments (which clients may
    log). The `auth_token` argument remains a deprecated fallback for local
    stdio / in-process callers only.
    """
    if headers:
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

    if auth_token and auth_token.strip():
        token = auth_token.strip()
        if token.lower().startswith("bearer "):
            token = token.split(" ", 1)[1].strip()
        return token

    return None


@dataclass(frozen=True)
class MCPPrincipal:
    """Authenticated MCP caller: user + tenant membership + credential scopes."""

    user: User
    membership: OrganizationMember
    scopes: List[str] = field(default_factory=list)
    auth_method: str = "jwt"  # jwt | pat
    token_id: Optional[str] = None


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _required_scope_for_tool(tool_name: Optional[str]) -> str:
    """Map a tool to its PAT scope requirement via the central policy (lazy import)."""
    if not tool_name:
        return "read"
    from .policy import get_tool_policy

    policy = get_tool_policy(tool_name)
    return "write" if (policy.is_state_changing or policy.category in {"action", "workflow", "external"}) else "read"


def resolve_mcp_principal(
    db: Session,
    auth_token: Optional[str] = None,
    ctx_headers: Optional[Mapping[str, str]] = None,
    tool_name: Optional[str] = None,
) -> MCPPrincipal:
    """Authenticate an MCP caller and resolve user, tenant, and credential scopes."""
    token = extract_token_from_context(auth_token, ctx_headers)
    if not token:
        raise MCPAuthenticationError(
            "Authentication required: Missing bearer token. Please provide the "
            "Authorization: Bearer <token> header (MCP personal access token or JWT)."
        )

    target_org_id = None
    if ctx_headers:
        target_org_id = ctx_headers.get("x-organization-id") or ctx_headers.get("X-Organization-Id")

    # --- MCP personal access token (org-bound, scoped, expiring, revocable) ---
    if token.startswith(MCP_TOKEN_PREFIX):
        pat = (
            db.query(MCPAccessToken)
            .filter(MCPAccessToken.token_hash == hash_token(token))
            .first()
        )
        if not pat or pat.revoked_at is not None:
            raise MCPAuthenticationError("Invalid or revoked MCP access token.")
        expires_at = _as_utc(pat.expires_at)
        if expires_at is not None and expires_at < datetime.now(timezone.utc):
            raise MCPAuthenticationError("MCP access token has expired.")
        user = db.get(User, pat.user_id)
        if not user or not user.is_active:
            raise MCPAuthenticationError("User associated with token not found or disabled.")
        scopes = [s for s in (pat.scopes or []) if isinstance(s, str)]
        required = _required_scope_for_tool(tool_name)
        if required == "write" and "write" not in scopes:
            raise MCPAuthorizationError(
                f"MCP access token lacks the 'write' scope required for '{tool_name}'."
            )
        if target_org_id and target_org_id != pat.organization_id:
            raise MCPAuthorizationError(
                "X-Organization-Id does not match the organization bound to this MCP access token."
            )
        try:
            membership = get_user_org_membership(user, db, org_id=pat.organization_id)
        except Exception as exc:
            raise MCPAuthorizationError("User has no active membership in the token's organization.") from exc
        # Throttled last-used bookkeeping (avoid a write on every call).
        now = datetime.now(timezone.utc)
        last_used = _as_utc(pat.last_used_at)
        if last_used is None or (now - last_used).total_seconds() > 60:
            pat.last_used_at = now
            db.commit()
        return MCPPrincipal(user=user, membership=membership, scopes=scopes, auth_method="pat", token_id=pat.id)

    # --- Dashboard JWT (REST/local use; implies read+write, 2 h expiry) ---
    # Over remote HTTP, dashboard JWTs are refused by default: they carry full
    # dashboard power and are not scoped/revocable per MCP client. Operators may
    # re-enable with MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP=true (local dev only).
    # Local/stdio and in-process callers (no HTTP headers) keep JWT compatibility.
    from ..config import get_settings

    if _looks_like_http(ctx_headers) and not get_settings().MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP:
        raise MCPAuthenticationError(
            "Dashboard JWTs are not accepted for remote MCP over HTTP. "
            "Mint a scoped MCP personal access token (POST /api/v1/mcp/tokens) and send it as the Bearer credential."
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
    if payload.get("tv", 0) != (user.token_version or 0):
        raise MCPAuthenticationError("Session has been revoked. Please sign in again.")

    try:
        membership = get_user_org_membership(user, db, org_id=target_org_id)
    except Exception as exc:
        raise MCPAuthorizationError("User has no active membership in the target organization.") from exc

    return MCPPrincipal(user=user, membership=membership, scopes=["read", "write"], auth_method="jwt")


def _looks_like_http(headers: Optional[Mapping[str, str]]) -> bool:
    """Heuristic: headers present with transport keys ⇒ this call arrived over HTTP."""
    if not headers:
        return False
    keys = {str(k).lower() for k in headers.keys()}
    return bool(keys & {"authorization", "x-tradeloom-key", "x-api-key", "host", "origin"})


def validate_bearer_credential(db: Session, token: Optional[str], allow_jwt: bool = False) -> bool:
    """Lightweight HTTP-edge check: is this credential authentic and unrevoked?

    Used by the remote-auth middleware before JSON-RPC dispatch. Full
    membership/role/scope enforcement still happens inside each tool.
    Dashboard JWTs are rejected over HTTP unless `allow_jwt` is explicitly
    enabled by the operator (local development only) — remote MCP access
    requires a dedicated, scoped, revocable MCP PAT.
    """
    if not token:
        return False
    try:
        if token.startswith(MCP_TOKEN_PREFIX):
            pat = (
                db.query(MCPAccessToken)
                .filter(MCPAccessToken.token_hash == hash_token(token))
                .first()
            )
            if not pat or pat.revoked_at is not None:
                return False
            expires_at = _as_utc(pat.expires_at)
            if expires_at is not None and expires_at < datetime.now(timezone.utc):
                return False
            user = db.get(User, pat.user_id)
            return bool(user and user.is_active)
        if not allow_jwt:
            return False
        payload = decode_token(token, "access")
        user = db.get(User, payload.get("sub", ""))
        if not user or not user.is_active:
            return False
        return payload.get("tv", 0) == (user.token_version or 0)
    except Exception:
        return False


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
    tool_name: Optional[str] = None,
) -> Tuple[User, OrganizationMember]:
    """Backward-compatible wrapper returning (user, membership).

    Pass `tool_name` so PAT scope enforcement (`read` vs `write`) applies.
    New code should prefer `resolve_mcp_principal`.
    """
    principal = resolve_mcp_principal(db, auth_token=auth_token, ctx_headers=ctx_headers, tool_name=tool_name)
    return principal.user, principal.membership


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
