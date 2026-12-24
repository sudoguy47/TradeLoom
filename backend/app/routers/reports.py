"""Reports: generate, list, download (PDF & JSON snapshot) with strict multi-tenant authorization."""
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import (
    get_current_user,
    get_user_org_membership,
    verify_audit_access,
)
from ..models import (
    Audit,
    GeneratedReport,
    Organization,
    User,
)
from ..services.audit_service import log_event
from ..services.reports import persist_report

router = APIRouter(prefix="/api/v1", tags=["reports"])


def _serialize(r: GeneratedReport) -> dict:
    return {
        "id": r.id,
        "audit_id": r.audit_id,
        "report_type": r.report_type,
        "format": r.format,
        "version": r.version,
        "created_by": r.created_by,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


class GenerateRequest(BaseModel):
    report_type: str = "full_discrepancy"  # executive_summary|full_discrepancy|comparison|rule_evaluation|review_history


@router.post("/audits/{audit_id}/reports", status_code=status.HTTP_201_CREATED)
def generate_report(
    audit_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    audit, membership = verify_audit_access(db, user, audit_id, min_role="auditor")
    org = db.get(Organization, audit.organization_id)
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")

    if audit.status in ("draft", "uploading", "processing", "auditing"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Audit is not finished processing yet.")

    rec = persist_report(db, audit, org, user, payload.report_type)
    log_event(db, org.id, audit.id, "report_generated", f"Report v{rec.version} generated for audit {audit.reference}.", user)
    db.commit()
    return _serialize(rec)


@router.get("/audits/{audit_id}/reports")
def list_reports(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    reports = (
        db.query(GeneratedReport)
        .filter(GeneratedReport.audit_id == audit.id)
        .order_by(GeneratedReport.created_at.desc())
        .all()
    )
    return {"items": [_serialize(r) for r in reports]}


@router.get("/reports")
def list_all_reports(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id
    # Single id+reference scan reused for both the IN filter and the lookup map.
    audit_rows = db.query(Audit.id, Audit.reference).filter(Audit.organization_id == org_id).all()
    if not audit_rows:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}
    audit_ids = [r.id for r in audit_rows]
    q = db.query(GeneratedReport).filter(GeneratedReport.audit_id.in_(audit_ids))
    total = q.count()
    reports = q.order_by(GeneratedReport.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    audit_map = {r.id: r.reference for r in audit_rows}
    items = []
    for r in reports:
        items.append({**_serialize(r), "audit_reference": audit_map.get(r.audit_id, "")})
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/reports/{report_id}/download")
def download_report(
    report_id: str,
    format: Optional[str] = Query(default="pdf", pattern="^(pdf|json)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.get(GeneratedReport, report_id)
    if not rec:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    audit, membership = verify_audit_access(db, user, rec.audit_id, min_role="viewer")
    path = Path(rec.path)
    if format == "json":
        path = path.with_suffix(".json")
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report file is missing.")
    filename = f"TradeLoom_{audit.reference}_report_v{rec.version}.{format}"
    media = "application/pdf" if format == "pdf" else "application/json"
    return FileResponse(path, media_type=media, filename=filename)
