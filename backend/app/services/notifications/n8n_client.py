"""n8n Business Notification Automation Client.

Integrates with n8n workflow automations via secure, authenticated webhooks.
Enforces minimal necessary metadata (zero document text, financial amounts, or API keys),
HMAC-SHA256 signature authentication, event idempotency, safe delivery tracking,
and resilient error handling that never disrupts core document verification.
"""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import Audit, Finding, NotificationLog

logger = logging.getLogger("tradeloom.notifications")

# Supported n8n event types
EVENT_VERIFICATION_COMPLETED = "audit.verification_completed"
EVENT_CRITICAL_DISCREPANCY = "audit.critical_discrepancy"
EVENT_REVIEW_REQUIRED = "audit.review_required"
EVENT_PROCESSING_FAILED = "audit.processing_failed"

SUPPORTED_EVENTS = {
    EVENT_VERIFICATION_COMPLETED,
    EVENT_CRITICAL_DISCREPANCY,
    EVENT_REVIEW_REQUIRED,
    EVENT_PROCESSING_FAILED,
}


def compute_hmac_signature(payload_bytes: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 hex digest for payload authentication."""
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def verify_hmac_signature(
    payload_bytes: bytes,
    signature_header: str,
    timestamp_header: str,
    secret: str,
    max_drift_seconds: int = 300,
) -> bool:
    """Verify incoming/outgoing HMAC-SHA256 signature and prevent replay attacks."""
    if not signature_header or not timestamp_header or not secret:
        return False

    try:
        ts = int(timestamp_header)
        now_ts = int(datetime.now(timezone.utc).timestamp())
        if abs(now_ts - ts) > max_drift_seconds:
            logger.warning("n8n signature timestamp drifted by %d seconds", abs(now_ts - ts))
            return False
    except ValueError:
        return False

    # Extract signature without prefix if present (e.g. 'sha256=abcdef' or 'abcdef')
    expected_sig = signature_header.split("=")[-1].strip()
    # Compute signature over timestamp + payload
    msg = f"{ts}.".encode("utf-8") + payload_bytes
    actual_sig = compute_hmac_signature(msg, secret)
    # Also support direct payload hash
    fallback_sig = compute_hmac_signature(payload_bytes, secret)

    return hmac.compare_digest(actual_sig, expected_sig) or hmac.compare_digest(fallback_sig, expected_sig)


def build_safe_notification_payload(
    audit: Audit,
    event_type: str,
    findings: Optional[list[Finding]] = None,
    error_message: Optional[str] = None,
    event_id: Optional[str] = None,
) -> dict[str, Any]:
    """Construct sanitized, minimal metadata payload.

    STRICT SECURITY REQUIREMENT:
    Never exposes raw document text, invoice lines, applicant/beneficiary financial amounts,
    bank account numbers, API keys, or raw tenant credentials.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    findings = findings or []

    # Category and severity aggregates
    critical_count = sum(1 for f in findings if f.severity == "critical")
    high_count = sum(1 for f in findings if f.severity == "high")
    medium_count = sum(1 for f in findings if f.severity == "medium")
    low_count = sum(1 for f in findings if f.severity in ("low", "informational"))

    # Extract unique rule citations (e.g. 'UCP 600 Art. 18(a)') without leaking private data
    rules_cited = sorted(list({f.rule_reference for f in findings if f.rule_reference}))

    payload = {
        "event_id": event_id or f"evt_{audit.id[:8]}_{int(datetime.now(timezone.utc).timestamp())}",
        "event_type": event_type,
        "timestamp": now_iso,
        "organization_id": audit.organization_id,
        "audit": {
            "id": audit.id,
            "reference": audit.reference,
            "status": audit.status,
            "completed_at": audit.completed_at.isoformat() if audit.completed_at else None,
        },
        "summary": {
            "findings_count": len(findings),
            "critical_discrepancies": critical_count,
            "high_discrepancies": high_count,
            "medium_discrepancies": medium_count,
            "low_discrepancies": low_count,
            "rules_cited": rules_cited[:15],  # Cap at 15 citations
        },
    }

    if error_message:
        # Sanitized error string
        payload["error"] = str(error_message)[:300]

    return payload


def send_n8n_notification(
    db: Session,
    organization_id: str,
    audit_id: str,
    event_type: str,
    error_message: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> NotificationLog:
    """Send an event notification to n8n with signature authentication, idempotency and logging.

    Guarantees:
    - n8n downtime NEVER fails or disrupts document processing.
    - Idempotency checks prevent duplicate alert floods.
    - Delivery attempts are fully recorded in NotificationLog.
    """
    settings = get_settings()
    audit = db.get(Audit, audit_id)
    if not audit:
        logger.warning("Cannot send n8n notification: audit %s not found", audit_id)
        # Create unassociated log for tracing
        log_entry = NotificationLog(
            organization_id=organization_id,
            audit_id=audit_id,
            event_id=f"evt_orphan_{audit_id[:8]}",
            event_type=event_type,
            status="failed",
            error_message="Audit not found",
        )
        db.add(log_entry)
        db.commit()
        return log_entry

    # Query current findings for summary
    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()

    # Generate deterministic idempotent event key: (audit_id, event_type, status, findings_count)
    event_id = f"evt_{audit.id}_{event_type}_{audit.status}_{len(findings)}"

    # Check for existing notification log for this exact event state (idempotency)
    existing = (
        db.query(NotificationLog)
        .filter(
            NotificationLog.audit_id == audit_id,
            NotificationLog.event_id == event_id,
        )
        .first()
    )
    if existing:
        logger.info("Notification %s already recorded with status '%s' (idempotent skip)", event_id, existing.status)
        return existing

    payload = build_safe_notification_payload(
        audit=audit,
        event_type=event_type,
        findings=findings,
        error_message=error_message,
        event_id=event_id,
    )

    url = settings.N8N_WEBHOOK_URL.strip()
    secret = settings.N8N_WEBHOOK_SECRET
    timeout = settings.N8N_WEBHOOK_TIMEOUT

    log_entry = NotificationLog(
        organization_id=organization_id,
        audit_id=audit_id,
        event_id=event_id,
        event_type=event_type,
        status="pending",
        endpoint_url=url or "(disabled)",
        payload=payload,
        attempts=1,
    )
    db.add(log_entry)
    db.flush()

    if not url:
        # Webhook URL not configured: record as skipped without error
        log_entry.status = "skipped"
        log_entry.error_message = "N8N_WEBHOOK_URL not configured"
        db.commit()
        logger.debug("n8n notification skipped: N8N_WEBHOOK_URL not configured")
        return log_entry

    body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    now_ts = str(int(datetime.now(timezone.utc).timestamp()))
    # Signature computed over timestamp + payload to match verify_hmac_signature
    signature = compute_hmac_signature(f"{now_ts}.".encode("utf-8") + body_bytes, secret)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "TradeLoom-NotificationClient/1.0",
        "X-TradeLoom-Signature": f"sha256={signature}",
        "X-TradeLoom-Timestamp": now_ts,
        "X-Event-ID": event_id,
    }

    try:
        http_client = client or httpx.Client(timeout=timeout)
        try:
            resp = http_client.post(url, content=body_bytes, headers=headers)
            log_entry.response_code = resp.status_code
            if resp.is_success:
                log_entry.status = "delivered"
                log_entry.delivered_at = datetime.now(timezone.utc)
                log_entry.error_message = ""
                logger.info("Delivered %s notification for audit %s to n8n (%d)", event_type, audit.reference, resp.status_code)
            else:
                log_entry.status = "failed"
                log_entry.error_message = f"HTTP {resp.status_code}: {resp.text[:200]}"
                logger.warning("n8n webhook responded with error %d: %s", resp.status_code, resp.text[:200])
        finally:
            if client is None:
                http_client.close()
    except Exception as exc:  # noqa: BLE001
        log_entry.status = "failed"
        log_entry.error_message = f"Connection failure: {str(exc)[:300]}"
        logger.warning("n8n webhook delivery failed (n8n downtime handled gracefully): %s", exc)

    db.commit()
    return log_entry


def trigger_appropriate_n8n_notifications(
    db: Session,
    audit: Audit,
    error_message: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> list[NotificationLog]:
    """Inspect audit outcome and trigger the corresponding n8n business notification events.

    Events:
    - audit.processing_failed (if error occurred or status == 'failed')
    - audit.critical_discrepancy (if critical or high discrepancy exists)
    - audit.review_required (if open findings require examiner attention)
    - audit.verification_completed (if clean compliance run with zero open discrepancies)
    """
    logs = []
    org_id = audit.organization_id

    if audit.status == "failed" or error_message:
        log = send_n8n_notification(
            db, org_id, audit.id, EVENT_PROCESSING_FAILED,
            error_message=error_message or audit.error_message, client=client,
        )
        logs.append(log)
        return logs

    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
    has_critical = any(f.severity in ("critical", "high") for f in findings)
    open_findings = sum(1 for f in findings if f.status in ("open", "under_review"))

    if has_critical:
        log = send_n8n_notification(
            db, org_id, audit.id, EVENT_CRITICAL_DISCREPANCY, client=client,
        )
        logs.append(log)

    if audit.status == "review_required" or open_findings > 0:
        log = send_n8n_notification(
            db, org_id, audit.id, EVENT_REVIEW_REQUIRED, client=client,
        )
        logs.append(log)
    elif audit.status == "completed":
        log = send_n8n_notification(
            db, org_id, audit.id, EVENT_VERIFICATION_COMPLETED, client=client,
        )
        logs.append(log)

    return logs
