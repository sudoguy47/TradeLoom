"""Audit CRUD, run pipeline, status and results with strict multi-tenant authorization."""
import csv
import io
import logging
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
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
    ApprovalRecord,
    Audit,
    AuditEvent,
    AuditReplayRun,
    ComparisonResult,
    CorrectionDraft,
    Document,
    EvidenceGraphEdge,
    ExtractedField,
    ExtractionRun,
    Finding,
    FindingComment,
    FindingInvestigation,
    GeneratedReport,
    LetterOfCredit,
    LLMUsageLog,
    MCPOperationRecord,
    NotificationLog,
    Organization,
    ReviewerFeedback,
    RuleEvaluation,
    User,
    VerifierExecution,
    WorkflowExecution,
)
from ..services.audit_service import log_event, run_audit_pipeline
from ..services.discrepancy_ai import (
    BatchInvestigationResponse,
    InvestigationRequest,
    investigate_audit_discrepancies_async,
)
from ..services.normalization import (
    normalize_currency,
    normalize_date,
    normalize_goods_pair,
    normalize_lc_reference,
    normalize_name,
    normalize_port,
    parse_amount,
    parse_quantity,
    similarity,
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

    # Deterministic Compliance & Presentation Health Scoring (PRD §10 / UCP 600)
    comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()
    comp_counts = {
        r: sum(1 for c in comparisons if c.result == r)
        for r in ("pass", "potential_discrepancy", "review_required", "insufficient_evidence", "not_applicable")
    }
    evaluated_rules = comp_counts["pass"] + comp_counts["potential_discrepancy"] + comp_counts["review_required"]
    pass_rate = round((comp_counts["pass"] / evaluated_rules) * 100, 1) if evaluated_rules > 0 else None

    active_statuses = ("open", "under_review", "confirmed")
    # Missing-field / pure insufficient-evidence items are tracked as evidence gaps, not compliance violations.
    violation_findings = [
        f for f in findings
        if f.status in active_statuses
        and f.category != "required_field"
        and not (f.severity == "low" and "insufficient" in (f.difference or "").lower())
    ]
    evidence_gaps = sum(
        1 for f in findings
        if f.status in active_statuses and f.category == "required_field"
    ) + comp_counts["insufficient_evidence"]

    open_critical = sum(1 for f in violation_findings if f.severity == "critical")
    open_high = sum(1 for f in violation_findings if f.severity == "high")
    open_medium = sum(1 for f in violation_findings if f.severity == "medium")
    open_low = sum(1 for f in violation_findings if f.severity == "low")
    unconfirmed_docs = sum(1 for d in documents if d.classification_status == "needs_review")

    penalty = (open_critical * 25) + (open_high * 15) + (open_medium * 5) + (open_low * 2) + (unconfirmed_docs * 10)
    # Incorporate comparison-engine discrepancies when findings rows are absent.
    unaddressed_rule_discrepancies = comp_counts["potential_discrepancy"] if not findings else 0
    if unaddressed_rule_discrepancies > 0:
        penalty = max(penalty, unaddressed_rule_discrepancies * 15)

    health_score = max(0, 100 - penalty)
    if comparisons and comp_counts["pass"] == 0:
        # Never grade a presentation with zero passing rule checks as Clean Presentation (A).
        health_score = min(health_score, 65)
        compliance_grade, compliance_label = "C", "Pending Verification"
    elif health_score >= 90 and open_critical == 0 and open_high == 0 and unaddressed_rule_discrepancies == 0:
        compliance_grade, compliance_label = "A", "Clean Presentation"
    elif health_score >= 70 and open_critical == 0:
        compliance_grade, compliance_label = "B", "Review Required"
    elif health_score >= 50:
        compliance_grade, compliance_label = "C", "Discrepancy Risk"
    else:
        compliance_grade, compliance_label = "D", "Critical Non-Compliance"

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
            "by_severity": severity_counts,
            "by_status": status_counts,
            "health_score": health_score,
            "compliance_grade": compliance_grade,
            "compliance_label": compliance_label,
            "open_critical": open_critical,
            "open_high": open_high,
            "unconfirmed_docs": unconfirmed_docs,
            "evidence_gaps": evidence_gaps,
            "rules_summary": {
                **comp_counts,
                "evaluated_rules": evaluated_rules,
                "pass_rate": pass_rate,
            },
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
        db.query(FindingInvestigation).filter(FindingInvestigation.finding_id.in_(finding_ids)).delete(synchronize_session=False)
    for model in (
        Document,
        ExtractionRun,
        ComparisonResult,
        EvidenceGraphEdge,
        FindingInvestigation,
        LLMUsageLog,
        VerifierExecution,
        NotificationLog,
        ApprovalRecord,
        AuditReplayRun,
        ReviewerFeedback,
        MCPOperationRecord,
        WorkflowExecution,
        Finding,
        CorrectionDraft,
        GeneratedReport,
        LetterOfCredit,
        RuleEvaluation,
    ):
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
        except Exception:  # noqa: BLE001  # nosec B110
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


MATRIX_TYPE_ORDER = [
    "lc",
    "commercial_invoice",
    "packing_list",
    "bill_of_lading",
    "certificate_of_origin",
    "insurance_certificate",
    "inspection_certificate",
    "other",
]
MATRIX_TYPE_LABEL = {
    "lc": "LC",
    "commercial_invoice": "Invoice",
    "packing_list": "Packing List",
    "bill_of_lading": "B/L",
    "certificate_of_origin": "COO",
    "insurance_certificate": "Insurance",
    "inspection_certificate": "Inspection",
    "other": "Other",
}
MATRIX_FIELD_PRIORITY = [
    "currency",
    "total_amount",
    "quantity",
    "unit",
    "unit_price",
    "goods_description",
    "lc_reference",
    "invoice_date",
    "issue_date",
    "expiry_date",
    "latest_shipment_date",
    "port_of_loading",
    "port_of_discharge",
    "beneficiary",
    "applicant",
    "exporter",
    "buyer",
    "issuing_bank",
    "advising_bank",
    "gross_weight",
    "net_weight",
    "measurement",
    "country_of_origin",
    "incoterms",
    "marks_and_numbers",
]

_MATRIX_FIELD_ALIASES = {
    "lc_number": "lc_reference",
    "amount": "total_amount",
    "total_quantity": "quantity",
    "quantity_inspected": "quantity",
    "goods_inspected": "goods_description",
    "incoterm": "incoterms",
}

# Document-specific identifiers, dates, and roles whose values naturally differ per document class.
_NON_COMPARABLE_MATRIX_FIELDS = {
    "invoice_number", "bl_number", "packing_list_number", "certificate_number", "policy_number",
    "po_reference", "invoice_reference", "issue_date", "invoice_date", "packing_list_date",
    "inspection_date", "effective_date", "expiry_date", "expiry_place", "latest_shipment_date",
    "issuing_bank", "advising_bank", "issuing_authority", "inspector_name", "inspection_agency",
    "insurance_company", "number_of_originals", "required_documents", "additional_conditions",
    "tolerance", "partial_shipments", "transhipment", "conformity_statement", "clean_on_board_status",
    "freight_terms", "claims_payable_location", "coverage_percentage", "coverage_type",
    "place_of_delivery", "place_of_receipt", "vessel", "voyage_number", "carrier",
}


def _norm_cmp(v: str) -> str:
    return " ".join((v or "").strip().lower().split())


def _matrix_cells_agree(field_name: str, cells: list[dict]) -> bool:
    """Compare filled cells for a canonical field using domain-appropriate normalization."""
    if len(cells) < 2:
        return True

    raws = [c.get("raw_value") or c.get("value") or "" for c in cells]
    vals = [c.get("normalized_value") or c.get("raw_value") or c.get("value") or "" for c in cells]

    if field_name in ("total_amount", "unit_price", "gross_weight", "net_weight", "total_cartons"):
        nums = [parse_amount(r) if parse_amount(r) is not None else parse_amount(v) for r, v in zip(raws, vals)]
        if all(n is not None for n in nums):
            base = nums[0]
            return all(abs(n - base) <= Decimal("0.005") for n in nums[1:])

    if field_name == "quantity":
        parsed = []
        for r, v in zip(raws, vals):
            q, u = parse_quantity(r)
            if q is None:
                q, u = parse_quantity(v)
            parsed.append((q, u))
        if all(q is not None for q, _ in parsed):
            q0, u0 = parsed[0]
            non_empty_units = {u for _, u in parsed if u}
            if len(non_empty_units) > 1:
                return False
            return all(q == q0 for q, _ in parsed[1:])

    if field_name == "currency":
        currs = {normalize_currency(v or r) for r, v in zip(raws, vals)}
        return len(currs) == 1

    if field_name in ("lc_reference", "po_reference"):
        refs = {normalize_lc_reference(r or v) for r, v in zip(raws, vals)}
        return len(refs) == 1

    if field_name in ("port_of_loading", "port_of_discharge"):
        ports = [normalize_port(r or v) for r, v in zip(raws, vals)]
        p0 = ports[0]
        return all(p == p0 or p in p0 or p0 in p or similarity(p, p0) >= 0.70 for p in ports[1:])

    if field_name == "goods_description":
        g0 = raws[0] or vals[0]
        return all(normalize_goods_pair(g0, r or v) >= 0.70 for r, v in zip(raws[1:], vals[1:]))

    if field_name in ("exporter", "beneficiary", "buyer", "applicant", "shipper", "consignee", "notify_party", "insured_party"):
        names = [normalize_name(r or v) for r, v in zip(raws, vals)]
        n0 = names[0]
        return all(bool(n and n0) and (n == n0 or n in n0 or n0 in n or similarity(n, n0) >= 0.85) for n in names[1:])

    if field_name in ("issue_date", "expiry_date", "latest_shipment_date", "invoice_date"):
        dates = [normalize_date(v) or normalize_date(r) or _norm_cmp(v) for r, v in zip(raws, vals)]
        return len(set(dates)) == 1

    norm_set = {_norm_cmp(v) for v in vals}
    return len(norm_set) == 1


@router.get("/audits/{audit_id}/comparison-matrix")
def get_comparison_matrix(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Consolidated cross-document field comparison matrix.

    Aggregates all extracted fields across latest document versions in a single query,
    normalizes domain equivalents, and separates corroborated matches from mismatches
    and single-document / document-specific entries.
    """
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    docs = (
        db.query(Document)
        .filter(Document.audit_id == audit.id)
        .order_by(Document.created_at)
        .all()
    )
    if not docs:
        return {
            "audit_id": audit.id,
            "columns": [],
            "rows": [],
            "counts": {"match": 0, "mismatch": 0, "partial": 0, "missing": 0},
            "total_fields": 0,
        }

    # Determine present columns in canonical order using latest document version per type
    doc_by_type: dict[str, Document] = {}
    for d in docs:
        if d.document_type not in doc_by_type or d.version >= doc_by_type[d.document_type].version:
            doc_by_type[d.document_type] = d

    present_types = set(doc_by_type.keys())
    ordered_types = [t for t in MATRIX_TYPE_ORDER if t in present_types]
    for t in sorted(present_types - set(MATRIX_TYPE_ORDER)):
        ordered_types.append(t)

    active_doc_ids = [doc_by_type[t].id for t in ordered_types]
    extracted = (
        db.query(ExtractedField)
        .filter(ExtractedField.document_id.in_(active_doc_ids))
        .all()
    )

    present_fields = {f.field for f in extracted}
    active_aliases = {
        alias: target
        for alias, target in _MATRIX_FIELD_ALIASES.items()
        if target in present_fields
    }

    fields_by_doc: dict[str, dict[str, ExtractedField]] = {}
    for f in extracted:
        canonical = active_aliases.get(f.field, f.field)
        doc_map = fields_by_doc.setdefault(f.document_id, {})
        # Preserve exact canonical field if present; otherwise map alias
        if canonical not in doc_map or f.field == canonical:
            doc_map[canonical] = f

    columns = [
        {
            "document_type": t,
            "label": MATRIX_TYPE_LABEL.get(t, t.replace("_", " ").title()),
            "document_id": doc_by_type[t].id,
            "original_filename": doc_by_type[t].original_filename,
            "classification_status": doc_by_type[t].classification_status,
            "status": doc_by_type[t].status,
        }
        for t in ordered_types
    ]

    all_field_names = sorted(
        list({fname for doc_map in fields_by_doc.values() for fname in doc_map.keys()}),
        key=lambda name: (
            MATRIX_FIELD_PRIORITY.index(name)
            if name in MATRIX_FIELD_PRIORITY
            else 999,
            name,
        ),
    )

    rows = []
    counts = {"match": 0, "mismatch": 0, "partial": 0, "missing": 0}

    for fname in all_field_names:
        cells = {}
        filled_cells: list[tuple[str, dict]] = []
        for col in columns:
            d_id = col["document_id"]
            dtype = col["document_type"]
            f = fields_by_doc.get(d_id, {}).get(fname)
            if f:
                val = f.normalized_value or f.raw_value or ""
                cell = {
                    "field_id": f.id,
                    "value": val,
                    "raw_value": f.raw_value,
                    "normalized_value": f.normalized_value,
                    "confidence": f.confidence,
                    "page": f.page,
                    "evidence_text": f.evidence_text,
                    "bounding_box": f.bounding_box,
                    "extraction_method": f.extraction_method,
                    "is_valid": f.is_valid,
                    "validation_status": f.validation_status,
                    "verification_status": f.verification_status,
                    "disagreement_notes": f.disagreement_notes,
                }
                cells[dtype] = cell
                if val.strip() or (f.raw_value or "").strip():
                    filled_cells.append((dtype, cell))
            else:
                cells[dtype] = None

        # On B/L, "TO ORDER OF ..." is negotiable bank consignment, not a commercial buyer mismatch.
        comparable_cells = [
            c for dtype, c in filled_cells
            if not (fname == "consignee" and dtype == "bill_of_lading" and "to order" in (c.get("raw_value") or c.get("value") or "").lower())
        ]

        if not filled_cells:
            state = "missing"
        elif fname in _NON_COMPARABLE_MATRIX_FIELDS or len(comparable_cells) < 2:
            state = "partial"
        elif _matrix_cells_agree(fname, comparable_cells):
            state = "match"
        else:
            state = "mismatch"

        counts[state] += 1
        rows.append({
            "field": fname,
            "field_label": fname.replace("_", " ").title(),
            "state": state,
            "cells": cells,
        })

    return {
        "audit_id": audit.id,
        "columns": columns,
        "rows": rows,
        "counts": counts,
        "total_fields": len(rows),
    }


@router.get("/audits/{audit_id}/findings/export")
def export_audit_findings(
    audit_id: str,
    format: Optional[str] = Query(default="csv", pattern="^(csv|json)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export findings register for an audit in CSV or JSON format.

    Enables external verification, trade counterparty communication,
    and banking discrepancy resolution tracking.
    """
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    findings = (
        db.query(Finding)
        .filter(Finding.audit_id == audit.id)
        .order_by(Finding.created_at.asc())
        .all()
    )

    if format == "json":
        return {
            "audit_reference": audit.reference,
            "total": len(findings),
            "findings": [
                {
                    "id": f.id,
                    "category": f.category,
                    "title": f.title,
                    "severity": f.severity,
                    "status": f.status,
                    "rule_reference": f.rule_reference,
                    "expected_value": f.expected_value,
                    "actual_value": f.actual_value,
                    "difference": f.difference,
                    "suggested_action": f.suggested_action,
                    "reviewer_notes": f.reviewer_notes or "",
                    "created_at": f.created_at.isoformat() if f.created_at else None,
                }
                for f in findings
            ],
        }

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Finding ID",
        "Audit Reference",
        "Severity",
        "Status",
        "Category",
        "Title",
        "Rule Reference",
        "Expected Value",
        "Actual Value",
        "Difference",
        "Suggested Action",
        "Reviewer Notes",
        "Created At",
    ])
    for f in findings:
        writer.writerow([
            f.id,
            audit.reference,
            f.severity,
            f.status,
            f.category,
            f.title,
            f.rule_reference,
            f.expected_value,
            f.actual_value,
            f.difference,
            f.suggested_action,
            f.reviewer_notes or "",
            f.created_at.isoformat() if f.created_at else "",
        ])

    output.seek(0)
    filename = f"TradeLoom_{audit.reference}_findings.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

