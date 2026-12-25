"""Centralized MCP permission policy, revision-bound approvals, idempotency, and audit logging."""
import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional

from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..deps import ROLE_RANK, rate_limit
from ..models import ApprovalRecord, Audit, Document, MCPOperationRecord, MCPToolAuditLog, OrganizationMember
from .auth import MCPAuthorizationError, log_mcp_tool_call

logger = logging.getLogger("tradeloom.mcp.policy")


@dataclass(frozen=True)
class MCPToolPolicy:
    tool_name: str
    category: str  # read | action | workflow | external
    min_role: str  # viewer | auditor | commercial_manager | admin | owner
    rate_limit_calls: int = 60
    rate_limit_window_seconds: int = 60
    requires_human_approval: bool = False
    is_state_changing: bool = False
    # READ | WRITE | DESTRUCTIVE | SENSITIVE (see docs/MCP_INTEGRATION.md §5).
    # WRITE/DESTRUCTIVE/SENSITIVE-write tools require the PAT `write` scope.
    classification: str = "READ"

    def __post_init__(self):
        if self.classification == "READ" and (self.is_state_changing or self.requires_human_approval):
            object.__setattr__(self, "classification", "WRITE")


MCP_PERMISSION_POLICY: Dict[str, MCPToolPolicy] = {
    # Read-only tools
    "get_audit_status": MCPToolPolicy("get_audit_status", "read", "viewer", 120, 60),
    "get_audit_findings": MCPToolPolicy("get_audit_findings", "read", "viewer", 120, 60),
    "get_finding_details": MCPToolPolicy("get_finding_details", "read", "viewer", 120, 60),
    "get_document_metadata": MCPToolPolicy("get_document_metadata", "read", "viewer", 120, 60),
    "get_verification_report": MCPToolPolicy("get_verification_report", "read", "viewer", 60, 60),
    "get_risk_summary": MCPToolPolicy("get_risk_summary", "read", "viewer", 60, 60),
    "compare_audits": MCPToolPolicy("compare_audits", "read", "viewer", 60, 60),
    "get_investigation_history": MCPToolPolicy("get_investigation_history", "read", "viewer", 60, 60),
    "get_workflow_status": MCPToolPolicy("get_workflow_status", "workflow", "viewer", 120, 60),
    "get_workflow_history": MCPToolPolicy("get_workflow_history", "workflow", "viewer", 60, 60),
    "get_pending_approvals": MCPToolPolicy("get_pending_approvals", "workflow", "viewer", 60, 60),
    # Action tools
    "start_document_audit": MCPToolPolicy("start_document_audit", "action", "auditor", 20, 60, is_state_changing=True),
    "investigate_finding": MCPToolPolicy("investigate_finding", "action", "auditor", 30, 60, is_state_changing=True),
    "investigate_multiple_findings": MCPToolPolicy(
        "investigate_multiple_findings", "action", "auditor", 15, 60, is_state_changing=True
    ),
    "generate_audit_report": MCPToolPolicy("generate_audit_report", "action", "auditor", 20, 60, is_state_changing=True),
    "draft_correction": MCPToolPolicy("draft_correction", "action", "auditor", 30, 60, is_state_changing=True),
    "validate_correction": MCPToolPolicy("validate_correction", "read", "auditor", 60, 60),
    "request_human_approval": MCPToolPolicy("request_human_approval", "action", "auditor", 30, 60, is_state_changing=True),
    "create_audit_revision": MCPToolPolicy("create_audit_revision", "action", "auditor", 20, 60, is_state_changing=True),
    "trigger_approved_notification": MCPToolPolicy(
        "trigger_approved_notification",
        "action",
        "commercial_manager",
        15,
        60,
        requires_human_approval=True,
        is_state_changing=True,
    ),
    # Workflow tools
    "start_audit_workflow": MCPToolPolicy("start_audit_workflow", "workflow", "auditor", 20, 60, is_state_changing=True),
    "retry_failed_stage": MCPToolPolicy("retry_failed_stage", "workflow", "auditor", 20, 60, is_state_changing=True),
    "cancel_eligible_workflow": MCPToolPolicy(
        "cancel_eligible_workflow", "workflow", "commercial_manager", 20, 60, is_state_changing=True
    ),
    # Admin / external integration actions
    "configure_integrations": MCPToolPolicy("configure_integrations", "external", "admin", 20, 60, is_state_changing=True),
    # Remote operations tools (operations_tools.py; classifications per docs §5)
    "list_audits": MCPToolPolicy("list_audits", "read", "viewer", 120, 60),
    "list_transactions": MCPToolPolicy("list_transactions", "read", "viewer", 120, 60),
    "get_audit": MCPToolPolicy("get_audit", "read", "viewer", 120, 60),
    "get_transaction": MCPToolPolicy("get_transaction", "read", "viewer", 120, 60),
    "run_audit": MCPToolPolicy("run_audit", "action", "auditor", 20, 60, is_state_changing=True),
    "create_audit": MCPToolPolicy("create_audit", "action", "auditor", 30, 60, is_state_changing=True),
    "update_audit": MCPToolPolicy(
        "update_audit", "action", "commercial_manager", 30, 60, is_state_changing=True, classification="WRITE"
    ),
    "delete_audit": MCPToolPolicy(
        "delete_audit", "action", "admin", 10, 60,
        requires_human_approval=True, is_state_changing=True, classification="DESTRUCTIVE",
    ),
    "list_documents": MCPToolPolicy("list_documents", "read", "viewer", 120, 60),
    "get_document": MCPToolPolicy("get_document", "read", "viewer", 120, 60),
    "extract_document_fields": MCPToolPolicy("extract_document_fields", "read", "viewer", 60, 60, classification="SENSITIVE"),
    "process_document": MCPToolPolicy("process_document", "action", "auditor", 15, 60, is_state_changing=True),
    "upload_document": MCPToolPolicy("upload_document", "action", "auditor", 15, 60, is_state_changing=True),
    "list_discrepancies": MCPToolPolicy("list_discrepancies", "read", "viewer", 120, 60),
    "get_discrepancy_evidence": MCPToolPolicy("get_discrepancy_evidence", "read", "viewer", 120, 60, classification="SENSITIVE"),
    "suggest_resolution": MCPToolPolicy("suggest_resolution", "action", "auditor", 30, 60, is_state_changing=True),
    "update_discrepancy_status": MCPToolPolicy(
        "update_discrepancy_status", "action", "auditor", 30, 60,
        requires_human_approval=True, is_state_changing=True, classification="SENSITIVE",
    ),
    "get_audit_report": MCPToolPolicy("get_audit_report", "read", "viewer", 60, 60),
    "rewrite_audit_report": MCPToolPolicy("rewrite_audit_report", "action", "auditor", 20, 60, is_state_changing=True),
    "render_audit_report": MCPToolPolicy("render_audit_report", "action", "auditor", 20, 60, is_state_changing=True),
    "get_compliance_summary": MCPToolPolicy("get_compliance_summary", "read", "viewer", 60, 60),
    "export_audit_report": MCPToolPolicy("export_audit_report", "read", "viewer", 60, 60, classification="SENSITIVE"),
    "get_security_events": MCPToolPolicy("get_security_events", "read", "viewer", 60, 60, classification="SENSITIVE"),
    "get_login_history": MCPToolPolicy("get_login_history", "read", "viewer", 60, 60, classification="SENSITIVE"),
    "get_activity_logs": MCPToolPolicy("get_activity_logs", "read", "viewer", 60, 60, classification="SENSITIVE"),
    "get_user_permissions": MCPToolPolicy("get_user_permissions", "read", "viewer", 120, 60),
}


