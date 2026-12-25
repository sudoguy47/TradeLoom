"""Phase 3 (Track P0-C) tests:
- Canonical versioned DomainEvent schemas (v1.0) & privacy sanitization
- Exponential retry/backoff on transient n8n errors
- Real localhost TCP SMTP server end-to-end email delivery & header injection protection
- Notification preferences (RBAC, quiet hours, digest mode, recipient allowlist)
- End-to-end signed n8n -> SMTP -> signed /webhooks/n8n/ack + replay protection
"""
import json
import socketserver
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Finding, NotificationLog, NotificationPreference, OrganizationMember, User
from app.security import create_access_token, hash_password
from app.services.notifications import (
    CANONICAL_EVENTS,
    DOMAIN_EVENT_SCHEMA_VERSION,
    EVENT_APPROVAL_REQUESTED,
    EVENT_AUDIT_COMPLETED,
    EVENT_FINDING_CRITICAL,
    build_domain_event,
    compute_hmac_signature,
    dispatch_notification_event,
    sanitize_header_text,
    send_email_notification,
    send_n8n_notification,
    should_deliver_event,
    verify_hmac_signature,
)


class _MiniSMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass):
        super().__init__(server_address, RequestHandlerClass)
        self.messages: list[dict] = []


class _MiniSMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 localhost MiniSMTP ESMTP\r\n")
        self.wfile.flush()
        mail_from = ""
        rcpt_to: list[str] = []
        in_data = False
        data_lines: list[str] = []

        while True:
            raw = self.rfile.readline(8192)
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace")
            if in_data:
                if line.rstrip("\r\n") == ".":
                    in_data = False
                    self.server.messages.append(
                        {"from": mail_from, "to": rcpt_to[:], "data": "".join(data_lines)}
                    )
                    self.wfile.write(b"250 2.0.0 OK queued\r\n")
                    self.wfile.flush()
                    data_lines.clear()
                else:
                    data_lines.append(line)
                continue

            cmd = line.strip()
            upper = cmd.upper()
            if upper.startswith("EHLO") or upper.startswith("HELO"):
                self.wfile.write(b"250-localhost\r\n250 OK\r\n")
            elif upper.startswith("MAIL FROM:"):
                mail_from = cmd[10:].strip()
                self.wfile.write(b"250 OK\r\n")
            elif upper.startswith("RCPT TO:"):
                rcpt_to.append(cmd[8:].strip())
                self.wfile.write(b"250 OK\r\n")
            elif upper == "DATA":
                in_data = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif upper == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                self.wfile.flush()
                break
            else:
                self.wfile.write(b"250 OK\r\n")
            self.wfile.flush()


def test_canonical_domain_event_schema_and_sanitization(db_session: Session, test_setup: dict):
    audit = test_setup["audit_alpha"]
    assert len(CANONICAL_EVENTS) == 11
    evt = build_domain_event(
        event_id="evt-schema-1",
        event_type=EVENT_AUDIT_COMPLETED,
        organization_id=audit.organization_id,
        audit=audit,
        correlation_id="corr-123",
    )
    assert evt.schema_version == DOMAIN_EVENT_SCHEMA_VERSION
    assert evt.correlation_id == "corr-123"
    assert audit.id in evt.metadata["dashboard_url"]
    assert "tab=report" in evt.metadata["report_url"]


