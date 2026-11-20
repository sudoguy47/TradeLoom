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
from typing import Any, Optional

import pymupdf

from ..config import get_settings
from .document_ai.dispatcher import DocumentExtractionDispatcher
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
    normalize_date,
    normalize_goods,
    normalize_lc_reference,
    normalize_name,
    normalize_port,
    parse_amount,
)

logger = logging.getLogger("tradeloom.extraction")
settings = get_settings()

DOCUMENT_TYPES = [
    "lc",
    "commercial_invoice",
    "packing_list",
    "bill_of_lading",
    "certificate_of_origin",
    "insurance_certificate",
    "inspection_certificate",
    "other",
]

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


def extract_pages(path: str) -> list[PageText]:
    """
    Extract structured text per page with per-page scanned detection & RapidOCR fallback.
    Returns PageText objects containing full text, spatial blocks, and tables.
    """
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
    except Exception:
        # Fallback validation
        doc = pymupdf.open(path)
        try:
            if doc.needs_pass or doc.is_encrypted:
                raise ValueError("Password-protected PDFs are not accepted")
            page_count = len(doc)
            if page_count < 1:
                raise ValueError("PDF has no pages")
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
    Classify a document into one of the 7 supported trade finance types.
    Returns (document_type, confidence).
    """
    t = text.lower()
    fn = filename.lower()

    # 1. Letter of Credit / SWIFT MT700
    if ":20:" in text or ":31c:" in t or ":45a:" in t or "irrevocable documentary credit" in t or "form of documentary credit" in t:
        return "lc", 0.98
    if "letter of credit" in t or "documentary credit" in t or "swift mt700" in t:
        return "lc", 0.95
    if "lc" in fn or "mt700" in fn:
        return "lc", 0.85

    # 2. Bill of Lading
    if "bill of lading" in t or "ocean bill of lading" in t or "multimodal transport document" in t or "shipped on board" in t and "port of loading" in t:
        return "bill_of_lading", 0.96
    if "bl" in fn or "b_l" in fn or "lading" in fn:
        return "bill_of_lading", 0.88

    # 3. Commercial Invoice
    if "commercial invoice" in t or "tax invoice" in t or "proforma invoice" in t or "invoice no" in t and ("unit price" in t or "total amount" in t):
        return "commercial_invoice", 0.95
    if "invoice" in fn or "inv" in fn:
        return "commercial_invoice", 0.88

    # 4. Packing List
    if "packing list" in t or "carton no" in t or "gross weight" in t and "net weight" in t and "packages" in t:
        return "packing_list", 0.95
    if "packing" in fn or "pl" in fn:
        return "packing_list", 0.88

    # 5. Certificate of Origin
    if "certificate of origin" in t or "country of origin" in t and "chamber of commerce" in t:
        return "certificate_of_origin", 0.95
    if "origin" in fn or "coo" in fn:
        return "certificate_of_origin", 0.88

    # 6. Insurance Certificate
    if "insurance certificate" in t or "policy of insurance" in t or "institute cargo clauses" in t or "sum insured" in t:
        return "insurance_certificate", 0.95
    if "insurance" in fn or "policy" in fn:
        return "insurance_certificate", 0.88

    # 7. Inspection Certificate
    if "inspection certificate" in t or "certificate of inspection" in t or "quality certificate" in t or "sgs" in t and "conformity" in t:
        return "inspection_certificate", 0.95
    if "inspection" in fn or "quality" in fn or "sgs" in fn:
        return "inspection_certificate", 0.88

    return "other", 0.30


def heuristic_extract(doc_type: str, pages: list[PageText]) -> list[dict]:
    """
    Run dedicated document-specific extraction on all 7 document types.
    Returns list of field dictionaries with provenance, normalized values, and bounding boxes.
    """
    if not pages:
        return []

    # Map PageText to PageData structure expected by extractors
    page_datas = [
        PageData(
            page_number=p.page,
            text=p.text,
            blocks=getattr(p, "blocks", []),
            tables=getattr(p, "tables", []),
            is_scanned=getattr(p, "is_scanned", False),
            extraction_method=getattr(p, "extraction_method", "pymupdf_text"),
        )
        for p in pages
    ]

    field_results = DocumentExtractionDispatcher.extract_fields(doc_type, page_datas)

    out: list[dict] = []
    for f in field_results:
        out.append({
            "field": f.field,
            "raw_value": f.raw_value,
            "normalized_value": _normalize_for_field(f.field, str(f.normalized_value or f.raw_value)),
            "confidence": f.confidence,
            "page": f.page,
            "bbox": f.bbox,
            "evidence_text": f.evidence_text[:500],
            "verification_status": "pending",
            "is_valid": f.is_valid,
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


def _llm_call(prompt: str, cfg) -> Optional[str]:
    import httpx

    prov = (getattr(cfg, "provider", "") or "").lower()

    if prov == "openai":
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {cfg.api_key}"},
            json={
                "model": cfg.model or "gpt-4o-mini",
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    if prov == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{cfg.model or 'gemini-1.5-flash'}:generateContent"
        resp = httpx.post(
            url,
            headers={"x-goog-api-key": cfg.api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
            },
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    if prov in ("anthropic", "claude"):
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": cfg.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": cfg.model or "claude-3-5-sonnet-20241022",
                "max_tokens": 4096,
                "temperature": 0,
                "system": "You are a trade finance document extraction engine. Return ONLY valid JSON.",
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        parts = resp.json().get("content", [])
        return "".join(p.get("text", "") for p in parts if p.get("type") == "text")

    if prov == "deepseek":
        base = getattr(cfg, "base_url", "") or "https://api.deepseek.com/v1"
        resp = httpx.post(
            f"{base.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {cfg.api_key}"},
            json={
                "model": cfg.model or "deepseek-chat",
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    if prov in ("llama", "ollama"):
        base = getattr(cfg, "base_url", "") or "http://localhost:11434/v1"
        # Support OpenAI-compatible local endpoints (vLLM / Ollama v1)
        resp = httpx.post(
            f"{base.rstrip('/')}/chat/completions",
            json={
                "model": cfg.model or "llama3.1",
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    return None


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
    prompt = f"""You are a trade finance document extraction engine. Extract fields from this {DOC_TYPE_LABELS.get(doc_type, doc_type)}.
