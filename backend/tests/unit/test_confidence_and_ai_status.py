"""Phase 5 regression tests for confidence semantics and AI investigation status lifecycle."""
import uuid
from unittest.mock import patch

import pytest
from pydantic_ai.models.test import TestModel
from sqlalchemy.orm import Session

from app.models import Document, ExtractedField, Finding, FindingInvestigation
from app.services.discrepancy_ai import (
    DiscrepancyInvestigationResult,
    investigate_audit_discrepancies_async,
    investigate_finding_async,
    serialize_investigation,
)
from app.services.document_ai.evidence import EvidenceSpan, ExtractedFieldResult


def _seed_finding_context(db_session: Session, test_setup: dict, *, validation_status: str = "verified", extraction_conf: float = 0.96, disagreement: str | None = None):
    audit = test_setup["audit_alpha"]
    user = test_setup["user_dual"]

    doc_lc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="lc",
        original_filename="LC_MT700.pdf",
        stored_path="/tmp/lc.pdf",
        status="processed",
        uploaded_by=user.id,
    )
    db_session.add(doc_lc)
    db_session.flush()

    f_amt = ExtractedField(
        id=str(uuid.uuid4()),
        document_id=doc_lc.id,
        field="amount",
        raw_value="USD 100,000.00",
        normalized_value="100000.00",
        confidence=extraction_conf,
        page=1,
        evidence_text="32B: USD 100000,00",
        validation_status=validation_status,
        is_valid=(validation_status != "invalid"),
        disagreement_notes=disagreement,
    )
    finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="financial",
        title="Invoice amount exceeds credit amount",
        severity="high",
        status="open",
        rule_reference="UCP 600 Art. 18(a)",
        expected_value="100000.00",
        actual_value="120000.00",
        difference="Exceeds limit by 20000.00",
    )
    db_session.add_all([f_amt, finding])
    db_session.commit()
    return audit, user, doc_lc, finding


def test_models_and_schemas_do_not_default_confidence_to_one(db_session: Session, test_setup: dict):
    audit, _, _, finding = _seed_finding_context(db_session, test_setup)
    inv_row = FindingInvestigation(
        finding_id=finding.id,
        audit_id=audit.id,
        organization_id=audit.organization_id,
    )
    db_session.add(inv_row)
    db_session.flush()
    assert inv_row.confidence_score is None
    assert inv_row.is_conclusive is False

    res_schema = DiscrepancyInvestigationResult(
        discrepancy_id="f1",
        discrepancy_type="amount",
        severity="high",
        explanation="explanation",
        affected_documents=["LC.pdf"],
        affected_fields=["amount"],
        suggested_review_action="Review",
    )
    assert res_schema.confidence_score is None
    assert res_schema.is_conclusive is False

    assert EvidenceSpan().confidence is None
    assert ExtractedFieldResult(field="lc_number", raw_value="LC-1").confidence is None


@pytest.mark.asyncio
async def test_offline_ai_returns_explicit_unavailable_and_null_confidence(db_session: Session, test_setup: dict):
    audit, user, _, finding = _seed_finding_context(db_session, test_setup)

    inv = await investigate_finding_async(db_session, finding.id, user, model_override=None)
    assert inv.status == "unavailable"
    assert inv.is_conclusive is False
    assert inv.provider == "offline"
    assert inv.confidence_score is None

    serialized = serialize_investigation(inv)
    assert serialized.status == "unavailable"
    assert serialized.confidence_score is None
    assert serialized.confidence_explanation is not None
    assert serialized.confidence_explanation["rule_engine_certainty"] == "deterministic"

    # Batch run counts unavailable separately without fabricating failure confidence
    batch = await investigate_audit_discrepancies_async(db_session, audit.id, user, force=True, model_override=None)
    assert batch.unavailable_count >= 1
    assert batch.investigated_count == 0
    assert all(r.confidence_score is None for r in batch.results)


