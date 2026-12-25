"""Remote MCP integration tests: PAT auth, new operations tools, HTTP edge.

Runs against the hermetic in-memory DB from tests/mcp/conftest.py (seeded
demo/auditor/manager/viewer/beta-owner users, 2 alpha audits, 1 finding).
"""
import asyncio
import base64
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.mcp.tools import operations_tools as ops
from app.models import Audit, Document, Finding, MCPAccessToken, MCPToolAuditLog, User
from app.security import create_access_token


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _token(email: str) -> str:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        return create_access_token(user.id, token_version=user.token_version or 0)
    finally:
        db.close()


def _alpha_audit():
    db = SessionLocal()
    try:
        return db.query(Audit).filter(Audit.reference == "TG-MCP-001").first().id
    finally:
        db.close()


def _alpha_finding():
    db = SessionLocal()
    try:
        return db.query(Finding).filter(Finding.title == "Invoice total exceeds LC amount").first().id
    finally:
        db.close()


def _http_session(client, headers=None):
    res = client.post("/mcp/", json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "remote-test", "version": "1.0"}},
    })
    assert res.status_code == 200, res.text
    session_id = res.headers["mcp-session-id"]
    h = {"mcp-session-id": session_id, **(headers or {})}
    client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h)
    return h


def _call(client, headers, name, arguments, req_id=2):
    return client.post("/mcp/", json={
        "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }, headers=headers)


# --------------------------------------------------------------------------- #
# Discovery / health / metadata
# --------------------------------------------------------------------------- #

def test_health_and_protected_resource_metadata(client):
    health = client.get("/api/v1/mcp/health")
    assert health.status_code == 200
    body = health.json()
    assert body["ok"] is True and body["db"] == "ok" and body["transport"] == "streamable_http"
    assert body["tools"] >= 40

    meta = client.get("/.well-known/oauth-protected-resource")
    assert meta.status_code == 200
    # Honest discovery: no OAuth authorization server is advertised.
    assert meta.json()["authorization_servers"] == []
    assert meta.json()["bearer_methods_supported"] == ["header"]


def test_tool_and_prompt_discovery_over_http(client):
    headers = _http_session(client)
    tools_res = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=headers)
    text = tools_res.text
    for name in ("create_audit", "list_audits", "get_audit", "delete_audit", "upload_document",
                 "update_discrepancy_status", "get_security_events", "get_user_permissions",
                 "rewrite_audit_report", "export_audit_report"):
        assert name in text, name

    prompts_res = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 3, "method": "prompts/list"}, headers=headers)
    for name in ("investigate_audit", "explain_discrepancies", "summarize_transaction_risk", "prepare_compliance_report"):
        assert name in prompts_res.text, name

    resources_res = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 4, "method": "resources/list"}, headers=headers)
    assert "tradeloom://overview" in resources_res.text
    assert "tradeloom://audits/status-definitions" in resources_res.text


def test_http_tools_call_requires_valid_bearer(client):
    headers = _http_session(client)  # no Authorization
    res = _call(client, headers, "get_audit_status", {"audit_id": _alpha_audit()})
    assert res.status_code == 401
    assert "oauth-protected-resource" in res.headers.get("www-authenticate", "")

    bad = _http_session(client, {"Authorization": "Bearer tlmcp_not-a-real-token"})
    res = _call(client, bad, "get_audit_status", {"audit_id": _alpha_audit()})
    assert res.status_code == 401


# --------------------------------------------------------------------------- #
# PAT lifecycle
# --------------------------------------------------------------------------- #

