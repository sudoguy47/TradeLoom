"""Automated tests for n8n Business Notification Automation.

Verifies:
- HMAC-SHA256 signature generation, verification, and replay protection
- Payload sanitization (zero document text, financial amounts, or API keys leaked)
- Resilient delivery and graceful handling of n8n downtime (network/500 errors)
- Traceability in NotificationLog
- Event idempotency (preventing duplicate alert floods)
- Multi-tenant isolation
"""
import json
import time
from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Audit, Finding, NotificationLog, Organization, User
from app.services.notifications import (
    EVENT_CRITICAL_DISCREPANCY,
    EVENT_PROCESSING_FAILED,
    EVENT_REVIEW_REQUIRED,
    EVENT_VERIFICATION_COMPLETED,
    build_safe_notification_payload,
    compute_hmac_signature,
    send_n8n_notification,
    trigger_appropriate_n8n_notifications,
    verify_hmac_signature,
)


def test_n8n_hmac_signature_generation_and_verification():
    """Verify cryptographic HMAC-SHA256 signing and replay attack rejection."""
    secret = "test-secret-key-12345"
    payload = b'{"event_id":"evt_1","event_type":"audit.completed"}'
    now_ts = str(int(time.time()))

    # Compute signature
    sig = compute_hmac_signature(f"{now_ts}.".encode("utf-8") + payload, secret)

    # Valid signature
    assert verify_hmac_signature(payload, f"sha256={sig}", now_ts, secret) is True
    assert verify_hmac_signature(payload, sig, now_ts, secret) is True

    # Tampered payload must fail
    tampered = b'{"event_id":"evt_1","event_type":"audit.tampered"}'
    assert verify_hmac_signature(tampered, sig, now_ts, secret) is False

    # Wrong secret must fail
    assert verify_hmac_signature(payload, sig, now_ts, "wrong-secret") is False

    # Drifted / expired timestamp (> 300 seconds) must fail
    expired_ts = str(int(time.time()) - 600)
    expired_sig = compute_hmac_signature(f"{expired_ts}.".encode("utf-8") + payload, secret)
    assert verify_hmac_signature(payload, expired_sig, expired_ts, secret, max_drift_seconds=300) is False


def test_n8n_payload_sanitization_privacy(db_session: Session, test_setup: dict):
    """Verify that sensitive document content, bank account details, and financial values are NEVER exposed."""
    audit = test_setup["audit_alpha"]
    # Add a finding with sensitive text
    sensitive_finding = Finding(
        audit_id=audit.id,
        category="financial",
        title="Amount mismatch on invoice INV-990",
        description="Invoice shows USD 95,000 against LC amount USD 80,000 for Account #123456789",
        expected_value="USD 80,000.00",
        actual_value="USD 95,000.00",
        severity="critical",
        status="open",
        rule_reference="UCP 600 Art. 18(b)",
    )
    db_session.add(sensitive_finding)
    db_session.flush()

    payload = build_safe_notification_payload(
        audit=audit,
        event_type=EVENT_CRITICAL_DISCREPANCY,
        findings=[sensitive_finding],
    )

    # Convert to json string to search for leaks
    json_str = json.dumps(payload)

    # Sensitive values MUST NOT exist in payload
    assert "95,000" not in json_str
    assert "123456789" not in json_str
    assert "Invoice shows USD" not in json_str
    assert "USD 80,000.00" not in json_str

    # Minimal necessary identifiers and summary metadata MUST exist
    assert payload["event_type"] == EVENT_CRITICAL_DISCREPANCY
    assert payload["audit"]["id"] == audit.id
    assert payload["audit"]["reference"] == audit.reference
    assert payload["summary"]["critical_discrepancies"] == 1
    assert "UCP 600 Art. 18(b)" in payload["summary"]["rules_cited"]


def test_n8n_successful_delivery_and_traceability(db_session: Session, test_setup: dict, monkeypatch):
    """Verify successful delivery recording in NotificationLog."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.internal:5678/webhook/test")
    monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", "super-secret-key")

    mock_client = MagicMock(spec=httpx.Client)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.is_success = True
    mock_resp.text = '{"status":"received"}'
    mock_client.post.return_value = mock_resp

    log = send_n8n_notification(
        db=db_session,
        organization_id=audit.organization_id,
        audit_id=audit.id,
        event_type=EVENT_VERIFICATION_COMPLETED,
        client=mock_client,
    )

    assert log.status == "delivered"
    assert log.response_code == 200
    assert log.delivered_at is not None
    assert log.attempts == 1
    assert log.event_type == EVENT_VERIFICATION_COMPLETED

    # Verify post called with HMAC headers
    call_args = mock_client.post.call_args
    assert call_args is not None
    headers = call_args.kwargs["headers"]
    assert "X-TradeLoom-Signature" in headers
    assert "X-TradeLoom-Timestamp" in headers
    assert "X-Event-ID" in headers


def test_n8n_downtime_resilience(db_session: Session, test_setup: dict, monkeypatch):
    """Verify that n8n downtime or network errors do NOT fail or raise exceptions."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.offline.local/webhook")

    mock_client = MagicMock(spec=httpx.Client)
    # Simulate network timeout / unreachable host
    mock_client.post.side_effect = httpx.ConnectTimeout("Connection timed out to n8n server")

    # MUST NOT raise exception
    log = send_n8n_notification(
        db=db_session,
        organization_id=audit.organization_id,
        audit_id=audit.id,
        event_type=EVENT_REVIEW_REQUIRED,
        client=mock_client,
    )

    assert log.status == "failed"
    assert "Connection timed out" in log.error_message
    assert log.response_code is None


