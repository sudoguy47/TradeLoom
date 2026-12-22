"""Unit tests for Phase 2 evidence grounding, controlled normalization, and validation."""
from unittest.mock import patch

from app.services.ai_config import AiConfig
from app.services.document_ai.evidence import (
    ground_value_in_pages,
    locate_evidence,
    validate_field_evidence,
)
from app.services.document_ai.ocr_engine import OCRBox
from app.services.document_ai.pdf_reader import PageData
from app.services.extraction import PageText, llm_extract


def _sample_page() -> PageData:
    return PageData(
        page_number=1,
        width=595.0,
        height=842.0,
        text=(
            "COMMERCIAL INVOICE\n"
            "Invoice No: INV-2026-0042\n"
            "Invoice Date: 02 November 2026\n"
            "Exporter:   APEX   GARMENTS   LTD\n"
            "Description of Goods:\n"
            "100% COTTON MENS\n"
            "WOVEN T-SHIRTS\n"
            "Total Amount: USD 132,500.00\n"
            "Tolerance: +/- 5%\n"
        ),
        blocks=[
            {"bbox": [50.0, 40.0, 220.0, 55.0], "text": "Invoice No: INV-2026-0042"},
            {"bbox": [50.0, 60.0, 240.0, 75.0], "text": "Invoice Date: 02 November 2026"},
            {"bbox": [50.0, 80.0, 280.0, 95.0], "text": "Exporter:   APEX   GARMENTS   LTD"},
            {"bbox": [50.0, 100.0, 260.0, 115.0], "text": "100% COTTON MENS"},
            {"bbox": [50.0, 116.0, 240.0, 130.0], "text": "WOVEN T-SHIRTS"},
            {"bbox": [50.0, 140.0, 290.0, 155.0], "text": "Total Amount: USD 132,500.00"},
            {"bbox": [50.0, 160.0, 200.0, 175.0], "text": "Tolerance: +/- 5%"},
        ],
    )


def test_exact_match():
    page = _sample_page()
    res = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=1,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[page],
        bbox=[50.0, 40.0, 220.0, 55.0],
    )
    assert res.status == "verified"
    assert res.match_type == "exact"
    assert res.page_valid is True
    assert res.bbox_valid is True
    assert res.matched_evidence_text == "Invoice No: INV-2026-0042"


def test_whitespace_differences():
    page = _sample_page()
    res = validate_field_evidence(
        field_name="exporter",
        raw_value="APEX GARMENTS LTD",
        normalized_value="apex garments",
        page_number=1,
        evidence_text="Exporter: APEX GARMENTS LTD",
        pages=[page],
        bbox=[50.0, 80.0, 280.0, 95.0],
    )
    assert res.status == "verified"
    assert res.match_type == "whitespace"
    # Preserves original page whitespace in matched_evidence_text
    assert res.matched_evidence_text == "Exporter:   APEX   GARMENTS   LTD"


def test_line_breaks_and_multiline_bbox():
    page = _sample_page()
    pno, bbox, ev = locate_evidence([page], "100% COTTON MENS WOVEN T-SHIRTS")
    assert pno == 1
    assert bbox == [50.0, 100.0, 260.0, 130.0]
    assert "100% COTTON MENS\nWOVEN T-SHIRTS" in ev

    res = validate_field_evidence(
        field_name="goods_description",
        raw_value="100% COTTON MENS WOVEN T-SHIRTS",
        normalized_value="100% COTTON MENS WOVEN T-SHIRTS",
        page_number=pno,
        evidence_text=ev,
        pages=[page],
        bbox=bbox,
    )
    assert res.status == "verified"
    assert res.match_type == "multiline"
    assert res.bbox_valid is True