def test_pat_mint_use_revoke_over_http(client):
    owner_jwt = _token("demo@tradeloom.app")
    mint = client.post("/api/v1/mcp/tokens", headers={"Authorization": f"Bearer {owner_jwt}"},
                       json={"name": "remote-test", "scopes": ["read", "write"], "expires_in_days": 30})
    assert mint.status_code == 201, mint.text
    pat = mint.json()["token"]
    assert pat.startswith("tlmcp_")
    token_id = mint.json()["id"]
    # Raw secret is never stored.
    db = SessionLocal()
    try:
        row = db.get(MCPAccessToken, token_id)
        assert row.token_hash != pat and pat not in (row.token_hash or "")
    finally:
        db.close()

    headers = _http_session(client, {"Authorization": f"Bearer {pat}"})
    res = _call(client, headers, "get_audit_status", {"audit_id": _alpha_audit()})
    assert res.status_code == 200 and "success" in res.text

    revoke = client.delete(f"/api/v1/mcp/tokens/{token_id}", headers={"Authorization": f"Bearer {owner_jwt}"})
    assert revoke.status_code == 204
    res = _call(client, headers, "get_audit_status", {"audit_id": _alpha_audit()}, req_id=5)
    assert res.status_code == 401


def test_read_scope_pat_cannot_write_and_expired_pat_rejected(client):
    auditor_jwt = _token("auditor@tradeloom.app")
    mint = client.post("/api/v1/mcp/tokens", headers={"Authorization": f"Bearer {auditor_jwt}"},
                       json={"name": "ro", "scopes": ["read"], "expires_in_days": 30})
    assert mint.status_code == 201, mint.text
    ro_pat = mint.json()["token"]

    result = asyncio.run(ops.create_audit_impl(reference=f"RO-{uuid.uuid4().hex[:8]}", auth_token=ro_pat))
    assert result["status"] == "error" and result["error_type"] == "MCPAuthorizationError"

    # Expire the token server-side; even reads must now fail.
    db = SessionLocal()
    try:
        row = db.query(MCPAccessToken).filter(MCPAccessToken.id == mint.json()["id"]).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    finally:
        db.close()
    result = asyncio.run(ops.get_audit_impl(_alpha_audit(), auth_token=ro_pat))
    assert result["status"] == "error" and "expired" in result["message"].lower()


def test_viewer_cannot_mint_write_scope(client):
    viewer_jwt = _token("viewer@tradeloom.app")
    res = client.post("/api/v1/mcp/tokens", headers={"Authorization": f"Bearer {viewer_jwt}"},
                      json={"name": "bad", "scopes": ["read", "write"]})
    assert res.status_code == 403


# --------------------------------------------------------------------------- #
# Audit CRUD tools + confirm gates
# --------------------------------------------------------------------------- #

def test_create_list_get_update_audit_flow():
    auditor = _token("auditor@tradeloom.app")
    manager = _token("manager@tradeloom.app")
    ref = f"TG-REMOTE-{uuid.uuid4().hex[:6].upper()}"

    created = asyncio.run(ops.create_audit_impl(
        reference=ref, lc_number="LC-REMOTE-1", applicant="Buyer Inc", beneficiary="Seller Ltd",
        currency="EUR", auth_token=auditor))
    assert created["status"] == "success", created
    audit_id = created["audit"]["id"]
    assert created["audit"]["status"] == "draft" and created["audit"]["currency"] == "EUR"

    replay = asyncio.run(ops.create_audit_impl(reference=ref, auth_token=auditor))
    assert replay["status"] == "error"  # duplicate reference rejected by router logic

    listed = asyncio.run(ops.list_audits_impl(search=ref, auth_token=auditor))
    assert listed["status"] == "success" and listed["total"] == 1

    fetched = asyncio.run(ops.get_audit_impl(audit_id, auth_token=auditor))
    assert fetched["status"] == "success" and fetched["audit"]["reference"] == ref

    # update_audit requires commercial_manager+ (auditor denied, manager allowed)
    denied = asyncio.run(ops.update_audit_impl(audit_id, applicant="New Buyer", auth_token=auditor))
    assert denied["status"] == "error"
    updated = asyncio.run(ops.update_audit_impl(audit_id, applicant="New Buyer", auth_token=manager))
    assert updated["status"] == "success" and updated["audit"]["applicant"] == "New Buyer"


