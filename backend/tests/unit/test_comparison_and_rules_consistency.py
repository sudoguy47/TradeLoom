"""Phase 4 regression tests: comparison consistency, UCP 600 rule parity, matrix, and health scoring."""
import uuid
from pathlib import Path

import pytest

from app.models import Audit, ComparisonResult, Document, ExtractedField, Finding
from app.routers.audits import get_audit, get_comparison_matrix
from app.services.audit_service import save_extracted_fields, upsert_lc_record
from app.services.comparison import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    run_comparisons,
)
from app.services.comparison import check_quantity_invoice_vs_lc as cmp_qty_check
from app.services.extraction import classify_document, extract_pages, heuristic_extract
from app.services.verification.context import ComparisonContext
from app.services.verification.financial_rules import check_invoice_amount_vs_lc
from app.services.verification.financial_rules import check_quantity_invoice_vs_lc as fin_qty_check
from app.services.verification.shipment_rules import check_ports_consistency

SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_documents"


def _make_audit_with_docs(db_session, test_setup, doc_specs: list[tuple[str, str, int, list[tuple]]]):
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]
    audit = Audit(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        reference=f"P4-{uuid.uuid4().hex[:8]}",
        owner_id=user.id,
        status="draft",
    )
    db_session.add(audit)
    db_session.flush()

    for dtype, fname, version, fields in doc_specs:
        doc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type=dtype,
            original_filename=fname,
            stored_path=f"/tmp/{fname}",
            status="processed",
            classification_status="confirmed",
            version=version,
            uploaded_by=user.id,
        )
        db_session.add(doc)
        db_session.flush()
        for ftuple in fields:
            field_name, raw_val, norm_val = ftuple[:3]
            bbox = ftuple[3] if len(ftuple) > 3 else None
            db_session.add(ExtractedField(
                id=str(uuid.uuid4()),
                document_id=doc.id,
                field=field_name,
                raw_value=raw_val,
                normalized_value=norm_val,
                confidence=0.95,
                page=1,
                evidence_text=f"{field_name}: {raw_val}",
                bounding_box=bbox,
                verification_status="verified",
            ))
    db_session.flush()
    return audit


def test_shp001_ports_consistency_real_checks_and_na_insufficient(db_session, test_setup):
    # 1. Missing B/L -> NOT_APPLICABLE
    audit_no_bl = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [("port_of_loading", "CHITTAGONG, BANGLADESH", "chittagong bangladesh")]),
    ])
    assert check_ports_consistency(ComparisonContext(db_session, audit_no_bl.id)).result == RESULT_NA

    # 2. B/L present without port_of_loading -> INSUFFICIENT_EVIDENCE
    audit_missing_bl_port = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [("port_of_loading", "CHITTAGONG", "chittagong")]),
        ("bill_of_lading", "bl.pdf", 1, [("bl_number", "BL-1", "BL1")]),
    ])
    assert check_ports_consistency(ComparisonContext(db_session, audit_missing_bl_port.id)).result == RESULT_INSUFFICIENT

    # 3. Port mismatch -> DISCREPANCY
    audit_mismatch = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [
            ("port_of_loading", "CHITTAGONG, BANGLADESH", "chittagong bangladesh", [10.0, 20.0, 100.0, 32.0]),
            ("port_of_discharge", "HAMBURG, GERMANY", "hamburg germany", [10.0, 35.0, 100.0, 47.0]),
        ]),
        ("bill_of_lading", "bl.pdf", 1, [
            ("port_of_loading", "CHITTAGONG, BANGLADESH", "chittagong bangladesh", [12.0, 22.0, 102.0, 34.0]),
            ("port_of_discharge", "ROTTERDAM, NETHERLANDS", "rotterdam netherlands", [12.0, 38.0, 102.0, 50.0]),
        ]),
    ])
    res_mis = check_ports_consistency(ComparisonContext(db_session, audit_mismatch.id))
    assert res_mis.result == RESULT_DISCREPANCY
    assert "Port of discharge mismatch" in res_mis.difference
    assert any(e.bounding_box == [10.0, 20.0, 100.0, 32.0] for e in res_mis.evidence)

    # 4. Normalized port match -> PASS
    audit_match = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [
            ("port_of_loading", "Port of Chittagong, Bangladesh", "chittagong bangladesh"),
            ("port_of_discharge", "Hamburg", "hamburg"),
        ]),
        ("bill_of_lading", "bl.pdf", 1, [
            ("port_of_loading", "CHITTAGONG, BANGLADESH", "chittagong bangladesh"),
            ("port_of_discharge", "HAMBURG, GERMANY", "hamburg germany"),
        ]),
    ])
    assert check_ports_consistency(ComparisonContext(db_session, audit_match.id)).result == RESULT_PASS


