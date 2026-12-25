"""Typed, versioned domain events and preference evaluation for TradeLoom notifications."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ...config import get_settings
from ...models import Audit, Finding, NotificationPreference

DOMAIN_EVENT_SCHEMA_VERSION = "1.0"

# Canonical P0-C Event Taxonomy
EVENT_DOCUMENT_UPLOADED = "document.uploaded"
EVENT_DOCUMENT_PROCESSING_COMPLETED = "document.processing.completed"
EVENT_DOCUMENT_PROCESSING_FAILED = "document.processing.failed"
EVENT_AUDIT_STARTED = "audit.started"
EVENT_AUDIT_COMPLETED = "audit.completed"
EVENT_AUDIT_FAILED = "audit.failed"
EVENT_FINDING_CRITICAL = "finding.critical"
EVENT_APPROVAL_REQUESTED = "approval.requested"
EVENT_APPROVAL_COMPLETED = "approval.completed"
EVENT_CORRECTION_APPROVED = "correction.approved"
EVENT_WORKFLOW_FAILED = "workflow.failed"

# Backward-compatible legacy event aliases preserved for existing consumers/tests
EVENT_VERIFICATION_COMPLETED = "audit.verification_completed"
EVENT_CRITICAL_DISCREPANCY = "audit.critical_discrepancy"
EVENT_REVIEW_REQUIRED = "audit.review_required"
EVENT_PROCESSING_FAILED = "audit.processing_failed"

CANONICAL_EVENTS = [
    EVENT_DOCUMENT_UPLOADED,
    EVENT_DOCUMENT_PROCESSING_COMPLETED,
    EVENT_DOCUMENT_PROCESSING_FAILED,
    EVENT_AUDIT_STARTED,
    EVENT_AUDIT_COMPLETED,
    EVENT_AUDIT_FAILED,
    EVENT_FINDING_CRITICAL,
    EVENT_APPROVAL_REQUESTED,
    EVENT_APPROVAL_COMPLETED,
    EVENT_CORRECTION_APPROVED,
    EVENT_WORKFLOW_FAILED,
]

SUPPORTED_EVENTS = set(CANONICAL_EVENTS) | {
    EVENT_VERIFICATION_COMPLETED,
    EVENT_CRITICAL_DISCREPANCY,
    EVENT_REVIEW_REQUIRED,
    EVENT_PROCESSING_FAILED,
}

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "informational": 0}


class DomainEvent(BaseModel):
    """Typed, privacy-sanitized domain event envelope (v1.0)."""

    event_id: str
    event_type: str
    schema_version: str = DOMAIN_EVENT_SCHEMA_VERSION
    organization_id: str
    audit_id: Optional[str] = None
    occurred_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    correlation_id: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)


def build_safe_metadata(
    audit: Optional[Audit],
    findings: Optional[List[Finding]] = None,
    error_message: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
    documents: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build notification metadata for email/in-app rendering.

    Contains audit parties, the examined document list (filenames/types —
    never extracted text), and finding summaries (expected/actual/difference
    as already computed by the deterministic engine). Raw document text and
    credentials are never included. Recipients are org-authorized only.
    """
    settings = get_settings()
    base_url = settings.APP_PUBLIC_URL.rstrip("/")
    findings = findings or []

    critical_count = sum(1 for f in findings if f.severity == "critical")
    high_count = sum(1 for f in findings if f.severity == "high")
    medium_count = sum(1 for f in findings if f.severity == "medium")
    low_count = sum(1 for f in findings if f.severity in ("low", "informational"))
    rules_cited = sorted(list({f.rule_reference for f in findings if f.rule_reference}))

    def _sev_rank(f) -> int:
        return SEVERITY_RANK.get((f.severity or "low").lower(), 1)

    discrepancy_details = [
        {
            "severity": f.severity or "low",
            "title": (f.title or "")[:160],
            "rule_reference": (f.rule_reference or "")[:80],
            "category": (f.category or "")[:40],
            "status": f.status or "",
            "expected": (f.expected_value or "")[:240],
            "actual": (f.actual_value or "")[:240],
            "difference": (f.difference or "")[:300],
            "suggested_action": (f.suggested_action or "")[:240],
        }
        for f in sorted(findings, key=_sev_rank, reverse=True)
    ]

    meta: Dict[str, Any] = {
        "summary": {
            "findings_count": len(findings),
            "critical_discrepancies": critical_count,
            "high_discrepancies": high_count,
            "medium_discrepancies": medium_count,
            "low_discrepancies": low_count,
            "rules_cited": rules_cited[:15],
        },
        "documents": documents or [],
        "discrepancy_details": discrepancy_details[:10],
        "discrepancy_total": len(findings),
    }
    if audit is not None:
        meta["audit"] = {
            "id": audit.id,
            "reference": audit.reference,
            "status": audit.status,
            "lc_number": audit.lc_number or "",
            "applicant": audit.applicant or "",
            "beneficiary": audit.beneficiary or "",
            "currency": audit.currency or "",
            "transaction_type": audit.transaction_type or "",
            "created_at": audit.created_at.isoformat() if getattr(audit, "created_at", None) else None,
            "completed_at": audit.completed_at.isoformat() if audit.completed_at else None,
        }
        meta["dashboard_url"] = f"{base_url}/audits/{audit.id}"
        meta["report_url"] = f"{base_url}/audits/{audit.id}?tab=report"
    if error_message:
        meta["error"] = str(error_message)[:300]
    if extra:
        for k, v in extra.items():
            if k not in ("raw_text", "document_text", "api_key", "secret", "password", "token"):
                meta[k] = v
    return meta