def test_n8n_event_idempotency(db_session: Session, test_setup: dict, monkeypatch):
    """Verify event idempotency: redundant calls return existing log without sending duplicate HTTP calls."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.internal/webhook")

    mock_client = MagicMock(spec=httpx.Client)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.is_success = True
    mock_client.post.return_value = mock_resp

    # First send
    log1 = send_n8n_notification(
        db=db_session,
        organization_id=audit.organization_id,
        audit_id=audit.id,
        event_type=EVENT_VERIFICATION_COMPLETED,
        client=mock_client,
    )
    assert log1.status == "delivered"
    assert mock_client.post.call_count == 1

    # Second send with same state
    log2 = send_n8n_notification(
        db=db_session,
        organization_id=audit.organization_id,
        audit_id=audit.id,
        event_type=EVENT_VERIFICATION_COMPLETED,
        client=mock_client,
    )
    # Must reuse same log entry and NOT call post again
    assert log2.id == log1.id
    assert mock_client.post.call_count == 1


def test_n8n_trigger_events_mapping(db_session: Session, test_setup: dict, monkeypatch):
    """Verify all 4 core business event types are correctly dispatched based on audit state."""
    audit = test_setup["audit_alpha"]
    settings = get_settings()
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.internal/webhook")

    mock_client = MagicMock(spec=httpx.Client)
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.is_success = True
    mock_client.post.return_value = mock_resp

    # 1. Processing Failed
    audit.status = "failed"
    audit.error_message = "Corrupted input file"
    db_session.flush()
    logs = trigger_appropriate_n8n_notifications(db_session, audit, client=mock_client)
    assert any(l.event_type == EVENT_PROCESSING_FAILED for l in logs)

    # 2. Critical Discrepancy + Review Required
    audit.status = "review_required"
    audit.error_message = ""
    db_session.add(Finding(
        audit_id=audit.id,
        category="critical_rules",
        title="Critical tolerance breach",
        severity="critical",
        status="open",
        rule_reference="UCP 600 Art. 30",
    ))
    db_session.flush()
    logs = trigger_appropriate_n8n_notifications(db_session, audit, client=mock_client)
    event_types = {l.event_type for l in logs}
    assert EVENT_CRITICAL_DISCREPANCY in event_types
    assert EVENT_REVIEW_REQUIRED in event_types

    # 3. Verification Completed (clean audit)
    clean_audit = Audit(
        organization_id=audit.organization_id,
        reference=f"TG-CLEAN-{int(time.time())}",
        owner_id=audit.owner_id,
        status="completed",
    )
    db_session.add(clean_audit)
    db_session.flush()
    logs = trigger_appropriate_n8n_notifications(db_session, clean_audit, client=mock_client)
    assert any(l.event_type == EVENT_VERIFICATION_COMPLETED for l in logs)


def test_n8n_tenant_isolation(db_session: Session, test_setup: dict):
    """Verify that notification logs respect multi-tenant isolation boundaries."""
    audit_alpha = test_setup["audit_alpha"]
    audit_beta = test_setup["audit_beta"]

    # Org Alpha log
    log1 = NotificationLog(
        organization_id=audit_alpha.organization_id,
        audit_id=audit_alpha.id,
        event_id=f"evt_tenant1_{time.time()}",
        event_type=EVENT_VERIFICATION_COMPLETED,
        status="delivered",
    )
    db_session.add(log1)

    # Org Beta log
    log2 = NotificationLog(
        organization_id=audit_beta.organization_id,
        audit_id=audit_beta.id,
        event_id=f"evt_tenant2_{time.time()}",
        event_type=EVENT_VERIFICATION_COMPLETED,
        status="delivered",
    )
    db_session.add(log2)
    db_session.flush()

    # Query for Org Alpha
    org1_logs = db_session.query(NotificationLog).filter(NotificationLog.organization_id == audit_alpha.organization_id).all()
    org1_ids = {l.id for l in org1_logs}
    assert log1.id in org1_ids
    assert log2.id not in org1_ids

    # Query for Org Beta
    org2_logs = db_session.query(NotificationLog).filter(NotificationLog.organization_id == audit_beta.organization_id).all()
    org2_ids = {l.id for l in org2_logs}
    assert log2.id in org2_ids
    assert log1.id not in org2_ids