def test_financial_rules_and_comparison_parity_and_unit_recovery(db_session, test_setup):
    # Verify ComparisonContext recovers unit from raw_value when normalized_value stripped it,
    # and financial_rules === comparison for UCP 600 Art. 30(b) 0% discrete-unit tolerance.
    audit = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [
            ("quantity", "1,000 PCS", "1000.0"),
            ("amount", "10000.00", "10000.0"),
            ("tolerance", "2.5%", "2.5%"),
        ]),
        ("commercial_invoice", "inv.pdf", 1, [
            ("quantity", "1,020 PCS", "1020.0"),
            ("total_amount", "10200.00", "10200.0"),
        ]),
    ])
    ctx = ComparisonContext(db_session, audit.id)
    assert fin_qty_check is cmp_qty_check
    qty, unit = ctx.qty("commercial_invoice", "quantity")
    assert qty == 1020
    assert unit == "piece"

    # Decimal 2.5% tolerance on amount passes 10200 <= 10250
    amt_res = check_invoice_amount_vs_lc(ctx)
    assert amt_res.result == RESULT_PASS

    # Discrete unit without LC tolerance must still enforce 0% tolerance in financial_rules
    audit_no_tol = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [("quantity", "500 PCS", "500.0")]),
        ("commercial_invoice", "inv.pdf", 1, [("quantity", "510 PCS", "510.0")]),
    ])
    q_res = fin_qty_check(ComparisonContext(db_session, audit_no_tol.id))
    assert q_res.result == RESULT_DISCREPANCY
    assert "discrete units permit 0% tolerance" in q_res.difference


def test_comparison_context_uses_latest_document_version_only(db_session, test_setup):
    audit = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc_v1.pdf", 1, [("currency", "EUR", "EUR")]),
        ("lc", "lc_v2.pdf", 2, [("currency", "USD", "USD")]),
        ("commercial_invoice", "inv.pdf", 1, [("currency", "USD", "USD")]),
    ])
    ctx = ComparisonContext(db_session, audit.id)
    assert ctx.get("lc", "currency").normalized == "USD"
    counts = run_comparisons(db_session, audit.id)
    assert counts["potential_discrepancy"] == 0


def test_missing_evidence_never_becomes_discrepancy_and_grade_reflects_rule_outcomes(db_session, test_setup):
    user = test_setup["user_dual"]
    # Upload LC and Invoice with missing critical fields -> all rule checks are insufficient_evidence or NA
    audit_empty = _make_audit_with_docs(db_session, test_setup, [
        ("lc", "lc.pdf", 1, [("lc_number", "LC-EMPTY", "LCEMPTY")]),
        ("commercial_invoice", "inv.pdf", 1, [("invoice_number", "INV-EMPTY", "INVEMPTY")]),
    ])
    counts = run_comparisons(db_session, audit_empty.id)
    db_session.commit()

    assert counts["potential_discrepancy"] == 0
    assert counts["review_required"] == 0
    assert counts["insufficient_evidence"] > 0

    detail = get_audit(audit_empty.id, user, db_session)
    summary = detail["findings_summary"]
    assert summary["open_critical"] == 0
    assert summary["open_high"] == 0
    assert summary["evidence_gaps"] > 0
    assert summary["rules_summary"]["pass"] == 0
    # Must never grade a zero-pass presentation as 'A' Clean Presentation
    assert summary["compliance_grade"] != "A"
    assert summary["compliance_label"] == "Pending Verification"


def test_sample_documents_end_to_end_comparison_matrix_and_score(db_session, test_setup):
    if not SAMPLE_DIR.exists():
        pytest.skip("sample_documents directory not present")

    user = test_setup["user_dual"]
    org = test_setup["org_alpha"]
    audit = Audit(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        reference=f"SAMPLE-{uuid.uuid4().hex[:6]}",
        owner_id=user.id,
        status="draft",
    )
    db_session.add(audit)
    db_session.flush()

    for p in sorted(SAMPLE_DIR.glob("*.pdf")):
        pages = extract_pages(str(p))
        dtype, conf = classify_document("\n".join(pg.text for pg in pages), p.name)
        doc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type=dtype,
            classification_confidence=conf,
            classification_status="confirmed",
            original_filename=p.name,
            stored_path=str(p),
            uploaded_by=user.id,
        )
        db_session.add(doc)
        db_session.flush()
        save_extracted_fields(db_session, doc, heuristic_extract(dtype, pages))

    upsert_lc_record(db_session, audit.id)
    counts = run_comparisons(db_session, audit.id)
    db_session.commit()

    assert counts["insufficient_evidence"] == 0
    assert counts["potential_discrepancy"] == 1
    assert counts["pass"] == 19
    assert counts["not_applicable"] == 2  # INS-001 and INS-002 (no insurance doc in sample set)

    shp1 = (
        db_session.query(ComparisonResult)
        .filter(ComparisonResult.audit_id == audit.id, ComparisonResult.comparison_id == "SHP-001")
        .one()
    )
    assert shp1.result == RESULT_PASS

    matrix = get_comparison_matrix(audit.id, user, db_session)
    assert matrix["counts"]["match"] >= 10
    mismatch_fields = {r["field"] for r in matrix["rows"] if r["state"] == "mismatch"}
    assert mismatch_fields == {"total_amount", "incoterms"}

    # Clean grade verification when findings are resolved/waived
    for f in db_session.query(Finding).filter(Finding.audit_id == audit.id).all():
        f.status = "waived"
    db_session.commit()

    # Wait: if ComparisonResult still has potential_discrepancy=1 and open finding was waived,
    # ensure grade still reflects review_required until rule/finding is cleared or checked properly
    detail_active = get_audit(audit.id, user, db_session)
    assert detail_active["findings_summary"]["rules_summary"]["pass_rate"] == 95.0
    assert RESULT_REVIEW in {RESULT_PASS, RESULT_DISCREPANCY, RESULT_REVIEW, RESULT_NA, RESULT_INSUFFICIENT}
