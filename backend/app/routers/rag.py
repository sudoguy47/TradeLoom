"""Compliance RAG API Router (Track P2-A Upgraded).

Exposes metadata-filtered & edition-isolated Hybrid Search, Agentic Multi-Step Retrieval,
Regulatory Source Inventory, Authorized Corpus Ingestion, and Citation Grounding Verification.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership
from ..models import User
from ..services.rag import get_rag_service

router = APIRouter(prefix="/api/v1/compliance/rag", tags=["compliance-rag"])


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500, description="Legal or trade compliance search query")
    top_k: int = Field(default=5, ge=1, le=20)
    alpha: float = Field(default=0.5, ge=0.0, le=1.0, description="1.0 = Pure vector, 0.0 = Pure keyword")
    regulation: Optional[str] = None
    edition_version: Optional[str] = None
    source_type: Optional[str] = None
    jurisdiction: Optional[str] = None
    rerank: bool = True


class ExplainDiscrepancyRequest(BaseModel):
    discrepancy_title: str = Field(..., min_length=2, max_length=255)
    category: str = Field(..., min_length=2, max_length=64)
    evidence: Optional[str] = Field(default="", max_length=2000)


class RegulatoryChunkInput(BaseModel):
    source_id: Optional[str] = None
    source_title: Optional[str] = None
    source_type: str = "internal_policy"
    regulation: str = Field(..., min_length=2, max_length=80)
    article_or_paragraph: str = Field(..., min_length=1, max_length=120)
    edition_version: str = Field(default="1.0", max_length=60)
    publication_date: str = ""
    effective_date: str = ""
    jurisdiction: str = "Organization Policy"
    page_reference: str = ""
    source_reference: str = ""
    category: str = "policy"
    title: str = Field(..., min_length=2, max_length=300)
    content: str = Field(..., min_length=10)


class IngestRegulatoryRequest(BaseModel):
    items: List[RegulatoryChunkInput] = Field(..., min_length=1, max_length=100)


class VerifyCitationRequest(BaseModel):
    regulation: str
    article: str
    edition_version: Optional[str] = None
    excerpt: str = ""


def _resolve_optional_org_id(
    user: User, db: Session, x_organization_id: Optional[str] = None, min_rank: int = 1
) -> Optional[str]:
    try:
        m = get_user_org_membership(user, db, x_organization_id)
        if ROLE_RANK.get(m.role, 0) < min_rank:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organization permissions.")
        return m.organization_id
    except HTTPException as exc:
        if exc.status_code == 403 and min_rank > 1:
            raise
        return None


@router.post("/search")
def search_regulatory_knowledge(
    payload: RagSearchRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Execute metadata-aware, edition-isolated hybrid search + reranking."""
    org_id = _resolve_optional_org_id(user, db, x_organization_id)
    service = get_rag_service()
    hits = service.hybrid_search(
        payload.query,
        top_k=payload.top_k,
        alpha=payload.alpha,
        db=db,
        organization_id=org_id,
        regulation=payload.regulation,
        edition_version=payload.edition_version,
        source_type=payload.source_type,
        jurisdiction=payload.jurisdiction,
        rerank=payload.rerank,
    )
    return {
        "query": payload.query,
        "retrieval_technique": "hybrid_keyword_vector",
        "reranked": payload.rerank,
        "edition_filter": payload.edition_version,
        "total_hits": len(hits),
        "results": hits,
    }


@router.post("/explain-discrepancy")
def explain_discrepancy(
    payload: ExplainDiscrepancyRequest,
    user: User = Depends(get_current_user),
):
    """Execute Agentic Multi-Step Retrieval across UCP 600 and ISBP 821 to explain a trade audit finding."""
    service = get_rag_service()
    explanation = service.multi_step_retrieval(
        discrepancy_title=payload.discrepancy_title,
        category=payload.category,
        evidence=payload.evidence or "",
    )
    return {
        "status": "success",
        "retrieval_architecture": "agentic_multistep_rag",
        "data": explanation,
    }


@router.post("/ingest")
def ingest_regulatory_sources(
    payload: IngestRegulatoryRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ingest tenant-approved internal policies or licensed regulatory supplements with full metadata."""
    m = get_user_org_membership(user, db, x_organization_id)
    if ROLE_RANK.get(m.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required to ingest regulatory policies.")
    service = get_rag_service()
    res = service.ingest_custom_chunks(
        db,
        [item.model_dump() for item in payload.items],
        organization_id=m.organization_id,
    )
    return {"organization_id": m.organization_id, **res}


@router.post("/verify-citation")
def verify_regulatory_citation(
    payload: VerifyCitationRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Validate a regulatory citation against explicit edition/tenant sources."""
    org_id = _resolve_optional_org_id(user, db, x_organization_id)
    service = get_rag_service()
    return service.verify_citation(
        payload.regulation,
        payload.article,
        edition_version=payload.edition_version,
        excerpt=payload.excerpt,
        db=db,
        organization_id=org_id,
    )


@router.get("/sources")
def list_regulatory_sources(
    regulation: Optional[str] = Query(default=None),
    edition_version: Optional[str] = Query(default=None),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List distinct indexed regulatory editions and tenant internal policy sources."""
    org_id = _resolve_optional_org_id(user, db, x_organization_id)
    service = get_rag_service()
    pool = service._effective_pool(
        db=db,
        organization_id=org_id,
        regulation=regulation,
        edition_version=edition_version,
    )
    grouped = {}
    for c in pool:
        key = (c.source_id or c.regulation, c.edition_version)
        if key not in grouped:
            grouped[key] = {
                "source_id": c.source_id,
                "source_title": c.source_title,
                "source_type": c.source_type,
                "regulation": c.regulation,
                "edition_version": c.edition_version,
                "jurisdiction": c.jurisdiction,
                "organization_scoped": bool(c.organization_id),
                "chunk_count": 0,
            }
        grouped[key]["chunk_count"] += 1
    return {"total_sources": len(grouped), "items": list(grouped.values())}


@router.get("/corpus-stats")
def get_corpus_statistics(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return RAG index statistics, semantic chunk count, and supported regulatory bodies."""
    org_id = _resolve_optional_org_id(user, db, x_organization_id)
    service = get_rag_service()
    chunks = service._effective_pool(db=db, organization_id=org_id)
    regulations = {c.regulation for c in chunks}
    editions = sorted({f"{c.regulation}:{c.edition_version}" for c in chunks})
    categories = {c.category for c in chunks}
    return {
        "status": "active",
        "total_semantic_chunks": len(chunks),
        "vocabulary_size": len(service.vocab),
        "supported_regulations": sorted(regulations),
        "editions": editions,
        "covered_categories": sorted(categories),
        "chunking_strategy": "variable_semantic_chunking_with_contextual_headers",
        "retrieval_methods": ["hybrid_bm25_vector", "agentic_multistep_retrieval", "contextual_rag", "edition_filtered_rerank"],
    }
