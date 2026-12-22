"""TradeLoom Model Context Protocol (MCP) Server.

Exposes deterministic trade finance verification, discrepancy investigation, safe agentic
action/workflow operations, and regulatory knowledge resources to external MCP clients.
"""
import logging
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import Context, MCPServer

from .resources import (
    get_all_document_schemas_text,
    get_all_rules_text,
    get_document_schema_text,
    get_isbp821_all_text,
    get_isbp821_paragraph_text,
    get_rule_text,
    get_ucp600_all_text,
    get_ucp600_article_text,
)
from .tools import (
    cancel_eligible_workflow_impl,
    compare_audits_impl,
    create_audit_revision_impl,
    draft_correction_impl,
    generate_audit_report_impl,
    get_audit_findings_impl,
    get_audit_status_impl,
    get_document_metadata_impl,
    get_finding_details_impl,
    get_investigation_history_impl,
    get_pending_approvals_impl,
    get_risk_summary_impl,
    get_verification_report_impl,
    get_workflow_history_impl,
    get_workflow_status_impl,
    investigate_finding_impl,
    investigate_multiple_findings_impl,
    request_human_approval_impl,
    retry_failed_stage_impl,
    start_audit_workflow_impl,
    start_document_audit_impl,
    trigger_approved_notification_impl,
    validate_correction_impl,
)

logger = logging.getLogger("tradeloom.mcp.server")

mcp_server = MCPServer(
    name="tradeloom-mcp",
    version="1.1.0",
    description="TradeLoom Trade Finance Document Intelligence, Compliance & Agentic Operations Engine",
)


# ============================================================================
# 1. READ-ONLY MCP TOOLS
# ============================================================================


