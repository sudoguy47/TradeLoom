# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""AI and deterministic document extraction engine.

Strategy:
  1. Native PyMuPDF spatial extraction (fast, rich path with text blocks, words, tables).
  2. Per-page scanned detection -> RapidOCR-ONNXRuntime with OpenCV preprocessing.
  3. Dedicated typed extractors for all 7 trade finance document types:
     - Letter of Credit (SWIFT MT700 + narrative)
     - Commercial Invoice (line items table + arithmetic validation)
     - Packing List (cartons, weights, shipping marks)
     - Bill of Lading (shipped-on-board dates, clean/claused notations, ports)
     - Certificate of Origin (issuing chamber, origin criteria)
     - Insurance Certificate (ICC clauses, coverage amounts, effective dates)
     - Inspection Certificate (conformity statements, inspector, results)
  4. When LLM provider is configured, LLM pass refines/fills fields with strict
     Pydantic validation and source text verification (never overwriting deterministic values).
"""
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf

from ..config import get_settings
from .document_ai.dispatcher import DocumentExtractionDispatcher
from .document_ai.evidence import ground_value_in_pages, validate_field_evidence
from .document_ai.extractors.common import parse_date_value
from .document_ai.ocr_engine import get_ocr_engine
from .document_ai.pdf_reader import PageData, PDFReader
from .document_ai.schemas import (
    BillOfLadingSchema,
    CertificateOfOriginSchema,
    InspectionCertificateSchema,
    InsuranceCertificateSchema,
    InvoiceSchema,
    LCSchema,
    PackingListSchema,
)
from .normalization import (
    normalize_currency,
    normalize_goods,
    normalize_lc_reference,
    normalize_name,
    normalize_port,
    parse_amount,
)

logger = logging.getLogger("tradeloom.extraction")
settings = get_settings()

DOC_TYPE_LABELS = {
    "lc": "Letter of Credit",
    "commercial_invoice": "Commercial Invoice",
    "packing_list": "Packing List",
    "bill_of_lading": "Bill of Lading",
    "certificate_of_origin": "Certificate of Origin",
    "insurance_certificate": "Insurance Certificate",
    "inspection_certificate": "Inspection Certificate",
    "other": "Other",
}


@dataclass
class PageText:
    page: int
    text: str
    blocks: list[dict] = field(default_factory=list)
    tables: list[Any] = field(default_factory=list)
    is_scanned: bool = False
    extraction_method: str = "pymupdf_text"
    ocr_boxes: list[Any] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0


def _to_page_datas(pages: list[PageText]) -> list[PageData]:
    return [
        PageData(
            page_number=p.page,
            text=p.text,
            blocks=getattr(p, "blocks", []),
            tables=getattr(p, "tables", []),
            is_scanned=getattr(p, "is_scanned", False),
            extraction_method=getattr(p, "extraction_method", "pymupdf_text"),
            ocr_boxes=getattr(p, "ocr_boxes", []),
            width=getattr(p, "width", 0.0),
            height=getattr(p, "height", 0.0),
        )
        for p in pages
    ]


_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def extract_pages(path: str) -> list[PageText]:
    """
    Extract structured text per page with per-page scanned detection & RapidOCR fallback.
    Supports both PDF files and raster image uploads (PNG/JPG/TIFF).
    """
    ext = Path(path).suffix.lower()
    if ext in _IMAGE_EXTENSIONS:
        try:
            from PIL import Image

            with Image.open(path) as img:
                w, h = img.size
                ocr_engine = get_ocr_engine("rapidocr")
                ocr_boxes = ocr_engine.process_image(img, page_number=1)
            ocr_text = "\n".join(b.text for b in ocr_boxes)
            blocks = [
                {"bbox": b.bbox, "text": b.text, "confidence": b.confidence}
                for b in ocr_boxes
            ]
            return [
                PageText(
                    page=1,
                    text=ocr_text,
                    blocks=blocks,
                    is_scanned=True,
                    extraction_method=ocr_boxes[0].engine_name if ocr_boxes else "rapidocr_onnx",
                    ocr_boxes=ocr_boxes,
                    width=float(w),
                    height=float(h),
                )
            ]
        except Exception as e:
            logger.error("Failed to OCR image %s: %s", path, e)
            return []

    reader = PDFReader()
    try:
        page_datas = reader.read_document(path, run_ocr_if_scanned=True)
        pages: list[PageText] = []
        for p in page_datas:
            pages.append(
                PageText(
                    page=p.page_number,
                    text=p.text,
                    blocks=p.blocks,
                    tables=p.tables,
                    is_scanned=p.is_scanned,
                    extraction_method=p.extraction_method,
                    ocr_boxes=p.ocr_boxes,
                    width=p.width,
                    height=p.height,
                )
            )
        return pages
    except Exception as e:
        logger.error("Failed to extract pages from %s: %s", path, e)
        # Fallback to direct PyMuPDF open if reader encountered unexpected file
        try:
            doc = pymupdf.open(path)
            pages = []
            for i, page in enumerate(doc):
                pages.append(PageText(page=i + 1, text=page.get_text("text") or ""))
            doc.close()
            return pages
        except Exception:
            return []


def inspect_pdf(path: str) -> dict:
    """Validate a PDF: page count, encryption, corruption, and scanned status."""
    reader = PDFReader()
    try:
        return reader.inspect_file(path)
    except ValueError:
        # Validation failures (encrypted / over page limit) must not fall
        # through to the lenient fallback below.
        raise
    except Exception:
        # Fallback validation
        doc = pymupdf.open(path)
        try:
            if doc.needs_pass or doc.is_encrypted:
                raise ValueError("Password-protected PDFs are not accepted")
            page_count = len(doc)
            if page_count < 1:
                raise ValueError("PDF has no pages")
            if settings.MAX_PAGES and page_count > settings.MAX_PAGES:
                raise ValueError(f"PDF exceeds the {settings.MAX_PAGES}-page limit.")
            text_chars = sum(len(p.get_text("text") or "") for p in doc)
            return {
                "page_count": page_count,
                "text_chars": text_chars,
                "is_scanned": text_chars < 40,
            }
        finally:
            doc.close()


def classify_document(text: str, filename: str = "") -> tuple[str, float]:
    """
    Classify a document into one of the 7 supported trade finance types or 'other'.
    Checks strong text content signals across all types before falling back to
    word/token-bounded filename heuristics to avoid substring false positives.
    """
    t = text.lower()
    stem = Path(filename).stem.lower() if filename else ""
    fn_tokens = set(re.split(r"[^a-z0-9]+", stem)) - {""}

    # Pass 1: Authoritative document-content signals across all 7 supported types
    if ":20:" in text or ":31c:" in t or ":45a:" in t or "irrevocable documentary credit" in t or "form of documentary credit" in t:
        return "lc", 0.98
    if "letter of credit" in t or "documentary credit" in t or "swift mt700" in t:
        return "lc", 0.95

    if (
        "bill of lading" in t
        or "ocean bill of lading" in t
        or "multimodal transport document" in t
        or ("shipped on board" in t and "port of loading" in t)
    ):
        return "bill_of_lading", 0.96

    if (
        "commercial invoice" in t
        or "tax invoice" in t
        or "proforma invoice" in t
        or ("invoice no" in t and ("unit price" in t or "total amount" in t))
    ):
        return "commercial_invoice", 0.95

    if "packing list" in t or "carton no" in t or ("gross weight" in t and "net weight" in t and "packages" in t):
        return "packing_list", 0.95

    if "certificate of origin" in t or ("country of origin" in t and "chamber of commerce" in t):
        return "certificate_of_origin", 0.95

    if "insurance certificate" in t or "policy of insurance" in t or "institute cargo clauses" in t or "sum insured" in t:
        return "insurance_certificate", 0.95

    if (
        "inspection certificate" in t
        or "certificate of inspection" in t
        or "quality certificate" in t
        or ("sgs" in t and "conformity" in t)
    ):
        return "inspection_certificate", 0.95

    # Pass 2: Token-bounded filename fallback (guards against substrings like 'welcome', 'sample', 'cookbook')
    if fn_tokens & {"lc", "mt700"} or "letter_of_credit" in stem:
        return "lc", 0.85
    if fn_tokens & {"bl", "lading"} or re.search(r"(?:^|[^a-z0-9])b_l(?:$|[^a-z0-9])", stem):
        return "bill_of_lading", 0.88
    if fn_tokens & {"invoice", "inv"}:
        return "commercial_invoice", 0.88
    if fn_tokens & {"packing", "pl"}:
        return "packing_list", 0.88
    if fn_tokens & {"origin", "coo"}:
        return "certificate_of_origin", 0.88
    if fn_tokens & {"insurance", "policy"}:
        return "insurance_certificate", 0.88
    if fn_tokens & {"inspection", "quality", "sgs"}:
        return "inspection_certificate", 0.88

    return "other", 0.30


def heuristic_extract(doc_type: str, pages: list[PageText]) -> list[dict]:
    """
    Run dedicated document-specific extraction on all 7 document types.
    Returns list of field dictionaries with provenance, normalized values, and bounding boxes.
    """
    if not pages:
        return []

    page_datas = _to_page_datas(pages)
    field_results = DocumentExtractionDispatcher.extract_fields(doc_type, page_datas)

    out: list[dict] = []
    for f in field_results:
        norm_src = f.raw_value if f.normalized_value is None else str(f.normalized_value)
        norm_val = _normalize_for_field(f.field, norm_src)
        disagreement = f.disagreement_notes if f.disagreement_notes is not None else f.discrepancy_notes

        ev_res = validate_field_evidence(
            field_name=f.field,
            raw_value=f.raw_value,
            normalized_value=norm_val,
            page_number=f.page,
            evidence_text=f.evidence_text or "",
            pages=page_datas,
            bbox=f.bbox,
        )

        if f.is_valid is False:
            validation_status = "invalid"
        elif f.validation_status is not None:
            validation_status = f.validation_status
        else:
            validation_status = ev_res.status

        evidence_out = ev_res.matched_evidence_text or (f.evidence_text or "")
        out.append({
            "field": f.field,
            "raw_value": f.raw_value,
            "normalized_value": norm_val,
            "confidence": f.confidence,
            "page": f.page,
            "bbox": f.bbox,
            "bounding_box": f.bbox,
            "evidence_text": evidence_out[:500],
            "extraction_method": f.extraction_method,
            "is_valid": f.is_valid,
            "validation_status": validation_status,
            "disagreement_notes": disagreement,
            "verification_status": "pending",
        })
    return out


# ---------------------------------------------------------------------------
# Structured LLM Extraction with Pydantic Validation & Evidence Grounding
# ---------------------------------------------------------------------------

_SCHEMA_MAP = {
    "lc": LCSchema,
    "commercial_invoice": InvoiceSchema,
    "packing_list": PackingListSchema,
    "bill_of_lading": BillOfLadingSchema,
    "certificate_of_origin": CertificateOfOriginSchema,
    "insurance_certificate": InsuranceCertificateSchema,
    "inspection_certificate": InspectionCertificateSchema,
}


SFT_EXTRACTION_SYSTEM_PROMPT = (
    "You are TradeLoom's trade finance document extraction engine. Extract fields from the single supplied document into STRICT JSON matching the target document schema named in the user message, and return nothing else. "
    "Rules: (1) Only include values actually present in the supplied page text; never guess, infer or fabricate. "
    "(2) For absent fields use null for Optional fields, \"\" for string fields and [] for list fields, exactly as in the target schema. "
    "(3) Preserve amounts and dates in the schema's representation (dates YYYY-MM-DD; amounts as numbers without currency symbols or thousands separators) and resolve obvious OCR homoglyphs (O/0, l/1) only where the surrounding label and format make the reading unambiguous; otherwise leave the field null/empty. "
    "(4) Do not add fields, evidence, commentary or regulatory conclusions. Extraction uncertainty is not a compliance conclusion."
)


def _llm_call(prompt: str, cfg, *, system_prompt: str = "") -> Optional[str]:
    from .model_gateway import GatewayRequest, ProviderCredential, canonical_provider, default_gateway

    prov = canonical_provider(getattr(cfg, "provider", "") or "")
    if not prov:
        return None
    cred = ProviderCredential(
        provider=prov,
        model=getattr(cfg, "model", "") or "",
        api_key=getattr(cfg, "api_key", "") or "",
        base_url=getattr(cfg, "base_url", "") or "",
        source=getattr(cfg, "source", "environment") or "environment",
        is_local=prov == "llama",
    )
    if not cred.configured:
        return None
    req = GatewayRequest(
        organization_id="",
        task_type="extraction",
        prompt=prompt,
        system_prompt=system_prompt,
        timeout_seconds=120.0 if prov == "llama" else 60.0,
    )
    res = default_gateway.execute(req, explicit_cred=cred)
    if not res.ok:
        raise RuntimeError(res.error or f"LLM provider {prov} failed")
    return res.text


def llm_extract(doc_type: str, pages: list[PageText], filename: str, config=None) -> list[dict]:
    """
    LLM refinement pass with strict Pydantic validation.
    Only fields grounded in the document text are accepted.
    """
    if config is None or not getattr(config, "configured", False):
        return []

    schema_cls = _SCHEMA_MAP.get(doc_type)
    if not schema_cls:
        return []

    full_text = "\n".join(f"--- page {p.page} ---\n{p.text}" for p in pages)[:24000]
    prov = (getattr(config, "provider", "") or "").strip().lower()
    target_fields = list(schema_cls.model_fields.keys())
    if prov in ("llama", "ollama"):
        sys_prompt = SFT_EXTRACTION_SYSTEM_PROMPT
        prompt = (
            f"Document type: {doc_type} ({DOC_TYPE_LABELS.get(doc_type, doc_type)})\n"
            f"Target fields: {json.dumps(target_fields)}\n\n"
            f"Document text:\n<<<\n{full_text}\n>>>"
        )
    else:
        sys_prompt = ""
        prompt = f"""You are a trade finance document extraction engine. Extract fields from this {DOC_TYPE_LABELS.get(doc_type, doc_type)}.