def get_tool_policy(tool_name: str) -> MCPToolPolicy:
    return MCP_PERMISSION_POLICY.get(
        tool_name,
        MCPToolPolicy(tool_name, "action", "admin", 30, 60, is_state_changing=True),
    )


def extract_correlation_id(headers: Optional[Mapping[str, str]] = None) -> str:
    if headers:
        cid = (
            headers.get("x-correlation-id")
            or headers.get("X-Correlation-ID")
            or headers.get("x-request-id")
            or headers.get("X-Request-ID")
        )
        if cid and cid.strip():
            return cid.strip()[:96]
    return str(uuid.uuid4())


def enforce_mcp_policy(
    tool_name: str,
    membership: OrganizationMember,
    user_id: str,
) -> MCPToolPolicy:
    """Enforce role rank and rate limit for an MCP tool call."""
    policy = get_tool_policy(tool_name)
    caller_rank = ROLE_RANK.get(membership.role, 0)
    required_rank = ROLE_RANK.get(policy.min_role, 5)
    if caller_rank < required_rank:
        raise MCPAuthorizationError(
            f"Insufficient role '{membership.role}' for '{tool_name}'. Required: {policy.min_role}."
        )
    try:
        from ..config import get_settings

        if (get_settings().RATE_LIMIT_BACKEND or "memory").lower() == "db":
            _db_rate_limit(membership.organization_id, user_id, tool_name, policy)
        else:
            rate_limit(
                f"mcp:{membership.organization_id}:{user_id}:{tool_name}",
                policy.rate_limit_calls,
                policy.rate_limit_window_seconds,
            )
    except MCPAuthorizationError:
        raise
    except Exception as exc:
        raise MCPAuthorizationError("Rate limit exceeded for MCP tool invocation.") from exc
    return policy


