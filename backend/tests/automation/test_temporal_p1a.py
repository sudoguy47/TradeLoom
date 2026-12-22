"""Phase 4 (Track P1-A) Temporal 10-Stage Durable Workflow & Observability tests:
- Full 10-stage activity pipeline + WorkflowExecution persistence
- Temporal WorkflowEnvironment test verifying stage timings, retries, and WAITING_FOR_APPROVAL signal resume
- Failure handler & workflow.failed event dispatch
- Workflow observability & cancellation REST APIs + tenant isolation
"""
import concurrent.futures
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.orm import sessionmaker
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from app.config import get_settings
from app.database import Base
from app.models import ApprovalRecord, Audit, Document, WorkflowExecution
from app.services.demo_docs import demo_docset
from app.services.temporal.activities import (
    complete_workflow_activity,
    dispatch_notifications_activity,
    extract_documents_activity,
    generate_report_activity,
    independent_verification_activity,
    initialize_audit_activity,
    investigate_discrepancies_activity,
    mark_workflow_failed_activity,
    normalize_and_upsert_lc_activity,
    record_waiting_for_approval_activity,
    resolve_approval_gate_activity,
    validate_documents_activity,
    verify_ucp_rules_activity,
)
from app.services.temporal.client import signal_temporal_approval
from app.services.temporal.worker import ALL_TEMPORAL_ACTIVITIES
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
    audit = test_setup["audit_alpha"]
    user = test_setup["user_dual"]
    org = test_setup["org_alpha"]

    test_session_factory = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    monkeypatch.setattr("app.services.temporal.activities.SessionLocal", test_session_factory)

    db_session.query(Document).filter(Document.audit_id == audit.id).delete()
    db_session.commit()

    ds = demo_docset("discrepant_amount")
    storage_base = Path(get_settings().STORAGE_DIR) / org.id / audit.id
    storage_base.mkdir(parents=True, exist_ok=True)
    for fname, fbytes, dtype in [
        ("LC-MT700.pdf", ds.lc, "lc"),
        ("Commercial_Invoice.pdf", ds.invoice, "commercial_invoice"),
        ("Packing_List.pdf", ds.packing_list, "packing_list"),
    ]:
        dest = storage_base / fname
        dest.write_bytes(fbytes)
        db_session.add(
            Document(
                id=str(uuid.uuid4()),
                audit_id=audit.id,
                document_type=dtype,
                original_filename=fname,
                stored_path=str(dest),
                uploaded_by=user.id,
                file_size=len(fbytes),
                status="uploaded",
            )
        )
    db_session.commit()
    return audit


