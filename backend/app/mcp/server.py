"""TradeLoom Model Context Protocol (MCP) Server.

Exposes deterministic trade finance verification, discrepancy investigation, and regulatory
knowledge resources to external MCP clients (Claude Desktop, Cursor, programmatic agents).
"""
import logging
from typing import Any, Dict, Optional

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
    get_audit_findings_impl,
    get_audit_status_impl,
    get_finding_details_impl,
    get_verification_report_impl,
    investigate_finding_impl,
)

logger = logging.getLogger("tradeloom.mcp.server")

# Instantiate MCPServer instance
mcp_server = MCPServer(
    name="tradeloom-mcp",
    version="1.0.0",
    description="TradeLoom Trade Finance Document Intelligence & Verification Engine",
)


# ============================================================================
# MCP TOOLS
# ============================================================================

@mcp_server.tool()
async def get_audit_status(
    audit_id: str,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve audit processing and verification status.

    Parameters:
      audit_id: Unique identifier or reference of the presentation audit.
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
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
    """Retrieve compliance discrepancy findings associated with an authorized audit presentation.

    Parameters:
      audit_id: Identifier of the presentation audit.
      severity: Optional filter by severity (critical, high, medium, low, informational).
      status: Optional filter by status (open, under_review, confirmed, resolved, waived, closed).
      category: Optional filter by category (financial, goods, party, dates, required_document).
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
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
    """Retrieve a specific finding and its verified supporting evidence across presentation documents.

    Parameters:
      finding_id: Identifier of the discrepancy finding.
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    return await get_finding_details_impl(finding_id, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def investigate_finding(
    finding_id: str,
    force: bool = False,
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Use Pydantic AI agent to investigate a discrepancy finding, cross-examine evidence, and retrieve statutory citations.

    Enforces deterministic compliance authority — AI diagnostic analysis does not alter finding verdicts.

    Parameters:
      finding_id: Identifier of the finding to investigate.
      force: Bypass recent cached diagnostic and run a fresh AI investigation (default: False).
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    return await investigate_finding_impl(finding_id, force=force, auth_token=auth_token, ctx=ctx)


@mcp_server.tool()
async def get_verification_report(
    audit_id: str,
    report_type: str = "full_discrepancy",
    auth_token: Optional[str] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """Retrieve the final verification report and compliance summary for an authorized audit presentation.

    Parameters:
      audit_id: Identifier of the presentation audit.
      report_type: Format of report (full_discrepancy, executive_summary).
      auth_token: Optional Bearer token (if not supplied via HTTP Authorization header).
    """
    return await get_verification_report_impl(
        audit_id,
        report_type=report_type,
        auth_token=auth_token,
        ctx=ctx,
    )


# ============================================================================
# MCP RESOURCES (READ-ONLY REGULATORY & SCHEMAS)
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
