"""Audit management, metadata, risk summary, report, and revision tools for MCP clients."""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from mcp.server.mcpserver import Context

from ...database import SessionLocal
from ...models import (
    ApprovalRecord,
    ComparisonResult,
    Document,
    Finding,
    MCPOperationRecord,
    Organization,
)
from ...services.audit_service import log_event
from ...services.reports import build_report_data, persist_report
from ..auth import (
    MCPAuthenticationError,
    MCPAuthorizationError,
    MCPResourceNotFoundError,
    resolve_mcp_auth,
    safe_extract_headers,
    verify_mcp_audit,
)
from ..policy import (
    compute_audit_revision_signature,
    enforce_mcp_policy,
    extract_correlation_id,
    format_operation_envelope,
    get_idempotent_operation,
    record_mcp_audit_log,
)
from .workflow_tools import _spawn_background_audit

logger = logging.getLogger("tradeloom.mcp.tools.audit")


async def get_audit_status_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve audit processing and verification status."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_audit_status")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_audit_status", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)

        doc_count = db.query(Document).filter(Document.audit_id == audit.id).count()
        findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
        finding_count = len(findings)
        unresolved_count = sum(1 for f in findings if f.status in ("open", "under_review", "confirmed"))
        checks_count = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).count()

        record_mcp_audit_log(
            tool_name="get_audit_status",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )

        return {
            "status": "success",
            "audit": {
                "id": audit.id,
                "reference": audit.reference,
                "lc_number": audit.lc_number,
                "status": audit.status,
                "applicant": audit.applicant,
                "beneficiary": audit.beneficiary,
                "currency": audit.currency,
                "transaction_type": audit.transaction_type,
                "description": audit.description,
                "documents_count": doc_count,
                "findings_count": finding_count,
                "unresolved_findings_count": unresolved_count,
                "deterministic_checks_evaluated": checks_count,
                "created_at": audit.created_at.isoformat() if audit.created_at else None,
                "completed_at": audit.completed_at.isoformat() if audit.completed_at else None,
                "error_message": audit.error_message if audit.error_message else None,
            },
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="get_audit_status",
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
        logger.exception("Unexpected error in get_audit_status: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to retrieve audit status."}
    finally:
        db.close()


async def get_document_metadata_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve metadata (type, version, sha256, page count, classification) for all documents in an audit."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_document_metadata")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_document_metadata", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
        docs = (
            db.query(Document)
            .filter(Document.audit_id == audit.id)
            .order_by(Document.created_at.asc())
            .all()
        )
        record_mcp_audit_log(
            tool_name="get_document_metadata",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "audit_id": audit.id,
            "revision_signature": compute_audit_revision_signature(db, audit),
            "total": len(docs),
            "documents": [
                {
                    "id": d.id,
                    "original_filename": d.original_filename,
                    "document_type": d.document_type,
                    "classification_confidence": d.classification_confidence,
                    "classification_status": d.classification_status,
                    "page_count": d.page_count,
                    "file_size": d.file_size,
                    "mime_type": d.mime_type,
                    "sha256": d.sha256,
                    "version": d.version,
                    "parent_document_id": d.parent_document_id,
                    "status": d.status,
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                }
                for d in docs
            ],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


def _build_risk_summary_dict(findings: list[Finding], checks: list[ComparisonResult]) -> Dict[str, Any]:
    by_sev: Dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0, "informational": 0}
    by_cat: Dict[str, int] = {}
    unresolved = 0
    for f in findings:
        sev = (f.severity or "medium").lower()
        by_sev[sev] = by_sev.get(sev, 0) + 1
        by_cat[f.category] = by_cat.get(f.category, 0) + 1
        if f.status in ("open", "under_review", "confirmed"):
            unresolved += 1

    penalty = (
        by_sev["critical"] * 25
        + by_sev["high"] * 12
        + by_sev["medium"] * 5
        + by_sev["low"] * 2
    )
    health_score = max(0, 100 - penalty)
    grade = "A" if health_score >= 85 else "B" if health_score >= 65 else "C"
    pass_count = sum(1 for c in checks if c.result == "pass")
    return {
        "health_score": health_score,
        "compliance_grade": grade,
        "total_findings": len(findings),
        "unresolved_findings": unresolved,
        "by_severity": by_sev,
        "by_category": by_cat,
        "checks_evaluated": len(checks),
        "checks_passed": pass_count,
        "human_review_recommended": by_sev["critical"] > 0 or by_sev["high"] > 0,
    }


