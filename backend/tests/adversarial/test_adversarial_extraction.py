"""Adversarial tests for document extraction, commodity false-positives, and number parsing."""
import pytest
from decimal import Decimal

from app.services.normalization import parse_amount, parse_quantity
from app.services.document_ai.extractors.bill_of_lading_extractor import BillOfLadingExtractor
from app.services.document_ai.pdf_reader import PageData, PDFReader


def test_bl_clean_on_board_commodity_false_positive_avoided():
    """
    Adversarial test:
    Commodity descriptions such as 'Broken White' (garment color) or 'Broken Rice'
    must NOT cause the Bill of Lading to be falsely classified as CLAUSED.
    """
    # 1. Broken White T-shirts
    pages_white = [PageData(
        page_number=1,
        text="OCEAN BILL OF LADING\nB/L No: MSCU987654\nShipper: APEX GARMENTS LTD\n"
             "Consignee: TO THE ORDER\nGoods: 100% COTTON MENS T-SHIRTS\n"
             "COLOR: BROKEN WHITE\nPACKING: 500 CARTONS\nSHIPPED ON BOARD DATE: 2026-05-10"
    )]
    res_white = BillOfLadingExtractor.extract(pages_white)
    clean_white = next(f for f in res_white if f.field == "clean_on_board_status")
    assert clean_white.normalized_value == "CLEAN", f"Expected CLEAN, got {clean_white.raw_value}"
    assert clean_white.is_valid is True

    # 2. Thai Broken Rice (HS Code 1006.40)
    pages_rice = [PageData(
        page_number=1,
        text="OCEAN BILL OF LADING\nB/L No: ONEY123456\nShipper: BANGKOK RICE MILLS\n"
             "Consignee: DHAKA GRAIN CORP\nGoods: THAI WHITE BROKEN RICE 5PCT\n"
             "PACKING: 2000 BAGS\nSHIPPED ON BOARD DATE: 2026-05-10"
    )]
    res_rice = BillOfLadingExtractor.extract(pages_rice)
    clean_rice = next(f for f in res_rice if f.field == "clean_on_board_status")
    assert clean_rice.normalized_value == "CLEAN", f"Expected CLEAN, got {clean_rice.raw_value}"
    assert clean_rice.is_valid is True


def test_bl_real_claused_notation_detected():
    """A transport document with real packaging defect notations must be marked CLAUSED."""
    pages_damaged = [PageData(
        page_number=1,
        text="OCEAN BILL OF LADING\nB/L No: MAEU543210\nShipper: EXPORTER LTD\n"
             "Remark: 15 cartons damaged and torn bags\n"
             "PACKING: 500 CARTONS\nSHIPPED ON BOARD DATE: 2026-05-10"
    )]
    res_damaged = BillOfLadingExtractor.extract(pages_damaged)
    clean_field = next(f for f in res_damaged if f.field == "clean_on_board_status")
    assert clean_field.normalized_value == "CLAUSED"
    assert clean_field.is_valid is False
    assert "damaged" in clean_field.raw_value.lower() or "torn" in clean_field.raw_value.lower()


def test_south_asian_lakh_and_crore_number_parsing():
    """
    Adversarial test: South Asian number formatting (e.g. 1,50,000 or 10,00,000)
    common in Bangladesh/India trade documents must be parsed correctly as Decimals.
    """
    assert parse_amount("1,50,000") == Decimal("150000")
    assert parse_amount("10,00,000") == Decimal("1000000")
    assert parse_amount("1,50,000.00") == Decimal("150000.00")
    assert parse_amount("25,00,000.50") == Decimal("2500000.50")

    qty, unit = parse_quantity("1,50,000 pcs")
    assert qty == Decimal("150000")
    assert unit == "piece"

    qty_cr, unit_cr = parse_quantity("10,00,000 cartons")
    assert qty_cr == Decimal("1000000")
    assert unit_cr == "carton"
