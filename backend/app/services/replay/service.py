"""Track P2-B: Document Revision Impact Analysis & Immutable Audit Replay Engine."""
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import (
    Audit,
    AuditReplayRun,
    ComparisonResult,
    Document,
    ExtractedField,
    Finding,
    User,
)
from ..audit_service import log_event
from ..comparison import iter_checks
from ..verification.context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_REVIEW,
    ComparisonContext,
    FieldMeta,
)


def _snapshot_fields(db: Session, doc_id: str) -> Dict[str, Dict[str, Any]]:
    rows = db.query(ExtractedField).filter(ExtractedField.document_id == doc_id).all()
    return {
        r.field: {
            "field": r.field,
            "raw_value": r.raw_value or "",
            "normalized_value": r.normalized_value or "",
            "page": r.page,
            "confidence": r.confidence,
            "verification_status": r.verification_status,
        }
        for r in rows
    }


def compare_document_versions(db: Session, base_doc: Document, target_doc: Document) -> Dict[str, Any]:
    """Side-by-side field diff between two immutable Document versions."""
    left = _snapshot_fields(db, base_doc.id)
    right = _snapshot_fields(db, target_doc.id)
    all_keys = sorted(set(left.keys()) | set(right.keys()))

    diffs: List[Dict[str, Any]] = []
    unchanged = 0
    for k in all_keys:
        l_val = (left.get(k) or {}).get("raw_value", "")
        r_val = (right.get(k) or {}).get("raw_value", "")
        l_norm = (left.get(k) or {}).get("normalized_value", "")
        r_norm = (right.get(k) or {}).get("normalized_value", "")
        if k not in left:
            diffs.append({"field": k, "change_type": "added", "old_value": "", "new_value": r_val, "old_page": None, "new_page": right[k].get("page")})
        elif k not in right:
            diffs.append({"field": k, "change_type": "removed", "old_value": l_val, "new_value": "", "old_page": left[k].get("page"), "new_page": None})
        elif l_norm != r_norm or l_val != r_val:
            diffs.append({"field": k, "change_type": "modified", "old_value": l_val, "new_value": r_val, "old_page": left[k].get("page"), "new_page": right[k].get("page")})
        else:
            unchanged += 1

    return {
        "base_document_id": base_doc.id,
        "base_version": base_doc.version,
        "target_document_id": target_doc.id,
        "target_version": target_doc.version,
        "changed_count": len(diffs),
        "unchanged_count": unchanged,
        "changes": diffs,
    }


def analyze_document_revision_impact(
    db: Session,
    audit: Audit,
    old_doc: Document,
    new_doc: Document,
    actor: Optional[User] = None,
) -> Dict[str, Any]:
    """Identify changed fields, affected compliance rules, and prior findings requiring re-evaluation.

    Never auto-resolves prior findings merely because a new document version exists.
    """
    diff = compare_document_versions(db, old_doc, new_doc)
    changed_field_names = {c["field"] for c in diff["changes"]}

    affected_rules = [
        check["id"]
        for check in iter_checks()
        if check["field"] in changed_field_names or new_doc.document_type in ("lc", "commercial_invoice")
    ]

    prior_findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
    impacted_findings: List[Dict[str, Any]] = []
    for f in prior_findings:
        rel_fields = set(f.related_fields or [])
        rel_doc_ids = {d.get("document_id") for d in (f.related_documents or []) if isinstance(d, dict)}
        if (rel_fields & changed_field_names) or (old_doc.id in rel_doc_ids) or (f.category == new_doc.document_type):
            impacted_findings.append(
                {
                    "finding_id": f.id,
                    "title": f.title,
                    "current_status": f.status,
                    "severity": f.severity,
                    "requires_reevaluation": True,
                }
            )
            # Flag for reviewer re-evaluation without closing historical status
            if "Revision v" not in (f.reviewer_notes or ""):
                note = f"Document revision {new_doc.original_filename} (v{new_doc.version}) uploaded; changed fields: {', '.join(sorted(changed_field_names)) or 'document replaced'}. Re-evaluation required."
                f.reviewer_notes = f"{f.reviewer_notes}\n{note}".strip() if f.reviewer_notes else note

    log_event(
        db,
        audit.organization_id,
        audit.id,
        "document_revision_impact",
        f"Uploaded version v{new_doc.version} of {new_doc.original_filename}: {diff['changed_count']} field(s) changed, {len(impacted_findings)} finding(s) flagged for re-evaluation.",
        actor,
        metadata={
            "old_document_id": old_doc.id,
            "new_document_id": new_doc.id,
            "changed_fields": sorted(changed_field_names),
            "impacted_finding_ids": [x["finding_id"] for x in impacted_findings],
        },
    )
    db.flush()
    return {
        **diff,
        "affected_rules": affected_rules,
        "impacted_findings": impacted_findings,
        "historical_findings_preserved": True,
    }


