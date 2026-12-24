"""Financial amount-accuracy regression suite (Phase 2).

Covers the ingress/conversion holes found in the amount audit:
parenthesized/trailing negatives, OCR confusables silently becoming
fragments, dot-only thousands groups, scale-suffix rejection, LC
tolerance parsing, cross-currency amount comparison, ROUND_HALF_UP
quantization, and decimal insurance percentages.
"""
from decimal import Decimal
from typing import Optional

from app.services.comparison import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_PASS,
    RESULT_REVIEW,
    FieldMeta,
)
from app.services.document_ai.extractors.common import parse_currency_and_amount
from app.services.normalization import parse_amount, parse_quantity
from app.services.verification.financial_rules import (
    check_invoice_arithmetic,
    check_invoice_amount_vs_lc,
    check_quantity_invoice_vs_lc,
    parse_lc_tolerance_ratio,
)
from app.services.verification.insurance_rules import check_insurance_amount_vs_invoice


class MockContext:
    """Minimal ComparisonContext double (mirrors test_verification.py)."""

    def __init__(self, fields: dict[str, dict[str, str]], docs: Optional[dict] = None):
        self.fields = {}
        self.docs = docs or {k: True for k in fields.keys()}
        for doc_type, f_dict in fields.items():
            self.fields[doc_type] = {}
            for fname, val in f_dict.items():
                self.fields[doc_type][fname] = FieldMeta(
                    raw=val,
                    normalized=val,
                    confidence=1.0,
                    page=1,
                    evidence_text=f"{fname}: {val}",
                    verification_status="verified",
                    document_id=f"doc_{doc_type}",
                    filename=f"{doc_type}.pdf",
                )

    def get(self, doc_type: str, field_name: str) -> Optional[FieldMeta]:
        return self.fields.get(doc_type, {}).get(field_name)

    def ev(self, doc_type: str, field_name: str):
        f = self.get(doc_type, field_name)
        if not f:
            return []
        from app.services.comparison import EvidenceRef

        return [EvidenceRef(f.document_id, f.filename, f.page, f.evidence_text, field_name)]

    def num(self, doc_type: str, field_name: str):
        f = self.get(doc_type, field_name)
        return parse_amount(f.raw) if f else None

    def qty(self, doc_type: str, field_name: str):
        f = self.get(doc_type, field_name)
        return parse_quantity(f.raw) if f else (None, "")


# ---------------------------------------------------------------------------
# parse_amount: signs and formats
# ---------------------------------------------------------------------------

def test_parse_amount_parenthesized_negative():
    assert parse_amount("(1,234.00)") == Decimal("-1234.00")
    assert parse_amount("USD (1,234.00)") == Decimal("-1234.00")


def test_parse_amount_trailing_and_unicode_minus():
    assert parse_amount("1,234.00-") == Decimal("-1234.00")
    assert parse_amount("−500.00") == Decimal("-500.00")
    assert parse_amount("-500.00") == Decimal("-500.00")


def test_parse_amount_dot_only_thousands_groups():
    assert parse_amount("1.234.567") == Decimal("1234567")
    assert parse_amount("1.234.56") == Decimal("1234.56")


def test_parse_amount_existing_formats_preserved():
    assert parse_amount("$150,000.00") == Decimal("150000.00")
    assert parse_amount("150.000,50") == Decimal("150000.50")
    assert parse_amount("1,50,000.00") == Decimal("150000.00")  # lakh grouping
    assert parse_amount("150,50") == Decimal("150.50")  # comma decimal
    assert parse_amount("45,200") == Decimal("45200")
    assert parse_amount("invalid") is None


# ---------------------------------------------------------------------------
# parse_amount: OCR confusables must not silently become fragments
# ---------------------------------------------------------------------------

def test_parse_amount_ocr_letter_o_inside_number():
    # Previously returned Decimal("0.00") from the longest digit fragment.
    assert parse_amount("USD 150,O00.00") == Decimal("150000.00")
    assert parse_amount("1O,OOO") == Decimal("10000")


def test_parse_amount_ocr_letter_l_as_one():
    assert parse_amount("l25,OOO.00") == Decimal("125000.00")


def test_parse_amount_ambiguous_s_b_tokens_rejected():
    # S~5 / B~8 are too ambiguous to auto-correct: uncertain -> None
    # (surfaces as insufficient evidence) instead of a wrong fragment.
    assert parse_amount("1B5") is None
    assert parse_amount("S00") is None


def test_parse_amount_scale_suffix_rejected():
    # "150k" must not silently become 150 (a 1000x understatement).
    assert parse_amount("150k") is None


def test_parse_quantity_negative_forms():
    qty, unit = parse_quantity("-500 PCS")
    assert qty == Decimal("-500") and unit == "piece"
    qty, unit = parse_quantity("(500) PCS")
    assert qty == Decimal("-500") and unit == "piece"


def test_parse_currency_and_amount_yen_and_word_forms():
    curr, amt = parse_currency_and_amount("¥150,000")
    assert curr == "JPY" and amt == Decimal("150000")
    curr, amt = parse_currency_and_amount("150,000 dollars")
    assert curr == "USD" and amt == Decimal("150000")


# ---------------------------------------------------------------------------
# LC tolerance parsing
# ---------------------------------------------------------------------------

