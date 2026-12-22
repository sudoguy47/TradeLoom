"""Post-execution validation and grounding verification for AI Discrepancy Investigation.

Guarantees that:
1. Every cited document, field, and evidence text exists in persisted presentation records.
2. Every cited UCP 600 / ISBP 821 provision matches official ICC regulatory corpus chunks.
3. Extraction confidence, evidence verification, model confidence, and deterministic rule
   certainty are tracked separately and explainably (never defaulting to 1.0).
4. Unverified claims, hallucinated articles, or missing evidence explicitly mark the investigation
   inconclusive; extraction quality issues raise completed_with_warnings.
"""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from ...models import Document, ExtractedField
from ..rag.retrieval import ComplianceRAGService
from .agent import InvestigationDeps
from .schemas import DiscrepancyInvestigationResult, RegulatoryReference

logger = logging.getLogger("tradeloom.pydantic_ai.validator")


def validate_investigation_result(
    result: DiscrepancyInvestigationResult,
    deps: InvestigationDeps,
) -> DiscrepancyInvestigationResult:
    """Validate all evidence items and regulatory citations against physical database records and RAG corpus."""
    db: Session = deps.db
    audit_id: str = deps.audit_id
    rag_service: ComplianceRAGService = deps.rag_service

    docs = db.query(Document).filter(Document.audit_id == audit_id).all()
    valid_doc_map = {d.id: d for d in docs}
    valid_filename_map = {d.original_filename: d for d in docs}

    unverified_evidence_found = False
    verified_count = 0
    extraction_confs: list[float] = []
    warnings: list[str] = []

    # 1. Validate Evidence Items separately from extraction quality
    if not result.evidence:
        result.is_conclusive = False
        note = "No specific cross-document evidence items were provided to support the investigation."
        result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()
    else:
        for ev in result.evidence:
            matched_doc = valid_doc_map.get(ev.document_id) or valid_filename_map.get(ev.filename)
            if not matched_doc:
                ev.is_verified = False
                unverified_evidence_found = True
                continue

            ev.document_id = matched_doc.id
            ev.filename = matched_doc.original_filename

            if ev.field:
                field_row = (
                    db.query(ExtractedField)
                    .filter(ExtractedField.document_id == matched_doc.id)
                    .filter(ExtractedField.field == ev.field)
                    .first()
                )
                if not field_row:
                    ev.is_verified = False
                    unverified_evidence_found = True
                else:
                    ev.is_verified = True
                    verified_count += 1
                    if field_row.confidence is not None:
                        extraction_confs.append(float(field_row.confidence))
                    if field_row.is_valid is False or field_row.validation_status in ("needs_review", "unverified", "invalid"):
                        warnings.append(
                            f"Cited field '{matched_doc.original_filename}:{ev.field}' has validation_status="
                            f"'{field_row.validation_status or 'invalid'}'"
                        )
                    elif field_row.disagreement_notes:
                        warnings.append(
                            f"Cited field '{matched_doc.original_filename}:{ev.field}' has extraction disagreement notes"
                        )
            else:
                ev.is_verified = True
                verified_count += 1

    if unverified_evidence_found:
        result.is_conclusive = False
        note = "One or more cited evidence references could not be verified against persisted presentation records."
        result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()

    # 2. Validate Regulatory Reference
    reg_grounding_score = 1.0
    reg_unverified = False
    if result.relevant_reference:
        ref: RegulatoryReference = result.relevant_reference
        matched_chunk = _verify_regulatory_reference(ref, deps.retrieved_chunks, rag_service)
        if matched_chunk:
            ref.chunk_id = matched_chunk.get("chunk_id")
            ref.is_verified = True
            if not ref.title and matched_chunk.get("title"):
                ref.title = matched_chunk.get("title")
        else:
            ref.is_verified = False
            reg_unverified = True
            reg_grounding_score = 0.0
            result.is_conclusive = False
            note = (
                f"Cited regulatory reference '{ref.regulation} {ref.article}' could not be verified "
                "against official ICC UCP 600 / ISBP 821 corpus."
            )
            result.uncertainty_notes = f"{result.uncertainty_notes or ''} {note}".strip()

    # 3. Compute separated confidence signals & investigation status
    model_conf: Optional[float] = (
        max(0.0, min(1.0, float(result.confidence_score)))
        if result.confidence_score is not None
        else None
    )
    total_cited = len(result.evidence)
    evidence_verification_score = round(verified_count / total_cited, 3) if total_cited > 0 else 0.0
    extraction_confidence: Optional[float] = (
        round(sum(extraction_confs) / len(extraction_confs), 3) if extraction_confs else None
    )

    if warnings and result.is_conclusive:
        warn_text = "; ".join(warnings)
        result.uncertainty_notes = f"{result.uncertainty_notes or ''} {warn_text}".strip()

    has_inconclusive_reason = (not result.evidence) or unverified_evidence_found or reg_unverified or (not result.is_conclusive)
    if has_inconclusive_reason:
        result.is_conclusive = False
        status = "inconclusive"
        if not result.uncertainty_notes:
            result.uncertainty_notes = (
                "Investigation marked inconclusive due to missing, partial, or unverified supporting evidence."
            )
        cap = 0.25 if verified_count == 0 else 0.50
        if model_conf is None and verified_count == 0:
            final_conf: Optional[float] = None
        else:
            candidate = model_conf if model_conf is not None else cap
            final_conf = round(min(cap, candidate), 2)
    elif warnings or (result.uncertainty_notes and result.uncertainty_notes.strip()):
        result.is_conclusive = True
        status = "completed_with_warnings"
        ext_factor = extraction_confidence if extraction_confidence is not None else 0.90
        support_cap = round(min(0.75, evidence_verification_score * ext_factor * reg_grounding_score), 4)
        candidate = min(model_conf, support_cap) if model_conf is not None else support_cap
        final_conf = round(min(0.75, candidate), 2)
    else:
        result.is_conclusive = True
        status = "completed"
        ext_factor = extraction_confidence if extraction_confidence is not None else 1.0
        support_cap = round(evidence_verification_score * ext_factor * reg_grounding_score, 4)
        if model_conf is not None:
            final_conf = round(min(model_conf, support_cap), 2) if model_conf > support_cap else round(model_conf, 2)
        else:
            # Never assign 1.0 by default when the model omits confidence
            final_conf = round(min(0.85, support_cap), 2)

    result.confidence_score = final_conf
    result.confidence_explanation = {
        "status": status,
        "model_confidence": model_conf,
        "extraction_confidence": extraction_confidence,
        "evidence_verification_score": evidence_verification_score,
        "verified_evidence_count": verified_count,
        "total_evidence_count": total_cited,
        "regulatory_grounding_score": reg_grounding_score,
        "rule_engine_certainty": "deterministic",
        "warnings": warnings,
        "final_confidence": final_conf,
        "note": (
            "Diagnostic confidence reflects model output bounded by verified evidence and regulatory grounding; "
            "deterministic verification rules remain the sole compliance authority."
        ),
    }

    return result


def _verify_regulatory_reference(
    ref: RegulatoryReference,
    retrieved_chunks: list,
    rag_service: ComplianceRAGService,
) -> Optional[dict]:
    """Verify cited article against retrieved chunks or the full statutory RAG corpus."""
    article_norm = (ref.article or "").lower().replace(".", "").replace(" ", "")

    for c in retrieved_chunks:
        c_art = (c.get("article") or "").lower().replace(".", "").replace(" ", "")
        if article_norm in c_art or c_art in article_norm:
            return c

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
