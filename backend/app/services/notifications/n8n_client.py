"""n8n Business Notification Automation & Multi-Channel Delivery Client.

Supports:
- Versioned DomainEvent payloads (v1.0) with strict privacy sanitization
- HMAC-SHA256 signing, timestamp validation, and replay protection
- Exponential backoff retries on transient HTTP 5xx / network errors
- Idempotent NotificationLog persistence across n8n_webhook and email channels
- Organization/user NotificationPreference routing & quiet-hour checks
"""
import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import Audit, Document, Finding, NotificationLog, NotificationPreference
from .email_provider import (
    get_email_provider,
    render_domain_event_email,
    resolve_authorized_recipients,
)
from .events import (
    DOMAIN_EVENT_SCHEMA_VERSION,
    EVENT_APPROVAL_COMPLETED,
    EVENT_APPROVAL_REQUESTED,
    EVENT_AUDIT_COMPLETED,
    EVENT_AUDIT_FAILED,
    EVENT_AUDIT_STARTED,
    EVENT_CORRECTION_APPROVED,
    EVENT_CRITICAL_DISCREPANCY,
    EVENT_DOCUMENT_PROCESSING_COMPLETED,
    EVENT_DOCUMENT_PROCESSING_FAILED,
    EVENT_DOCUMENT_UPLOADED,
    EVENT_FINDING_CRITICAL,
    EVENT_PROCESSING_FAILED,
    EVENT_REVIEW_REQUIRED,
    EVENT_VERIFICATION_COMPLETED,
    EVENT_WORKFLOW_FAILED,
    SUPPORTED_EVENTS,
    build_domain_event,
    should_deliver_event,
)

logger = logging.getLogger("tradeloom.notifications")

__all__ = [
    "DOMAIN_EVENT_SCHEMA_VERSION",
    "EVENT_APPROVAL_COMPLETED",
    "EVENT_APPROVAL_REQUESTED",
    "EVENT_AUDIT_COMPLETED",
    "EVENT_AUDIT_FAILED",
    "EVENT_AUDIT_STARTED",
    "EVENT_CORRECTION_APPROVED",
    "EVENT_CRITICAL_DISCREPANCY",
    "EVENT_DOCUMENT_PROCESSING_COMPLETED",
    "EVENT_DOCUMENT_PROCESSING_FAILED",
    "EVENT_DOCUMENT_UPLOADED",
    "EVENT_FINDING_CRITICAL",
    "EVENT_PROCESSING_FAILED",
    "EVENT_REVIEW_REQUIRED",
    "EVENT_VERIFICATION_COMPLETED",
    "EVENT_WORKFLOW_FAILED",
    "SUPPORTED_EVENTS",
    "acknowledge_webhook_event",
    "build_safe_notification_payload",
    "compute_hmac_signature",
    "dispatch_notification_event",
    "get_effective_preferences",
    "send_email_notification",
    "send_n8n_notification",
    "trigger_appropriate_n8n_notifications",
    "verify_hmac_signature",
]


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

    expected_sig = signature_header.split("=")[-1].strip()
    msg = f"{ts}.".encode("utf-8") + payload_bytes
    actual_sig = compute_hmac_signature(msg, secret)
    fallback_sig = compute_hmac_signature(payload_bytes, secret)

    return hmac.compare_digest(actual_sig, expected_sig) or hmac.compare_digest(fallback_sig, expected_sig)


def _audit_documents(db: Session, audit_id: Optional[str]) -> list[dict[str, Any]]:
    """Examined-document list (filenames/types only, never extracted text)."""
    if not audit_id:
        return []
    docs = (
        db.query(Document)
        .filter(Document.audit_id == audit_id)
        .order_by(Document.created_at.asc())
        .all()
    )
    return [
        {
            "filename": d.original_filename or "",
            "document_type": d.document_type or "",
            "page_count": d.page_count or 0,
            "status": d.status or "",
        }
        for d in docs
    ]