class _SnapshotComparisonContext(ComparisonContext):
    """Isolated ComparisonContext pinned to explicit document versions without mutating DB."""

    def __init__(self, db: Session, audit_id: str, pinned_doc_ids: Optional[Dict[str, str]] = None):
        self._pinned = pinned_doc_ids or {}
        super().__init__(db, audit_id)

    def _load(self):
        docs = self.db.execute(select(Document).where(Document.audit_id == self.audit_id)).scalars().all()
        by_id = {d.id: d for d in docs}
        by_type: Dict[str, Document] = {}
        for d in docs:
            if d.document_type in self._pinned:
                continue
            if d.document_type not in by_type or d.version >= by_type[d.document_type].version:
                by_type[d.document_type] = d
        for dtype, did in self._pinned.items():
            if did in by_id:
                by_type[dtype] = by_id[did]
        self.docs = by_type

        active_by_id = {d.id: d for d in by_type.values()}
        if not active_by_id:
            return
        rows = self.db.execute(
            select(ExtractedField).where(ExtractedField.document_id.in_(list(active_by_id.keys())))
        ).scalars().all()
        for row in rows:
            doc = active_by_id.get(row.document_id)
            if not doc:
                continue
            self.fields.setdefault(doc.document_type, {})[row.field] = FieldMeta(
                raw=row.raw_value,
                normalized=row.normalized_value,
                confidence=row.confidence,
                page=row.page,
                evidence_text=row.evidence_text or "",
                verification_status=row.verification_status,
                document_id=doc.id,
                filename=doc.original_filename,
                bounding_box=row.bounding_box,
                extraction_method=row.extraction_method,
                is_valid=row.is_valid,
                validation_status=row.validation_status,
                disagreement_notes=row.disagreement_notes,
            )


def execute_audit_replay(
    db: Session,
    audit: Audit,
    actor: User,
    *,
    replay_mode: str = "original_config",
    ruleset_version: Optional[str] = None,
    regulatory_edition: Optional[str] = None,
    model_provider: Optional[str] = None,
    model_name: Optional[str] = None,
    prompt_version: str = "v1",
    document_versions: Optional[Dict[str, str]] = None,
) -> AuditReplayRun:
    """Re-execute deterministic checks on pinned or latest document versions without altering historical Findings."""
    settings = get_settings()
    ctx = _SnapshotComparisonContext(db, audit.id, pinned_doc_ids=document_versions)

    doc_snapshot = {
        dtype: {
            "document_id": d.id,
            "filename": d.original_filename,
            "version": d.version,
            "sha256": d.sha256,
        }
        for dtype, d in ctx.docs.items()
    }

    hist_comparisons = {
        c.comparison_id: c
        for c in db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()
    }
    hist_findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()

    historical_summary = {
        "comparison_count": len(hist_comparisons),
        "discrepancies": sum(1 for c in hist_comparisons.values() if c.result in (RESULT_DISCREPANCY, RESULT_REVIEW)),
        "findings_count": len(hist_findings),
        "unresolved_findings": sum(1 for f in hist_findings if f.status in ("open", "under_review", "confirmed")),
    }

    replay_counts = {"pass": 0, "potential_discrepancy": 0, "review_required": 0, "not_applicable": 0, "insufficient_evidence": 0}  # nosec B105
    diff_counts = {"unchanged": 0, "new_discrepancy": 0, "no_longer_triggered": 0, "severity_changed": 0}
    check_diffs: List[Dict[str, Any]] = []

    for check in iter_checks():
        outcome = check["fn"](ctx)
        replay_counts[outcome.result] = replay_counts.get(outcome.result, 0) + 1
        replay_sev = outcome.severity or (
            check["default_severity"] if outcome.result == RESULT_DISCREPANCY else "low" if outcome.result == RESULT_INSUFFICIENT else "medium"
        )
        prev = hist_comparisons.get(check["id"])
        prev_result = prev.result if prev else "not_recorded"

        is_now_issue = outcome.result in (RESULT_DISCREPANCY, RESULT_REVIEW)
        was_issue = prev_result in (RESULT_DISCREPANCY, RESULT_REVIEW)

        if is_now_issue and not was_issue:
            status_delta = "new_discrepancy"
            diff_counts["new_discrepancy"] += 1
        elif was_issue and not is_now_issue:
            status_delta = "no_longer_triggered"
            diff_counts["no_longer_triggered"] += 1
        else:
            status_delta = "unchanged"
            diff_counts["unchanged"] += 1

        check_diffs.append(
            {
                "rule_id": check["id"],
                "title": check["title"],
                "historical_result": prev_result,
                "replay_result": outcome.result,
                "replay_severity": replay_sev if is_now_issue else None,
                "expected": str(outcome.expected)[:200],
                "actual": str(outcome.actual)[:200],
                "delta": status_delta,
            }
        )

    replay_summary = {
        "counts": replay_counts,
        "discrepancies": replay_counts["potential_discrepancy"] + replay_counts["review_required"],
        "is_historical_mutation": False,
    }

    run = AuditReplayRun(
        organization_id=audit.organization_id,
        audit_id=audit.id,
        replay_mode=replay_mode,
        ruleset_version=ruleset_version or settings.RULESET_VERSION,
        regulatory_edition=regulatory_edition or "UCP600-2007/ISBP821-2023",
        model_provider=model_provider or "deterministic",
        model_name=model_name or "ucp-rule-engine",
        prompt_version=prompt_version,
        document_version_snapshot=doc_snapshot,
        historical_summary=historical_summary,
        replay_summary=replay_summary,
        diff_summary={**diff_counts, "items": check_diffs},
        status="completed",
        triggered_by=actor.id,
    )
    db.add(run)
    log_event(
        db,
        audit.organization_id,
        audit.id,
        "audit_replayed",
        f"Executed {replay_mode} replay (ruleset={run.ruleset_version}): {diff_counts['new_discrepancy']} new, {diff_counts['no_longer_triggered']} resolved checks vs historical baseline.",
        actor,
    )
    db.commit()
    db.refresh(run)
    return run
