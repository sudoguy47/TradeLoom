"""Data normalization: dates, currencies, amounts, quantities, names, ports, goods descriptions using RapidFuzz & Decimal arithmetic."""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

from dateutil import parser as date_parser
from rapidfuzz import fuzz

CURRENCY_ALIASES = {
    "$": "USD", "us$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD", "us dollar": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP", "stg": "GBP", "stg.": "GBP",
    "tk": "BDT", "bdt": "BDT", "taka": "BDT", "৳": "BDT",
    "¥": "JPY", "jpy": "JPY", "yen": "JPY",
    "rmb": "CNY", "cny": "CNY", "yuan": "CNY", "rmb¥": "CNY",
    "chf": "CHF", "aud": "AUD", "sgd": "SGD", "hkd": "HKD", "inr": "INR", "aed": "AED", "sar": "SAR",
}

UNIT_ALIASES = {
    "pc": "piece", "pcs": "piece", "pc(s)": "piece", "piece": "piece", "pieces": "piece",
    "nos": "piece", "no": "piece", "number": "piece", "unit": "piece", "units": "piece", "ea": "piece",
    "ctn": "carton", "ctns": "carton", "carton": "carton", "cartons": "carton", "box": "carton", "boxes": "carton",
    "kg": "kg", "kgs": "kg", "kilo": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g",
    "lb": "lb", "lbs": "lb", "mt": "metric_ton", "m/t": "metric_ton", "metric ton": "metric_ton", "tons": "metric_ton",
    "doz": "dozen", "dz": "dozen", "dozen": "dozen",
    "set": "set", "sets": "set", "pair": "pair", "pairs": "pair",
    "mtr": "meter", "mtrs": "meter", "meter": "meter", "meters": "meter", "metre": "meter", "m": "meter",
    "yd": "yard", "yds": "yard", "yard": "yard", "yards": "yard",
    "roll": "roll", "rolls": "roll", "bale": "bale", "bales": "bale",
    "cft": "cft", "cbm": "cbm", "m3": "cbm", "m³": "cbm",
}

_COMPANY_SUFFIXES = [
    "limited", "ltd", "ltd.", "co.", "co", "company", "llc", "inc", "incorporated",
    "corp", "corporation", "gmbh", "pvt", "private", "pte", "s.a.", "sa", "ag", "kg", "llp",
    "messrs", "mr", "ms",
]


def normalize_currency(text: str) -> str:
    if not text:
        return ""
    t = text.strip().lower().strip(".,;")
    if t in CURRENCY_ALIASES:
        return CURRENCY_ALIASES[t]
    if re.fullmatch(r"[a-z]{3}", t):
        return t.upper()
    m = re.search(r"\b(usd|eur|gbp|bdt|jpy|cny|chf|aud|sgd|hkd|inr|aed|sar)\b", t)
    return m.group(1).upper() if m else t.upper()


# Numeric token allowing common OCR confusables (O/o for 0, l/I/| for 1) so a
# scanned "150,O00.00" parses as one candidate instead of a digit fragment.
_AMOUNT_TOKEN_RE = re.compile(r"-?[0-9OolI|]+(?:[,\.\s]+[0-9OolI|]+)*")
_OCR_DIGIT_MAP = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"})
# Letters whose digit look-alikes (S~5, B~8) are too ambiguous to auto-correct,
# and scale suffixes (k/M) that would silently rescale a value by 1000x.
_UNCERTAIN_ADJACENT = set("SsBbkKmM")


def parse_amount(text: str) -> Optional[Decimal]:
    """Parse a monetary amount to Decimal, or None when no reliable amount exists.

    Handles: thousands/decimal separators in US and European formats, space
    thousands separators, leading/trailing minus and accounting parentheses
    for negatives, and unambiguous OCR confusables (O->0, l/I/|->1) inside a
    numeric token. Tokens touching ambiguous look-alikes (S/B) or scale
    suffixes (k/M) are rejected as uncertain rather than silently producing
    a wrong fragment value — callers surface them as insufficient evidence.
    """
    if not text:
        return None
    cleaned = (
        text.replace("−", "-")
        .replace("৳", "")
        .replace("$", "")
        .replace("€", "")
        .replace("£", "")
        .strip()
    )
    sign = 1
    paren = re.search(r"\(\s*([^)]*\d[^)]*)\)", cleaned)
    if paren:
        sign = -1
        search_in = paren.group(1)
    else:
        search_in = cleaned
        if search_in.rstrip().endswith("-"):
            sign = -1
            search_in = search_in.rstrip()[:-1]
    candidates: list[str] = []
    # Leading-dot amounts ("0.50" mangled by OCR to ".50") must not degrade
    # to the bare integer fragment (50) — a silent 100x error.
    for m in re.finditer(r"-?\.\d+", search_in):
        start, end = m.span()
        if start > 0 and (search_in[start - 1].isdigit() or search_in[start - 1] in ",."):
            continue
        before = search_in[start - 1] if start > 0 else ""
        after = search_in[end] if end < len(search_in) else ""
        if before in _UNCERTAIN_ADJACENT or after in _UNCERTAIN_ADJACENT:
            continue
        tok = m.group(0)
        candidates.append(("-0" + tok[1:]) if tok.startswith("-") else ("0" + tok))
    for m in _AMOUNT_TOKEN_RE.finditer(search_in):
        start, end = m.span()
        before = search_in[start - 1] if start > 0 else ""
        after = search_in[end] if end < len(search_in) else ""
        if before in _UNCERTAIN_ADJACENT or after in _UNCERTAIN_ADJACENT:
            continue
        token = m.group(0)
        if not any(ch.isdigit() for ch in token):
            continue
        candidates.append(token.translate(_OCR_DIGIT_MAP).replace(" ", ""))
    if not candidates:
        return None
    candidate = max(candidates, key=len)
    negative = candidate.startswith("-")
    candidate = candidate.lstrip("-")
    if "," in candidate and "." in candidate:
        if candidate.rfind(",") > candidate.rfind("."):
            candidate = candidate.replace(".", "").replace(",", ".")
        else:
            candidate = candidate.replace(",", "")
    elif "," in candidate:
        if candidate.count(",") > 1:
            # Multiple commas (e.g. 1,234,567 or South Asian Lakhs/Crores 1,50,000) are thousands separators
            candidate = candidate.replace(",", "")
        else:
            parts = candidate.split(",")
            if len(parts[1]) == 3:
                candidate = candidate.replace(",", "")
            else:
                candidate = candidate.replace(",", ".")
    elif candidate.count(".") > 1:
        # Dot-only thousands groups, e.g. 1.234.567 or 1.234.56 (European).
        parts = candidate.split(".")
        if all(len(p) == 3 for p in parts[1:-1]) and 1 <= len(parts[0]) <= 3:
            candidate = "".join(parts[:-1]) + "." + parts[-1] if len(parts[-1]) != 3 else "".join(parts)
        else:
            return None
    try:
        value = Decimal(candidate)
    except InvalidOperation:
        return None
    return -abs(value) if (negative or sign < 0) else value


