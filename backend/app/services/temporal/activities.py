"""Temporal Activities for TradeLoom 10-Stage Durable Compliance Pipeline.

Stages:
1. Audit Initialization
2. Document Validation
3. Document Extraction (with heartbeats & idempotent OCR skipping)
4. Field Normalization & LC Denormalization
5. Deterministic UCP 600 / ISBP 821 Compliance Checks
6. AI Investigation (fail-safe when LLM providers unavailable)
7. Independent Verification Gate (grounding check; never overrides deterministic verdicts)
8. Report Generation (idempotent)
9. Notification Dispatch (idempotent webhook + email)
10. Workflow Completion (plus WAITING_FOR_APPROVAL signal support & failure recovery)
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from temporalio import activity
from temporalio.exceptions import ApplicationError

from ...config import get_settings
from ...database import SessionLocal
from ...models import (
    ApprovalRecord,
    Audit,
    Document,
    ExtractionRun,
    Finding,
    FindingInvestigation,
    GeneratedReport,
    Organization,
    User,
    WorkflowExecution,
)
from ..ai_config import resolve_ai_config
from ..audit_service import extract_document, log_event, upsert_lc_record
from ..comparison import run_comparisons
from ..discrepancy_ai import investigate_audit_discrepancies_async
from ..extraction import classify_document, extract_pages
from ..notifications import (
    EVENT_APPROVAL_REQUESTED,
    EVENT_WORKFLOW_FAILED,
    dispatch_notification_event,
    trigger_appropriate_n8n_notifications,
)
from ..reports import persist_report
from ..verification_pipeline import run_independent_verification

logger = logging.getLogger("tradeloom.temporal.activities")
settings = get_settings()


def _safe_heartbeat(payload: dict[str, Any]) -> None:
    """Send Temporal activity heartbeat when running inside an activity worker context."""
    try:
        activity.heartbeat(payload)
    except RuntimeError:
        # Direct unit invocation outside a Temporal worker context
        pass


def _activity_attempt() -> int:
    try:
        return int(activity.info().attempt)
    except RuntimeError:
        return 1


def _upsert_workflow_stage(
    db,
    *,
    audit_id: str,
    organization_id: str,
    stage: str,
    stage_index: int,
    stage_status: str = "completed",
    workflow_status: str = "running",
    workflow_id: Optional[str] = None,
    run_id: str = "",
    error: str = "",
) -> None:
    wf_id = workflow_id or f"tradeloom-audit-{audit_id}"
    rec = (
        db.query(WorkflowExecution)
        .filter(WorkflowExecution.audit_id == audit_id, WorkflowExecution.workflow_id == wf_id)
        .order_by(WorkflowExecution.started_at.desc())
        .first()
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    attempt = _activity_attempt()
    if not rec:
        rec = WorkflowExecution(
            organization_id=organization_id,
            audit_id=audit_id,
            workflow_id=wf_id,
            run_id=run_id,
            orchestrator="temporal",
            status=workflow_status,
            current_stage=stage,
            stage_index=stage_index,
            total_stages=10,
            stage_timings=[],
        )
        db.add(rec)
        db.flush()

    timings = list(rec.stage_timings or [])
    timings.append(
        {
            "stage": stage,
            "stage_index": stage_index,
            "status": stage_status,
            "attempts": attempt,
            "recorded_at": now_iso,
            "error": error[:300] if error else "",
        }
    )
    rec.stage_timings = timings
    rec.current_stage = stage
    rec.stage_index = stage_index
    rec.status = workflow_status
    if attempt > 1:
        rec.retry_count = max(rec.retry_count, attempt - 1)
    if error:
        rec.last_error = error[:500]
    if workflow_status in ("completed", "failed", "cancelled"):
        rec.completed_at = datetime.now(timezone.utc)


@activity.defn
def initialize_audit_activity(
    audit_id: str,
    organization_id: str,
    workflow_id: Optional[str] = None,
    run_id: str = "",
) -> dict[str, Any]:
    """Stage 1: Audit Initialization."""
    logger.info("[Temporal Stage 1] Initializing audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        if not audit or audit.organization_id != organization_id:
            raise ApplicationError(f"Audit {audit_id} not found or tenant mismatch", non_retryable=True)

        audit.status = "auditing"
        audit.error_message = ""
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

        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="audit_initialization",
            stage_index=1,
            workflow_id=workflow_id,
            run_id=run_id,
        )
        log_event(db, organization_id, audit.id, "temporal_stage_1_init", "Workflow audit initialization complete.")
        db.commit()
        return {"initialized": True, "audit_id": audit_id, "run_id": run.id}
    finally:
        db.close()


@activity.defn
def validate_documents_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 2: Document validation (DB presence, file existence, non-empty payload)."""
    logger.info("[Temporal Stage 2] Validating documents for audit %s", audit_id)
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
            valid_docs.append(
                {
                    "id": doc.id,
                    "filename": doc.original_filename,
                    "type": doc.document_type,
                    "size": path.stat().st_size,
                }
            )

        audit.status = "auditing"
        audit.error_message = ""
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="document_validation",
            stage_index=2,
        )
        log_event(db, organization_id, audit.id, "temporal_stage_2_val", f"Validated {len(valid_docs)} document(s).")
        db.commit()
        return {"valid": True, "document_count": len(valid_docs), "documents": valid_docs}
    finally:
        db.close()


