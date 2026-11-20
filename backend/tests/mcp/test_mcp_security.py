"""Automated tests for TradeLoom MCP security, RBAC, tenant isolation, and audit logging."""
import pytest
from unittest.mock import patch

from app.database import SessionLocal
from app.mcp.server import mcp_server
from app.models import Audit, Finding, OrganizationMember, User
from app.security import create_access_token


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def audit_and_finding(db_session):
    audit = db_session.query(Audit).first()
    assert audit is not None
    finding = db_session.query(Finding).filter(Finding.audit_id == audit.id).first()
    assert finding is not None
    return audit, finding


@pytest.fixture
def org_owner_token(db_session, audit_and_finding):
    audit, _ = audit_and_finding
    member = (
        db_session.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == audit.organization_id,
            OrganizationMember.role.in_(["owner", "admin"]),
        )
        .first()
    )
    user = db_session.get(User, member.user_id)
    return user, create_access_token(user.id)


@pytest.fixture
def cross_tenant_token(db_session, audit_and_finding):
    audit, _ = audit_and_finding
    member = (
        db_session.query(OrganizationMember)
        .filter(OrganizationMember.organization_id != audit.organization_id)
        .first()
    )
    assert member is not None, "Need at least two organizations in test DB"
    user = db_session.get(User, member.user_id)
    return user, create_access_token(user.id)


@pytest.fixture
def viewer_token(db_session, audit_and_finding):
    audit, _ = audit_and_finding
    user = db_session.query(User).filter(User.email == "viewer@tradeloom.app").first()
    assert user is not None
    return user, create_access_token(user.id)


@pytest.mark.asyncio
async def test_unauthenticated_request_rejected(audit_and_finding):
    audit, finding = audit_and_finding
    res = await mcp_server.call_tool("get_audit_status", {"audit_id": audit.id})
    data = res.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPAuthenticationError"
    assert "Authentication required" in data["message"]


@pytest.mark.asyncio
async def test_invalid_token_rejected(audit_and_finding):
    audit, _ = audit_and_finding
    res = await mcp_server.call_tool(
        "get_audit_status",
        {"audit_id": audit.id, "auth_token": "invalid.jwt.token.here"},
    )
    data = res.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPAuthenticationError"
    assert "Invalid or expired" in data["message"]


@pytest.mark.asyncio
async def test_cross_tenant_audit_rejection(audit_and_finding, cross_tenant_token):
    """Verify that accessing an audit from another organization returns not found to prevent data/existence leakage."""
    audit, _ = audit_and_finding
    _, token = cross_tenant_token
    res = await mcp_server.call_tool("get_audit_status", {"audit_id": audit.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPResourceNotFoundError"
    assert "not found or access denied" in data["message"]


@pytest.mark.asyncio
async def test_cross_tenant_finding_rejection(audit_and_finding, cross_tenant_token):
    """Verify cross-tenant finding access rejection."""
    _, finding = audit_and_finding
    _, token = cross_tenant_token
    res = await mcp_server.call_tool("get_finding_details", {"finding_id": finding.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPResourceNotFoundError"


@pytest.mark.asyncio
async def test_rbac_enforcement_viewer_cannot_investigate(audit_and_finding, viewer_token):
    """Verify that viewer role can read audit status but cannot trigger Pydantic AI investigations."""
    audit, finding = audit_and_finding
    _, token = viewer_token

    # Viewer CAN read status
    res_status = await mcp_server.call_tool("get_audit_status", {"audit_id": audit.id, "auth_token": token})
    assert res_status.structured_content["result"]["status"] == "success"

    # Viewer CANNOT trigger AI investigation
    res_inv = await mcp_server.call_tool("investigate_finding", {"finding_id": finding.id, "auth_token": token})
    data = res_inv.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPAuthorizationError"
    assert "Required: auditor" in data["message"]


@pytest.mark.asyncio
async def test_audit_logging_triggered(audit_and_finding, org_owner_token):
    audit, _ = audit_and_finding
    _, token = org_owner_token

    with patch("app.mcp.auth.audit_logger.info") as mock_log:
        await mcp_server.call_tool("get_audit_status", {"audit_id": audit.id, "auth_token": token})
        assert mock_log.called
        log_args = mock_log.call_args[0]
        assert "MCP_INVOCATION" in log_args[0]
        assert "get_audit_status" in log_args[1:]