@pytest.mark.asyncio
async def test_failed_and_zero_confidence_not_coerced_to_one(db_session: Session, test_setup: dict):
    audit, user, _, finding = _seed_finding_context(db_session, test_setup)

    failing_model = TestModel()
    with patch.object(failing_model, "request", side_effect=RuntimeError("Upstream 503")):
        failed_inv = await investigate_finding_async(db_session, finding.id, user, force=True, model_override=failing_model)

    assert failed_inv.status == "failed"
    assert failed_inv.is_conclusive is False
    assert failed_inv.confidence_score is None

    serialized_failed = serialize_investigation(failed_inv)
    assert serialized_failed.status == "failed"
    assert serialized_failed.confidence_score is None

    # Explicit 0.0 confidence must NOT be turned into 1.0 by serialize_investigation
    zero_inv = FindingInvestigation(
        finding_id=finding.id,
        audit_id=finding.audit_id,
        organization_id=audit.organization_id,
        status="inconclusive",
        is_conclusive=False,
        confidence_score=0.0,
        explanation="No reliable determination.",
        suggested_review_action="Manual review.",
    )
    db_session.add(zero_inv)
    db_session.commit()
    db_session.refresh(zero_inv)

    serialized_zero = serialize_investigation(zero_inv)
    assert serialized_zero.confidence_score == 0.0


@pytest.mark.asyncio
async def test_completed_with_warnings_and_separated_confidence_breakdown(db_session: Session, test_setup: dict):
    _, user, doc_lc, finding = _seed_finding_context(
        db_session,
        test_setup,
        validation_status="needs_review",
        extraction_conf=0.68,
        disagreement="LLM proposed 100001 vs 100000",
    )

    payload = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Invoice exceeds LC limit, though extracted LC amount required manual review.",
        "affected_documents": [doc_lc.original_filename],
        "affected_fields": ["amount"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B: USD 100000,00",
                "is_verified": True,
            }
        ],
        "relevant_reference": {
            "regulation": "UCP 600",
            "article": "Article 18",
            "title": "Commercial Invoice",
            "citation_text": "A commercial invoice must not be issued for an amount in excess of the credit.",
            "relevance_score": 0.92,
            "is_verified": True,
        },
        "suggested_review_action": "Verify 32B amount visually.",
        "uncertainty_notes": None,
        "confidence_score": 0.95,
        "is_conclusive": True,
    }

    inv = await investigate_finding_async(
        db_session, finding.id, user, force=True, model_override=TestModel(custom_output_args=payload)
    )
    assert inv.status == "completed_with_warnings"
    assert inv.is_conclusive is True
    assert inv.confidence_score is not None and inv.confidence_score <= 0.75

    serialized = serialize_investigation(inv)
    expl = serialized.confidence_explanation
    assert expl is not None
    assert expl["model_confidence"] == 0.95
    assert expl["extraction_confidence"] == 0.68
    assert expl["evidence_verification_score"] == 1.0
    assert expl["regulatory_grounding_score"] == 1.0
    assert expl["rule_engine_certainty"] == "deterministic"
    assert len(expl["warnings"]) >= 1
    assert serialized.confidence_score <= 0.75


@pytest.mark.asyncio
async def test_omitted_model_confidence_never_defaults_to_one(db_session: Session, test_setup: dict):
    _, user, doc_lc, finding = _seed_finding_context(db_session, test_setup, validation_status="verified", extraction_conf=0.98)

    payload = {
        "discrepancy_id": finding.id,
        "discrepancy_type": "amount",
        "severity": "high",
        "explanation": "Grounded explanation.",
        "affected_documents": [doc_lc.original_filename],
        "affected_fields": ["amount"],
        "evidence": [
            {
                "document_id": doc_lc.id,
                "filename": doc_lc.original_filename,
                "page": 1,
                "field": "amount",
                "value": "100000.00",
                "evidence_text": "32B: USD 100000,00",
                "is_verified": True,
            }
        ],
        "relevant_reference": None,
        "suggested_review_action": "Review amount discrepancy.",
        "uncertainty_notes": None,
        "confidence_score": None,
        "is_conclusive": True,
    }

    inv = await investigate_finding_async(
        db_session, finding.id, user, force=True, model_override=TestModel(custom_output_args=payload)
    )
    assert inv.status == "completed"
    assert inv.confidence_score is not None and inv.confidence_score <= 0.85
    assert inv.confidence_score != 1.0
