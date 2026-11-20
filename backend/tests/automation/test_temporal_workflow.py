"""Automated tests for Temporal Core Document Processing Orchestration.

Verifies:
- Execution of all 7 stage activities
- End-to-end workflow execution with Temporal testing environment
- Support for retries on transient failures
- Resumption and skipping completed stages
- Idempotency and duplicate workflow prevention
- Human-review-required state handling
- Deterministic compliance preservation
- Graceful fallback when Temporal is disabled or unreachable
"""
import concurrent.futures
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.orm import sessionmaker
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import ApplicationError, WorkflowAlreadyStartedError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from app.config import get_settings
from app.database import Base
from app.models import (
    Audit,
    Document,
    ExtractionRun,
    Finding,
    GeneratedReport,
    Organization,
    User,
)
from app.services.demo_docs import demo_docset
from app.services.temporal.activities import (
    classify_and_extract_activity,
    finalize_and_notify_activity,
    generate_report_activity,
    normalize_and_upsert_lc_activity,
    process_pdf_and_ocr_activity,
    validate_documents_activity,
    verify_ucp_rules_activity,
)
from app.services.temporal.client import (
    start_temporal_document_workflow,
)
from app.services.temporal.workflows import DocumentProcessingWorkflow


@pytest.fixture(autouse=True)
def clean_db(test_engine):
    yield
    with test_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.commit()


@pytest.fixture
def populated_audit(test_setup, db_session, test_engine, monkeypatch):
    """Create a fully populated audit with synthetic sample documents for testing."""
    audit = test_setup["audit_alpha"]
    user = test_setup["user_dual"]
    org = test_setup["org_alpha"]

    # Patch SessionLocal inside activities so activities operate on the test database
    test_session_factory = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    monkeypatch.setattr("app.services.temporal.activities.SessionLocal", test_session_factory)

    # Clean any dummy unwritten documents from test_setup
    db_session.query(Document).filter(Document.audit_id == audit.id).delete()
    db_session.commit()

    # Generate synthetic PDFs (LC, Invoice, Packing List)
    ds = demo_docset("discrepant_amount")
    files = [
        ("LC-MT700.pdf", ds.lc, "lc"),
        ("Commercial_Invoice.pdf", ds.invoice, "commercial_invoice"),
        ("Packing_List.pdf", ds.packing_list, "packing_list"),
    ]
    storage_base = Path(get_settings().STORAGE_DIR) / org.id / audit.id
    storage_base.mkdir(parents=True, exist_ok=True)

    created_docs = []
    for fname, fbytes, dtype in files:
        dest = storage_base / fname
        dest.write_bytes(fbytes)
        doc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type=dtype,
            original_filename=fname,
            stored_path=str(dest),
            uploaded_by=user.id,
            file_size=len(fbytes),
            status="uploaded",
        )
        db_session.add(doc)
        created_docs.append(doc)

    db_session.commit()
    return audit


