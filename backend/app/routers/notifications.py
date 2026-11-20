"""API Router for Business Notification Automation (n8n Webhook Management).

Provides traceable delivery inspection, tenant isolation, and test utilities.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_user_org_membership, verify_audit_access
from ..models import Audit, NotificationLog, User
from ..services.notifications import (
    compute_hmac_signature,
    send_n8n_notification,
    verify_hmac_signature,
)

router = APIRouter(prefix="/api/v1", tags=["notifications"])


def _serialize_notification(log: NotificationLog) -> dict:
    return {
        "id": log.id,
        "organization_id": log.organization_id,
        "audit_id": log.audit_id,
        "event_id": log.event_id,
        "event_type": log.event_type,
        "status": log.status,
        "endpoint_url": log.endpoint_url,
        "payload": log.payload,
        "response_code": log.response_code,
        "error_message": log.error_message,
        "attempts": log.attempts,
        "delivered_at": log.delivered_at.isoformat() if log.delivered_at else None,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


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
        # Use most recent audit for testing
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


@router.post("/webhooks/n8n/ack")
async def receive_n8n_ack(
    request: Request,
    x_tradeloom_signature: Optional[str] = Header(default=None, alias="X-TradeLoom-Signature"),
    x_tradeloom_timestamp: Optional[str] = Header(default=None, alias="X-TradeLoom-Timestamp"),
    db: Session = Depends(get_db),
):
    """Authenticate and receive inbound delivery receipts or workflow triggers from n8n."""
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

    return {"ok": True, "message": "Acknowledgment authenticated."}