@activity.defn
def process_pdf_and_ocr_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Idempotent PDF & OCR processing step with per-document heartbeats."""
    logger.info("[Temporal Extraction A] PDF & OCR processing for audit %s", audit_id)
    db = SessionLocal()
    try:
        documents = db.query(Document).filter(Document.audit_id == audit_id).order_by(Document.created_at).all()
        processed = []

        for idx, doc in enumerate(documents, start=1):
            _safe_heartbeat({"step": "pdf_ocr", "doc": idx, "total": len(documents)})
            if doc.status == "processed" and doc.page_count > 0:
                processed.append({"id": doc.id, "filename": doc.original_filename, "pages": doc.page_count, "skipped": True})
                continue

            doc.status = "processing"
            db.flush()
            pages = extract_pages(doc.stored_path)
            if not pages:
                raise ApplicationError(f"OCR/Parsing engine could not extract pages from {doc.original_filename}", non_retryable=True)
            doc.page_count = len(pages)
            processed.append({"id": doc.id, "filename": doc.original_filename, "pages": len(pages), "skipped": False})

        log_event(db, organization_id, audit_id, "temporal_ocr", f"Processed PDF & OCR for {len(processed)} document(s).")
        db.commit()
        return {"processed": processed, "total": len(processed)}
    finally:
        db.close()


@activity.defn
def classify_and_extract_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Document classification and typed field extraction step with heartbeats."""
    logger.info("[Temporal Extraction B] Classification & extraction for audit %s", audit_id)
    db = SessionLocal()
    try:
        db.get(Audit, audit_id)
        ai_config = resolve_ai_config(db, organization_id)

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

        for idx, doc in enumerate(documents, start=1):
            _safe_heartbeat({"step": "extract", "doc": idx, "total": len(documents)})
            pages = extract_pages(doc.stored_path)
            text = "\n".join(p.text for p in pages)
            if doc.classification_status != "confirmed":
                dtype, conf = classify_document(text, doc.original_filename)
                doc.document_type, doc.classification_confidence = dtype, conf
            fields = extract_document(db, doc, run.id, pages, ai_config)
            total_fields += len(fields)
            doc.status = "processed"

        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="document_extraction",
            stage_index=3,
        )
        log_event(db, organization_id, audit_id, "temporal_stage_3_extract", f"Extracted {total_fields} field(s).")
        db.commit()
        return {"run_id": run.id, "extracted_fields_count": total_fields, "documents_count": len(documents)}
    finally:
        db.close()


