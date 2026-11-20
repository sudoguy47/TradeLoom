"""Adversarial tests for the end-to-end audit processing pipeline:
- Ingestion of synthetic trade documents
- Classification & field extraction
- LC record denormalization
- Cross-document comparison & rule engine evaluation
- Finding generation & severity assignment
- Report compilation & PDF persistence
- Reentrancy / Idempotency under repeated pipeline execution
"""
import tempfile
import uuid
from pathlib import Path
import fitz  # PyMuPDF
import pytest

from app.models import (
    Audit,
    AuditEvent,
    ComparisonResult,
    Document,
    ExtractedField,
    Finding,
    GeneratedReport,
    LetterOfCredit,
)
from app.services.audit_service import run_audit_pipeline
from app.services.reports import persist_report


def _create_synthetic_lc_pdf(file_path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()
    text = """
    SWIFT MT700 ISSUE OF A DOCUMENTARY CREDIT
    :27: 1/1
    :40A: IRREVOCABLE
    :20: LC-GLOBAL-2026-X1
    :31C: 260115
    :31D: 261231 BANGLADESH
    :50: APEX TEXTILES LTD
    DHAKA, BANGLADESH
    :59: ROTTERDAM FABRICS B.V.
    ROTTERDAM, NETHERLANDS
    :32B: USD 150000,00
    :39A: 5/5
    :44E: CHATTOGRAM PORT, BANGLADESH
    :44F: ROTTERDAM PORT, NETHERLANDS
    :44C: 261130
    :45A: 100% COTTON WOVEN FABRICS AS PER PROFORMA INVOICE 99
    :46A: 1. SIGNED COMMERCIAL INVOICE IN 3 ORIGINALS
          2. FULL SET CLEAN ON BOARD BILL OF LADING
          3. CERTIFICATE OF ORIGIN
    :47A: ALL DOCUMENTS MUST MENTION LC NUMBER
    :71D: ALL BANKING CHARGES OUTSIDE BANGLADESH ARE FOR BENEFICIARY
    """
    page.insert_text((50, 60), text, fontsize=10)
    doc.save(str(file_path))
    doc.close()


def _create_synthetic_invoice_pdf(file_path: Path, amount: str = "USD 150,000.00", date: str = "2026-06-15") -> None:
    doc = fitz.open()
    page = doc.new_page()
    text = f"""
    COMMERCIAL INVOICE
    Invoice Number: CI-2026-8801
    Invoice Date: {date}
    LC Reference: LC-GLOBAL-2026-X1
    
    Seller / Beneficiary:
    ROTTERDAM FABRICS B.V.
    ROTTERDAM, NETHERLANDS
    
    Buyer / Applicant:
    APEX TEXTILES LTD
    DHAKA, BANGLADESH
    
    Port of Loading: CHATTOGRAM PORT, BANGLADESH
    Port of Discharge: ROTTERDAM PORT, NETHERLANDS
    
    Goods Description:
    100% COTTON WOVEN FABRICS AS PER PROFORMA INVOICE 99
    Quantity: 25,000 METERS
    Unit Price: USD 6.00 PER METER
    Total Invoice Value: {amount}
    
    Country of Origin: BANGLADESH
    """
    page.insert_text((50, 60), text, fontsize=10)
    doc.save(str(file_path))
    doc.close()


def test_end_to_end_audit_pipeline_clean_flow(db_session, test_setup):
    """Verify that uploading valid synthetic documents leads to complete extraction,
    comparisons, status transition, and generated PDF report persistence."""
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        lc_path = tmp_path / "synthetic_lc.pdf"
        inv_path = tmp_path / "synthetic_inv.pdf"

        _create_synthetic_lc_pdf(lc_path)
        _create_synthetic_invoice_pdf(inv_path, amount="USD 150,000.00", date="2026-06-15")

        audit = Audit(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            reference="AUDIT-PIPE-TEST-001",
            lc_number="LC-GLOBAL-2026-X1",
            status="draft",
            owner_id=user.id,
        )
        db_session.add(audit)
        db_session.flush()

        doc_lc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="lc",
            original_filename="synthetic_lc.pdf",
            stored_path=str(lc_path),
            mime_type="application/pdf",
            file_size=lc_path.stat().st_size,
            sha256="fake_sha_lc",
            status="pending",
            uploaded_by=user.id,
        )
        doc_inv = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="commercial_invoice",
            original_filename="synthetic_inv.pdf",
            stored_path=str(inv_path),
            mime_type="application/pdf",
            file_size=inv_path.stat().st_size,
            sha256="fake_sha_inv",
            status="pending",
            uploaded_by=user.id,
        )
        db_session.add_all([doc_lc, doc_inv])
        db_session.commit()

        # Run pipeline
        result = run_audit_pipeline(db_session, audit, actor=user)

        assert result["ok"] is True
        db_session.refresh(audit)
        assert audit.status in ("completed", "review_required")

        # Verify denormalized LetterOfCredit row
        lc_rec = db_session.query(LetterOfCredit).filter(LetterOfCredit.audit_id == audit.id).first()
        assert lc_rec is not None
        assert "LC-GLOBAL-2026-X1" in (lc_rec.lc_number or "")

        # Verify extracted fields
        fields = db_session.query(ExtractedField).filter(
            ExtractedField.document_id.in_([doc_lc.id, doc_inv.id])
        ).all()
        assert len(fields) > 0

        # Verify comparison results generated
        comps = db_session.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()
        assert len(comps) > 0

        # Verify audit events logged
        events = db_session.query(AuditEvent).filter(AuditEvent.audit_id == audit.id).all()
        event_types = {e.event_type for e in events}
        assert "audit_started" in event_types
        assert "audit_completed" in event_types

        # Test report generation & persistence
        report = persist_report(db_session, audit, org, user)
        assert report is not None
        assert report.report_type == "full_discrepancy"
        assert report.path is not None
        assert Path(report.path).exists()
        assert Path(report.path).stat().st_size > 0

        # Verify generated PDF is readable
        rep_doc = fitz.open(report.path)
        assert len(rep_doc) >= 1
        rep_text = rep_doc[0].get_text()
        assert "TradeLoom" in rep_text or "AUDIT-PIPE-TEST-001" in rep_text or "Audit" in rep_text
        rep_doc.close()


