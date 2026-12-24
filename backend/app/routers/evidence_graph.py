"""API routes for Track P1-D Evidence Traceability Graph."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, verify_audit_access, verify_finding_access
from ..models import User
from ..services.evidence_graph import EvidenceTraceabilityGraph, build_audit_traceability_graph

router = APIRouter(prefix="/api/v1", tags=["evidence-graph"])


@router.get("/audits/{audit_id}/evidence-graph", response_model=EvidenceTraceabilityGraph)
def get_audit_evidence_graph(
    audit_id: str,
    finding_id: Optional[str] = Query(default=None),
    node_types: Optional[str] = Query(default=None, description="Comma-separated GraphNodeType filter"),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    # Read-only by default: a plain GET must not DELETE + reinsert every edge
    # row (write amplification on each graph view). Use POST .../rebuild to persist.
    persist: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return tenant-scoped Evidence Traceability Graph for an audit (paginated by findings)."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    type_list = [t.strip() for t in node_types.split(",") if t.strip()] if node_types else None
    try:
        return build_audit_traceability_graph(
            db,
            audit.organization_id,
            audit.id,
            finding_id=finding_id,
            node_types=type_list,
            limit=limit,
            offset=offset,
            persist=persist,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/audits/{audit_id}/evidence-graph/rebuild", response_model=EvidenceTraceabilityGraph)
def rebuild_audit_evidence_graph(
    audit_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Materialize and persist relational EvidenceGraphEdge projections for an audit."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")
    return build_audit_traceability_graph(
        db,
        audit.organization_id,
        audit.id,
        limit=200,
        offset=0,
        persist=True,
    )


@router.get("/findings/{finding_id}/evidence-graph", response_model=EvidenceTraceabilityGraph)
def get_finding_evidence_graph(
    finding_id: str,
    node_types: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the finding-centered evidence traceability subgraph and unresolved reference check."""
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="viewer")
    type_list = [t.strip() for t in node_types.split(",") if t.strip()] if node_types else None
    return build_audit_traceability_graph(
        db,
        audit.organization_id,
        audit.id,
        finding_id=finding.id,
        node_types=type_list,
        limit=1,
        offset=0,
        persist=False,
    )
