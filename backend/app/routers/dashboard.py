"""Dashboard statistics, recent activity, recent documents, status distribution with strict multi-tenant authorization."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header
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


@router.get("/dashboard")
def dashboard(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id
    audits = db.query(Audit).filter(Audit.organization_id == org_id).all()
    audit_ids = [a.id for a in audits]

    total = len(audits)
    completed = sum(1 for a in audits if a.status == "completed")
    processing = sum(1 for a in audits if a.status in ("processing", "auditing", "uploading"))
    review_required = sum(1 for a in audits if a.status == "review_required")
    failed = sum(1 for a in audits if a.status == "failed")

    findings = db.query(Finding).filter(Finding.audit_id.in_(audit_ids)).all() if audit_ids else []
    open_findings = sum(1 for f in findings if f.status in ("open", "under_review", "confirmed"))
    discrepancy_findings = sum(1 for f in findings if f.severity in ("critical", "high"))

    status_distribution = {}
    for a in audits:
        status_distribution[a.status] = status_distribution.get(a.status, 0) + 1

    recent_audits = sorted(audits, key=lambda a: a.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[:6]
    recent_docs = (
        db.query(Document).filter(Document.audit_id.in_(audit_ids)).order_by(Document.created_at.desc()).limit(6).all()
        if audit_ids else []
    )
    events = (
        db.query(AuditEvent).filter(AuditEvent.organization_id == org_id)
        .order_by(AuditEvent.created_at.desc()).limit(10).all()
    )
    audit_ref = {a.id: a.reference for a in audits}

    docs = db.query(Document).filter(Document.audit_id.in_(audit_ids)).all() if audit_ids else []
    comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id.in_(audit_ids)).all() if audit_ids else []

    today = datetime.now(timezone.utc).date()
    window = [(today - timedelta(days=i)) for i in range(13, -1, -1)]
    per_day = Counter(a.created_at.date().isoformat() for a in audits if a.created_at)
    activity_series = [
        {"date": d.isoformat(), "label": d.strftime("%d %b"), "audits": per_day.get(d.isoformat(), 0)}
        for d in window
    ]

    durations = []
    for a in audits:
        if a.completed_at and a.created_at:
            started = a.created_at.replace(tzinfo=None) if a.created_at.tzinfo else a.created_at
            finished = a.completed_at.replace(tzinfo=None) if a.completed_at.tzinfo else a.completed_at
            if finished >= started:
                durations.append((finished - started).total_seconds())
    avg_completion_seconds = round(sum(durations) / len(durations), 1) if durations else None

    docs_by_status = Counter(d.status for d in docs)
    docs_by_type = Counter(d.document_type for d in docs)
    doc_success = round((docs_by_status.get("processed", 0) / len(docs)) * 100, 1) if docs else None

    findings_by_severity = Counter(f.severity for f in findings)
    findings_by_category = Counter(f.category for f in findings)
    findings_by_status = Counter(f.status for f in findings)
    comparison_by_result = Counter(c.result for c in comparisons)

    rule_stats: dict[str, Counter] = {}
    for c in comparisons:
        rule_stats.setdefault(c.comparison_id, Counter())[c.result] += 1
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