def test_delete_audit_prepare_confirm_and_admin_only():
    owner = _token("demo@tradeloom.app")
    auditor = _token("auditor@tradeloom.app")
    ref = f"TG-DEL-{uuid.uuid4().hex[:6].upper()}"
    created = asyncio.run(ops.create_audit_impl(reference=ref, auth_token=owner))
    audit_id = created["audit"]["id"]

    denied = asyncio.run(ops.delete_audit_impl(audit_id, confirm=True, auth_token=auditor))
    assert denied["status"] == "error" and denied["error_type"] == "MCPAuthorizationError"

    preview = asyncio.run(ops.delete_audit_impl(audit_id, auth_token=owner))
    assert preview["status"] == "confirmation_required"
    # Nothing deleted yet.
    assert asyncio.run(ops.get_audit_impl(audit_id, auth_token=owner))["status"] == "success"

    deleted = asyncio.run(ops.delete_audit_impl(audit_id, confirm=True, auth_token=owner))
    assert deleted["status"] == "success" and deleted["deleted"] is True
    gone = asyncio.run(ops.get_audit_impl(audit_id, auth_token=owner))
    assert gone["status"] == "error"


def test_update_discrepancy_status_confirm_gate():
    auditor = _token("auditor@tradeloom.app")
    finding_id = _alpha_finding()

    invalid = asyncio.run(ops.update_discrepancy_status_impl(finding_id, "bogus_status", confirm=True, auth_token=auditor))
    assert invalid["status"] == "error"

    preview = asyncio.run(ops.update_discrepancy_status_impl(finding_id, "under_review", auth_token=auditor))
    assert preview["status"] == "confirmation_required" and preview["proposed_status"] == "under_review"
    db = SessionLocal()
    try:
        assert db.get(Finding, finding_id).status == "open"
    finally:
        db.close()

    applied = asyncio.run(ops.update_discrepancy_status_impl(finding_id, "under_review", confirm=True, auth_token=auditor))
    assert applied["status"] == "success" and applied["finding"]["status"] == "under_review"


# --------------------------------------------------------------------------- #
# Authorization, isolation, security tools
# --------------------------------------------------------------------------- #

def test_cross_tenant_isolation():
    beta = _token("beta@tradeloom.app")
    result = asyncio.run(ops.get_audit_impl(_alpha_audit(), auth_token=beta))
    assert result["status"] == "error" and result["error_type"] == "MCPResourceNotFoundError"
    listed = asyncio.run(ops.list_audits_impl(auth_token=beta))
    refs = [a["reference"] for a in listed["items"]]
    assert "TG-MCP-001" not in refs and "BETA-MCP-001" in refs


def test_security_activity_and_permissions_tools():
    viewer = _token("viewer@tradeloom.app")
    owner = _token("demo@tradeloom.app")

    events = asyncio.run(ops.get_security_events_impl(auth_token=viewer))
    assert events["status"] == "success" and events["scope"] == "self"
    org_events = asyncio.run(ops.get_security_events_impl(auth_token=owner))
    assert org_events["scope"] == "organization"

    perms = asyncio.run(ops.get_user_permissions_impl(auth_token=viewer))
    assert perms["role"] == "viewer" and "create_audit" not in perms["available_tools"]
    owner_perms = asyncio.run(ops.get_user_permissions_impl(auth_token=owner))
    assert "create_audit" in owner_perms["available_tools"]

    denied = asyncio.run(ops.get_login_history_impl(email="demo@tradeloom.app", auth_token=viewer))
    assert denied["status"] == "error"
    own = asyncio.run(ops.get_login_history_impl(auth_token=viewer))
    assert own["status"] == "success" and isinstance(own["items"], list)

    activity = asyncio.run(ops.get_activity_logs_impl(auth_token=viewer))
    assert activity["status"] == "success" and activity["scope"] == "self"


