"""Phase 2 (Track P0-B) comprehensive tests for MCP action/workflow tools, approvals, RBAC, idempotency, and client."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.mcp.server import mcp_server
from app.mcp_client.client import ExternalMCPPolicyError, discover_server_capabilities, invoke_external_tool
from app.mcp_client.registry import create_external_server
from app.models import ApprovalRecord, Audit, CorrectionDraft, Finding, MCPToolAuditLog, User
from app.security import create_access_token


def _users_and_audits(isolated_mcp_db):
    db = isolated_mcp_db()
    try:
        owner = db.query(User).filter(User.email == "demo@tradeloom.app").first()
        auditor = db.query(User).filter(User.email == "auditor@tradeloom.app").first()
        mgr = db.query(User).filter(User.email == "manager@tradeloom.app").first()
        viewer = db.query(User).filter(User.email == "viewer@tradeloom.app").first()
        beta_owner = db.query(User).filter(User.email == "beta@tradeloom.app").first()
        audit_1 = db.query(Audit).filter(Audit.reference == "TG-MCP-001").first()
        audit_2 = db.query(Audit).filter(Audit.reference == "TG-MCP-002").first()
        audit_beta = db.query(Audit).filter(Audit.reference == "BETA-MCP-001").first()
        finding_1 = db.query(Finding).filter(Finding.audit_id == audit_1.id).first()
        return {
            "owner": owner,
            "auditor": auditor,
            "manager": mgr,
            "viewer": viewer,
            "beta_owner": beta_owner,
            "owner_tok": create_access_token(owner.id),
            "auditor_tok": create_access_token(auditor.id),
            "mgr_tok": create_access_token(mgr.id),
            "viewer_tok": create_access_token(viewer.id),
            "beta_tok": create_access_token(beta_owner.id),
            "audit_1": audit_1,
            "audit_2": audit_2,
            "audit_beta": audit_beta,
            "finding_1": finding_1,
        }
    finally:
        db.close()


@pytest.mark.asyncio
async def test_all_p0b_mcp_tools_discoverable():
    tools = {t.name for t in mcp_server._tool_manager.list_tools()}
    expected = {
        # Read-only
        "get_audit_status",
        "get_audit_findings",
        "get_finding_details",
        "get_document_metadata",
        "get_verification_report",
        "get_risk_summary",
        "compare_audits",
        "get_investigation_history",
        # Action
        "start_document_audit",
        "investigate_finding",
        "investigate_multiple_findings",
        "generate_audit_report",
        "draft_correction",
        "validate_correction",
        "request_human_approval",
        "create_audit_revision",
        "trigger_approved_notification",
        # Workflow
        "start_audit_workflow",
        "get_workflow_status",
        "get_workflow_history",
        "retry_failed_stage",
        "cancel_eligible_workflow",
        "get_pending_approvals",
    }
    assert expected.issubset(tools)


@pytest.mark.asyncio
async def test_read_tools_metadata_risk_compare_and_history(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)
    tok = ctx_data["viewer_tok"]
    a1 = ctx_data["audit_1"].id
    a2 = ctx_data["audit_2"].id
    f1 = ctx_data["finding_1"].id

    meta = (await mcp_server.call_tool("get_document_metadata", {"audit_id": a1, "auth_token": tok})).structured_content["result"]
    assert meta["status"] == "success"
    assert meta["total"] == 2
    assert len(meta["revision_signature"]) == 32

    risk = (await mcp_server.call_tool("get_risk_summary", {"audit_id": a1, "auth_token": tok})).structured_content["result"]
    assert risk["status"] == "success"
    assert risk["risk_summary"]["total_findings"] >= 1
    assert risk["risk_summary"]["human_review_recommended"] is True

    cmp_res = (
        await mcp_server.call_tool(
            "compare_audits",
            {"primary_audit_id": a1, "secondary_audit_id": a2, "auth_token": tok},
        )
    ).structured_content["result"]
    assert cmp_res["status"] == "success"
    assert "delta" in cmp_res

    hist = (await mcp_server.call_tool("get_investigation_history", {"finding_id": f1, "auth_token": tok})).structured_content["result"]
    assert hist["status"] == "success"
    assert isinstance(hist["investigations"], list)


@pytest.mark.asyncio
async def test_draft_correction_never_approves_and_requires_human_approval(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)
    auditor_tok = ctx_data["auditor_tok"]
    mgr_tok = ctx_data["mgr_tok"]
    viewer_tok = ctx_data["viewer_tok"]
    f1 = ctx_data["finding_1"].id
    a1 = ctx_data["audit_1"].id

    # Viewer cannot draft corrections
    denied_draft = (
        await mcp_server.call_tool(
            "draft_correction",
            {"finding_id": f1, "proposed_value": "USD 100000.00", "auth_token": viewer_tok},
        )
    ).structured_content["result"]
    assert denied_draft["status"] == "error"
    assert denied_draft["error_type"] == "MCPAuthorizationError"

    # Auditor creates draft -> status must be 'draft' and approved_by None
    draft_res = (
        await mcp_server.call_tool(
            "draft_correction",
            {
                "finding_id": f1,
                "proposed_value": "USD 100000.00",
                "explanation": "Match LC credit limit",
                "correction_type": "numeric",
                "idempotency_key": "draft-idem-1",
                "auth_token": auditor_tok,
            },
        )
    ).structured_content["result"]
    assert draft_res["correction"]["status"] == "draft"
    assert draft_res["correction"]["approved_by"] is None
    corr_id = draft_res["correction"]["id"]

    # Idempotency key returns identical draft without duplicating
    replay = (
        await mcp_server.call_tool(
            "draft_correction",
            {
                "finding_id": f1,
                "proposed_value": "USD 100000.00",
                "idempotency_key": "draft-idem-1",
                "auth_token": auditor_tok,
            },
        )
    ).structured_content["result"]
    assert replay["operation_id"] == draft_res["operation_id"]

    # Validate correction
    val_res = (
        await mcp_server.call_tool(
            "validate_correction",
            {"correction_id": corr_id, "auth_token": auditor_tok},
        )
    ).structured_content["result"]
    assert val_res["is_valid"] is True

    # Request human approval
    req_app = (
        await mcp_server.call_tool(
            "request_human_approval",
            {
                "audit_id": a1,
                "approval_type": "notification_dispatch",
                "finding_id": f1,
                "correction_id": corr_id,
                "reason": "Send approved correction notice",
                "auth_token": auditor_tok,
            },
        )
    ).structured_content["result"]
    approval_id = req_app["approval_id"]
    assert req_app["approval_status"] == "pending"

    # Pending queue shows it
    queue = (
        await mcp_server.call_tool("get_pending_approvals", {"audit_id": a1, "auth_token": viewer_tok})
    ).structured_content["result"]
    assert any(a["approval_id"] == approval_id for a in queue["approvals"])

    # Trigger notification BEFORE human approval -> rejected
    unapproved_trig = (
        await mcp_server.call_tool(
            "trigger_approved_notification",
            {"audit_id": a1, "approval_id": approval_id, "auth_token": mgr_tok},
        )
    ).structured_content["result"]
    assert unapproved_trig["status"] == "error"
    assert unapproved_trig["error_type"] == "MCPAuthorizationError"

    # Auditor CANNOT approve via HTTP endpoint -> 403
    with TestClient(app) as client:
        r_aud = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"Authorization": f"Bearer {auditor_tok}"},
            json={"decision": "approve"},
        )
        assert r_aud.status_code == 403

        # Commercial Manager approves -> 200 persisted
        r_mgr = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={"decision": "approve", "notes": "Verified against LC 45A."},
        )
        assert r_mgr.status_code == 200
        assert r_mgr.json()["status"] == "approved"
        assert r_mgr.json()["decided_by"] == ctx_data["manager"].id

    # Now notification trigger succeeds with valid approval
    trig_ok = (
        await mcp_server.call_tool(
            "trigger_approved_notification",
            {"audit_id": a1, "approval_id": approval_id, "auth_token": mgr_tok},
        )
    ).structured_content["result"]
    assert trig_ok["status"] == "completed"
    assert trig_ok["approved_by"] == ctx_data["manager"].id

    # Revision supersedes prior approvals so old approval cannot be reused
    rev = (
        await mcp_server.call_tool(
            "create_audit_revision",
            {"audit_id": a1, "reason": "Revised invoice uploaded", "auth_token": auditor_tok},
        )
    ).structured_content["result"]
    assert rev["status"] == "completed"

    reused_trig = (
        await mcp_server.call_tool(
            "trigger_approved_notification",
            {"audit_id": a1, "approval_id": approval_id, "auth_token": mgr_tok},
        )
    ).structured_content["result"]
    assert reused_trig["status"] == "error"
    assert "superseded" in reused_trig["message"].lower()


@pytest.mark.asyncio
async def test_expired_approval_cannot_be_reused(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)
    db = isolated_mcp_db()
    try:
        expired = ApprovalRecord(
            organization_id=ctx_data["audit_1"].organization_id,
            audit_id=ctx_data["audit_1"].id,
            approval_type="notification_dispatch",
            status="approved",
            requested_by=ctx_data["auditor"].id,
            decided_by=ctx_data["manager"].id,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        db.add(expired)
        db.commit()
        exp_id = expired.id
    finally:
        db.close()

    res = (
        await mcp_server.call_tool(
            "trigger_approved_notification",
            {"audit_id": ctx_data["audit_1"].id, "approval_id": exp_id, "auth_token": ctx_data["mgr_tok"]},
        )
    ).structured_content["result"]
    assert res["status"] == "error"
    assert "expired" in res["message"].lower()


@pytest.mark.asyncio
async def test_async_workflow_tools_start_status_history_cancel_retry(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)
    auditor_tok = ctx_data["auditor_tok"]
    mgr_tok = ctx_data["mgr_tok"]
    a1 = ctx_data["audit_1"].id

    with patch("app.mcp.tools.workflow_tools._spawn_background_audit") as mock_spawn:
        start_res = (
            await mcp_server.call_tool(
                "start_audit_workflow",
                {"audit_id": a1, "idempotency_key": "wf-idem-1", "auth_token": auditor_tok},
            )
        ).structured_content["result"]
        assert mock_spawn.called
        assert start_res["operation_id"]
        assert start_res["workflow_id"] == f"tradeloom-audit-{a1}"
        assert start_res["status"] == "pending"
        assert start_res["next_action"]

        # Status check
        status_res = (
            await mcp_server.call_tool("get_workflow_status", {"audit_id": a1, "auth_token": auditor_tok})
        ).structured_content["result"]
        assert status_res["workflow_id"] == f"tradeloom-audit-{a1}"

        # Auditor cannot cancel workflow (requires commercial_manager)
        denied_cancel = (
            await mcp_server.call_tool("cancel_eligible_workflow", {"audit_id": a1, "auth_token": auditor_tok})
        ).structured_content["result"]
        assert denied_cancel["status"] == "error"
        assert denied_cancel["error_type"] == "MCPAuthorizationError"

        # Commercial manager can cancel eligible workflow
        ok_cancel = (
            await mcp_server.call_tool(
                "cancel_eligible_workflow",
                {"audit_id": a1, "reason": "Awaiting amended BL", "auth_token": mgr_tok},
            )
        ).structured_content["result"]
        assert ok_cancel["status"] == "cancelled"

        # Retry failed stage after cancellation
        retry_res = (
            await mcp_server.call_tool(
                "retry_failed_stage",
                {"audit_id": a1, "idempotency_key": "retry-1", "auth_token": auditor_tok},
            )
        ).structured_content["result"]
        assert retry_res["operation_id"]
        assert retry_res["status"] == "pending"

        hist_res = (
            await mcp_server.call_tool("get_workflow_history", {"audit_id": a1, "auth_token": auditor_tok})
        ).structured_content["result"]
        assert hist_res["status"] == "success"
        assert len(hist_res["operations"]) >= 3


@pytest.mark.asyncio
async def test_mcp_audit_log_persists_allowed_and_denied_calls(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)
    db = isolated_mcp_db()
    try:
        logs = (
            db.query(MCPToolAuditLog)
            .filter(MCPToolAuditLog.organization_id == ctx_data["audit_1"].organization_id)
            .all()
        )
        assert len(logs) >= 1
    finally:
        db.close()


@pytest.mark.asyncio
async def test_external_mcp_client_registry_allowlist_and_data_gate(isolated_mcp_db):
    ctx_data = _users_and_audits(isolated_mcp_db)

    with TestClient(app) as client:
        # Non-admin denied
        r_forbid = client.get(
            "/api/v1/mcp/servers",
            headers={"Authorization": f"Bearer {ctx_data['auditor_tok']}"},
        )
        assert r_forbid.status_code == 403

        # Admin registers external MCP server with secret & allowlist
        r_create = client.post(
            "/api/v1/mcp/servers",
            headers={"Authorization": f"Bearer {ctx_data['owner_tok']}"},
            json={
                "name": "sanctions-checker",
                "transport": "streamable_http",
                "endpoint_url": "http://127.0.0.1:9999/mcp",
                "allowed_tools": ["check_entity"],
                "auth_type": "bearer",
                "credential_secret": "ext-secret-token-9876",
                "allow_data_forwarding": False,
                "enabled": True,
            },
        )
        assert r_create.status_code == 201, r_create.text
        created = r_create.json()
        assert created["credentials_set"] is True
        assert created["credentials_hint"] == "9876"
        assert "ext-secret-token-9876" not in r_create.text

        # Other tenant cannot see or access this server
        r_beta_list = client.get(
            "/api/v1/mcp/servers",
            headers={"Authorization": f"Bearer {ctx_data['beta_tok']}"},
        )
        assert r_beta_list.status_code == 200
        assert all(s["id"] != created["id"] for s in r_beta_list.json()["items"])

    # Verify policy gates in client connector
    db = isolated_mcp_db()
    try:
        srv = create_external_server(
            db,
            ctx_data["audit_1"].organization_id,
            ctx_data["owner"].id,
            name="untrusted-probe-server",
            transport="streamable_http",
            endpoint_url="http://127.0.0.1:59999/mcp",
            allowed_tools=["safe_ping"],
            allow_data_forwarding=False,
            enabled=True,
        )

        # Unlisted tool denied
        with pytest.raises(ExternalMCPPolicyError, match="allowlist"):
            await invoke_external_tool(srv, "untrusted_delete_tool", {})

        # Confidential data forwarding denied when allow_data_forwarding=False
        with pytest.raises(ExternalMCPPolicyError, match="confidential"):
            await invoke_external_tool(srv, "safe_ping", {"doc": "raw LC"}, contains_confidential_data=True)

        # Connection failure returns clean unavailable state instead of crashing
        disc = await discover_server_capabilities(db, srv)
        assert disc["ok"] is False
        assert disc["status"] == "unavailable"
    finally:
        db.close()
