"""Comprehensive tests for Track P1-D: Evidence Traceability Graph."""
import uuid

import pytest
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    ApprovalRecord,
    ComparisonResult,
    CorrectionDraft,
    Document,
    EvidenceGraphEdge,
    ExtractedField,
    Finding,
    FindingComment,
    FindingInvestigation,
    RuleEvaluation,
    VerifierExecution,
)


@pytest.fixture(autouse=True)
def clean_db(test_engine):
    yield
    with test_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.commit()


def _headers(token: str, org_id: str) -> dict:
    return {"Authorization": f"Bearer {token}", "X-Organization-Id": org_id}


def _seed_full_traceability_case(db: Session, test_setup: dict):
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]
    audit = test_setup["audit_alpha"]
    finding = test_setup["finding_alpha"]
    doc_lc = test_setup["doc_alpha"]

    doc_inv = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="commercial_invoice",
        original_filename="inv_trace.pdf",
        stored_path="storage/org-alpha-111/inv_trace.pdf",
        page_count=2,
        sha256="invhash123",
        version=2,
        status="processed",
        uploaded_by=user.id,
    )
    db.add(doc_inv)
    db.flush()

    ef_amt = ExtractedField(
        document_id=doc_inv.id,
        field="total_amount",
        raw_value="USD 120,000.00",
        normalized_value="120000.00",
        confidence=0.97,
        page=1,
        evidence_text="TOTAL: USD 120,000.00",
    )
    db.add(ef_amt)
    db.flush()

    finding.evidence = [
        {
            "document_id": doc_inv.id,
            "filename": doc_inv.original_filename,
            "field": "total_amount",
            "value": "USD 120,000.00",
            "page": 1,
        }
    ]
    finding.rule_reference = "UCP 600 Article 18"

    cmp_row = ComparisonResult(
        audit_id=audit.id,
        comparison_id="cmp_amt_1",
        category="amount",
        source_documents=["lc", "commercial_invoice"],
        field="total_amount",
        expected="100000.00",
        actual="120000.00",
        difference="+20000.00",
        rule_reference="UCP 600 Article 18",
        result="potential_discrepancy",
    )
    rule_eval = RuleEvaluation(
        audit_id=audit.id,
        rule_id="UCP 600 Article 18",
        result="fail",
        details={"amount": "120000.00"},
    )
    inv = FindingInvestigation(
        id=str(uuid.uuid4()),
        finding_id=finding.id,
        audit_id=audit.id,
        organization_id=org.id,
        status="completed",
        provider="openai",
        model_name="gpt-4o-mini",
        explanation="Invoice exceeds credit total.",
        structured_result={
            "relevant_reference": {"regulation": "UCP 600", "article": "Article 18", "title": "Commercial Invoice"},
            "evidence": [
                {"document_id": doc_inv.id, "field": "total_amount", "page": 1, "value": "USD 120,000.00"}
            ],
        },
        confidence_score=0.92,
        is_conclusive=True,
    )
    db.add_all([cmp_row, rule_eval, inv])
    db.flush()

    verifier = VerifierExecution(
        organization_id=org.id,
        audit_id=audit.id,
        finding_id=finding.id,
        investigation_id=inv.id,
        verifier_role="evidence_verifier",
        provider="deterministic",
        model_name="db-evidence-grounder",
        status="VERIFIED",
        evidence_references=[
            {
                "document_id": doc_inv.id,
                "field_name": "total_amount",
                "page_number": 1,
                "verification_status": "VERIFIED",
            }
        ],
    )
    approval = ApprovalRecord(
        organization_id=org.id,
        audit_id=audit.id,
        finding_id=finding.id,
        approval_type="correction_approval",
        status="approved",
        requested_by=user.id,
        decided_by=user.id,
        reason="Approve invoice variance follow-up",
    )
    comment = FindingComment(
        finding_id=finding.id,
        user_id=user.id,
        author_name=user.full_name,
        comment_type="review",
        body="Confirmed total mismatch.",
    )
    correction = CorrectionDraft(
        finding_id=finding.id,
        audit_id=audit.id,
        document_type="commercial_invoice",
        target_field="total_amount",
        correction_type="numeric",
        original_value="120000.00",
        proposed_value="100000.00",
        explanation="Request revised invoice.",
        status="draft",
        created_by=user.id,
    )
    db.add_all([verifier, approval, comment, correction])
    db.commit()
    return doc_lc, doc_inv, ef_amt, finding


def test_evidence_graph_connects_all_12_node_types_and_persists_edges(client, db_session: Session, test_setup: dict):
    _seed_full_traceability_case(db_session, test_setup)
    tok = test_setup["token_dual"]
    org_id = test_setup["org_alpha"].id
    audit_id = test_setup["audit_alpha"].id

    # GET is read-only by default; this test explicitly exercises persistence.
    resp = client.get(f"/api/v1/audits/{audit_id}/evidence-graph?persist=true", headers=_headers(tok, org_id))
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["integrity_verified"] is True
    assert data["integrity_status"] == "verified"
    assert data["unresolved_references"] == []

    node_types = set(data["node_counts"].keys())
    expected_nodes = {
        "Audit",
        "Document",
        "DocumentVersion",
        "ExtractedField",
        "ComparisonResult",
        "Finding",
        "ComplianceRule",
        "RegulatoryReference",
        "AIInvestigation",
        "VerifierResult",
        "ReviewerDecision",
        "CorrectionDraft",
    }
    assert expected_nodes.issubset(node_types)

    edge_types = set(data["edge_counts"].keys())
    assert {
        "CONTAINS_DOCUMENT",
        "EXTRACTED_FROM",
        "COMPARED_WITH",
        "TRIGGERED_BY_RULE",
        "SUPPORTED_BY",
        "REFERENCES_REGULATION",
        "INVESTIGATED_BY",
        "VERIFIED_BY",
        "REVIEWED_BY",
        "CORRECTED_BY",
    }.issubset(edge_types)

    persisted_edges = db_session.query(EvidenceGraphEdge).filter(EvidenceGraphEdge.audit_id == audit_id).count()
    assert persisted_edges == len(data["edges"])


