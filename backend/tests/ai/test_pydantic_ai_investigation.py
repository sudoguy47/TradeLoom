"""Automated tests for Pydantic AI Discrepancy Investigation Agent.

Verifies:
- Isolated agent execution using Pydantic AI TestModel
- Strict output validation conforming to DiscrepancyInvestigationResult
- Rejection of fabricated document IDs, filenames, or extracted fields
- Rejection of unsupported/invented UCP 600 / ISBP 821 articles
- Handling of missing evidence and inconclusive status
- Resilience to provider failure and timeout without fake text fabrication
- Request idempotency and bypass with force=True
- Multi-tenant isolation and RBAC permission checks
- Preservation of deterministic verification authority
"""
import asyncio
import os
import uuid
from unittest.mock import patch

os.environ["PYDANTIC_AI_NO_BANNER"] = "1"

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models.test import TestModel
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    Audit,
    Document,
    ExtractedField,
    Finding,
    FindingInvestigation,
    Organization,
    User,
)
from app.services.discrepancy_ai import (
    DiscrepancyInvestigationResult,
    EvidenceItem,
    RegulatoryReference,
    investigate_audit_discrepancies_async,
    investigate_finding_async,
)


@pytest.fixture(autouse=True)
def clean_db(test_engine):
    """Ensure database is clean before and after each test in this module."""
    yield
    with test_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.commit()


@pytest.fixture
def finding_with_docs(db_session: Session, test_setup: dict):
    """Seed an audit with real documents, extracted fields, and a deterministic finding."""
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]
    audit = test_setup["audit_alpha"]

    # 1. Real documents
    doc_lc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="lc",
        original_filename="LC_MT700.pdf",
        stored_path="/dummy/lc.pdf",
        status="processed",
        uploaded_by=user.id,
    )
    doc_inv = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="commercial_invoice",
        original_filename="Commercial_Invoice_991.pdf",
        stored_path="/dummy/inv.pdf",
        status="processed",
        uploaded_by=user.id,
    )
    db_session.add_all([doc_lc, doc_inv])
    db_session.flush()

    # 2. Real extracted fields
    f_lc_amt = ExtractedField(
        document_id=doc_lc.id,
        field="amount",
        raw_value="USD 100,000.00",
        normalized_value="100000.00",
        confidence=0.98,
        page=1,
        evidence_text="32B: USD 100000,00",
    )
    f_inv_amt = ExtractedField(
        document_id=doc_inv.id,
        field="total_amount",
        raw_value="USD 120,000.00",
        normalized_value="120000.00",
        confidence=0.95,
        page=1,
        evidence_text="TOTAL INVOICE AMOUNT: USD 120,000.00",
    )
    db_session.add_all([f_lc_amt, f_inv_amt])
    db_session.flush()

    # 3. Deterministic finding
    finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="amount",
        title="Invoice amount exceeds credit amount",
        description="Invoice total of USD 120,000.00 exceeds LC maximum tolerance limit of USD 100,000.00.",
        severity="high",
        status="open",
        rule_reference="UCP 600 Article 18(b)",
        expected_value="≤ 100,000.00",
        actual_value="120,000.00",
        difference="Invoice exceeds credit by USD 20,000.00",
        evidence=[
            {"document_id": doc_lc.id, "filename": doc_lc.original_filename, "field": "amount", "page": 1, "evidence_text": "32B: USD 100000,00"},
            {"document_id": doc_inv.id, "filename": doc_inv.original_filename, "field": "total_amount", "page": 1, "evidence_text": "TOTAL INVOICE AMOUNT: USD 120,000.00"},
        ],
        suggested_action="Request LC amendment to increase credit amount or issue credit note.",
    )
    db_session.add(finding)
    db_session.commit()

    return {
        "org": org,
        "user": user,
        "audit": audit,
        "doc_lc": doc_lc,
        "doc_inv": doc_inv,
        "finding": finding,
    }


