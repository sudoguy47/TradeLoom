"""Audit pipeline orchestration: extract → normalize → compare → evaluate → findings → report-ready.

Used synchronously by seed and the re-extract endpoint, and by the background task
in the run endpoint. Idempotent: comparison/finding artifacts are regenerated, uploaded
source PDFs are never modified.
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Audit,
    AuditEvent,
    Document,
    ExtractedField,
    ExtractionRun,
    LetterOfCredit,
    User,
)
from .ai_config import resolve_ai_config
from .comparison import run_comparisons
from .notifications import trigger_appropriate_n8n_notifications
from .extraction import (
    classify_document,
    extract_pages,
    heuristic_extract,
    llm_extract,
    merge_extractions,
)

logger = logging.getLogger("tradeloom.audit")
settings = get_settings()


def log_event(db: Session, organization_id: str, audit_id: Optional[str], event_type: str,
              message: str, actor: Optional[User] = None, metadata: Optional[dict] = None):
    db.add(AuditEvent(
        audit_id=audit_id, organization_id=organization_id,
        actor_id=actor.id if actor else None,
        actor_name=actor.full_name if actor else "System",
        event_type=event_type, message=message, metadata_json=metadata or {},
    ))


def upsert_lc_record(db: Session, audit_id: str):
    """Denormalize LC headline fields into letters_of_credit for display/reporting."""
    lc_doc = (
        db.query(Document)
        .filter(Document.audit_id == audit_id, Document.document_type == "lc")
        .order_by(Document.version.desc())
        .first()
    )
    if not lc_doc:
        return
    fields = {f.field: f for f in db.query(ExtractedField).filter(ExtractedField.document_id == lc_doc.id)}

    def g(name: str) -> str:
        f = fields.get(name)
        # Raw is the document's own surface form (best for display); normalized is used only internally.
        return (f.raw_value or f.normalized_value or "") if f else ""

    rec = db.query(LetterOfCredit).filter(LetterOfCredit.audit_id == audit_id).first()
    if not rec:
        rec = LetterOfCredit(audit_id=audit_id)
        db.add(rec)
    rec.lc_number = g("lc_number")
    rec.issuing_bank = g("issuing_bank")
    rec.advising_bank = g("advising_bank")
    rec.applicant = g("applicant")
    rec.beneficiary = g("beneficiary")
    rec.amount = g("amount")
    rec.currency = g("currency")
    rec.issue_date = g("issue_date")
    rec.expiry_date = g("expiry_date")
    rec.latest_shipment_date = g("latest_shipment_date")
    rec.port_of_loading = g("port_of_loading")
    rec.port_of_discharge = g("port_of_discharge")
    rec.goods_description = g("goods_description")
    rec.raw = {k: {"raw": v.raw_value, "confidence": v.confidence, "page": v.page} for k, v in fields.items()}


def extract_document(db: Session, document: Document, run_id: Optional[str], pages_text: list, ai_config=None) -> list[ExtractedField]:
    full_text = "\n".join(p.text for p in pages_text)
    heuristic = heuristic_extract(document.document_type, pages_text)
    llm = llm_extract(document.document_type, pages_text, document.original_filename, ai_config) if full_text.strip() else []
    merged = merge_extractions(heuristic, llm)

    # Replace prior fields for this document
    db.query(ExtractedField).filter(ExtractedField.document_id == document.id).delete()
    out = []
    for f in merged:
        row = ExtractedField(
            document_id=document.id, extraction_run_id=run_id,
            field=f["field"], raw_value=f["raw_value"], normalized_value=f["normalized_value"],
            confidence=f["confidence"], page=f["page"], evidence_text=f["evidence_text"],
            verification_status=f.get("verification_status", "pending"),
        )
        db.add(row)
        out.append(row)
    document.status = "processed"
    db.flush()
    return out


def run_audit_pipeline(db: Session, audit: Audit, actor: Optional[User] = None) -> dict:
    """Full pipeline. Safe to re-run — replaces extraction, comparison and finding artifacts."""
    org_id = audit.organization_id
    run = ExtractionRun(audit_id=audit.id, status="running", log=[])
    db.add(run)
    db.flush()

    log = run.log

    def step(msg: str):
        log.append({"ts": datetime.now(timezone.utc).isoformat(), "message": msg})
        logger.info("[audit %s] %s", audit.id[:8], msg)

    try:
        audit.status = "auditing"
        audit.error_message = ""
        ai_config = resolve_ai_config(db, org_id)
        if ai_config.configured:
            step(f"AI refinement enabled via {ai_config.source}: {ai_config.provider}/{ai_config.model}")
        else:
            step("AI refinement off — using the offline deterministic extractor.")
        log_event(db, org_id, audit.id, "audit_started", "Audit processing started.", actor)
        db.flush()

        documents = db.query(Document).filter(Document.audit_id == audit.id).order_by(Document.created_at).all()
        if not documents:
            raise ValueError("No documents uploaded for this audit.")

        step(f"Found {len(documents)} document(s). Extracting text…")

        for doc in documents:
            doc.status = "processing"
            db.flush()
            pages = extract_pages(doc.stored_path)
            if not pages:
                raise ValueError(f"Could not read {doc.original_filename}")
            doc.page_count = len(pages)
            text = "\n".join(p.text for p in pages)
            # Re-confirm classification with fresh text; keep user-confirmed types
            if doc.classification_status != "confirmed":
                dtype, conf = classify_document(text, doc.original_filename)
                doc.document_type, doc.classification_confidence = dtype, conf
            logger.info("Extracting %s as %s (%d pages)", doc.original_filename, doc.document_type, len(pages))
            extract_document(db, doc, run.id, pages, ai_config)
            step(f"Extracted {doc.original_filename} as {doc.document_type}.")

        upsert_lc_record(db, audit.id)

        step("Running cross-document comparison & UCP 600 / ISBP rule checks…")
        counts = run_comparisons(db, audit.id)
        step(f"Comparisons complete: {counts}")

        open_findings = counts["potential_discrepancy"] + counts["review_required"]
        audit.status = "review_required" if (open_findings > 0 or counts["findings"] > 0) else "completed"
        audit.completed_at = datetime.now(timezone.utc)
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        log_event(db, org_id, audit.id, "audit_completed",
                  f"Audit processing completed — {counts['findings']} finding(s) raised.", actor)
        db.commit()

        # Trigger n8n business notification automations (graceful error handling)
        try:
            trigger_appropriate_n8n_notifications(db, audit)
        except Exception as notif_err:  # noqa: BLE001
            logger.warning("n8n notification hook encountered non-fatal error: %s", notif_err)

        return {"ok": True, "counts": counts, "status": audit.status}
    except Exception as e:  # noqa: BLE001
        logger.exception("Audit pipeline failed")
        db.rollback()
        audit = db.get(Audit, audit.id)
        if audit:
            audit.status = "failed"
            audit.error_message = str(e)
            db.add(ExtractionRun(audit_id=audit.id, status="failed", log=log + [{"ts": datetime.now(timezone.utc).isoformat(), "message": f"FAILED: {e}"}], error=str(e), completed_at=datetime.now(timezone.utc)))
            log_event(db, org_id, audit.id, "audit_failed", f"Audit processing failed: {e}", actor)
            db.commit()

            try:
                trigger_appropriate_n8n_notifications(db, audit, error_message=str(e))
            except Exception as notif_err:  # noqa: BLE001
                logger.warning("n8n notification failure hook encountered non-fatal error: %s", notif_err)

        return {"ok": False, "error": str(e)}


def recover_interrupted_audits(db: Session) -> int:
    """Find any audits or runs left in progress from an unexpected shutdown and recover them.

    Audits in 'auditing' or 'processing' are transitioned to 'review_required' with an explanatory
    error message so users can safely re-run them or inspect current status without deadlock.
    Active runs are marked as failed, and any processing documents reset to pending.
    """
    stuck_audits = db.query(Audit).filter(Audit.status.in_(["auditing", "processing"])).all()
    count = 0
    now = datetime.now(timezone.utc)
    for audit in stuck_audits:
        count += 1
        audit.status = "review_required"
        audit.error_message = "Audit was interrupted by a server restart or worker shutdown. Ready for re-run."

        # Reset documents that were mid-processing
        mid_docs = db.query(Document).filter(Document.audit_id == audit.id, Document.status == "processing").all()
        for doc in mid_docs:
            doc.status = "pending"

        # Fail any open runs
        open_runs = db.query(ExtractionRun).filter(ExtractionRun.audit_id == audit.id, ExtractionRun.status == "running").all()
        for run in open_runs:
            run.status = "failed"
            run.error = "Interrupted by server restart"
            run.completed_at = now
            current_log = run.log or []
            run.log = current_log + [{"ts": now.isoformat(), "message": "FAILED: Interrupted by server restart"}]

        log_event(
            db, audit.organization_id, audit.id, "audit_recovered",
            "Audit state recovered after server restart.", None,
            {"interrupted_status": "auditing"},
        )

    if count > 0:
        db.commit()
        logger.warning("Recovered %d interrupted audit(s) during startup.", count)
    return count

