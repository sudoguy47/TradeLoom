"""Comprehensive Phase 3 regression tests for all 7 extractors, schemas, and 'other' classification."""
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.document_ai.schemas import (
    BillOfLadingSchema,
    CertificateOfOriginSchema,
    InspectionCertificateSchema,
    InsuranceCertificateSchema,
    InvoiceSchema,
    LCSchema,
    PackingListSchema,
)
from app.services.extraction import PageText, classify_document, extract_pages, heuristic_extract

SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_documents"


def _field_map(fields: list[dict]) -> dict[str, dict]:
    return {f["field"]: f for f in fields}


@pytest.mark.parametrize(
    ("filename", "text", "expected_type"),
    [
        ("welcome_letter.pdf", "Welcome to our annual partner summit in Berlin.", "other"),
        ("blank_form.pdf", "Internal memo: please update your contact preferences.", "other"),
        ("sample_notes.pdf", "Project kickoff meeting minutes and action items.", "other"),
        ("invitation_2026.pdf", "You are cordially invited to the trade conference.", "other"),
        ("cookbook.pdf", "Ingredients: flour, sugar, butter, vanilla extract.", "other"),
        ("unknown_doc.pdf", "Random administrative notice with no trade fields.", "other"),
        ("lc_001.pdf", "", "lc"),
        ("PL_2026_09.pdf", "", "packing_list"),
        ("B_L_9981.pdf", "", "bill_of_lading"),
    ],
)
def test_classification_prevents_false_positives_and_supports_other(filename: str, text: str, expected_type: str):
    doc_type, conf = classify_document(text, filename)
    assert doc_type == expected_type
    if expected_type == "other":
        assert conf <= 0.40


