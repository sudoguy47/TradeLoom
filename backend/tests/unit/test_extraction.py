"""Unit tests for dedicated document extractors (all 7 document types) & SWIFT MT700 parser."""
from decimal import Decimal
import pytest
from app.services.extraction import PageText, classify_document, heuristic_extract


def test_classify_all_seven_types():
    assert classify_document(":20:LC-9999 :31C:260101")[0] == "lc"
    assert classify_document("COMMERCIAL INVOICE\nInvoice No: INV-100\nTotal Amount: USD 5000")[0] == "commercial_invoice"
    assert classify_document("PACKING LIST\nCarton No: 1-50\nGross Weight: 500 KGS")[0] == "packing_list"
    assert classify_document("OCEAN BILL OF LADING\nB/L No: BL-777\nPort of Loading: CHITTAGONG")[0] == "bill_of_lading"
    assert classify_document("CERTIFICATE OF ORIGIN\nCountry of Origin: BANGLADESH\nChamber of Commerce")[0] == "certificate_of_origin"
    assert classify_document("INSURANCE CERTIFICATE\nSum Insured: USD 55000\nInstitute Cargo Clauses (A)")[0] == "insurance_certificate"
    assert classify_document("INSPECTION CERTIFICATE\nInspection Agency: SGS\nConformity: Satisfactory")[0] == "inspection_certificate"


def test_swift_mt700_extraction():
    swift_text = """
:20:LC-2026-DHAKA-001
:31C:260115
:31D:260630DHAKA
:32B:USD150000,00
:39A:05/05
:44E:CHITTAGONG PORT
:44F:ROTTERDAM
:44C:260531
:45A:100% COTTON WOVEN SHIRTS
:50:EUROPE IMPORTS B.V.
AMSTERDAM, NETHERLANDS
:59:APEX GARMENTS LTD
DHAKA, BANGLADESH
"""
    pages = [PageText(page=1, text=swift_text)]
    fields = heuristic_extract("lc", pages)
    field_map = {f["field"]: f for f in fields}

    assert "lc_number" in field_map
    assert field_map["lc_number"]["raw_value"] == "LC-2026-DHAKA-001"
    assert field_map["lc_number"]["confidence"] >= 0.95

    assert "amount" in field_map
    assert Decimal(field_map["amount"]["raw_value"]) == Decimal("150000.00")

    assert "currency" in field_map
    assert field_map["currency"]["raw_value"] == "USD"

    assert "applicant" in field_map
    assert "EUROPE IMPORTS" in field_map["applicant"]["raw_value"]

    assert "beneficiary" in field_map
    assert "APEX GARMENTS" in field_map["beneficiary"]["raw_value"]

    assert "latest_shipment_date" in field_map
    assert field_map["latest_shipment_date"]["normalized_value"] == "2026-05-31"


def test_commercial_invoice_extraction():
    inv_text = """
COMMERCIAL INVOICE
Invoice No: INV-2026-888
Date: 2026-02-10
Seller: APEX GARMENTS LTD
Buyer: EUROPE IMPORTS B.V.
LC No: LC-2026-DHAKA-001
Incoterms: FOB CHITTAGONG
Total Quantity: 10,000 PCS
Total Amount: USD 150,000.00
Description of Goods: 100% COTTON WOVEN SHIRTS
"""
    pages = [PageText(page=1, text=inv_text)]
    fields = heuristic_extract("commercial_invoice", pages)
    field_map = {f["field"]: f for f in fields}

    assert field_map["invoice_number"]["raw_value"] == "INV-2026-888"
    assert field_map["currency"]["normalized_value"] == "USD"
    assert Decimal(field_map["total_amount"]["normalized_value"]) == Decimal("150000.00")
    assert field_map["lc_number"]["raw_value"] == "LC-2026-DHAKA-001"
    assert field_map["lc_number"]["normalized_value"] == "LC2026DHAKA001"
    assert Decimal(field_map["quantity"]["normalized_value"]) == Decimal("10000.00")


def test_bill_of_lading_extraction():
    bl_text = """
BILL OF LADING
B/L No: MSC-CTG-9988
Shipper: APEX GARMENTS LTD
Consignee: TO ORDER OF ISSUING BANK
Port of Loading: CHITTAGONG
Port of Discharge: ROTTERDAM
Shipped on Board Date: 2026-05-15
CLEAN ON BOARD
Number of Originals: 3/3
Vessel: MSC LEANNE Voy 404
"""
    pages = [PageText(page=1, text=bl_text)]
    fields = heuristic_extract("bill_of_lading", pages)
    field_map = {f["field"]: f for f in fields}

    assert field_map["bl_number"]["raw_value"] == "MSC-CTG-9988"
    assert field_map["shipped_on_board_date"]["normalized_value"] == "2026-05-15"
    assert field_map["clean_on_board_status"]["normalized_value"] == "CLEAN"
    assert field_map["number_of_originals"]["raw_value"] == "3/3"
    assert "chittagong" in field_map["port_of_loading"]["normalized_value"]


def test_certificate_of_origin_extraction():
    coo_text = """
CERTIFICATE OF ORIGIN
Certificate No: COO-BD-2026-01
Country of Origin: BANGLADESH
Country of Destination: NETHERLANDS
Issuing Authority: DHAKA CHAMBER OF COMMERCE & INDUSTRY
Exporter: APEX GARMENTS LTD
Consignee: EUROPE IMPORTS B.V.
Date: 2026-02-12
"""
    pages = [PageText(page=1, text=coo_text)]
    fields = heuristic_extract("certificate_of_origin", pages)
    field_map = {f["field"]: f for f in fields}

    assert field_map["certificate_number"]["raw_value"] == "COO-BD-2026-01"
    assert field_map["country_of_origin"]["normalized_value"] == "BANGLADESH"
    assert "DHAKA CHAMBER" in field_map["issuing_authority"]["raw_value"]


def test_insurance_certificate_extraction():
    ins_text = """
INSURANCE CERTIFICATE
Policy No: PL-998877
Insurer: RELIANCE INSURANCE LTD
Insured Party: APEX GARMENTS LTD
Sum Insured: USD 165,000.00
Effective Date: 2026-05-10
Institute Cargo Clauses (A)
Claims Payable at: ROTTERDAM
"""
    pages = [PageText(page=1, text=ins_text)]
    fields = heuristic_extract("insurance_certificate", pages)
    field_map = {f["field"]: f for f in fields}

    assert field_map["policy_number"]["raw_value"] == "PL-998877"
    assert Decimal(field_map["insured_amount"]["normalized_value"]) == Decimal("165000.00")
    assert field_map["currency"]["normalized_value"] == "USD"
    assert field_map["effective_date"]["normalized_value"] == "2026-05-10"
    assert "Clauses (A)" in field_map["coverage_type"]["raw_value"]


def test_inspection_certificate_extraction():
    insp_text = """
INSPECTION CERTIFICATE
Report No: SGS-BD-8822
Inspection Agency: SGS BANGLADESH LTD
Date of Inspection: 2026-05-02
Result: Goods inspected and found in order, conformity verified.
Conformity: Satisfactory
"""
    pages = [PageText(page=1, text=insp_text)]
    fields = heuristic_extract("inspection_certificate", pages)
    field_map = {f["field"]: f for f in fields}

    assert field_map["certificate_number"]["raw_value"] == "SGS-BD-8822"
    assert "SGS" in field_map["inspection_agency"]["raw_value"]
    assert field_map["inspection_date"]["normalized_value"] == "2026-05-02"
    assert field_map["conformity_statement"]["normalized_value"] == "PASSED"
