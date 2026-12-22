"""Human approval decision endpoints and Admin-only external MCP server registry & audit logs."""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership, verify_audit_access
from ..mcp.policy import compute_audit_revision_signature, expire_stale_approvals
from ..mcp_client import (
    create_external_server,
    discover_server_capabilities,
    list_external_servers,
    serialize_external_server,
    update_external_server,
)
from ..models import ApprovalRecord, ExternalMCPServer, MCPToolAuditLog, User
from ..services.audit_service import log_event
from ..services.temporal import signal_temporal_approval

router = APIRouter(prefix="/api/v1", tags=["mcp-integrations"])


def _require_admin_org(db: Session, user: User, x_org_id: Optional[str]):
    m = get_user_org_membership(user, db, x_org_id)
    if ROLE_RANK.get(m.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required.")
    return m


# ---------------------------------------------------------------------------
# Human Approval Records API
# ---------------------------------------------------------------------------


def _serialize_approval(r: ApprovalRecord) -> dict:
    return {
        "id": r.id,
        "organization_id": r.organization_id,
        "audit_id": r.audit_id,
        "finding_id": r.finding_id,
        "correction_id": r.correction_id,
        "approval_type": r.approval_type,
        "status": r.status,
        "revision_signature": r.revision_signature,
        "requested_by": r.requested_by,
        "decided_by": r.decided_by,
        "reason": r.reason,
        "decision_notes": r.decision_notes,
        "expires_at": r.expires_at.isoformat() if r.expires_at else None,
        "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/approvals")
def list_approvals(
    audit_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = get_user_org_membership(user, db, x_organization_id)
    expire_stale_approvals(db, m.organization_id, audit_id)
    q = db.query(ApprovalRecord).filter(ApprovalRecord.organization_id == m.organization_id)
    if audit_id:
        audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
        q = q.filter(ApprovalRecord.audit_id == audit.id)
    if status_filter:
        q = q.filter(ApprovalRecord.status == status_filter.strip().lower())
    rows = q.order_by(ApprovalRecord.created_at.desc()).all()
    db.commit()
    return {"items": [_serialize_approval(r) for r in rows], "total": len(rows)}


class ApprovalDecisionRequest(BaseModel):
    decision: str  # approve | reject
    notes: str = Field(default="", max_length=2000)


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.get(ApprovalRecord, approval_id)
    if not rec:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Approval record not found.")
    audit, _ = verify_audit_access(db, user, rec.audit_id, min_role="commercial_manager")

    expire_stale_approvals(db, audit.organization_id, audit.id)
    db.refresh(rec)
    if rec.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Approval is in '{rec.status}' state and cannot be decided.")

    current_sig = compute_audit_revision_signature(db, audit)
    if rec.revision_signature and rec.revision_signature != current_sig:
        rec.status = "superseded"
        db.commit()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Audit documents changed since approval was requested; request a fresh approval.",
        )

    decision = (payload.decision or "").strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "decision must be 'approve' or 'reject'.")

    now = datetime.now(timezone.utc)
    rec.status = "approved" if decision == "approve" else "rejected"
    rec.decided_by = user.id
    rec.decision_notes = payload.notes.strip()
    rec.decided_at = now
    log_event(
        db,
        audit.organization_id,
        audit.id,
        f"approval_{rec.status}",
        f"Approval {rec.id} ({rec.approval_type}) {rec.status} by {user.full_name or user.email}.",
        user,
    )
    db.commit()
    db.refresh(rec)
    if get_settings().TEMPORAL_ENABLED:
        await signal_temporal_approval(
            audit.id,
            rec.id,
            decision,
            user.id,
            payload.notes.strip(),
        )
    return _serialize_approval(rec)


# ---------------------------------------------------------------------------
# Outbound MCP Server Registry & Audit Logs (Admin/Owner Only)
# ---------------------------------------------------------------------------


class ExternalServerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    transport: str = "streamable_http"
    endpoint_url: str = Field(min_length=1, max_length=500)
    allowed_tools: List[str] = Field(default_factory=list)
    allowed_resources: List[str] = Field(default_factory=list)
    auth_type: str = "none"
    auth_header_name: str = "Authorization"
    credential_secret: str = ""
    timeout_seconds: float = 15.0
    allow_data_forwarding: bool = False
    enabled: bool = False


class ExternalServerUpdate(BaseModel):
    transport: Optional[str] = None
    endpoint_url: Optional[str] = None
    allowed_tools: Optional[List[str]] = None
    allowed_resources: Optional[List[str]] = None
    auth_type: Optional[str] = None
    auth_header_name: Optional[str] = None
    credential_secret: Optional[str] = None
    timeout_seconds: Optional[float] = None
    allow_data_forwarding: Optional[bool] = None
    enabled: Optional[bool] = None


@router.get("/mcp/servers")
def list_mcp_servers(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rows = list_external_servers(db, m.organization_id)
    return {"items": [serialize_external_server(r) for r in rows]}


@router.post("/mcp/servers", status_code=status.HTTP_201_CREATED)
def register_mcp_server(
    payload: ExternalServerCreate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rec = create_external_server(
        db,
        m.organization_id,
        user.id,
        name=payload.name,
        transport=payload.transport,
        endpoint_url=payload.endpoint_url,
        allowed_tools=payload.allowed_tools,
        allowed_resources=payload.allowed_resources,
        auth_type=payload.auth_type,
        auth_header_name=payload.auth_header_name,
        credential_secret=payload.credential_secret,
        timeout_seconds=payload.timeout_seconds,
        allow_data_forwarding=payload.allow_data_forwarding,
        enabled=payload.enabled,
    )
    return serialize_external_server(rec)


@router.patch("/mcp/servers/{server_id}")
def patch_mcp_server(
    server_id: str,
    payload: ExternalServerUpdate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rec = db.get(ExternalMCPServer, server_id)
    if not rec or rec.organization_id != m.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "External MCP server not found.")
    updated = update_external_server(db, rec, payload.model_dump(exclude_unset=True))
    return serialize_external_server(updated)


@router.delete("/mcp/servers/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mcp_server(
    server_id: str,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rec = db.get(ExternalMCPServer, server_id)
    if not rec or rec.organization_id != m.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "External MCP server not found.")
    db.delete(rec)
    db.commit()
    return None


@router.post("/mcp/servers/{server_id}/discover")
async def discover_mcp_server(
    server_id: str,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rec = db.get(ExternalMCPServer, server_id)
    if not rec or rec.organization_id != m.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "External MCP server not found.")
    return await discover_server_capabilities(db, rec)


@router.get("/mcp/audit-logs")
def list_mcp_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _require_admin_org(db, user, x_organization_id)
    rows = (
        db.query(MCPToolAuditLog)
        .filter(MCPToolAuditLog.organization_id == m.organization_id)
        .order_by(MCPToolAuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "correlation_id": r.correlation_id,
                "user_id": r.user_id,
                "tool_name": r.tool_name,
                "target_id": r.target_id,
                "action_category": r.action_category,
                "decision": r.decision,
                "status": r.status,
                "details": r.details,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }
