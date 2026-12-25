"""Workflow execution, status, history, retry, cancel, and approval-queue MCP tools."""
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from mcp.server.mcpserver import Context

from ...config import get_settings
from ...database import SessionLocal
from ...models import ApprovalRecord, Audit, AuditEvent, Document, MCPOperationRecord
from ...services.audit_service import log_event, run_audit_pipeline
from ...services.temporal.client import (
    get_temporal_client,
    get_workflow_progress,
    start_temporal_document_workflow,
)
from ..auth import (
    MCPAuthenticationError,
    MCPAuthorizationError,
    MCPResourceNotFoundError,
    resolve_mcp_auth,
    safe_extract_headers,
    verify_mcp_audit,
)
from ..policy import (
    enforce_mcp_policy,
    expire_stale_approvals,
    extract_correlation_id,
    format_operation_envelope,
    get_idempotent_operation,
    record_mcp_audit_log,
)

logger = logging.getLogger("tradeloom.mcp.tools.workflow")


def _spawn_background_audit(audit_id: str, org_id: str, actor_id: str, op_id: str) -> None:
    """Execute pipeline asynchronously on a background thread so MCP calls never block."""
    def _runner():
        bg_db = SessionLocal()
        try:
            audit_obj = bg_db.get(Audit, audit_id)
            op_obj = bg_db.get(MCPOperationRecord, op_id)
            if not audit_obj or audit_obj.organization_id != org_id:
                if op_obj:
                    op_obj.status = "failed"
                    op_obj.error_message = "Audit not found for background execution."
                    bg_db.commit()
                return
            from ...models import User
            actor_obj = bg_db.get(User, actor_id) if actor_id else None
            if op_obj:
                op_obj.status = "running"
                bg_db.commit()
            run_audit_pipeline(bg_db, audit_obj, actor_obj)
            if op_obj:
                op_obj = bg_db.get(MCPOperationRecord, op_id)
                if op_obj:
                    op_obj.status = "completed"
                    op_obj.completed_at = datetime.now(timezone.utc)
                    op_obj.result_payload = {"audit_status": audit_obj.status}
                    bg_db.commit()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Background MCP audit pipeline failed for %s: %s", audit_id, exc)
            op_obj = bg_db.get(MCPOperationRecord, op_id)
            if op_obj:
                op_obj.status = "failed"
                op_obj.error_message = str(exc)[:500]
                op_obj.completed_at = datetime.now(timezone.utc)
                bg_db.commit()
        finally:
            bg_db.close()

    t = threading.Thread(target=_runner, daemon=True, name=f"mcp-audit-{audit_id[:8]}")
    t.start()


