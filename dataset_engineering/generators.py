"""Generators for TradeLoom SFT Datasets A (Extraction), B (Evidence), C (Investigation), D (Classification), and E (Uncertainty)."""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.mcp.resources.schemas import SCHEMA_REGISTRY  # noqa: E402
from app.services.discrepancy_ai.schemas import (  # noqa: E402
    DiscrepancyInvestigationResult,
    EvidenceItem,
    RegulatoryReference,
)
from app.services.document_ai.evidence import (  # noqa: E402
    ground_value_in_pages,
    locate_evidence,
    validate_field_evidence,
)
from app.services.document_ai.pdf_reader import PageData  # noqa: E402
from app.services.extraction import DOC_TYPE_LABELS, _normalize_for_field  # noqa: E402
from app.services.rag.retrieval import get_rag_service  # noqa: E402

from .build_schema import (  # noqa: E402
    ClassificationOutput,
    EvidenceGroundingOutput,
    GroundedFieldOutput,
    SampleMetadata,
)
from .catalog import PresentationScenario, generate_scenario, inject_ocr_noise  # noqa: E402
from .renderers import RenderedDocument, render_document  # noqa: E402


SYSTEM_PROMPT_EXTRACTION = (
    "You are TradeLoom's trade finance document extraction engine. "
    "Extract fields from the supplied document text into STRICT JSON matching the target schema fields. "
    "Rules: (1) Only extract values actually supported by the document text. "
    "(2) Never guess or fabricate missing fields — use null for optional nullable fields, \"\" for empty strings, and [] for empty lists. "
    "(3) Normalize dates to YYYY-MM-DD and currencies to 3-letter ISO 4217 codes when present."
)

SYSTEM_PROMPT_EVIDENCE = (
    "You are TradeLoom's evidence grounding specialist. "
    "For each target field of the supplied document, return STRICT JSON matching EvidenceGroundingOutput: "
    "{document_type, fields: [{field_name, original_value, normalized_value, evidence_text, page_number, bounding_box, validation_status, confidence, uncertainty_reason}]}. "
    "Rules: (1) evidence_text MUST be a verbatim excerpt from the supplied page text — never paraphrase. "
    "(2) page_number MUST be a valid 1-indexed page from the input, or null if absent. "
    "(3) Copy bounding_box [x0, y0, x1, y1] ONLY from spatial blocks explicitly provided in the input; otherwise set bounding_box to null. "
    "(4) Preserve original_value verbatim before normalization, and set validation_status to 'needs_review' for OCR noise/ambiguity or 'unverified' with null values when evidence is unavailable."
)

SYSTEM_PROMPT_INVESTIGATION = (
    "You are the TradeLoom Discrepancy Investigation Agent. "
    "Explain the deterministic compliance finding using ONLY the supplied presentation_documents, cross_document_evidence, and retrieved_regulatory_rules (UCP 600 / ISBP 821). "
    "Return STRICT JSON matching DiscrepancyInvestigationResult. "
    "Rules: (1) Never override or alter the deterministic finding's severity, category, or compliance verdict. "
    "(2) Never invent document IDs, filenames, page numbers, field values, quotations, or regulatory article numbers. "
    "(3) If supporting evidence or regulatory grounding is missing, contradictory, or unverified, set is_conclusive=false and explain the deficit in uncertainty_notes."
)

SYSTEM_PROMPT_CLASSIFICATION = (
    "You are TradeLoom's document classification specialist for edge-case trade finance documents. "
    "Classify the supplied text into exactly one of: lc, commercial_invoice, packing_list, bill_of_lading, "
    "certificate_of_origin, insurance_certificate, inspection_certificate, or other. "
    "Return STRICT JSON: {document_type, confidence, classification_status, reasoning}. "
    "Set classification_status='needs_review' when confidence < 0.75 or when text is severely degraded, ambiguous, or non-trade ('other')."
)


def _format_pages_plain(pages: List[PageData]) -> str:
    return "\n".join(f"--- page {p.page_number} ---\n{p.text}" for p in pages)


def _format_pages_with_blocks(pages: List[PageData]) -> str:
    parts: List[str] = []
    for p in pages:
        parts.append(f"--- page {p.page_number} (width={p.width:.1f}, height={p.height:.1f}, scanned={str(p.is_scanned).lower()}) ---")
        parts.append(p.text)
        if p.blocks:
            parts.append("[SPATIAL_BLOCKS]")
            for b in p.blocks:
                parts.append(json.dumps({"bbox": b["bbox"], "text": b["text"]}, ensure_ascii=False))
    return "\n".join(parts)


def _make_sample(
    *,
    sample_id: str,
    system_prompt: str,
    user_content: str,
    assistant_payload: Dict[str, Any],
    meta: SampleMetadata,
) -> Dict[str, Any]:
    return {
        "id": sample_id,
        "metadata": meta.model_dump(),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
            {"role": "assistant", "content": json.dumps(assistant_payload, ensure_ascii=False)},
        ],
    }


# ---------------------------------------------------------------------------
# Dataset A: Document Information Extraction
# ---------------------------------------------------------------------------