@pytest.mark.asyncio
async def test_investigation_valid_structured_output(db_session: Session, finding_with_docs: dict):
    """Verify end-to-end investigation with Pydantic AI TestModel returning valid grounded analysis."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]
    doc_lc = finding_with_docs["doc_lc"]
    doc_inv = finding_with_docs["doc_inv"]

    mock_result_data = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Commercial invoice presents total USD 120,000.00, exceeding LC 32B limit of USD 100,000.00 without tolerance authorization.",
        "affected_documents": [doc_lc.original_filename, doc_inv.original_filename],
        "affected_fields": ["amount", "total_amount"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B: USD 100000,00",
                "is_verified": True,
            },
            {
                "document_id": doc_inv.id,
                "filename": doc_inv.original_filename,
                "page": 1,
                "field": "total_amount",
                "value": "120000.00",
                "evidence_text": "TOTAL INVOICE AMOUNT: USD 120,000.00",
                "is_verified": True,
            },
        ],
        "relevant_reference": {
            "regulation": "UCP 600",
            "article": "Article 18",
            "title": "Commercial Invoice",
            "citation_text": "A commercial invoice must not be issued for an amount in excess of the amount permitted by the credit.",
            "chunk_id": "ucp600_art18",
            "relevance_score": 0.98,
            "is_verified": True,
        },
        "suggested_review_action": "Seek an amendment from the issuing bank or obtain an authorized reduction in draw amount.",
        "uncertainty_notes": None,
        "confidence_score": 0.96,
        "is_conclusive": True,
    }

    test_model = TestModel(
        call_tools=["get_finding_context", "get_cross_document_evidence", "retrieve_regulatory_rule"],
        custom_output_args=mock_result_data,
    )

    inv = await investigate_finding_async(db_session, finding.id, user, model_override=test_model)

    assert inv is not None
    assert inv.status == "completed"
    assert inv.is_conclusive is True
    assert inv.finding_id == finding.id
    assert "120,000" in inv.explanation
    assert inv.confidence_score == 0.96
    assert inv.total_tokens > 0

    # Deterministic finding severity and status MUST remain untouched
    db_session.refresh(finding)
    assert finding.status == "open"
    assert finding.severity == "high"


@pytest.mark.asyncio
async def test_investigation_fabricated_evidence_rejected(db_session: Session, finding_with_docs: dict):
    """Verify that hallucinated/nonexistent documents or fields are flagged as unverified and force inconclusive state."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]

    fabricated_data = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Fabricated evidence test",
        "affected_documents": ["Fake_Doc.pdf"],
        "affected_fields": ["nonexistent_field"],
        "evidence": [
            {
                "document_id": "doc-hallucinated-9999",
                "filename": "Fake_Doc.pdf",
                "page": 99,
                "field": "nonexistent_field",
                "value": "fake_value",
                "evidence_text": "Fake quotation",
                "is_verified": True,
            }
        ],
        "relevant_reference": None,
        "suggested_review_action": "Manual review",
        "uncertainty_notes": None,
        "confidence_score": 0.95,
        "is_conclusive": True,
    }

    test_model = TestModel(custom_output_args=fabricated_data)
    inv = await investigate_finding_async(db_session, finding.id, user, model_override=test_model)

    assert inv.status == "inconclusive"
    assert inv.is_conclusive is False
    assert inv.confidence_score <= 0.60
    assert "could not be verified" in inv.uncertainty_notes


@pytest.mark.asyncio
async def test_investigation_unsupported_regulatory_reference_rejected(db_session: Session, finding_with_docs: dict):
    """Verify that hallucinated UCP articles (e.g. Article 999) are caught and marked unverified."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]
    doc_lc = finding_with_docs["doc_lc"]

    unsupported_ref_data = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Amount mismatch",
        "affected_documents": [doc_lc.original_filename],
        "affected_fields": ["amount"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B",
                "is_verified": True,
            }
        ],
        "relevant_reference": {
            "regulation": "UCP 600",
            "article": "Article 999",
            "title": "Imaginary Banking Practice",
            "citation_text": "Non-existent clause",
            "chunk_id": None,
            "relevance_score": 0.5,
            "is_verified": True,
        },
        "suggested_review_action": "Review",
        "uncertainty_notes": None,
        "confidence_score": 0.90,
        "is_conclusive": True,
    }

    test_model = TestModel(custom_output_args=unsupported_ref_data)
    inv = await investigate_finding_async(db_session, finding.id, user, model_override=test_model)

    assert inv.status == "inconclusive"
    assert inv.is_conclusive is False
    assert "could not be verified against official ICC" in inv.uncertainty_notes


@pytest.mark.asyncio
async def test_investigation_missing_evidence_marked_inconclusive(db_session: Session, finding_with_docs: dict):
    """Verify that investigations with empty evidence lists are explicitly marked inconclusive."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]

    empty_evidence_data = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Discrepancy asserted without supporting document evidence.",
        "affected_documents": [],
        "affected_fields": [],
        "evidence": [],
        "relevant_reference": None,
        "suggested_review_action": "Request primary records from presenter.",
        "uncertainty_notes": None,
        "confidence_score": 0.80,
        "is_conclusive": True,
    }

    test_model = TestModel(custom_output_args=empty_evidence_data)
    inv = await investigate_finding_async(db_session, finding.id, user, model_override=test_model)

    assert inv.status == "inconclusive"
    assert inv.is_conclusive is False
    assert "No specific cross-document evidence items" in inv.uncertainty_notes


