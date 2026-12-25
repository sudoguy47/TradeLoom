"""Security-hardening regression suite (post-audit verification).

Covers: Argon2id + legacy-hash upgrade, password policy, refresh-token
rotation/reuse detection, token-version revocation (password change/reset),
DB-backed login throttling, security headers, auto-seed guard, path
traversal, PDF page limits, MIME spoofing, MFA lifecycle, email
verification, and the security-event trail with RBAC.
"""
import hashlib
import secrets as _secrets

import pyotp
import pytest

from app.config import get_settings
from app.main import _should_auto_seed
from app.security import hash_password, needs_rehash, validate_password_strength, verify_password
from app.services.storage import resolve_owned_path

STRONG = "Str0ng-Passphrase-99"
FIXTURE_PW = "Secret123!"


def _login(client, email="dual@tradeloom.app", password=FIXTURE_PW):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Password hashing & policy
# ---------------------------------------------------------------------------

def test_new_passwords_use_argon2id_and_verify():
    h = hash_password(STRONG)
    assert h.startswith("$argon2id$")
    assert verify_password(STRONG, h)
    assert not verify_password("wrong-password", h)
    assert not needs_rehash(h)


def test_legacy_pbkdf2_hash_still_verifies_and_needs_rehash():
    salt = _secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", FIXTURE_PW.encode(), salt.encode(), 200_000)
    legacy = f"pbkdf2_sha256$200000${salt}${dk.hex()}"
    assert verify_password(FIXTURE_PW, legacy)
    assert not verify_password("nope-nope", legacy)
    assert needs_rehash(legacy)


def test_password_policy_rejects_common_passwords():
    assert validate_password_strength("password123") is not None
    assert validate_password_strength("12345678") is not None
    assert validate_password_strength("short") is not None
    assert validate_password_strength(STRONG) is None
    assert validate_password_strength("a very long passphrase indeed") is None


def test_register_rejects_common_password(client):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Weak Pass", "email": "weak@example.com",
        "password": "password123", "organization_name": "Weak Org",
    })
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Token lifecycle: rotation, reuse detection, revocation
# ---------------------------------------------------------------------------

def test_refresh_rotation_and_reuse_revokes_family(client, test_setup):
    login_resp = _login(client)
    assert login_resp.status_code == 200, login_resp.text
    pair = login_resp.json()
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert r1.status_code == 200, r1.text
    rotated = r1.json()
    assert rotated["refresh_token"] != pair["refresh_token"]
    # Reuse of the rotated-out token signals theft.
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert reuse.status_code == 401
    # Family revocation + token-version bump kill the successor pair too.
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rotated["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_auth(rotated["access_token"])).status_code == 401


def test_password_change_revokes_existing_tokens(client, test_setup):
    pair = _login(client).json()
    headers = _auth(pair["access_token"])
    r = client.post("/api/v1/me/password", headers=headers,
                      json={"current_password": FIXTURE_PW, "new_password": "N3w-Strong-Passphrase"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]}).status_code == 401
    # New password works.
    assert _login(client, password="N3w-Strong-Passphrase").status_code == 200


def test_password_reset_revokes_existing_tokens(client):
    reg = client.post("/api/v1/auth/register", json={
        "full_name": "Reset User", "email": "resetme@example.com",
        "password": STRONG, "organization_name": "Reset Org",
    })
    assert reg.status_code == 200, reg.text
    old_access = reg.json()["access_token"]
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "resetme@example.com"})
    assert forgot.status_code == 200
    dev_token = forgot.json().get("dev_reset_token")
    assert dev_token, "development env must expose dev reset token for this test"
    reset = client.post("/api/v1/auth/reset-password", json={
        "token": dev_token, "new_password": "An0ther-Strong-Passphrase",
    })
    assert reset.status_code == 200, reset.text
    assert client.get("/api/v1/auth/me", headers=_auth(old_access)).status_code == 401
    # Single-use: replaying the reset token fails.
    replay = client.post("/api/v1/auth/reset-password", json={
        "token": dev_token, "new_password": "An0ther-Strong-Passphrase",
    })
    assert replay.status_code == 400


# ---------------------------------------------------------------------------
# Login throttling & security headers
# ---------------------------------------------------------------------------

def test_login_throttles_after_repeated_failures(client):
    for _ in range(10):
        assert _login(client, password="wrong-password").status_code == 401
    blocked = _login(client)  # correct password, but throttled
    assert blocked.status_code == 429


