"""Phase 1 (Track P0-A) Production Foundation tests:
- FindingComment & CorrectionDraft ORM/router/lifecycle/RBAC fixes
- Audit deletion cascade with FindingInvestigation and NotificationLog
- AI settings RBAC (admin/owner only) and safe provider validation
- Persisted single-use PasswordResetToken (hashed at rest, no log/prod leaks)
- Production secret fail-closed enforcement
- MCP X-Organization-Id cross-tenant consistency
- Desktop LC canonical slot alignment & Alembic migration check
"""
import hashlib
import logging
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from app.config import DEFAULT_N8N_WEBHOOK_SECRET, DEFAULT_SECRET_KEY, Settings
from app.mcp.auth import MCPResourceNotFoundError, verify_mcp_audit, verify_mcp_finding
from app.models import (
    Audit,
    CorrectionDraft,
    Finding,
    FindingComment,
    FindingInvestigation,
    NotificationLog,
    OrganizationMember,
    PasswordResetToken,
    User,
)
from app.security import create_access_token, hash_password


def test_finding_comment_create_and_fetch(client, test_setup, db_session):
    """Verify FindingComment creation & retrieval work cleanly with user_id + comment_type."""
    headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    finding_id = test_setup["finding_alpha"].id

    resp = client.post(
        f"/api/v1/findings/{finding_id}/comments",
        headers=headers,
        json={"body": "Verified invoice unit price against LC clause 45A.", "comment_type": "review"},
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["user_id"] == test_setup["user_dual"].id
    assert created["comment_type"] == "review"
    assert "Verified invoice unit price" in created["body"]

    invalid = client.post(
        f"/api/v1/findings/{finding_id}/comments",
        headers=headers,
        json={"body": "bad type", "comment_type": "unknown_type"},
    )
    assert invalid.status_code == 422

    detail_resp = client.get(f"/api/v1/findings/{finding_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["comments"]) == 1
    assert detail["comments"][0]["comment_type"] == "review"

    db_row = db_session.query(FindingComment).filter(FindingComment.id == created["id"]).first()
    assert db_row is not None
    assert db_row.user_id == test_setup["user_dual"].id


def test_correction_draft_lifecycle_and_rbac(client, test_setup, db_session):
    """Verify CorrectionDraft works with optional doc/field, enforces approval lifecycle & RBAC."""
    # Add an auditor in Org Alpha to verify auditor can draft but cannot approve
    auditor = User(
        email="alpha_auditor@tradeloom.app",
        password_hash=hash_password("Secret123!"),
        full_name="Alpha Auditor",
        is_active=True,
    )
    db_session.add(auditor)
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=test_setup["org_alpha"].id,
            user_id=auditor.id,
            role="auditor",
        )
    )
    db_session.commit()

    auditor_headers = {"Authorization": f"Bearer {create_access_token(auditor.id)}"}
    owner_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    finding_id = test_setup["finding_alpha"].id

    # UI omits document_type and target_field — must still succeed cleanly
    create_resp = client.post(
        f"/api/v1/findings/{finding_id}/corrections",
        headers=auditor_headers,
        json={
            "correction_type": "numeric",
            "proposed_value": "USD 120000.00",
            "explanation": "Re-issue commercial invoice matching LC credit amount.",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    draft = create_resp.json()
    assert draft["status"] == "draft"
    assert draft["proposed_value"] == "USD 120000.00"
    assert draft["approved_by"] is None

    # Applying an unapproved draft must fail with 409
    premature_apply = client.post(f"/api/v1/corrections/{draft['id']}/apply", headers=owner_headers)
    assert premature_apply.status_code == 409

    # Auditor lacks commercial_manager rank -> 403 on approve
    forbidden_approve = client.post(
        f"/api/v1/corrections/{draft['id']}/approve",
        headers=auditor_headers,
        json={"action": "approve"},
    )
    assert forbidden_approve.status_code == 403

    # Owner approves -> status becomes 'approved' and approved_by is recorded
    approve_resp = client.post(
        f"/api/v1/corrections/{draft['id']}/approve",
        headers=owner_headers,
        json={"action": "approve"},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["status"] == "approved"
    assert approved["approved_by"] == test_setup["user_dual"].id

    # Apply approved correction -> status becomes 'applied'
    apply_resp = client.post(f"/api/v1/corrections/{draft['id']}/apply", headers=owner_headers)
    assert apply_resp.status_code == 200
    assert apply_resp.json()["status"] == "applied"

    # Rejecting an already applied draft -> 409
    invalid_reject = client.post(
        f"/api/v1/corrections/{draft['id']}/approve",
        headers=owner_headers,
        json={"action": "reject"},
    )
    assert invalid_reject.status_code == 409

    db_draft = db_session.query(CorrectionDraft).filter(CorrectionDraft.id == draft["id"]).first()
    assert db_draft.status == "applied"
    assert db_draft.approved_by == test_setup["user_dual"].id


def test_delete_audit_cascades_investigations_and_notifications(client, test_setup, db_session):
    """Ensure delete_audit removes FindingInvestigation and NotificationLog child rows cleanly."""
    audit = test_setup["audit_alpha"]
    finding = test_setup["finding_alpha"]
    org = test_setup["org_alpha"]

    inv = FindingInvestigation(
        finding_id=finding.id,
        audit_id=audit.id,
        organization_id=org.id,
        status="unavailable",
        explanation="Offline test",
    )
    notif = NotificationLog(
        organization_id=org.id,
        audit_id=audit.id,
        event_id=f"evt-{audit.id}",
        event_type="audit.completed",
        status="delivered",
    )
    db_session.add_all([inv, notif])
    db_session.commit()

    headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    del_resp = client.delete(f"/api/v1/audits/{audit.id}", headers=headers)
    assert del_resp.status_code == 204, del_resp.text

    assert db_session.get(Audit, audit.id) is None
    assert db_session.query(FindingInvestigation).filter(FindingInvestigation.audit_id == audit.id).count() == 0
    assert db_session.query(NotificationLog).filter(NotificationLog.audit_id == audit.id).count() == 0


def test_ai_settings_rbac_and_safe_provider_validation(client, test_setup):
    """Restrict /org/ai-settings GET/PUT/TEST to admin/owner and reject unsupported DB providers cleanly."""
    # user_dual is viewer in Org Beta -> must get 403 on GET/PUT
    viewer_headers = {
        "Authorization": f"Bearer {test_setup['token_dual']}",
        "X-Organization-Id": test_setup["org_beta"].id,
    }
    assert client.get("/api/v1/org/ai-settings", headers=viewer_headers).status_code == 403
    assert client.put("/api/v1/org/ai-settings", headers=viewer_headers, json={"provider": "openai"}).status_code == 403

    # beta_auditor is auditor in Org Beta -> must get 403 on GET
    auditor_headers = {"Authorization": f"Bearer {test_setup['token_beta_auditor']}"}
    assert client.get("/api/v1/org/ai-settings", headers=auditor_headers).status_code == 403

    # user_dual is owner in Org Alpha -> GET allowed, unsupported DB provider gives clean 422 (never AttributeError)
    owner_headers = {
        "Authorization": f"Bearer {test_setup['token_dual']}",
        "X-Organization-Id": test_setup["org_alpha"].id,
    }
    assert client.get("/api/v1/org/ai-settings", headers=owner_headers).status_code == 200

    bad_put = client.put(
        "/api/v1/org/ai-settings",
        headers=owner_headers,
        json={"provider": "deepseek", "enabled": True},
    )
    assert bad_put.status_code == 422

    bad_test = client.post(
        "/api/v1/org/ai-settings/test",
        headers=owner_headers,
        json={"provider": "nonexistent"},
    )
    assert bad_test.status_code == 422

    # Testing deepseek without DB column must not raise AttributeError when api_key is absent -> clean 422
    no_key_deepseek = client.post(
        "/api/v1/org/ai-settings/test",
        headers=owner_headers,
        json={"provider": "deepseek"},
    )
    assert no_key_deepseek.status_code == 422


def test_password_reset_persisted_single_use_and_no_log_leak(client, test_setup, db_session, capsys):
    """Verify password reset tokens are SHA-256 hashed in DB, single-use, and omitted in production."""
    user = test_setup["user_dual"]
    dev_settings = Settings(ENVIRONMENT="development")
    prod_settings = Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40)

    # In production, dev_reset_token must not be returned
    with patch("app.routers.auth.get_settings", return_value=prod_settings):
        prod_resp = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert prod_resp.status_code == 200
    assert "dev_reset_token" not in prod_resp.json()

    # In development, dev_reset_token is returned without printing secret to stdout
    with patch("app.routers.auth.get_settings", return_value=dev_settings):
        dev_resp = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert dev_resp.status_code == 200
    raw_token = dev_resp.json().get("dev_reset_token")
    assert raw_token
    captured = capsys.readouterr()
    assert raw_token not in captured.out

    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    token_row = db_session.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()
    assert token_row is not None
    assert token_row.used_at is None

    # Use reset token once
    reset_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "NewStrongPassword123!"},
    )
    assert reset_resp.status_code == 200

    # Reuse must fail
    reuse_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword123!"},
    )
    assert reuse_resp.status_code == 400

    # Expired token must fail
    expired_raw = "expired-test-token-value"
    db_session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hashlib.sha256(expired_raw.encode("utf-8")).hexdigest(),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
    )
    db_session.commit()
    exp_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": expired_raw, "new_password": "AnotherPassword123!"},
    )
    assert exp_resp.status_code == 400


