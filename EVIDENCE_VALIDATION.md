# TradeLoom Evidence Grounding & Validation Strategy

## Goals
1. Every extracted field's evidence must originate from the correct source document and a valid 1-indexed page.
2. Evidence text must be traceable to actual digital (`PyMuPDF`) or OCR (`RapidOCR`) text.
3. Bounding boxes must refer to valid coordinates within page bounds and align with overlapping spatial text blocks.
4. Normalized values (amounts, quantities, percentages, currencies, dates including SWIFT `YYMMDD`, multiline spans) retain an explicit link to their verbatim source text.
5. Unverifiable values are marked `unverified` or `needs_review`; evidence is never fabricated.

## Implementation (`app/services/document_ai/evidence.py`)

### 1. Spatial Anchoring (`locate_evidence`)
- Accepts `pages`, `value`, optional `anchor_text` (label + value match context), and `preferred_page`.
- Searches spatial units (`blocks` or `ocr_boxes`) first for `anchor_text`, then `value`:
  - Single-block normalized-whitespace match.
  - Tightest multiline match across 2–4 consecutive blocks (requiring both start and end blocks to be necessary), computing the union bounding box `[min_x0, min_y0, max_x1, max_y1]`.
  - Falls back to verbatim whitespace-flexible search in `page.text` (returning `bbox=None`).
- Returns `(None, None, "")` when no match exists (never fabricates `page=1` or synthetic text).

### 2. Controlled Evidence Validation (`validate_field_evidence`)
- Checks non-empty `raw_value` and `evidence_text`.
- Checks `page_number` is a valid 1-indexed `int` belonging to `pages`.
- Traces `evidence_text` to `target_page.text` and links `raw_value`/`normalized_value` to that source text via:
  - `exact`, `whitespace`, `multiline`
  - `currency` (`$`, `US$`, `US Dollar`, ISO codes including SWIFT `:32B:USD150000,00`)
  - `date` (ISO, narrative month, `DD/MM/YYYY`, SWIFT `YYMMDD`)
  - `percentage` (`5.0` ↔ `+/- 5%`)
  - `numeric` (`Decimal` equivalence across commas/European decimals/South Asian lakhs)
  - `ocr_fuzzy` (controlled homoglyph folding + RapidFuzz partial ratio `>= 88` with strict numeric agreement; flagged `needs_review`)
- Validates `bbox` via `validate_bounding_box()` (4 finite coords, `x0 < x1`, `y0 < y1`, non-negative, within page bounds including 200 DPI OCR scaling, and overlapping text blocks support the field).

### 3. LLM Grounding (`ground_value_in_pages` in `extraction.py`)
- Replaces the legacy `str_val[:20].lower()` substring probe in `llm_extract()`.
- Grounds normalized LLM outputs (dates, amounts, currencies, percentages, multiline text, OCR-noisy spans) against source pages, retaining the verbatim source excerpt, page number, bounding box, and `validation_status`.
- Ungrounded LLM outputs are discarded.