def _db_rate_limit(organization_id: str, user_id: str, tool_name: str, policy: MCPToolPolicy) -> None:
    """Shared (multi-instance) limiter backed by mcp_tool_audit_logs.

    Every MCP invocation persists an audit row, so counting rows for
    (org, user, tool) inside the window bounds the steady-state rate across
    instances sharing the database. Known limitation: calls that are in
    flight concurrently can both pass before either is logged (burst race),
    and calls whose execution crashed before logging are not counted.
    Use only when horizontal scaling requires shared state.
    """
    from datetime import timedelta

    # Naive UTC: matches SQLite DATETIME storage; on PostgreSQL the parameter is
    # interpreted in the session timezone (deployed UTC). Documented approximation.
    window_start = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=policy.rate_limit_window_seconds)
    db = SessionLocal()
    try:
        count = (
            db.query(MCPToolAuditLog)
            .filter(
                MCPToolAuditLog.organization_id == organization_id,
                MCPToolAuditLog.user_id == user_id,
                MCPToolAuditLog.tool_name == tool_name,
                MCPToolAuditLog.created_at >= window_start,
            )
            .count()
        )
    finally:
        db.close()
    if count >= policy.rate_limit_calls:
        raise MCPAuthorizationError("Rate limit exceeded for MCP tool invocation.")


def compute_audit_revision_signature(db: Session, audit: Audit) -> str:
    """Compute a deterministic fingerprint of all active document versions & sha256 hashes for an audit."""
    docs = (
        db.query(Document)
        .filter(Document.audit_id == audit.id)
        .order_by(Document.id.asc())
        .all()
    )
    parts = [f"audit:{audit.id}"]
    for d in docs:
        parts.append(f"{d.id}:v{d.version}:{d.sha256 or ''}:{d.document_type}")
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return digest[:32]


def as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def expire_stale_approvals(db: Session, organization_id: str, audit_id: Optional[str] = None) -> int:
    """Mark any pending approval past expires_at as expired."""
    now = datetime.now(timezone.utc)
    q = db.query(ApprovalRecord).filter(
        ApprovalRecord.organization_id == organization_id,
        ApprovalRecord.status == "pending",
        ApprovalRecord.expires_at.isnot(None),
    )
    if audit_id:
        q = q.filter(ApprovalRecord.audit_id == audit_id)
    updated = 0
    for rec in q.all():
        if rec.expires_at and as_utc(rec.expires_at) < now:
            rec.status = "expired"
            updated += 1
    if updated:
        db.flush()
    return updated