_QTY_RE = re.compile(r"(\d[\d,\.\s]*)\s*([A-Za-z/\.]{0,20})", re.IGNORECASE)


def parse_quantity(text: str) -> Tuple[Optional[Decimal], str]:
    """Return (quantity, normalized_unit). Unit may be '' if unknown."""
    if not text:
        return None, ""
    t = text.strip()
    negative = False
    if t.startswith("(") and ")" in t:
        # Accounting-style negative quantity, e.g. "(500) PCS".
        negative = True
        t = t[1:].replace(")", " ", 1).strip()
    elif t.startswith("-"):
        negative = True
    m = _QTY_RE.search(t)
    if not m:
        return None, ""
    qty = parse_amount(m.group(1))
    if qty is not None and negative:
        qty = -abs(qty)
    unit_raw = (m.group(2) or "").strip().lower().rstrip(".")
    unit = UNIT_ALIASES.get(unit_raw, unit_raw)
    return qty, unit


def normalize_date(text: str) -> Optional[str]:
    """Return ISO (YYYY-MM-DD) date. Ambiguous slash dates are read day-first (BD/UK convention)."""
    if not text:
        return None
    t = text.strip()
    iso = re.search(r"\b(\d{4})[-/\.](\d{1,2})[-/\.](\d{1,2})\b", t)
    if iso:
        y, mo, d = int(iso.group(1)), int(iso.group(2)), int(iso.group(3))
        try:
            return datetime(y, mo, d).date().isoformat()
        except ValueError:
            return None
    try:
        dt = date_parser.parse(t, dayfirst=True, fuzzy=True)
        return dt.date().isoformat()
    except (ValueError, OverflowError, TypeError):
        return None


def normalize_name(text: str) -> str:
    """Comparison-friendly name: lowercase, drop punctuation & company suffixes, collapse spaces."""
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"[&,.()\[\]{}\"'`]", " ", t)
    words = [w for w in t.split() if w and w not in _COMPANY_SUFFIXES]
    return " ".join(words).strip()


def normalize_port(text: str) -> str:
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"\b(port|of|the|sea|harbor|harbour|terminal)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    return " ".join(t.split())


_GOODS_STOPWORDS = {
    "the", "a", "an", "of", "and", "&", "for", "with", "to", "in", "on", "by", "goods", "as", "per",
}


def normalize_goods(text: str) -> str:
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"[^a-z0-9%\- ]", " ", t)
    words = [w for w in t.split() if w and w not in _GOODS_STOPWORDS]
    return " ".join(sorted(set(words)))


def similarity(a: str, b: str) -> float:
    """RapidFuzz token-based similarity score in [0.0, 1.0]."""
    if not a or not b:
        return 0.0
    return float(fuzz.token_set_ratio(a, b) / 100.0)


def normalize_goods_pair(a: str, b: str) -> float:
    """Evaluate similarity between two goods descriptions using RapidFuzz."""
    norm_a = normalize_goods(a)
    norm_b = normalize_goods(b)
    if not norm_a or not norm_b:
        return 0.0
    # Use token sort ratio to handle reordered word sequences
    return float(fuzz.token_sort_ratio(norm_a, norm_b) / 100.0)


def classify_match(score: float, match_threshold: float = 0.88, review_threshold: float = 0.70) -> str:
    """Three-outcome matching: MATCH, NEEDS_REVIEW, MISMATCH."""
    if score >= match_threshold:
        return "MATCH"
    if score >= review_threshold:
        return "NEEDS_REVIEW"
    return "MISMATCH"


def normalize_lc_reference(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", text).upper()
