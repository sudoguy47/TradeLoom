"""Unit tests for deterministic UCP 600 & ISBP 821 verification rules."""
from typing import Optional
import pytest
from app.services.comparison import (
    CheckOutcome,
    ComparisonContext,
    FieldMeta,
    RESULT_DISCREPANCY,
    RESULT_PASS,
)
from app.services.verification.financial_rules import (
    check_invoice_amount_vs_lc,
    check_invoice_currency_vs_lc,
)
from app.services.verification.shipment_rules import (
    check_bl_clean_on_board,
    check_bl_shipped_on_board_vs_lc_latest_shipment,
)
from app.services.verification.insurance_rules import (
    check_insurance_amount_vs_invoice,
    check_insurance_effective_date_vs_shipment,
)


class MockContext:
    """Mock ComparisonContext for fast, isolated deterministic testing of rules."""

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
        from app.services.normalization import parse_amount
        f = self.get(doc_type, field_name)
        return parse_amount(f.raw) if f else None

    def qty(self, doc_type: str, field_name: str):
        from app.services.normalization import parse_quantity
        f = self.get(doc_type, field_name)
        return parse_quantity(f.raw) if f else (None, "")


def test_currency_check_match():
    ctx = MockContext({"lc": {"currency": "USD"}, "commercial_invoice": {"currency": "USD"}})
    res = check_invoice_currency_vs_lc(ctx)
    assert res.result == RESULT_PASS


def test_currency_check_mismatch():
    ctx = MockContext({"lc": {"currency": "USD"}, "commercial_invoice": {"currency": "EUR"}})
    res = check_invoice_currency_vs_lc(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "Invoice in EUR, LC requires USD" in res.difference


def test_amount_check_within_tolerance():
    # LC: 100,000 with 5% tolerance -> up to 105,000 allowed
    ctx = MockContext({
        "lc": {"amount": "100000.00", "tolerance": "5/5"},
        "commercial_invoice": {"total_amount": "104500.00"},
    })
    res = check_invoice_amount_vs_lc(ctx)
    assert res.result == RESULT_PASS


def test_amount_check_exceeds_tolerance():
    ctx = MockContext({
        "lc": {"amount": "100000.00", "tolerance": "5/5"},
        "commercial_invoice": {"total_amount": "106000.00"},
    })
    res = check_invoice_amount_vs_lc(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "Invoice exceeds allowed LC amount" in res.difference


def test_bl_late_shipment():
    # LC latest shipment: 2026-05-31. B/L shipped on board: 2026-06-05 (Late!)
    ctx = MockContext({
        "lc": {"latest_shipment_date": "2026-05-31"},
        "bill_of_lading": {"shipped_on_board_date": "2026-06-05"},
    })
    res = check_bl_shipped_on_board_vs_lc_latest_shipment(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "Late shipment" in res.difference
    assert res.severity == "critical"


def test_bl_timely_shipment():
    ctx = MockContext({
        "lc": {"latest_shipment_date": "2026-05-31"},
        "bill_of_lading": {"shipped_on_board_date": "2026-05-20"},
    })
    res = check_bl_shipped_on_board_vs_lc_latest_shipment(ctx)
    assert res.result == RESULT_PASS


def test_bl_clean_on_board_success():
    ctx = MockContext({
        "bill_of_lading": {"clean_on_board_status": "CLEAN"},
    })
    res = check_bl_clean_on_board(ctx)
    assert res.result == RESULT_PASS


def test_bl_claused_discrepancy():
    ctx = MockContext({
        "bill_of_lading": {"clean_on_board_status": "CLAUSED: 10 cartons torn and wet"},
    })
    res = check_bl_clean_on_board(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "claused" in res.difference.lower()
    assert res.severity == "critical"


def test_insurance_minimum_110_percent_coverage():
    # Invoice: 100,000 -> 110% is 110,000
    # Insurance: 115,000 -> PASS
    ctx = MockContext({
        "lc": {"currency": "USD"},
        "commercial_invoice": {"total_amount": "100000.00"},
        "insurance_certificate": {"insured_amount": "115000.00", "currency": "USD"},
    })
    res = check_insurance_amount_vs_invoice(ctx)
    assert res.result == RESULT_PASS


def test_insurance_under_insured():
    # Invoice: 100,000 -> 110% is 110,000
    # Insurance: 105,000 -> DISCREPANCY (< 110%)
    ctx = MockContext({
        "lc": {"currency": "USD"},
        "commercial_invoice": {"total_amount": "100000.00"},
        "insurance_certificate": {"insured_amount": "105000.00", "currency": "USD"},
    })
    res = check_insurance_amount_vs_invoice(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "under-insured" in res.difference


def test_insurance_effective_date_vs_shipment():
    # B/L shipped on board: 2026-05-15. Insurance effective: 2026-05-18 (Late!)
    ctx = MockContext({
        "bill_of_lading": {"shipped_on_board_date": "2026-05-15"},
        "insurance_certificate": {"effective_date": "2026-05-18"},
    })
    res = check_insurance_effective_date_vs_shipment(ctx)
    assert res.result == RESULT_DISCREPANCY
    assert "later than shipment date" in res.difference
    assert res.severity == "critical"
