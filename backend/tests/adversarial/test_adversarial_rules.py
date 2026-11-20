"""Adversarial tests for UCP 600 & ISBP 821 deterministic rules."""
import pytest
from decimal import Decimal
from sqlalchemy.orm import Session

from app.models import Audit, Document, ExtractedField, Organization, User
from app.services.verification.context import ComparisonContext, RESULT_DISCREPANCY, RESULT_PASS
from app.services.verification.document_rules import check_coo_parties_and_country
from app.services.verification.insurance_rules import check_insurance_amount_vs_invoice
from app.services.comparison import check_quantity_invoice_vs_lc


def test_coo_country_mismatch_against_lc_flagged(db_session: Session):
    """
    Adversarial test:
    Under ISBP 821 paragraph L2, Certificate of Origin must correspond with credit requirements.
    If the invoice does NOT state origin, but the LC stipulates Bangladesh origin,
    and COO certifies India, it MUST be flagged as a discrepancy (not a false pass).
    """
    org = Organization(name="Test Org COO", slug="test-org-coo")
    user = User(email="coo@example.com", full_name="COO Tester", password_hash="dummy")
    db_session.add_all([org, user])
    db_session.flush()

    audit = Audit(organization_id=org.id, reference="TG-COO-001", owner_id=user.id)
    db_session.add(audit)
    db_session.flush()

    # LC requires Bangladesh
    lc_doc = Document(
        audit_id=audit.id, original_filename="LC.pdf", stored_path="p",
        sha256="h1", document_type="lc", status="processed", uploaded_by=user.id
    )
    # COO certifies India
    coo_doc = Document(
        audit_id=audit.id, original_filename="COO.pdf", stored_path="p",
        sha256="h2", document_type="certificate_of_origin", status="processed", uploaded_by=user.id
    )
    # Invoice has no origin field
    inv_doc = Document(
        audit_id=audit.id, original_filename="Invoice.pdf", stored_path="p",
        sha256="h3", document_type="commercial_invoice", status="processed", uploaded_by=user.id
    )
    db_session.add_all([lc_doc, coo_doc, inv_doc])
    db_session.flush()

    db_session.add(ExtractedField(
        document_id=lc_doc.id, field="country_of_origin", raw_value="Bangladesh",
        normalized_value="BANGLADESH", confidence=0.95
    ))
    db_session.add(ExtractedField(
        document_id=coo_doc.id, field="country_of_origin", raw_value="India",
        normalized_value="INDIA", confidence=0.95
    ))
    db_session.commit()

    ctx = ComparisonContext(db_session, audit.id)
    outcome = check_coo_parties_and_country(ctx)

    assert outcome.result == RESULT_DISCREPANCY
    assert "conflict" in outcome.difference.lower()
    assert "india" in outcome.actual.lower()


def test_insurance_coverage_credit_stipulation_honored(db_session: Session):
    """
    Adversarial test:
    When the LC stipulates insurance cover for 115% of invoice value,
    an insurance policy providing 110% (the default) is UNDER-INSURED and must be flagged.
    Conversely, if 115% is provided, it must pass.
    """
    org = Organization(name="Test Org Ins", slug="test-org-ins")
    user = User(email="ins@example.com", full_name="Ins Tester", password_hash="dummy")
    db_session.add_all([org, user])
    db_session.flush()

    audit = Audit(organization_id=org.id, reference="TG-INS-001", owner_id=user.id)
    db_session.add(audit)
    db_session.flush()

    lc_doc = Document(audit_id=audit.id, original_filename="LC.pdf", stored_path="p", sha256="h1", document_type="lc", status="processed", uploaded_by=user.id)
    inv_doc = Document(audit_id=audit.id, original_filename="Inv.pdf", stored_path="p", sha256="h2", document_type="commercial_invoice", status="processed", uploaded_by=user.id)
    ins_doc = Document(audit_id=audit.id, original_filename="Ins.pdf", stored_path="p", sha256="h3", document_type="insurance_certificate", status="processed", uploaded_by=user.id)
    db_session.add_all([lc_doc, inv_doc, ins_doc])
    db_session.flush()

    # LC states 115% insurance requirement
    db_session.add(ExtractedField(document_id=lc_doc.id, field="insurance_conditions", raw_value="Covering all risks for 115% of invoice value", normalized_value="115%", confidence=0.95))
    db_session.add(ExtractedField(document_id=lc_doc.id, field="currency", raw_value="USD", normalized_value="USD", confidence=0.98))
    # Invoice is USD 100,000
    db_session.add(ExtractedField(document_id=inv_doc.id, field="total_amount", raw_value="100,000.00", normalized_value="100000.00", confidence=0.98))
    # Insurance only covers USD 110,000 (110%, fails 115% requirement)
    ins_field = ExtractedField(document_id=ins_doc.id, field="insured_amount", raw_value="110,000.00", normalized_value="110000.00", confidence=0.98)
    db_session.add(ins_field)
    db_session.add(ExtractedField(document_id=ins_doc.id, field="currency", raw_value="USD", normalized_value="USD", confidence=0.98))
    db_session.commit()

    ctx = ComparisonContext(db_session, audit.id)
    outcome = check_insurance_amount_vs_invoice(ctx)
    assert outcome.result == RESULT_DISCREPANCY
    assert "115%" in outcome.expected

    # Now update insurance to USD 115,000
    ins_field.raw_value = "115,000.00"
    ins_field.normalized_value = "115000.00"
    db_session.commit()

    ctx2 = ComparisonContext(db_session, audit.id)
    outcome2 = check_insurance_amount_vs_invoice(ctx2)
    assert outcome2.result == RESULT_PASS


def test_discrete_item_quantity_zero_tolerance(db_session: Session):
    """
    Adversarial test:
    Under UCP 600 Article 30(b), discrete items (e.g. cartons, pieces, units) permit 0% tolerance
    unless specifically stated in the credit.
    If LC is for 500 cartons with 0% tolerance, an invoice for 510 cartons (2% difference)
    must be flagged as a discrepancy.
    """
    org = Organization(name="Test Org Qty", slug="test-org-qty")
    user = User(email="qty@example.com", full_name="Qty Tester", password_hash="dummy")
    db_session.add_all([org, user])
    db_session.flush()

    audit = Audit(organization_id=org.id, reference="TG-QTY-001", owner_id=user.id)
    db_session.add(audit)
    db_session.flush()

    lc_doc = Document(audit_id=audit.id, original_filename="LC.pdf", stored_path="p", sha256="h1", document_type="lc", status="processed", uploaded_by=user.id)
    inv_doc = Document(audit_id=audit.id, original_filename="Inv.pdf", stored_path="p", sha256="h2", document_type="commercial_invoice", status="processed", uploaded_by=user.id)
    db_session.add_all([lc_doc, inv_doc])
    db_session.flush()

    # LC specifies discrete unit 'cartons' with no tolerance
    db_session.add(ExtractedField(document_id=lc_doc.id, field="quantity", raw_value="500 cartons", normalized_value="500 cartons", confidence=0.95))
    # Invoice is 510 cartons (+2%)
    db_session.add(ExtractedField(document_id=inv_doc.id, field="quantity", raw_value="510 cartons", normalized_value="510 cartons", confidence=0.95))
    db_session.commit()

    ctx = ComparisonContext(db_session, audit.id)
    outcome = check_quantity_invoice_vs_lc(ctx)
    assert outcome.result == RESULT_DISCREPANCY
    assert "discrete units permit 0% tolerance" in outcome.difference