@mcp_server.tool()
async def get_audit_status(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve audit processing and verification status."""
    return await get_audit_status_impl(audit_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def get_audit_findings(
    audit_id: str,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve compliance discrepancy findings associated with an authorized audit presentation."""
    return await get_audit_findings_impl(
        audit_id,
        severity=severity,
        status=status,
        category=category,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def get_finding_details(
    finding_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve a specific finding and its verified supporting evidence across presentation documents."""
    return await get_finding_details_impl(finding_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def get_document_metadata(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve uploaded document metadata, versions, SHA-256 hashes, and classification confidence."""
    return await get_document_metadata_impl(audit_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def get_verification_report(
    audit_id: str,
    report_type: str = "full_discrepancy",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve the final verification report and compliance summary for an authorized audit presentation."""
    return await get_verification_report_impl(
        audit_id,
        report_type=report_type,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def get_risk_summary(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve deterministic compliance health score, grade, severity counts, and category breakdown."""
    return await get_risk_summary_impl(audit_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def compare_audits(
    primary_audit_id: str,
    secondary_audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Compare deterministic risk scores and findings across two authorized audits in the same organization."""
    return await compare_audits_impl(
        primary_audit_id,
        secondary_audit_id,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def get_investigation_history(
    finding_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve historical AI investigation diagnostics recorded for a finding."""
    return await get_investigation_history_impl(finding_id, auth_token=auth_token, ctx=ctx)


# ============================================================================
# 2. ACTION MCP TOOLS (RBAC + IDEMPOTENCY + HUMAN APPROVAL BOUNDARIES)
# ============================================================================


@mcp_server.tool()
async def start_document_audit(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Start non-blocking document verification for an audit and return operation tracking identifiers."""
    return await start_document_audit_impl(
        audit_id,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def investigate_finding(
    finding_id: str,
    force: bool = False,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Use Pydantic AI agent to investigate a discrepancy finding while preserving deterministic verdicts."""
    return await investigate_finding_impl(finding_id, force=force, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def investigate_multiple_findings(
    audit_id: str,
    severities: Optional[List[str]] = None,
    force: bool = False,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Investigate multiple high-risk or filtered discrepancies for an audit presentation."""
    return await investigate_multiple_findings_impl(
        audit_id,
        severities=severities,
        force=force,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def generate_audit_report(
    audit_id: str,
    report_type: str = "full_discrepancy",
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Generate and persist a formal PDF + JSON compliance report version."""
    return await generate_audit_report_impl(
        audit_id,
        report_type=report_type,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def draft_correction(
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
    """Create a CorrectionDraft in 'draft' status only (human approval required separately)."""
    return await draft_correction_impl(
        finding_id,
        proposed_value=proposed_value,
        explanation=explanation,
        correction_type=correction_type,
        document_type=document_type,
        target_field=target_field,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def validate_correction(
    correction_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Validate a CorrectionDraft against deterministic finding expectations and governance rules."""
    return await validate_correction_impl(correction_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def request_human_approval(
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
    """Create a persisted revision-bound human approval request."""
    return await request_human_approval_impl(
        audit_id,
        approval_type=approval_type,
        reason=reason,
        finding_id=finding_id,
        correction_id=correction_id,
        ttl_hours=ttl_hours,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def create_audit_revision(
    audit_id: str,
    reason: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Record a tracked audit revision and supersede prior open approvals."""
    return await create_audit_revision_impl(
        audit_id,
        reason=reason,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def trigger_approved_notification(
    audit_id: str,
    approval_id: str,
    event_type: str = "audit.approved_notification",
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Trigger external notification strictly requiring a valid, non-expired human ApprovalRecord."""
    return await trigger_approved_notification_impl(
        audit_id,
        approval_id=approval_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


# ============================================================================
# 3. WORKFLOW MCP TOOLS
# ============================================================================


@mcp_server.tool()
async def start_audit_workflow(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Start durable or asynchronous audit workflow execution and return workflow/operation IDs."""
    return await start_audit_workflow_impl(
        audit_id,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def get_workflow_status(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve workflow stage, pending approval count, and operation progress."""
    return await get_workflow_status_impl(audit_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def get_workflow_history(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve chronological workflow operations and audit events for an audit."""
    return await get_workflow_history_impl(audit_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def retry_failed_stage(
    audit_id: str,
    idempotency_key: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retry a failed audit workflow stage cleanly."""
    return await retry_failed_stage_impl(
        audit_id,
        idempotency_key=idempotency_key,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def cancel_eligible_workflow(
    audit_id: str,
    reason: str = "Cancelled by authorized operator",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Cancel an active audit workflow (commercial_manager+ required)."""
    return await cancel_eligible_workflow_impl(
        audit_id,
        reason=reason,
        auth_token=auth_token,
        ctx=ctx,
    )


@mcp_server.tool()
async def get_pending_approvals(
    audit_id: Optional[str] = None,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """List active pending human approval requests for an audit or organization."""
    return await get_pending_approvals_impl(audit_id=audit_id, auth_token=auth_token, ctx=ctx)


# ============================================================================
# 4. MCP RESOURCES (READ-ONLY REGULATORY & SCHEMAS)
# ============================================================================


@mcp_server.resource("tradeloom://regulations/ucp600")
def resource_ucp600_all() -> str:
    """ICC Uniform Customs and Practice for Documentary Credits (UCP 600) complete articles."""
    return get_ucp600_all_text()


@mcp_server.resource("tradeloom://regulations/ucp600/{article_id}")
def resource_ucp600_single(article_id: str) -> str:
    """Specific UCP 600 article statutory text and examination standards."""
    return get_ucp600_article_text(article_id)


@mcp_server.resource("tradeloom://regulations/isbp821")
def resource_isbp821_all() -> str:
    """International Standard Banking Practice for the Examination of Documents (ISBP 821) complete paragraphs."""
    return get_isbp821_all_text()


@mcp_server.resource("tradeloom://regulations/isbp821/{paragraph_id}")
def resource_isbp821_single(paragraph_id: str) -> str:
    """Specific ISBP 821 paragraph standard banking practice."""
    return get_isbp821_paragraph_text(paragraph_id)


@mcp_server.resource("tradeloom://schemas/documents")
def resource_schemas_all() -> str:
    """Document type schemas for trade finance presentations (LC, Invoice, BL, Packing List, etc.)."""
    return get_all_document_schemas_text()


@mcp_server.resource("tradeloom://schemas/documents/{doc_type}")
def resource_schema_single(doc_type: str) -> str:
    """JSON Schema definition and required fields for a specific trade finance document type."""
    return get_document_schema_text(doc_type)


@mcp_server.resource("tradeloom://rules/verification")
def resource_rules_all() -> str:
    """Deterministic verification rules governing cross-document compliance under UCP 600 and ISBP 821."""
    return get_all_rules_text()


@mcp_server.resource("tradeloom://rules/verification/{rule_id}")
def resource_rule_single(rule_id: str) -> str:
    """Specific deterministic verification rule specification, governing provision, and severity."""
    return get_rule_text(rule_id)
