"""Finding analysis and Pydantic AI investigation tools for MCP clients."""
import logging
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import Context

from ...database import SessionLocal
from ...models import Finding, FindingInvestigation
from ...services.discrepancy_ai import (
    investigate_finding_async,
    serialize_investigation,
)
from ..auth import (
    MCPAuthenticationError,
    MCPAuthorizationError,
    MCPResourceNotFoundError,
    log_mcp_tool_call,
    resolve_mcp_auth,
    safe_extract_headers,
    verify_mcp_audit,
    verify_mcp_finding,
)

logger = logging.getLogger("tradeloom.mcp.tools.findings")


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
    """Retrieve all compliance discrepancy findings for an authorized audit presentation.

    Parameters:
      audit_id: Identifier of the presentation audit.
      severity: Filter by severity (critical, high, medium, low, informational).
      status: Filter by status (open, under_review, confirmed, resolved, waived, closed).
      category: Filter by category (financial, goods, party, dates, required_document, etc.).
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    db = SessionLocal()
    user_id = None
    org_id = None
    try:
        headers = safe_extract_headers(ctx)
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers)
        user_id = user.id
        org_id = membership.organization_id

        audit, _ = verify_mcp_audit(db, user, audit_id, min_role="viewer")

        q = db.query(Finding).filter(Finding.audit_id == audit.id)
        if severity:
            q = q.filter(Finding.severity == severity.lower().strip())
        if status:
            q = q.filter(Finding.status == status.lower().strip())
        if category:
            q = q.filter(Finding.category == category.lower().strip())

        findings = q.order_by(Finding.created_at.asc()).all()
        log_mcp_tool_call("get_audit_findings", user_id, org_id, audit.id, "success")

        return {
            "status": "success",
            "audit_id": audit.id,
            "total": len(findings),
            "findings": [_sanitize_finding_summary(f) for f in findings],
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        log_mcp_tool_call("get_audit_findings", user_id, org_id, audit_id, "error", str(err))
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_audit_findings: %s", exc)
        log_mcp_tool_call("get_audit_findings", user_id, org_id, audit_id, "error", "Internal server error")
        return {"status": "error", "error_type": "InternalError", "message": "Failed to list audit findings."}
    finally:
        db.close()


async def get_finding_details_impl(
    finding_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve full details, expected vs actual values, and verified supporting evidence for a finding.

    Parameters:
      finding_id: Identifier of the compliance discrepancy finding.
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    db = SessionLocal()
    user_id = None
    org_id = None
    try:
        headers = safe_extract_headers(ctx)
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers)
        user_id = user.id
        org_id = membership.organization_id

        finding, audit, _ = verify_mcp_finding(db, user, finding_id, min_role="viewer")

        # Check if an existing AI investigation is attached
        latest_inv = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .order_by(FindingInvestigation.created_at.desc())
            .first()
        )

        detail = _sanitize_finding_detail(finding)
        log_mcp_tool_call("get_finding_details", user_id, org_id, finding.id, "success")

        return {
            "status": "success",
            "finding": detail,
            "latest_ai_investigation": serialize_investigation(latest_inv) if latest_inv else None,
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        log_mcp_tool_call("get_finding_details", user_id, org_id, finding_id, "error", str(err))
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_finding_details: %s", exc)
        log_mcp_tool_call("get_finding_details", user_id, org_id, finding_id, "error", "Internal server error")
        return {"status": "error", "error_type": "InternalError", "message": "Failed to retrieve finding details."}
    finally:
        db.close()


async def investigate_finding_impl(
    finding_id: str,
    force: bool = False,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Execute Pydantic AI discrepancy investigation for an authorized finding.

    Analyzes root causes, cross-examines document evidence, retrieves ICC regulatory chunks,
    and returns structured review suggestions while preserving deterministic verification authority.

    Parameters:
      finding_id: Identifier of the compliance finding to investigate.
      force: If True, bypasses 15-minute idempotent cache and forces fresh AI diagnostic.
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    db = SessionLocal()
    user_id = None
    org_id = None
    try:
        headers = safe_extract_headers(ctx)
        user, membership = resolve_mcp_auth(db, auth_token=auth_token, ctx_headers=headers)
        user_id = user.id
        org_id = membership.organization_id

        # RBAC Check: investigation requires auditor or higher
        finding, audit, _ = verify_mcp_finding(db, user, finding_id, min_role="auditor")

        # Invoke existing Pydantic AI runner
        inv = await investigate_finding_async(db, finding.id, user, force=force)
        serialized_inv = serialize_investigation(inv)

        log_mcp_tool_call("investigate_finding", user_id, org_id, finding.id, "success")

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
        log_mcp_tool_call("investigate_finding", user_id, org_id, finding_id, "error", str(err))
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in investigate_finding: %s", exc)
        log_mcp_tool_call("investigate_finding", user_id, org_id, finding_id, "error", "Internal server error")
        return {"status": "error", "error_type": "InternalError", "message": "Failed to run AI investigation."}
    finally:
        db.close()
