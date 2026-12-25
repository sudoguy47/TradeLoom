"""Workflow Observability & Control API for Temporal & Background Executions."""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_user_org_membership, verify_audit_access
from ..mcp.policy import expire_stale_approvals
from ..models import ApprovalRecord, MCPOperationRecord, User, WorkflowExecution
from ..services.audit_service import log_event
from ..services.temporal import DocumentProcessingWorkflow, get_temporal_client, get_workflow_progress

router = APIRouter(prefix="/api/v1", tags=["workflows"])


def _serialize_workflow(rec: WorkflowExecution, pending_approvals: int = 0) -> dict:
    total = max(1, rec.total_stages or 10)
    idx = max(0, min(total, rec.stage_index or 0))
    progress_pct = 100 if rec.status == "completed" else round((idx / total) * 100)
    return {
        "id": rec.id,
        "organization_id": rec.organization_id,
        "audit_id": rec.audit_id,
        "workflow_id": rec.workflow_id,
        "run_id": rec.run_id,
        "workflow_version": rec.workflow_version,
        "orchestrator": rec.orchestrator,
        "status": rec.status,
        "current_stage": rec.current_stage,
        "stage_index": rec.stage_index,
        "total_stages": rec.total_stages,
        "progress_pct": progress_pct,
        "retry_count": rec.retry_count,
        "last_error": rec.last_error,
        "stage_timings": rec.stage_timings or [],
        "pending_approvals": pending_approvals,
        "started_at": rec.started_at.isoformat() if rec.started_at else None,
        "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


@router.get("/workflows")
def list_org_workflows(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List durable workflow executions for the active tenant organization."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    q = db.query(WorkflowExecution).filter(WorkflowExecution.organization_id == membership.organization_id)
    if status_filter:
        q = q.filter(WorkflowExecution.status == status_filter.strip().lower())
    rows = q.order_by(WorkflowExecution.started_at.desc()).limit(limit).all()
    return {"items": [_serialize_workflow(r) for r in rows], "total": len(rows)}


@router.get("/audits/{audit_id}/workflow")
async def get_audit_workflow(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Inspect current workflow progress, stage timings, retries, and pending approvals for an audit."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    expire_stale_approvals(db, audit.organization_id, audit.id)

    rec = (
        db.query(WorkflowExecution)
        .filter(WorkflowExecution.audit_id == audit.id, WorkflowExecution.organization_id == audit.organization_id)
        .order_by(WorkflowExecution.started_at.desc())
        .first()
    )
    pending_approvals = (
        db.query(ApprovalRecord)
        .filter(ApprovalRecord.audit_id == audit.id, ApprovalRecord.status == "pending")
        .order_by(ApprovalRecord.created_at.desc())
        .all()
    )

    live_temporal = None
    if get_settings().TEMPORAL_ENABLED:
        live_temporal = await get_workflow_progress(audit.id)

    return {
        "audit_id": audit.id,
        "audit_status": audit.status,
        "workflow": _serialize_workflow(rec, len(pending_approvals)) if rec else None,
        "live_temporal": live_temporal,
        "pending_approvals": [
            {
                "id": a.id,
                "approval_type": a.approval_type,
                "reason": a.reason,
                "expires_at": a.expires_at.isoformat() if a.expires_at else None,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in pending_approvals
        ],
    }


@router.get("/audits/{audit_id}/workflow/history")
def get_audit_workflow_history(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve full workflow execution history and MCP operations for an audit."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    runs = (
        db.query(WorkflowExecution)
        .filter(WorkflowExecution.audit_id == audit.id, WorkflowExecution.organization_id == audit.organization_id)
        .order_by(WorkflowExecution.started_at.desc())
        .all()
    )
    ops = (
        db.query(MCPOperationRecord)
        .filter(MCPOperationRecord.audit_id == audit.id, MCPOperationRecord.organization_id == audit.organization_id)
        .order_by(MCPOperationRecord.created_at.desc())
        .all()
    )
    return {
        "audit_id": audit.id,
        "executions": [_serialize_workflow(r) for r in runs],
        "mcp_operations": [
            {
                "id": o.id,
                "tool_name": o.tool_name,
                "status": o.status,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "completed_at": o.completed_at.isoformat() if o.completed_at else None,
            }
            for o in ops
        ],
    }


class CancelWorkflowRequest(BaseModel):
    reason: str = Field(default="Cancelled by manager", max_length=500)


@router.post("/audits/{audit_id}/workflow/cancel")
async def cancel_audit_workflow(
    audit_id: str,
    payload: Optional[CancelWorkflowRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Cancel an active or waiting workflow (commercial_manager+ required)."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="commercial_manager")
    reason = (payload.reason if payload else "Cancelled by manager").strip()

    rec = (
        db.query(WorkflowExecution)
        .filter(
            WorkflowExecution.audit_id == audit.id,
            WorkflowExecution.status.in_(["running", "waiting_for_approval"]),
        )
        .order_by(WorkflowExecution.started_at.desc())
        .first()
    )
    if not rec and audit.status not in ("auditing", "processing"):
        raise HTTPException(status.HTTP_409_CONFLICT, "No active or waiting workflow to cancel.")

    if get_settings().TEMPORAL_ENABLED:
        try:
            client = await get_temporal_client()
            handle = client.get_workflow_handle(f"tradeloom-audit-{audit.id}")
            await handle.signal(DocumentProcessingWorkflow.cancel_with_reason, args=[reason])
            await handle.cancel()
        except Exception:  # noqa: BLE001  # nosec B110
            pass

    now = datetime.now(timezone.utc)
    if rec:
        rec.status = "cancelled"
        rec.last_error = reason
        rec.completed_at = now
    audit.status = "failed"
    audit.error_message = reason
    log_event(db, audit.organization_id, audit.id, "workflow_cancelled", reason, user)
    db.commit()
    return {"ok": True, "audit_id": audit.id, "status": "cancelled"}