def validate_active_approval(
    db: Session,
    approval_id: str,
    organization_id: str,
    audit: Audit,
    expected_type: Optional[str] = None,
) -> ApprovalRecord:
    """Ensure approval exists, belongs to org/audit, is approved, non-expired, and matches current revision."""
    rec = db.get(ApprovalRecord, approval_id)
    if not rec or rec.organization_id != organization_id or rec.audit_id != audit.id:
        raise MCPAuthorizationError(f"Approval record '{approval_id}' not found for this audit.")
    if expected_type and rec.approval_type != expected_type:
        raise MCPAuthorizationError(
            f"Approval '{approval_id}' has type '{rec.approval_type}', expected '{expected_type}'."
        )
    if rec.status == "superseded":
        raise MCPAuthorizationError("Approval record has been superseded by a newer revision.")
    if rec.status == "expired":
        raise MCPAuthorizationError("Approval record has expired and cannot be reused.")
    if rec.expires_at and as_utc(rec.expires_at) < datetime.now(timezone.utc):
        rec.status = "expired"
        db.commit()
        raise MCPAuthorizationError("Approval record has expired and cannot be reused.")
    if rec.status != "approved":
        raise MCPAuthorizationError(
            f"Explicit human approval required (approval status is '{rec.status}')."
        )
    current_sig = compute_audit_revision_signature(db, audit)
    if rec.revision_signature and rec.revision_signature != current_sig:
        rec.status = "superseded"
        db.commit()
        raise MCPAuthorizationError(
            "Approval revision mismatch: audit documents changed after approval was granted."
        )
    return rec


def get_idempotent_operation(
    db: Session,
    organization_id: str,
    tool_name: str,
    idempotency_key: Optional[str],
) -> Optional[MCPOperationRecord]:
    if not idempotency_key or not idempotency_key.strip():
        return None
    return (
        db.query(MCPOperationRecord)
        .filter(
            MCPOperationRecord.organization_id == organization_id,
            MCPOperationRecord.tool_name == tool_name,
            MCPOperationRecord.idempotency_key == idempotency_key.strip(),
        )
        .first()
    )


def format_operation_envelope(
    op: MCPOperationRecord,
    next_action: str,
    resource_refs: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "operation_id": op.id,
        "audit_id": op.audit_id,
        "workflow_id": op.workflow_id,
        "status": op.status,
        "created_at": op.created_at.isoformat() if op.created_at else None,
        "next_action": next_action,
        "resource_refs": resource_refs or {},
        "correlation_id": op.correlation_id,
    }
    if extra:
        payload.update(extra)
    return payload


def record_mcp_audit_log(
    *,
    tool_name: str,
    user_id: Optional[str],
    org_id: Optional[str],
    target_id: Optional[str],
    status: str,
    decision: str = "allowed",
    correlation_id: str = "",
    details: Optional[str] = None,
    db: Optional[Session] = None,
) -> None:
    """Emit structured MCP audit log + persist MCPToolAuditLog safely."""
    log_mcp_tool_call(tool_name, user_id, org_id, target_id, status, details)
    policy = get_tool_policy(tool_name)
    own_session = False
    session = db
    if session is None:
        session = SessionLocal()
        own_session = True
    try:
        session.add(
            MCPToolAuditLog(
                correlation_id=correlation_id,
                organization_id=org_id,
                user_id=user_id,
                tool_name=tool_name,
                target_id=target_id,
                action_category=policy.category,
                decision=decision,
                status=status,
                details=(details or "")[:1000],
            )
        )
        session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not persist MCPToolAuditLog entry: %s", exc)
        session.rollback()
    finally:
        if own_session:
            session.close()