@activity.defn
def extract_documents_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 3: Composite Document Extraction (PDF/OCR + Classification + Field Extraction with heartbeats)."""
    ocr_res = process_pdf_and_ocr_activity(audit_id, organization_id)
    ext_res = classify_and_extract_activity(audit_id, organization_id)
    return {**ext_res, "ocr": ocr_res}


@activity.defn
def normalize_and_upsert_lc_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 4: Field Normalization & LC Denormalization."""
    logger.info("[Temporal Stage 4] Normalization & LC upsert for audit %s", audit_id)
    db = SessionLocal()
    try:
        upsert_lc_record(db, audit_id)
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="field_normalization",
            stage_index=4,
        )
        log_event(db, organization_id, audit_id, "temporal_stage_4_norm", "Normalized trade entities and updated LC record.")
        db.commit()
        return {"lc_upserted": True}
    finally:
        db.close()


@activity.defn
def verify_ucp_rules_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 5: Deterministic UCP 600 / ISBP 821 Compliance Checks."""
    logger.info("[Temporal Stage 5] Deterministic compliance checks for audit %s", audit_id)
    db = SessionLocal()
    try:
        counts = run_comparisons(db, audit_id)
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="deterministic_compliance_checks",
            stage_index=5,
        )
        log_event(
            db,
            organization_id,
            audit_id,
            "temporal_stage_5_rules",
            f"Verification complete: {counts['findings']} discrepancy finding(s) raised.",
            metadata={"counts": counts},
        )
        db.commit()
        return counts
    finally:
        db.close()


@activity.defn
def investigate_discrepancies_activity(
    audit_id: str,
    organization_id: str,
    actor_id: Optional[str] = None,
) -> dict[str, Any]:
    """Stage 6: AI Discrepancy Investigation (gracefully records 'unavailable' if no LLM configured)."""
    logger.info("[Temporal Stage 6] AI discrepancy investigation for audit %s", audit_id)
    db = SessionLocal()
    try:
        _safe_heartbeat({"step": "ai_investigation", "audit_id": audit_id})
        audit = db.get(Audit, audit_id)
        actor = db.get(User, actor_id) if actor_id else db.get(User, audit.owner_id)
        findings = db.query(Finding).filter(Finding.audit_id == audit_id).all()
        eligible = [f for f in findings if f.severity in ("critical", "high")]

        if not eligible:
            _upsert_workflow_stage(
                db,
                audit_id=audit_id,
                organization_id=organization_id,
                stage="ai_investigation",
                stage_index=6,
            )
            db.commit()
            return {"investigated": 0, "skipped_reason": "No critical/high findings"}

        batch = asyncio.run(
            investigate_audit_discrepancies_async(
                db,
                audit_id,
                actor,
                severities=["critical", "high"],
                force=False,
            )
        )
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="ai_investigation",
            stage_index=6,
        )
        db.commit()
        return {
            "investigated": batch.investigated_count,
            "unavailable": batch.unavailable_count,
            "inconclusive": batch.inconclusive_count,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("Stage 6 AI investigation degraded safely for audit %s: %s", audit_id, exc)
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="ai_investigation",
            stage_index=6,
            stage_status="degraded",
            error=str(exc),
        )
        db.commit()
        return {"investigated": 0, "unavailable": 1, "error": str(exc)[:200]}
    finally:
        db.close()


@activity.defn
def independent_verification_activity(audit_id: str, organization_id: str) -> dict[str, Any]:
    """Stage 7: Multi-layer independent verification over findings & AI diagnostics."""
    logger.info("[Temporal Stage 7] Independent verification pipeline for audit %s", audit_id)
    db = SessionLocal()
    try:
        findings = db.query(Finding).filter(Finding.audit_id == audit_id).all()
        invs = db.query(FindingInvestigation).filter(FindingInvestigation.audit_id == audit_id).all()
        critical_high_count = sum(1 for f in findings if f.severity in ("critical", "high"))
        human_review_required = critical_high_count > 0
        verified_results = []
        for f in findings:
            res = run_independent_verification(db, f, organization_id)
            verified_results.append(res.final_investigation_status)
            if res.human_review_required:
                human_review_required = True

        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="independent_verification",
            stage_index=7,
        )
        log_event(
            db,
            organization_id,
            audit_id,
            "temporal_stage_7_verify",
            f"Independent verification ran on {len(findings)} finding(s) (human_review_required={human_review_required}).",
        )
        db.commit()
        return {
            "high_risk_findings": critical_high_count,
            "investigations_reviewed": len(invs),
            "verifier_statuses": verified_results,
            "human_review_required": human_review_required,
        }
    finally:
        db.close()


@activity.defn
def record_waiting_for_approval_activity(
    audit_id: str,
    organization_id: str,
    actor_id: Optional[str] = None,
    reason: str = "High-risk compliance findings require human reviewer sign-off before completion.",
) -> dict[str, Any]:
    """Persist ApprovalRecord(pending) & mark WorkflowExecution as WAITING_FOR_APPROVAL."""
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        requester_id = actor_id or audit.owner_id
        approval = ApprovalRecord(
            organization_id=organization_id,
            audit_id=audit_id,
            approval_type="workflow_action",
            status="pending",
            requested_by=requester_id,
            reason=reason,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(approval)
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="WAITING_FOR_APPROVAL",
            stage_index=7,
            stage_status="waiting",
            workflow_status="waiting_for_approval",
        )
        log_event(
            db,
            organization_id,
            audit_id,
            "workflow_waiting_for_approval",
            f"Workflow paused in WAITING_FOR_APPROVAL (approval_id={approval.id}).",
        )
        db.commit()
        try:
            dispatch_notification_event(db, organization_id, EVENT_APPROVAL_REQUESTED, audit=audit)
        except Exception:  # noqa: BLE001  # nosec B110
            pass
        return {"approval_id": approval.id}
    finally:
        db.close()


@activity.defn
def resolve_approval_gate_activity(
    audit_id: str,
    organization_id: str,
    approval_id: str,
    decision: str,
    decided_by: str,
    notes: str = "",
) -> dict[str, Any]:
    """Record approval decision on ApprovalRecord and resume WorkflowExecution."""
    db = SessionLocal()
    try:
        rec = db.get(ApprovalRecord, approval_id)
        if rec and rec.status == "pending":
            rec.status = "approved" if decision == "approve" else "rejected"
            rec.decided_by = decided_by
            rec.decision_notes = notes
            rec.decided_at = datetime.now(timezone.utc)
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="approval_resolved",
            stage_index=7,
            stage_status="completed",
            workflow_status="running",
        )
        log_event(
            db,
            organization_id,
            audit_id,
            "workflow_approval_resumed",
            f"Workflow resumed after human decision '{decision}' by {decided_by}.",
        )
        db.commit()
        return {"approval_id": approval_id, "decision": decision}
    finally:
        db.close()


@activity.defn
def generate_report_activity(audit_id: str, organization_id: str, actor_id: Optional[str] = None) -> dict[str, Any]:
    """Stage 8: Idempotent Report Generation."""
    logger.info("[Temporal Stage 8] Generating audit report for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        org = db.get(Organization, organization_id)
        actor = db.get(User, actor_id) if actor_id else db.query(User).filter(User.id == audit.owner_id).first()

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
            if delta < 180:
                _upsert_workflow_stage(
                    db,
                    audit_id=audit_id,
                    organization_id=organization_id,
                    stage="report_generation",
                    stage_index=8,
                )
                db.commit()
                return {
                    "report_id": existing_report.id,
                    "version": existing_report.version,
                    "path": existing_report.path,
                    "skipped_duplicate": True,
                }

        report_rec = persist_report(db, audit, org, actor, report_type="full_discrepancy")
        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="report_generation",
            stage_index=8,
        )
        log_event(db, organization_id, audit_id, "temporal_stage_8_report", f"Report v{report_rec.version} generated.")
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
def dispatch_notifications_activity(
    audit_id: str,
    organization_id: str,
    counts: dict[str, Any],
) -> dict[str, Any]:
    """Stage 9: Notification Dispatch (idempotent webhook + email)."""
    logger.info("[Temporal Stage 9] Dispatching notifications for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        open_findings = counts.get("potential_discrepancy", 0) + counts.get("review_required", 0)
        has_findings = counts.get("findings", 0) > 0
        # Ensure status reflects verification counts prior to notification classification
        if audit.status == "auditing":
            audit.status = "review_required" if (open_findings > 0 or has_findings) else "completed"
            db.flush()

        dispatched = []
        try:
            notifs = trigger_appropriate_n8n_notifications(db, audit)
            dispatched = [n.event_type for n in notifs]
        except Exception as notif_err:  # noqa: BLE001
            logger.warning("Notification dispatch degraded non-fatally: %s", notif_err)

        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="notification_dispatch",
            stage_index=9,
        )
        db.commit()
        return {"notifications_dispatched": dispatched}
    finally:
        db.close()


@activity.defn
def complete_workflow_activity(
    audit_id: str,
    organization_id: str,
    counts: dict[str, Any],
    actor_id: Optional[str] = None,
) -> dict[str, Any]:
    """Stage 10: Workflow Completion."""
    logger.info("[Temporal Stage 10] Completing workflow for audit %s", audit_id)
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        actor = db.get(User, actor_id) if actor_id else None
        open_findings = counts.get("potential_discrepancy", 0) + counts.get("review_required", 0)
        has_findings = counts.get("findings", 0) > 0

        audit.status = "review_required" if (open_findings > 0 or has_findings) else "completed"
        audit.completed_at = datetime.now(timezone.utc)
        audit.error_message = ""

        run = (
            db.query(ExtractionRun)
            .filter(ExtractionRun.audit_id == audit_id, ExtractionRun.status == "running")
            .order_by(ExtractionRun.started_at.desc())
            .first()
        )
        if run:
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)

        _upsert_workflow_stage(
            db,
            audit_id=audit_id,
            organization_id=organization_id,
            stage="workflow_completion",
            stage_index=10,
            workflow_status="completed",
        )
        log_event(
            db,
            organization_id,
            audit.id,
            "temporal_stage_10_complete",
            f"Audit finished in status '{audit.status}'.",
            actor=actor,
        )
        db.commit()
        return {"status": audit.status, "completed_at": audit.completed_at.isoformat()}
    finally:
        db.close()


@activity.defn
def finalize_and_notify_activity(
    audit_id: str,
    organization_id: str,
    counts: dict[str, Any],
    actor_id: Optional[str] = None,
) -> dict[str, Any]:
    """Legacy 7-stage composite activity combining Notification Dispatch + Workflow Completion."""
    notif_res = dispatch_notifications_activity(audit_id, organization_id, counts)
    comp_res = complete_workflow_activity(audit_id, organization_id, counts, actor_id)
    return {**comp_res, **notif_res}


@activity.defn
def mark_workflow_failed_activity(
    audit_id: str,
    organization_id: str,
    error_message: str,
    cancelled: bool = False,
) -> dict[str, Any]:
    """Terminal failure / cancellation handler that persists DB state and dispatches workflow.failed alert."""
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        wf_status = "cancelled" if cancelled else "failed"
        if audit:
            audit.status = "failed"
            audit.error_message = error_message[:500]
            _upsert_workflow_stage(
                db,
                audit_id=audit_id,
                organization_id=organization_id,
                stage=wf_status,
                stage_index=0,
                stage_status=wf_status,
                workflow_status=wf_status,
                error=error_message,
            )
            log_event(db, organization_id, audit.id, f"workflow_{wf_status}", error_message[:500])
            db.commit()
            try:
                dispatch_notification_event(
                    db,
                    organization_id,
                    EVENT_WORKFLOW_FAILED,
                    audit=audit,
                    error_message=error_message,
                )
            except Exception:  # noqa: BLE001  # nosec B110
                pass
        return {"status": wf_status, "error": error_message[:300]}
    finally:
        db.close()
