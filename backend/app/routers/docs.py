"""Documentation and Pitch Deck router with visibility scheduling, admin editing, and live telemetry."""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_optional_user
from ..models import OrganizationMember, User
from ..services.docs_service import (
    DEFAULT_DOCS_CONTENT,
    evaluate_docs_access,
    extract_live_system_telemetry,
    get_or_create_docs_config,
)

router = APIRouter(prefix="/api/v1/docs", tags=["docs"])


class DocsConfigUpdateRequest(BaseModel):
    is_public: Optional[bool] = None
    scheduled_start: Optional[datetime] = None
    scheduled_end: Optional[datetime] = None
    allow_admin_preview: Optional[bool] = None
    custom_content: Optional[Dict[str, Any]] = None


def _require_admin_user(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    """Ensure requesting user is an admin or owner in at least one organization."""
    membership = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == user.id)
        .filter(OrganizationMember.role.in_(["admin", "owner"]))
        .first()
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to manage documentation configuration.",
        )
    return user


@router.get("/status")
def get_docs_status(
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Check public availability and scheduling window for /docs."""
    is_available, can_preview, message, cfg = evaluate_docs_access(db, user)
    return {
        "available": is_available,
        "can_preview": can_preview,
        "is_public": bool(cfg.is_public),
        "scheduled_start": cfg.scheduled_start.isoformat() if cfg.scheduled_start else None,
        "scheduled_end": cfg.scheduled_end.isoformat() if cfg.scheduled_end else None,
        "current_time": datetime.now(timezone.utc).isoformat(),
        "message": message,
    }


@router.get("/content")
def get_docs_content(
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Retrieve full YC Pitch Deck, technical whitepaper, and live telemetry.

    Enforces scheduling windows and admin visibility overrides.
    """
    is_available, can_preview, message, cfg = evaluate_docs_access(db, user)

    if not is_available and not can_preview:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": message,
                "available": False,
                "scheduled_start": cfg.scheduled_start.isoformat() if cfg.scheduled_start else None,
                "scheduled_end": cfg.scheduled_end.isoformat() if cfg.scheduled_end else None,
            },
        )

    live_stats = extract_live_system_telemetry(db)
    content = cfg.custom_content or DEFAULT_DOCS_CONTENT

    return {
        "status": "success",
        "available": is_available,
        "can_preview": can_preview,
        "access_message": message,
        "config": {
            "is_public": cfg.is_public,
            "scheduled_start": cfg.scheduled_start.isoformat() if cfg.scheduled_start else None,
            "scheduled_end": cfg.scheduled_end.isoformat() if cfg.scheduled_end else None,
            "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
        },
        "pitch_deck": content.get("pitch_deck", DEFAULT_DOCS_CONTENT["pitch_deck"]),
        "team": content.get("team", DEFAULT_DOCS_CONTENT["team"]),
        "technical_whitepaper": content.get("technical_whitepaper", DEFAULT_DOCS_CONTENT["technical_whitepaper"]),
        "live_telemetry": live_stats,
    }


@router.get("/live-stats")
def get_docs_live_stats(
    db: Session = Depends(get_db),
):
    """Retrieve real-time application metrics and telemetry."""
    return extract_live_system_telemetry(db)


@router.get("/config")
def get_docs_configuration(
    admin: User = Depends(_require_admin_user),
    db: Session = Depends(get_db),
):
    """Retrieve admin documentation publishing configuration and scheduling."""
    cfg = get_or_create_docs_config(db)
    return {
        "id": cfg.id,
        "is_public": cfg.is_public,
        "scheduled_start": cfg.scheduled_start.isoformat() if cfg.scheduled_start else None,
        "scheduled_end": cfg.scheduled_end.isoformat() if cfg.scheduled_end else None,
        "allow_admin_preview": cfg.allow_admin_preview,
        "custom_content": cfg.custom_content or DEFAULT_DOCS_CONTENT,
        "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
    }


@router.put("/config")
def update_docs_configuration(
    payload: DocsConfigUpdateRequest,
    admin: User = Depends(_require_admin_user),
    db: Session = Depends(get_db),
):
    """Update documentation visibility, scheduling window, and custom content overrides."""
    cfg = get_or_create_docs_config(db)

    if payload.is_public is not None:
        cfg.is_public = payload.is_public
    if payload.scheduled_start is not None:
        cfg.scheduled_start = payload.scheduled_start
    if payload.scheduled_end is not None:
        cfg.scheduled_end = payload.scheduled_end
    if payload.allow_admin_preview is not None:
        cfg.allow_admin_preview = payload.allow_admin_preview
    if payload.custom_content is not None:
        # Merge custom content
        current = cfg.custom_content or DEFAULT_DOCS_CONTENT
        current.update(payload.custom_content)
        cfg.custom_content = current

    cfg.updated_by_id = admin.id
    db.commit()
    db.refresh(cfg)

    return {
        "status": "success",
        "message": "Documentation configuration updated successfully.",
        "config": {
            "id": cfg.id,
            "is_public": cfg.is_public,
            "scheduled_start": cfg.scheduled_start.isoformat() if cfg.scheduled_start else None,
            "scheduled_end": cfg.scheduled_end.isoformat() if cfg.scheduled_end else None,
            "allow_admin_preview": cfg.allow_admin_preview,
            "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
        },
    }


