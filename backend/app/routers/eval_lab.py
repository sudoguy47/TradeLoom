"""API routes for Track P2-C Evaluation Lab, Multi-Model Benchmarking, Feedback & SFT Curation."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership
from ..models import (
    EvalCase,
    EvalDataset,
    EvalRun,
    ReviewerFeedback,
    SFTCuratedDataset,
    User,
)
from ..services.eval_lab import (
    curate_sft_dataset,
    execute_evaluation_run,
    seed_default_eval_dataset,
)

router = APIRouter(prefix="/api/v1/eval-lab", tags=["eval-lab"])


def _org_member(user: User, db: Session, org_id: Optional[str], min_rank: int = 1):
    m = get_user_org_membership(user, db, org_id)
    if ROLE_RANK.get(m.role, 0) < min_rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organization permissions for Evaluation Lab.")
    return m


class CreateCaseItem(BaseModel):
    case_key: str = Field(..., min_length=1, max_length=120)
    task_type: str = "investigation"
    input_payload: Dict[str, Any] = Field(default_factory=dict)
    expected_output: Dict[str, Any] = Field(default_factory=dict)
    is_adversarial: bool = False


class CreateDatasetRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str = ""
    dataset_type: str = "synthetic"
    task_type: str = "investigation"
    cases: List[CreateCaseItem] = Field(default_factory=list)


class RunEvalRequest(BaseModel):
    dataset_id: str
    provider: str = "deterministic-eval"
    model_name: str = "grounding-baseline-v1"
    prompt_version: str = "v1"
    use_model_gateway: bool = False


class SubmitFeedbackRequest(BaseModel):
    audit_id: Optional[str] = None
    finding_id: Optional[str] = None
    investigation_id: Optional[str] = None
    correction_id: Optional[str] = None
    feedback_type: str
    notes: str = ""


class ValidateFeedbackRequest(BaseModel):
    decision: str = "validated"  # validated | rejected


class CurateSFTRequest(BaseModel):
    name: str = Field(default="TradeLoom Verified Compliance SFT Split", min_length=2, max_length=160)


def _serialize_dataset(d: EvalDataset, case_count: int) -> dict:
    return {
        "id": d.id,
        "organization_id": d.organization_id,
        "name": d.name,
        "description": d.description,
        "dataset_type": d.dataset_type,
        "task_type": d.task_type,
        "case_count": case_count,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def _serialize_run(r: EvalRun) -> dict:
    return {
        "id": r.id,
        "dataset_id": r.dataset_id,
        "provider": r.provider,
        "model_name": r.model_name,
        "prompt_version": r.prompt_version,
        "task_type": r.task_type,
        "status": r.status,
        "metrics": r.metrics_json or {},
        "case_results": r.case_results_json or [],
        "avg_latency_ms": r.avg_latency_ms,
        "total_tokens": r.total_tokens,
        "estimated_cost_usd": r.estimated_cost_usd,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/datasets")
def list_datasets(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=1)
    rows = db.query(EvalDataset).filter(EvalDataset.organization_id == m.organization_id).order_by(EvalDataset.created_at.desc()).all()
    # One GROUP BY for all case counts instead of a COUNT query per dataset (N+1).
    counts = {
        dataset_id: cnt
        for dataset_id, cnt in db.query(EvalCase.dataset_id, func.count(EvalCase.id))
        .filter(EvalCase.dataset_id.in_([ds.id for ds in rows]))
        .group_by(EvalCase.dataset_id)
        .all()
    } if rows else {}
    items = [_serialize_dataset(ds, counts.get(ds.id, 0)) for ds in rows]
    return {"items": items}


@router.post("/datasets", status_code=status.HTTP_201_CREATED)
def create_dataset(
    payload: CreateDatasetRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=2)
    ds = EvalDataset(
        organization_id=m.organization_id,
        name=payload.name,
        description=payload.description,
        dataset_type=payload.dataset_type,
        task_type=payload.task_type,
        created_by=user.id,
    )
    db.add(ds)
    db.flush()
    for c in payload.cases:
        db.add(
            EvalCase(
                dataset_id=ds.id,
                organization_id=m.organization_id,
                case_key=c.case_key,
                task_type=c.task_type,
                input_payload=c.input_payload,
                expected_output=c.expected_output,
                is_adversarial=c.is_adversarial,
                anonymized=True,
            )
        )
    db.commit()
    db.refresh(ds)
    return _serialize_dataset(ds, len(payload.cases))


@router.post("/datasets/seed")
def seed_benchmark_dataset(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=2)
    ds = seed_default_eval_dataset(db, m.organization_id, user)
    cnt = db.query(EvalCase).filter(EvalCase.dataset_id == ds.id).count()
    return _serialize_dataset(ds, cnt)


@router.get("/runs")
def list_eval_runs(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=1)
    rows = db.query(EvalRun).filter(EvalRun.organization_id == m.organization_id).order_by(EvalRun.created_at.desc()).all()
    return {"items": [_serialize_run(r) for r in rows]}


@router.post("/runs")
def run_benchmark(
    payload: RunEvalRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=2)
    ds = (
        db.query(EvalDataset)
        .filter(EvalDataset.id == payload.dataset_id, EvalDataset.organization_id == m.organization_id)
        .first()
    )
    if not ds:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation dataset not found.")
    run = execute_evaluation_run(
        db,
        m.organization_id,
        ds,
        user,
        provider=payload.provider,
        model_name=payload.model_name,
        prompt_version=payload.prompt_version,
        use_model_gateway=payload.use_model_gateway,
    )
    return _serialize_run(run)


@router.get("/feedback")
def list_feedback(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=1)
    rows = (
        db.query(ReviewerFeedback)
        .filter(ReviewerFeedback.organization_id == m.organization_id)
        .order_by(ReviewerFeedback.created_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": f.id,
                "audit_id": f.audit_id,
                "finding_id": f.finding_id,
                "feedback_type": f.feedback_type,
                "notes": f.notes,
                "validation_status": f.validation_status,
                "submitted_by": f.submitted_by,
                "validated_by": f.validated_by,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in rows
        ]
    }


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: SubmitFeedbackRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=2)
    allowed_types = {
        "investigation_accepted",
        "investigation_rejected",
        "evidence_incorrect",
        "regulatory_ref_incorrect",
        "correction_accepted",
        "correction_rejected",
    }
    if payload.feedback_type not in allowed_types:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported feedback_type.")
    fb = ReviewerFeedback(
        organization_id=m.organization_id,
        audit_id=payload.audit_id,
        finding_id=payload.finding_id,
        investigation_id=payload.investigation_id,
        correction_id=payload.correction_id,
        feedback_type=payload.feedback_type,
        notes=payload.notes,
        validation_status="pending_validation",
        submitted_by=user.id,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return {
        "id": fb.id,
        "feedback_type": fb.feedback_type,
        "validation_status": fb.validation_status,
    }


@router.post("/feedback/{feedback_id}/validate")
def validate_feedback(
    feedback_id: str,
    payload: ValidateFeedbackRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=3)
    fb = (
        db.query(ReviewerFeedback)
        .filter(ReviewerFeedback.id == feedback_id, ReviewerFeedback.organization_id == m.organization_id)
        .first()
    )
    if not fb:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Feedback record not found.")
    if payload.decision not in ("validated", "rejected"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Decision must be validated or rejected.")
    fb.validation_status = payload.decision
    fb.validated_by = user.id
    fb.validated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": fb.id, "validation_status": fb.validation_status}


@router.get("/sft-datasets")
def list_sft_curations(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=1)
    rows = (
        db.query(SFTCuratedDataset)
        .filter(SFTCuratedDataset.organization_id == m.organization_id)
        .order_by(SFTCuratedDataset.created_at.desc())
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "name": r.name,
                "total_samples": r.total_samples,
                "train_count": r.train_count,
                "val_count": r.val_count,
                "test_count": r.test_count,
                "duplicates_removed": r.duplicates_removed,
                "pii_redacted_count": r.pii_redacted_count,
                "manifest": r.manifest_json or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/sft-datasets/curate")
def curate_sft_split(
    payload: CurateSFTRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org_member(user, db, x_organization_id, min_rank=4)
    rec = curate_sft_dataset(db, m.organization_id, user, payload.name)
    return {
        "id": rec.id,
        "name": rec.name,
        "total_samples": rec.total_samples,
        "train_count": rec.train_count,
        "val_count": rec.val_count,
        "test_count": rec.test_count,
        "duplicates_removed": rec.duplicates_removed,
        "pii_redacted_count": rec.pii_redacted_count,
        "manifest": rec.manifest_json or {},
    }
