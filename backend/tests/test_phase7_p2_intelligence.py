"""Comprehensive tests for Phase 7 (Track P2-A Regulatory RAG, P2-B Audit Replay & Versioning, P2-C Evaluation Lab)."""

import pytest
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    AuditReplayRun,
    ComparisonResult,
    ExtractedField,
    ReviewerFeedback,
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


# ── P2-A: Regulatory RAG ─────────────────────────────────────────────────────


def test_rag_ingestion_edition_isolation_tenant_scoping_and_verify_citation(client, test_setup: dict):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"].id
    tok_beta = test_setup["token_beta_auditor"]
    org_beta = test_setup["org_beta"].id

    # Auditor cannot ingest internal policies (admin/owner required)
    denied = client.post(
        "/api/v1/compliance/rag/ingest",
        headers=_headers(tok_beta, org_beta),
        json={
            "items": [
                {
                    "regulation": "Internal LC SOP",
                    "article_or_paragraph": "SOP-1",
                    "edition_version": "2026.1",
                    "title": "High-Value Tolerance",
                    "content": "Internal threshold requires CFO sign-off for variance over 2%.",
                }
            ]
        },
    )
    assert denied.status_code == 403

    # Owner ingests tenant policy cleanly
    ing = client.post(
        "/api/v1/compliance/rag/ingest",
        headers=_headers(tok_alpha, org_alpha),
        json={
            "items": [
                {
                    "source_id": "alpha-policy-2026",
                    "source_title": "Alpha Export LC Policy",
                    "source_type": "internal_policy",
                    "regulation": "Alpha Policy",
                    "article_or_paragraph": "Policy-4.2",
                    "edition_version": "2026.1",
                    "jurisdiction": "Organization Internal",
                    "title": "Alpha Export Variance Cap",
                    "content": "Alpha internal policy caps invoice upward tolerance strictly at 3 percent unless amended.",
                }
            ]
        },
    )
    assert ing.status_code == 200
    assert ing.json()["created"] == 1

    # Edition-filtered search retrieves matching edition inside Org Alpha, NOT inside Org Beta
    search_alpha = client.post(
        "/api/v1/compliance/rag/search",
        headers=_headers(tok_alpha, org_alpha),
        json={"query": "Alpha upward tolerance 3 percent", "edition_version": "2026.1"},
    )
    assert search_alpha.status_code == 200
    assert search_alpha.json()["total_hits"] == 1
    assert search_alpha.json()["results"][0]["edition_version"] == "2026.1"

    search_beta = client.post(
        "/api/v1/compliance/rag/search",
        headers=_headers(tok_beta, org_beta),
        json={"query": "Alpha upward tolerance 3 percent", "edition_version": "2026.1"},
    )
    assert search_beta.status_code == 200
    assert search_beta.json()["total_hits"] == 0

    # Verify Citation rejects fabricated clause and accepts real clause with edition check
    bad_cit = client.post(
        "/api/v1/compliance/rag/verify-citation",
        headers=_headers(tok_alpha, org_alpha),
        json={"regulation": "UCP 600", "article": "Article 999", "edition_version": "2007"},
    )
    assert bad_cit.status_code == 200
    assert bad_cit.json()["verified"] is False
    assert bad_cit.json()["status"] == "REGULATORY_REFERENCE_UNVERIFIED"

    good_cit = client.post(
        "/api/v1/compliance/rag/verify-citation",
        headers=_headers(tok_alpha, org_alpha),
        json={"regulation": "Alpha Policy", "article": "Policy-4.2", "edition_version": "2026.1"},
    )
    assert good_cit.status_code == 200
    assert good_cit.json()["verified"] is True


# ── P2-B: Document Revision Tracking & Audit Replay ──────────────────────────


def test_document_version_upload_preserves_original_and_analyzes_impact(
    client, db_session: Session, test_setup: dict, tmp_path
):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"].id
    doc_v1 = test_setup["doc_alpha"]
    finding = test_setup["finding_alpha"]

    doc_v1.document_type = "commercial_invoice"
    doc_v1.version = 1
    db_session.add(
        ExtractedField(
            document_id=doc_v1.id,
            field="total_amount",
            raw_value="USD 120,000.00",
            normalized_value="120000.00",
            page=1,
        )
    )
    finding.related_fields = ["total_amount"]
    finding.related_documents = [{"document_id": doc_v1.id, "filename": doc_v1.original_filename}]
    db_session.commit()

    import fitz

    pdf_path = tmp_path / "rev_v2.pdf"
    pdf_doc = fitz.open()
    page = pdf_doc.new_page()
    page.insert_text((72, 72), "COMMERCIAL INVOICE\nInvoice Number: INV-2026\nTotal Amount: USD 100,000.00")
    pdf_doc.save(str(pdf_path))
    pdf_doc.close()

    with pdf_path.open("rb") as fh:
        up = client.post(
            f"/api/v1/documents/{doc_v1.id}/versions",
            headers=_headers(tok_alpha, org_alpha),
            files={"file": ("inv_v2.pdf", fh, "application/pdf")},
        )
    assert up.status_code == 200, up.text
    body = up.json()
    v2_doc = body["document"]
    assert v2_doc["version"] == 2
    assert v2_doc["parent_document_id"] == doc_v1.id

    # Original finding stays open (never silently closed), flagged in reviewer_notes
    db_session.refresh(finding)
    assert finding.status == "open"
    assert "revision" in finding.reviewer_notes.lower()

    # Version history and side-by-side comparison endpoints work
    hist = client.get(f"/api/v1/documents/{v2_doc['id']}/versions", headers=_headers(tok_alpha, org_alpha))
    assert hist.status_code == 200
    assert len(hist.json()["items"]) == 2

    cmp_res = client.get(
        f"/api/v1/documents/{doc_v1.id}/compare/{v2_doc['id']}",
        headers=_headers(tok_alpha, org_alpha),
    )
    assert cmp_res.status_code == 200
    assert "changes" in cmp_res.json()


