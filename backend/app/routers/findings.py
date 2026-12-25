"""Findings: list, detail, status transitions, comments; correction drafts with strict multi-tenant authorization."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import (
    get_current_user,
    verify_audit_access,
    verify_finding_access,
)
from ..models import (
    CorrectionDraft,
    Finding,
    FindingComment,
    FindingInvestigation,
    User,
    VerifierExecution,
)
from ..services.audit_service import log_event
from ..services.discrepancy_ai import (
    InvestigationRequest,
    InvestigationResponse,
    investigate_finding_async,
    serialize_investigation,
)
from ..services.notifications import EVENT_CORRECTION_APPROVED, dispatch_notification_event
from ..services.verification_pipeline import IndependentVerificationResult, run_independent_verification

router = APIRouter(prefix="/api/v1", tags=["findings"])

VALID_FINDING_STATUSES = {"open", "under_review", "confirmed", "false_positive", "resolved", "waived", "closed"}
SEVERITIES = {"critical", "high", "medium", "low", "informational"}
CORRECTION_TYPES = {"text", "numeric", "date", "missing_information", "document_reissuance", "clarification_request", "manual_review"}
VALID_COMMENT_TYPES = {"general", "review", "dispute", "resolution", "evidence"}


def _serialize_finding(f: Finding) -> dict:
    return {
        "id": f.id,
        "audit_id": f.audit_id,
        "category": f.category,
        "title": f.title,
        "description": f.description,
        "severity": f.severity,
        "status": f.status,
        "rule_reference": f.rule_reference,
        "related_documents": f.related_documents,
        "related_fields": f.related_fields,
        "expected_value": f.expected_value,
        "actual_value": f.actual_value,
        "difference": f.difference,
        "evidence": f.evidence,
        "suggested_action": f.suggested_action,
        "reviewer_notes": f.reviewer_notes,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


def _serialize_correction(c: CorrectionDraft) -> dict:
    return {
        "id": c.id,
        "audit_id": c.audit_id,
        "finding_id": c.finding_id,
        "document_type": c.document_type or "",
        "target_field": c.target_field or "",
        "proposed_value": c.proposed_value,
        "original_value": c.original_value,
        "explanation": c.explanation,
        "correction_type": c.correction_type,
        "status": c.status,
        "created_by": c.created_by,
        "approved_by": c.approved_by,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _serialize_comment(c: FindingComment) -> dict:
    return {
        "id": c.id,
        "user_id": c.user_id,
        "author_name": c.author_name,
        "body": c.body,
        "comment_type": getattr(c, "comment_type", "general") or "general",
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("/audits/{audit_id}/findings")
def list_findings(
    audit_id: str,
    severity: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    q = db.query(Finding).filter(Finding.audit_id == audit.id)
    if severity:
        q = q.filter(Finding.severity == severity)
    if status_filter:
        q = q.filter(Finding.status == status_filter)
    if category:
        q = q.filter(Finding.category == category)
    findings = q.order_by(Finding.created_at.asc()).all()
    return {"items": [_serialize_finding(f) for f in findings], "total": len(findings)}


@router.get("/findings/{finding_id}")
def get_finding(finding_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    comments = (
        db.query(FindingComment)
        .filter(FindingComment.finding_id == finding.id)
        .order_by(FindingComment.created_at.asc())
        .all()
    )
    corrections = (
        db.query(CorrectionDraft)
        .filter(CorrectionDraft.finding_id == finding.id)
        .order_by(CorrectionDraft.created_at.desc())
        .all()
    )
    return {
        **_serialize_finding(finding),
        "comments": [_serialize_comment(c) for c in comments],
        "corrections": [_serialize_correction(c) for c in corrections],
    }


class StatusUpdate(BaseModel):
    status: str
    reviewer_notes: Optional[str] = None


@router.patch("/findings/{finding_id}/status")
def update_finding_status(
    finding_id: str,
    payload: StatusUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding, audit, membership = verify_finding_access(db, user, finding_id, min_role="auditor")
    org_id = audit.organization_id
    if payload.status not in VALID_FINDING_STATUSES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid finding status.")

    old_status = finding.status
    finding.status = payload.status
    if payload.reviewer_notes is not None:
        finding.reviewer_notes = payload.reviewer_notes

    log_event(
        db,
        org_id,
        audit.id,
        "finding_status_changed",
        f"Finding “{finding.title}” changed from {old_status} to {payload.status}.",
        user,
    )
    db.commit()
    return _serialize_finding(finding)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    comment_type: str = Field(default="general", max_length=40)


@router.post("/findings/{finding_id}/comments", status_code=status.HTTP_201_CREATED)
def add_comment(
    finding_id: str,
    payload: CommentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding, audit, membership = verify_finding_access(db, user, finding_id, min_role="viewer")
    comment_type = (payload.comment_type or "general").strip().lower()
    if comment_type not in VALID_COMMENT_TYPES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid comment type. Allowed: {', '.join(sorted(VALID_COMMENT_TYPES))}.",
        )
    comment = FindingComment(
        finding_id=finding.id,
        user_id=user.id,
        author_name=user.full_name or user.email,
        body=payload.body.strip(),
        comment_type=comment_type,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return _serialize_comment(comment)


class CorrectionCreate(BaseModel):
    document_type: str = Field(default="", max_length=60)
    target_field: str = Field(default="", max_length=120)
    proposed_value: str = Field(min_length=1, max_length=4000)
    original_value: str = Field(default="", max_length=4000)
    explanation: str = Field(default="", max_length=4000)
    correction_type: str = "text"


@router.post("/findings/{finding_id}/corrections", status_code=status.HTTP_201_CREATED)
def create_correction(
    finding_id: str,
    payload: CorrectionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding, audit, membership = verify_finding_access(db, user, finding_id, min_role="auditor")
    if payload.correction_type not in CORRECTION_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid correction type.")
    target_field = payload.target_field.strip() or (
        finding.related_fields[0] if isinstance(finding.related_fields, list) and finding.related_fields else ""
    )
    correction = CorrectionDraft(
        audit_id=audit.id,
        finding_id=finding.id,
        document_type=payload.document_type.strip(),
        target_field=target_field,
        proposed_value=payload.proposed_value.strip(),
        original_value=payload.original_value or finding.actual_value or "",
        explanation=payload.explanation.strip(),
        correction_type=payload.correction_type,
        created_by=user.id,
    )
    db.add(correction)
    db.commit()
    db.refresh(correction)
    return _serialize_correction(correction)


@router.get("/findings/{finding_id}/corrections")
def list_corrections(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    corrections = (
        db.query(CorrectionDraft)
        .filter(CorrectionDraft.finding_id == finding.id)
        .order_by(CorrectionDraft.created_at.desc())
        .all()
    )
    return [_serialize_correction(c) for c in corrections]


class CorrectionDecision(BaseModel):
    action: str


@router.post("/corrections/{correction_id}/approve")
def decide_correction(
    correction_id: str,
    payload: CorrectionDecision,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    correction = db.get(CorrectionDraft, correction_id)
    if not correction:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Correction not found.")
    audit, membership = verify_audit_access(db, user, correction.audit_id, min_role="commercial_manager")
    target_label = correction.target_field or correction.document_type or "finding field"
    action = (payload.action or "").strip().lower()
    if action == "approve":
        if correction.status != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot approve correction in '{correction.status}' status.")
        correction.status = "approved"
        correction.approved_by = user.id
        log_event(
            db,
            audit.organization_id,
            audit.id,
            "correction_approved",
            f"Correction approved for {target_label}: “{correction.proposed_value}”.",
            user,
        )
    elif action == "apply":
        if correction.status not in ("draft", "approved"):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot apply correction in '{correction.status}' status.")
        correction.status = "applied"
        correction.approved_by = correction.approved_by or user.id
        log_event(
            db,
            audit.organization_id,
            audit.id,
            "correction_applied",
            f"Correction approved and applied to {target_label}: “{correction.proposed_value}”.",
            user,
        )
    elif action == "reject":
        if correction.status != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot reject correction in '{correction.status}' status.")
        correction.status = "rejected"
        correction.approved_by = user.id
        log_event(
            db,
            audit.organization_id,
            audit.id,
            "correction_rejected",
            f"Correction rejected for {target_label}.",
            user,
        )
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Action must be approve, reject, or apply.")
    db.commit()
    db.refresh(correction)
    if action in ("approve", "apply"):
        try:
            dispatch_notification_event(db, audit.organization_id, EVENT_CORRECTION_APPROVED, audit=audit)
        except Exception:  # noqa: BLE001  # nosec B110
            pass
    return _serialize_correction(correction)


@router.post("/corrections/{correction_id}/apply")
def apply_correction(
    correction_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    correction = db.get(CorrectionDraft, correction_id)
    if not correction:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Correction not found.")
    audit, membership = verify_audit_access(db, user, correction.audit_id, min_role="commercial_manager")
    if correction.status != "approved":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Correction must be approved before applying (current status: {correction.status}).",
        )
    target_label = correction.target_field or correction.document_type or "finding field"
    correction.status = "applied"
    log_event(
        db,
        audit.organization_id,
        audit.id,
        "correction_applied",
        f"Correction applied to {target_label}: “{correction.proposed_value}”.",
        user,
    )
    db.commit()
    db.refresh(correction)
    return _serialize_correction(correction)


@router.post("/findings/{finding_id}/investigate", response_model=InvestigationResponse)
async def trigger_finding_investigation(
    finding_id: str,
    payload: Optional[InvestigationRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Trigger Pydantic AI discrepancy investigation for an audit finding.

    Requires auditor, commercial manager, or owner role in the organization.
    Enforces deterministic compliance authority — AI diagnostic analysis does not alter finding verdicts.
    """
    force = payload.force if payload else False
    inv = await investigate_finding_async(db, finding_id, user, force=force)
    return serialize_investigation(inv)


