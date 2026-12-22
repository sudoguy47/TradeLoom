"""Email notification provider abstraction, SMTP delivery, templates, and recipient authorization."""
import html
import logging
import re
import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage as PyEmailMessage
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import NotificationPreference, OrganizationMember, User
from .events import (
    EVENT_APPROVAL_REQUESTED,
    EVENT_AUDIT_COMPLETED,
    EVENT_AUDIT_FAILED,
    EVENT_CRITICAL_DISCREPANCY,
    EVENT_FINDING_CRITICAL,
    EVENT_PROCESSING_FAILED,
    EVENT_VERIFICATION_COMPLETED,
    EVENT_WORKFLOW_FAILED,
    DomainEvent,
)

logger = logging.getLogger("tradeloom.email")
_EMAIL_RE = re.compile(r"^[^@\s\r\n]+@[^@\s\r\n]+\.[^@\s\r\n]+$")


def sanitize_header_text(value: str) -> str:
    """Prevent SMTP header injection by stripping CR/LF/null bytes."""
    return (value or "").replace("\r", " ").replace("\n", " ").replace("\x00", "").strip()


@dataclass
class OutboundEmail:
    to_addresses: List[str]
    subject: str
    text_body: str
    html_body: str
    event_id: str
    correlation_id: str = ""


@dataclass
class EmailDeliveryResult:
    ok: bool
    provider: str
    status: str  # delivered | skipped | failed | unavailable
    recipients: List[str]
    error: str = ""


class EmailProvider(ABC):
    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def send(self, message: OutboundEmail) -> EmailDeliveryResult: ...

    def health_check(self) -> Dict[str, object]:
        return {"provider": self.name, "configured": self.is_configured()}


