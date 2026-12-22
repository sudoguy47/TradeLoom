"""Layer 3A: Independent Evidence Verifier checking claims against DB documents & extracted fields."""
import time
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from ...models import Document, ExtractedField, Finding, FindingInvestigation
from .schemas import VerifiedEvidenceItem, VerifierLayerOutput

PROMPT_VERSION = "evidence-verifier-v1"


def run_evidence_verifier(
    db: Session,
    finding: Finding,
    investigation: Optional[FindingInvestigation] = None,
) -> Tuple[List[VerifiedEvidenceItem], List[VerifiedEvidenceItem], VerifierLayerOutput]:
    """Verify every cited evidence claim & related extracted field against persisted records."""
    started = time.perf_counter()
    docs = db.query(Document).filter(Document.audit_id == finding.audit_id).all()
    doc_by_id = {d.id: d for d in docs}
    doc_by_name = {d.original_filename: d for d in docs}

    all_fields = (
        db.query(ExtractedField, Document)
        .join(Document, ExtractedField.document_id == Document.id)
        .filter(Document.audit_id == finding.audit_id)
        .all()
    )
    fields_by_doc_field = {(doc.id, ef.field): (ef, doc) for ef, doc in all_fields}

    supporting: List[VerifiedEvidenceItem] = []
    contradicting: List[VerifiedEvidenceItem] = []
    issues: List[str] = []

    raw_claims = []
    if investigation and isinstance(investigation.structured_result, dict):
        raw_claims.extend(investigation.structured_result.get("evidence") or [])
    if isinstance(finding.evidence, list):
        for ev in finding.evidence:
            if isinstance(ev, dict):
                raw_claims.append(ev)

    seen_keys = set()
    for claim in raw_claims:
        if not isinstance(claim, dict):
            continue
        doc_id = str(claim.get("document_id") or "")
        fname = str(claim.get("filename") or "")
        field_name = str(claim.get("field") or "")
        claimed_val = str(claim.get("value") or "")
        ev_text = str(claim.get("evidence_text") or "")
        page_num = int(claim.get("page") or 1)

        dedup_key = (doc_id or fname, field_name, page_num, ev_text[:80])
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        doc = doc_by_id.get(doc_id) or doc_by_name.get(fname)
        if not doc:
            issues.append(f"Unsupported document reference '{doc_id or fname}' not found in audit.")
            contradicting.append(
                VerifiedEvidenceItem(
                    document_id=doc_id or "missing",
                    document_type="",
                    page_number=max(1, page_num),
                    field_name=field_name,
                    extracted_value=claimed_val,
                    evidence_reference=ev_text,
                    verification_status="UNVERIFIED",
                )
            )
            continue

        if doc.page_count and page_num > doc.page_count:
            issues.append(f"Claimed page {page_num} exceeds '{doc.original_filename}' page count ({doc.page_count}).")
            contradicting.append(
                VerifiedEvidenceItem(
                    document_id=doc.id,
                    document_type=doc.document_type,
                    page_number=page_num,
                    field_name=field_name,
                    extracted_value=claimed_val,
                    evidence_reference=ev_text,
                    verification_status="CONTRADICTED",
                )
            )
            continue

        ef_pair = fields_by_doc_field.get((doc.id, field_name)) if field_name else None
        if field_name and not ef_pair:
            issues.append(f"Claimed field '{field_name}' absent from extracted fields for '{doc.original_filename}'.")
            contradicting.append(
                VerifiedEvidenceItem(
                    document_id=doc.id,
                    document_type=doc.document_type,
                    page_number=page_num,
                    field_name=field_name,
                    extracted_value=claimed_val,
                    evidence_reference=ev_text,
                    verification_status="MISSING_EXTRACTION",
                )
            )
            continue

        if ef_pair:
            ef, _ = ef_pair
            actual_stored = (ef.raw_value or ef.normalized_value or "").strip()
            norm_stored = (ef.normalized_value or "").strip()
            # Detect numeric/value contradiction between claim and persisted extraction
            if claimed_val and actual_stored and (
                claimed_val.strip().lower() not in actual_stored.lower()
                and actual_stored.lower() not in claimed_val.strip().lower()
                and claimed_val.strip().lower() != norm_stored.lower()
            ):
                issues.append(
                    f"Value contradiction on '{doc.original_filename}:{field_name}': claimed '{claimed_val}' vs DB '{actual_stored}'."
                )
                contradicting.append(
                    VerifiedEvidenceItem(
                        document_id=doc.id,
                        document_type=doc.document_type,
                        page_number=ef.page or page_num,
                        field_name=field_name,
                        extracted_value=actual_stored,
                        evidence_reference=ef.evidence_text or ev_text,
                        verification_status="CONTRADICTED",
                    )
                )
                continue

            supporting.append(
                VerifiedEvidenceItem(
                    document_id=doc.id,
                    document_type=doc.document_type,
                    page_number=ef.page or page_num,
                    field_name=field_name,
                    extracted_value=actual_stored,
                    evidence_reference=ef.evidence_text or ev_text,
                    verification_status="VERIFIED",
                )
            )
        else:
            supporting.append(
                VerifiedEvidenceItem(
                    document_id=doc.id,
                    document_type=doc.document_type,
                    page_number=page_num,
                    field_name="",
                    extracted_value=claimed_val,
                    evidence_reference=ev_text,
                    verification_status="VERIFIED",
                )
            )

    if contradicting:
        status = "CONFLICTING_EVIDENCE" if any(c.verification_status == "CONTRADICTED" for c in contradicting) else "INSUFFICIENT_EVIDENCE"
    elif not supporting:
        status = "INSUFFICIENT_EVIDENCE"
        issues.append("No verified supporting evidence found for finding claims.")
    else:
        status = "VERIFIED"

    latency = int((time.perf_counter() - started) * 1000)
    layer = VerifierLayerOutput(
        verifier_role="evidence_verifier",
        status=status,
        provider="deterministic",
        model_name="db-evidence-grounder",
        prompt_version=PROMPT_VERSION,
        issues=issues,
        details={
            "supporting_count": len(supporting),
            "contradicting_count": len(contradicting),
            "documents_checked": len(docs),
        },
        latency_ms=latency,
    )
    return supporting, contradicting, layer
