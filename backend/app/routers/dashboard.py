"""Dashboard statistics, recent activity, recent documents, status distribution with strict multi-tenant authorization."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_user_org_membership
from ..models import (
    Audit,
    AuditEvent,
    ComparisonResult,
    Document,
    Finding,
    User,
)

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


def _activity_window(today, created_dates):
    """Trailing-14-days window for the activity chart.

    Normally ends today. If no audit was created in the last 14 days (but
    audits exist), the window ends at the most recent audit date instead, so
    the chart shows the last 14 days of actual activity rather than a flat
    zero line. Returns (window_dates_oldest_first, anchored_to_latest).
    """
    if not created_dates:
        return [today - timedelta(days=i) for i in range(13, -1, -1)], False
    window_start = today - timedelta(days=13)
    if any(window_start <= d <= today for d in created_dates):
        return [today - timedelta(days=i) for i in range(13, -1, -1)], False
    end = max(created_dates)
    return [end - timedelta(days=i) for i in range(13, -1, -1)], True


@router.get("/dashboard")
def dashboard(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id

    # 1. Audit status counts & totals via SQL GROUP BY
    audit_status_rows = (
        db.query(Audit.status, func.count(Audit.id))
        .filter(Audit.organization_id == org_id)
        .group_by(Audit.status)
        .all()
    )
    status_distribution = {s or "draft": cnt for s, cnt in audit_status_rows}
    total = sum(status_distribution.values())
    completed = status_distribution.get("completed", 0)
    processing = sum(status_distribution.get(s, 0) for s in ("processing", "auditing", "uploading"))
    review_required = status_distribution.get("review_required", 0)
    failed = status_distribution.get("failed", 0)

    # Subquery for audit IDs in this tenant
    audit_ids_select = select(Audit.id).where(Audit.organization_id == org_id)

    # 2. Findings counts via SQL GROUP BY
    findings_by_severity_rows = (
        db.query(Finding.severity, func.count(Finding.id))
        .filter(Finding.audit_id.in_(audit_ids_select))
        .group_by(Finding.severity)
        .all()
    )
    findings_by_severity = {s: cnt for s, cnt in findings_by_severity_rows}

    findings_by_category_rows = (
        db.query(Finding.category, func.count(Finding.id))
        .filter(Finding.audit_id.in_(audit_ids_select))
        .group_by(Finding.category)
        .all()
    )
    findings_by_category = {c: cnt for c, cnt in findings_by_category_rows}

    findings_by_status_rows = (
        db.query(Finding.status, func.count(Finding.id))
        .filter(Finding.audit_id.in_(audit_ids_select))
        .group_by(Finding.status)
        .all()
    )
    findings_by_status = {st: cnt for st, cnt in findings_by_status_rows}

    open_findings = sum(findings_by_status.get(st, 0) for st in ("open", "under_review", "confirmed"))
    discrepancy_findings = findings_by_severity.get("critical", 0) + findings_by_severity.get("high", 0)

    # 3. Documents counts via SQL GROUP BY
    docs_by_status_rows = (
        db.query(Document.status, func.count(Document.id))
        .filter(Document.audit_id.in_(audit_ids_select))
        .group_by(Document.status)
        .all()
    )
    docs_by_status = {s: cnt for s, cnt in docs_by_status_rows}
    total_docs = sum(docs_by_status.values())
    doc_success = round((docs_by_status.get("processed", 0) / total_docs) * 100, 1) if total_docs else None

    docs_by_type_rows = (
        db.query(Document.document_type, func.count(Document.id))
        .filter(Document.audit_id.in_(audit_ids_select))
        .group_by(Document.document_type)
        .all()
    )
    docs_by_type = {dt: cnt for dt, cnt in docs_by_type_rows}

    # 4. Comparison Results counts via SQL GROUP BY
    comparison_by_result_rows = (
        db.query(ComparisonResult.result, func.count(ComparisonResult.id))
        .filter(ComparisonResult.audit_id.in_(audit_ids_select))
        .group_by(ComparisonResult.result)
        .all()
    )
    comparison_by_result = {r: cnt for r, cnt in comparison_by_result_rows}

    rule_stats_rows = (
        db.query(ComparisonResult.comparison_id, ComparisonResult.result, func.count(ComparisonResult.id))
        .filter(ComparisonResult.audit_id.in_(audit_ids_select))
        .group_by(ComparisonResult.comparison_id, ComparisonResult.result)
        .all()
    )
    rule_stats: dict[str, dict[str, int]] = {}
    for rid, rres, rcnt in rule_stats_rows:
        rule_stats.setdefault(rid, {})[rres] = rcnt

    rule_performance = [
        {
            "rule_id": rid,
            "pass": counts.get("pass", 0),
            "potential_discrepancy": counts.get("potential_discrepancy", 0),
            "review_required": counts.get("review_required", 0),
            "insufficient_evidence": counts.get("insufficient_evidence", 0),
            "not_applicable": counts.get("not_applicable", 0),
            "total": sum(counts.values()),
        }
        for rid, counts in sorted(rule_stats.items())
    ]

    # 5. Recent entities (ordered and limited directly in SQL)
    recent_audits = (
        db.query(Audit)
        .filter(Audit.organization_id == org_id)
        .order_by(Audit.created_at.desc())
        .limit(6)
        .all()
    )
    recent_docs = (
        db.query(Document)
        .filter(Document.audit_id.in_(audit_ids_select))
        .order_by(Document.created_at.desc())
        .limit(6)
        .all()
    )
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.organization_id == org_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(10)
        .all()
    )

    # Reference lookup for recent docs & events
    needed_audit_ids = list({d.audit_id for d in recent_docs} | {e.audit_id for e in events if e.audit_id})
    audit_ref = {}
    if needed_audit_ids:
        for a_id, a_ref in db.query(Audit.id, Audit.reference).filter(Audit.id.in_(needed_audit_ids)).all():
            audit_ref[a_id] = a_ref

    # 6. Activity series & duration (projecting only lightweight timestamp columns)
    audit_dates = (
        db.query(Audit.created_at, Audit.completed_at)
        .filter(Audit.organization_id == org_id)
        .all()
    )
    today = datetime.now(timezone.utc).date()
    created_dates = [ad.created_at.date() for ad in audit_dates if ad.created_at]
    window, anchored_to_latest = _activity_window(today, created_dates)
    per_day = Counter(d.isoformat() for d in created_dates)
    activity_series = [
        {"date": d.isoformat(), "label": d.strftime("%d %b"), "audits": per_day.get(d.isoformat(), 0)}
        for d in window
    ]

    durations = []
    for ad in audit_dates:
        if ad.completed_at and ad.created_at:
            started = ad.created_at.replace(tzinfo=None) if ad.created_at.tzinfo else ad.created_at
            finished = ad.completed_at.replace(tzinfo=None) if ad.completed_at.tzinfo else ad.completed_at
            if finished >= started:
                durations.append((finished - started).total_seconds())
    avg_completion_seconds = round(sum(durations) / len(durations), 1) if durations else None
    return {
        "totals": {
            "audits": total,
            "completed": completed,
            "processing": processing,
            "review_required": review_required,
            "failed": failed,
            "open_findings": open_findings,
            "potential_discrepancies": discrepancy_findings,
        },
        "status_distribution": status_distribution,
        "recent_audits": [
            {"id": a.id, "reference": a.reference, "lc_number": a.lc_number,
             "status": a.status, "beneficiary": a.beneficiary, "currency": a.currency,
             "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in recent_audits
        ],
        "recent_documents": [
            {"id": d.id, "audit_id": d.audit_id, "filename": d.original_filename,
             "document_type": d.document_type, "audit_reference": audit_ref.get(d.audit_id, ""),
             "created_at": d.created_at.isoformat() if d.created_at else None}
            for d in recent_docs
        ],
        "recent_activity": [
            {"id": e.id, "event_type": e.event_type, "message": e.message,
             "actor_name": e.actor_name, "audit_id": e.audit_id,
             "audit_reference": audit_ref.get(e.audit_id, ""),
             "created_at": e.created_at.isoformat() if e.created_at else None}
            for e in events
        ],
        "analytics": {
            "activity_series": activity_series,
            "activity_window_end": window[-1].isoformat(),
            "activity_anchored_to_latest": anchored_to_latest,
            "avg_completion_seconds": avg_completion_seconds,
            "findings_by_severity": dict(findings_by_severity),
            "findings_by_category": dict(findings_by_category),
            "findings_by_status": dict(findings_by_status),
            "comparison_by_result": dict(comparison_by_result),
            "documents_by_status": dict(docs_by_status),
            "documents_by_type": dict(docs_by_type),
            "document_success_rate": doc_success,
            "rule_performance": rule_performance,
        },
    }
