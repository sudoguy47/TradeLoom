"""Automated tests for TradeLoom Regulatory Compliance RAG Service:
- Variable / Semantic Chunking & contextual headers
- Lexical / BM25 keyword matching
- Dense Vector Cosine Similarity
- Hybrid Search (Keyword + Vector)
- Agentic Multi-Step Retrieval
- RAG API endpoints
"""
import pytest
from app.services.rag import (
    ComplianceRAGService,
    RegulatoryChunk,
    chunk_regulatory_corpus,
    get_rag_service,
)


def test_semantic_chunking_and_contextual_headers():
    chunks = chunk_regulatory_corpus()
    assert len(chunks) > 10

    for c in chunks:
        assert isinstance(c, RegulatoryChunk)
        assert c.chunk_id
        assert c.regulation in ("UCP 600", "ISBP 821")
        assert c.article
        assert c.title
        # Contextual header must contain hierarchical metadata
        assert "[Regulation:" in c.contextual_header
        assert "| Article:" in c.contextual_header
        assert c.full_chunk_text.startswith(c.contextual_header)


def test_rag_service_hybrid_search():
    rag = get_rag_service()
    
    # Query for transport clean on board rules
    results = rag.hybrid_search("clean on board bill of lading", top_k=3, alpha=0.5)
    assert len(results) > 0
    top_hit = results[0]
    
    # Should find UCP 600 Article 27 or Article 20 or ISBP E1-E10
    articles = [r["article"] for r in results]
    assert any("27" in a or "20" in a or "E1" in a for a in articles)
    assert "score" in top_hit
    assert "lexical_score" in top_hit
    assert "vector_score" in top_hit


def test_rag_service_insurance_search():
    rag = get_rag_service()
    
    # Query for 110% insurance requirement
    results = rag.hybrid_search("insurance coverage 110 percent CIF CIP", top_k=3)
    articles = [r["article"] for r in results]
    assert any("28" in a or "K1" in a for a in articles)


def test_agentic_multi_step_retrieval():
    rag = get_rag_service()
    
    explanation = rag.multi_step_retrieval(
        discrepancy_title="Invoice amount exceeds credit",
        category="amount",
        evidence="Invoice value USD 250,000 exceeds credit amount USD 200,000",
    )
    
    assert explanation["category"] == "amount"
    assert "governing_rules" in explanation
    assert "primary_ucp600" in explanation["governing_rules"]
    assert "supplementary_isbp821" in explanation["governing_rules"]
    assert "compliance_synthesis" in explanation
    assert len(explanation["compliance_synthesis"]) > 20


def test_rag_api_endpoints(client, test_setup):
    token = test_setup["token_dual"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Corpus stats
    resp = client.get("/api/v1/compliance/rag/corpus-stats", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "active"
    assert data["total_semantic_chunks"] > 10
    assert "UCP 600" in data["supported_regulations"]
    assert "ISBP 821" in data["supported_regulations"]

    # 2. Hybrid search
    resp = client.post(
        "/api/v1/compliance/rag/search",
        headers=headers,
        json={"query": "commercial invoice beneficiary name applicant", "top_k": 3, "alpha": 0.5},
    )
    assert resp.status_code == 200
    search_data = resp.json()
    assert search_data["retrieval_technique"] == "hybrid_keyword_vector"
    assert len(search_data["results"]) > 0

    # 3. Agentic Explain Discrepancy
    resp = client.post(
        "/api/v1/compliance/rag/explain-discrepancy",
        headers=headers,
        json={
            "discrepancy_title": "Port of discharge differs from credit",
            "category": "transport",
            "evidence": "B/L states Hamburg, LC stipulates Rotterdam",
        },
    )
    assert resp.status_code == 200
    explain_data = resp.json()
    assert explain_data["retrieval_architecture"] == "agentic_multistep_rag"
    assert "governing_rules" in explain_data["data"]
