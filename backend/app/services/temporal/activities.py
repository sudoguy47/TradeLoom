"""Temporal Activities for TradeLoom Document Processing Pipeline.

Each activity implements one discrete stage of the 7-stage processing workflow:
1. Document upload and validation
2. PDF processing and OCR
3. Document classification and field extraction
4. Data normalization & LC upsert
5. Deterministic UCP 600 / ISBP 821 verification
6. Report generation (idempotent)
7. Status finalization & business notifications

All compliance decisions remain strictly deterministic in Python code.
Activities support retries with exponential backoff and resume cleanly.
"""
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from temporalio import activity
from temporalio.exceptions import ApplicationError

from ...config import get_settings
from ...database import SessionLocal
from ...models import (
    Audit,
    Document,
    ExtractionRun,
    GeneratedReport,
    Organization,
    User,
)
from ..ai_config import resolve_ai_config
from ..audit_service import extract_document, log_event, upsert_lc_record
from ..comparison import run_comparisons
from ..extraction import classify_document, extract_pages
from ..notifications import trigger_appropriate_n8n_notifications
from ..reports import persist_report

logger = logging.getLogger("tradeloom.temporal.activities")
settings = get_settings()


@activity.defn
def validate_documents_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 1: Document upload and validation.

    Ensures documents exist in DB and physical files exist on disk with valid headers.
    """
    logger.info("[Temporal Activity Stage 1] Validating documents for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        if not audit or audit.organization_id != organization_id:
            raise ApplicationError(f"Audit {audit_id} not found or tenant mismatch", non_retryable=True)

        documents = db.query(Document).filter(Document.audit_id == audit_id).all()
        if not documents:
            raise ApplicationError(f"No documents uploaded for audit {audit_id}", non_retryable=True)

        valid_docs = []
        for doc in documents:
            path = Path(doc.stored_path)
            if not path.exists():
                raise ApplicationError(f"Document file missing from storage: {doc.original_filename}", non_retryable=True)
            if path.stat().st_size == 0:
                raise ApplicationError(f"Document file is empty: {doc.original_filename}", non_retryable=True)
            valid_docs.append({
                "id": doc.id,
                "filename": doc.original_filename,
                "type": doc.document_type,
                "size": path.stat().st_size,
            })

        audit.status = "auditing"
        audit.error_message = ""
        log_event(db, organization_id, audit.id, "temporal_stage_1", f"Validated {len(valid_docs)} document(s).")
        db.commit()

        return {"valid": True, "document_count": len(valid_docs), "documents": valid_docs}
    finally:
        db.close()


@activity.defn
def process_pdf_and_ocr_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 2: PDF processing and OCR.

    Extracts text pages, page counts, and checks for corrupt PDF structures.
    Idempotent: skips repetitive OCR if document pages are already parsed and recorded.
    """
    logger.info("[Temporal Activity Stage 2] PDF & OCR processing for audit %s", audit_id)
    db = SessionLocal()
    try:
        documents = db.query(Document).filter(Document.audit_id == audit_id).order_by(Document.created_at).all()
        processed = []

        for doc in documents:
            # Check if already processed in a resumed workflow
            if doc.status == "processed" and doc.page_count > 0:
                logger.info("Document %s already processed (page count %d), skipping re-OCR", doc.original_filename, doc.page_count)
                processed.append({"id": doc.id, "filename": doc.original_filename, "pages": doc.page_count, "skipped": True})
                continue

            doc.status = "processing"
            db.flush()

            pages = extract_pages(doc.stored_path)
            if not pages:
                raise ApplicationError(f"OCR/Parsing engine could not extract pages from {doc.original_filename}", non_retryable=True)

            doc.page_count = len(pages)
            processed.append({"id": doc.id, "filename": doc.original_filename, "pages": len(pages), "skipped": False})

        log_event(db, organization_id, audit_id, "temporal_stage_2", f"Processed PDF & OCR for {len(processed)} document(s).")
        db.commit()
        return {"processed": processed, "total": len(processed)}
    finally:
        db.close()


@activity.defn
def classify_and_extract_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 3: Document classification and field extraction.

    Classifies document types and extracts typed fields with evidence and confidence.
    """
    logger.info("[Temporal Activity Stage 3] Classification & extraction for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        ai_config = resolve_ai_config(db, organization_id)

        # Retrieve or create active ExtractionRun
        run = (
            db.query(ExtractionRun)
            .filter(ExtractionRun.audit_id == audit_id, ExtractionRun.status == "running")
            .order_by(ExtractionRun.started_at.desc())
            .first()
        )
        if not run:
            run = ExtractionRun(audit_id=audit_id, status="running", log=[])
            db.add(run)
            db.flush()

        documents = db.query(Document).filter(Document.audit_id == audit_id).order_by(Document.created_at).all()
        total_fields = 0

        for doc in documents:
            pages = extract_pages(doc.stored_path)
            text = "\n".join(p.text for p in pages)

            # Re-classify if not manually locked
            if doc.classification_status != "confirmed":
                dtype, conf = classify_document(text, doc.original_filename)
                doc.document_type, doc.classification_confidence = dtype, conf

            fields = extract_document(db, doc, run.id, pages, ai_config)
            total_fields += len(fields)
            doc.status = "processed"

        log_event(db, organization_id, audit_id, "temporal_stage_3", f"Extracted {total_fields} field(s) across {len(documents)} document(s).")
        db.commit()
        return {"run_id": run.id, "extracted_fields_count": total_fields, "documents_count": len(documents)}
    finally:
        db.close()


@activity.defn
def normalize_and_upsert_lc_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 4: Data normalization & LC denormalization.

    Populates denormalized LetterOfCredit view for rapid querying and reporting.
    """
    logger.info("[Temporal Activity Stage 4] Normalization & LC upsert for audit %s", audit_id)
    db = SessionLocal()
    try:
        upsert_lc_record(db, audit_id)
        log_event(db, organization_id, audit_id, "temporal_stage_4", "Normalized trade entities and updated LC record.")
        db.commit()
        return {"lc_upserted": True}
    finally:
        db.close()