def test_production_secret_validation():
    """Staging/production environments must reject default or weak cryptographic secrets."""
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(ENVIRONMENT="production", SECRET_KEY=DEFAULT_SECRET_KEY).validate_production_security()

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(ENVIRONMENT="staging", SECRET_KEY="short").validate_production_security()

    with pytest.raises(RuntimeError, match="N8N_WEBHOOK_SECRET"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a-very-strong-production-secret-key-at-least-32-chars",
            N8N_WEBHOOK_URL="https://n8n.example.com/webhook",
            N8N_WEBHOOK_SECRET=DEFAULT_N8N_WEBHOOK_SECRET,
        ).validate_production_security()

    # Valid production config passes cleanly
    Settings(
        ENVIRONMENT="production",
        SECRET_KEY="a-very-strong-production-secret-key-at-least-32-chars",
        N8N_WEBHOOK_URL="https://n8n.example.com/webhook",
        N8N_WEBHOOK_SECRET="strong-webhook-signing-secret-123456",
    ).validate_production_security()


def test_mcp_expected_org_id_blocks_cross_org_mismatch(db_session, test_setup):
    """Dual-org user scoping via X-Organization-Id=OrgAlpha cannot inspect OrgBeta audit/finding."""
    user_dual = test_setup["user_dual"]
    org_alpha_id = test_setup["org_alpha"].id
    audit_beta_id = test_setup["audit_beta"].id
    finding_beta_id = test_setup["finding_beta"].id

    with pytest.raises(MCPResourceNotFoundError):
        verify_mcp_audit(db_session, user_dual, audit_beta_id, min_role="viewer", expected_org_id=org_alpha_id)

    with pytest.raises(MCPResourceNotFoundError):
        verify_mcp_finding(db_session, user_dual, finding_beta_id, min_role="viewer", expected_org_id=org_alpha_id)