@router.get("/export/markdown")
def export_docs_markdown(
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Export complete YC Pitch Deck and technical documentation as a clean Markdown whitepaper."""
    is_available, can_preview, message, cfg = evaluate_docs_access(db, user)
    if not is_available and not can_preview:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Documentation is currently private. Markdown export unavailable.",
        )

    live_stats = extract_live_system_telemetry(db)
    content = cfg.custom_content or DEFAULT_DOCS_CONTENT
    pitch = content.get("pitch_deck", DEFAULT_DOCS_CONTENT["pitch_deck"])
    team = content.get("team", DEFAULT_DOCS_CONTENT["team"])

    md = f"""# {pitch['company_name']} — Live Documentation & YC-Style Pitch Deck

**Tagline:** {pitch['tagline']}
**Live System Status:** Operational ({live_stats['ruleset_version']})
**Generated:** {datetime.now(timezone.utc).strftime('%B %d, %Y at %H:%M UTC')}

---

## 1. Executive Summary & Pitch Deck

### Problem: {pitch['problem']['headline']}
{pitch['problem']['body']}
- **Discrepancy Rate:** {pitch['problem']['stat_1']}
- **Turnaround Delay:** {pitch['problem']['stat_2']}
- **Economic Loss:** {pitch['problem']['stat_3']}

### Solution: {pitch['solution']['headline']}
- {pitch['solution']['point_1']}
- {pitch['solution']['point_2']}
- {pitch['solution']['point_3']}
- {pitch['solution']['point_4']}

### Why Now: {pitch['why_now']['headline']}
- {pitch['why_now']['point_1']}
- {pitch['why_now']['point_2']}
- {pitch['why_now']['point_3']}

### Market Opportunity
- **Total Addressable Market (TAM):** {pitch['market_opportunity']['tam']}
- **Serviceable Addressable Market (SAM):** {pitch['market_opportunity']['sam']}
- **Serviceable Obtainable Market (SOM):** {pitch['market_opportunity']['som']}

### Business Model
- **Tier 1 (Starter):** {pitch['business_model']['tier_starter']}
- **Tier 2 (Professional):** {pitch['business_model']['tier_professional']}
- **Tier 3 (Enterprise):** {pitch['business_model']['tier_enterprise']}

### Unique Moat
- {pitch['unique_advantage']['point_1']}
- {pitch['unique_advantage']['point_2']}
- {pitch['unique_advantage']['point_3']}
- {pitch['unique_advantage']['point_4']}

### Vision
> "{pitch['vision']}"

---

## 2. Team & Leadership ({team['team_name']})
{team['description']}

"""
    for m in team.get("members", []):
        md += f"### {m['name']} — {m['role']}\n"
        md += f"- **Email:** {m['email']}\n"
        md += f"- **Bio:** {m['bio']}\n\n"

    avg_conf_display = (
        f"{round(live_stats['ai_diagnostic_confidence_avg'] * 100, 1)}%"
        if live_stats["ai_diagnostic_confidence_avg"] is not None
        else "N/A"
    )

    md += f"""---

## 3. Real-Time Live System Telemetry
- **Total Audits Processed:** {live_stats['total_audits']} ({live_stats['completed_audits']} completed)
- **Documents Examined:** {live_stats['total_documents']} ({live_stats['processed_documents']} OCR processed)
- **Extracted Fields Ingested:** {live_stats['total_extracted_fields']}
- **Deterministic Rules Evaluated:** {live_stats['deterministic_rules_evaluated']} (Pass rate: {live_stats['rule_pass_rate_pct']}%)
- **Findings Raised & Tracked:** {live_stats['total_findings']} ({live_stats['resolved_findings']} resolved)
- **Pydantic AI Investigations:** {live_stats['total_ai_investigations']} ({live_stats['conclusive_investigations']} conclusive)
- **Average Diagnostic Certainty:** {avg_conf_display}
- **Active Organizations:** {live_stats['total_organizations']} | **Registered Users:** {live_stats['total_users']}
- **Automated n8n Webhook Alerts Delivered:** {live_stats['notifications_delivered']}

---

## 4. Technical Architecture Specifications

### Processing Flow
1. Document Ingestion (PyMuPDF spatial extraction + RapidOCR ONNX fallback)
2. Document Classification (SWIFT MT700, Invoice, BL, COO, Insurance, Inspection)
3. Data Normalization & LC Record Upsert
4. Deterministic UCP 600 & ISBP 821 Compliance Engine
5. Pydantic AI Grounded Discrepancy Investigation
6. Idempotent PDF & JSON Audit Report Compilation
7. Multi-Tenant Notification Dispatch (HMAC-SHA256 authenticated webhooks)

### Technology Stack
- **Frontend:** Next.js 14 (App Router), React 18, Tailwind CSS, Recharts
- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0
- **Orchestration:** Temporal Durable Workflow Execution
- **AI Agent:** Pydantic AI 2.71 with typed dependencies and RAG hybrid search
- **Database:** SQLite (local development) / PostgreSQL (production) with QueuePool
- **Security:** Multi-tenant RBAC (5 tiers), Fernet credential encryption, JWT HS256
"""

    return Response(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="TradeLoom_Live_Docs_and_Pitch_Deck.md"'},
    )
