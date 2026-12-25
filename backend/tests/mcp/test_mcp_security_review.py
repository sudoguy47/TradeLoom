"""Final production-readiness security review regression tests.

Covers: dashboard-JWT-over-HTTP refusal, PAT scope/org binding, expired and
revoked PATs at the HTTP edge, protected prompts/resources, tool-name
semantics (render alias, transaction mapping), upload size/tenancy, the
Render ephemeral-storage boot gate, and the shared DB rate-limit backend.
"""
import asyncio
import base64
import types
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.mcp.tools import operations_tools as ops
from app.models import Audit, Finding, MCPAccessToken, MCPToolAuditLog, OrganizationMember, User
from app.security import create_access_token, generate_mcp_token


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _jwt(email):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        return create_access_token(user.id, token_version=user.token_version or 0)
    finally:
        db.close()


def _mint_pat(email, scopes=("read", "write"), expires_days=30):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        membership = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).first()
        raw, prefix, token_hash = generate_mcp_token()
        expires = datetime.now(timezone.utc) + timedelta(days=expires_days) if expires_days is not None else None
        db.add(MCPAccessToken(user_id=user.id, organization_id=membership.organization_id, name="sec-review",
                              token_hash=token_hash, token_prefix=prefix, scopes=list(scopes), expires_at=expires))
        db.commit()
        return raw, membership.organization_id
    finally:
        db.close()


def _audit_id(reference):
    db = SessionLocal()
    try:
        return db.query(Audit).filter(Audit.reference == reference).first().id
    finally:
        db.close()


def _http_session(client, headers=None):
    res = client.post("/mcp/", json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "sec-review", "version": "1"}},
    }, headers={"Accept": "application/json, text/event-stream"})
    assert res.status_code == 200, res.text
    h = {"mcp-session-id": res.headers["mcp-session-id"], "Accept": "application/json, text/event-stream", **(headers or {})}
    client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h)
    return h


def _rpc(client, headers, method, params, req_id=2):
    return client.post("/mcp/", json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}, headers=headers)


# --------------------------------------------------------------------------- #
# 1. Dashboard JWT over HTTP
# --------------------------------------------------------------------------- #

def test_http_dashboard_jwt_rejected_by_default(client):
    headers = _http_session(client, {"Authorization": f"Bearer {_jwt('demo@tradeloom.app')}"})
    res = _rpc(client, headers, "tools/call", {"name": "get_audit_status", "arguments": {"audit_id": _audit_id("TG-MCP-001")}})
    assert res.status_code == 401


def test_http_dashboard_jwt_only_when_operator_enables(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP", True)
    headers = _http_session(client, {"Authorization": f"Bearer {_jwt('demo@tradeloom.app')}"})
    res = _rpc(client, headers, "tools/call", {"name": "get_audit_status", "arguments": {"audit_id": _audit_id("TG-MCP-001")}})
    assert res.status_code == 200 and "success" in res.text


def test_impl_jwt_rejected_with_http_headers_but_ok_locally():
    jwt = _jwt("demo@tradeloom.app")
    fake_ctx = types.SimpleNamespace(headers={"authorization": f"Bearer {jwt}"})
    over_http = asyncio.run(ops.get_audit_impl(_audit_id("TG-MCP-001"), auth_token=None, ctx=fake_ctx))
    assert over_http["status"] == "error" and "personal access token" in over_http["message"]

    locally = asyncio.run(ops.get_audit_impl(_audit_id("TG-MCP-001"), auth_token=jwt))
    assert locally["status"] == "success"


def test_health_reports_security_posture(client):
    body = client.get("/api/v1/mcp/health").json()
    assert body["dashboard_jwt_over_http"] is False  # default posture; see override test above
    assert "storage_persistent" in body and "rate_limit_backend" in body


# --------------------------------------------------------------------------- #
# PAT binding / expiry / scope at HTTP + tool layers
# --------------------------------------------------------------------------- #

def test_expired_pat_rejected_over_http(client):
    pat, _ = _mint_pat("demo@tradeloom.app", expires_days=-1)
    headers = _http_session(client, {"Authorization": f"Bearer {pat}"})
    res = _rpc(client, headers, "tools/call", {"name": "get_audit_status", "arguments": {"audit_id": _audit_id("TG-MCP-001")}})
    assert res.status_code == 401


def test_pat_wrong_org_header_denied():
    pat, alpha_org = _mint_pat("demo@tradeloom.app")
    db = SessionLocal()
    try:
        beta_user = db.query(User).filter(User.email == "beta@tradeloom.app").first()
        beta_org_id = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == beta_user.id).first().organization_id
    finally:
        db.close()
    assert beta_org_id != alpha_org
    ctx = types.SimpleNamespace(headers={"authorization": f"Bearer {pat}", "x-organization-id": beta_org_id})
    result = asyncio.run(ops.get_audit_impl(_audit_id("TG-MCP-001"), ctx=ctx))
    assert result["status"] == "error" and result["error_type"] == "MCPAuthorizationError"


def test_pat_org_a_cannot_access_org_b_audit():
    pat, _ = _mint_pat("demo@tradeloom.app")
    result = asyncio.run(ops.get_audit_impl(_audit_id("BETA-MCP-001"), auth_token=pat))
    assert result["status"] == "error" and result["error_type"] == "MCPResourceNotFoundError"