def build_safe_notification_payload(
    audit: Audit,
    event_type: str,
    findings: Optional[list[Finding]] = None,
    error_message: Optional[str] = None,
    event_id: Optional[str] = None,
    correlation_id: str = "",
    documents: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Construct sanitized, versioned notification payload (no raw document text)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    resolved_event_id = event_id or f"evt_{audit.id[:8]}_{int(datetime.now(timezone.utc).timestamp())}"
    domain_evt = build_domain_event(
        event_id=resolved_event_id,
        event_type=event_type,
        organization_id=audit.organization_id,
        audit=audit,
        findings=findings,
        error_message=error_message,
        correlation_id=correlation_id,
        documents=documents,
    )
    meta = domain_evt.metadata
    payload: dict[str, Any] = {
        "event_id": domain_evt.event_id,
        "event_type": domain_evt.event_type,
        "schema_version": domain_evt.schema_version,
        "timestamp": now_iso,
        "occurred_at": domain_evt.occurred_at,
        "correlation_id": domain_evt.correlation_id,
        "organization_id": domain_evt.organization_id,
        "audit_id": domain_evt.audit_id,
        "audit": meta.get("audit", {}),
        "summary": meta.get("summary", {}),
        "documents": meta.get("documents", []),
        # NOTE: discrepancy_details (expected/actual amounts) deliberately
        # omitted from webhook payloads — detailed amounts go only to
        # authorized email/in-app recipients, never external automations.
        "metadata": {
            "dashboard_url": meta.get("dashboard_url"),
            "report_url": meta.get("report_url"),
        },
    }
    if error_message:
        payload["error"] = meta.get("error", str(error_message)[:300])
    return payload


def get_effective_preferences(
    db: Session,
    organization_id: str,
    user_id: Optional[str] = None,
) -> Optional[NotificationPreference]:
    """Resolve user override preference first, then organization-wide default preference."""
    if user_id:
        user_pref = (
            db.query(NotificationPreference)
            .filter(
                NotificationPreference.organization_id == organization_id,
                NotificationPreference.user_id == user_id,
            )
            .first()
        )
        if user_pref:
            return user_pref
    return (
        db.query(NotificationPreference)
        .filter(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id.is_(None),
        )
        .first()
    )


def send_n8n_notification(
    db: Session,
    organization_id: str,
    audit_id: str,
    event_type: str,
    error_message: Optional[str] = None,
    client: Optional[httpx.Client] = None,
    correlation_id: str = "",
    max_retries: Optional[int] = None,
) -> NotificationLog:
    """Send an event notification to n8n with HMAC signing, idempotency, and exponential retry/backoff."""
    settings = get_settings()
    audit = db.get(Audit, audit_id)
    if not audit:
        logger.warning("Cannot send n8n notification: audit %s not found", audit_id)
        log_entry = NotificationLog(
            organization_id=organization_id,
            audit_id=None,
            event_id=f"evt_orphan_{audit_id[:8]}_{int(time.time())}",
            event_type=event_type,
            schema_version=DOMAIN_EVENT_SCHEMA_VERSION,
            channel="n8n_webhook",
            correlation_id=correlation_id,
            status="failed",
            error_message="Audit not found",
        )
        db.add(log_entry)
        db.commit()
        return log_entry

    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
    event_id = f"evt_{audit.id}_{event_type}_{audit.status}_{len(findings)}"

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
        correlation_id=correlation_id,
        documents=_audit_documents(db, audit.id),
    )

    url = settings.N8N_WEBHOOK_URL.strip()
    secret = settings.N8N_WEBHOOK_SECRET
    timeout = settings.N8N_WEBHOOK_TIMEOUT
    retries = max(1, int(max_retries if max_retries is not None else settings.N8N_MAX_RETRIES))
    backoff_base = max(0.0, float(settings.N8N_RETRY_BACKOFF_SECONDS))

    log_entry = NotificationLog(
        organization_id=organization_id,
        audit_id=audit_id,
        event_id=event_id,
        event_type=event_type,
        schema_version=DOMAIN_EVENT_SCHEMA_VERSION,
        channel="n8n_webhook",
        correlation_id=correlation_id,
        endpoint_url=url or "(disabled)",
        payload=payload,
        attempts=0,
        status="pending",
    )
    db.add(log_entry)
    db.flush()

    if not url:
        log_entry.attempts = 1
        log_entry.status = "skipped"
        log_entry.error_message = "N8N_WEBHOOK_URL not configured"
        db.commit()
        return log_entry

    body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    http_client = client or httpx.Client(timeout=timeout)
    try:
        for attempt in range(1, retries + 1):
            log_entry.attempts = attempt
            now_ts = str(int(datetime.now(timezone.utc).timestamp()))
            signature = compute_hmac_signature(f"{now_ts}.".encode("utf-8") + body_bytes, secret)
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "TradeLoom-NotificationClient/1.1",
                "X-TradeLoom-Signature": f"sha256={signature}",
                "X-TradeLoom-Timestamp": now_ts,
                "X-Event-ID": event_id,
                "X-Correlation-ID": correlation_id or event_id,
            }
            try:
                resp = http_client.post(url, content=body_bytes, headers=headers)
                log_entry.response_code = resp.status_code
                if resp.is_success:
                    log_entry.status = "delivered"
                    log_entry.delivered_at = datetime.now(timezone.utc)
                    log_entry.error_message = ""
                    logger.info("Delivered %s notification (%d attempt(s))", event_type, attempt)
                    break

                log_entry.status = "failed"
                log_entry.error_message = f"HTTP {resp.status_code}: {resp.text[:200]}"
                if resp.status_code < 500 and resp.status_code != 429:
                    break  # Do not retry client-side 4xx errors
            except Exception as exc:  # noqa: BLE001
                log_entry.status = "failed"
                log_entry.error_message = f"Connection failure: {str(exc)[:300]}"
                logger.warning("n8n delivery attempt %d/%d failed: %s", attempt, retries, exc)

            if attempt < retries and backoff_base > 0:
                time.sleep(backoff_base * (2 ** (attempt - 1)))
    finally:
        if client is None:
            http_client.close()

    db.commit()
    return log_entry