def test_end_to_end_audit_pipeline_discrepancy_detection(db_session, test_setup):
    """Verify that an adversarial document with inflated value and late date raises findings."""
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        lc_path = tmp_path / "adv_lc.pdf"
        inv_path = tmp_path / "adv_inv.pdf"

        _create_synthetic_lc_pdf(lc_path)
        # LC specifies USD 150,000.00 with expiry 2026-12-31. Invoice requests USD 350,000.00 with date 2027-03-01
        _create_synthetic_invoice_pdf(inv_path, amount="USD 350,000.00", date="2027-03-01")

        audit = Audit(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            reference="AUDIT-DISCREPANCY-001",
            lc_number="LC-GLOBAL-2026-X1",
            status="draft",
            owner_id=user.id,
        )
        db_session.add(audit)
        db_session.flush()

        doc_lc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="lc",
            original_filename="adv_lc.pdf",
            stored_path=str(lc_path),
            mime_type="application/pdf",
            file_size=lc_path.stat().st_size,
            sha256="fake_sha_lc2",
            status="pending",
            uploaded_by=user.id,
        )
        doc_inv = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="commercial_invoice",
            original_filename="adv_inv.pdf",
            stored_path=str(inv_path),
            mime_type="application/pdf",
            file_size=inv_path.stat().st_size,
            sha256="fake_sha_inv2",
            status="pending",
            uploaded_by=user.id,
        )
        db_session.add_all([doc_lc, doc_inv])
        db_session.commit()

        result = run_audit_pipeline(db_session, audit, actor=user)
        assert result["ok"] is True

        db_session.refresh(audit)
        assert audit.status == "review_required"

        # Findings must be present
        findings = db_session.query(Finding).filter(Finding.audit_id == audit.id).all()
        assert len(findings) > 0

        # At least one finding must flag amount or date discrepancy
        categories = {f.category for f in findings}
        assert ("amount" in categories or "financial" in categories or "date" in categories or "document_rule" in categories)


def test_pipeline_idempotence_and_reentrancy(db_session, test_setup):
    """Verify that re-running the pipeline replaces artifacts cleanly without duplicate rows."""
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        lc_path = tmp_path / "idemp_lc.pdf"
        inv_path = tmp_path / "idemp_inv.pdf"

        _create_synthetic_lc_pdf(lc_path)
        _create_synthetic_invoice_pdf(inv_path)

        audit = Audit(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            reference="AUDIT-IDEMP-001",
            lc_number="LC-GLOBAL-2026-X1",
            status="draft",
            owner_id=user.id,
        )
        db_session.add(audit)
        db_session.flush()

        doc_lc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="lc",
            original_filename="idemp_lc.pdf",
            stored_path=str(lc_path),
            mime_type="application/pdf",
            file_size=lc_path.stat().st_size,
            sha256="fake_sha_lc3",
            status="pending",
            uploaded_by=user.id,
        )
        doc_inv = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="commercial_invoice",
            original_filename="idemp_inv.pdf",
            stored_path=str(inv_path),
            mime_type="application/pdf",
            file_size=inv_path.stat().st_size,
            sha256="fake_sha_inv3",
            status="pending",
            uploaded_by=user.id,
        )
        db_session.add_all([doc_lc, doc_inv])
        db_session.commit()

        # Run pipeline once
        res1 = run_audit_pipeline(db_session, audit, actor=user)
        assert res1["ok"] is True
        findings_count_1 = db_session.query(Finding).filter(Finding.audit_id == audit.id).count()
        fields_count_1 = db_session.query(ExtractedField).filter(
            ExtractedField.document_id.in_([doc_lc.id, doc_inv.id])
        ).count()

        # Run pipeline a second time
        res2 = run_audit_pipeline(db_session, audit, actor=user)
        assert res2["ok"] is True
        findings_count_2 = db_session.query(Finding).filter(Finding.audit_id == audit.id).count()
        fields_count_2 = db_session.query(ExtractedField).filter(
            ExtractedField.document_id.in_([doc_lc.id, doc_inv.id])
        ).count()

        # Artifact counts should match exactly (no duplicates created)
        assert findings_count_1 == findings_count_2
        assert fields_count_1 == fields_count_2