class SMTPEmailProvider(EmailProvider):
    """Production SMTP email transport using standard smtplib with TLS/SSL and Auth support."""

    name = "smtp"

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.EMAIL_ENABLED and settings.SMTP_HOST.strip() and settings.EMAIL_FROM.strip())

    def send(self, message: OutboundEmail) -> EmailDeliveryResult:
        settings = get_settings()
        if not self.is_configured():
            return EmailDeliveryResult(
                ok=False,
                provider=self.name,
                status="skipped",
                recipients=message.to_addresses,
                error="Email delivery disabled or SMTP_HOST/EMAIL_FROM not configured.",
            )
        if not message.to_addresses:
            return EmailDeliveryResult(
                ok=False,
                provider=self.name,
                status="skipped",
                recipients=[],
                error="No authorized recipient email addresses.",
            )

        clean_recipients = []
        for addr in message.to_addresses:
            cleaned = sanitize_header_text(addr)
            if _EMAIL_RE.match(cleaned):
                clean_recipients.append(cleaned)
        if not clean_recipients:
            return EmailDeliveryResult(
                ok=False,
                provider=self.name,
                status="failed",
                recipients=[],
                error="All recipient addresses failed validation.",
            )

        msg = PyEmailMessage()
        msg["From"] = sanitize_header_text(settings.EMAIL_FROM)
        msg["To"] = ", ".join(clean_recipients)
        msg["Subject"] = sanitize_header_text(message.subject)[:200]
        msg["X-TradeLoom-Event-ID"] = sanitize_header_text(message.event_id)
        if message.correlation_id:
            msg["X-Correlation-ID"] = sanitize_header_text(message.correlation_id)
        msg.set_content(message.text_body)
        msg.add_alternative(message.html_body, subtype="html")

        try:
            host = settings.SMTP_HOST.strip()
            port = int(settings.SMTP_PORT)
            timeout = float(settings.SMTP_TIMEOUT)
            if settings.SMTP_USE_SSL:
                with smtplib.SMTP_SSL(host, port, timeout=timeout) as server:
                    if settings.SMTP_USERNAME.strip():
                        server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=timeout) as server:
                    server.ehlo()
                    if settings.SMTP_USE_TLS:
                        server.starttls()
                        server.ehlo()
                    if settings.SMTP_USERNAME.strip():
                        server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                    server.send_message(msg)

            return EmailDeliveryResult(
                ok=True,
                provider=self.name,
                status="delivered",
                recipients=clean_recipients,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("SMTP delivery failed for event %s: %s", message.event_id, exc)
            return EmailDeliveryResult(
                ok=False,
                provider=self.name,
                status="failed",
                recipients=clean_recipients,
                error=str(exc)[:300],
            )


class _UnconfiguredFutureAdapter(EmailProvider):
    def __init__(self, name: str):
        self.name = name

    def is_configured(self) -> bool:
        return False

    def send(self, message: OutboundEmail) -> EmailDeliveryResult:
        return EmailDeliveryResult(
            ok=False,
            provider=self.name,
            status="unavailable",
            recipients=message.to_addresses,
            error=f"Email provider adapter '{self.name}' is not configured in this environment.",
        )


def get_email_provider() -> EmailProvider:
    settings = get_settings()
    prov = (settings.EMAIL_PROVIDER or "smtp").strip().lower()
    if prov == "smtp":
        return SMTPEmailProvider()
    if prov in ("ses", "resend", "sendgrid"):
        return _UnconfiguredFutureAdapter(prov)
    return _UnconfiguredFutureAdapter(prov or "unknown")


def resolve_authorized_recipients(
    db: Session,
    organization_id: str,
    explicit_recipients: Optional[List[str]] = None,
    pref: Optional[NotificationPreference] = None,
) -> List[str]:
    """Ensure recipients are restricted strictly to active organization members or allowlisted org addresses."""
    member_emails = {
        row.email.lower()
        for row in (
            db.query(User.email)
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .filter(
                OrganizationMember.organization_id == organization_id,
                User.is_active.is_(True),
            )
            .all()
        )
    }
    org_allowlist = {e.strip().lower() for e in (pref.recipient_emails or []) if isinstance(e, str)} if pref else set()
    allowed_pool = member_emails | org_allowlist

    if explicit_recipients is not None:
        return sorted(
            {
                sanitize_header_text(e).lower()
                for e in explicit_recipients
                if sanitize_header_text(e).lower() in allowed_pool and _EMAIL_RE.match(sanitize_header_text(e))
            }
        )

    if org_allowlist:
        return sorted({e for e in org_allowlist if _EMAIL_RE.match(e)})

    # Default fallback: active owners/admins/commercial_managers in the organization
    admin_emails = {
        row.email.lower()
        for row in (
            db.query(User.email)
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .filter(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.role.in_(["owner", "admin", "commercial_manager"]),
                User.is_active.is_(True),
            )
            .all()
        )
    }
    return sorted({e for e in admin_emails if _EMAIL_RE.match(e)})


def render_domain_event_email(event: DomainEvent) -> Tuple[str, str, str]:
    """Render privacy-safe (subject, text_body, html_body) for a DomainEvent."""
    meta = event.metadata or {}
    audit_meta = meta.get("audit") or {}
    summary = meta.get("summary") or {}
    ref = sanitize_header_text(str(audit_meta.get("reference") or event.audit_id or "Organization"))
    status_val = sanitize_header_text(str(audit_meta.get("status") or "updated"))
    dash_url = str(meta.get("dashboard_url") or get_settings().APP_PUBLIC_URL)
    report_url = str(meta.get("report_url") or dash_url)

    crit = int(summary.get("critical_discrepancies", 0))
    high = int(summary.get("high_discrepancies", 0))
    total = int(summary.get("findings_count", 0))

    et = event.event_type
    if et in (EVENT_CRITICAL_DISCREPANCY, EVENT_FINDING_CRITICAL):
        subject = f"[TradeLoom] Critical Finding Alert — {ref}"
        headline = f"Critical compliance discrepancies detected on {ref}"
    elif et == EVENT_APPROVAL_REQUESTED:
        subject = f"[TradeLoom] Human Approval Requested — {ref}"
        headline = f"Human review and approval requested for {ref}"
    elif et in (EVENT_AUDIT_FAILED, EVENT_WORKFLOW_FAILED, EVENT_PROCESSING_FAILED):
        subject = f"[TradeLoom] Processing Failure — {ref}"
        headline = f"Audit processing failed for {ref}"
    elif et in (EVENT_AUDIT_COMPLETED, EVENT_VERIFICATION_COMPLETED):
        subject = f"[TradeLoom] Audit Completed — {ref}"
        headline = f"Audit examination completed for {ref}"
    elif et == "audit.digest":
        subject = f"[TradeLoom] Compliance Digest — {ref}"
        headline = f"Scheduled TradeLoom digest summary for {ref}"
    else:
        subject = f"[TradeLoom] {et} — {ref}"
        headline = f"Notification event {et} for {ref}"

    error_line = sanitize_header_text(str(meta.get("error") or ""))
    text_lines = [
        headline,
        "",
        f"Event Type: {et}",
        f"Event ID: {event.event_id}",
        f"Audit Status: {status_val}",
        f"Total Findings: {total} (Critical: {crit}, High: {high})",
    ]
    if error_line:
        text_lines.append(f"Error Summary: {error_line}")
    text_lines.extend([
        f"Dashboard: {dash_url}",
        f"Report: {report_url}",
        "",
        "Note: TradeLoom omits sensitive document text and invoice figures from email notifications.",
    ])

    safe_headline = html.escape(headline)
    safe_et = html.escape(et)
    safe_status = html.escape(status_val)
    safe_dash = html.escape(dash_url)
    safe_report = html.escape(report_url)
    safe_err = f"<p><strong>Error Summary:</strong> {html.escape(error_line)}</p>" if error_line else ""
    html_body = f"""<!doctype html>
<html><body style="font-family:system-ui,-apple-system,sans-serif;color:#1e293b;line-height:1.5;">
  <h2 style="margin-bottom:8px;">{safe_headline}</h2>
  <p><strong>Event:</strong> {safe_et} · <strong>Status:</strong> {safe_status}</p>
  <p><strong>Findings Summary:</strong> {total} total ({crit} critical, {high} high)</p>
  {safe_err}
  <p>
    <a href="{safe_dash}" style="display:inline-block;padding:8px 14px;background:#0f766e;color:#fff;text-decoration:none;border-radius:6px;">Open Audit Dashboard</a>
    &nbsp;
    <a href="{safe_report}" style="color:#0f766e;">View Report</a>
  </p>
  <p style="font-size:12px;color:#64748b;">TradeLoom never includes raw trade document text or financial line items in email alerts.</p>
</body></html>"""

    return sanitize_header_text(subject), "\n".join(text_lines), html_body