async def get_risk_summary_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve deterministic risk metrics, severity breakdown, and compliance health score."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_risk_summary")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_risk_summary", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
        findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
        checks = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()

        record_mcp_audit_log(
            tool_name="get_risk_summary",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "audit_id": audit.id,
            "audit_status": audit.status,
            "risk_summary": _build_risk_summary_dict(findings, checks),
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def compare_audits_impl(
    primary_audit_id: str,
    secondary_audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Compare deterministic findings and risk posture across two authorized audits in the same organization."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="compare_audits")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("compare_audits", membership, user_id)

        primary, _ = verify_mcp_audit(db, user, primary_audit_id, min_role="viewer", expected_org_id=org_id)
        secondary, _ = verify_mcp_audit(db, user, secondary_audit_id, min_role="viewer", expected_org_id=org_id)

        p_findings = db.query(Finding).filter(Finding.audit_id == primary.id).all()
        s_findings = db.query(Finding).filter(Finding.audit_id == secondary.id).all()
        p_checks = db.query(ComparisonResult).filter(ComparisonResult.audit_id == primary.id).all()
        s_checks = db.query(ComparisonResult).filter(ComparisonResult.audit_id == secondary.id).all()

        p_titles = {f.title for f in p_findings}
        s_titles = {f.title for f in s_findings}

        p_risk = _build_risk_summary_dict(p_findings, p_checks)
        s_risk = _build_risk_summary_dict(s_findings, s_checks)

        record_mcp_audit_log(
            tool_name="compare_audits",
            user_id=user_id,
            org_id=org_id,
            target_id=f"{primary.id}:{secondary.id}",
            status="success",
            correlation_id=corr_id,
        )
        return {
            "status": "success",
            "primary_audit": {"id": primary.id, "reference": primary.reference, "risk": p_risk},
            "secondary_audit": {"id": secondary.id, "reference": secondary.reference, "risk": s_risk},
            "delta": {
                "health_score_diff": s_risk["health_score"] - p_risk["health_score"],
                "resolved_or_removed_findings": sorted(p_titles - s_titles),
                "new_or_added_findings": sorted(s_titles - p_titles),
                "persisting_findings": sorted(p_titles & s_titles),
            },
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def start_document_audit_impl(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Start non-blocking deterministic document verification for an audit presentation."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="start_document_audit")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("start_document_audit", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "start_document_audit", idempotency_key)
        if existing:
            return existing.result_payload or format_operation_envelope(
                existing,
                next_action="Poll get_audit_status(audit_id=...).",
                resource_refs={"audit_id": audit.id},
            )

        doc_count = db.query(Document).filter(Document.audit_id == audit.id).count()
        if doc_count == 0:
            raise MCPAuthorizationError("Upload at least one document before starting an audit.")
        if audit.status == "auditing":
            raise MCPAuthorizationError("Audit is already processing.")

        audit.status = "auditing"
        audit.error_message = ""
        workflow_id = f"tradeloom-audit-{audit.id}"
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="start_document_audit",
            action_name="run_audit",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=workflow_id,
            status="pending",
            request_payload={"audit_id": audit.id},
        )
        db.add(op)
        log_event(db, org_id, audit.id, "mcp_audit_started", f"Document audit started via MCP ({op.id}).", user)
        db.commit()
        db.refresh(op)

        _spawn_background_audit(audit.id, org_id, user.id, op.id)

        response = format_operation_envelope(
            op,
            next_action="Poll get_audit_status or get_workflow_status with audit_id.",
            resource_refs={"audit_id": audit.id, "documents_count": doc_count},
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="start_document_audit",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
            details=f"op={op.id}",
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="start_document_audit",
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


async def generate_audit_report_impl(
    audit_id: str,
    report_type: str = "full_discrepancy",
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Generate and persist a formal PDF + JSON compliance report for an audit."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="generate_audit_report")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("generate_audit_report", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "generate_audit_report", idempotency_key)
        if existing:
            return existing.result_payload

        org = db.get(Organization, audit.organization_id)
        if not org:
            raise MCPResourceNotFoundError("Organization record not found.")

        rec = persist_report(db, audit, org, user, report_type=report_type)
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="generate_audit_report",
            action_name="generate_report",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="completed",
            completed_at=datetime.now(timezone.utc),
            request_payload={"audit_id": audit.id, "report_type": report_type},
        )
        db.add(op)
        log_event(db, org_id, audit.id, "mcp_report_generated", f"Report v{rec.version} generated via MCP.", user)
        db.commit()
        db.refresh(rec)
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="Download report via /api/v1/reports/{report_id}/download or read get_verification_report.",
            resource_refs={"audit_id": audit.id, "report_id": rec.id, "version": rec.version},
            extra={"report_id": rec.id, "version": rec.version, "format": rec.format},
        )
        op.result_payload = response
        db.commit()

        record_mcp_audit_log(
            tool_name="generate_audit_report",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
            details=f"report={rec.id}",
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="generate_audit_report",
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


async def create_audit_revision_impl(
    audit_id: str,
    reason: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Record a tracked audit revision marker and supersede prior open approvals for safety."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="create_audit_revision")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("create_audit_revision", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="auditor", expected_org_id=org_id)
        existing = get_idempotent_operation(db, org_id, "create_audit_revision", idempotency_key)
        if existing:
            return existing.result_payload

        superseded = (
            db.query(ApprovalRecord)
            .filter(
                ApprovalRecord.audit_id == audit.id,
                ApprovalRecord.organization_id == org_id,
                ApprovalRecord.status.in_(["pending", "approved"]),
            )
            .update({"status": "superseded"}, synchronize_session=False)
        )
        sig = compute_audit_revision_signature(db, audit)
        now = datetime.now(timezone.utc)
        audit.status = "ready_for_audit"
        op = MCPOperationRecord(
            organization_id=org_id,
            audit_id=audit.id,
            actor_id=user.id,
            tool_name="create_audit_revision",
            action_name="create_revision",
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            correlation_id=corr_id,
            workflow_id=f"tradeloom-audit-{audit.id}",
            status="completed",
            completed_at=now,
            request_payload={"audit_id": audit.id, "reason": reason},
        )
        db.add(op)
        log_event(
            db,
            org_id,
            audit.id,
            "audit_revision_created",
            f"Revision created ({reason[:200]}); superseded {superseded} prior approval(s).",
            user,
            metadata={"revision_signature": sig, "superseded_approvals": superseded},
        )
        db.commit()
        db.refresh(op)

        response = format_operation_envelope(
            op,
            next_action="Upload updated documents if applicable and invoke start_document_audit.",
            resource_refs={"audit_id": audit.id, "revision_signature": sig},
            extra={"revision_signature": sig, "superseded_approvals": superseded},
        )
        op.result_payload = response
        db.commit()
        record_mcp_audit_log(
            tool_name="create_audit_revision",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )
        return response
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    finally:
        db.close()


async def get_verification_report_impl(
    audit_id: str,
    report_type: str = "full_discrepancy",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve the final verification report for an authorized audit presentation."""
    db = SessionLocal()
    user_id = None
    org_id = None
    headers = safe_extract_headers(ctx)
    corr_id = extract_correlation_id(headers)
    try:
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers, tool_name="get_verification_report")
        user_id = user.id
        org_id = membership.organization_id
        enforce_mcp_policy("get_verification_report", membership, user_id)

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer", expected_org_id=org_id)
        org = db.get(Organization, audit.organization_id)
        if not org:
            raise MCPResourceNotFoundError("Audit organization record not found.")

        if audit.status in ("draft", "uploading", "processing", "auditing"):
            return {
                "status": "pending",
                "message": f"Audit presentation {audit.reference} is currently in status '{audit.status}'. Final report generation requires completed processing.",
                "audit_id": audit.id,
                "current_status": audit.status,
            }

        report_payload = build_report_data(db, audit, org, user)
        record_mcp_audit_log(
            tool_name="get_verification_report",
            user_id=user_id,
            org_id=org_id,
            target_id=audit.id,
            status="success",
            correlation_id=corr_id,
        )

        return {
            "status": "success",
            "report_type": report_type,
            "report_data": report_payload,
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        record_mcp_audit_log(
            tool_name="get_verification_report",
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
        logger.exception("Unexpected error in get_verification_report: %s", exc)
        return {"status": "error", "error_type": "InternalError", "message": "Failed to compile verification report."}
    finally:
        db.close()