def build_domain_event(
    *,
    event_id: str,
    event_type: str,
    organization_id: str,
    audit: Optional[Audit] = None,
    findings: Optional[List[Finding]] = None,
    error_message: Optional[str] = None,
    correlation_id: str = "",
    extra: Optional[Dict[str, Any]] = None,
    documents: Optional[List[Dict[str, Any]]] = None,
) -> DomainEvent:
    return DomainEvent(
        event_id=event_id,
        event_type=event_type,
        schema_version=DOMAIN_EVENT_SCHEMA_VERSION,
        organization_id=organization_id,
        audit_id=audit.id if audit else None,
        correlation_id=correlation_id,
        metadata=build_safe_metadata(audit, findings=findings, error_message=error_message, extra=extra, documents=documents),
    )


def max_event_severity(event_type: str, findings: Optional[List[Finding]] = None) -> str:
    if event_type in (
        EVENT_AUDIT_FAILED,
        EVENT_WORKFLOW_FAILED,
        EVENT_DOCUMENT_PROCESSING_FAILED,
        EVENT_PROCESSING_FAILED,
        EVENT_FINDING_CRITICAL,
        EVENT_CRITICAL_DISCREPANCY,
    ):
        return "critical"
    if event_type in (EVENT_APPROVAL_REQUESTED, EVENT_REVIEW_REQUIRED):
        return "high"
    if findings:
        best = max(findings, key=lambda f: SEVERITY_RANK.get((f.severity or "low").lower(), 1))
        return (best.severity or "low").lower()
    return "low"


def is_within_quiet_hours(pref: Optional[NotificationPreference], now_utc: Optional[datetime] = None) -> bool:
    if not pref or pref.quiet_hours_start is None or pref.quiet_hours_end is None:
        return False
    start = int(pref.quiet_hours_start) % 24
    end = int(pref.quiet_hours_end) % 24
    if start == end:
        return False
    hour = (now_utc or datetime.now(timezone.utc)).hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def should_deliver_event(
    pref: Optional[NotificationPreference],
    event_type: str,
    findings: Optional[List[Finding]] = None,
    now_utc: Optional[datetime] = None,
) -> tuple[bool, bool, str]:
    """Determine (send_email, send_webhook, skip_reason) honoring subscriptions, threshold, and quiet hours."""
    if not pref:
        return True, True, ""

    subs = set(pref.event_subscriptions or [])
    # Legacy alias events ride on their canonical subscription
    # (e.g. audit.review_required follows audit.completed).
    _ALIASES = {
        EVENT_REVIEW_REQUIRED: EVENT_AUDIT_COMPLETED,
        EVENT_VERIFICATION_COMPLETED: EVENT_AUDIT_COMPLETED,
        EVENT_CRITICAL_DISCREPANCY: EVENT_FINDING_CRITICAL,
        EVENT_PROCESSING_FAILED: EVENT_AUDIT_FAILED,
    }
    canonical = _ALIASES.get(event_type, event_type)
    if subs and event_type not in subs and canonical not in subs and not event_type.endswith("test_event"):
        return False, False, f"Unsubscribed event '{event_type}'"

    threshold = SEVERITY_RANK.get((pref.severity_threshold or "low").lower(), 1)
    evt_sev = max_event_severity(event_type, findings)
    if SEVERITY_RANK.get(evt_sev, 1) < threshold and not event_type.endswith("test_event"):
        return False, False, f"Below severity threshold ({pref.severity_threshold})"

    if is_within_quiet_hours(pref, now_utc=now_utc) and evt_sev != "critical":
        return False, False, "Within configured quiet hours"

    email_ok = bool(pref.email_enabled) and (pref.delivery_mode != "digest" or evt_sev == "critical")
    webhook_ok = bool(pref.webhook_enabled)
    return email_ok, webhook_ok, ""
