"""Unit tests for Comparison Matrix endpoint, Findings CSV Export, and Presentation Health Scoring."""
import csv
import io
import uuid
from app.models import Audit, Document, ExtractedField, Finding, OrganizationMember


def test_comparison_matrix_and_export_endpoints(client, db_session, test_setup):
    user = test_setup["user_dual"]
    org_alpha = test_setup["org_alpha"]
    token = test_setup["token_dual"]
    headers = {"Authorization": f"Bearer {token}", "X-Organization-Id": org_alpha.id}

    # 1. Create an audit
    audit = Audit(
        id=str(uuid.uuid4()),
        organization_id=org_alpha.id,
        reference="TG-2026-TEST-001",
        owner_id=user.id,
        status="completed",
    )
    db_session.add(audit)
    db_session.flush()

    # 2. Add two documents: LC and Commercial Invoice
    lc_doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="lc",
        original_filename="LC_MT700.pdf",
        stored_path="/tmp/fake_lc.pdf",
        status="processed",
        classification_status="confirmed",
        uploaded_by=user.id,
    )
    inv_doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="commercial_invoice",
        original_filename="Invoice_001.pdf",
        stored_path="/tmp/fake_inv.pdf",
        status="processed",
        classification_status="confirmed",
        uploaded_by=user.id,
    )
    db_session.add_all([lc_doc, inv_doc])
    db_session.flush()

    # 3. Add extracted fields (currency matches, amount mismatches)
    fields = [
        ExtractedField(
            id=str(uuid.uuid4()),
            document_id=lc_doc.id,
            field="currency",
            raw_value="USD",
            normalized_value="USD",
            confidence=0.98,
            page=1,
            evidence_text="32B: USD 500,000",
            verification_status="verified",
        ),
        ExtractedField(
            id=str(uuid.uuid4()),
            document_id=inv_doc.id,
            field="currency",
            raw_value="USD",
            normalized_value="USD",
            confidence=0.95,
            page=1,
            evidence_text="TOTAL USD 500,000.00",
            verification_status="verified",
        ),
        ExtractedField(
            id=str(uuid.uuid4()),
            document_id=lc_doc.id,
            field="total_amount",
            raw_value="500,000.00",
            normalized_value="500000.00",
            confidence=0.95,
            page=1,
            evidence_text="AMOUNT: 500,000.00",
            verification_status="verified",
        ),
        ExtractedField(
            id=str(uuid.uuid4()),
            document_id=inv_doc.id,
            field="total_amount",
            raw_value="550,000.00",
            normalized_value="550000.00",
            confidence=0.95,
            page=1,
            evidence_text="INVOICE TOTAL: 550,000.00",
            verification_status="verified",
        ),
    ]
    db_session.add_all(fields)

    # 4. Add a finding
    finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="financial",
        title="Invoice amount exceeds credit amount",
        severity="high",
        status="open",
        rule_reference="UCP 600 Art. 18(a)",
        expected_value="500000.00",
        actual_value="550000.00",
        difference="50000.00",
        suggested_action="Amend LC amount or reduce invoice total.",
        reviewer_notes="Critical difference of 50k",
    )
    db_session.add(finding)
    db_session.commit()

    # Test GET /api/v1/audits/{id}/comparison-matrix
    resp_matrix = client.get(f"/api/v1/audits/{audit.id}/comparison-matrix", headers=headers)
    assert resp_matrix.status_code == 200, resp_matrix.text
    matrix_data = resp_matrix.json()
    assert matrix_data["audit_id"] == audit.id
    assert len(matrix_data["columns"]) == 2
    assert matrix_data["columns"][0]["document_type"] == "lc"
    assert matrix_data["columns"][1]["document_type"] == "commercial_invoice"
    assert matrix_data["total_fields"] == 2

    # Verify rows
    cur_row = next(r for r in matrix_data["rows"] if r["field"] == "currency")
    assert cur_row["state"] == "match"
    assert cur_row["cells"]["lc"]["value"] == "USD"
    assert cur_row["cells"]["commercial_invoice"]["value"] == "USD"

    amt_row = next(r for r in matrix_data["rows"] if r["field"] == "total_amount")
    assert amt_row["state"] == "mismatch"
    assert amt_row["cells"]["lc"]["value"] == "500000.00"
    assert amt_row["cells"]["commercial_invoice"]["value"] == "550000.00"

    assert matrix_data["counts"]["match"] == 1
    assert matrix_data["counts"]["mismatch"] == 1

    # Test GET /api/v1/audits/{id} for Presentation Health Score
    resp_audit = client.get(f"/api/v1/audits/{audit.id}", headers=headers)
    assert resp_audit.status_code == 200
    audit_detail = resp_audit.json()
    f_summary = audit_detail["findings_summary"]
    assert "health_score" in f_summary
    assert "compliance_grade" in f_summary
    # 1 high finding deducts 15 points -> 85
    assert f_summary["health_score"] == 85
    assert f_summary["compliance_grade"] == "B"

    # Test GET /api/v1/audits/{id}/findings/export format=csv
    resp_csv = client.get(f"/api/v1/audits/{audit.id}/findings/export?format=csv", headers=headers)
    assert resp_csv.status_code == 200
    assert "text/csv" in resp_csv.headers["content-type"]
    csv_reader = list(csv.reader(io.StringIO(resp_csv.text)))
    assert len(csv_reader) == 2  # header + 1 row
    assert csv_reader[0][0] == "Finding ID"
    assert csv_reader[1][1] == "TG-2026-TEST-001"
    assert csv_reader[1][2] == "high"

    # Test GET /api/v1/audits/{id}/findings/export format=json
    resp_json = client.get(f"/api/v1/audits/{audit.id}/findings/export?format=json", headers=headers)
    assert resp_json.status_code == 200
    json_data = resp_json.json()
    assert json_data["total"] == 1
    assert json_data["findings"][0]["title"] == "Invoice amount exceeds credit amount"

    # Test GET /api/v1/dashboard with SQL aggregations
    resp_dash = client.get("/api/v1/dashboard", headers=headers)
    assert resp_dash.status_code == 200
    dash_data = resp_dash.json()
    assert dash_data["totals"]["audits"] >= 1
    assert dash_data["totals"]["open_findings"] >= 1
    assert dash_data["analytics"]["findings_by_severity"]["high"] >= 1
    assert dash_data["analytics"]["documents_by_type"]["lc"] >= 1