def send_email_notification(
    db: Session,
    organization_id: str,
    audit_id: Optional[str],
    event_type: str,
    *,
    recipients: Optional[list[str]] = None,
    error_message: Optional[str] = None,
    correlation_id: str = "",
    force_event_id: Optional[str] = None,
) -> NotificationLog:
    """Render and send an email notification via configured EmailProvider with strict recipient authorization."""
    audit = db.get(Audit, audit_id) if audit_id else None
    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all() if audit else []
    pref = get_effective_preferences(db, organization_id)

    base_key = f"{audit.id}_{audit.status}_{len(findings)}" if audit else organization_id
    event_id = force_event_id or f"email_{base_key}_{event_type}"

    existing = (
        db.query(NotificationLog)
        .filter(
            NotificationLog.organization_id == organization_id,
            NotificationLog.event_id == event_id,
        )
        .first()
    )
    if existing:
        return existing

    authorized = resolve_authorized_recipients(db, organization_id, explicit_recipients=recipients, pref=pref)
    domain_evt = build_domain_event(
        event_id=event_id,
        event_type=event_type,
        organization_id=organization_id,
        audit=audit,
        findings=findings,
        error_message=error_message,
        correlation_id=correlation_id,
        documents=_audit_documents(db, audit.id) if audit else [],
    )
    subject, text_body, html_body = render_domain_event_email(domain_evt)
    provider = get_email_provider(db=db, organization_id=organization_id)

    log_entry = NotificationLog(
        organization_id=organization_id,
        audit_id=audit.id if audit else None,
        event_id=event_id,
        event_type=event_type,
        schema_version=DOMAIN_EVENT_SCHEMA_VERSION,
        channel="email",
        correlation_id=correlation_id,
        recipient=", ".join(authorized)[:320],
        endpoint_url=f"email://{provider.name}",
        payload=domain_evt.model_dump(),
        attempts=1,
        status="pending",
    )
    db.add(log_entry)
    db.flush()

    from .email_provider import OutboundEmail

    result = provider.send(
        OutboundEmail(
            to_addresses=authorized,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            event_id=event_id,
            correlation_id=correlation_id,
        )
    )
    log_entry.status = result.status
    log_entry.error_message = result.error
    if result.ok:
        log_entry.delivered_at = datetime.now(timezone.utc)
    db.commit()
    return log_entry


def _record_in_app_notification(
    db: Session,
    organization_id: str,
    event_type: str,
    *,
    audit: Optional[Audit] = None,
    error_message: Optional[str] = None,
    correlation_id: str = "",
) -> NotificationLog:
    """Persist an in-app notification (status pending until marked read).

    This is what the bell badge (`GET /notifications?status=pending`) and the
    Notifications page read — email/webhook logs transition straight to
    delivered/skipped, so without this channel in-app counts stayed at zero.
    """
    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all() if audit else []
    if audit:
        event_id = f"inapp_{audit.id}_{event_type}_{audit.status}_{len(findings)}"
    else:
        event_id = f"inapp_{organization_id}_{event_type}_{uuid.uuid4().hex[:12]}"
    existing = (
        db.query(NotificationLog)
        .filter(
            NotificationLog.organization_id == organization_id,
            NotificationLog.event_id == event_id,
            NotificationLog.channel == "in_app",
        )
        .first()
    )
    if existing:
        return existing
    domain_evt = build_domain_event(
        event_id=event_id,
        event_type=event_type,
        organization_id=organization_id,
        audit=audit,
        findings=findings,
        error_message=error_message,
        correlation_id=correlation_id,
        documents=_audit_documents(db, audit.id) if audit else [],
    )
    log_entry = NotificationLog(
        organization_id=organization_id,
        audit_id=audit.id if audit else None,
        event_id=event_id,
        event_type=event_type,
        schema_version=DOMAIN_EVENT_SCHEMA_VERSION,
        channel="in_app",
        correlation_id=correlation_id,
        recipient="",
        endpoint_url="in-app://notifications",
        payload=domain_evt.model_dump(),
        attempts=0,
        status="pending",
    )
    db.add(log_entry)
    db.commit()
    return log_entry