def test_tolerance_slash_and_percent_forms():
    ctx = MockContext({"lc": {"tolerance": "5/5"}})
    assert parse_lc_tolerance_ratio(ctx) == Decimal("0.05")
    ctx = MockContext({"lc": {"tolerance": "+/- 2.5%"}})
    assert parse_lc_tolerance_ratio(ctx) == Decimal("0.025")


def test_tolerance_ignores_preceding_bare_numbers():
    # The year/days preceding the tolerance must not be taken as the %.
    ctx = MockContext({"lc": {"tolerance": "Valid 30 days from 2026, tolerance 5%"}})
    assert parse_lc_tolerance_ratio(ctx) == Decimal("0.05")
    ctx = MockContext({"lc": {"tolerance": "no tolerance mentioned in 2026"}})
    assert parse_lc_tolerance_ratio(ctx) == Decimal("0")


# ---------------------------------------------------------------------------
# Cross-document amount validation
# ---------------------------------------------------------------------------

def test_amount_check_at_exact_limit_passes():
    ctx = MockContext({
        "lc": {"amount": "100000.00", "tolerance": "5/5", "currency": "USD"},
        "commercial_invoice": {"total_amount": "105000.00", "currency": "USD"},
    })
    assert check_invoice_amount_vs_lc(ctx).result == RESULT_PASS


def test_amount_check_cross_currency_is_review_not_numeric_compare():
    ctx = MockContext({
        "lc": {"amount": "100000.00", "tolerance": "5/5", "currency": "USD"},
        "commercial_invoice": {"total_amount": "100000.00", "currency": "EUR"},
    })
    res = check_invoice_amount_vs_lc(ctx)
    assert res.result == RESULT_REVIEW
    assert "Currencies differ" in res.difference


def test_invoice_arithmetic_uses_half_up_quantization():
    # 1 x 2.345 -> 2.35 under ROUND_HALF_UP (2.34 under banker's rounding).
    ctx = MockContext({
        "commercial_invoice": {"quantity": "1 PCS", "unit_price": "2.345", "total_amount": "2.35"},
    })
    res = check_invoice_arithmetic(ctx)
    assert res.result == RESULT_PASS
    assert res.expected == "2.35"


def test_insurance_decimal_percentage_from_lc():
    # 115.5% of 100,000 = 115,500 required; 115,200 insured is under-insured.
    # (Integer-only parsing would use 115% -> 115,000 and wrongly pass.)
    ctx = MockContext({
        "insurance_certificate": {"insured_amount": "115200.00", "currency": "USD"},
        "commercial_invoice": {"total_amount": "100000.00", "currency": "USD"},
        "lc": {"currency": "USD", "insurance_conditions": "Cover 115.5% of CIF value"},
    })
    res = check_insurance_amount_vs_invoice(ctx)
    assert res.result == RESULT_DISCREPANCY


# ---------------------------------------------------------------------------
# Stress-test regressions (independent verification pass)
# ---------------------------------------------------------------------------

def test_parse_amount_leading_dot_cents():
    # ".50" must not degrade to the integer fragment 50 (100x error).
    assert parse_amount(".50") == Decimal("0.50")
    assert parse_amount("-.50") == Decimal("-0.50")


def test_invoice_arithmetic_negative_credit_mismatch_fails():
    # Expected -200 vs total -150: mismatched credit-note arithmetic must
    # fail (previously delta was negative, so everything "passed").
    ctx = MockContext({
        "commercial_invoice": {"quantity": "-2 PCS", "unit_price": "100.00", "total_amount": "-150.00"},
    })
    assert check_invoice_arithmetic(ctx).result == RESULT_DISCREPANCY
    ctx_ok = MockContext({
        "commercial_invoice": {"quantity": "-2 PCS", "unit_price": "100.00", "total_amount": "-200.00"},
    })
    assert check_invoice_arithmetic(ctx_ok).result == RESULT_PASS


def test_amount_check_zero_lc_amount_is_insufficient_not_crash():
    ctx = MockContext({
        "lc": {"amount": "0.00", "tolerance": "5/5", "currency": "USD"},
        "commercial_invoice": {"total_amount": "100.00", "currency": "USD"},
    })
    assert check_invoice_amount_vs_lc(ctx).result == RESULT_INSUFFICIENT


def test_amount_check_negative_invoice_is_review():
    ctx = MockContext({
        "lc": {"amount": "100000.00", "tolerance": "5/5", "currency": "USD"},
        "commercial_invoice": {"total_amount": "-5000.00", "currency": "USD"},
    })
    assert check_invoice_amount_vs_lc(ctx).result == RESULT_REVIEW


def test_quantity_zero_lc_with_nonzero_invoice_is_insufficient():
    ctx = MockContext({
        "lc": {"quantity": "0 PCS", "tolerance": ""},
        "commercial_invoice": {"quantity": "500 PCS"},
    })
    assert check_quantity_invoice_vs_lc(ctx).result == RESULT_INSUFFICIENT


def test_insurance_zero_base_is_insufficient():
    ctx = MockContext({
        "insurance_certificate": {"insured_amount": "100.00", "currency": "USD"},
        "commercial_invoice": {"total_amount": "0.00", "currency": "USD"},
        "lc": {"currency": "USD"},
    })
    assert check_insurance_amount_vs_invoice(ctx).result == RESULT_INSUFFICIENT