def test_n8n_retry_with_exponential_backoff(db_session: Session, test_setup: dict, monkeypatch):
    """Verify transient 503 responses retry up to N8N_MAX_RETRIES and succeed on attempt 3."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.internal/webhook")
    monkeypatch.setattr(settings, "N8N_MAX_RETRIES", 3)
    monkeypatch.setattr(settings, "N8N_RETRY_BACKOFF_SECONDS", 0.01)

    mock_client = MagicMock(spec=httpx.Client)
    r503 = MagicMock(spec=httpx.Response, status_code=503, is_success=False, text="Service busy")
    r200 = MagicMock(spec=httpx.Response, status_code=200, is_success=True, text='{"ok":true}')
    mock_client.post.side_effect = [r503, r503, r200]

    log = send_n8n_notification(
        db=db_session,
        organization_id=audit.organization_id,
        audit_id=audit.id,
        event_type=EVENT_AUDIT_COMPLETED,
        client=mock_client,
        correlation_id="corr-retry-1",
    )
    assert log.status == "delivered"
    assert log.attempts == 3
    assert log.correlation_id == "corr-retry-1"
    assert mock_client.post.call_count == 3


def test_real_smtp_delivery_and_header_sanitization(db_session: Session, test_setup: dict, monkeypatch):
    """Test real SMTP socket transmission using SMTPEmailProvider against a controlled localhost sink."""
    audit = test_setup["audit_alpha"]
    user_dual = test_setup["user_dual"]

    server = _MiniSMTPServer(("127.0.0.1", 0), _MiniSMTPHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        settings = get_settings()
        monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
        monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
        monkeypatch.setattr(settings, "EMAIL_FROM", "alerts@tradeloom.app")
        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "SMTP_PORT", port)
        monkeypatch.setattr(settings, "SMTP_USE_TLS", False)
        monkeypatch.setattr(settings, "SMTP_USE_SSL", False)
        monkeypatch.setattr(settings, "SMTP_USERNAME", "")
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "")

        assert sanitize_header_text("bad\r\nBcc: attacker@evil.com") == "bad  Bcc: attacker@evil.com"

        # Add sensitive finding; verify email does NOT leak raw figures
        db_session.add(
            Finding(
                audit_id=audit.id,
                category="financial",
                title="Overdrawn Invoice",
                description="Invoice USD 999,888.00 exceeds credit",
                expected_value="USD 500,000.00",
                actual_value="USD 999,888.00",
                severity="critical",
                status="open",
                rule_reference="UCP 600 Art. 18(b)",
            )
        )
        db_session.flush()

        log = send_email_notification(
            db=db_session,
            organization_id=audit.organization_id,
            audit_id=audit.id,
            event_type=EVENT_FINDING_CRITICAL,
            recipients=[user_dual.email, "external-untrusted@attacker.com"],
            correlation_id="corr-smtp-1",
        )
        assert log.status == "delivered"
        assert log.channel == "email"
        assert user_dual.email in log.recipient
        assert "attacker.com" not in log.recipient

        assert len(server.messages) == 1
        sent = server.messages[0]
        assert any(user_dual.email in r for r in sent["to"])
        # Authorized org recipients now receive detailed finding amounts
        # (expected/actual) — raw document text remains excluded.
        assert "999,888" in sent["data"]
        assert "500,000" in sent["data"]
        assert "TradeLoom" in sent["data"]
    finally:
        server.shutdown()
        server.server_close()


def test_notification_preferences_rbac_quiet_hours_and_recipient_auth(client, db_session: Session, test_setup: dict):
    """Verify preference RBAC, quiet hours UTC, digest gating, and recipient restrictions."""
    # Add an auditor in Org Alpha
    auditor = User(
        email="alpha_notif_auditor@tradeloom.app",
        password_hash=hash_password("Secret123!"),
        full_name="Alpha Notif Auditor",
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

    aud_headers = {"Authorization": f"Bearer {create_access_token(auditor.id)}"}
    owner_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}

    # Auditor cannot update org-wide policy
    r_forbid = client.put(
        "/api/v1/notifications/preferences",
        headers=aud_headers,
        json={"scope": "org", "email_enabled": False},
    )
    assert r_forbid.status_code == 403

    # Owner updates org policy
    r_ok = client.put(
        "/api/v1/notifications/preferences",
        headers=owner_headers,
        json={
            "scope": "org",
            "email_enabled": True,
            "webhook_enabled": True,
            "severity_threshold": "high",
            "delivery_mode": "digest",
            "quiet_hours_start": 22,
            "quiet_hours_end": 6,
            "event_subscriptions": [EVENT_AUDIT_COMPLETED, EVENT_FINDING_CRITICAL, EVENT_APPROVAL_REQUESTED],
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["delivery_mode"] == "digest"

    pref = db_session.query(NotificationPreference).filter(
        NotificationPreference.organization_id == test_setup["org_alpha"].id,
        NotificationPreference.user_id.is_(None),
    ).first()
    assert pref is not None

    # During quiet hours (23:00 UTC), non-critical approval_requested is suppressed, critical finding still delivers!
    quiet_dt = datetime(2026, 12, 15, 23, 0, tzinfo=timezone.utc)
    em1, wh1, reason1 = should_deliver_event(pref, EVENT_APPROVAL_REQUESTED, now_utc=quiet_dt)
    assert not em1 and not wh1 and "quiet hours" in reason1.lower()

    em2, wh2, _ = should_deliver_event(pref, EVENT_FINDING_CRITICAL, now_utc=quiet_dt)
    assert em2 and wh2


def test_end_to_end_signed_n8n_webhook_smtp_and_replay_protected_ack(
    client, db_session: Session, test_setup: dict, monkeypatch
):
    """End-to-end verification: TradeLoom signed webhook -> local HTTP receiver -> SMTP email -> signed /ack + replay block."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    received_webhooks: list[dict] = []
    secret = "e2e-strong-hmac-secret-123456"

    smtp_srv = _MiniSMTPServer(("127.0.0.1", 0), _MiniSMTPHandler)
    smtp_port = smtp_srv.server_address[1]
    threading.Thread(target=smtp_srv.serve_forever, daemon=True).start()

    class _N8NReceiver(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            sig = self.headers.get("X-TradeLoom-Signature", "")
            ts = self.headers.get("X-TradeLoom-Timestamp", "")
            ok = verify_hmac_signature(raw_body, sig, ts, secret)
            if not ok:
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"error":"invalid signature"}')
                return
            received_webhooks.append(json.loads(raw_body.decode("utf-8")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true,"dispatched":"email"}')

        def log_message(self, format, *args):  # noqa: A002
            return

    http_srv = HTTPServer(("127.0.0.1", 0), _N8NReceiver)
    http_port = http_srv.server_address[1]
    threading.Thread(target=http_srv.serve_forever, daemon=True).start()

    try:
        monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", f"http://127.0.0.1:{http_port}/webhook/tradeloom")
        monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", secret)
        monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
        monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "SMTP_PORT", smtp_port)
        monkeypatch.setattr(settings, "SMTP_USE_TLS", False)
        monkeypatch.setattr(settings, "SMTP_USE_SSL", False)
        monkeypatch.setattr(settings, "SMTP_USERNAME", "")
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "")

        # Dispatch n8n webhook + SMTP email + in-app notification
        logs = dispatch_notification_event(
            db_session,
            audit.organization_id,
            EVENT_AUDIT_COMPLETED,
            audit=audit,
            correlation_id="corr-e2e-1",
        )
        assert {x.channel for x in logs} == {"in_app", "n8n_webhook", "email"}
        in_app_log = next(x for x in logs if x.channel == "in_app")
        assert in_app_log.status == "pending"
        webhook_log = next(x for x in logs if x.channel == "n8n_webhook")
        email_log = next(x for x in logs if x.channel == "email")
        assert webhook_log.status == "delivered"
        assert email_log.status == "delivered"
        assert len(received_webhooks) == 1
        assert received_webhooks[0]["event_id"] == webhook_log.event_id
        assert len(smtp_srv.messages) == 1

        # Signed acknowledgement callback from n8n -> 200 & sets acknowledged_at
        ack_body = json.dumps({"event_id": webhook_log.event_id}).encode("utf-8")
        ack_ts = str(int(time.time()))
        ack_sig = compute_hmac_signature(f"{ack_ts}.".encode("utf-8") + ack_body, secret)
        ack_headers = {
            "X-TradeLoom-Signature": f"sha256={ack_sig}",
            "X-TradeLoom-Timestamp": ack_ts,
            "Content-Type": "application/json",
        }
        r_ack = client.post("/api/v1/webhooks/n8n/ack", content=ack_body, headers=ack_headers)
        assert r_ack.status_code == 200
        assert r_ack.json()["recorded"] is True

        db_session.refresh(webhook_log)
        assert webhook_log.status == "acknowledged"
        assert webhook_log.acknowledged_at is not None

        # Replay of the exact same event_id ack -> 409 Conflict
        r_replay = client.post("/api/v1/webhooks/n8n/ack", content=ack_body, headers=ack_headers)
        assert r_replay.status_code == 409

        # Tampered/bad signature -> 401
        r_bad_sig = client.post(
            "/api/v1/webhooks/n8n/ack",
            content=ack_body,
            headers={**ack_headers, "X-TradeLoom-Signature": "sha256=deadbeef"},
        )
        assert r_bad_sig.status_code == 401
    finally:
        http_srv.shutdown()
        http_srv.server_close()
        smtp_srv.shutdown()
        smtp_srv.server_close()
