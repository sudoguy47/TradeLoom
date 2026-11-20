"""Audit management tools for MCP clients."""
import logging
from typing import Any, Dict, Optional

from mcp.server.mcpserver import Context

from ...database import SessionLocal
from ...models import ComparisonResult, Document, Finding, Organization
from ...services.reports import build_report_data
from ..auth import (
    MCPAuthenticationError,
    MCPAuthorizationError,
    MCPResourceNotFoundError,
    log_mcp_tool_call,
    resolve_mcp_auth,
    safe_extract_headers,
    verify_mcp_audit,
)

logger = logging.getLogger("tradeloom.mcp.tools.audit")


async def get_audit_status_impl(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve audit processing and verification status.

    Parameters:
      audit_id: Unique UUID or reference identifier of the trade finance presentation audit.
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

        doc_count = db.query(Document).filter(Document.audit_id == audit.id).count()
        findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
        finding_count = len(findings)
        unresolved_count = sum(1 for f in findings if f.status in ("open", "under_review", "confirmed"))
        checks_count = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).count()

        log_mcp_tool_call("get_audit_status", user_id, org_id, audit.id, "success")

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
        log_mcp_tool_call("get_audit_status", user_id, org_id, audit_id, "error", str(err))
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_audit_status: %s", exc)
        log_mcp_tool_call("get_audit_status", user_id, org_id, audit_id, "error", "Internal server error")
        return {"status": "error", "error_type": "InternalError", "message": "Failed to retrieve audit status."}
    finally:
        db.close()


async def get_verification_report_impl(
    audit_id: str,
    report_type: str = "full_discrepancy",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve the final verification report for an authorized audit presentation.

    Parameters:
      audit_id: Unique UUID or reference identifier of the audit presentation.
      report_type: Type of report to retrieve (full_discrepancy, executive_summary). Defaults to full_discrepancy.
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
        log_mcp_tool_call("get_verification_report", user_id, org_id, audit.id, "success")

        return {
            "status": "success",
            "report_type": report_type,
            "report_data": report_payload,
        }
    except (MCPAuthenticationError, MCPAuthorizationError, MCPResourceNotFoundError) as err:
        log_mcp_tool_call("get_verification_report", user_id, org_id, audit_id, "error", str(err))
        return {"status": "error", "error_type": err.__class__.__name__, "message": str(err)}
    except Exception as exc:
        logger.exception("Unexpected error in get_verification_report: %s", exc)
        log_mcp_tool_call("get_verification_report", user_id, org_id, audit_id, "error", "Internal server error")
        return {"status": "error", "error_type": "InternalError", "message": "Failed to compile verification report."}
    finally:
        db.close()