def dispatch_notification_event(
    db: Session,
    organization_id: str,
    event_type: str,
    *,
    audit: Optional[Audit] = None,
    error_message: Optional[str] = None,
    correlation_id: str = "",
    client: Optional[httpx.Client] = None,
) -> list[NotificationLog]:
    """Evaluate preferences and dispatch notifications across enabled webhook and email channels."""
    pref = get_effective_preferences(db, organization_id)
    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all() if audit else []
    send_email, send_webhook, skip_reason = should_deliver_event(pref, event_type, findings)

    logs: list[NotificationLog] = []
    if not skip_reason:
        logs.append(
            _record_in_app_notification(
                db, organization_id, event_type,
                audit=audit, error_message=error_message, correlation_id=correlation_id,
            )
        )
    if send_webhook and audit is not None:
        logs.append(
            send_n8n_notification(
                db,
                organization_id,
                audit.id,
                event_type,
                error_message=error_message,
                client=client,
                correlation_id=correlation_id,
            )
        )
    if send_email and get_email_provider(db=db, organization_id=organization_id).is_configured():
        logs.append(
            send_email_notification(
                db,
                organization_id,
                audit.id if audit else None,
                event_type,
                error_message=error_message,
                correlation_id=correlation_id,
            )
        )
    return logs


def acknowledge_webhook_event(db: Session, event_id: str) -> tuple[Optional[NotificationLog], bool]:
    """Record delivery acknowledgement and enforce replay protection by rejecting duplicate acks."""
    if not event_id or not event_id.strip():
        return None, False
    rec = db.query(NotificationLog).filter(NotificationLog.event_id == event_id.strip()).first()
    if not rec:
        return None, False
    if rec.acknowledged_at is not None:
        return rec, True  # Replay detected
    rec.acknowledged_at = datetime.now(timezone.utc)
    if rec.status == "delivered":
        rec.status = "acknowledged"
    db.commit()
    db.refresh(rec)
    return rec, False


def trigger_appropriate_n8n_notifications(
    db: Session,
    audit: Audit,
    error_message: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> list[NotificationLog]:
    """Inspect audit outcome and dispatch corresponding webhook + email notifications."""
    logs: list[NotificationLog] = []
    org_id = audit.organization_id

    if audit.status == "failed" or error_message:
        logs.append(
            send_n8n_notification(
                db, org_id, audit.id, EVENT_PROCESSING_FAILED,
                error_message=error_message or audit.error_message, client=client,
            )
        )
        if get_email_provider(db=db, organization_id=org_id).is_configured():
            logs.extend(
                dispatch_notification_event(
                    db, org_id, EVENT_AUDIT_FAILED, audit=audit, error_message=error_message or audit.error_message, client=client
                )
            )
        return logs

    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
    has_critical = any(f.severity in ("critical", "high") for f in findings)
    open_findings = sum(1 for f in findings if f.status in ("open", "under_review"))

    if has_critical:
        logs.append(send_n8n_notification(db, org_id, audit.id, EVENT_CRITICAL_DISCREPANCY, client=client))
        if get_email_provider(db=db, organization_id=org_id).is_configured():
            logs.extend(dispatch_notification_event(db, org_id, EVENT_FINDING_CRITICAL, audit=audit, client=client))

    if audit.status == "review_required" or open_findings > 0:
        logs.extend(dispatch_notification_event(db, org_id, EVENT_REVIEW_REQUIRED, audit=audit, client=client))
    elif audit.status == "completed":
        logs.append(send_n8n_notification(db, org_id, audit.id, EVENT_VERIFICATION_COMPLETED, client=client))
        if get_email_provider(db=db, organization_id=org_id).is_configured():
            logs.extend(dispatch_notification_event(db, org_id, EVENT_AUDIT_COMPLETED, audit=audit, client=client))

    return logs