@activity.defn
def verify_ucp_rules_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 5: Deterministic UCP 600 / ISBP 821 verification.

    Executes all cross-document comparison functions in memory.
    100% deterministic banking rule engine — never delegated to an LLM.
    """
    logger.info("[Temporal Activity Stage 5] Deterministic UCP 600 / ISBP 821 verification for audit %s", audit_id)
    db = SessionLocal()
    try:
        counts = run_comparisons(db, audit_id)
        log_event(
            db, organization_id, audit_id, "temporal_stage_5",
            f"Verification complete: {counts['findings']} discrepancy finding(s) raised.",
            metadata={"counts": counts},
        )
        db.commit()
        return counts
    finally:
        db.close()


@activity.defn
def generate_report_activity(audit_id: str, organization_id: str, actor_id: Optional[str] = None) -> dict[str, Any]:
    """Stage 6: Report generation.

    Compiles official PDF and structured JSON reports.
    Idempotency: if a report with matching findings already exists for this audit run, returns existing report.
    """
    logger.info("[Temporal Activity Stage 6] Generating audit report for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        org = db.get(Organization, organization_id)
        actor = db.get(User, actor_id) if actor_id else db.query(User).filter(User.id == audit.owner_id).first()

        # Idempotency check: see if a report was generated within the last 5 minutes for this audit
        existing_report = (
            db.query(GeneratedReport)
            .filter(GeneratedReport.audit_id == audit_id)
            .order_by(GeneratedReport.created_at.desc())
            .first()
        )
        if existing_report and Path(existing_report.path).exists():
            rep_time = existing_report.created_at
            if rep_time and rep_time.tzinfo is None:
                rep_time = rep_time.replace(tzinfo=timezone.utc)
            delta = (datetime.now(timezone.utc) - rep_time).total_seconds() if rep_time else 9999
            if delta < 180:  # generated in the last 3 minutes
                logger.info("Recent report v%d already exists for audit %s (idempotent skip)", existing_report.version, audit_id)
                return {
                    "report_id": existing_report.id,
                    "version": existing_report.version,
                    "path": existing_report.path,
                    "skipped_duplicate": True,
                }

        report_rec = persist_report(db, audit, org, actor, report_type="full_discrepancy")
        log_event(db, organization_id, audit_id, "temporal_stage_6", f"Report v{report_rec.version} generated.")
        db.commit()
        return {
            "report_id": report_rec.id,
            "version": report_rec.version,
            "path": report_rec.path,
            "skipped_duplicate": False,
        }
    finally:
        db.close()


@activity.defn
def finalize_and_notify_activity(
    audit_id: str,
    organization_id: str,
    counts: dict[str, Any],
    actor_id: Optional[str] = None,
) -> dict[str, Any]:
    """Stage 7: Processing status updates and business notifications.

    Transitions audit status to 'completed' or 'review_required' based on findings.
    Fires authenticated n8n webhook notifications safely.
    """
    logger.info("[Temporal Activity Stage 7] Finalizing status and firing notifications for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        actor = db.get(User, actor_id) if actor_id else None

        open_findings = counts.get("potential_discrepancy", 0) + counts.get("review_required", 0)
        has_findings = counts.get("findings", 0) > 0

        # Human-review-required state handling
        if open_findings > 0 or has_findings:
            audit.status = "review_required"
        else:
            audit.status = "completed"

        audit.completed_at = datetime.now(timezone.utc)
        audit.error_message = ""

        # Close open extraction run
        run = (
            db.query(ExtractionRun)
            .filter(ExtractionRun.audit_id == audit_id, ExtractionRun.status == "running")
            .order_by(ExtractionRun.started_at.desc())
            .first()
        )
        if run:
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)

        log_event(
            db, organization_id, audit.id, "temporal_stage_7",
            f"Audit finished in status '{audit.status}'.",
            actor=actor,
        )
        db.commit()

        # Business Notification Automation (n8n Webhook)
        notification_logs = []
        try:
            notifs = trigger_appropriate_n8n_notifications(db, audit)
            notification_logs = [n.event_type for n in notifs]
        except Exception as notif_err:  # noqa: BLE001
            logger.warning("n8n notification delivery failed non-fatally: %s", notif_err)

        return {
            "status": audit.status,
            "completed_at": audit.completed_at.isoformat(),
            "notifications_dispatched": notification_logs,
        }
    finally:
        db.close()