def generate_extraction_sample(
    *,
    sample_id: str,
    sc: PresentationScenario,
    doc_type: str,
    split: str,
    seed: int,
    include_ocr_noise: bool = False,
    omit_fields: Optional[set[str]] = None,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    rendered = render_document(
        sc, doc_type, rng,
        omit_fields=omit_fields or set(),
        ocr_mode="mild" if include_ocr_noise else None,
    )
    schema_cls = SCHEMA_REGISTRY[doc_type]["model"]
    target_fields = list(schema_cls.model_fields.keys())

    # Validate output directly through canonical Pydantic schema
    validated = schema_cls.model_validate(rendered.ground_truth_schema)
    out_dict = validated.model_dump(mode="json")

    user_content = (
        f"Document type: {doc_type} ({DOC_TYPE_LABELS[doc_type]})\n"
        f"Target fields: {json.dumps(target_fields)}\n\n"
        f"Document text:\n<<<\n{_format_pages_plain(rendered.pages)}\n>>>"
    )
    meta = SampleMetadata(
        sample_id=sample_id,
        task_type="extraction",
        document_type=doc_type,
        source_type="ocr_text" if include_ocr_noise else "digital_pdf_text",
        synthetic_or_real="synthetic",
        verification_status="verified",
        scenario_id=sc.scenario_id,
        scenario_family=sc.scenario_family,
        template_id=sc.template_id,
        split=split,
        generation_seed=seed,
    )
    return _make_sample(
        sample_id=sample_id,
        system_prompt=SYSTEM_PROMPT_EXTRACTION,
        user_content=user_content,
        assistant_payload=out_dict,
        meta=meta,
    )


# ---------------------------------------------------------------------------
# Dataset B: Evidence Grounding
# ---------------------------------------------------------------------------

def _ground_rendered_fields(rendered: RenderedDocument, include_spatial_blocks: bool) -> List[GroundedFieldOutput]:
    schema_cls = SCHEMA_REGISTRY[rendered.doc_type]["model"]
    schema_fields = list(schema_cls.model_fields.keys())
    grounded_items: List[GroundedFieldOutput] = []

    for fname in schema_fields:
        if fname == "documents_required":
            continue
        if fname in rendered.omitted_fields:
            grounded_items.append(
                GroundedFieldOutput(
                    field_name=fname,
                    original_value=None,
                    normalized_value=None,
                    evidence_text=None,
                    page_number=None,
                    bounding_box=None,
                    validation_status="unverified",
                    confidence=None,
                    uncertainty_reason=f"Field '{fname}' is absent from the supplied document text.",
                )
            )
            continue

        surf = rendered.surface_values.get(fname)
        gt_val = rendered.ground_truth_schema.get(fname)
        if not surf and (gt_val is None or gt_val == "" or gt_val == []):
            continue

        probe_val = surf or str(gt_val)
        norm_val = _normalize_for_field(fname, str(gt_val if gt_val not in (None, "") else probe_val))

        # Ground independently generated value against rendered pages
        ev_res = ground_value_in_pages(fname, probe_val, rendered.pages, normalized_value=norm_val)
        if ev_res is None:
            # Try locating using gt_val if surface had OCR perturbation
            ev_res = ground_value_in_pages(fname, str(gt_val), rendered.pages, normalized_value=norm_val)

        if ev_res is None:
            grounded_items.append(
                GroundedFieldOutput(
                    field_name=fname,
                    original_value=None,
                    normalized_value=None,
                    evidence_text=None,
                    page_number=None,
                    bounding_box=None,
                    validation_status="unverified",
                    confidence=None,
                    uncertainty_reason=f"No traceable evidence located for '{fname}' in supplied pages.",
                )
            )
            continue

        bbox_out = ev_res.matched_bbox if include_spatial_blocks else None
        # Validate with TradeLoom's validate_field_evidence
        chk = validate_field_evidence(
            field_name=fname,
            raw_value=probe_val,
            normalized_value=norm_val,
            page_number=ev_res.matched_page,
            evidence_text=ev_res.matched_evidence_text,
            pages=rendered.pages,
            bbox=bbox_out,
        )

        if chk.status == "unverified":
            grounded_items.append(
                GroundedFieldOutput(
                    field_name=fname,
                    original_value=None,
                    normalized_value=None,
                    evidence_text=None,
                    page_number=None,
                    bounding_box=None,
                    validation_status="unverified",
                    confidence=None,
                    uncertainty_reason=chk.reason or "Evidence could not be verified against source text.",
                )
            )
        else:
            is_noisy = (fname in rendered.ocr_noisy_fields) or (chk.status == "needs_review")
            v_status = "needs_review" if is_noisy else "verified"
            conf = 0.72 if v_status == "needs_review" else 0.95
            reason = (chk.reason or "OCR homoglyph/formatting noise detected; manual review recommended.") if v_status == "needs_review" else None
            grounded_items.append(
                GroundedFieldOutput(
                    field_name=fname,
                    original_value=probe_val,
                    normalized_value=str(norm_val),
                    evidence_text=chk.matched_evidence_text[:500],
                    page_number=chk.matched_page,
                    bounding_box=bbox_out if chk.bbox_valid is not False else None,
                    validation_status=v_status,
                    confidence=conf,
                    uncertainty_reason=reason,
                )
            )

    return grounded_items


def generate_evidence_sample(
    *,
    sample_id: str,
    sc: PresentationScenario,
    doc_type: str,
    split: str,
    seed: int,
    include_spatial_blocks: bool = True,
    include_ocr_noise: bool = False,
    omit_fields: Optional[set[str]] = None,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    rendered = render_document(
        sc, doc_type, rng,
        omit_fields=omit_fields or set(),
        ocr_mode="mild" if include_ocr_noise else None,
    )
    grounded_items = _ground_rendered_fields(rendered, include_spatial_blocks=include_spatial_blocks)
    payload = EvidenceGroundingOutput(document_type=doc_type, fields=grounded_items).model_dump()

    doc_text = _format_pages_with_blocks(rendered.pages) if include_spatial_blocks else _format_pages_plain(rendered.pages)
    target_names = [g.field_name for g in grounded_items]
    user_content = (
        f"Document type: {doc_type} ({DOC_TYPE_LABELS[doc_type]})\n"
        f"Spatial blocks provided: {'yes' if include_spatial_blocks else 'no'}\n"
        f"Target fields: {json.dumps(target_names)}\n\n"
        f"Document content:\n<<<\n{doc_text}\n>>>"
    )
    src_type = "ocr_spatial_blocks" if include_spatial_blocks else ("ocr_text" if include_ocr_noise else "digital_pdf_text")
    meta = SampleMetadata(
        sample_id=sample_id,
        task_type="evidence",
        document_type=doc_type,
        source_type=src_type,
        synthetic_or_real="synthetic",
        verification_status="verified",
        scenario_id=sc.scenario_id,
        scenario_family=sc.scenario_family,
        template_id=sc.template_id,
        split=split,
        generation_seed=seed,
    )
    return _make_sample(
        sample_id=sample_id,
        system_prompt=SYSTEM_PROMPT_EVIDENCE,
        user_content=user_content,
        assistant_payload=payload,
        meta=meta,
    )


# ---------------------------------------------------------------------------
# Dataset C: Discrepancy Investigation
# ---------------------------------------------------------------------------

def _stable_uuid(tag: str) -> str:
    h = hashlib.sha256(tag.encode("utf-8")).hexdigest()
    return str(uuid.UUID(h[:32]))


def _build_investigation_case(sc: PresentationScenario, variant: str, seed: int) -> Tuple[Dict[str, Any], DiscrepancyInvestigationResult]:
    rag = get_rag_service()
    finding_id = _stable_uuid(f"{sc.scenario_id}:{variant}:finding")
    lc_doc_id = _stable_uuid(f"{sc.scenario_id}:lc")
    inv_doc_id = _stable_uuid(f"{sc.scenario_id}:commercial_invoice")
    pl_doc_id = _stable_uuid(f"{sc.scenario_id}:packing_list")
    bl_doc_id = _stable_uuid(f"{sc.scenario_id}:bill_of_lading")
    coo_doc_id = _stable_uuid(f"{sc.scenario_id}:certificate_of_origin")
    ins_doc_id = _stable_uuid(f"{sc.scenario_id}:insurance_certificate")
    insp_doc_id = _stable_uuid(f"{sc.scenario_id}:inspection_certificate")

    lc_fn = f"LC_{sc.lc_number}.pdf"
    inv_fn = f"Commercial_Invoice_{sc.invoice_number}.pdf"
    pl_fn = f"Packing_List_{sc.pl_number}.pdf"
    bl_fn = f"Bill_of_Lading_{sc.bl_number}.pdf"
    coo_fn = f"Certificate_of_Origin_{sc.coo_number}.pdf"
    ins_fn = f"Insurance_Certificate_{sc.ins_policy_number}.pdf"
    insp_fn = f"Inspection_Certificate_{sc.insp_cert_number}.pdf"

    pres_docs = [
        {"document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "status": "processed", "page_count": 1},
        {"document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "status": "processed", "page_count": 1},
        {"document_id": pl_doc_id, "filename": pl_fn, "document_type": "packing_list", "status": "processed", "page_count": 1},
        {"document_id": bl_doc_id, "filename": bl_fn, "document_type": "bill_of_lading", "status": "processed", "page_count": 1},
        {"document_id": coo_doc_id, "filename": coo_fn, "document_type": "certificate_of_origin", "status": "processed", "page_count": 1},
        {"document_id": ins_doc_id, "filename": ins_fn, "document_type": "insurance_certificate", "status": "processed", "page_count": 1},
        {"document_id": insp_doc_id, "filename": insp_fn, "document_type": "inspection_certificate", "status": "processed", "page_count": 1},
    ]

    # Map scenario families to real TradeLoom Finding + cross-document evidence + RAG queries
    if variant == "incorrect_invoice_amount":
        tol_lim = (sc.lc_amount * (Decimal("1") + sc.tolerance_pct / Decimal("100"))).quantize(Decimal("0.01"))
        finding = {
            "finding_id": finding_id,
            "category": "financial",
            "title": "Invoice total must not exceed LC amount (plus tolerance)",
            "description": f"Verified value: '{sc.invoice_total_amount:,.2f}' vs expected '<= {tol_lim:,.2f}'.",
            "severity": "high",
            "rule_reference": "UCP 600 Art. 18(a); LC amount & tolerance condition",
            "expected_value": f"<= {tol_lim:,.2f}",
            "actual_value": f"{sc.invoice_total_amount:,.2f}",
            "difference": f"Invoice exceeds allowed LC amount by {(sc.invoice_total_amount - tol_lim):,.2f}.",
            "related_documents": [{"document_id": inv_doc_id, "filename": inv_fn}, {"document_id": lc_doc_id, "filename": lc_fn}],
            "related_fields": ["total_amount", "amount"],
            "suggested_action": "Request an LC amendment for the higher amount before presentation, or reduce the invoice amount.",
        }
        cross_ev = [
            {
                "document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "field": "amount",
                "raw_value": f"{sc.currency} {sc.lc_amount:,.2f}", "normalized_value": f"{sc.lc_amount:.2f}",
                "page": 1, "evidence_text": f"Credit Amount: {sc.currency} {sc.lc_amount:,.2f}",
                "bounding_box": [180.0, 220.0, 340.0, 234.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.96,
            },
            {
                "document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "field": "total_amount",
                "raw_value": f"{sc.invoice_currency} {sc.invoice_total_amount:,.2f}", "normalized_value": f"{sc.invoice_total_amount:.2f}",
                "page": 1, "evidence_text": f"Total Amount: {sc.invoice_currency} {sc.invoice_total_amount:,.2f}",
                "bounding_box": [180.0, 310.0, 350.0, 324.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.96,
            },
        ]
        rag_hits = rag.hybrid_search("commercial invoice amount in excess of credit UCP 600 Article 18", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The commercial invoice ({inv_fn}) states a total amount of {sc.invoice_currency} {sc.invoice_total_amount:,.2f}, "
            f"which exceeds the Letter of Credit ({lc_fn}) maximum permitted amount of {sc.currency} {tol_lim:,.2f} "
            f"(base amount {sc.lc_amount:,.2f} with {int(sc.tolerance_pct)}% tolerance). "
            f"Under {chosen['regulation']} {chosen['article']}, a bank is not obligated to honour or negotiate for an amount exceeding that permitted by the credit."
        )
        action = "Instruct the exporter to reissue the commercial invoice within the permitted LC limit, or request an LC amendment from the issuing bank increasing the credit amount."
        conclusive = True
        unc_notes = None
        conf = 0.94

    elif variant == "shipment_date_mismatch":
        finding = {
            "finding_id": finding_id,
            "category": "shipment",
            "title": "B/L shipped on board date must not be later than LC latest shipment date",
            "description": f"Late shipment: B/L shipped-on-board date ({sc.bl_onboard_date.isoformat()}) is later than LC latest date ({sc.latest_shipment_date.isoformat()}).",
            "severity": "critical",
            "rule_reference": "UCP 600 Art. 20(a)(ii)",
            "expected_value": f"<= {sc.latest_shipment_date.isoformat()} (LC Field 44C)",
            "actual_value": sc.bl_onboard_date.isoformat(),
            "difference": f"Late shipment by {(sc.bl_onboard_date - sc.latest_shipment_date).days} day(s).",
            "related_documents": [{"document_id": lc_doc_id, "filename": lc_fn}, {"document_id": bl_doc_id, "filename": bl_fn}],
            "related_fields": ["latest_shipment_date", "shipped_on_board_date"],
            "suggested_action": "Obtain LC amendment extending latest shipment date or obtain buyer waiver.",
        }
        cross_ev = [
            {
                "document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "field": "latest_shipment_date",
                "raw_value": sc.latest_shipment_date.isoformat(), "normalized_value": sc.latest_shipment_date.isoformat(),
                "page": 1, "evidence_text": f"Latest Shipment Date: {sc.latest_shipment_date.isoformat()}",
                "bounding_box": [180.0, 290.0, 360.0, 304.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.96,
            },
            {
                "document_id": bl_doc_id, "filename": bl_fn, "document_type": "bill_of_lading", "field": "shipped_on_board_date",
                "raw_value": sc.bl_onboard_date.isoformat(), "normalized_value": sc.bl_onboard_date.isoformat(),
                "page": 1, "evidence_text": f"Shipped on Board Date: {sc.bl_onboard_date.isoformat()}",
                "bounding_box": [180.0, 350.0, 370.0, 364.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.95,
            },
        ]
        rag_hits = rag.hybrid_search("bill of lading shipped on board date UCP 600 Article 20", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The Bill of Lading ({bl_fn}) records a shipped-on-board date of {sc.bl_onboard_date.isoformat()}, "
            f"which is {(sc.bl_onboard_date - sc.latest_shipment_date).days} day(s) after the latest shipment date "
            f"({sc.latest_shipment_date.isoformat()}) stipulated in the Letter of Credit ({lc_fn}). "
            f"Per {chosen['regulation']} {chosen['article']}, the transport document must evidence shipment on or before the credit's latest date."
        )
        action = "Request an applicant waiver via the issuing bank under UCP 600 Article 16(b), or obtain an LC amendment extending the latest shipment date."
        conclusive = True
        unc_notes = None
        conf = 0.95

    elif variant == "insurance_discrepancy":
        min_req = (sc.invoice_total_amount * Decimal("1.10")).quantize(Decimal("0.01"))
        finding = {
            "finding_id": finding_id,
            "category": "insurance",
            "title": "Insurance cover must be at least 110% of CIF/CIP value in credit currency",
            "description": f"Insurance coverage ({sc.ins_amount:,.2f}) is below 110% minimum ({min_req:,.2f}).",
            "severity": "critical",
            "rule_reference": "UCP 600 Art. 28(f)(ii), Art. 28(a)",
            "expected_value": f">= {min_req:,.2f} (110% default of {sc.invoice_total_amount:,.2f})",
            "actual_value": f"{sc.ins_amount:,.2f}",
            "difference": f"Under-insured by {(min_req - sc.ins_amount):,.2f}.",
            "related_documents": [{"document_id": ins_doc_id, "filename": ins_fn}, {"document_id": inv_doc_id, "filename": inv_fn}],
            "related_fields": ["insured_amount", "total_amount"],
            "suggested_action": "Increase insurance coverage to at least 110% of CIF/CIP value per UCP 600 Article 28(f)(ii).",
        }
        cross_ev = [
            {
                "document_id": ins_doc_id, "filename": ins_fn, "document_type": "insurance_certificate", "field": "insured_amount",
                "raw_value": f"{sc.ins_currency} {sc.ins_amount:,.2f}", "normalized_value": f"{sc.ins_amount:.2f}",
                "page": 1, "evidence_text": f"Sum Insured: {sc.ins_currency} {sc.ins_amount:,.2f}",
                "bounding_box": [180.0, 260.0, 340.0, 274.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.95,
            },
            {
                "document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "field": "total_amount",
                "raw_value": f"{sc.invoice_currency} {sc.invoice_total_amount:,.2f}", "normalized_value": f"{sc.invoice_total_amount:.2f}",
                "page": 1, "evidence_text": f"Total Amount: {sc.invoice_currency} {sc.invoice_total_amount:,.2f}",
                "bounding_box": [180.0, 310.0, 350.0, 324.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.96,
            },
        ]
        rag_hits = rag.hybrid_search("insurance coverage 110% CIF CIP UCP 600 Article 28", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The Marine Insurance Certificate ({ins_fn}) provides coverage of {sc.ins_currency} {sc.ins_amount:,.2f}, "
            f"which is less than the mandatory 110% minimum ({sc.currency} {min_req:,.2f}) calculated against the commercial invoice value "
            f"({sc.invoice_currency} {sc.invoice_total_amount:,.2f} in {inv_fn})."
        )
        action = "Obtain an endorsement or reissued insurance certificate increasing the sum insured to at least 110% of the CIF/CIP invoice value."
        conclusive = True
        unc_notes = None
        conf = 0.94

    elif variant == "currency_mismatch":
        finding = {
            "finding_id": finding_id,
            "category": "financial",
            "title": "Invoice currency must match LC currency",
            "description": f"Invoice in {sc.invoice_currency}, LC requires {sc.currency}.",
            "severity": "high",
            "rule_reference": "UCP 600 Art. 18(b); LC currency condition",
            "expected_value": sc.currency,
            "actual_value": sc.invoice_currency,
            "difference": f"Invoice in {sc.invoice_currency}, LC requires {sc.currency}.",
            "related_documents": [{"document_id": inv_doc_id, "filename": inv_fn}, {"document_id": lc_doc_id, "filename": lc_fn}],
            "related_fields": ["currency"],
            "suggested_action": "Re-issue the commercial invoice in the LC currency, or obtain an LC amendment.",
        }
        cross_ev = [
            {
                "document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "field": "currency",
                "raw_value": sc.currency, "normalized_value": sc.currency,
                "page": 1, "evidence_text": f"Credit Amount: {sc.currency} {sc.lc_amount:,.2f}",
                "bounding_box": [180.0, 220.0, 340.0, 234.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.97,
            },
            {
                "document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "field": "currency",
                "raw_value": sc.invoice_currency, "normalized_value": sc.invoice_currency,
                "page": 1, "evidence_text": f"Currency: {sc.invoice_currency}",
                "bounding_box": [180.0, 330.0, 280.0, 344.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.95,
            },
        ]
        rag_hits = rag.hybrid_search("commercial invoice same currency as credit UCP 600 Article 18", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The commercial invoice ({inv_fn}) is denominated in {sc.invoice_currency}, whereas the Letter of Credit ({lc_fn}) "
            f"is issued in {sc.currency}. Under {chosen['regulation']} {chosen['article']} (sub-article a(iii)), a commercial invoice must be made out in the same currency as the credit."
        )
        action = "Request a corrected commercial invoice issued in the credit currency, or seek an LC currency amendment from the issuing bank."
        conclusive = True
        unc_notes = None
        conf = 0.95

    elif variant == "port_mismatch":
        alt_pol = sc.injected_notes.get("bl_port_of_loading_override", "NHAVA SHEVA, INDIA")
        finding = {
            "finding_id": finding_id,
            "category": "shipment",
            "title": "B/L ports of loading/discharge must match LC",
            "description": f"Port of loading mismatch: LC requires {sc.port_of_loading}, B/L shows {alt_pol}.",
            "severity": "high",
            "rule_reference": "UCP 600 Art. 20(a)(iii); LC condition — ports of loading/discharge",
            "expected_value": sc.port_of_loading,
            "actual_value": alt_pol,
            "difference": f"Port of loading mismatch: LC requires {sc.port_of_loading}, B/L shows {alt_pol}.",
            "related_documents": [{"document_id": lc_doc_id, "filename": lc_fn}, {"document_id": bl_doc_id, "filename": bl_fn}],
            "related_fields": ["port_of_loading"],
            "suggested_action": "Ensure B/L indicates the port of loading stipulated in the LC.",
        }
        cross_ev = [
            {
                "document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "field": "port_of_loading",
                "raw_value": sc.port_of_loading, "normalized_value": sc.port_of_loading.lower(),
                "page": 1, "evidence_text": f"Port of Loading: {sc.port_of_loading}",
                "bounding_box": [180.0, 265.0, 380.0, 279.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.94,
            },
            {
                "document_id": bl_doc_id, "filename": bl_fn, "document_type": "bill_of_lading", "field": "port_of_loading",
                "raw_value": alt_pol, "normalized_value": alt_pol.lower(),
                "page": 1, "evidence_text": f"Port of Loading: {alt_pol}",
                "bounding_box": [180.0, 310.0, 370.0, 324.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.94,
            },
        ]
        rag_hits = rag.hybrid_search("bill of lading port of loading port of discharge UCP 600 Article 20", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The Letter of Credit ({lc_fn}) stipulates shipment from {sc.port_of_loading}, while the Bill of Lading ({bl_fn}) "
            f"shows Port of Loading as {alt_pol}. Under {chosen['regulation']} {chosen['article']}, the bill of lading must indicate shipment from the port of loading stated in the credit."
        )
        action = "Verify whether transhipment/feeder routing applies under Article 20(b)-(c); otherwise obtain an LC amendment or corrected Bill of Lading."
        conclusive = True
        unc_notes = None
        conf = 0.93

    elif variant == "goods_description_mismatch":
        finding = {
            "finding_id": finding_id,
            "category": "goods",
            "title": "Invoice goods description must correspond with LC",
            "description": f"Goods description mismatch between LC and {inv_fn}.",
            "severity": "high",
            "rule_reference": "UCP 600 Art. 18(c)",
            "expected_value": sc.goods_description,
            "actual_value": sc.invoice_goods_description,
            "difference": "semantic similarity only 0.24",
            "related_documents": [{"document_id": lc_doc_id, "filename": lc_fn}, {"document_id": inv_doc_id, "filename": inv_fn}],
            "related_fields": ["goods_description"],
            "suggested_action": "Re-issue the invoice with a description that corresponds to the credit.",
        }
        cross_ev = [
            {
                "document_id": lc_doc_id, "filename": lc_fn, "document_type": "lc", "field": "goods_description",
                "raw_value": sc.goods_description, "normalized_value": sc.goods_description.lower(),
                "page": 1, "evidence_text": f"Description of Goods: {sc.goods_description}",
                "bounding_box": [180.0, 340.0, 480.0, 354.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.92,
            },
            {
                "document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "field": "goods_description",
                "raw_value": sc.invoice_goods_description, "normalized_value": sc.invoice_goods_description.lower(),
                "page": 1, "evidence_text": f"Description of Goods: {sc.invoice_goods_description}",
                "bounding_box": [180.0, 260.0, 470.0, 274.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.92,
            },
        ]
        rag_hits = rag.hybrid_search("commercial invoice description of goods correspond with credit UCP 600 Article 18", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The goods description in the Commercial Invoice ({inv_fn}: '{sc.invoice_goods_description}') does not correspond "
            f"with the description stipulated in the Letter of Credit ({lc_fn}: '{sc.goods_description}'). "
            f"Under {chosen['regulation']} {chosen['article']}, commercial invoice descriptions must correspond with the credit."
        )
        action = "Request a reissued Commercial Invoice whose goods description strictly corresponds with LC Field 45A."
        conclusive = True
        unc_notes = None
        conf = 0.92

    elif variant == "packing_weight_discrepancy":
        finding = {
            "finding_id": finding_id,
            "category": "goods",
            "title": "Gross weight must not be less than net weight",
            "description": f"Gross weight ({sc.pl_gross_weight}) is lower than net weight ({sc.pl_net_weight}).",
            "severity": "high",
            "rule_reference": "ISBP 821 — packing list weight consistency",
            "expected_value": f"gross >= net ({sc.pl_net_weight})",
            "actual_value": f"gross {sc.pl_gross_weight} < net {sc.pl_net_weight}",
            "difference": "Gross weight is lower than net weight — physically inconsistent.",
            "related_documents": [{"document_id": pl_doc_id, "filename": pl_fn}],
            "related_fields": ["gross_weight", "net_weight"],
            "suggested_action": "Recalculate gross/net weights; the packing list must be corrected before presentation.",
        }
        cross_ev = [
            {
                "document_id": pl_doc_id, "filename": pl_fn, "document_type": "packing_list", "field": "gross_weight",
                "raw_value": f"{sc.pl_gross_weight:,.2f} KGS", "normalized_value": f"{sc.pl_gross_weight:.2f}",
                "page": 1, "evidence_text": f"Gross Weight: {sc.pl_gross_weight:,.2f} KGS",
                "bounding_box": [180.0, 310.0, 330.0, 324.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.94,
            },
            {
                "document_id": pl_doc_id, "filename": pl_fn, "document_type": "packing_list", "field": "net_weight",
                "raw_value": f"{sc.pl_net_weight:,.2f} KGS", "normalized_value": f"{sc.pl_net_weight:.2f}",
                "page": 1, "evidence_text": f"Net Weight: {sc.pl_net_weight:,.2f} KGS",
                "bounding_box": [180.0, 330.0, 330.0, 344.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.94,
            },
        ]
        rag_hits = rag.hybrid_search("packing list gross and net weight ISBP 821", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The Packing List ({pl_fn}) reports Gross Weight ({sc.pl_gross_weight:,.2f} KGS) lower than Net Weight "
            f"({sc.pl_net_weight:,.2f} KGS), which is physically impossible and creates an internal data conflict under UCP 600 Art. 14(d) and {chosen['regulation']} {chosen['article']}."
        )
        action = "Obtain a corrected Packing List reconciling gross weight (cargo plus packaging) and net weight across all shipping documents."
        conclusive = True
        unc_notes = None
        conf = 0.94

    else:
        # Inconclusive / missing-evidence case
        finding = {
            "finding_id": finding_id,
            "category": "required_field",
            "title": f"Missing Total quantity in {pl_fn}",
            "description": f"The extraction engine could not locate 'Total quantity' in {pl_fn}.",
            "severity": "low",
            "rule_reference": "UCP 600 Art. 14(a) — data not stated can be in any form; examiner discretion",
            "expected_value": "Total quantity",
            "actual_value": "(missing)",
            "difference": "field not found",
            "related_documents": [{"document_id": pl_doc_id, "filename": pl_fn}],
            "related_fields": ["total_quantity"],
            "suggested_action": "Enter the Total quantity manually on the Extraction tab, or confirm it is genuinely absent.",
        }
        cross_ev = [
            {
                "document_id": inv_doc_id, "filename": inv_fn, "document_type": "commercial_invoice", "field": "quantity",
                "raw_value": f"{int(sc.invoice_quantity):,} {sc.unit}", "normalized_value": str(sc.invoice_quantity),
                "page": 1, "evidence_text": f"Quantity: {int(sc.invoice_quantity):,} {sc.unit}",
                "bounding_box": [180.0, 280.0, 320.0, 294.0], "extraction_method": "heuristic",
                "is_valid": True, "validation_status": "verified", "disagreement_notes": None, "confidence": 0.93,
            }
        ]
        rag_hits = rag.hybrid_search("standard for examination of documents UCP 600 Article 14", top_k=3)
        chosen = rag_hits[0]
        exp_text = (
            f"The deterministic extraction engine did not locate a `total_quantity` field on Packing List {pl_fn}, "
            f"so cross-document quantity reconciliation against Commercial Invoice {inv_fn} ({int(sc.invoice_quantity):,} {sc.unit}) cannot be completed automatically."
        )
        action = f"Manually inspect {pl_fn} to verify whether total quantity is stated in an unextracted table or omitted, and enter it on the Extraction tab if present."
        conclusive = False
        unc_notes = f"No extracted `total_quantity` record exists for {pl_fn}; cannot confirm whether the field is absent from the physical document or missed by extraction."
        conf = 0.42

        ev_items = [
            EvidenceItem(
                document_id=e["document_id"],
                filename=e["filename"],
                page=e["page"],
                field=e["field"],
                value=e["normalized_value"],
                evidence_text=e["evidence_text"],
                is_verified=True,
            )
            for e in cross_ev
        ]
        ref = RegulatoryReference(
            regulation=chosen["regulation"],
            article=chosen["article"],
            title=chosen["title"],
            citation_text=chosen["content"],
            chunk_id=chosen["chunk_id"],
            relevance_score=chosen["score"],
            is_verified=True,
        )
        inp = {
            "finding": finding,
            "presentation_documents": pres_docs,
            "cross_document_evidence": cross_ev,
            "retrieved_regulatory_rules": rag_hits,
        }
        out = DiscrepancyInvestigationResult(
            discrepancy_id=finding_id,
            discrepancy_type=finding["category"],
            severity=finding["severity"],
            explanation=exp_text,
            affected_documents=[pl_fn, inv_fn],
            affected_fields=["total_quantity", "quantity"],
            evidence=ev_items,
            relevant_reference=ref,
            suggested_review_action=action,
            uncertainty_notes=unc_notes,
            confidence_score=conf,
            is_conclusive=conclusive,
            confidence_explanation=None,
        )
        return inp, out

    ev_items = [
        EvidenceItem(
            document_id=e["document_id"],
            filename=e["filename"],
            page=e["page"],
            field=e["field"],
            value=e["normalized_value"],
            evidence_text=e["evidence_text"],
            is_verified=True,
        )
        for e in cross_ev
    ]
    ref = RegulatoryReference(
        regulation=chosen["regulation"],
        article=chosen["article"],
        title=chosen["title"],
        citation_text=chosen["content"],
        chunk_id=chosen["chunk_id"],
        relevance_score=chosen["score"],
        is_verified=True,
    )
    inp = {
        "finding": finding,
        "presentation_documents": pres_docs,
        "cross_document_evidence": cross_ev,
        "retrieved_regulatory_rules": rag_hits,
    }
    out = DiscrepancyInvestigationResult(
        discrepancy_id=finding_id,
        discrepancy_type=finding["category"],
        severity=finding["severity"],
        explanation=exp_text,
        affected_documents=[d["filename"] for d in finding["related_documents"]],
        affected_fields=finding["related_fields"],
        evidence=ev_items,
        relevant_reference=ref,
        suggested_review_action=action,
        uncertainty_notes=unc_notes,
        confidence_score=conf,
        is_conclusive=conclusive,
        confidence_explanation=None,
    )
    return inp, out


def generate_investigation_sample(
    *,
    sample_id: str,
    sc: PresentationScenario,
    variant: str,
    split: str,
    seed: int,
) -> Dict[str, Any]:
    inp, out = _build_investigation_case(sc, variant, seed)
    meta = SampleMetadata(
        sample_id=sample_id,
        task_type="investigation",
        document_type="multi_document",
        source_type="structured_audit_context",
        synthetic_or_real="synthetic",
        verification_status="verified",
        scenario_id=sc.scenario_id,
        scenario_family=sc.scenario_family,
        template_id=sc.template_id,
        split=split,
        generation_seed=seed,
    )
    return _make_sample(
        sample_id=sample_id,
        system_prompt=SYSTEM_PROMPT_INVESTIGATION,
        user_content=json.dumps(inp, ensure_ascii=False, indent=2),
        assistant_payload=out.model_dump(),
        meta=meta,
    )


# ---------------------------------------------------------------------------
# Dataset D: Edge-Case Document Classification
# ---------------------------------------------------------------------------

_OTHER_TEXTS = [
    ("Covering Schedule / Presentation Memo", "COVERING SCHEDULE\nDate: 2026-05-12\nTo: Trade Operations Dept\nEnclosed please find documents under our collection reference COL-88219 for negotiation at sight. Please credit proceeds to account 00419283."),
    ("Customs Export Declaration", "CUSTOMS EXPORT DECLARATION FORM C-12\nDeclarant: CHITTAGONG PORT CLEARING AGENCY\nHS Code: 6109.10\nFOB Value: USD 65,000.00\nCustoms Officer Stamp & Clearance Date: 2026-04-18"),
    ("Bill of Exchange / Draft", "BILL OF EXCHANGE\nFor USD 125,000.00\nAt SIGHT of this FIRST of Exchange (Second unpaid) pay to the order of EASTERN BANK PLC the sum of One Hundred Twenty-Five Thousand US Dollars only."),
    ("Warehouse Receipt", "BONDED WAREHOUSE RECEIPT NO. WH-4491\nDepositor: BENGAL KNITWEAR MILLS PLC\nStorage Bay: B-14\nPackages Stored: 500 Cartons\nCondition on Receipt: Dry and intact."),
]


def generate_classification_sample(
    *,
    sample_id: str,
    sc: PresentationScenario,
    doc_type: str,
    edge_mode: str,
    split: str,
    seed: int,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    if doc_type == "other":
        kind_label, text = rng.choice(_OTHER_TEXTS)
        if edge_mode == "ocr_noisy":
            text = inject_ocr_noise(text, rng, severity="heavy")
        filename = rng.choice(["scan_0019.pdf", "attachment_3.pdf", "document.pdf"])
        out = ClassificationOutput(
            document_type="other",
            confidence=0.88 if edge_mode != "ocr_noisy" else 0.58,
            classification_status="confirmed" if edge_mode != "ocr_noisy" else "needs_review",
            reasoning=f"Document appears to be a {kind_label}, which is not one of the 7 core TradeLoom presentation schemas.",
        )
        src_type = "ocr_text" if edge_mode == "ocr_noisy" else "digital_pdf_text"
    else:
        rendered = render_document(sc, doc_type, rng, ocr_mode="heavy" if edge_mode == "ocr_noisy" else "mild")
        raw_text = _format_pages_plain(rendered.pages)
        # Strip explicit title lines to simulate headerless / cropped / misleading-filename edge cases
        lines = raw_text.splitlines()
        if edge_mode in ("headerless", "misleading_filename"):
            title_words = ("LETTER OF CREDIT", "COMMERCIAL INVOICE", "PACKING LIST", "BILL OF LADING", "CERTIFICATE OF ORIGIN", "INSURANCE CERTIFICATE", "INSPECTION CERTIFICATE")
            lines = [ln for ln in lines if not any(w in ln.upper() for w in title_words)]
        if edge_mode == "truncated":
            lines = lines[: max(5, len(lines) // 3)]
        text = "\n".join(lines)
        filename = "invoice_scan.pdf" if (edge_mode == "misleading_filename" and doc_type != "commercial_invoice") else "scan_upload.pdf"

        if edge_mode == "truncated" or edge_mode == "ocr_noisy":
            conf = 0.68 if edge_mode == "truncated" else 0.78
        else:
            conf = 0.89
        status_val = "confirmed" if conf >= 0.75 else "needs_review"
        out = ClassificationOutput(
            document_type=doc_type,
            confidence=conf,
            classification_status=status_val,
            reasoning=f"Classified as '{doc_type}' based on domain field cues ({edge_mode}); filename ignored when conflicting or generic.",
        )
        src_type = "ocr_text"

    user_content = f"Filename: {filename}\n\nDocument text:\n<<<\n{text}\n>>>"
    meta = SampleMetadata(
        sample_id=sample_id,
        task_type="classification",
        document_type=doc_type,
        source_type=src_type,
        synthetic_or_real="synthetic",
        verification_status="verified",
        scenario_id=sc.scenario_id,
        scenario_family=sc.scenario_family,
        template_id=sc.template_id,
        split=split,
        generation_seed=seed,
    )
    return _make_sample(
        sample_id=sample_id,
        system_prompt=SYSTEM_PROMPT_CLASSIFICATION,
        user_content=user_content,
        assistant_payload=out.model_dump(),
        meta=meta,
    )


# ---------------------------------------------------------------------------
# Dataset E: Missing Information & Uncertainty
# ---------------------------------------------------------------------------

def generate_uncertainty_sample(
    *,
    sample_id: str,
    sc: PresentationScenario,
    pattern: str,
    split: str,
    seed: int,
) -> Dict[str, Any]:
    rng = random.Random(seed)

    if pattern == "missing_required_extraction":
        doc_type = rng.choice(["lc", "commercial_invoice", "bill_of_lading"])
        omits = {"amount", "expiry_date", "tolerance"} if doc_type == "lc" else (
            {"total_amount", "currency", "incoterms"} if doc_type == "commercial_invoice" else {"shipped_on_board_date", "vessel", "voyage_number"}
        )
        rendered = render_document(sc, doc_type, rng, omit_fields=omits, ocr_mode=None)
        schema_cls = SCHEMA_REGISTRY[doc_type]["model"]
        out_dict = schema_cls.model_validate(rendered.ground_truth_schema).model_dump(mode="json")
        user_content = (
            f"Document type: {doc_type} ({DOC_TYPE_LABELS[doc_type]})\n"
            f"Target fields: {json.dumps(list(schema_cls.model_fields.keys()))}\n\n"
            f"Document text:\n<<<\n{_format_pages_plain(rendered.pages)}\n>>>"
        )
        meta = SampleMetadata(
            sample_id=sample_id, task_type="uncertainty", underlying_task="extraction",
            document_type=doc_type, source_type="digital_pdf_text", synthetic_or_real="synthetic",
            verification_status="verified", scenario_id=sc.scenario_id, scenario_family="missing_unreadable_fields",
            template_id=sc.template_id, split=split, generation_seed=seed,
        )
        return _make_sample(sample_id=sample_id, system_prompt=SYSTEM_PROMPT_EXTRACTION, user_content=user_content, assistant_payload=out_dict, meta=meta)

    if pattern == "unreadable_or_absent_evidence":
        doc_type = rng.choice(["commercial_invoice", "packing_list", "insurance_certificate"])
        omits = {"total_amount", "unit_price"} if doc_type == "commercial_invoice" else (
            {"gross_weight", "net_weight"} if doc_type == "packing_list" else {"insured_amount", "effective_date"}
        )
        rendered = render_document(sc, doc_type, rng, omit_fields=omits, ocr_mode="heavy")
        grounded = _ground_rendered_fields(rendered, include_spatial_blocks=False)
        payload = EvidenceGroundingOutput(document_type=doc_type, fields=grounded).model_dump()
        user_content = (
            f"Document type: {doc_type} ({DOC_TYPE_LABELS[doc_type]})\n"
            f"Spatial blocks provided: no\n"
            f"Target fields: {json.dumps([g.field_name for g in grounded])}\n\n"
            f"Document content:\n<<<\n{_format_pages_plain(rendered.pages)}\n>>>"
        )
        meta = SampleMetadata(
            sample_id=sample_id, task_type="uncertainty", underlying_task="evidence",
            document_type=doc_type, source_type="ocr_text", synthetic_or_real="synthetic",
            verification_status="verified", scenario_id=sc.scenario_id, scenario_family="missing_unreadable_fields",
            template_id=sc.template_id, split=split, generation_seed=seed,
        )
        return _make_sample(sample_id=sample_id, system_prompt=SYSTEM_PROMPT_EVIDENCE, user_content=user_content, assistant_payload=payload, meta=meta)

    if pattern == "conflicting_values_evidence":
        # Create an invoice page with two conflicting Total Amount lines and teach needs_review
        p_text = (
            f"COMMERCIAL INVOICE\n"
            f"Invoice No: {sc.invoice_number}\n"
            f"LC Reference: {sc.lc_number}\n"
            f"Exporter: {sc.beneficiary}\n"
            f"Buyer: {sc.applicant}\n"
            f"Subtotal Amount: {sc.currency} {sc.lc_amount:,.2f}\n"
            f"Total Amount: {sc.currency} {(sc.lc_amount + Decimal('1500.00')):,.2f}\n"
            f"Amended Total Amount (Handwritten): {sc.currency} {sc.lc_amount:,.2f}"
        )
        pages = [PageData(page_number=1, text=p_text)]
        fields = [
            GroundedFieldOutput(
                field_name="invoice_number", original_value=sc.invoice_number,
                normalized_value=_normalize_for_field("invoice_number", sc.invoice_number),
                evidence_text=f"Invoice No: {sc.invoice_number}", page_number=1, bounding_box=None,
                validation_status="verified", confidence=0.95, uncertainty_reason=None,
            ),
            GroundedFieldOutput(
                field_name="total_amount",
                original_value=f"{sc.currency} {(sc.lc_amount + Decimal('1500.00')):,.2f}",
                normalized_value=str((sc.lc_amount + Decimal("1500.00")).quantize(Decimal("0.01"))),
                evidence_text=f"Total Amount: {sc.currency} {(sc.lc_amount + Decimal('1500.00')):,.2f}",
                page_number=1, bounding_box=None, validation_status="needs_review", confidence=0.52,
                uncertainty_reason="Multiple conflicting total amount values appear on page 1 (typed total vs handwritten amended total); human verification required.",
            ),
        ]
        payload = EvidenceGroundingOutput(document_type="commercial_invoice", fields=fields).model_dump()
        user_content = (
            f"Document type: commercial_invoice (Commercial Invoice)\n"
            f"Spatial blocks provided: no\n"
            f"Target fields: {json.dumps(['invoice_number', 'total_amount'])}\n\n"
            f"Document content:\n<<<\n{_format_pages_plain(pages)}\n>>>"
        )
        meta = SampleMetadata(
            sample_id=sample_id, task_type="uncertainty", underlying_task="evidence",
            document_type="commercial_invoice", source_type="ocr_text", synthetic_or_real="synthetic",
            verification_status="needs_review", scenario_id=sc.scenario_id, scenario_family="ambiguous_ocr_values",
            template_id=sc.template_id, split=split, generation_seed=seed,
        )
        return _make_sample(sample_id=sample_id, system_prompt=SYSTEM_PROMPT_EVIDENCE, user_content=user_content, assistant_payload=payload, meta=meta)

    if pattern == "inconclusive_investigation":
        return_sample = generate_investigation_sample(sample_id=sample_id, sc=sc, variant="inconclusive_missing_evidence", split=split, seed=seed)
        return_sample["metadata"]["task_type"] = "uncertainty"
        return_sample["metadata"]["underlying_task"] = "investigation"
        return_sample["metadata"]["scenario_family"] = "missing_unreadable_fields"
        return return_sample

    # corrupted_unknown_classification
    corrupt_templates = [
        f"### [OCR SCAN CORRUPTED — REF {sc.po_reference}] ###\n0x9F ?? L/C? INV?? {sc.issue_date.year}-__-__\n...unreadable watermark across center page...\nAmount: [ILLEGIBLE]",
        f"=== FAX TRANSMISSION ERROR (PAGE 1/1, ID {sc.lc_number[-4:]}) ===\n[BLACKOUT REGION]\n...smeared toner lines...\nShipment: ???? / Date: __/__/{sc.issue_date.year}",
        f"[LOW DPI SCAN 72DPI — {sc.beneficiary.split()[0]} ARCHIVE]\n|||| |||| ____ ???\nDOCUMENT HEADER TORN OFF\nTotal: *** REDACTED ***",
        f"*** BLANK / SKEWED SCAN ({sc.invoice_number[-4:]}) ***\n...vertical streak noise...\nSigned: [UNREADABLE STAMP]",
    ]
    garbled = corrupt_templates[seed % len(corrupt_templates)]
    out = ClassificationOutput(
        document_type="other",
        confidence=0.20,
        classification_status="needs_review",
        reasoning="OCR text is severely corrupted and lacks reliable identifying headers or structured fields; classified as 'other' with manual review required.",
    )
    meta = SampleMetadata(
        sample_id=sample_id, task_type="uncertainty", underlying_task="classification",
        document_type="other", source_type="ocr_text", synthetic_or_real="synthetic",
        verification_status="needs_review", scenario_id=sc.scenario_id, scenario_family="missing_unreadable_fields",
        template_id=sc.template_id, split=split, generation_seed=seed,
    )
    return _make_sample(
        sample_id=sample_id,
        system_prompt=SYSTEM_PROMPT_CLASSIFICATION,
        user_content=f"Filename: scan_corrupt_{seed}.pdf\n\nDocument text:\n<<<\n{garbled}\n>>>",
        assistant_payload=out.model_dump(),
        meta=meta,
    )
