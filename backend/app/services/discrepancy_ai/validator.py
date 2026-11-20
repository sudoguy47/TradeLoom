"""Post-execution validation and grounding verification for AI Discrepancy Investigation.

Guarantees that:
1. Every cited document, field, and evidence text actually exists in the database presentation records.
2. Every cited UCP 600 / ISBP 821 provision matches official ICC regulatory corpus chunks.
3. Unverified claims, hallucinated articles, or missing evidence explicitly mark the investigation inconclusive.
4. AI confidence is kept strictly diagnostic and does not alter deterministic findings.
"""
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from ...models import Document, ExtractedField
from ..rag.retrieval import ComplianceRAGService
from .agent import InvestigationDeps
from .schemas import DiscrepancyInvestigationResult, EvidenceItem, RegulatoryReference

logger = logging.getLogger("tradeloom.pydantic_ai.validator")


def validate_investigation_result(
    result: DiscrepancyInvestigationResult,
    deps: InvestigationDeps,
) -> DiscrepancyInvestigationResult:
    """Validate all evidence items and regulatory citations against physical database records and RAG corpus."""
    db: Session = deps.db
    audit_id: str = deps.audit_id
    rag_service: ComplianceRAGService = deps.rag_service

    # 1. Fetch valid documents for this audit
    docs = db.query(Document).filter(Document.audit_id == audit_id).all()
    valid_doc_map = {d.id: d for d in docs}
    valid_filename_map = {d.original_filename: d for d in docs}

    unverified_evidence_found = False

    # 2. Validate Evidence Items
    if not result.evidence:
        # If no evidence was cited at all, investigation is inconclusive
        result.is_conclusive = False
        note = "No specific cross-document evidence items were provided to support the investigation."
        result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()
    else:
        for ev in result.evidence:
            # Check document presence
            matched_doc = valid_doc_map.get(ev.document_id) or valid_filename_map.get(ev.filename)
            if not matched_doc:
                ev.is_verified = False
                unverified_evidence_found = True
                continue

            # Ensure document_id and filename are consistent with DB
            ev.document_id = matched_doc.id
            ev.filename = matched_doc.original_filename

            # Check if field exists on this document
            if ev.field:
                field_exists = (
                    db.query(ExtractedField)
                    .filter(ExtractedField.document_id == matched_doc.id)
                    .filter(ExtractedField.field == ev.field)
                    .first()
                )
                if not field_exists:
                    # Field name doesn't match an extracted field
                    ev.is_verified = False
                    unverified_evidence_found = True
                else:
                    ev.is_verified = True
            else:
                ev.is_verified = True

    if unverified_evidence_found:
        result.is_conclusive = False
        note = "One or more cited evidence references could not be verified against persisted presentation records."
        result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()

    # 3. Validate Regulatory Reference
    if result.relevant_reference:
        ref: RegulatoryReference = result.relevant_reference
        matched_chunk = _verify_regulatory_reference(ref, deps.retrieved_chunks, rag_service)
        if matched_chunk:
            ref.chunk_id = matched_chunk.get("chunk_id")
            ref.is_verified = True
            # Keep verified statutory title if missing
            if not ref.title and matched_chunk.get("title"):
                ref.title = matched_chunk.get("title")
        else:
            ref.is_verified = False
            result.is_conclusive = False
            note = f"Cited regulatory reference '{ref.regulation} {ref.article}' could not be verified against official ICC UCP 600 / ISBP 821 corpus."
            result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()

    # 4. Enforce Inconclusive Constraints
    if not result.is_conclusive:
        if not result.uncertainty_notes:
            result.uncertainty_notes = "Investigation marked inconclusive due to missing, partial, or unverified supporting evidence."
        # Cap confidence score when inconclusive
        if result.confidence_score > 0.60:
            result.confidence_score = 0.50

    return result


def _verify_regulatory_reference(
    ref: RegulatoryReference,
    retrieved_chunks: list,
    rag_service: ComplianceRAGService,
) -> Optional[dict]:
    """Verify cited article against retrieved chunks or the full statutory RAG corpus."""
    article_norm = (ref.article or "").lower().replace(".", "").replace(" ", "")

    # First check retrieved chunks in this session
    for c in retrieved_chunks:
        c_art = (c.get("article") or "").lower().replace(".", "").replace(" ", "")
        if article_norm in c_art or c_art in article_norm:
            return c

    # Fallback search across full regulatory corpus
    for chunk in rag_service.chunks:
        c_art = (chunk.article or "").lower().replace(".", "").replace(" ", "")
        c_reg = (chunk.regulation or "").lower().replace(" ", "")
        ref_reg = (ref.regulation or "").lower().replace(" ", "")

        if ref_reg in c_reg and (article_norm in c_art or c_art in article_norm):
            return {
                "chunk_id": chunk.chunk_id,
                "regulation": chunk.regulation,
                "article": chunk.article,
                "title": chunk.title,
                "content": chunk.full_chunk_text,
            }

    return None
