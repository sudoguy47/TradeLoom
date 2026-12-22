"""Reusable deterministic extraction, parsing, and evidence-anchoring helpers."""
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional

from ...normalization import normalize_currency, normalize_date, parse_amount
from ..evidence import ExtractedFieldResult, locate_evidence
from ..pdf_reader import PageData

DATE_VALUE_PATTERN = (
    r"(?:[0-9]{4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{1,2}"
    r"|[0-9]{1,2}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}"
    r"|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4}"
    r"|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{4}"
    r"|[0-9]{6})"
)

_SWIFT_TAG_LINE_RE = re.compile(r"^:[0-9]{2}[A-Z]?:")
_FOOTER_LINE_RE = re.compile(r"^(?:TradeLoom|TradeGuard)\s+synthetic\b|^Page\s+\d+\b", re.IGNORECASE)
_GENERIC_LABEL_LINE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 /\-&\.()]{1,40}:(?:\s|$)")

_KNOWN_CURRENCIES = {"USD", "EUR", "GBP", "BDT", "JPY", "CNY", "CHF", "AUD", "SGD", "HKD", "INR", "AED", "SAR", "CAD"}


def clean_ref(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9\-]", "", value or "").upper()


def parse_date_value(raw: str) -> str:
    """Normalize SWIFT YYMMDD, ISO, slash, or narrative dates to YYYY-MM-DD (or raw on failure)."""
    t = (raw or "").strip()
    if not t:
        return ""
    m_swift = re.match(r"^([0-9]{2})([0-9]{2})([0-9]{2})(?:\b|[^0-9])", t)
    if m_swift:
        yy, mm, dd = int(m_swift.group(1)), int(m_swift.group(2)), int(m_swift.group(3))
        try:
            return datetime(2000 + yy, mm, dd).date().isoformat()
        except ValueError:
            pass
    return normalize_date(t) or t


def parse_currency_and_amount(raw: str) -> tuple[Optional[str], Optional[Decimal]]:
    """Extract explicit currency (if present) and Decimal amount without inventing currency."""
    text = (raw or "").strip()
    if not text:
        return None, None
    curr: Optional[str] = None
    m_curr = re.search(r"([$€£৳])|(?<![A-Za-z])([A-Za-z]{3})(?=\s|\d|$)", text)
    if m_curr:
        tok = m_curr.group(1) or m_curr.group(2)
        norm = normalize_currency(tok)
        if norm in _KNOWN_CURRENCIES:
            curr = norm
    amt_str = re.sub(r"([$€£৳]|\b[A-Za-z]{3}\b)", " ", text)
    amt_dec = parse_amount(amt_str)
    return curr, amt_dec


def extract_labeled_line(
    full_text: str,
    labels: list[str],
    value_regex: str = r"([^\n]+)",
    require_colon: bool = False,
) -> Optional[tuple[str, str]]:
    """Match a line-anchored label (with inline or next-line value) and return (value, full_anchor)."""
    lbl_alt = "|".join(labels)
    sep = r"[ \t]*:[ \t]*(?:\n[ \t]*)?" if require_colon else r"[ \t]*(?::[ \t]*\n?[ \t]*|[ \t]+)"
    pattern = rf"(?im)^[ \t]*(?:{lbl_alt}){sep}{value_regex}"
    m = re.search(pattern, full_text)
    if not m:
        return None
    val = m.group(1).strip()
    # Guard against accidentally capturing the next label line when value was empty
    if not val or _GENERIC_LABEL_LINE_RE.match(val):
        return None
    return val, m.group(0).strip()


def extract_labeled_match(
    full_text: str,
    labels: list[str],
    value_regex: str = r"([^\n]+)",
    require_colon: bool = False,
) -> Optional[re.Match]:
    """Match a line-anchored label and return the regex Match object."""
    lbl_alt = "|".join(labels)
    sep = r"[ \t]*:[ \t]*(?:\n[ \t]*)?" if require_colon else r"[ \t]*(?::[ \t]*\n?[ \t]*|[ \t]+)"
    pattern = rf"(?im)^[ \t]*(?:{lbl_alt}){sep}{value_regex}"
    return re.search(pattern, full_text)


def extract_multiline_section(
    full_text: str,
    start_labels: list[str],
    stop_labels: Optional[list[str]] = None,
    max_lines: int = 8,
) -> Optional[tuple[str, str]]:
    """Extract a labeled single- or multi-line section stopping cleanly before the next label/section."""
    lines = full_text.splitlines()
    start_re = re.compile(
        rf"^[ \t]*(?:{'|'.join(start_labels)})[ \t]*:[ \t]*(.*)$",
        re.IGNORECASE,
    )
    stop_re = (
        re.compile(rf"^[ \t]*(?:{'|'.join(stop_labels)})(?:\s*:|\s|$)", re.IGNORECASE)
        if stop_labels
        else None
    )

    for idx, line in enumerate(lines):
        m = start_re.match(line)
        if not m:
            continue

        collected: list[str] = []
        raw_lines: list[str] = [line]
        inline = m.group(1).strip()
        if inline:
            collected.append(inline)

        for next_line in lines[idx + 1 : idx + 1 + max_lines]:
            stripped = next_line.strip()
            if not stripped:
                if collected:
                    break
                continue
            if _SWIFT_TAG_LINE_RE.match(stripped) or _FOOTER_LINE_RE.match(stripped):
                break
            if stop_re and stop_re.match(stripped):
                break
            if _GENERIC_LABEL_LINE_RE.match(stripped):
                break
            collected.append(stripped)
            raw_lines.append(next_line)

        if not collected:
            return None
        value = "\n".join(collected).strip()
        anchor = "\n".join(raw_lines).strip()
        return value, anchor

    return None


def build_field(
    pages: List[PageData],
    field: str,
    raw_value: str,
    *,
    anchor_text: Optional[str] = None,
    normalized_value: Any = None,
    confidence: float = 0.90,
    extraction_method: str = "heuristic",
    is_valid: Optional[bool] = True,
    preferred_page: Optional[int] = None,
) -> ExtractedFieldResult:
    """Create an ExtractedFieldResult anchored to its verified page, bbox, and verbatim evidence."""
    page, bbox, snippet = locate_evidence(
        pages,
        raw_value,
        anchor_text=anchor_text,
        preferred_page=preferred_page,
    )
    evidence_out = snippet or (anchor_text or "")
    return ExtractedFieldResult(
        field=field,
        raw_value=raw_value,
        normalized_value=raw_value if normalized_value is None else normalized_value,
        confidence=confidence,
        page=page,
        bbox=bbox,
        evidence_text=evidence_out[:500],
        extraction_method=extraction_method,
        is_valid=is_valid,
    )
