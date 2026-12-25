"""Automated tests for TradeLoom MCP Streamable HTTP and SSE transport."""
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Audit, MCPAccessToken, OrganizationMember, User
from app.security import generate_mcp_token


@pytest.fixture(scope="module")
def test_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_token():
    """Remote HTTP MCP requires a dedicated MCP PAT (dashboard JWTs are refused
    over HTTP by default — see MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP)."""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "demo@tradeloom.app").first()
        membership = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).first()
        raw, prefix, token_hash = generate_mcp_token()
        db.add(MCPAccessToken(
            user_id=user.id, organization_id=membership.organization_id, name="transport-test",
            token_hash=token_hash, token_prefix=prefix, scopes=["read", "write"],
        ))
        db.commit()
        return raw
    finally:
        db.close()


@pytest.fixture
def sample_audit_id():
    db = SessionLocal()
    try:
        audit = db.query(Audit).first()
        return audit.id
    finally:
        db.close()


def test_streamable_http_initialize(test_client):
    """Verify Streamable HTTP transport initialization over /mcp/."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test-suite", "version": "1.0"},
        },
    }
    res = test_client.post("/mcp/", json=payload)
    assert res.status_code == 200
    assert "mcp-session-id" in res.headers
    assert "event: message" in res.text
    assert "tradeloom-mcp" in res.text


def test_streamable_http_tools_list(test_client):
    """Verify tools/list over active Streamable HTTP session."""
    # 1. Initialize
    init_res = test_client.post(
        "/mcp/",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1.0"}},
        },
    )
    session_id = init_res.headers.get("mcp-session-id")
    assert session_id is not None
    headers = {"mcp-session-id": session_id}

    # 2. Initialized notification
    test_client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=headers)

    # 3. Request tools/list
    tools_res = test_client.post("/mcp/", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=headers)
    assert tools_res.status_code == 200
    assert "get_audit_status" in tools_res.text
    assert "investigate_finding" in tools_res.text


def test_streamable_http_tool_execution(test_client, auth_token, sample_audit_id):
    """Verify executing an MCP tool over Streamable HTTP transport with Authorization header."""
    # 1. Initialize
    init_res = test_client.post(
        "/mcp/",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1.0"}},
        },
    )
    session_id = init_res.headers.get("mcp-session-id")
    headers = {
        "mcp-session-id": session_id,
        "Authorization": f"Bearer {auth_token}",
    }

    # 2. Initialized notification
    test_client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=headers)

    # 3. Call get_audit_status tool
    call_res = test_client.post(
        "/mcp/",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "get_audit_status",
                "arguments": {"audit_id": sample_audit_id},
            },
        },
        headers=headers,
    )
    assert call_res.status_code == 200
    assert "success" in call_res.text
    assert sample_audit_id in call_res.text


def test_sse_endpoint_mounted(test_client):
    """Verify SSE endpoint is mounted and responds to connection initiation."""
    with test_client.stream("GET", "/mcp-sse/sse") as res:
        assert res.status_code == 200
        assert "text/event-stream" in res.headers.get("content-type", "")
        # Read the initial event and exit cleanly
        for line in res.iter_lines():
            if "endpoint" in line:
                break