async def start_audit_workflow_impl(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Start an asynchronous audit workflow (Temporal when enabled, or non-blocking background job)."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="start_audit_workflow")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("start_audit_workflow", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)

        existing_op = get_idempotent_operation(db, org_id, "start_audit_workflow", idempotency_key)
        if existing_op:
            record_mcp_audit_log(
                tool_name="start_audit_workflow",
                user_id=user_id,
                org_id=org_id,
                target_id=audit.id,
                status="idempotent_replay",
                correlation_id=corr_id,
            )
            return existing_op.result_payload or format_operation_envelope(
                existing_op,
                next_action="Poll get_workflow_status with audit_id.",
                resource_refs={"audit_id": audit.id},
            )

        doc_count = db.query(Document).filter(Document.audit_id == audit.id).count()
        if doc_count == 0:
            raise MCPAuthorizationError("Upload at least one document before starting an audit workflow.")
        if audit.status == "auditing":
            raise MCPAuthorizationError("Audit workflow is already running.")

        workflow_id = f"tradeloom-audit-{audit.id}"
        audit.status = "auditing"
        audit.error_message = ""
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="start_audit_workflow",
            action_name="start_workflow",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=workflow_id,
            status="pending",
            request_payload={"audit_id": audit.id},
        )
        db.add(op)
        log_event(db, org_id, audit.id, "mcp_workflow_started", f"Audit workflow initiated via MCP ({op.id}).", user)
        db.commit()
        db.refresh(op)

        settings = get_settings()
        dispatched_mode = "background"
        if settings.TEMPORAL_ENABLED:
            try:
                t_res = await start_temporal_document_workflow(audit.id, org_id, user.id)
                dispatched_mode = "temporal"
                op.workflow_id = t_res.get("workflow_id", workflow_id)
                op.status = "running"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Temporal dispatch failed in MCP tool, falling back to background job: %s", exc)
                _spawn_background_audit(audit.id, org_id, user.id, op.id)
        else:
            _spawn_background_audit(audit.id, org_id, user.id, op.id)

        response = format_operation_envelope(
            op,
            next_action="Poll get_workflow_status(audit_id=...) or get_audit_status(audit_id=...) to monitor completion.",
            resource_refs={"audit_id": audit.id, "findings": f"audit:{audit.id}:findings"},
            extra={"dispatch_mode": dispatched_mode},
        )
        op.result_payload = response
        db.commit()

        record_mcp_audit_log(
            tool_name="start_audit_workflow",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
            details=f"op={op.id} mode={dispatched_mode}",
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="start_audit_workflow",
            user_id=user_id,
            org_id=org_id,
            target_id=audit_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in start_audit_workflow: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to start audit workflow."}
    finally:
        db.close()


async def get_workflow_status_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve current workflow execution stage, Temporal progress (if enabled), and latest MCP operation."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_workflow_status")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_workflow_status", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
        latest_op = (
            db.query(MCPOperationRecord)
            .filter(MCPOperationRecord.audit_id == audit.id, MCPOperationRecord.organization_id == org_id)
            .order_by(MCPOperationRecord.created_at.desc())
            .first()
        )
        temporal_progress = None
        if get_settings().TEMPORAL_ENABLED:
            temporal_progress = await get_workflow_progress(audit.id)

        expire_stale_approvals(db, org_id, audit.id)
        pending_approvals = (
            db.query(ApprovalRecord)
            .filter(ApprovalRecord.audit_id == audit.id, ApprovalRecord.status == "pending")
            .count()
        )

        record_mcp_audit_log(
            tool_name="get_workflow_status",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "operation_id": latest_op.id if latest_op else None,
            "audit_id": audit.id,
            "workflow_id": (latest_op.workflow_id if latest_op else f"tradeloom-audit-{audit.id}"),
            "status": latest_op.status if latest_op else audit.status,
            "audit_status": audit.status,
            "pending_approvals_count": pending_approvals,
            "temporal_progress": temporal_progress,
            "created_at": latest_op.created_at.isoformat() if latest_op and latest_op.created_at else None,
            "next_action": "Review findings via get_audit_findings or resolve pending approvals."
            if audit.status in ("completed", "review_required")
            else "Wait for processing completion.",
            "resource_refs": {"audit_id": audit.id},
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="get_workflow_status",
            user_id=user_id,
            org_id=org_id,
            target_id=audit_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_workflow_status: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to retrieve workflow status."}
    finally:
        db.close()


async def get_workflow_history_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve chronological workflow operations and audit events for an authorized audit."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_workflow_history")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_workflow_history", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
        ops = (
            db.query(MCPOperationRecord)
            .filter(MCPOperationRecord.audit_id == audit.id, MCPOperationRecord.organization_id == org_id)
            .order_by(MCPOperationRecord.created_at.desc())
            .all()
        )
        events = (
            db.query(AuditEvent)
            .filter(AuditEvent.audit_id == audit.id, AuditEvent.organization_id == org_id)
            .order_by(AuditEvent.created_at.asc())
            .all()
        )
        record_mcp_audit_log(
            tool_name="get_workflow_history",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "audit_id": audit.id,
            "operations": [
                {
                    "operation_id": o.id,
                    "tool_name": o.tool_name,
                    "action_name": o.action_name,
                    "workflow_id": o.workflow_id,
                    "status": o.status,
                    "error_message": o.error_message,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                    "completed_at": o.completed_at.isoformat() if o.completed_at else None,
                }
                for o in ops
            ],
            "events": [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "message": e.message,
                    "actor_name": e.actor_name,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in events
            ],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def retry_failed_stage_impl(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retry a failed audit workflow stage cleanly without duplicating side effects."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="retry_failed_stage")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("retry_failed_stage", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing_op = get_idempotent_operation(db, org_id, "retry_failed_stage", idempotency_key)
        if existing_op:
            return existing_op.result_payload

        failed_op = (
            db.query(MCPOperationRecord)
            .filter(
                MCPOperationRecord.audit_id == audit.id,
                MCPOperationRecord.organization_id == org_id,
                MCPOperationRecord.status == "failed",
            )
            .first()
        )
        if audit.status != "failed" and not failed_op:
            raise MCPAuthorizationError(
                f"Audit '{audit.id}' is in status '{audit.status}' with no failed workflow stage to retry."
            )

        audit.status = "auditing"
        audit.error_message = ""
        workflow_id = f"tradeloom-audit-{audit.id}"
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="retry_failed_stage",
            action_name="retry_stage",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=workflow_id,
            status="pending",
            request_payload={"audit_id": audit.id},
        )
        db.add(op)
        log_event(db, org_id, audit.id, "mcp_workflow_retried", f"Retry triggered via MCP ({op.id}).", user)
        db.commit()
        db.refresh(op)

        if get_settings().TEMPORAL_ENABLED:
            try:
                t_res = await start_temporal_document_workflow(audit.id, org_id, user.id)
                op.workflow_id = t_res.get("workflow_id", workflow_id)
                op.status = "running"
            except Exception:  # noqa: BLE001
                _spawn_background_audit(audit.id, org_id, user.id, op.id)
        else:
            _spawn_background_audit(audit.id, org_id, user.id, op.id)

        response = format_operation_envelope(
            op,
            next_action="Poll get_workflow_status(audit_id=...) to confirm recovery.",
            resource_refs={"audit_id": audit.id},
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="retry_failed_stage",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="retry_failed_stage",
            user_id=user_id,
            org_id=org_id,
            target_id=audit_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def cancel_eligible_workflow_impl(
    audit_id: str,
    reason: str = "Cancelled by authorized operator",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Cancel an in-flight audit workflow (commercial_manager+ required)."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="cancel_eligible_workflow")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("cancel_eligible_workflow", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="commercial_manager", expected_org_id=org_id)
        active_ops = (
            db.query(MCPOperationRecord)
            .filter(
                MCPOperationRecord.audit_id == audit.id,
                MCPOperationRecord.organization_id == org_id,
                MCPOperationRecord.status.in_(["pending", "running", "waiting_for_approval"]),
            )
            .all()
        )
        if audit.status not in ("auditing", "processing") and not active_ops:
            raise MCPAuthorizationError(
                f"Audit '{audit.id}' is in status '{audit.status}' and is not eligible for cancellation."
            )

        temporal_cancelled = False
        if get_settings().TEMPORAL_ENABLED:
            try:
                tclient = await get_temporal_client()
                handle = tclient.get_workflow_handle(f"tradeloom-audit-{audit.id}")
                await handle.cancel()
                temporal_cancelled = True
            except Exception as exc:  # noqa: BLE001
                logger.warning("Temporal cancel skipped/unavailable for %s: %s", audit.id, exc)

        now = datetime.now(timezone.utc)
        for op in active_ops:
            op.status = "cancelled"
            op.error_message = reason[:500]
            op.completed_at = now

        if audit.status in ("auditing", "processing"):
            audit.status = "failed"
            audit.error_message = f"Workflow cancelled: {reason[:200]}"

        cancel_op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="cancel_eligible_workflow",
            action_name="cancel_workflow",
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="cancelled",
            completed_at=now,
            request_payload={"reason": reason},
        )
        db.add(cancel_op)
        log_event(db, org_id, audit.id, "mcp_workflow_cancelled", reason, user)
        db.commit()
        db.refresh(cancel_op)

        response = format_operation_envelope(
            cancel_op,
            next_action="Inspect get_workflow_history or retry_failed_stage if needed.",
            resource_refs={"audit_id": audit.id},
            extra={"temporal_cancelled": temporal_cancelled, "cancelled_operations": len(active_ops)},
        )
        record_mcp_audit_log(
            tool_name="cancel_eligible_workflow",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="cancel_eligible_workflow",
            user_id=user_id,
            org_id=org_id,
            target_id=audit_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def get_pending_approvals_impl(
    audit_id: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """List active pending human approval requests for an audit or entire authorized organization."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_pending_approvals")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_pending_approvals", membership, user_id)

        if audit_id:
            audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
            expire_stale_approvals(db, org_id, audit.id)
            rows = (
                db.query(ApprovalRecord)
                .filter(
                    ApprovalRecord.organization_id == org_id,
                    ApprovalRecord.audit_id == audit.id,
                    ApprovalRecord.status == "pending",
                )
                .order_by(ApprovalRecord.created_at.desc())
                .all()
            )
        else:
            expire_stale_approvals(db, org_id)
            rows = (
                db.query(ApprovalRecord)
                .filter(
                    ApprovalRecord.organization_id == org_id,
                    ApprovalRecord.status == "pending",
                )
                .order_by(ApprovalRecord.created_at.desc())
                .all()
            )

        record_mcp_audit_log(
            tool_name="get_pending_approvals",
            user_id=user_id,
            org_id=org_id,
            target_id=audit_id or org_id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "organization_id": org_id,
            "total": len(rows),
            "approvals": [
                {
                    "approval_id": r.id,
                    "audit_id": r.audit_id,
                    "finding_id": r.finding_id,
                    "correction_id": r.correction_id,
                    "approval_type": r.approval_type,
                    "revision_signature": r.revision_signature,
                    "requested_by": r.requested_by,
                    "reason": r.reason,
                    "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()