def test_audit_replay_reproduces_checks_without_mutating_historical_findings(
    client, db_session: Session, test_setup: dict
):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"].id
    audit = test_setup["audit_alpha"]
    finding = test_setup["finding_alpha"]

    db_session.add(
        ComparisonResult(
            audit_id=audit.id,
            comparison_id="FIN-001",
            category="financial",
            field="total_amount",
            expected="100000.00",
            actual="120000.00",
            rule_reference="UCP 600 Art. 18",
            result="potential_discrepancy",
        )
    )
    db_session.commit()

    replay_resp = client.post(
        f"/api/v1/audits/{audit.id}/replay",
        headers=_headers(tok_alpha, org_alpha),
        json={"replay_mode": "updated_ruleset", "ruleset_version": "2.0.0", "regulatory_edition": "ISBP821-2023"},
    )
    assert replay_resp.status_code == 200, replay_resp.text
    r_data = replay_resp.json()
    assert r_data["replay_mode"] == "updated_ruleset"
    assert r_data["replay_summary"]["is_historical_mutation"] is False
    assert "items" in r_data["diff_summary"]

    # Historical finding remains preserved
    db_session.refresh(finding)
    assert finding.status == "open"
    assert db_session.query(AuditReplayRun).filter(AuditReplayRun.audit_id == audit.id).count() == 1

    replays_list = client.get(f"/api/v1/audits/{audit.id}/replays", headers=_headers(tok_alpha, org_alpha))
    assert replays_list.status_code == 200
    assert replays_list.json()["total"] == 1


# ── P2-C: Evaluation Lab & Feedback Loop ─────────────────────────────────────


def test_eval_lab_seed_run_feedback_governance_and_sft_curation(client, db_session: Session, test_setup: dict):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"].id
    tok_beta = test_setup["token_beta_auditor"]
    org_beta = test_setup["org_beta"].id

    seed_res = client.post("/api/v1/eval-lab/datasets/seed", headers=_headers(tok_alpha, org_alpha))
    assert seed_res.status_code == 200, seed_res.text
    ds_id = seed_res.json()["id"]
    assert seed_res.json()["case_count"] >= 3

    # Beta tenant cannot evaluate Alpha dataset
    cross_run = client.post(
        "/api/v1/eval-lab/runs",
        headers=_headers(tok_beta, org_beta),
        json={"dataset_id": ds_id},
    )
    assert cross_run.status_code == 404

    run_res = client.post(
        "/api/v1/eval-lab/runs",
        headers=_headers(tok_alpha, org_alpha),
        json={"dataset_id": ds_id, "provider": "deterministic-eval", "model_name": "grounding-baseline-v1"},
    )
    assert run_res.status_code == 200
    metrics = run_res.json()["metrics"]
    assert metrics["exact_match_accuracy"] == 1.0
    assert metrics["false_acceptance_rate"] == 0.0
    assert metrics["disagreement_detection_rate"] == 1.0

    # Reviewer Feedback stays pending_validation until explicitly validated
    fb_res = client.post(
        "/api/v1/eval-lab/feedback",
        headers=_headers(tok_alpha, org_alpha),
        json={
            "audit_id": test_setup["audit_alpha"].id,
            "finding_id": test_setup["finding_alpha"].id,
            "feedback_type": "investigation_accepted",
            "notes": "Confirmed by john@example.com for LC-1234567890",
        },
    )
    assert fb_res.status_code == 201
    fb_id = fb_res.json()["id"]
    assert fb_res.json()["validation_status"] == "pending_validation"

    val_res = client.post(
        f"/api/v1/eval-lab/feedback/{fb_id}/validate",
        headers=_headers(tok_alpha, org_alpha),
        json={"decision": "validated"},
    )
    assert val_res.status_code == 200
    assert val_res.json()["validation_status"] == "validated"

    # Offline SFT curation scrubs PII and enforces manual training gate
    sft_res = client.post(
        "/api/v1/eval-lab/sft-datasets/curate",
        headers=_headers(tok_alpha, org_alpha),
        json={"name": "Alpha Curated Compliance Split"},
    )
    assert sft_res.status_code == 200
    sft = sft_res.json()
    assert sft["total_samples"] >= 3
    assert sft["pii_redacted_count"] >= 2  # scrubbed email + 10-digit ref in feedback
    assert sft["manifest"]["auto_production_deploy"] is False
    assert db_session.query(ReviewerFeedback).filter(ReviewerFeedback.id == fb_id).first().validation_status == "validated"