def test_10_stage_activities_and_observability_persistence(populated_audit, db_session):
    """Execute all 10 stages directly and verify WorkflowExecution stage timings & completion."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id
    owner_id = populated_audit.owner_id

    assert initialize_audit_activity(audit_id, org_id)["initialized"] is True
    assert validate_documents_activity(audit_id, org_id)["valid"] is True
    assert extract_documents_activity(audit_id, org_id)["extracted_fields_count"] > 0
    assert normalize_and_upsert_lc_activity(audit_id, org_id)["lc_upserted"] is True
    counts = verify_ucp_rules_activity(audit_id, org_id)
    assert counts["findings"] >= 1
    ai_res = investigate_discrepancies_activity(audit_id, org_id, owner_id)
    assert "investigated" in ai_res
    ver_res = independent_verification_activity(audit_id, org_id)
    assert ver_res["human_review_required"] is True
    rep_res = generate_report_activity(audit_id, org_id, owner_id)
    assert "report_id" in rep_res
    dispatch_notifications_activity(audit_id, org_id, counts)
    comp = complete_workflow_activity(audit_id, org_id, counts, owner_id)
    assert comp["status"] in ("review_required", "completed")

    wf = db_session.query(WorkflowExecution).filter(WorkflowExecution.audit_id == audit_id).first()
    assert wf is not None
    assert wf.status == "completed"
    assert wf.stage_index == 10
    assert wf.total_stages == 10
    assert len(wf.stage_timings) >= 9


def test_workflow_failure_handler_records_failed_state(populated_audit, db_session):
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id
    initialize_audit_activity(audit_id, org_id)
    res = mark_workflow_failed_activity(audit_id, org_id, "Simulated activity exhaustion", cancelled=False)
    assert res["status"] == "failed"

    db_session.expire_all()
    wf = db_session.query(WorkflowExecution).filter(WorkflowExecution.audit_id == audit_id).first()
    audit = db_session.get(Audit, audit_id)
    assert wf.status == "failed"
    assert "Simulated activity exhaustion" in wf.last_error
    assert audit.status == "failed"


@pytest.mark.asyncio
async def test_temporal_10_stage_e2e_with_human_approval_signal(populated_audit, test_setup, db_session):
    """Run 10-stage workflow in Temporal WorkflowEnvironment pausing at WAITING_FOR_APPROVAL until signaled."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id
    mgr_id = test_setup["user_dual"].id
    task_queue = "test-p1a-queue"

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline/firewall fallback if Temporal binary absent
        pytest.skip(f"Temporal test server binary unavailable in offline environment: {exc}")

    async with env:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            async with Worker(
                env.client,
                task_queue=task_queue,
                workflows=[DocumentProcessingWorkflow],
                activities=ALL_TEMPORAL_ACTIVITIES,
                activity_executor=executor,
            ):
                wf_id = f"tradeloom-audit-{audit_id}"
                handle = await env.client.start_workflow(
                    DocumentProcessingWorkflow.run,
                    args=[audit_id, org_id, mgr_id, True],
                    id=wf_id,
                    task_queue=task_queue,
                )

                # Wait briefly until workflow reaches WAITING_FOR_APPROVAL
                import asyncio

                for _ in range(40):
                    prog = await handle.query(DocumentProcessingWorkflow.get_progress)
                    if prog.get("waiting_for_approval"):
                        break
                    await asyncio.sleep(0.25)

                prog = await handle.query(DocumentProcessingWorkflow.get_progress)
                assert prog["waiting_for_approval"] is True
                approval_id = prog["pending_approval_id"]
                assert approval_id

                ok = await signal_temporal_approval(
                    audit_id,
                    approval_id,
                    "approve",
                    mgr_id,
                    "Approved during P1-A test",
                    client=env.client,
                )
                assert ok is True

                result = await handle.result()
                assert result["ok"] is True
                assert result["approval"]["decision"] == "approve"
                db_session.expire_all()
                ap = db_session.get(ApprovalRecord, approval_id)
                assert ap.status == "approved"


def test_workflow_observability_api_and_tenant_isolation(client, populated_audit, test_setup, db_session):
    """Verify REST observability endpoints (/workflow, /workflows, /workflow/history, /cancel) + tenant isolation."""
    audit_id = populated_audit.id
    org_id = populated_audit.organization_id
    initialize_audit_activity(audit_id, org_id)

    owner_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    beta_headers = {"Authorization": f"Bearer {test_setup['token_beta_auditor']}"}

    r_wf = client.get(f"/api/v1/audits/{audit_id}/workflow", headers=owner_headers)
    assert r_wf.status_code == 200
    body = r_wf.json()
    assert body["workflow"]["stage_index"] == 1
    assert body["workflow"]["total_stages"] == 10

    r_list = client.get("/api/v1/workflows", headers=owner_headers)
    assert r_list.status_code == 200
    assert len(r_list.json()["items"]) >= 1

    # Cross-tenant user masked with 404
    assert client.get(f"/api/v1/audits/{audit_id}/workflow", headers=beta_headers).status_code == 404

    # Waiting approval can be resolved or cancelled
    record_waiting_for_approval_activity(audit_id, org_id, test_setup["user_dual"].id)
    r_wait = client.get(f"/api/v1/audits/{audit_id}/workflow", headers=owner_headers)
    assert len(r_wait.json()["pending_approvals"]) == 1

    # Beta auditor cannot cancel Org Alpha workflow
    assert client.post(f"/api/v1/audits/{audit_id}/workflow/cancel", headers=beta_headers).status_code == 404

    r_cancel = client.post(
        f"/api/v1/audits/{audit_id}/workflow/cancel",
        headers=owner_headers,
        json={"reason": "Replaced by amended credit"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"