def test_read_pat_http_read_ok_write_denied(client):
    pat, _ = _mint_pat("auditor@tradeloom.app", scopes=("read",))
    headers = _http_session(client, {"Authorization": f"Bearer {pat}"})
    ok = _rpc(client, headers, "tools/call", {"name": "get_audit_status", "arguments": {"audit_id": _audit_id("TG-MCP-001")}})
    assert ok.status_code == 200 and "success" in ok.text
    denied = _rpc(client, headers, "tools/call", {"name": "create_audit", "arguments": {"reference": f"RO-{uuid.uuid4().hex[:6]}"}})
    assert denied.status_code == 200 and "MCPAuthorizationError" in denied.text


def test_prompts_get_and_resources_read_require_auth_http(client):
    anon = _http_session(client)
    assert _rpc(client, anon, "prompts/get", {"name": "investigate_audit", "arguments": {"audit_id": "x"}}).status_code == 401
    assert _rpc(client, anon, "resources/read", {"uri": "tradeloom://overview"}).status_code == 401

    pat, _ = _mint_pat("viewer@tradeloom.app", scopes=("read",))
    authed = _http_session(client, {"Authorization": f"Bearer {pat}"})
    prompt_res = _rpc(client, authed, "prompts/get", {"name": "investigate_audit", "arguments": {"audit_id": "x"}})
    assert prompt_res.status_code == 200 and "investigate" in prompt_res.text.lower()


# --------------------------------------------------------------------------- #
# 3. Tool semantics
# --------------------------------------------------------------------------- #

def test_render_canonical_and_rewrite_alias_parity():
    auditor = _jwt("auditor@tradeloom.app")
    audit_id = _audit_id("TG-MCP-001")
    rendered = asyncio.run(ops.render_audit_report_impl(audit_id, style="executive", auth_token=auditor))
    assert rendered["status"] == "success" and rendered["draft_only"] is True
    rewritten = asyncio.run(ops.rewrite_audit_report_impl(audit_id, style="executive", auth_token=auditor))
    assert rewritten["status"] == "success" and rewritten["draft_only"] is True


def test_transaction_aliases_explain_audit_mapping():
    auditor = _jwt("auditor@tradeloom.app")
    listed = asyncio.run(ops.list_transactions_impl(auth_token=auditor))
    assert listed["status"] == "success" and "no separate Transaction entity" in listed["entity_note"]
    assert listed["entity_model"] == "Audit (LC presentation)"
    fetched = asyncio.run(ops.get_transaction_impl(_audit_id("TG-MCP-001"), auth_token=auditor))
    assert fetched["status"] == "success" and "LC presentation" in fetched["entity_note"]


def test_reviewer_notes_length_capped():
    auditor = _jwt("auditor@tradeloom.app")
    db = SessionLocal()
    try:
        finding_id = db.query(Finding).filter(Finding.audit_id == _audit_id("TG-MCP-001")).first().id
    finally:
        db.close()
    result = asyncio.run(ops.update_discrepancy_status_impl(
        finding_id, "under_review", reviewer_notes="x" * 4001, confirm=True, auth_token=auditor))
    assert result["status"] == "error" and result["error_type"] == "ValidationError"


# --------------------------------------------------------------------------- #
# 4. Upload limits + tenancy
# --------------------------------------------------------------------------- #

def test_upload_size_cap_enforced(monkeypatch):
    monkeypatch.setattr(get_settings(), "MCP_UPLOAD_MAX_MB", 0)
    auditor = _jwt("auditor@tradeloom.app")
    result = asyncio.run(ops.upload_document_impl(
        _audit_id("TG-MCP-001"), "big.pdf", base64.b64encode(b"%PDF-1.4 fake").decode(), auth_token=auditor))
    assert result["status"] == "error" and result["error_type"] == "ValidationError"


def test_upload_cross_tenant_denied():
    beta = _jwt("beta@tradeloom.app")
    result = asyncio.run(ops.upload_document_impl(
        _audit_id("TG-MCP-001"), "evil.pdf", base64.b64encode(b"%PDF-1.4 fake").decode(), auth_token=beta))
    assert result["status"] == "error"


# --------------------------------------------------------------------------- #
# 4/5. Storage gate + shared rate limiter
# --------------------------------------------------------------------------- #

def test_render_ephemeral_storage_boot_gate(monkeypatch):
    from app.config import Settings

    insecure = Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40, STORAGE_IS_PERSISTENT=False)
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="STORAGE_IS_PERSISTENT"):
        insecure.validate_production_security()

    durable = Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40, STORAGE_IS_PERSISTENT=True)
    durable.validate_production_security()  # must not raise


def test_db_rate_limit_backend_denies_at_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_BACKEND", "db")
    owner = _jwt("demo@tradeloom.app")
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "demo@tradeloom.app").first()
        org_id = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).first().organization_id
        # delete_audit policy limit is 10 calls / 60s.
        for _ in range(10):
            db.add(MCPToolAuditLog(organization_id=org_id, user_id=user.id, tool_name="delete_audit",
                                   action_category="action", decision="allowed", status="success"))
        db.commit()
    finally:
        db.close()
    result = asyncio.run(ops.delete_audit_impl(_audit_id("TG-MCP-001"), auth_token=owner))
    assert result["status"] == "error" and "Rate limit" in result["message"]