def test_desktop_gui_uses_canonical_lc_slot():
    """Ensure desktop GUI no longer uses the invalid 'letter_of_credit' slot key."""
    desktop_path = Path(__file__).resolve().parents[2] / "desktop" / "tradeloom_native_gui.py"
    src = desktop_path.read_text(encoding="utf-8")
    assert '"letter_of_credit"' not in src
    assert '"lc": DocumentSlot("lc"' in src


def test_alembic_upgrade_head_on_fresh_sqlite(tmp_path):
    """Verify full Alembic migration chain applies cleanly on a fresh database."""
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_verify.db"
    env = {"DATABASE_URL": f"sqlite:///{db_file}"}
    import os

    full_env = {**os.environ, **env}
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=full_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Alembic upgrade failed:\n{proc.stdout}\n{proc.stderr}"


def test_deployment_manifests_valid():
    """Validate Docker Compose YAML structure and non-root/healthcheck Dockerfile directives."""
    repo_root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    assert "services" in compose
    for svc in ("postgres", "backend", "frontend", "temporal", "n8n", "mailpit", "temporal-worker"):
        assert svc in compose["services"]

    backend_df = (repo_root / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "alembic upgrade head" in backend_df
    assert "HEALTHCHECK" in backend_df
    assert "USER tradeloom" in backend_df

    frontend_df = (repo_root / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "HEALTHCHECK" in frontend_df
    assert "USER nextjs" in frontend_df