def test_sample_documents_all_six_verified_without_bleed():
    if not SAMPLE_DIR.exists():
        pytest.skip("sample_documents directory not present")

    expected_types = {
        "01_Letter_of_Credit_LC.pdf": "lc",
        "02_Commercial_Invoice.pdf": "commercial_invoice",
        "03_Packing_List.pdf": "packing_list",
        "04_Ocean_Bill_of_Lading.pdf": "bill_of_lading",
        "05_Certificate_of_Origin.pdf": "certificate_of_origin",
        "06_Inspection_Certificate.pdf": "inspection_certificate",
    }

    extracted_by_file: dict[str, dict[str, dict]] = {}
    for fname, dtype in expected_types.items():
        pages = extract_pages(str(SAMPLE_DIR / fname))
        detected, _ = classify_document("\n".join(p.text for p in pages), fname)
        assert detected == dtype
        fields = heuristic_extract(dtype, pages)
        assert fields, f"Expected extracted fields for {fname}"
        for f in fields:
            assert f["validation_status"] == "verified", f"{fname}:{f['field']} was {f['validation_status']}"
            assert f["bounding_box"] is not None, f"{fname}:{f['field']} missing bounding box"
        extracted_by_file[fname] = _field_map(fields)

    # A. Letter of Credit fixes
    lc = extracted_by_file["01_Letter_of_Credit_LC.pdf"]
    assert lc["lc_number"]["normalized_value"] == "LC202600117"
    assert lc["issue_date"]["normalized_value"] == "2026-09-15"
    assert lc["expiry_date"]["normalized_value"] == "2026-12-21"
    assert lc["expiry_place"]["raw_value"] == "COUNTERS OF ADVISING BANK"
    assert lc["latest_shipment_date"]["normalized_value"] == "2026-11-30"
    assert lc["tolerance"]["raw_value"] == "+/- 5% both quantity and amount"
    assert lc["quantity"]["raw_value"] == "10,000 PCS"
    assert lc["issuing_bank"]["raw_value"] == "SONALI BANK PLC, DHAKA"
    assert lc["advising_bank"]["raw_value"] == "DEUTSCHE BANK AG, HAMBURG"
    assert lc["goods_description"]["raw_value"] == "100% COTTON MENS T-SHIRTS"
    assert "Documents Required:" not in lc["goods_description"]["raw_value"]
    assert "INSPECTION" in lc["required_documents"]["raw_value"]
    assert "ALL DOCUMENTS" not in lc["required_documents"]["raw_value"]
    assert "Port of Loading" in lc["port_of_loading"]["evidence_text"]
    assert "Port of Discharge" in lc["port_of_discharge"]["evidence_text"]

    # B. Commercial Invoice fixes
    inv = extracted_by_file["02_Commercial_Invoice.pdf"]
    assert inv["lc_reference"]["normalized_value"] == "LC202600117"
    assert inv["incoterms"]["raw_value"] == "CIF HAMBURG"
    assert "\n" not in inv["incoterms"]["raw_value"]
    assert Decimal(str(inv["unit_price"]["normalized_value"])) == Decimal("13.25")
    assert inv["country_of_origin"]["raw_value"] == "BANGLADESH"
    assert inv["po_reference"]["normalized_value"] == "POGR88213"
    assert inv["goods_description"]["raw_value"] == "100% COTTON MENS T-SHIRTS"

    # C. Packing List fixes
    pl = extracted_by_file["03_Packing_List.pdf"]
    assert pl["lc_reference"]["normalized_value"] == "LC202600117"
    assert pl["packing_list_date"]["normalized_value"] == "2026-11-02"
    assert pl["goods_description"]["raw_value"] == "100% COTTON MENS T-SHIRTS"
    assert pl["total_quantity"]["raw_value"] == "10,000 PCS"
    assert pl["marks_and_numbers"]["raw_value"] == "APEX / GR-88213 / HAMBURG / CARTON 1-500"
    assert pl["measurement"]["raw_value"] == "12.6 CBM"

    # D. Bill of Lading fixes
    bl = extracted_by_file["04_Ocean_Bill_of_Lading.pdf"]
    assert bl["lc_reference"]["normalized_value"] == "LC202600117"
    assert bl["vessel"]["raw_value"] == "MSC ISKENDERUN"
    assert bl["voyage_number"]["raw_value"] == "2511E"
    assert bl["shipped_on_board_date"]["normalized_value"] == "2026-11-05"
    assert "On Board Date" in bl["shipped_on_board_date"]["evidence_text"]
    assert "Port of Discharge" in bl["port_of_discharge"]["evidence_text"]
    assert bl["freight_terms"]["normalized_value"] == "FREIGHT_PREPAID"
    assert "100% COTTON MENS T-SHIRTS" in bl["goods_description"]["raw_value"]
    assert bl["total_packages"]["raw_value"] == "500 CTNS"
    assert bl["measurement"]["raw_value"] == "12.6 CBM"

    # E. Certificate of Origin fixes
    coo = extracted_by_file["05_Certificate_of_Origin.pdf"]
    assert coo["issuing_authority"]["raw_value"] == "DHAKA CHAMBER OF COMMERCE & INDUSTRY"
    assert coo["goods_description"]["raw_value"] == "100% COTTON MENS T-SHIRTS"
    assert coo["lc_reference"]["normalized_value"] == "LC202600117"

    # F. Inspection Certificate fixes
    insp = extracted_by_file["06_Inspection_Certificate.pdf"]
    assert insp["inspection_agency"]["raw_value"] == "SGS BANGLADESH LTD."
    assert insp["inspector_name"]["raw_value"] == "R. AHMED, LEAD INSPECTOR"
    assert insp["inspection_date"]["normalized_value"] == "2026-11-03"
    assert insp["goods_inspected"]["raw_value"] == "100% COTTON MENS T-SHIRTS"
    assert insp["conformity_statement"]["raw_value"] == "SATISFACTORY — GOODS CONFORM TO ORDER SPECIFICATION"
    assert insp["conformity_statement"]["normalized_value"] == "PASSED"


def test_invoice_no_currency_fabrication_and_bounded_incoterms():
    text = """
COMMERCIAL INVOICE
Invoice No: INV-2026-404
Date: 14 November 2026
L/C No: LC-2026-00999
Description of Goods: MEN'S DENIM JACKETS
Quantity: 500 PCS
Unit Price: 24.50
Total Amount: 12,250.00
Incoterm: FOB CHITTAGONG
Country of Origin: BANGLADESH
"""
    fields = _field_map(heuristic_extract("commercial_invoice", [PageText(page=1, text=text)]))
    assert "currency" not in fields
    assert Decimal(str(fields["unit_price"]["normalized_value"])) == Decimal("24.50")
    assert Decimal(str(fields["total_amount"]["normalized_value"])) == Decimal("12250.00")
    assert fields["incoterms"]["raw_value"] == "FOB CHITTAGONG"
    assert fields["lc_reference"]["normalized_value"] == "LC202600999"


