"""Unit tests for data normalization and RapidFuzz fuzzy matching."""
from decimal import Decimal
import pytest
from app.services.normalization import (
    classify_match,
    normalize_currency,
    normalize_date,
    normalize_goods,
    normalize_goods_pair,
    normalize_name,
    parse_amount,
    parse_quantity,
    similarity,
)


def test_normalize_currency():
    assert normalize_currency("US Dollar") == "USD"
    assert normalize_currency("$") == "USD"
    assert normalize_currency("€") == "EUR"
    assert normalize_currency("£") == "GBP"
    assert normalize_currency("BDT") == "BDT"
    assert normalize_currency("Tk.") == "BDT"
    assert normalize_currency("unknown") == "UNKNOWN"


def test_parse_amount_decimal():
    assert parse_amount("$150,000.00") == Decimal("150000.00")
    assert parse_amount("150.000,50") == Decimal("150000.50")
    assert parse_amount("45,200") == Decimal("45200")
    assert parse_amount("invalid") is None


def test_parse_quantity_and_units():
    qty, unit = parse_quantity("10,000 PCS")
    assert qty == Decimal("10000")
    assert unit == "piece"

    qty, unit = parse_quantity("500 CTNS")
    assert qty == Decimal("500")
    assert unit == "carton"

    qty, unit = parse_quantity("1,250.50 KGS")
    assert qty == Decimal("1250.50")
    assert unit == "kg"


def test_normalize_date():
    assert normalize_date("2026-05-15") == "2026-05-15"
    assert normalize_date("15/05/2026") == "2026-05-15"
    assert normalize_date("15 May 2026") == "2026-05-15"
    assert normalize_date("not a date") is None


def test_normalize_company_name():
    assert normalize_name("Apex Garments Ltd.") == "apex garments"
    assert normalize_name("Apex Garments Limited") == "apex garments"
    assert normalize_name("EUROPE IMPORTS B.V.") == "europe imports b v"


def test_rapidfuzz_similarity_and_classification():
    s1 = "Apex Garments Limited"
    s2 = "Apex Garments Ltd"
    score = similarity(normalize_name(s1), normalize_name(s2))
    assert score >= 0.95
    assert classify_match(score) == "MATCH"

    # Subtle difference
    s3 = "Apex Textiles Ltd"
    score_diff = similarity(normalize_name(s1), normalize_name(s3))
    assert score_diff < 0.85
    assert classify_match(score_diff) in ("NEEDS_REVIEW", "MISMATCH")


def test_goods_pair_similarity():
    g1 = "100% Cotton Woven Men's Shirts"
    g2 = "Men's Woven Shirts, 100% Cotton"
    sim = normalize_goods_pair(g1, g2)
    assert sim >= 0.90