def test_security_headers_present(client):
    r = client.get("/api/v1/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "default-src 'none'" in r.headers.get("Content-Security-Policy", "")
    r2 = client.get("/api/v1/auth/me")  # auth responses are never cached
    assert r2.headers.get("Cache-Control") == "no-store"


def test_auto_seed_never_in_production(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert _should_auto_seed() is False
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    assert _should_auto_seed() is False
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert _should_auto_seed() is True


# ---------------------------------------------------------------------------
# File / document security
# ---------------------------------------------------------------------------

def test_resolve_owned_path_blocks_sibling_prefix_escape():
    base = get_settings().STORAGE_DIR
    evil = f"{base}-evil/secret.txt"
    with pytest.raises(ValueError):
        resolve_owned_path(evil)
    ok = resolve_owned_path(f"{base}/org/audit/doc.pdf")
    assert str(ok).endswith("doc.pdf")


def test_pdf_page_limit_enforced(tmp_path, monkeypatch):
    import pymupdf

    path = tmp_path / "many.pdf"
    doc = pymupdf.open()
    for _ in range(5):
        page = doc.new_page()
        page.insert_text((72, 72), "hello trade document")
    doc.save(str(path))
    doc.close()
    monkeypatch.setattr(get_settings(), "MAX_PAGES", 2)
    from app.services.extraction import inspect_pdf

    with pytest.raises(ValueError, match="page limit"):
        inspect_pdf(str(path))


def test_upload_rejects_mime_spoofed_content(client, test_setup):
    headers = _auth(test_setup["token_dual"])
    files = {"files": ("fake.pdf", b"this is definitely not a pdf", "application/pdf")}
    r = client.post(f"/api/v1/audits/{test_setup['audit_alpha'].id}/documents", files=files, headers=headers)
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert results and results[0]["ok"] is False


# ---------------------------------------------------------------------------
# MFA lifecycle
# ---------------------------------------------------------------------------

def test_mfa_full_lifecycle(client, test_setup):
    pair = _login(client).json()
    headers = _auth(pair["access_token"])

    enroll = client.post("/api/v1/auth/mfa/enroll", headers=headers)
    assert enroll.status_code == 200, enroll.text
    secret = enroll.json()["secret"]
    assert enroll.json()["otpauth_uri"].startswith("otpauth://")

    bad = client.post("/api/v1/auth/mfa/confirm", headers=headers, json={"code": "000000"})
    assert bad.status_code == 400

    confirm = client.post("/api/v1/auth/mfa/confirm", headers=headers,
                          json={"code": pyotp.TOTP(secret).now()})
    assert confirm.status_code == 200, confirm.text
    recovery_codes = confirm.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    # Login now demands the second factor: no tokens without a code.
    challenge = _login(client).json()
    assert challenge.get("mfa_required") is True
    assert "access_token" not in challenge
    mfa_token = challenge["mfa_token"]

    wrong = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": "000000"})
    assert wrong.status_code == 401

    ok = client.post("/api/v1/auth/mfa/verify",
                     json={"mfa_token": mfa_token, "code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 200, ok.text
    assert client.get("/api/v1/auth/me", headers=_auth(ok.json()["access_token"])).status_code == 200

    # Recovery code works exactly once.
    challenge2 = _login(client).json()
    rec = client.post("/api/v1/auth/mfa/verify",
                      json={"mfa_token": challenge2["mfa_token"], "code": recovery_codes[0]})
    assert rec.status_code == 200, rec.text
    challenge3 = _login(client).json()
    replay = client.post("/api/v1/auth/mfa/verify",
                         json={"mfa_token": challenge3["mfa_token"], "code": recovery_codes[0]})
    assert replay.status_code == 401

    # Disable requires password + valid code.
    headers2 = _auth(ok.json()["access_token"])
    dis = client.post("/api/v1/auth/mfa/disable", headers=headers2,
                      json={"code": pyotp.TOTP(secret).now(), "password": FIXTURE_PW})
    assert dis.status_code == 200, dis.text
    after = _login(client).json()
    assert "access_token" in after and not after.get("mfa_required")


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------

def test_email_verification_single_use(client, db_session):
    reg = client.post("/api/v1/auth/register", json={
        "full_name": "Verify Me", "email": "verifyme@example.com",
        "password": STRONG, "organization_name": "Verify Org",
    })
    assert reg.status_code == 200, reg.text
    token = reg.json().get("dev_verification_token")
    assert token, "development env must expose dev verification token for this test"
    v = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert v.status_code == 200, v.text
    replay = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert replay.status_code == 400


# ---------------------------------------------------------------------------
# Security events + RBAC
# ---------------------------------------------------------------------------

def test_security_events_recorded_and_admin_only(client, test_setup):
    _login(client, password="wrong-password")
    pair = _login(client).json()
    headers = _auth(pair["access_token"])
    r = client.get("/api/v1/auth/security/events", headers=headers)
    assert r.status_code == 200, r.text
    types = {e["event_type"] for e in r.json()["items"]}
    assert "login_failure" in types
    assert "login_success" in types

    viewer_headers = _auth(test_setup["token_beta_auditor"])  # auditor in beta org
    assert client.get("/api/v1/auth/security/events", headers=viewer_headers).status_code == 403


def test_email_template_includes_audit_documents_and_discrepancies():
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.services.notifications.email_provider import render_domain_event_email
    from app.services.notifications.events import build_domain_event

    audit = SimpleNamespace(
        id="audit-1", organization_id="org-1", reference="TG-DISC-1", status="review_required",
        lc_number="LC-2026-00117", applicant="GLOBAL RETAIL GMBH", beneficiary="APEX GARMENTS LTD",
        currency="USD", transaction_type="export",
        created_at=datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc),
    )
    finding = SimpleNamespace(
        severity="high", title="Invoice total must not exceed LC amount (plus tolerance)",
        rule_reference="UCP 600 Art. 18(a)", category="financial", status="open",
        expected_value="<= 131,250.00", actual_value="132,500.00",
        difference="Invoice exceeds allowed LC amount by 1,250.00",
        suggested_action="Request an LC amendment for the higher amount.",
    )
    evt = build_domain_event(
        event_id="evt-test-1", event_type="audit.completed", organization_id="org-1",
        audit=audit, findings=[finding],
        documents=[{"filename": "Invoice_INV-2026-0042.pdf", "document_type": "commercial_invoice", "page_count": 1, "status": "processed"}],
    )
    subject, text, html_body = render_domain_event_email(evt)
    assert "TG-DISC-1" in subject
    for needle in ["LC-2026-00117", "GLOBAL RETAIL GMBH", "APEX GARMENTS LTD",
                   "Invoice_INV-2026-0042.pdf", "Commercial Invoice",
                   "Invoice exceeds allowed LC amount by 1,250.00", "132,500.00"]:
        assert needle in text, needle
        assert needle in html_body, needle


def test_resend_provider_posts_to_api(monkeypatch):
    import app.services.notifications.email_provider as ep

    calls = {}

    class FakeResp:
        status_code = 201

        def json(self):
            return {"id": "email_123"}

        @property
        def text(self):
            return ""

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["url"] = url
        calls["headers"] = headers
        calls["json"] = json
        return FakeResp()

    monkeypatch.setattr(ep.httpx, "post", fake_post)
    settings = get_settings()
    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(settings, "RESEND_FROM", "onboarding@resend.dev")

    provider = ep.ResendEmailProvider()
    assert provider.is_configured()
    msg = ep.OutboundEmail(to_addresses=["owner@example.com"], subject="Hi", text_body="Body", html_body="<p>Body</p>", event_id="e1")
    result = provider.send(msg)
    assert result.ok and result.status == "delivered"
    assert calls["url"] == "https://api.resend.com/emails"
    assert calls["headers"]["Authorization"] == "Bearer re_test_key"
    assert calls["json"]["from"] == "onboarding@resend.dev"
    assert calls["json"]["to"] == ["owner@example.com"]


def test_in_app_notification_lifecycle(client, db_session, test_setup):
    from app.services.notifications import dispatch_notification_event, EVENT_AUDIT_STARTED

    audit = test_setup["audit_alpha"]
    logs = dispatch_notification_event(db_session, audit.organization_id, EVENT_AUDIT_STARTED, audit=audit)
    in_app = [l for l in logs if l.channel == "in_app"]
    assert len(in_app) == 1 and in_app[0].status == "pending"

    headers = _auth(test_setup["token_dual"])
    pending = client.get("/api/v1/notifications?status=pending&channel=in_app", headers=headers)
    assert pending.status_code == 200 and pending.json()["total"] == 1

    read = client.post(f"/api/v1/notifications/{in_app[0].id}/read", headers=headers, json={})
    assert read.status_code == 200 and read.json()["status"] == "acknowledged"
    pending2 = client.get("/api/v1/notifications?status=pending&channel=in_app", headers=headers)
    assert pending2.json()["total"] == 0


def test_cross_tenant_audit_access_still_denied(client, test_setup):
    outsider = _auth(test_setup["token_outsider"])
    r = client.get(f"/api/v1/audits/{test_setup['audit_alpha'].id}", headers=outsider)
    assert r.status_code == 404
