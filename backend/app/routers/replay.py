"""API endpoints for Track P2-B Audit Replay & Configuration Comparison."""
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, verify_audit_access
from ..models import AuditReplayRun, User
from ..services.replay import execute_audit_replay

router = APIRouter(prefix="/api/v1", tags=["audit-replay"])


class AuditReplayRequest(BaseModel):
    replay_mode: str = Field(default="original_config")  # original_config | updated_ruleset | model_override
    ruleset_version: Optional[str] = None
    regulatory_edition: Optional[str] = None
    model_provider: Optional[str] = None
    model_name: Optional[str] = None
    prompt_version: str = "v1"
    document_versions: Optional[Dict[str, str]] = None


def _serialize_replay(r: AuditReplayRun) -> dict:
    return {
        "id": r.id,
        "audit_id": r.audit_id,
        "organization_id": r.organization_id,
        "replay_mode": r.replay_mode,
        "ruleset_version": r.ruleset_version,
        "regulatory_edition": r.regulatory_edition,
        "model_provider": r.model_provider,
        "model_name": r.model_name,
        "prompt_version": r.prompt_version,
        "document_version_snapshot": r.document_version_snapshot or {},
        "historical_summary": r.historical_summary or {},
        "replay_summary": r.replay_summary or {},
        "diff_summary": r.diff_summary or {},
        "status": r.status,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.post("/audits/{audit_id}/replay")
def trigger_audit_replay(
    audit_id: str,
    payload: Optional[AuditReplayRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Execute reproducible audit replay without mutating historical findings."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")
    req = payload or AuditReplayRequest()
    if req.replay_mode not in ("original_config", "updated_ruleset", "model_override"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid replay_mode.")
    run = execute_audit_replay(
        db,
        audit,
        user,
        replay_mode=req.replay_mode,
        ruleset_version=req.ruleset_version,
        regulatory_edition=req.regulatory_edition,
        model_provider=req.model_provider,
        model_name=req.model_name,
        prompt_version=req.prompt_version,
        document_versions=req.document_versions,
    )
    return _serialize_replay(run)


@router.get("/audits/{audit_id}/replays")
def list_audit_replays(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve historical AuditReplayRun records for an audit."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    rows = (
        db.query(AuditReplayRun)
        .filter(AuditReplayRun.audit_id == audit.id)
        .order_by(AuditReplayRun.created_at.desc())
        .all()
    )
    return {"audit_id": audit.id, "total": len(rows), "items": [_serialize_replay(r) for r in rows]}