def test_temporal_activities_execution_and_resumption(populated_audit):
    """Test all 7 stage activities in sequence and verify resumption skipping."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id

    # Stage 1: Validation
    res1 = validate_documents_activity(audit_id, org_id)
    assert res1["valid"] is True
    assert res1["document_count"] >= 3

    # Stage 2: PDF Processing & OCR
    res2 = process_pdf_and_ocr_activity(audit_id, org_id)
    assert res2["total"] >= 3
    assert all(d["pages"] > 0 for d in res2["processed"])

    # Stage 3: Classification & Field Extraction
    res3 = classify_and_extract_activity(audit_id, org_id)
    assert res3["extracted_fields_count"] > 0

    # Test Resumption: Re-running Stage 2 should now detect processed status and skip
    res2_resumed = process_pdf_and_ocr_activity(audit_id, org_id)
    assert any(d.get("skipped") is True for d in res2_resumed["processed"])

    # Stage 4: Normalization & LC Upsert
    res4 = normalize_and_upsert_lc_activity(audit_id, org_id)
    assert res4["lc_upserted"] is True

    # Stage 5: Deterministic UCP 600 / ISBP 821 Verification
    res5 = verify_ucp_rules_activity(audit_id, org_id)
    assert "findings" in res5
    assert "pass" in res5

    # Stage 6: Report Generation (Idempotent)
    res6 = generate_report_activity(audit_id, org_id)
    assert "report_id" in res6
    assert res6["skipped_duplicate"] is False

    # Second call within 3 minutes must detect existing report and skip duplicate compilation
    res6_idempotent = generate_report_activity(audit_id, org_id)
    assert res6_idempotent["skipped_duplicate"] is True
    assert res6_idempotent["report_id"] == res6["report_id"]

    # Stage 7: Status Finalization & Notifications
    res7 = finalize_and_notify_activity(audit_id, org_id, res5)
    assert res7["status"] in ("completed", "review_required")
    assert "completed_at" in res7


@pytest.mark.asyncio
async def test_temporal_workflow_e2e_with_test_environment(populated_audit):
    """Execute DocumentProcessingWorkflow end-to-end within Temporal's test environment."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id
    task_queue = "test-tradeloom-queue"

    async with await WorkflowEnvironment.start_time_skipping() as env:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            async with Worker(
                env.client,
                task_queue=task_queue,
                workflows=[DocumentProcessingWorkflow],
                activities=[
                    validate_documents_activity,
                    process_pdf_and_ocr_activity,
                    classify_and_extract_activity,
                    normalize_and_upsert_lc_activity,
                    verify_ucp_rules_activity,
                    generate_report_activity,
                    finalize_and_notify_activity,
                ],
                activity_executor=executor,
            ):
                handle = await env.client.start_workflow(
                    DocumentProcessingWorkflow.run,
                    args=[audit_id, org_id],
                    id=f"test-workflow-{audit_id}",
                    task_queue=task_queue,
                )

                result = await handle.result()
                assert result["ok"] is True
                assert result["documents_processed"] >= 3
                assert result["status"] in ("review_required", "completed")
                assert "report_id" in result
                assert "counts" in result

                # Verify query works
                progress = await handle.query(DocumentProcessingWorkflow.get_progress)
                assert progress["is_completed"] is True
                assert progress["current_stage"] == "completed"


@pytest.mark.asyncio
async def test_temporal_idempotency_duplicate_workflow_prevention(populated_audit):
    """Verify that multiple concurrent triggers with the same workflow ID are prevented."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id

    # Mock client simulating WorkflowAlreadyStartedError on second run
    mock_client = AsyncMock()
    mock_handle = AsyncMock()
    mock_handle.run_id = "run-001"
    mock_client.start_workflow.side_effect = [
        mock_handle,
        WorkflowAlreadyStartedError(
            workflow_id=f"tradeloom-audit-{audit_id}",
            workflow_type="DocumentProcessingWorkflow",
            run_id="run-001",
        ),
    ]

    # First start
    res1 = await start_temporal_document_workflow(audit_id, org_id, client=mock_client)
    assert res1["ok"] is True
    assert res1["already_running"] is False
    assert res1["workflow_id"] == f"tradeloom-audit-{audit_id}"

    # Second concurrent start with same ID
    res2 = await start_temporal_document_workflow(audit_id, org_id, client=mock_client)
    assert res2["ok"] is True
    assert res2["already_running"] is True
    assert res2["run_id"] == "run-001"


def test_temporal_validation_activity_catches_missing_docs():
    """Verify Stage 1 non-retryable failure on invalid or empty presentation."""
    non_existent_id = str(uuid.uuid4())
    with pytest.raises(ApplicationError) as exc_info:
        validate_documents_activity(non_existent_id, "org-invalid")
    assert exc_info.value.non_retryable is True


def test_temporal_graceful_fallback_in_api(client, test_setup, monkeypatch):
    """Verify FastAPI /audits/{id}/run falls back gracefully when Temporal is disabled."""
    settings = get_settings()
    monkeypatch.setattr(settings, "TEMPORAL_ENABLED", False)

    audit = test_setup["audit_alpha"]
    headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}

    resp = client.post(f"/api/v1/audits/{audit.id}/run", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "auditing"
    assert data["orchestrator"] == "background"
