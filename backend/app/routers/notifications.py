"""API Router for Business Notification Automation (n8n Webhooks, SMTP Email & Preferences)."""
import json
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership, verify_audit_access
from ..models import Audit, NotificationLog, NotificationPreference, Organization, User
from ..services.notifications import (
    CANONICAL_EVENTS,
    SUPPORTED_EVENTS,
    acknowledge_webhook_event,
    get_effective_preferences,
    get_email_provider,
    resolve_authorized_recipients,
    send_email_notification,
    send_n8n_notification,
    verify_hmac_signature,
)

router = APIRouter(prefix="/api/v1", tags=["notifications"])

VALID_SEVERITIES = {"critical", "high", "medium", "low"}
VALID_DELIVERY_MODES = {"immediate", "digest"}


def _serialize_notification(log: NotificationLog) -> dict:
    return {
        "id": log.id,
        "organization_id": log.organization_id,
        "audit_id": log.audit_id,
        "event_id": log.event_id,
        "event_type": log.event_type,
        "schema_version": getattr(log, "schema_version", "1.0") or "1.0",
        "channel": getattr(log, "channel", "n8n_webhook") or "n8n_webhook",
        "correlation_id": getattr(log, "correlation_id", "") or "",
        "recipient": getattr(log, "recipient", "") or "",
        "status": log.status,
        "endpoint_url": log.endpoint_url,
        "payload": log.payload,
        "response_code": log.response_code,
        "error_message": log.error_message,
        "attempts": log.attempts,
        "delivered_at": log.delivered_at.isoformat() if log.delivered_at else None,
        "acknowledged_at": log.acknowledged_at.isoformat() if getattr(log, "acknowledged_at", None) else None,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


def _serialize_preference(pref: Optional[NotificationPreference], org_id: str, scope: str) -> dict:
    if not pref:
        return {
            "scope": scope,
            "organization_id": org_id,
            "email_enabled": True,
            "webhook_enabled": True,
            "event_subscriptions": list(CANONICAL_EVENTS),
            "severity_threshold": "low",
            "delivery_mode": "immediate",
            "recipient_emails": [],
            "quiet_hours_start": None,
            "quiet_hours_end": None,
            "updated_at": None,
        }
    return {
        "id": pref.id,
        "scope": "user" if pref.user_id else "org",
        "organization_id": pref.organization_id,
        "email_enabled": bool(pref.email_enabled),
        "webhook_enabled": bool(pref.webhook_enabled),
        "event_subscriptions": pref.event_subscriptions or list(CANONICAL_EVENTS),
        "severity_threshold": pref.severity_threshold,
        "delivery_mode": pref.delivery_mode,
        "recipient_emails": pref.recipient_emails or [],
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "updated_at": pref.updated_at.isoformat() if pref.updated_at else None,
    }


@router.get("/notifications/status")
def get_notification_integration_status(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Report non-secret connection status of n8n webhook and email delivery channels."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    settings = get_settings()
    email_provider = get_email_provider(db=db, organization_id=membership.organization_id)
    org_row = db.get(Organization, membership.organization_id)
    pref = get_effective_preferences(db, membership.organization_id, user.id)
    return {
        "organization_id": membership.organization_id,
        "webhook": {
            "configured": bool(settings.N8N_WEBHOOK_URL.strip()),
            "enabled": bool(pref.webhook_enabled) if pref else True,
            "endpoint_configured": bool(settings.N8N_WEBHOOK_URL.strip()),
            "hmac_configured": bool(settings.N8N_WEBHOOK_SECRET.strip()),
            "max_retries": settings.N8N_MAX_RETRIES,
        },
        "email": {
            "provider": email_provider.name,
            "configured": email_provider.is_configured(),
            "enabled": bool(settings.EMAIL_ENABLED),
            "from_address": settings.EMAIL_FROM if email_provider.is_configured() else "",
            # Panel switch state: org selection ("" = server env default),
            # the env default itself, and what the org can choose between.
            "org_provider": ((org_row.email_provider if org_row else "") or "").strip().lower(),
            "env_provider": (settings.EMAIL_PROVIDER or "smtp").strip().lower(),
            "available_providers": ["smtp", "resend"],
            "smtp_configured": bool(settings.EMAIL_ENABLED and settings.SMTP_HOST.strip()),
            "resend_configured": bool(settings.EMAIL_ENABLED and settings.RESEND_API_KEY.strip()),
        },
        "supported_events": CANONICAL_EVENTS,
    }


class EmailProviderUpdate(BaseModel):
    # "" = follow the server env default (EMAIL_PROVIDER); otherwise force this org to SMTP or Resend.
    provider: str = Field(default="", pattern="^(|smtp|resend)$")


@router.put("/notifications/email-provider")
def update_email_provider(
    payload: EmailProviderUpdate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Switch this organization's email delivery method (SMTP or Resend).

    Admin/owner only (it changes org-wide delivery). Only the *method* is
    stored here — credentials (SMTP_HOST/USERNAME/PASSWORD, RESEND_API_KEY,
    RESEND_FROM) stay in server deployment env and are never accepted or
    returned by this API. Auth/system emails (password reset etc.) always use
    the server env default provider.
    """
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    if ROLE_RANK.get(membership.role, 0) < ROLE_RANK["admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only organization admins or owners can change the email provider.")
    org = db.get(Organization, membership.organization_id)
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")
    org.email_provider = payload.provider.strip().lower()
    db.commit()
    provider = get_email_provider(db=db, organization_id=org.id)
    return {
        "ok": True,
        "organization_id": org.id,
        "org_provider": org.email_provider,
        "provider": provider.name,
        "configured": provider.is_configured(),
    }


@router.get("/notifications/preferences")
def get_notification_preferences(
    scope: str = Query(default="effective"),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id
    if scope == "org":
        pref = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.organization_id == org_id, NotificationPreference.user_id.is_(None))
            .first()
        )
        return _serialize_preference(pref, org_id, "org")
    if scope == "user":
        pref = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.organization_id == org_id, NotificationPreference.user_id == user.id)
            .first()
        )
        return _serialize_preference(pref, org_id, "user")
    eff = get_effective_preferences(db, org_id, user.id)
    return _serialize_preference(eff, org_id, "user" if (eff and eff.user_id) else "org")


class NotificationPreferenceUpdate(BaseModel):
    scope: str = "org"  # org | user
    email_enabled: Optional[bool] = None
    webhook_enabled: Optional[bool] = None
    event_subscriptions: Optional[List[str]] = None
    severity_threshold: Optional[str] = None
    delivery_mode: Optional[str] = None
    recipient_emails: Optional[List[EmailStr]] = None
    quiet_hours_start: Optional[int] = Field(default=None, ge=0, le=23)
    quiet_hours_end: Optional[int] = Field(default=None, ge=0, le=23)


@router.put("/notifications/preferences")
def update_notification_preferences(
    payload: NotificationPreferenceUpdate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id
    scope = (payload.scope or "org").strip().lower()
    if scope not in ("org", "user"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "scope must be 'org' or 'user'.")
    if scope == "org" and ROLE_RANK.get(membership.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required to modify organization notification policy.")

    target_user_id = None if scope == "org" else user.id
    pref = (
        db.query(NotificationPreference)
        .filter(
            NotificationPreference.organization_id == org_id,
            NotificationPreference.user_id.is_(None) if target_user_id is None else NotificationPreference.user_id == target_user_id,
        )
        .first()
    )
    if not pref:
        pref = NotificationPreference(
            organization_id=org_id,
            user_id=target_user_id,
            event_subscriptions=list(CANONICAL_EVENTS),
        )
        db.add(pref)

    if payload.email_enabled is not None:
        pref.email_enabled = payload.email_enabled
    if payload.webhook_enabled is not None:
        pref.webhook_enabled = payload.webhook_enabled
    if payload.event_subscriptions is not None:
        invalid = [e for e in payload.event_subscriptions if e not in SUPPORTED_EVENTS]
        if invalid:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unsupported event types: {', '.join(invalid)}")
        pref.event_subscriptions = list(dict.fromkeys(payload.event_subscriptions))
    if payload.severity_threshold is not None:
        sev = payload.severity_threshold.strip().lower()
        if sev not in VALID_SEVERITIES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid severity_threshold.")
        pref.severity_threshold = sev
    if payload.delivery_mode is not None:
        mode = payload.delivery_mode.strip().lower()
        if mode not in VALID_DELIVERY_MODES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid delivery_mode.")
        pref.delivery_mode = mode
    if payload.recipient_emails is not None:
        # Admins may configure org recipient emails; personal scope restricts to caller's own email
        if scope == "user":
            pref.recipient_emails = [user.email.lower()]
        else:
            pref.recipient_emails = sorted({str(e).strip().lower() for e in payload.recipient_emails})
    if payload.quiet_hours_start is not None or payload.quiet_hours_end is not None:
        pref.quiet_hours_start = payload.quiet_hours_start
        pref.quiet_hours_end = payload.quiet_hours_end

    pref.updated_by = user.id
    db.commit()
    db.refresh(pref)
    return _serialize_preference(pref, org_id, scope)


@router.get("/audits/{audit_id}/notifications")
def list_audit_notifications(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve all notification delivery attempts for a specific audit presentation."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    logs = (
        db.query(NotificationLog)
        .filter(NotificationLog.audit_id == audit.id, NotificationLog.organization_id == audit.organization_id)
        .order_by(NotificationLog.created_at.desc())
        .all()
    )
    return {"items": [_serialize_notification(item) for item in logs], "total": len(logs)}


@router.get("/notifications")
def list_all_notifications(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    event_type: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List notification events for the active tenant organization with filtering."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id

    query = db.query(NotificationLog).filter(NotificationLog.organization_id == org_id)
    if event_type:
        query = query.filter(NotificationLog.event_type == event_type)
    if channel:
        query = query.filter(NotificationLog.channel == channel)
    if status_filter:
        query = query.filter(NotificationLog.status == status_filter)

    total = query.count()
    items = (
        query.order_by(NotificationLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [_serialize_notification(i) for i in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark an in-app notification as read (pending -> acknowledged). Idempotent."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    log = (
        db.query(NotificationLog)
        .filter(
            NotificationLog.id == notification_id,
            NotificationLog.organization_id == membership.organization_id,
        )
        .first()
    )
    if not log:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found.")
    if log.channel == "in_app" and log.status == "pending":
        from datetime import datetime, timezone

        log.status = "acknowledged"
        log.acknowledged_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(log)
    return _serialize_notification(log)


class TestWebhookRequest(BaseModel):
    audit_id: Optional[str] = None


@router.post("/notifications/test")
def test_n8n_connection(
    payload: TestWebhookRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Test outbound webhook connectivity to configured n8n endpoint."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    if membership.role not in ("owner", "admin", "auditor"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only auditors and administrators can trigger test webhooks.")

    settings = get_settings()
    if not settings.N8N_WEBHOOK_URL:
        return {
            "ok": False,
            "status": "skipped",
            "message": "N8N_WEBHOOK_URL is not configured in environment.",
        }

    audit_id = payload.audit_id
    if audit_id:
        audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")
    else:
        audit = (
            db.query(Audit)
            .filter(Audit.organization_id == membership.organization_id)
            .order_by(Audit.created_at.desc())
            .first()
        )
        if not audit:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No audit found to generate test notification.")

    log = send_n8n_notification(
        db=db,
        organization_id=membership.organization_id,
        audit_id=audit.id,
        event_type="audit.test_event",
    )

    return {
        "ok": log.status == "delivered",
        "delivery": _serialize_notification(log),
        "endpoint": settings.N8N_WEBHOOK_URL,
    }


class TestEmailRequest(BaseModel):
    audit_id: Optional[str] = None
    recipient: Optional[EmailStr] = None


@router.post("/notifications/test-email")
def test_email_delivery(
    payload: TestEmailRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a controlled test email using configured SMTP/email provider (authorized org recipients only)."""
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    if membership.role not in ("owner", "admin", "auditor"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only auditors and administrators can trigger test emails.")

    provider = get_email_provider(db=db, organization_id=membership.organization_id)
    if not provider.is_configured():
        return {
            "ok": False,
            "status": "skipped",
            "message": f"Email provider '{provider.name}' is disabled or unconfigured (check EMAIL_ENABLED and the provider's server credentials).",
        }

    pref = get_effective_preferences(db, membership.organization_id, user.id)
    explicit = [str(payload.recipient)] if payload.recipient else [user.email]
    authorized = resolve_authorized_recipients(db, membership.organization_id, explicit_recipients=explicit, pref=pref)
    if not authorized:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Recipient email must belong to an active organization member or allowlisted recipient.",
        )

    audit_id = payload.audit_id
    if audit_id:
        audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")
        target_audit_id = audit.id
    else:
        latest = (
            db.query(Audit)
            .filter(Audit.organization_id == membership.organization_id)
            .order_by(Audit.created_at.desc())
            .first()
        )
        target_audit_id = latest.id if latest else None

    log = send_email_notification(
        db=db,
        organization_id=membership.organization_id,
        audit_id=target_audit_id,
        event_type="audit.test_event",
        recipients=authorized,
        force_event_id=f"email_test_{uuid.uuid4().hex[:12]}",
    )
    return {
        "ok": log.status == "delivered",
        "delivery": _serialize_notification(log),
    }


@router.post("/webhooks/n8n/ack")
async def receive_n8n_ack(
    request: Request,
    x_tradeloom_signature: Optional[str] = Header(default=None, alias="X-TradeLoom-Signature"),
    x_tradeloom_timestamp: Optional[str] = Header(default=None, alias="X-TradeLoom-Timestamp"),
    x_event_id: Optional[str] = Header(default=None, alias="X-Event-ID"),
    db: Session = Depends(get_db),
):
    """Authenticate and record inbound delivery receipts from n8n with HMAC + replay protection."""
    settings = get_settings()
    body_bytes = await request.body()

    if settings.N8N_WEBHOOK_SECRET:
        is_valid = verify_hmac_signature(
            payload_bytes=body_bytes,
            signature_header=x_tradeloom_signature or "",
            timestamp_header=x_tradeloom_timestamp or "",
            secret=settings.N8N_WEBHOOK_SECRET,
        )
        if not is_valid:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid HMAC signature or drifted timestamp.")

    event_id = (x_event_id or "").strip()
    if not event_id and body_bytes:
        try:
            body_json = json.loads(body_bytes.decode("utf-8"))
            event_id = str(body_json.get("event_id") or "").strip()
        except Exception:
            event_id = ""

    acknowledged = False
    if event_id:
        rec, is_replay = acknowledge_webhook_event(db, event_id)
        if is_replay:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Event '{event_id}' was already acknowledged (replay blocked).")
        acknowledged = rec is not None

    return {"ok": True, "message": "Acknowledgment authenticated.", "event_id": event_id or None, "recorded": acknowledged}
