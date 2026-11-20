"""Audit CRUD, run pipeline, status and results with strict multi-tenant authorization."""
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal, get_db
from ..deps import (
    ROLE_RANK,
    get_current_user,
    get_user_org_membership,
    verify_audit_access,
)
from ..models import (
    Audit,
    AuditEvent,
    ComparisonResult,
    CorrectionDraft,
    Document,
    ExtractedField,
    ExtractionRun,
    Finding,
    FindingComment,
    GeneratedReport,
    LetterOfCredit,
    Organization,
    RuleEvaluation,
    User,
)
from ..services.audit_service import log_event, run_audit_pipeline
from ..services.discrepancy_ai import (
    BatchInvestigationResponse,
    InvestigationRequest,
    investigate_audit_discrepancies_async,
)

router = APIRouter(prefix="/api/v1", tags=["audits"])
logger = logging.getLogger("tradeloom.audits")


class CreateAuditRequest(BaseModel):
    reference: Optional[str] = Field(default=None, max_length=60)
    organization_id: Optional[str] = Field(default=None, max_length=36)
    lc_number: str = Field(default="", max_length=120)
    applicant: str = Field(default="", max_length=300)
    beneficiary: str = Field(default="", max_length=300)
    transaction_type: str = Field(default="export", pattern="^(export|import)$")
    currency: str = Field(default="USD", max_length=10)
    description: str = Field(default="", max_length=4000)


class UpdateAuditRequest(BaseModel):
    reference: Optional[str] = Field(default=None, max_length=60)
    lc_number: Optional[str] = Field(default=None, max_length=120)
    applicant: Optional[str] = Field(default=None, max_length=300)
    beneficiary: Optional[str] = Field(default=None, max_length=300)
    transaction_type: Optional[str] = Field(default=None, pattern="^(export|import)$")
    currency: Optional[str] = Field(default=None, max_length=10)
    description: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[str] = Field(default=None, max_length=40)


def _serialize_audit(a: Audit) -> dict:
    return {
        "id": a.id,
        "reference": a.reference,
        "lc_number": a.lc_number,
        "applicant": a.applicant,
        "beneficiary": a.beneficiary,
        "transaction_type": a.transaction_type,
        "currency": a.currency,
        "description": a.description,
        "status": a.status,
        "error_message": a.error_message or "",
        "owner_id": a.owner_id,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
    }


@router.post("/audits", status_code=status.HTTP_201_CREATED)
def create_audit(
    payload: CreateAuditRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_org_id = payload.organization_id or x_organization_id
    membership = get_user_org_membership(user, db, org_id=target_org_id)
    if ROLE_RANK.get(membership.role, 0) < 2:  # auditor+
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role in organization to create audits.")

    org = db.get(Organization, membership.organization_id)
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")

    reference = (payload.reference or "").strip()
    if not reference:
        now = datetime.now(timezone.utc)
        count = db.query(Audit).filter(Audit.organization_id == org.id).count() + 1
        reference = f"TG-{now.strftime('%Y%m')}-{count:04d}"
    if db.query(Audit).filter(Audit.organization_id == org.id, Audit.reference == reference).first():
        raise HTTPException(status.HTTP_409_CONFLICT, f"Audit reference “{reference}” already exists.")

    audit = Audit(
        organization_id=org.id,
        reference=reference,
        lc_number=payload.lc_number,
        applicant=payload.applicant,
        beneficiary=payload.beneficiary,
        transaction_type=payload.transaction_type,
        currency=payload.currency.upper(),
        description=payload.description,
        status="draft",
        owner_id=user.id,
    )
    db.add(audit)
    db.flush()
    log_event(db, org.id, audit.id, "audit_created", f"Audit {reference} created for LC {payload.lc_number or '(pending)'}.", user)
    db.commit()
    return _serialize_audit(audit)


@router.get("/audits")
def list_audits(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort: str = Query(default="created_at"),
    order: str = Query(default="desc"),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    q = db.query(Audit).filter(Audit.organization_id == membership.organization_id)
    if search:
        like = f"%{search}%"
        q = q.filter(or_(Audit.reference.ilike(like), Audit.lc_number.ilike(like),
                         Audit.applicant.ilike(like), Audit.beneficiary.ilike(like)))
    if status_filter:
        q = q.filter(Audit.status == status_filter)
    total = q.count()
    sort_col = getattr(Audit, sort, Audit.created_at)
    q = q.order_by(sort_col.desc() if order == "desc" else sort_col.asc())
    items = q.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serialize_audit(a) for a in items], "total": total, "page": page, "page_size": page_size}