@router.get("/findings/{finding_id}/investigation", response_model=InvestigationResponse)
def get_latest_finding_investigation(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve the latest completed or conclusive Pydantic AI investigation for a finding.

    Requires viewer or higher role in the organization.
    """
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    inv = (
        db.query(FindingInvestigation)
        .filter(FindingInvestigation.finding_id == finding.id)
        .order_by(FindingInvestigation.created_at.desc())
        .first()
    )
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No AI investigation has been conducted for this finding yet.",
        )
    return serialize_investigation(inv)


@router.get("/findings/{finding_id}/investigations")
def list_finding_investigations(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve full historical audit trail of Pydantic AI investigations for a finding."""
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    invs = (
        db.query(FindingInvestigation)
        .filter(FindingInvestigation.finding_id == finding.id)
        .order_by(FindingInvestigation.created_at.desc())
        .all()
    )
    return {
        "finding_id": finding.id,
        "total": len(invs),
        "items": [serialize_investigation(i) for i in invs],
    }


@router.post("/findings/{finding_id}/verify-independent", response_model=IndependentVerificationResult)
def verify_finding_independently(
    finding_id: str,
    use_critic_llm: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run the 5-layer Independent Verification Pipeline (Evidence, Regulatory, Critic, Aggregator)."""
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="auditor")
    return run_independent_verification(
        db,
        finding,
        audit.organization_id,
        use_critic_llm=use_critic_llm,
    )


@router.get("/findings/{finding_id}/verifier-executions")
def list_verifier_executions(
    finding_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve persisted VerifierExecution audit trail for a finding."""
    finding, _, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    rows = (
        db.query(VerifierExecution)
        .filter(VerifierExecution.finding_id == finding.id)
        .order_by(VerifierExecution.created_at.desc())
        .all()
    )
    return {
        "finding_id": finding.id,
        "total": len(rows),
        "items": [
            {
                "id": r.id,
                "investigation_id": r.investigation_id,
                "verifier_role": r.verifier_role,
                "provider": r.provider,
                "model_name": r.model_name,
                "prompt_version": r.prompt_version,
                "status": r.status,
                "evidence_references": r.evidence_references or [],
                "result_payload": r.result_payload or {},
                "latency_ms": r.latency_ms,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