def test_evidence_graph_flags_unresolvable_references_without_fabricating_edges(client, db_session: Session, test_setup: dict):
    _, doc_inv, _, finding = _seed_full_traceability_case(db_session, test_setup)

    # Inject hallucinated doc id, non-existent field, and out-of-range page count
    finding.evidence = [
        {"document_id": "nonexistent-doc-id", "filename": "ghost.pdf", "field": "amount", "page": 1},
        {"document_id": doc_inv.id, "filename": doc_inv.original_filename, "field": "total_amount", "page": 99},
        {"document_id": doc_inv.id, "filename": doc_inv.original_filename, "field": "missing_field", "page": 1},
    ]
    db_session.commit()

    resp = client.get(
        f"/api/v1/findings/{finding.id}/evidence-graph",
        headers=_headers(test_setup["token_dual"], test_setup["org_alpha"].id),
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["integrity_verified"] is False
    assert body["integrity_status"] == "gaps_detected"
    assert len(body["unresolved_references"]) >= 3
    # Ensure nonexistent document never materialized as a fake Document node
    assert all(n["id"] != "document:nonexistent-doc-id" for n in body["nodes"])


def test_evidence_graph_supports_contradicted_edges_and_pagination(client, db_session: Session, test_setup: dict):
    _, doc_inv, _, finding = _seed_full_traceability_case(db_session, test_setup)
    audit = test_setup["audit_alpha"]

    extra_finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="date",
        title="Second finding for pagination",
        severity="medium",
        status="open",
        rule_reference="UCP 600 Article 14",
    )
    db_session.add(extra_finding)
    db_session.add(
        VerifierExecution(
            organization_id=test_setup["org_alpha"].id,
            audit_id=audit.id,
            finding_id=finding.id,
            verifier_role="decision_aggregator",
            status="CONFLICTING_EVIDENCE",
            evidence_references=[
                {
                    "document_id": doc_inv.id,
                    "field_name": "total_amount",
                    "page_number": 1,
                    "verification_status": "CONTRADICTED",
                }
            ],
        )
    )
    db_session.commit()

    resp_p1 = client.get(
        f"/api/v1/audits/{audit.id}/evidence-graph?limit=1&offset=0",
        headers=_headers(test_setup["token_dual"], test_setup["org_alpha"].id),
    )
    assert resp_p1.status_code == 200
    b1 = resp_p1.json()
    assert b1["total_findings"] == 2
    assert b1["returned_findings"] == 1
    assert any(e["edge_type"] == "CONTRADICTED_BY" for e in b1["edges"])

    resp_p2 = client.get(
        f"/api/v1/audits/{audit.id}/evidence-graph?limit=1&offset=1",
        headers=_headers(test_setup["token_dual"], test_setup["org_alpha"].id),
    )
    assert resp_p2.status_code == 200
    assert resp_p2.json()["returned_findings"] == 1


def test_evidence_graph_tenant_isolation_rbac_and_delete_cascade(client, db_session: Session, test_setup: dict):
    _seed_full_traceability_case(db_session, test_setup)
    audit_alpha = test_setup["audit_alpha"]
    tok_beta = test_setup["token_beta_auditor"]
    org_beta = test_setup["org_beta"].id
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"].id

    # Cross-tenant denied
    cross = client.get(f"/api/v1/audits/{audit_alpha.id}/evidence-graph", headers=_headers(tok_beta, org_beta))
    assert cross.status_code in (403, 404)

    # Viewer role in org_beta cannot rebuild audit_beta? Wait: test dual user as viewer in org_beta
    forbidden_rebuild = client.post(
        f"/api/v1/audits/{test_setup['audit_beta'].id}/evidence-graph/rebuild",
        headers=_headers(tok_alpha, org_beta),
    )
    assert forbidden_rebuild.status_code == 403

    # Authorized owner rebuilds, then deletes audit cleanly with cascade
    rebuilt = client.post(
        f"/api/v1/audits/{audit_alpha.id}/evidence-graph/rebuild",
        headers=_headers(tok_alpha, org_alpha),
    )
    assert rebuilt.status_code == 200
    assert db_session.query(EvidenceGraphEdge).filter(EvidenceGraphEdge.audit_id == audit_alpha.id).count() > 0

    deleted = client.delete(f"/api/v1/audits/{audit_alpha.id}", headers=_headers(tok_alpha, org_alpha))
    assert deleted.status_code in (200, 204)
    assert db_session.query(EvidenceGraphEdge).filter(EvidenceGraphEdge.audit_id == audit_alpha.id).count() == 0