def test_ocr_character_errors_preserve_original_evidence_and_guard_numbers():
    ocr_page = PageData(
        page_number=1,
        width=595.0,
        height=842.0,
        is_scanned=True,
        extraction_method="rapidocr_onnx",
        text="Port of Loading: CHlTTAG0NG, BANGLADESH\nExporter: APEX GARMENT5 LTD\nAmount: USD 150,000.00",
        ocr_boxes=[
            OCRBox(text="Port of Loading: CHlTTAG0NG, BANGLADESH", bbox=[60.0, 100.0, 500.0, 130.0], confidence=0.84, page=1, engine_name="rapidocr_onnx", engine_version="1.2.3"),
            OCRBox(text="Exporter: APEX GARMENT5 LTD", bbox=[60.0, 140.0, 480.0, 170.0], confidence=0.82, page=1, engine_name="rapidocr_onnx", engine_version="1.2.3"),
            OCRBox(text="Amount: USD 150,000.00", bbox=[60.0, 180.0, 420.0, 210.0], confidence=0.91, page=1, engine_name="rapidocr_onnx", engine_version="1.2.3"),
        ],
    )

    grounded = ground_value_in_pages("exporter", "APEX GARMENTS LTD", [ocr_page])
    assert grounded is not None
    assert grounded.status == "needs_review"
    assert grounded.match_type == "ocr_fuzzy"
    # Original OCR evidence is preserved verbatim rather than overwritten
    assert "APEX GARMENT5 LTD" in grounded.matched_evidence_text

    # Numeric safeguard: a different number must NOT fuzzy-match as OCR noise
    bad_num = ground_value_in_pages("total_amount", "USD 150,001.00", [ocr_page])
    assert bad_num is None


def test_numeric_currency_and_percentage_normalization():
    page = _sample_page()

    # Numeric comma/decimal normalization
    num_res = validate_field_evidence(
        field_name="total_amount",
        raw_value="132500.00",
        normalized_value="132500.00",
        page_number=1,
        evidence_text="Total Amount: USD 132,500.00",
        pages=[page],
    )
    assert num_res.status == "verified"
    assert num_res.match_type == "numeric"

    # Currency alias normalization ($ -> USD)
    dollar_page = PageData(page_number=1, text="Invoice Total: $150,000.00")
    curr_grounded = ground_value_in_pages("currency", "USD", [dollar_page])
    assert curr_grounded is not None
    assert curr_grounded.status == "verified"
    assert curr_grounded.match_type == "currency"
    assert "$150,000.00" in curr_grounded.matched_evidence_text

    # Percentage normalization (5.0 -> +/- 5%)
    pct_res = validate_field_evidence(
        field_name="tolerance",
        raw_value="5.0",
        normalized_value="5.0",
        page_number=1,
        evidence_text="Tolerance: +/- 5%",
        pages=[page],
    )
    assert pct_res.status == "verified"
    assert pct_res.match_type == "percentage"


def test_date_normalization_including_swift_yymmdd():
    page = _sample_page()
    date_res = validate_field_evidence(
        field_name="invoice_date",
        raw_value="2026-11-02",
        normalized_value="2026-11-02",
        page_number=1,
        evidence_text="Invoice Date: 02 November 2026",
        pages=[page],
    )
    assert date_res.status == "verified"
    assert date_res.match_type == "date"

    swift_page = PageData(page_number=1, text=":31C:260115\n:44C:261130")
    swift_grounded = ground_value_in_pages("latest_shipment_date", "2026-11-30", [swift_page])
    assert swift_grounded is not None
    assert swift_grounded.status == "verified"
    assert swift_grounded.match_type == "date"
    assert "261130" in swift_grounded.matched_evidence_text


def test_incorrect_page_references_rejected():
    p1 = _sample_page()
    p2 = PageData(page_number=2, width=595.0, height=842.0, text="Continuation sheet without invoice number.")

    # Out-of-range page
    oob = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=99,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[p1, p2],
    )
    assert oob.status == "unverified"
    assert oob.page_valid is False

    # None page
    none_page = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=None,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[p1, p2],
    )
    assert none_page.status == "unverified"
    assert none_page.page_valid is False

    # Evidence exists on page 1, but field claims page 2
    wrong_page = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=2,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[p1, p2],
    )
    assert wrong_page.status == "unverified"


