"""Finding analysis, multi-finding investigation, correction drafting/validation, approvals & notifications."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import Context

from ...database import SessionLocal
from ...models import ApprovalRecord, CorrectionDraft, Finding, FindingInvestigation, MCPOperationRecord
from ...services.audit_service import log_event
from ...services.discrepancy_ai import (
    investigate_audit_discrepancies_async,
    investigate_finding_async,
    serialize_investigation,
)
from ...services.notifications import send_n8n_notification
from ..auth import (
    MCPAuthenticationError,
    MCPAuthorizationError,
    MCPResourceNotFoundError,
    resolve_mcp_auth,
    safe_extract_headers,
    verify_mcp_audit,
    verify_mcp_finding,
)
from ..policy import (
    compute_audit_revision_signature,
    enforce_mcp_policy,
    extract_correlation_id,
    format_operation_envelope,
    get_idempotent_operation,
    record_mcp_audit_log,
    validate_active_approval,
)

logger = logging.getLogger("tradeloom.mcp.tools.findings")

CORRECTION_TYPES = {
    "text",
    "numeric",
    "date",
    "missing_information",
    "document_reissuance",
    "clarification_request",
    "manual_review",
}
APPROVAL_TYPES = {
    "correction_approval",
    "audit_revision",
    "notification_dispatch",
    "workflow_action",
}


def _sanitize_finding_summary(f: Finding) -> Dict[str, Any]:
    return {
        "id": f.id,
        "audit_id": f.audit_id,
        "category": f.category,
        "title": f.title,
        "severity": f.severity,
        "status": f.status,
        "rule_reference": f.rule_reference,
        "difference": f.difference,
        "suggested_action": f.suggested_action,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


def _sanitize_finding_detail(f: Finding) -> Dict[str, Any]:
    return {
        "id": f.id,
        "audit_id": f.audit_id,
        "category": f.category,
        "title": f.title,
        "description": f.description,
        "severity": f.severity,
        "status": f.status,
        "rule_reference": f.rule_reference,
        "related_documents": f.related_documents or [],
        "related_fields": f.related_fields or [],
        "expected_value": f.expected_value,
        "actual_value": f.actual_value,
        "difference": f.difference,
        "evidence": f.evidence or [],
        "suggested_action": f.suggested_action,
        "reviewer_notes": f.reviewer_notes,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


async def get_audit_findings_impl(
    audit_id: str,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve all compliance discrepancy findings for an authorized audit presentation."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_audit_findings")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_audit_findings", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)

        q = db.query(Finding).filter(Finding.audit_id == audit.id)
        if severity:
            q = q.filter(Finding.severity == severity.lower().strip())
        if status:
            q = q.filter(Finding.status == status.lower().strip())
        if category:
            q = q.filter(Finding.category == category.lower().strip())

        findings = q.order_by(Finding.created_at.asc()).all()
        record_mcp_audit_log(
            tool_name="get_audit_findings",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )

        return {
            "status": "success",
            "audit_id": audit.id,
            "total": len(findings),
            "findings": [_sanitize_finding_summary(f) for f in findings],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="get_audit_findings",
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
        logger.exception("Unexpected error in get_audit_findings: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to list audit findings."}
    finally:
        db.close()


async def get_finding_details_impl(
    finding_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve full details, expected vs actual values, and verified supporting evidence for a finding."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_finding_details")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_finding_details", membership, user_id)

        finding, audit, _ = verify_mcp_finding(db, user, finding_id, min_role="viewer", expected_org_id=org_id)

        latest_inv = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .order_by(FindingInvestigation.created_at.desc())
            .first()
        )

        detail = _sanitize_finding_detail(finding)
        record_mcp_audit_log(
            tool_name="get_finding_details",
            user_id=user_id,
            org_id=org_id,
            target_id=finding.id,
            status="success",
            correlation_id=corr_id,
        )

        return {
            "status": "success",
            "finding": detail,
            "latest_ai_investigation": serialize_investigation(latest_inv) if latest_inv else None,
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="get_finding_details",
            user_id=user_id,
            org_id=org_id,
            target_id=finding_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_finding_details: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to retrieve finding details."}
    finally:
        db.close()


async def get_investigation_history_impl(
    finding_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve historical AI investigation runs and verification traces for a finding."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_investigation_history")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_investigation_history", membership, user_id)

        finding, _, _ = verify_mcp_finding(db, user, finding_id, min_role="viewer", expected_org_id=org_id)
        invs = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .order_by(FindingInvestigation.created_at.desc())
            .all()
        )
        record_mcp_audit_log(
            tool_name="get_investigation_history",
            user_id=user_id,
            org_id=org_id,
            target_id=finding.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "finding_id": finding.id,
            "total": len(invs),
            "investigations": [serialize_investigation(i).model_dump() for i in invs],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def investigate_finding_impl(
    finding_id: str,
    force: bool = False,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Execute Pydantic AI discrepancy investigation for an authorized finding."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="investigate_finding")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("investigate_finding", membership, user_id)

        finding, audit, _ = verify_mcp_finding(db, user, finding_id, min_role="auditor", expected_org_id=org_id)

        inv = await investigate_finding_async(db, finding.id, user, force=force)
        serialized_inv = serialize_investigation(inv)

        record_mcp_audit_log(
            tool_name="investigate_finding",
            user_id=user_id,
            org_id=org_id,
            target_id=finding.id,
            status="success",
            correlation_id=corr_id,
        )

        return {
            "status": "success",
            "compliance_authority_notice": (
                "COMPLIANCE AUTHORITY NOTICE: Compliance decisions and finding verdicts are governed solely by "
                "the deterministic UCP 600 / ISBP 821 verification engine. The AI investigation provides explanatory "
                "diagnostics and review guidance; it cannot approve, reject, or modify finding severity or status."
            ),
            "deterministic_finding": {
                "finding_id": finding.id,
                "category": finding.category,
                "severity": finding.severity,
                "status": finding.status,
                "rule_reference": finding.rule_reference,
                "expected_value": finding.expected_value,
                "actual_value": finding.actual_value,
                "difference": finding.difference,
            },
            "ai_investigation": serialized_inv,
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="investigate_finding",
            user_id=user_id,
            org_id=org_id,
            target_id=finding_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in investigate_finding: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to run AI investigation."}
    finally:
        db.close()


async def investigate_multiple_findings_impl(
    audit_id: str,
    severities: Optional[List[str]] = None,
    force: bool = False,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Run batch discrepancy investigations across eligible findings in an audit with operation tracking."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="investigate_multiple_findings")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("investigate_multiple_findings", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "investigate_multiple_findings", idempotency_key)
        if existing:
            return existing.result_payload

        sev_list = [s.strip().lower() for s in severities] if severities else ["critical", "high"]
        batch = await investigate_audit_discrepancies_async(db, audit.id, user, severities=sev_list, force=force)
        now = datetime.now(timezone.utc)
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="investigate_multiple_findings",
            action_name="investigate_batch",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="completed",
            completed_at=now,
            request_payload={"audit_id": audit.id, "severities": sev_list},
        )
        db.add(op)
        db.commit()
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="Inspect individual findings via get_finding_details or request_human_approval where needed.",
            resource_refs={"audit_id": audit.id, "investigated_count": batch.investigated_count},
            extra={"batch_summary": batch.model_dump()},
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="investigate_multiple_findings",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="investigate_multiple_findings",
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


async def draft_correction_impl(
    finding_id: str,
    proposed_value: str,
    explanation: str = "",
    correction_type: str = "text",
    document_type: str = "",
    target_field: str = "",
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Create a CorrectionDraft in 'draft' status only (drafting never approves a correction)."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="draft_correction")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("draft_correction", membership, user_id)

        finding, audit, _ = verify_mcp_finding(db, user, finding_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "draft_correction", idempotency_key)
        if existing:
            return existing.result_payload

        if correction_type not in CORRECTION_TYPES:
            raise MCPAuthorizationError(f"Invalid correction_type '{correction_type}'.")
        if not proposed_value or not proposed_value.strip():
            raise MCPAuthorizationError("proposed_value must not be empty.")

        resolved_field = target_field.strip() or (
            finding.related_fields[0] if isinstance(finding.related_fields, list) and finding.related_fields else ""
        )
        draft = CorrectionDraft(
            audit_id=audit.id,
            finding_id=finding.id,
            document_type=document_type.strip(),
            target_field=resolved_field,
            correction_type=correction_type,
            original_value=finding.actual_value or "",
            proposed_value=proposed_value.strip(),
            explanation=explanation.strip(),
            status="draft",  # Always starts as draft; approval requires authorized human decision
            created_by=user.id,
            approved_by=None,
        )
        db.add(draft)
        db.flush()

        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="draft_correction",
            action_name="draft_correction",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="completed",
            completed_at=datetime.now(timezone.utc),
            request_payload={"finding_id": finding.id, "correction_id": draft.id},
        )
        db.add(op)
        log_event(db, org_id, audit.id, "mcp_correction_drafted", f"Correction draft {draft.id} created via MCP.", user)
        db.commit()
        db.refresh(draft)
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="Run validate_correction or request_human_approval before any commercial_manager/owner can approve.",
            resource_refs={"audit_id": audit.id, "finding_id": finding.id, "correction_id": draft.id},
            extra={
                "correction": {
                    "id": draft.id,
                    "status": draft.status,
                    "target_field": draft.target_field,
                    "original_value": draft.original_value,
                    "proposed_value": draft.proposed_value,
                    "approved_by": None,
                }
            },
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="draft_correction",
            user_id=user_id,
            org_id=org_id,
            target_id=draft.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="draft_correction",
            user_id=user_id,
            org_id=org_id,
            target_id=finding_id,
            status="error",
            decision="denied",
            correlation_id=corr_id,
            details=str(err),
        )
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def validate_correction_impl(
    correction_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Validate a CorrectionDraft against finding status, expected value, and UCP 600 governance rules."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="validate_correction")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("validate_correction", membership, user_id)

        draft = db.get(CorrectionDraft, correction_id)
        if not draft:
            raise MCPResourceNotFoundError(f"Correction '{correction_id}' not found.")
        audit, _ = verify_mcp_audit(db, user, draft.audit_id, min_role="auditor", expected_org_id=org_id)
        finding = db.get(Finding, draft.finding_id)
        if not finding:
            raise MCPResourceNotFoundError("Associated finding not found.")

        warnings: List[str] = []
        if not draft.proposed_value.strip():
            warnings.append("proposed_value is blank.")
        if draft.proposed_value.strip() == (draft.original_value or "").strip():
            warnings.append("proposed_value is identical to original_value.")
        if finding.status in ("waived", "closed", "false_positive"):
            warnings.append(f"Parent finding is already in terminal/waived status '{finding.status}'.")
        matches_expected = bool(
            finding.expected_value
            and draft.proposed_value.strip().lower() == finding.expected_value.strip().lower()
        )
        is_valid = len(warnings) == 0

        record_mcp_audit_log(
            tool_name="validate_correction",
            user_id=user_id,
            org_id=org_id,
            target_id=draft.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "correction_id": draft.id,
            "audit_id": audit.id,
            "finding_id": finding.id,
            "correction_status": draft.status,
            "is_valid": is_valid,
            "matches_deterministic_expected": matches_expected,
            "warnings": warnings,
            "next_action": "Invoke request_human_approval if validation passes." if is_valid else "Revise correction draft.",
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def request_human_approval_impl(
    audit_id: str,
    approval_type: str = "correction_approval",
    reason: str = "Human sign-off requested by MCP agent",
    finding_id: Optional[str] = None,
    correction_id: Optional[str] = None,
    ttl_hours: int = 24,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Create a persisted revision-bound human approval request (status='pending')."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="request_human_approval")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("request_human_approval", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "request_human_approval", idempotency_key)
        if existing:
            return existing.result_payload

        if approval_type not in APPROVAL_TYPES:
            raise MCPAuthorizationError(f"Unsupported approval_type '{approval_type}'.")

        if finding_id:
            f, _, _ = verify_mcp_finding(db, user, finding_id, min_role="auditor", expected_org_id=org_id)
            if f.audit_id != audit.id:
                raise MCPAuthorizationError("Finding does not belong to target audit.")
        if correction_id:
            corr = db.get(CorrectionDraft, correction_id)
            if not corr or corr.audit_id != audit.id:
                raise MCPResourceNotFoundError(f"Correction '{correction_id}' not found on audit.")

        # Supersede prior pending approvals on the same target to prevent ambiguity
        q_sup = db.query(ApprovalRecord).filter(
            ApprovalRecord.organization_id == org_id,
            ApprovalRecord.audit_id == audit.id,
            ApprovalRecord.approval_type == approval_type,
            ApprovalRecord.status == "pending",
        )
        if correction_id:
            q_sup = q_sup.filter(ApprovalRecord.correction_id == correction_id)
        elif finding_id:
            q_sup = q_sup.filter(ApprovalRecord.finding_id == finding_id)
        q_sup.update({"status": "superseded"}, synchronize_session=False)

        now = datetime.now(timezone.utc)
        bounded_ttl = max(1, min(168, int(ttl_hours)))
        sig = compute_audit_revision_signature(db, audit)
        approval = ApprovalRecord(
            organization_id=org_id,
            audit_id=audit.id,
            finding_id=finding_id,
            correction_id=correction_id,
            approval_type=approval_type,
            status="pending",
            revision_signature=sig,
            requested_by=user.id,
            reason=reason.strip(),
            expires_at=now + timedelta(hours=bounded_ttl),
            metadata_json={"correlation_id": corr_id},
        )
        db.add(approval)
        db.flush()

        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="request_human_approval",
            action_name="request_approval",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="waiting_for_approval",
            request_payload={"approval_id": approval.id, "approval_type": approval_type},
        )
        db.add(op)
        log_event(
            db,
            org_id,
            audit.id,
            "human_approval_requested",
            f"Approval {approval.id} ({approval_type}) requested via MCP.",
            user,
        )
        db.commit()
        db.refresh(approval)
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="An authorized reviewer (commercial_manager+) must approve via POST /api/v1/approvals/{approval_id}/decision.",
            resource_refs={
                "audit_id": audit.id,
                "approval_id": approval.id,
                "revision_signature": sig,
            },
            extra={
                "approval_id": approval.id,
                "approval_status": approval.status,
                "revision_signature": sig,
                "expires_at": approval.expires_at.isoformat() if approval.expires_at else None,
            },
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="request_human_approval",
            user_id=user_id,
            org_id=org_id,
            target_id=approval.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="request_human_approval",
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


async def trigger_approved_notification_impl(
    audit_id: str,
    approval_id: str,
    event_type: str = "audit.approved_notification",
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Dispatch an external notification ONLY with a valid, non-expired, non-superseded human ApprovalRecord."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="trigger_approved_notification")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("trigger_approved_notification", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="commercial_manager", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "trigger_approved_notification", idempotency_key)
        if existing:
            return existing.result_payload

        approval = validate_active_approval(
            db,
            approval_id=approval_id,
            organization_id=org_id,
            audit=audit,
        )

        notif_log = send_n8n_notification(
            db=db,
            organization_id=org_id,
            audit_id=audit.id,
            event_type=event_type,
        )
        now = datetime.now(timezone.utc)
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="trigger_approved_notification",
            action_name="trigger_notification",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="completed",
            completed_at=now,
            request_payload={"approval_id": approval.id, "event_type": event_type},
        )
        db.add(op)
        log_event(
            db,
            org_id,
            audit.id,
            "approved_notification_triggered",
            f"Notification triggered under approval {approval.id} (status={notif_log.status}).",
            user,
        )
        db.commit()
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="Inspect notification delivery log in /api/v1/notifications.",
            resource_refs={"audit_id": audit.id, "approval_id": approval.id, "notification_log_id": notif_log.id},
            extra={
                "notification_status": notif_log.status,
                "approved_by": approval.decided_by,
                "event_type": event_type,
            },
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="trigger_approved_notification",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="trigger_approved_notification",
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