Return STRICT JSON: an object matching these fields: {list(schema_cls.model_fields.keys())}.
Only include fields actually present in the text below. Do not guess or invent values.
Document text:
<<<{full_text}>>>"""

    try:
        raw = _llm_call(prompt, config)
        if not raw:
            return []
        raw = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        data = json.loads(raw)

        # Validate through Pydantic
        validated_obj = schema_cls.model_validate(data)
        out = []

        for field_name, value in validated_obj.model_dump().items():
            if value is None or value == "" or value == []:
                continue
            str_val = str(value).strip()
            # Verify evidence grounding: must exist as a substring in the document text
            val_probe = str_val[:20].lower()
            if val_probe not in full_text.lower():
                continue  # Discard ungrounded hallucination

            # Find page where text appears
            page_no = 1
            for p in pages:
                if val_probe in p.text.lower():
                    page_no = p.page
                    break

            out.append({
                "field": field_name,
                "raw_value": str_val,
                "normalized_value": _normalize_for_field(field_name, str_val),
                "confidence": 0.85,
                "page": page_no,
                "evidence_text": str_val[:500],
                "verification_status": "pending",
                "extraction_method": "llm_grounded",
            })
        return out
    except Exception as e:
        logger.warning("LLM extraction failed for %s: %s", filename, e)
        return []


def _normalize_for_field(field_name: str, value: str) -> str:
    if field_name in ("issue_date", "expiry_date", "latest_shipment_date", "invoice_date", "packing_list_date", "shipped_on_board_date", "effective_date", "inspection_date"):
        return normalize_date(value) or value
    if field_name in ("currency",):
        return normalize_currency(value)
    if field_name in ("applicant", "beneficiary", "exporter", "buyer", "shipper", "consignee", "notify_party", "insured_party", "inspection_agency"):
        return normalize_name(value)
    if field_name in ("port_of_loading", "port_of_discharge", "place_of_delivery", "place_of_receipt"):
        return normalize_port(value)
    if field_name in ("goods_description", "goods_inspected"):
        return normalize_goods(value)
    if field_name in ("lc_number", "lc_reference", "invoice_number", "bl_number", "packing_list_number", "certificate_number", "policy_number"):
        return normalize_lc_reference(value)
    if field_name in ("amount", "total_amount", "insured_amount", "unit_price", "gross_weight", "net_weight", "carton_count"):
        return str(parse_amount(value) or value)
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
                det["disagreement_notes"] = f"LLM proposed '{f.get('raw_value')}' vs deterministic '{det.get('raw_value')}'"
        else:
            # New field found by LLM and verified against text
            merged[fname] = dict(f)

    return list(merged.values())