def test_missing_evidence_never_fabricated():
    page = _sample_page()

    missing_ev = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=1,
        evidence_text="",
        pages=[page],
    )
    assert missing_ev.status == "unverified"
    assert missing_ev.matched_evidence_text == ""

    # locate_evidence must return (None, None, "") on unfound text rather than fabricating page 1
    pno, bbox, snippet = locate_evidence([page], "NON-EXISTENT-VALUE-999")
    assert pno is None
    assert bbox is None
    assert snippet == ""


def test_incorrect_bounding_boxes_flagged_for_review():
    page = _sample_page()

    # Inverted coordinates x0 >= x1
    inv_bbox = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=1,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[page],
        bbox=[220.0, 40.0, 50.0, 55.0],
    )
    assert inv_bbox.status == "needs_review"
    assert inv_bbox.bbox_valid is False

    # Exceeds page dimensions
    oob_bbox = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=1,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[page],
        bbox=[50.0, 40.0, 1200.0, 55.0],
    )
    assert oob_bbox.status == "needs_review"
    assert oob_bbox.bbox_valid is False

    # Points to a completely wrong block on the page (Tolerance block instead of Invoice No block)
    wrong_block_bbox = validate_field_evidence(
        field_name="invoice_number",
        raw_value="INV-2026-0042",
        normalized_value="INV20260042",
        page_number=1,
        evidence_text="Invoice No: INV-2026-0042",
        pages=[page],
        bbox=[50.0, 160.0, 200.0, 175.0],
    )
    assert wrong_block_bbox.status == "needs_review"
    assert wrong_block_bbox.bbox_valid is False


def test_anchor_prevents_wrong_block_collision_and_llm_grounding_handles_normalized_fields():
    page = PageData(
        page_number=1,
        width=595.0,
        height=842.0,
        text=(
            "Incoterm:\nCIF CHITTAGONG\n"
            "Port of Loading:\nCHITTAGONG, BANGLADESH\n"
            "Invoice Date: 02 November 2026\n"
            "Total Amount: USD 132,500.00\n"
        ),
        blocks=[
            {"bbox": [50.0, 40.0, 200.0, 55.0], "text": "Incoterm:\nCIF CHITTAGONG"},
            {"bbox": [50.0, 70.0, 260.0, 85.0], "text": "Port of Loading:\nCHITTAGONG, BANGLADESH"},
            {"bbox": [50.0, 100.0, 240.0, 115.0], "text": "Invoice Date: 02 November 2026"},
            {"bbox": [50.0, 130.0, 260.0, 145.0], "text": "Total Amount: USD 132,500.00"},
        ],
    )

    pno, bbox, ev = locate_evidence(
        [page],
        "CHITTAGONG",
        anchor_text="Port of Loading:\nCHITTAGONG, BANGLADESH",
    )
    assert pno == 1
    assert bbox == [50.0, 70.0, 260.0, 85.0]
    assert "Port of Loading" in ev

    # LLM returns ISO date & normalized float-like total_amount plus one hallucinated field
    llm_json = (
        '{"invoice_date": "2026-11-02", "total_amount": 132500.00, '
        '"invoice_number": "HALLUCINATED-999", "currency": "USD"}'
    )
    cfg = AiConfig(provider="openai", api_key="sk-test", model="gpt-4o-mini", source="environment")
    pt = PageText(page=page.page_number, text=page.text, blocks=page.blocks, width=page.width, height=page.height)
    with patch("app.services.extraction._llm_call", return_value=llm_json):
        extracted = llm_extract("commercial_invoice", [pt], "inv.pdf", config=cfg)

    by_field = {f["field"]: f for f in extracted}
    assert "invoice_number" not in by_field  # Hallucination rejected
    assert by_field["invoice_date"]["validation_status"] == "verified"
    assert "02 November 2026" in by_field["invoice_date"]["evidence_text"]
    assert by_field["invoice_date"]["bounding_box"] == [50.0, 100.0, 240.0, 115.0]
    assert by_field["total_amount"]["validation_status"] == "verified"
    assert "132,500.00" in by_field["total_amount"]["evidence_text"]
