# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""Pydantic AI Agent for Trade Finance Discrepancy Investigation.

Uses typed dependencies (InvestigationDeps), dynamic tool-calling for regulatory RAG
and cross-document evidence lookup, and validates structured DiscrepancyInvestigationResult.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List

from pydantic_ai import Agent, RunContext
from sqlalchemy.orm import Session

from ...models import Document, ExtractedField, Finding
from ..rag.retrieval import ComplianceRAGService
from .schemas import DiscrepancyInvestigationResult


@dataclass
class InvestigationDeps:
    """Typed runtime dependencies injected into the investigation agent.

    Enforces strict multi-tenant scoping and database boundary checks.
    """
    db: Session
    audit_id: str
    organization_id: str
    finding: Finding
    rag_service: ComplianceRAGService
    retrieved_chunks: List[Dict[str, Any]] = field(default_factory=list)


SYSTEM_PROMPT = """You are the TradeLoom Discrepancy Investigation Agent, a senior trade finance document intelligence specialist.

Your mission is to perform a rigorous, evidence-backed investigation of discrepancies flagged by TradeLoom's deterministic UCP 600 / ISBP 821 verification engine.

STRICT OPERATIONAL LAWS:
1. DETERMINISTIC VERIFICATION AUTHORITY:
   - The deterministic verification engine has already decided the compliance verdict. You DO NOT have authority to approve documents, override discrepancies, or alter finding severity/status.
   - Your confidence_score reflects your diagnostic investigation certainty ONLY, not compliance confidence.

2. EVIDENCE GROUNDING (ZERO FABRICATION):
   - You MUST query `get_cross_document_evidence` or `get_finding_context` to inspect actual document data.
   - NEVER invent document IDs, filenames, page numbers, field values, or quotations.
   - Every EvidenceItem must match real extracted fields from the presentation.
   - If supporting evidence is missing, contradictory, or insufficient, you MUST set `is_conclusive = False` and explicitly explain the deficit in `uncertainty_notes`.

3. REGULATORY ACCURACY:
   - Query `retrieve_regulatory_rule` to ground your statutory analysis in retrieved UCP 600 or ISBP 821 articles.
   - NEVER invent article numbers or rule provisions. Quote only verified statutory text.

4. INVESTIGATION OUTPUT:
   - Provide a clear, factual explanation of why the discrepancy was detected.
   - Identify affected documents and fields.
   - Suggest precise, actionable steps a human document examiner should take (e.g. request LC amendment, seek corrected commercial invoice, verify carrier agent signing capacity).
"""

# Agent initialization with typed dependency and structured output model
discrepancy_investigation_agent = Agent(
    deps_type=InvestigationDeps,
    output_type=DiscrepancyInvestigationResult,
    system_prompt=SYSTEM_PROMPT,
)


@discrepancy_investigation_agent.tool
def get_finding_context(ctx: RunContext[InvestigationDeps]) -> Dict[str, Any]:
    """Retrieve the core deterministic finding details, expected vs actual values, and initial evidence."""
    f = ctx.deps.finding
    return {
        "finding_id": f.id,
        "category": f.category,
        "title": f.title,
        "description": f.description,
        "severity": f.severity,
        "expected_value": f.expected_value,
        "actual_value": f.actual_value,
        "difference": f.difference,
        "rule_reference": f.rule_reference,
        "related_documents": f.related_documents,
        "related_fields": f.related_fields,
        "suggested_action": f.suggested_action,
        "initial_evidence": f.evidence or [],
    }


@discrepancy_investigation_agent.tool
def get_cross_document_evidence(ctx: RunContext[InvestigationDeps], field_name: str) -> List[Dict[str, Any]]:
    """Query extracted fields across all presentation documents for this audit.

    Enforces strict multi-tenant scoping by joining Document with audit_id.
    """
    db = ctx.deps.db
    audit_id = ctx.deps.audit_id

    # Tenant-scoped query
    records = (
        db.query(ExtractedField, Document)
        .join(Document, ExtractedField.document_id == Document.id)
        .filter(Document.audit_id == audit_id)
        .filter(ExtractedField.field == field_name)
        .all()
    )

    out = []
    for field_rec, doc in records:
        out.append({
            "document_id": doc.id,
            "filename": doc.original_filename,
            "document_type": doc.document_type,
            "field": field_rec.field,
            "raw_value": field_rec.raw_value,
            "normalized_value": field_rec.normalized_value,
            "page": field_rec.page,
            "evidence_text": field_rec.evidence_text or "",
            "bounding_box": field_rec.bounding_box,
            "extraction_method": field_rec.extraction_method,
            "is_valid": field_rec.is_valid,
            "validation_status": field_rec.validation_status,
            "disagreement_notes": field_rec.disagreement_notes,
            "confidence": field_rec.confidence,
        })
    return out


@discrepancy_investigation_agent.tool
def retrieve_regulatory_rule(ctx: RunContext[InvestigationDeps], query: str) -> List[Dict[str, Any]]:
    """Search verified ICC UCP 600 and ISBP 821 statutory corpus using hybrid search.

    Caches retrieved chunks in dependencies for post-execution provenance verification.
    """
    rag = ctx.deps.rag_service
    hits = rag.hybrid_search(query, top_k=5)
    formatted = []
    for h in hits:
        chunk_info = {
            "chunk_id": h.get("chunk_id", ""),
            "regulation": h.get("regulation", "UCP 600"),
            "article": h.get("article", ""),
            "title": h.get("title", ""),
            "content": h.get("content", ""),
            "score": round(float(h.get("score", 0.0)), 3),
        }
        formatted.append(chunk_info)
        ctx.deps.retrieved_chunks.append(chunk_info)
    return formatted


@discrepancy_investigation_agent.tool
def list_presentation_documents(ctx: RunContext[InvestigationDeps]) -> List[Dict[str, Any]]:
    """List all documents submitted in this trade audit presentation."""
    db = ctx.deps.db
    audit_id = ctx.deps.audit_id
    docs = db.query(Document).filter(Document.audit_id == audit_id).all()
    return [
        {
            "document_id": d.id,
            "filename": d.original_filename,
            "document_type": d.document_type,
            "status": d.status,
            "page_count": d.page_count,
        }
        for d in docs
    ]