def test_packing_list_cartons_and_weight_discrepancy():
    text = """
PACKING LIST
Packing List No: PL-99
Packing List Date: 2026-11-01
L/C No: LC-2026-77
Total Quantity: 2,000 PCS
Total Cartons: 200
Gross Weight: 900.00 KGS
Net Weight: 950.00 KGS
Marks & Numbers: LOGO / BOX 1-200
"""
    fields = _field_map(heuristic_extract("packing_list", [PageText(page=1, text=text)]))
    assert fields["total_cartons"]["raw_value"] == "200"
    assert fields["total_quantity"]["raw_value"] == "2,000 PCS"
    assert fields["weight_discrepancy"]["is_valid"] is False


def test_bl_on_board_date_priority_and_commodity_false_positive_guard():
    clean_text = """
OCEAN BILL OF LADING
OCEANIC SHIPPING LINES LTD
B/L No: BL-5511
Date of Issue: 2026-10-20
Shipped on Board Date: 2026-10-25
Vessel: MV PACIFIC STAR V. 12E
Port of Loading: CHITTAGONG
Port of Discharge: HAMBURG
Description of Goods: 100 MT BROKEN WHITE RICE AND USED AGRICULTURAL MACHINERY PARTS
Freight: FREIGHT PREPAID
"""
    fields = _field_map(heuristic_extract("bill_of_lading", [PageText(page=1, text=clean_text)]))
    assert fields["shipped_on_board_date"]["normalized_value"] == "2026-10-25"
    assert fields["clean_on_board_status"]["normalized_value"] == "CLEAN"
    assert fields["carrier"]["raw_value"] == "OCEANIC SHIPPING LINES LTD"
    assert fields["vessel"]["raw_value"] == "MV PACIFIC STAR"
    assert fields["voyage_number"]["raw_value"] == "12E"


def test_insurance_certificate_extended_fields_and_no_fake_currency():
    text = """
INSURANCE CERTIFICATE
Policy No: INS-2026-501
L/C No: LC-2026-00117
Insurance Company: GREEN DELTA INSURANCE PLC
Insured Party: APEX GARMENTS LTD
Beneficiary: SONALI BANK PLC
Insured Amount: EUR 145,750.00
Insured for 110% of CIF Value
Conditions: Institute Cargo Clauses (A)
Effective Date: 2026-11-04
Expiry Date: 2026-12-31
Claims Payable at: HAMBURG, GERMANY
Vessel / Voyage: MSC ISKENDERUN V. 2511E
"""
    fields = _field_map(heuristic_extract("insurance_certificate", [PageText(page=1, text=text)]))
    assert fields["currency"]["normalized_value"] == "EUR"
    assert Decimal(str(fields["insured_amount"]["normalized_value"])) == Decimal("145750.00")
    assert Decimal(str(fields["coverage_percentage"]["normalized_value"])) == Decimal("110.0")
    assert fields["beneficiary"]["raw_value"] == "SONALI BANK PLC"
    assert fields["expiry_date"]["normalized_value"] == "2026-12-31"
    assert fields["lc_reference"]["normalized_value"] == "LC202600117"
    assert "Institute Cargo Clauses (A)" in fields["coverage_type"]["raw_value"]
    assert fields["shipment_details"]["raw_value"] == "MSC ISKENDERUN V. 2511E"

    # Also validate without currency symbol/code — must not invent "USD"
    no_curr_fields = _field_map(
        heuristic_extract("insurance_certificate", [PageText(page=1, text="Policy No: INS-1\nInsured Amount: 50,000.00")])
    )
    assert "currency" not in no_curr_fields


def test_all_seven_schemas_have_empty_or_null_safe_defaults():
    # None of the schemas should invent business data like "USD" or "3/3" on blank init
    assert LCSchema().currency == ""
    assert LCSchema().amount is None
    assert InvoiceSchema().currency == ""
    assert InvoiceSchema().quantity_unit == ""
    assert PackingListSchema().total_quantity is None
    assert BillOfLadingSchema().is_clean_on_board is None
    assert BillOfLadingSchema().number_of_originals == ""
    assert BillOfLadingSchema().freight_terms == ""
    assert CertificateOfOriginSchema().is_certified is None
    assert InspectionCertificateSchema().is_approved is None
    assert InspectionCertificateSchema().quality_result == ""
    assert InsuranceCertificateSchema().currency == ""
    assert InsuranceCertificateSchema().coverage_percentage is None