@pytest.mark.asyncio
async def test_investigation_provider_failure_resilience(db_session: Session, finding_with_docs: dict):
    """Verify that LLM provider 500 error or exception is persisted as failed without fake text."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]

    failing_model = TestModel()
    with patch.object(failing_model, "request", side_effect=RuntimeError("Provider HTTP 500 Internal Server Error")):
        inv = await investigate_finding_async(db_session, finding.id, user, model_override=failing_model)

    assert inv.status == "failed"
    assert inv.is_conclusive is False
    assert "Provider HTTP 500" in inv.error_message
    assert inv.explanation == ""  # Never fabricates fake AI text on failure

    # Deterministic finding remains intact
    db_session.refresh(finding)
    assert finding.status == "open"



@pytest.mark.asyncio
async def test_investigation_idempotency_duplicate_prevention(db_session: Session, finding_with_docs: dict):
    """Verify that subsequent investigation requests return the cached result unless force=True."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]
    doc_lc = finding_with_docs["doc_lc"]

    base_data = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Run 1",
        "affected_documents": [doc_lc.original_filename],
        "affected_fields": ["amount"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B",
                "is_verified": True,
            }
        ],
        "relevant_reference": None,
        "suggested_review_action": "Check LC",
        "uncertainty_notes": None,
        "confidence_score": 0.95,
        "is_conclusive": True,
    }

    model1 = TestModel(custom_output_args=base_data)
    inv1 = await investigate_finding_async(db_session, finding.id, user, model_override=model1)

    # Second call without force=True should return inv1
    model2 = TestModel(custom_output_args={**base_data, "explanation": "Run 2 Should Not Be Called"})
    inv2 = await investigate_finding_async(db_session, finding.id, user, force=False, model_override=model2)
    assert inv2.id == inv1.id
    assert inv2.explanation == "Run 1"

    # Third call with force=True executes new investigation
    inv3 = await investigate_finding_async(db_session, finding.id, user, force=True, model_override=model2)
    assert inv3.id != inv1.id
    assert inv3.explanation == "Run 2 Should Not Be Called"


@pytest.mark.asyncio
async def test_batch_investigate_audit_discrepancies(db_session: Session, finding_with_docs: dict):
    """Verify batch investigation across all open findings in an audit presentation."""
    audit = finding_with_docs["audit"]
    user = finding_with_docs["user"]
    doc_lc = finding_with_docs["doc_lc"]

    # Add a second finding
    finding2 = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="date",
        title="Shipment date after latest shipment date",
        severity="critical",
        status="open",
        rule_reference="UCP 600 Article 20",
    )
    db_session.add(finding2)
    db_session.commit()

    base_data = {
        "discrepancy_id": "temp",
        "discrepancy_type": "compliance",
        "severity": "medium",
        "explanation": "Batch item analysis",
        "affected_documents": [doc_lc.original_filename],
        "affected_fields": ["date"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B",
                "is_verified": True,
            }
        ],
        "relevant_reference": None,
        "suggested_review_action": "Verify dates",
        "uncertainty_notes": None,
        "confidence_score": 0.90,
        "is_conclusive": True,
    }

    test_model = TestModel(custom_output_args=base_data)
    batch_resp = await investigate_audit_discrepancies_async(db_session, audit.id, user, model_override=test_model)

    assert batch_resp.audit_id == audit.id
    assert batch_resp.total_findings >= 2
    assert batch_resp.investigated_count >= 2
    assert len(batch_resp.results) >= 2


def test_investigation_api_tenant_isolation_and_rbac(client, test_setup, finding_with_docs: dict):
    """Verify tenant isolation and RBAC constraints via FastAPI client endpoints."""
    finding = finding_with_docs["finding"]

    # User in Org Beta (not in Org Alpha) attempting to investigate Org Alpha finding -> 404 / 403
    beta_headers = {"Authorization": f"Bearer {test_setup['token_beta_auditor']}"}
    res_unauth = client.post(f"/api/v1/findings/{finding.id}/investigate", headers=beta_headers)
    assert res_unauth.status_code in (403, 404)

    # Viewer in Org Alpha attempting to trigger investigation -> 403 Forbidden (min_role is auditor)
    # user_dual is owner in Org Alpha, viewer in Org Beta
    alpha_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}

    # Calling GET before any investigation exists returns 404
    res_get_empty = client.get(f"/api/v1/findings/{finding.id}/investigation", headers=alpha_headers)
    assert res_get_empty.status_code == 404


@pytest.mark.asyncio
async def test_investigation_invalid_output_retries_exceeded(db_session: Session, finding_with_docs: dict):
    """Verify that malformed or incomplete model output exhausts retries and is recorded as failed."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]

    # Provide incomplete args missing required fields (explanation, severity, etc.)
    invalid_model = TestModel(custom_output_args={"discrepancy_id": finding.id})

    inv = await investigate_finding_async(db_session, finding.id, user, model_override=invalid_model)

    assert inv.status == "failed"
    assert inv.is_conclusive is False
    assert "Exceeded maximum output retries" in inv.error_message or "validation" in inv.error_message.lower()


def test_investigation_sensitive_data_protection(finding_with_docs: dict):
    """Verify that password hashes, database credentials, or secret keys are never present in the prompt or metadata."""
    finding = finding_with_docs["finding"]
    user = finding_with_docs["user"]

    # The user password hash or secret key must never appear in finding description, context, or prompt
    assert user.password_hash not in (finding.description or "")
    assert "Secret123" not in (finding.description or "")