Return STRICT JSON: an object matching these fields: {target_fields}.
Only include fields actually present in the text below. Do not guess or invent values.
Document text:
<<<{full_text}>>>"""

    try:
        raw = _llm_call(prompt, config, system_prompt=sys_prompt)
        if not raw:
            return []
        raw = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        data = json.loads(raw)

        # Validate through Pydantic
        validated_obj = schema_cls.model_validate(data)
        page_datas = _to_page_datas(pages)
        out = []

        for field_name, value in validated_obj.model_dump().items():
            if value is None or value == "" or value == []:
                continue
            str_val = str(value).strip()
            norm_val = _normalize_for_field(field_name, str_val)
            grounded = ground_value_in_pages(field_name, str_val, page_datas, normalized_value=norm_val)
            if not grounded:
                continue  # Discard ungrounded hallucination

            out.append({
                "field": field_name,
                "raw_value": str_val,
                "normalized_value": norm_val,
                "confidence": 0.85 if grounded.status == "verified" else 0.65,
                "page": grounded.matched_page,
                "bbox": grounded.matched_bbox,
                "bounding_box": grounded.matched_bbox,
                "evidence_text": grounded.matched_evidence_text[:500],
                "verification_status": "pending" if grounded.status == "verified" else "needs_review",
                "extraction_method": "llm_grounded",
                "is_valid": None,
                "validation_status": grounded.status,
                "disagreement_notes": grounded.reason,
            })
        return out
    except Exception as e:
        logger.warning("LLM extraction failed for %s: %s", filename, e)
        return []


def _normalize_for_field(field_name: str, value: str) -> str:
    if field_name in ("issue_date", "expiry_date", "latest_shipment_date", "invoice_date", "packing_list_date", "shipped_on_board_date", "effective_date", "inspection_date"):
        return parse_date_value(value) or value
    if field_name in ("currency",):
        return normalize_currency(value)
    if field_name in ("applicant", "beneficiary", "exporter", "buyer", "shipper", "consignee", "notify_party", "insured_party", "inspection_agency", "issuing_bank", "advising_bank", "issuing_authority", "carrier"):
        return normalize_name(value)
    if field_name in ("port_of_loading", "port_of_discharge", "place_of_delivery", "place_of_receipt"):
        return normalize_port(value)
    if field_name in ("goods_description", "goods_inspected"):
        return normalize_goods(value)
    if field_name in ("lc_number", "lc_reference", "invoice_number", "invoice_reference", "po_reference", "bl_number", "packing_list_number", "certificate_number", "policy_number"):
        return normalize_lc_reference(value)
    if field_name in ("amount", "total_amount", "insured_amount", "unit_price", "subtotal", "freight", "insurance", "discount", "tax", "coverage_percentage", "gross_weight", "net_weight", "carton_count", "total_cartons"):
        amt = parse_amount(value)
        return str(amt) if amt is not None else value
    return value


def merge_extractions(heuristic: list[dict], llm: list[dict]) -> list[dict]:
    """
    Deterministic extraction is preserved as the foundation of record.
    - If both agree: confirm field with high confidence (0.98).
    - If they disagree: retain deterministic value, record disagreement in evidence.
    - If only LLM found it: admit field with verified confidence.
    """
    merged = {f["field"]: dict(f) for f in heuristic}

    for f in llm:
        fname = f["field"]
        if fname in merged:
            det = merged[fname]
            # Check agreement
            if str(det.get("normalized_value", "")).strip() == str(f.get("normalized_value", "")).strip():
                det["confidence"] = 0.98
                det["extraction_method"] = "deterministic_and_llm_confirmed"
            else:
                # Disagreement detected: preserve deterministic value, flag for review
                det["verification_status"] = "needs_review"
                det["validation_status"] = "needs_review"
                note = f"LLM proposed '{f.get('raw_value')}' vs deterministic '{det.get('raw_value')}'"
                existing_note = det.get("disagreement_notes")
                det["disagreement_notes"] = f"{existing_note}; {note}" if existing_note else note
        else:
            # New field found by LLM and verified against text
            merged[fname] = dict(f)

    return list(merged.values())