def test_mcp_audit_log_persisted():
    auditor = _token("auditor@tradeloom.app")
    result = asyncio.run(ops.list_documents_impl(_alpha_audit(), auth_token=auditor))
    assert result["status"] == "success"
    db = SessionLocal()
    try:
        row = (db.query(MCPToolAuditLog).filter(MCPToolAuditLog.tool_name == "list_documents")
               .order_by(MCPToolAuditLog.created_at.desc()).first())
        assert row is not None and row.status == "success" and row.user_id
    finally:
        db.close()


def test_concurrent_reads():
    # Concurrent in-flight tool calls via asyncio.gather. (Threaded execution
    # against the harness's single shared SQLite connection is not safe and
    # is a test-harness limitation, not an application-path property.)
    auditor = _token("auditor@tradeloom.app")
    audit_id = _alpha_audit()

    async def batch():
        return await asyncio.gather(
            *[ops.get_audit_impl(audit_id, auth_token=auditor) for _ in range(8)]
        )

    results = asyncio.run(batch())
    assert len(results) == 8 and all(r["status"] == "success" for r in results)


# --------------------------------------------------------------------------- #
# Documents / upload / reports
# --------------------------------------------------------------------------- #

def test_document_tools_and_upload_validation():
    auditor = _token("auditor@tradeloom.app")
    audit_id = _alpha_audit()

    docs = asyncio.run(ops.list_documents_impl(audit_id, auth_token=auditor))
    assert docs["status"] == "success" and len(docs["items"]) >= 2

    doc_id = docs["items"][0]["id"]
    assert "stored_path" not in docs["items"][0]
    one = asyncio.run(ops.get_document_impl(doc_id, auth_token=auditor))
    assert one["status"] == "success" and "stored_path" not in one["document"]
    fields = asyncio.run(ops.extract_document_fields_impl(doc_id, auth_token=auditor))
    assert fields["status"] == "success" and "untrusted_content_notice" in fields

    bad = asyncio.run(ops.upload_document_impl(audit_id, "x.pdf", "!!!not-base64!!!", auth_token=auditor))
    assert bad["status"] == "error"
    fake = asyncio.run(ops.upload_document_impl(
        audit_id, "fake.pdf", base64.b64encode(b"this is not a pdf").decode(), auth_token=auditor))
    assert fake["status"] == "success" and fake["results"][0]["ok"] is False  # magic-byte rejection inside reused path


def test_upload_document_success_minimal_pdf():
    auditor = _token("auditor@tradeloom.app")
    audit_id = _alpha_audit()
    pdf = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF"
    )
    result = asyncio.run(ops.upload_document_impl(
        audit_id, "remote_upload.pdf", base64.b64encode(pdf).decode(), auth_token=auditor))
    assert result["status"] == "success", result
    assert result["results"][0]["ok"] is True, result
    # Clean up the stored file written by the reused upload path.
    db = SessionLocal()
    try:
        doc = db.query(Document).filter(Document.audit_id == audit_id,
                                        Document.original_filename == "remote_upload.pdf").first()
        if doc and doc.stored_path:
            Path(doc.stored_path).unlink(missing_ok=True)
    finally:
        db.close()


def test_rewrite_and_export_preserve_findings():
    auditor = _token("auditor@tradeloom.app")
    audit_id = _alpha_audit()
    db = SessionLocal()
    try:
        before = db.query(Finding).filter(Finding.audit_id == audit_id).count()
    finally:
        db.close()

    rewrite = asyncio.run(ops.rewrite_audit_report_impl(audit_id, style="executive", auth_token=auditor))
    assert rewrite["status"] == "success" and rewrite["draft_only"] is True
    assert "TG-MCP-001" in rewrite["report_markdown"]

    exported = asyncio.run(ops.export_audit_report_impl(audit_id, format="json", auth_token=auditor))
    assert exported["status"] == "success" and exported["total"] >= 1
    csv_export = asyncio.run(ops.export_audit_report_impl(audit_id, format="csv", auth_token=auditor))
    assert "Invoice total exceeds LC amount" in csv_export["content"]

    db = SessionLocal()
    try:
        after = db.query(Finding).filter(Finding.audit_id == audit_id).count()
    finally:
        db.close()
    assert before == after