@router.get("/audits/{audit_id}")
def get_audit(audit_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    documents = db.query(Document).filter(Document.audit_id == audit.id).order_by(Document.created_at).all()
    findings = db.query(Finding).filter(Finding.audit_id == audit.id).all()
    events = db.query(AuditEvent).filter(AuditEvent.audit_id == audit.id).order_by(AuditEvent.created_at.desc()).limit(25).all()
    lc = db.query(LetterOfCredit).filter(LetterOfCredit.audit_id == audit.id).first()
    severity_counts = {s: sum(1 for f in findings if f.severity == s) for s in ["critical", "high", "medium", "low", "informational"]}
    status_counts = {s: sum(1 for f in findings if f.status == s) for s in ["open", "under_review", "confirmed", "false_positive", "resolved", "waived", "closed"]}
    return {
        **_serialize_audit(audit),
        "documents": [
            {"id": d.id, "audit_id": d.audit_id, "document_type": d.document_type, "classification_confidence": d.classification_confidence,
             "classification_status": d.classification_status, "page_count": d.page_count,
             "original_filename": d.original_filename, "file_size": d.file_size, "mime_type": d.mime_type, "status": d.status,
             "version": d.version, "created_at": d.created_at.isoformat() if d.created_at else None}
            for d in documents
        ],
        "letter_of_credit": ({
            "lc_number": lc.lc_number, "issuing_bank": lc.issuing_bank, "advising_bank": lc.advising_bank,
            "applicant": lc.applicant, "beneficiary": lc.beneficiary, "amount": lc.amount,
            "currency": lc.currency, "issue_date": lc.issue_date, "expiry_date": lc.expiry_date,
            "latest_shipment_date": lc.latest_shipment_date, "port_of_loading": lc.port_of_loading,
            "port_of_discharge": lc.port_of_discharge, "goods_description": lc.goods_description,
        } if lc else None),
        "findings_summary": {
            "total": len(findings),
            "open": sum(1 for f in findings if f.status == "open"),
            "unresolved": sum(1 for f in findings if f.status in ("open", "under_review", "confirmed")),
            "by_severity": severity_counts, "by_status": status_counts,
        },
        "events": [
            {"id": e.id, "event_type": e.event_type, "message": e.message, "actor_name": e.actor_name,
             "created_at": e.created_at.isoformat() if e.created_at else None}
            for e in events
        ],
        "reports_count": db.query(GeneratedReport).filter(GeneratedReport.audit_id == audit.id).count(),
    }


@router.patch("/audits/{audit_id}")
def update_audit(audit_id: str, payload: UpdateAuditRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, membership = verify_audit_access(db, user, audit_id, min_role="commercial_manager")
    data = payload.model_dump(exclude_unset=True)
    if "reference" in data and data["reference"]:
        if db.query(Audit).filter(Audit.organization_id == audit.organization_id, Audit.reference == data["reference"], Audit.id != audit.id).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "Reference already in use.")
    if "currency" in data and data["currency"]:
        data["currency"] = data["currency"].upper()
    for k, v in data.items():
        setattr(audit, k, v)
    log_event(db, audit.organization_id, audit.id, "audit_updated", f"Audit {audit.reference} updated ({', '.join(data) or 'no fields'}).", user)
    db.commit()
    return _serialize_audit(audit)


@router.delete("/audits/{audit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_audit(audit_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, membership = verify_audit_access(db, user, audit_id, min_role="admin")
    org_id = audit.organization_id
    doc_ids = [d.id for d in db.query(Document).filter(Document.audit_id == audit.id).all()]
    if doc_ids:
        db.query(ExtractedField).filter(ExtractedField.document_id.in_(doc_ids)).delete(synchronize_session=False)
    finding_ids = [f.id for f in db.query(Finding).filter(Finding.audit_id == audit.id).all()]
    if finding_ids:
        db.query(FindingComment).filter(FindingComment.finding_id.in_(finding_ids)).delete(synchronize_session=False)
    for model in (Document, ExtractionRun, ComparisonResult, Finding, CorrectionDraft, GeneratedReport, LetterOfCredit, RuleEvaluation):
        db.query(model).filter(model.audit_id == audit.id).delete(synchronize_session=False)
    db.query(AuditEvent).filter(AuditEvent.audit_id == audit.id).delete(synchronize_session=False)
    db.delete(audit)
    db.commit()

    settings = get_settings()
    storage_dir = Path(settings.STORAGE_DIR).resolve() / org_id / audit.id
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)
    return None


def _run_in_background(audit_id: str, org_id: str, actor_id: Optional[str]):
    db = SessionLocal()
    try:
        audit = db.get(Audit, audit_id)
        if not audit or audit.organization_id != org_id:
            return
        actor = db.get(User, actor_id) if actor_id else None
        run_audit_pipeline(db, audit, actor)
    finally:
        db.close()


@router.post("/audits/{audit_id}/run")
async def run_audit(audit_id: str, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, membership = verify_audit_access(db, user, audit_id, min_role="auditor")
    if audit.status == "auditing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This audit is already processing.")
    doc_count = db.query(Document).filter(Document.audit_id == audit.id).count()
    if doc_count == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Upload at least one document before running the audit.")
    audit.status = "auditing"
    audit.error_message = ""
    db.commit()

    settings = get_settings()
    if settings.TEMPORAL_ENABLED:
        try:
            from ..services.temporal import start_temporal_document_workflow
            res = await start_temporal_document_workflow(audit.id, audit.organization_id, user.id)
            if res.get("ok"):
                return {
                    "status": "auditing",
                    "audit_id": audit.id,
                    "orchestrator": "temporal",
                    "workflow_id": res.get("workflow_id"),
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Temporal workflow dispatch failed, falling back to background worker: %s", exc)

    background.add_task(_run_in_background, audit.id, audit.organization_id, user.id)
    return {"status": "auditing", "audit_id": audit.id, "orchestrator": "background"}


@router.get("/audits/{audit_id}/status")
async def audit_status(audit_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    latest_run = (
        db.query(ExtractionRun).filter(ExtractionRun.audit_id == audit.id)
        .order_by(ExtractionRun.started_at.desc()).first()
    )
    docs = db.query(Document).filter(Document.audit_id == audit.id).all()
    out = {
        "audit_id": audit.id, "status": audit.status, "error_message": audit.error_message or "",
        "documents_total": len(docs),
        "documents_processed": sum(1 for d in docs if d.status == "processed"),
        "documents_failed": sum(1 for d in docs if d.status == "failed"),
        "latest_run": ({
            "id": latest_run.id, "status": latest_run.status,
            "started_at": latest_run.started_at.isoformat() if latest_run.started_at else None,
            "completed_at": latest_run.completed_at.isoformat() if latest_run.completed_at else None,
            "log": latest_run.log or [], "error": latest_run.error or "",
        } if latest_run else None),
    }

    settings = get_settings()
    if settings.TEMPORAL_ENABLED:
        try:
            from ..services.temporal import get_workflow_progress
            out["temporal_progress"] = await get_workflow_progress(audit.id)
        except Exception:  # noqa: BLE001
            pass

    return out


@router.get("/audits/{audit_id}/results")
def audit_results(audit_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).order_by(ComparisonResult.comparison_id).all()
    counts = {r: sum(1 for c in comparisons if c.result == r) for r in ["pass", "potential_discrepancy", "review_required", "insufficient_evidence", "not_applicable"]}
    return {
        "audit_id": audit.id, "status": audit.status, "counts": counts,
        "comparisons": [
            {"comparison_id": c.comparison_id, "category": c.category, "field": c.field,
             "expected": c.expected, "actual": c.actual, "difference": c.difference,
             "rule_reference": c.rule_reference, "result": c.result,
             "source_documents": c.source_documents, "evidence": c.evidence,
             "created_at": c.created_at.isoformat() if c.created_at else None}
            for c in comparisons
        ],
    }


@router.post("/audits/{audit_id}/investigate-discrepancies", response_model=BatchInvestigationResponse)
async def batch_investigate_audit_discrepancies(
    audit_id: str,
    payload: Optional[InvestigationRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Trigger batch Pydantic AI discrepancy investigations across all open findings for an audit presentation.

    Requires auditor or owner role in the organization.
    Runs each investigation in isolated context and returns structured diagnostic analysis.
    """
    force = payload.force if payload else False
    return await investigate_audit_discrepancies_async(db, audit_id, user, force=force)

