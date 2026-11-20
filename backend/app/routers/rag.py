"""Compliance RAG API Router.

Exposes Hybrid Search, Agentic Multi-Step Retrieval, and Regulatory Corpus Stats.
"""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..deps import get_current_user
from ..models import User
from ..services.rag import get_rag_service

router = APIRouter(prefix="/api/v1/compliance/rag", tags=["compliance-rag"])


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500, description="Legal or trade compliance search query")
    top_k: int = Field(default=5, ge=1, le=20)
    alpha: float = Field(default=0.5, ge=0.0, le=1.0, description="1.0 = Pure vector, 0.0 = Pure keyword")


class ExplainDiscrepancyRequest(BaseModel):
    discrepancy_title: str = Field(..., min_length=2, max_length=255)
    category: str = Field(..., min_length=2, max_length=64)
    evidence: Optional[str] = Field(default="", max_length=2000)


@router.post("/search")
def search_regulatory_knowledge(
    payload: RagSearchRequest,
    user: User = Depends(get_current_user),
):
    """Execute hybrid search (Keyword + Vector Cosine Similarity) over ICC UCP 600 and ISBP 821."""
    service = get_rag_service()
    hits = service.hybrid_search(payload.query, top_k=payload.top_k, alpha=payload.alpha)
    return {
        "query": payload.query,
        "retrieval_technique": "hybrid_keyword_vector",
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


@router.get("/corpus-stats")
def get_corpus_statistics(
    user: User = Depends(get_current_user),
):
    """Return RAG index statistics, semantic chunk count, and supported regulatory bodies."""
    service = get_rag_service()
    chunks = service.chunks
    regulations = {c.regulation for c in chunks}
    categories = {c.category for c in chunks}
    return {
        "status": "active",
        "total_semantic_chunks": len(chunks),
        "vocabulary_size": len(service.vocab),
        "supported_regulations": sorted(regulations),
        "covered_categories": sorted(categories),
        "chunking_strategy": "variable_semantic_chunking_with_contextual_headers",
        "retrieval_methods": ["hybrid_bm25_vector", "agentic_multistep_retrieval", "contextual_rag"],
    }
