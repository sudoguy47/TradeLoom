"""Traceable evidence, bounding-box anchoring, and controlled validation for extracted fields."""
import math
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict
from rapidfuzz import fuzz

from ..normalization import normalize_currency, normalize_date, parse_amount, parse_quantity


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float

    def to_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]


class EvidenceSpan(BaseModel):
    page: int = 1
    bbox: Optional[list[float]] = None
    raw_text: str = ""
    confidence: Optional[float] = None
    method: str = "pymupdf_text"  # pymupdf_text | rapidocr_onnx | table_extractor | heuristic


class ExtractedFieldResult(BaseModel):
    field: str
    raw_value: str
    normalized_value: Any = None
    confidence: Optional[float] = None
    page: Optional[int] = 1
    evidence_text: str = ""
    bbox: Optional[list[float]] = None
    extraction_method: Optional[str] = "heuristic"
    is_valid: Optional[bool] = True
    validation_status: Optional[str] = None
    discrepancy_notes: Optional[str] = None
    disagreement_notes: Optional[str] = None


class PersistedExtractedFieldSchema(BaseModel):
    """Pydantic schema reflecting persisted ExtractedField provenance records."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    extraction_run_id: Optional[str] = None
    field_name: str
    original_value: str = ""
    normalized_value: str = ""
    page_number: Optional[int] = None
    evidence_text: str = ""
    bounding_box: Optional[list[float]] = None
    extraction_method: Optional[str] = None
    confidence: Optional[float] = None
    is_valid: Optional[bool] = None
    validation_status: Optional[str] = None
    verification_status: str = "pending"
    disagreement_notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class EvidenceValidationResult(BaseModel):
    """Structured result of verifying an extracted field against source document pages."""
    status: str  # verified | needs_review | unverified
    match_type: str  # exact | whitespace | multiline | numeric | date | currency | percentage | ocr_fuzzy | none
    matched_page: Optional[int] = None
    matched_bbox: Optional[list[float]] = None
    matched_evidence_text: str = ""
    reason: Optional[str] = None
    page_valid: bool = False
    bbox_valid: Optional[bool] = None


# ---------------------------------------------------------------------------
# Field category sets & controlled normalization helpers
# ---------------------------------------------------------------------------

DATE_FIELDS = {
    "issue_date", "expiry_date", "latest_shipment_date", "invoice_date",
    "packing_list_date", "shipped_on_board_date", "effective_date",
    "inspection_date", "date", "generic_date",
}

NUMERIC_FIELDS = {
    "amount", "total_amount", "subtotal", "freight", "insurance", "discount",
    "tax", "insured_amount", "unit_price", "gross_weight", "net_weight",
    "total_gross_weight", "total_net_weight", "quantity", "total_quantity",
    "carton_count", "cartons_count", "total_cartons", "total_packages",
    "tolerance", "tolerance_plus", "tolerance_minus", "coverage_percentage",
    "measurement",
}

CURRENCY_FIELDS = {"currency"}
PERCENTAGE_FIELDS = {"tolerance", "tolerance_plus", "tolerance_minus", "coverage_percentage"}

_DATE_SPAN_RE = re.compile(
    r"\b(?:"
    r"\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2}"
    r"|\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}"
    r"|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}"
    r"|\d{6}"
    r")\b"
)

_NUM_TOKEN_RE = re.compile(r"(?<!\w)[+-]?\s*\d[\d,\.\s]*(?:\s*%)?")
_PCT_TOKEN_RE = re.compile(r"([+-]?\s*\d+(?:[\.,]\d+)?)\s*%")

# Controlled OCR homoglyph folding for alphabetic/mixed text
_OCR_CHAR_MAP = str.maketrans({
    "0": "o",
    "1": "l",
    "5": "s",
    "8": "b",
    "|": "l",
})


def _collapse_ws(text: str) -> str:
    return " ".join((text or "").split())


def _ocr_fold(text: str) -> str:
    """Controlled homoglyph normalization for OCR noise on words containing letters."""
    words = _collapse_ws(text).lower().split()
    folded = []
    for w in words:
        if any(ch.isalpha() for ch in w):
            w_clean = w.replace("rn", "m").translate(_OCR_CHAR_MAP)
            folded.append(w_clean)
        else:
            folded.append(w)
    return " ".join(folded)


def _parse_any_date(text: str) -> Optional[str]:
    """Parse ISO, narrative, slash, or 6-digit SWIFT YYMMDD dates into YYYY-MM-DD."""
    if not text:
        return None
    t = text.strip()
    swift = re.fullmatch(r"(\d{2})(\d{2})(\d{2})", t)
    if swift:
        yy, mm, dd = int(swift.group(1)), int(swift.group(2)), int(swift.group(3))
        try:
            return datetime(2000 + yy, mm, dd).date().isoformat()
        except ValueError:
            return None
    return normalize_date(t)


def _extract_date_candidates(text: str) -> list[tuple[str, str]]:
    """Return list of (verbatim_span, iso_date) found in text."""
    out: list[tuple[str, str]] = []
    for m in _DATE_SPAN_RE.finditer(text or ""):
        raw_span = m.group(0)
        iso = _parse_any_date(raw_span)
        if iso:
            out.append((raw_span, iso))
    return out


def _extract_numeric_candidates(text: str) -> list[tuple[str, Decimal]]:
    """Return list of (verbatim_span, Decimal) found in text."""
    out: list[tuple[str, Decimal]] = []
    for m in _NUM_TOKEN_RE.finditer(text or ""):
        raw_span = m.group(0).strip()
        if not raw_span:
            continue
        dec = parse_amount(raw_span.rstrip("%").strip())
        if dec is not None:
            out.append((raw_span, dec))
    return out


def _union_bbox(bboxes: list[list[float]]) -> Optional[list[float]]:
    valid = [b for b in bboxes if b and len(b) == 4]
    if not valid:
        return None
    return [
        round(min(b[0] for b in valid), 2),
        round(min(b[1] for b in valid), 2),
        round(max(b[2] for b in valid), 2),
        round(max(b[3] for b in valid), 2),
    ]


def _page_units(page_data: Any) -> list[dict]:
    """Return spatial units [{'text': str, 'bbox': list[float]}] for a PageData/PageText."""
    units: list[dict] = []
    for b in getattr(page_data, "blocks", []) or []:
        t = (b.get("text") or "").strip()
        bbox = b.get("bbox")
        if t and bbox and len(bbox) == 4:
            units.append({"text": t, "bbox": [float(x) for x in bbox]})
    if not units:
        for ob in getattr(page_data, "ocr_boxes", []) or []:
            t = (getattr(ob, "text", "") or "").strip()
            bbox = getattr(ob, "bbox", None)
            if t and bbox and len(bbox) == 4:
                units.append({"text": t, "bbox": [float(x) for x in bbox]})
    return units


def _match_in_page_text_whitespace(needle: str, page_text: str) -> Optional[str]:
    """Return the exact verbatim substring in page_text matching needle modulo whitespace."""
    tokens = (needle or "").split()
    if not tokens or not page_text:
        return None
    pattern = r"\s+".join(re.escape(tok) for tok in tokens)
    m = re.search(pattern, page_text, flags=re.IGNORECASE)
    return m.group(0) if m else None


def _order_pages(pages: list[Any], preferred_page: Optional[int] = None) -> list[Any]:
    if not pages:
        return []
    if preferred_page is None:
        return list(pages)
    first = [p for p in pages if getattr(p, "page_number", getattr(p, "page", None)) == preferred_page]
    rest = [p for p in pages if getattr(p, "page_number", getattr(p, "page", None)) != preferred_page]
    return first + rest


def locate_evidence(
    pages: list[Any],
    value: str,
    anchor_text: Optional[str] = None,
    preferred_page: Optional[int] = None,
) -> tuple[Optional[int], Optional[list[float]], str]:
    """Locate source page, bounding box, and verbatim text for a value/anchor.

    Never fabricates a page number or evidence text when no match exists in pages.
    """
    if not pages:
        return None, None, ""
    val_clean = _collapse_ws(value).lower()
    anchor_clean = _collapse_ws(anchor_text or "").lower()
    if not val_clean and not anchor_clean:
        return None, None, ""

    ordered = _order_pages(pages, preferred_page)
    queries = [q for q in (anchor_clean, val_clean) if q]

    for p in ordered:
        pno = getattr(p, "page_number", getattr(p, "page", None))
        units = _page_units(p)
        page_text = getattr(p, "text", "") or ""

        # 1. Exact/whitespace match within a single spatial block
        for q in queries:
            for u in units:
                u_norm = _collapse_ws(u["text"]).lower()
                if q in u_norm:
                    return pno, u["bbox"], u["text"][:500]

        # 2. Tightest multiline match spanning 2..4 consecutive spatial blocks
        if len(units) > 1:
            for q in queries:
                for span_len in (2, 3, 4):
                    if span_len > len(units):
                        break
                    for i in range(len(units) - span_len + 1):
                        window = units[i : i + span_len]
                        joined_raw = "\n".join(w["text"] for w in window)
                        if q in _collapse_ws(joined_raw).lower():
                            # Ensure first and last blocks in window are both necessary
                            without_first = _collapse_ws("\n".join(w["text"] for w in window[1:])).lower()
                            without_last = _collapse_ws("\n".join(w["text"] for w in window[:-1])).lower()
                            if q not in without_first and q not in without_last:
                                return pno, _union_bbox([w["bbox"] for w in window]), joined_raw[:500]

        # 3. Verbatim whitespace-flexible match in page text (e.g. PageText without blocks)
        for q_raw in (anchor_text or "", value or ""):
            if not q_raw or not q_raw.strip():
                continue
            verbatim = _match_in_page_text_whitespace(q_raw, page_text)
            if verbatim:
                return pno, None, verbatim[:500]

    return None, None, ""


# ---------------------------------------------------------------------------
# Bounding-box & Evidence Validation
# ---------------------------------------------------------------------------

def _bboxes_intersect(a: list[float], b: list[float], tol: float = 2.0) -> bool:
    return not (a[2] + tol < b[0] or b[2] + tol < a[0] or a[3] + tol < b[1] or b[3] + tol < a[1])


def validate_bounding_box(
    bbox: Optional[list[float]],
    page_data: Any,
    evidence_text: str = "",
    value: str = "",
) -> tuple[bool, Optional[str]]:
    """Validate bounding box coordinates against page bounds and spatial blocks."""
    if bbox is None:
        return True, None
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return False, "Bounding box must be a 4-coordinate [x0, y0, x1, y1] list."
    try:
        coords = [float(c) for c in bbox]
    except (TypeError, ValueError):
        return False, "Bounding box contains non-numeric coordinates."
    if any(isinstance(c, bool) or not math.isfinite(c) for c in bbox):
        return False, "Bounding box contains non-finite coordinates."

    x0, y0, x1, y1 = coords
    if x0 < -1.0 or y0 < -1.0 or x0 >= x1 or y0 >= y1:
        return False, f"Invalid bounding box geometry: {coords}."

    # Validate page dimensions when available
    width = float(getattr(page_data, "width", 0.0) or 0.0)
    height = float(getattr(page_data, "height", 0.0) or 0.0)
    is_scanned = bool(getattr(page_data, "is_scanned", False))
    ocr_boxes = getattr(page_data, "ocr_boxes", []) or []

    if width > 0 and height > 0:
        if is_scanned or ocr_boxes:
            scale = 200.0 / 72.0  # PDFReader renders scanned pages at 200 DPI
            max_w = max(width * scale, max((b.bbox[2] for b in ocr_boxes if len(b.bbox) == 4), default=0.0))
            max_h = max(height * scale, max((b.bbox[3] for b in ocr_boxes if len(b.bbox) == 4), default=0.0))
        else:
            max_w, max_h = width, height
        if x1 > max_w + 5.0 or y1 > max_h + 5.0:
            return False, f"Bounding box {coords} exceeds page dimensions ({max_w:.1f}x{max_h:.1f})."

    # Validate spatial correspondence with blocks/ocr_boxes on the page when present
    units = _page_units(page_data)
    if units:
        overlapping = [u for u in units if _bboxes_intersect(coords, u["bbox"])]
        if not overlapping:
            return False, f"Bounding box {coords} does not overlap any text block on page {getattr(page_data, 'page_number', '?')}."
        combined_text = " ".join(u["text"] for u in overlapping)
        if not _text_or_value_supported(combined_text, evidence_text, value):
            return False, "Bounding box points to text that does not correspond to the field evidence."

    return True, None


def _text_or_value_supported(haystack: str, evidence_text: str, value: str) -> bool:
    """Check whether haystack text aligns with either evidence_text or value."""
    h_ws = _collapse_ws(haystack).lower()
    for candidate in (evidence_text, value):
        c_ws = _collapse_ws(candidate or "").lower()
        if not c_ws:
            continue
        if c_ws in h_ws or h_ws in c_ws:
            return True
        if _ocr_fold(c_ws) in _ocr_fold(h_ws):
            return True
        if len(c_ws) >= 5 and fuzz.partial_ratio(c_ws, h_ws) >= 82:
            return True
    # Also check numeric/date overlap
    ev_nums = {d for _, d in _extract_numeric_candidates(value or evidence_text)}
    h_nums = {d for _, d in _extract_numeric_candidates(haystack)}
    if ev_nums and ev_nums.issubset(h_nums):
        return True
    ev_dates = {d for _, d in _extract_date_candidates(value or evidence_text)}
    h_dates = {d for _, d in _extract_date_candidates(haystack)}
    if ev_dates and ev_dates.issubset(h_dates):
        return True
    return False


def _match_text_against_page(text_probe: str, page_text: str) -> tuple[str, str]:
    """Match text_probe against page_text. Returns (match_type, verbatim_text)."""
    if not text_probe or not page_text:
        return "none", ""
    if text_probe in page_text:
        return "exact", text_probe

    verbatim = _match_in_page_text_whitespace(text_probe, page_text)
    if verbatim:
        if "\n" in text_probe or "\n" in verbatim:
            return "multiline", verbatim
        return "whitespace", verbatim

    # Controlled OCR error matching on lines / sliding windows (requires >= 6 chars)
    probe_ws = _collapse_ws(text_probe)
    if len(probe_ws) >= 6:
        probe_folded = _ocr_fold(probe_ws)
        probe_nums = [d for _, d in _extract_numeric_candidates(probe_ws)]
        lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
        windows = list(lines) + [
            f"{lines[i]} {lines[i + 1]}" for i in range(len(lines) - 1)
        ]
        for win in windows:
            win_folded = _ocr_fold(win)
            if probe_folded in win_folded:
                return "ocr_fuzzy", win[:500]
            # Fuzzy OCR noise check only when numeric values (if any) agree
            if len(probe_ws) >= 8 and fuzz.partial_ratio(probe_folded, win_folded) >= 88:
                win_nums = [d for _, d in _extract_numeric_candidates(win)]
                if not probe_nums or all(n in win_nums for n in probe_nums):
                    return "ocr_fuzzy", win[:500]

    return "none", ""


def _check_value_supported_by_text(
    field_name: str,
    raw_value: str,
    normalized_value: Any,
    source_text: str,
) -> tuple[bool, str]:
    """Verify that raw_value / normalized_value links to source_text."""
    val_str = str(raw_value or "").strip()
    norm_str = "" if normalized_value is None else str(normalized_value).strip()
    if not val_str or not source_text:
        return False, "none"

    # 1. Exact or whitespace/multiline match of raw_value (no fuzzy yet)
    if val_str in source_text:
        return True, "exact"
    verbatim = _match_in_page_text_whitespace(val_str, source_text)
    if verbatim:
        return True, ("multiline" if ("\n" in val_str or "\n" in verbatim) else "whitespace")

    # 2. Currency normalization
    if field_name in CURRENCY_FIELDS:
        target_curr = normalize_currency(norm_str or val_str)
        if target_curr and len(target_curr) == 3:
            # Check explicit ISO code or alias tokens in source_text
            for tok in re.findall(
                r"[$€£৳]|us\$|us\s*dollar|euro|pounds?|taka|[A-Za-z]{3}(?=\d|\b)|\b[A-Za-z]{2,6}\b",
                source_text,
                re.IGNORECASE,
            ):
                if normalize_currency(tok) == target_curr:
                    return True, "currency"

    # 3. Date normalization
    if field_name in DATE_FIELDS or _parse_any_date(val_str) is not None:
        target_date = _parse_any_date(norm_str) or _parse_any_date(val_str)
        if target_date:
            for _, cand_iso in _extract_date_candidates(source_text):
                if cand_iso == target_date:
                    return True, "date"

    # 4. Percentage normalization
    if field_name in PERCENTAGE_FIELDS or "%" in val_str:
        m_pct_val = re.search(r"(\d+(?:\.\d+)?)", val_str.replace(",", "."))
        if m_pct_val:
            target_pct = Decimal(m_pct_val.group(1))
            for m_src in _PCT_TOKEN_RE.finditer(source_text):
                src_dec = parse_amount(m_src.group(1))
                if src_dec is not None and src_dec == target_pct:
                    return True, "percentage"

    # 5. Numeric / quantity / amount normalization
    if field_name in NUMERIC_FIELDS or parse_amount(val_str) is not None:
        target_num, target_unit = parse_quantity(val_str)
        if target_num is None:
            target_num = parse_amount(val_str)
        if target_num is not None:
            for _, cand_num in _extract_numeric_candidates(source_text):
                if cand_num == target_num:
                    if target_unit and field_name in ("quantity", "total_quantity"):
                        # If unit present in value, check unit compatibility if source shows unit
                        _, src_unit = parse_quantity(source_text)
                        if src_unit and src_unit != target_unit:
                            continue
                    return True, "numeric"

    # 6. Controlled OCR character-error fallback (after exact & semantic checks)
    m_type, _ = _match_text_against_page(val_str, source_text)
    if m_type != "none":
        return True, m_type

    return False, "none"


def validate_field_evidence(
    field_name: str,
    raw_value: str,
    normalized_value: Any,
    page_number: Optional[int],
    evidence_text: str,
    pages: list[Any],
    bbox: Optional[list[float]] = None,
) -> EvidenceValidationResult:
    """Validate an extracted field's evidence against source document pages.

    Checks:
      1. Presence of non-empty value and evidence_text.
      2. Valid 1-indexed page_number within the source document.
      3. Evidence traceability to actual digital or OCR text on that page.
      4. Semantic link from raw/normalized value to the source text (exact,
         whitespace, multiline, numeric, date, currency, percentage, or OCR noise).
      5. Bounding box geometry, page bounds, and spatial correspondence (when provided).
    """
    if not pages:
        return EvidenceValidationResult(
            status="unverified",
            match_type="none",
            reason="No source pages provided for verification.",
            page_valid=False,
        )

    if not evidence_text or not str(evidence_text).strip():
        return EvidenceValidationResult(
            status="unverified",
            match_type="none",
            reason="Missing evidence text.",
            page_valid=False,
        )

    if not raw_value or not str(raw_value).strip():
        return EvidenceValidationResult(
            status="unverified",
            match_type="none",
            reason="Missing field value.",
            page_valid=False,
        )

    page_map = {}
    for p in pages:
        pno = getattr(p, "page_number", getattr(p, "page", None))
        if isinstance(pno, int):
            page_map[pno] = p

    if not isinstance(page_number, int) or isinstance(page_number, bool) or page_number not in page_map:
        return EvidenceValidationResult(
            status="unverified",
            match_type="none",
            reason=f"Invalid page reference: {page_number}. Valid pages: {sorted(page_map.keys())}.",
            page_valid=False,
        )

    target_page = page_map[page_number]
    page_text = getattr(target_page, "text", "") or ""
    if not page_text.strip():
        return EvidenceValidationResult(
            status="unverified",
            match_type="none",
            reason=f"Page {page_number} contains no extractable text.",
            page_valid=True,
        )

    # Verify evidence_text originates from the claimed page
    ev_match_type, verbatim_ev = _match_text_against_page(evidence_text, page_text)
    if ev_match_type == "none":
        # Check if evidence_text is actually a normalized date/number/value that matches page_text
        val_supported_on_page, val_match_type = _check_value_supported_by_text(
            field_name, raw_value, normalized_value, page_text
        )
        if not val_supported_on_page:
            return EvidenceValidationResult(
                status="unverified",
                match_type="none",
                matched_page=page_number,
                reason=f"Evidence text could not be traced to page {page_number}.",
                page_valid=True,
            )
        # Evidence text did not match verbatim, though value was found via normalization
        ev_match_type = val_match_type
        verbatim_ev = evidence_text
    else:
        # Verify that the claimed raw_value is actually supported by the evidence/page
        val_supported_ev, val_match_ev = _check_value_supported_by_text(
            field_name, raw_value, normalized_value, verbatim_ev
        )
        if not val_supported_ev:
            val_supported_page, val_match_page = _check_value_supported_by_text(
                field_name, raw_value, normalized_value, page_text
            )
            if not val_supported_page:
                return EvidenceValidationResult(
                    status="unverified",
                    match_type="none",
                    matched_page=page_number,
                    reason=f"Value '{raw_value}' is not supported by evidence on page {page_number}.",
                    page_valid=True,
                )
            val_match_ev = val_match_page
        if val_match_ev in ("numeric", "date", "currency", "percentage", "ocr_fuzzy"):
            ev_match_type = val_match_ev
        elif "\n" in verbatim_ev or val_match_ev == "multiline":
            ev_match_type = "multiline"
        elif val_match_ev == "whitespace" and ev_match_type == "exact":
            ev_match_type = "whitespace"

    # Validate bounding box if supplied
    bbox_ok, bbox_reason = validate_bounding_box(bbox, target_page, verbatim_ev, raw_value)
    if not bbox_ok:
        return EvidenceValidationResult(
            status="needs_review",
            match_type=ev_match_type,
            matched_page=page_number,
            matched_bbox=bbox,
            matched_evidence_text=verbatim_ev[:500],
            reason=bbox_reason,
            page_valid=True,
            bbox_valid=False,
        )

    final_status = "needs_review" if ev_match_type == "ocr_fuzzy" else "verified"
    return EvidenceValidationResult(
        status=final_status,
        match_type=ev_match_type,
        matched_page=page_number,
        matched_bbox=bbox,
        matched_evidence_text=verbatim_ev[:500],
        reason="Matched via controlled OCR error tolerance; review recommended." if final_status == "needs_review" else None,
        page_valid=True,
        bbox_valid=True if bbox is not None else None,
    )


def ground_value_in_pages(
    field_name: str,
    raw_value: str,
    pages: list[Any],
    normalized_value: Any = None,
) -> Optional[EvidenceValidationResult]:
    """Find and verify a proposed value (e.g. from LLM) across source document pages.

    Preserves the verbatim original source span, page number, and bounding box.
    Returns None if the value cannot be grounded in any page.
    """
    val_str = str(raw_value or "").strip()
    if not val_str or not pages:
        return None

    for p in pages:
        pno = getattr(p, "page_number", getattr(p, "page", None))
        page_text = getattr(p, "text", "") or ""
        if not page_text.strip() or not isinstance(pno, int):
            continue

        # 1. Direct / whitespace / multiline / OCR text match
        m_type, verbatim = _match_text_against_page(val_str, page_text)
        if m_type != "none" and verbatim:
            loc_page, loc_bbox, loc_ev = locate_evidence([p], verbatim, preferred_page=pno)
            ev_text = loc_ev or verbatim
            status = "needs_review" if m_type == "ocr_fuzzy" else "verified"
            return EvidenceValidationResult(
                status=status,
                match_type=m_type,
                matched_page=loc_page or pno,
                matched_bbox=loc_bbox,
                matched_evidence_text=ev_text[:500],
                page_valid=True,
                bbox_valid=True if loc_bbox is not None else None,
            )

        # 2. Controlled normalization matching (currency / date / percentage / numeric)
        supported, norm_type = _check_value_supported_by_text(field_name, val_str, normalized_value, page_text)
        if supported:
            verbatim_span = _find_normalized_source_span(field_name, val_str, normalized_value, page_text)
            loc_page, loc_bbox, loc_ev = locate_evidence([p], verbatim_span or val_str, preferred_page=pno)
            ev_text = loc_ev or verbatim_span or ""
            if not ev_text:
                continue
            return EvidenceValidationResult(
                status="verified",
                match_type=norm_type,
                matched_page=loc_page or pno,
                matched_bbox=loc_bbox,
                matched_evidence_text=ev_text[:500],
                page_valid=True,
                bbox_valid=True if loc_bbox is not None else None,
            )

    return None


def _find_normalized_source_span(
    field_name: str,
    raw_value: str,
    normalized_value: Any,
    page_text: str,
) -> str:
    """Locate the original source line/span in page_text for a normalized value."""
    val_str = str(raw_value or "").strip()
    norm_str = "" if normalized_value is None else str(normalized_value).strip()

    if field_name in DATE_FIELDS or _parse_any_date(val_str):
        target = _parse_any_date(norm_str) or _parse_any_date(val_str)
        for span, iso in _extract_date_candidates(page_text):
            if iso == target:
                return _line_containing(span, page_text) or span

    if field_name in CURRENCY_FIELDS:
        target_curr = normalize_currency(norm_str or val_str)
        for line in page_text.splitlines():
            for tok in re.findall(
                r"[$€£৳]|us\$|us\s*dollar|euro|pounds?|taka|[A-Za-z]{3}(?=\d|\b)|\b[A-Za-z]{2,6}\b",
                line,
                re.IGNORECASE,
            ):
                if normalize_currency(tok) == target_curr:
                    return line.strip()

    if field_name in PERCENTAGE_FIELDS or "%" in val_str:
        m_pct = re.search(r"(\d+(?:\.\d+)?)", val_str.replace(",", "."))
        if m_pct:
            target_pct = Decimal(m_pct.group(1))
            for m_src in _PCT_TOKEN_RE.finditer(page_text):
                dec = parse_amount(m_src.group(1))
                if dec is not None and dec == target_pct:
                    return _line_containing(m_src.group(0), page_text) or m_src.group(0)

    target_num, _ = parse_quantity(val_str)
    if target_num is None:
        target_num = parse_amount(val_str)
    if target_num is not None:
        for span, dec in _extract_numeric_candidates(page_text):
            if dec == target_num:
                return _line_containing(span, page_text) or span

    return ""


def _line_containing(snippet: str, page_text: str) -> str:
    for line in page_text.splitlines():
        if snippet in line:
            return line.strip()
    return ""
