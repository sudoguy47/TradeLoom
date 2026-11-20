"""Automated tests for TradeLoom MCP tools."""
import pytest
from unittest.mock import patch, MagicMock

from app.database import SessionLocal
from app.mcp.server import mcp_server
from app.models import Audit, Finding, User
from app.security import create_access_token


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def demo_user_token(db_session):
    user = db_session.query(User).filter(User.email == "demo@tradeloom.app").first()
    assert user is not None
    return user, create_access_token(user.id)


@pytest.fixture
def target_audit(db_session):
    audit = db_session.query(Audit).first()
    assert audit is not None
    return audit


@pytest.fixture
def target_finding(db_session, target_audit):
    finding = db_session.query(Finding).filter(Finding.audit_id == target_audit.id).first()
    assert finding is not None
    return finding


@pytest.mark.asyncio
async def test_mcp_tool_discovery():
    """Verify all 5 tools are exposed with schemas."""
    tools = mcp_server._tool_manager.list_tools()
    tool_names = [t.name for t in tools]
    assert "get_audit_status" in tool_names
    assert "get_audit_findings" in tool_names
    assert "get_finding_details" in tool_names
    assert "investigate_finding" in tool_names
    assert "get_verification_report" in tool_names


@pytest.mark.asyncio
async def test_get_audit_status_success(demo_user_token, target_audit):
    user, token = demo_user_token
    res = await mcp_server.call_tool("get_audit_status", {"audit_id": target_audit.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "success"
    assert data["audit"]["id"] == target_audit.id
    assert data["audit"]["reference"] == target_audit.reference
    assert "documents_count" in data["audit"]
    assert "findings_count" in data["audit"]


@pytest.mark.asyncio
async def test_get_audit_status_not_found(demo_user_token):
    user, token = demo_user_token
    res = await mcp_server.call_tool("get_audit_status", {"audit_id": "non-existent-uuid", "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "error"
    assert data["error_type"] == "MCPResourceNotFoundError"


@pytest.mark.asyncio
async def test_get_audit_findings_with_filters(demo_user_token, target_audit):
    user, token = demo_user_token
    # All findings
    res = await mcp_server.call_tool("get_audit_findings", {"audit_id": target_audit.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "success"
    assert isinstance(data["findings"], list)
    total = data["total"]

    # Filtered by severity
    res_crit = await mcp_server.call_tool(
        "get_audit_findings",
        {"audit_id": target_audit.id, "severity": "critical", "auth_token": token},
    )
    crit_data = res_crit.structured_content["result"]
    assert crit_data["status"] == "success"
    assert crit_data["total"] <= total


@pytest.mark.asyncio
async def test_get_finding_details(demo_user_token, target_finding):
    user, token = demo_user_token
    res = await mcp_server.call_tool("get_finding_details", {"finding_id": target_finding.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "success"
    assert data["finding"]["id"] == target_finding.id
    assert "rule_reference" in data["finding"]
    assert "evidence" in data["finding"]


@pytest.mark.asyncio
async def test_investigate_finding_deterministic_authority(demo_user_token, target_finding):
    """Verify investigate_finding returns structured response with explicit compliance authority notice."""
    user, token = demo_user_token
    res = await mcp_server.call_tool("investigate_finding", {"finding_id": target_finding.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] == "success"
    assert "compliance_authority_notice" in data
    assert "deterministic UCP 600" in data["compliance_authority_notice"]
    assert "deterministic_finding" in data
    assert "ai_investigation" in data
    assert data["deterministic_finding"]["finding_id"] == target_finding.id


@pytest.mark.asyncio
async def test_get_verification_report(demo_user_token, target_audit):
    user, token = demo_user_token
    res = await mcp_server.call_tool("get_verification_report", {"audit_id": target_audit.id, "auth_token": token})
    data = res.structured_content["result"]
    assert data["status"] in ("success", "pending")
    if data["status"] == "success":
        assert "report_data" in data
        assert "ruleset" in data["report_data"]
