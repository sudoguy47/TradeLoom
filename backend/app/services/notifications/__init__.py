"""Business notification automations package (n8n webhooks)."""
from .n8n_client import (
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

__all__ = [
    "EVENT_CRITICAL_DISCREPANCY",
    "EVENT_PROCESSING_FAILED",
    "EVENT_REVIEW_REQUIRED",
    "EVENT_VERIFICATION_COMPLETED",
    "build_safe_notification_payload",
    "compute_hmac_signature",
    "send_n8n_notification",
    "trigger_appropriate_n8n_notifications",
    "verify_hmac_signature",
]
