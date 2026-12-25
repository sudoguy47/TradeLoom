"""Email notification provider abstraction, SMTP delivery, templates, and recipient authorization."""
import html
import logging
import re
import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage as PyEmailMessage
from typing import Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import NotificationPreference, OrganizationMember, User
from .events import (
    EVENT_APPROVAL_REQUESTED,
    EVENT_AUDIT_COMPLETED,
    EVENT_AUDIT_FAILED,
    EVENT_AUDIT_STARTED,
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


class ResendEmailProvider(EmailProvider):
    """HTTP API delivery via Resend (https://resend.com).

    Config: EMAIL_PROVIDER=resend, RESEND_API_KEY=re_..., and RESEND_FROM set
    to a verified-domain sender (or onboarding@resend.dev for account-owner
    test sends). No SMTP password juggling — one API key is enough.
    """

    name = "resend"

    def is_configured(self) -> bool:
        s = get_settings()
        return bool(s.EMAIL_ENABLED and (s.RESEND_API_KEY or "").strip())

    def send(self, message: OutboundEmail) -> EmailDeliveryResult:
        s = get_settings()
        if not self.is_configured():
            return EmailDeliveryResult(
                ok=False, provider=self.name, status="unavailable",
                recipients=message.to_addresses,
                error="Resend is not configured (set EMAIL_ENABLED=true and RESEND_API_KEY).",
            )
        payload = {
            "from": (s.RESEND_FROM or "").strip() or "onboarding@resend.dev",
            "to": list(message.to_addresses),
            "subject": sanitize_header_text(message.subject)[:200],
            "text": message.text_body,
            "html": message.html_body,
        }
        try:
            resp = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {s.RESEND_API_KEY.strip()}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=20,
            )
        except Exception as exc:  # noqa: BLE001
            return EmailDeliveryResult(
                ok=False, provider=self.name, status="failed",
                recipients=message.to_addresses, error=f"Resend request failed: {exc}"[:300],
            )
        if resp.status_code in (200, 201):
            return EmailDeliveryResult(
                ok=True, provider=self.name, status="delivered", recipients=message.to_addresses
            )
        detail = ""
        try:
            detail = str(resp.json().get("message", ""))[:200]
        except Exception:
            detail = resp.text[:200]
        return EmailDeliveryResult(
            ok=False, provider=self.name, status="failed",
            recipients=message.to_addresses,
            error=f"Resend HTTP {resp.status_code}: {detail or 'unknown error'}",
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


EMAIL_PROVIDER_CHOICES = ("smtp", "resend")


def resolve_email_provider_name(db=None, organization_id: str | None = None) -> str:
    """Effective provider name: the organization's panel selection wins over
    the server env default (EMAIL_PROVIDER). Credentials (SMTP host/password,
    RESEND_API_KEY) always come from server env regardless of selection."""
    settings = get_settings()
    env_default = (settings.EMAIL_PROVIDER or "smtp").strip().lower()
    if db is not None and organization_id:
        try:
            from ...models import Organization

            org = db.get(Organization, organization_id)
            selected = ((org.email_provider if org else "") or "").strip().lower()
            if selected in EMAIL_PROVIDER_CHOICES:
                return selected
        except Exception as exc:  # fall back to env default, but stay visible in logs
            logger.warning("Could not resolve org email provider for %s: %s", organization_id, exc)
    return env_default


def get_email_provider(db=None, organization_id: str | None = None) -> EmailProvider:
    prov = resolve_email_provider_name(db=db, organization_id=organization_id)
    if prov == "smtp":
        return SMTPEmailProvider()
    if prov == "resend":
        return ResendEmailProvider()
    if prov in ("ses", "sendgrid"):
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
    """Render a detailed (subject, text_body, html_body) email for a DomainEvent.

    Includes the audit identity (reference, LC, parties), the examined
    document list, and per-finding expected/actual/difference details from
    the deterministic engine. Raw document text is never included.
    Recipients are authorized org members/allowlisted addresses only.
    HTML carries explicit background colors + a dark-mode media query so the
    message stays readable in Gmail's dark theme on mobile.
    """
    from datetime import datetime as _dt

    meta = event.metadata or {}
    audit_meta = meta.get("audit") or {}
    summary = meta.get("summary") or {}
    documents = meta.get("documents") or []
    details = meta.get("discrepancy_details") or []
    ref = sanitize_header_text(str(audit_meta.get("reference") or event.audit_id or "Organization"))
    status_val = sanitize_header_text(str(audit_meta.get("status") or "updated"))
    dash_url = str(meta.get("dashboard_url") or get_settings().APP_PUBLIC_URL)
    report_url = str(meta.get("report_url") or dash_url)
    logo_url = f"{get_settings().APP_PUBLIC_URL.rstrip('/')}/icon.svg"

    crit = int(summary.get("critical_discrepancies", 0))
    high = int(summary.get("high_discrepancies", 0))
    medium = int(summary.get("medium_discrepancies", 0))
    low = int(summary.get("low_discrepancies", 0))
    total = int(summary.get("findings_count", 0))
    detail_total = int(meta.get("discrepancy_total") or total)

    try:
        occurred = _dt.fromisoformat(event.occurred_at).strftime("%d %b %Y, %H:%M UTC")
    except Exception:
        occurred = str(event.occurred_at or "")

    et = event.event_type
    if et in (EVENT_CRITICAL_DISCREPANCY, EVENT_FINDING_CRITICAL):
        subject = f"[TradeLoom] Critical Finding Alert — {ref}"
        headline = f"Critical discrepancies need review on {ref}"
        intro = "The deterministic rule engine flagged critical/high-severity discrepancies. Details are listed below — please review before presenting documents to the bank."
    elif et == EVENT_APPROVAL_REQUESTED:
        subject = f"[TradeLoom] Human Approval Requested — {ref}"
        headline = f"Human review and approval requested for {ref}"
        intro = "This presentation is waiting for a human examiner decision. Open the audit to review the evidence and approve, or request changes."
    elif et in (EVENT_AUDIT_FAILED, EVENT_WORKFLOW_FAILED, EVENT_PROCESSING_FAILED):
        subject = f"[TradeLoom] Processing Failure — {ref}"
        headline = f"Audit processing failed for {ref}"
        intro = "Something went wrong while examining this presentation. The error summary is below; no compliance verdict was produced."
    elif et in (EVENT_AUDIT_COMPLETED, EVENT_VERIFICATION_COMPLETED):
        subject = f"[TradeLoom] Audit Completed — {ref}"
        headline = f"Audit examination completed for {ref}"
        intro = (
            "All documents were examined against UCP 600 and ISBP 821."
            if total == 0
            else f"Examination finished with {total} finding(s) for human review. Details are listed below."
        )
    elif et == EVENT_AUDIT_STARTED:
        subject = f"[TradeLoom] Audit Started — {ref}"
        headline = f"Examination started for {ref}"
        intro = "Your documents were received and examination has started. You will get another email when it completes."
    elif et == "audit.digest":
        subject = f"[TradeLoom] Compliance Digest — {ref}"
        headline = f"Scheduled TradeLoom digest summary for {ref}"
        intro = "Here is the latest compliance summary for this audit."
    elif et == "audit.test_event":
        subject = f"[TradeLoom] Test Notification — {ref}"
        headline = f"TradeLoom test notification for {ref}"
        intro = "This is a test message confirming email delivery is configured correctly."
    else:
        subject = f"[TradeLoom] {et} — {ref}"
        headline = f"Notification: {et} for {ref}"
        intro = "A TradeLoom audit event occurred. Details are listed below."

    lc_no = sanitize_header_text(str(audit_meta.get("lc_number") or "—"))
    applicant = sanitize_header_text(str(audit_meta.get("applicant") or "—"))
    beneficiary = sanitize_header_text(str(audit_meta.get("beneficiary") or "—"))
    currency = sanitize_header_text(str(audit_meta.get("currency") or "—"))
    txn_type = sanitize_header_text(str(audit_meta.get("transaction_type") or "—")).capitalize()
    error_line = sanitize_header_text(str(meta.get("error") or ""))

    doc_label = {
        "lc": "Letter of Credit",
        "commercial_invoice": "Commercial Invoice",
        "packing_list": "Packing List",
        "bill_of_lading": "Bill of Lading",
        "certificate_of_origin": "Certificate of Origin",
        "insurance_certificate": "Insurance Certificate",
        "inspection_certificate": "Inspection Certificate",
        "other": "Document",
    }

    def _doc_line(doc: dict) -> str:
        fname = sanitize_header_text(str(doc.get("filename") or "document"))
        dtype = doc_label.get(str(doc.get("document_type") or ""), str(doc.get("document_type") or "document").replace("_", " "))
        pages = doc.get("page_count")
        pages_txt = f"{pages} page(s)" if pages else "1 page"
        dstatus = sanitize_header_text(str(doc.get("status") or ""))
        return f"{fname} — {dtype}, {pages_txt}" + (f" ({dstatus})" if dstatus else "")

    text_lines = [
        headline,
        "",
        intro,
        "",
        "AUDIT DETAILS",
        f"Reference: {ref}",
        f"LC Number: {lc_no}",
        f"Applicant: {applicant}",
        f"Beneficiary: {beneficiary}",
        f"Transaction: {txn_type} · Currency: {currency}",
        f"Status: {status_val} · Event: {et} at {occurred}",
    ]
    if documents:
        text_lines.append("")
        text_lines.append(f"DOCUMENTS EXAMINED ({len(documents)})")
        for doc in documents:
            text_lines.append(f"- {_doc_line(doc)}")
    text_lines.append("")
    text_lines.append(f"FINDINGS: {total} total ({crit} critical, {high} high, {medium} medium, {low} low)")
    if details:
        text_lines.append("")
        text_lines.append("DISCREPANCIES")
        for i, d in enumerate(details, 1):
            sev = sanitize_header_text(str(d.get("severity") or "low")).upper()
            rule = sanitize_header_text(str(d.get("rule_reference") or ""))
            text_lines.append(f"{i}. [{sev}] {sanitize_header_text(str(d.get('title') or 'Finding'))}" + (f" ({rule})" if rule else ""))
            if d.get("expected"):
                text_lines.append(f"   Expected: {sanitize_header_text(str(d.get('expected')))}")
            if d.get("actual"):
                text_lines.append(f"   Actual: {sanitize_header_text(str(d.get('actual')))}")
            if d.get("difference"):
                text_lines.append(f"   Difference: {sanitize_header_text(str(d.get('difference')))}")
            if d.get("suggested_action"):
                text_lines.append(f"   Action: {sanitize_header_text(str(d.get('suggested_action')))}")
        if detail_total > len(details):
            text_lines.append(f"... and {detail_total - len(details)} more finding(s) in the dashboard.")
    elif total == 0 and et in (EVENT_AUDIT_COMPLETED, EVENT_VERIFICATION_COMPLETED):
        text_lines.append("No discrepancies — all checks passed.")
    if error_line:
        text_lines.extend(["", f"ERROR: {error_line}"])
    text_lines.extend([
        "",
        f"Open dashboard: {dash_url}",
        f"View report: {report_url}",
        "",
        "You received this email because you are an authorized recipient for this organization's TradeLoom notifications.",
    ])

    esc = html.escape
    sev_chip = {
        "critical": ("#b42318", "#fef3f2"),
        "high": ("#b54708", "#fffaeb"),
        "medium": ("#8a6108", "#fefce8"),
        "low": ("#175cd3", "#eff8ff"),
        "informational": ("#475467", "#f2f4f7"),
    }
    audit_rows = [
        ("Reference", ref),
        ("LC Number", lc_no),
        ("Applicant", applicant),
        ("Beneficiary", beneficiary),
        ("Transaction", f"{txn_type} · {currency}"),
        ("Status", status_val),
        ("Event", f"{et} · {occurred}"),
    ]
    audit_rows_html = "".join(
        f'<tr><td class="lbl" style="padding:4px 16px 4px 0;color:#667085;font-size:12px;white-space:nowrap;">{esc(k)}</td>'
        f'<td class="val" style="padding:4px 0;font-size:13px;color:#111318;">{esc(v)}</td></tr>'
        for k, v in audit_rows
    )
    docs_html = ""
    if documents:
        items = "".join(f"<li style=\"margin:2px 0;\">{esc(_doc_line(d))}</li>" for d in documents)
        docs_html = (
            f'<h3 class="h3" style="margin:20px 0 6px;font-size:13px;color:#111318;">Documents examined ({len(documents)})</h3>'
            f'<ul class="body-text" style="margin:0;padding-left:18px;font-size:13px;color:#1e293b;">{items}</ul>'
        )
    findings_html = ""
    if details:
        blocks = []
        for i, d in enumerate(details, 1):
            sev = str(d.get("severity") or "low").lower()
            fg, bg = sev_chip.get(sev, sev_chip["informational"])
            rule_txt = str(d.get("rule_reference") or "")
            rows = ""
            for label, key in (("Expected", "expected"), ("Actual", "actual"), ("Difference", "difference"), ("Action", "suggested_action")):
                if d.get(key):
                    rows += (
                        f'<tr><td class="lbl" style="padding:2px 12px 2px 0;color:#667085;font-size:12px;white-space:nowrap;vertical-align:top;">{esc(label)}</td>'
                        f'<td class="val" style="padding:2px 0;font-size:12.5px;color:#1e293b;">{esc(str(d.get(key)))}</td></tr>'
                    )
            rule_html = (
                f'<div class="muted" style="font-size:11.5px;color:#667085;margin-top:1px;">{esc(rule_txt)}</div>' if rule_txt else ""
            )
            blocks.append(
                f'<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border:1px solid #eaecf0;border-radius:8px;margin:8px 0;">'
                f'<tr><td style="padding:10px 12px;">'
                f'<span style="display:inline-block;padding:2px 8px;border-radius:6px;font-size:10px;font-weight:700;letter-spacing:.04em;color:{fg};background:{bg};">{esc(sev.upper())}</span>'
                f'<span class="val" style="font-size:13px;color:#111318;font-weight:600;"> {i}. {esc(str(d.get("title") or "Finding"))}</span>'
                f"{rule_html}"
                f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:6px;">{rows}</table>'
                f"</td></tr></table>"
            )
        more = (
            f'<p class="muted" style="font-size:12.5px;color:#667085;">…and {detail_total - len(details)} more finding(s) in the dashboard.</p>'
            if detail_total > len(details)
            else ""
        )
        findings_html = (
            '<h3 class="h3" style="margin:20px 0 4px;font-size:13px;color:#111318;">Discrepancies</h3>' + "".join(blocks) + more
        )
    elif total == 0 and et in (EVENT_AUDIT_COMPLETED, EVENT_VERIFICATION_COMPLETED):
        findings_html = '<p style="font-size:13px;color:#027a48;margin:10px 0 0;font-weight:600;">No discrepancies — all checks passed.</p>'
    safe_err = f'<p style="font-size:13px;color:#b42318;margin-top:12px;"><strong>Error:</strong> {esc(error_line)}</p>' if error_line else ""
    html_body = f"""<!doctype html>
<html><head><meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">
<style>
@media (prefers-color-scheme: dark) {{
  .outer {{ background:#0b0c0e !important; }}
  .card {{ background:#15171a !important; border-color:#26292f !important; }}
  .htext, .h3, .val {{ color:#f2f4f7 !important; }}
  .body-text {{ color:#d3d8e0 !important; }}
  .lbl, .muted {{ color:#98a2b3 !important; }}
  .btn-secondary {{ background:#15171a !important; color:#f2f4f7 !important; border-color:#3a3f46 !important; }}
}}
</style></head>
<body class="outer" style="margin:0;padding:0;background:#eef0f3;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="outer" style="background:#eef0f3;">
    <tr><td align="center" style="padding:24px 12px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="card" style="max-width:640px;background:#ffffff;border:1px solid #eaecf0;border-radius:12px;">
        <tr><td style="padding:24px 28px;">
          <table role="presentation" cellpadding="0" cellspacing="0"><tr>
            <td style="vertical-align:middle;padding-right:10px;"><img src="{esc(logo_url)}" width="30" height="30" alt="" style="display:block;border:0;"></td>
            <td style="vertical-align:middle;">
              <div class="htext" style="font-size:16px;font-weight:700;color:#111318;line-height:1.2;">TradeLoom</div>
              <div class="muted" style="font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:#667085;">UCP 600 Audit</div>
            </td>
          </tr></table>
          <h2 class="htext" style="margin:20px 0 6px;font-size:20px;color:#111318;">{esc(headline)}</h2>
          <p class="body-text" style="font-size:13.5px;color:#344054;margin:0;">{esc(intro)}</p>
          <h3 class="h3" style="margin:20px 0 6px;font-size:13px;color:#111318;">Audit details</h3>
          <table role="presentation" cellpadding="0" cellspacing="0">{audit_rows_html}</table>
          {docs_html}
          <p class="htext" style="font-size:13px;color:#111318;margin:20px 0 0;"><strong>Findings:</strong> {total} total ({crit} critical, {high} high, {medium} medium, {low} low)</p>
          {findings_html}
          {safe_err}
          <table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0 0;"><tr>
            <td style="padding-right:10px;">
              <a href="{esc(dash_url)}" style="display:inline-block;padding:10px 18px;background:#5e6ad2;color:#ffffff;text-decoration:none;border-radius:8px;font-size:13px;font-weight:600;"><img src="{esc(logo_url)}" width="16" height="16" alt="" style="vertical-align:-3px;border:0;">&nbsp; Open Audit Dashboard</a>
            </td>
            <td>
              <a href="{esc(report_url)}" class="btn-secondary" style="display:inline-block;padding:10px 18px;background:#ffffff;color:#111318;text-decoration:none;border:1px solid #d0d5dd;border-radius:8px;font-size:13px;font-weight:600;">View Report</a>
            </td>
          </tr></table>
          <p class="muted" style="font-size:11.5px;color:#98a2b3;margin:20px 0 0;border-top:1px solid #eaecf0;padding-top:12px;">You received this email because you are an authorized recipient for this organization&apos;s TradeLoom notifications.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body></html>"""

    return sanitize_header_text(subject), "\n".join(text_lines), html_body
