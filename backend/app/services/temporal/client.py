"""Temporal Client integration for TradeLoom durable workflow orchestration."""
import logging
from datetime import timedelta
from typing import Any, Optional

from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from ...config import get_settings
from .workflows import DocumentProcessingWorkflow

logger = logging.getLogger("tradeloom.temporal.client")


async def get_temporal_client() -> Client:
    """Connect to configured Temporal server."""
    settings = get_settings()
    return await Client.connect(settings.TEMPORAL_HOST, namespace=settings.TEMPORAL_NAMESPACE)


async def start_temporal_document_workflow(
    audit_id: str,
    organization_id: str,
    actor_id: Optional[str] = None,
    client: Optional[Client] = None,
    require_approval_for_high_risk: bool = False,
) -> dict[str, Any]:
    """Start durable 10-stage DocumentProcessingWorkflow with idempotent workflow ID."""
    settings = get_settings()
    temporal_client = client or await get_temporal_client()
    workflow_id = f"tradeloom-audit-{audit_id}"
    task_queue = settings.TEMPORAL_TASK_QUEUE

    try:
        handle = await temporal_client.start_workflow(
            DocumentProcessingWorkflow.run,
            args=[audit_id, organization_id, actor_id, require_approval_for_high_risk],
            id=workflow_id,
            task_queue=task_queue,
            execution_timeout=timedelta(hours=24),
            id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
        )
        logger.info("Started Temporal workflow %s (run_id: %s)", workflow_id, handle.run_id)
        return {
            "ok": True,
            "workflow_id": workflow_id,
            "run_id": handle.run_id,
            "already_running": False,
        }
    except WorkflowAlreadyStartedError as exc:
        logger.warning("Temporal workflow %s is already running: %s", workflow_id, exc)
        return {
            "ok": True,
            "workflow_id": workflow_id,
            "run_id": exc.run_id,
            "already_running": True,
        }


async def signal_temporal_approval(
    audit_id: str,
    approval_id: str,
    decision: str,
    decided_by: str,
    notes: str = "",
    client: Optional[Client] = None,
) -> bool:
    """Deliver a human approval signal to a paused DocumentProcessingWorkflow."""
    try:
        temporal_client = client or await get_temporal_client()
        handle = temporal_client.get_workflow_handle(f"tradeloom-audit-{audit_id}")
        await handle.signal(
            DocumentProcessingWorkflow.submit_approval_decision,
            args=[approval_id, decision, decided_by, notes],
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("Temporal approval signal skipped/unavailable for audit %s: %s", audit_id, exc)
        return False


async def get_workflow_progress(audit_id: str, client: Optional[Client] = None) -> Optional[dict[str, Any]]:
    """Query active Temporal workflow for current stage and progress."""
    try:
        temporal_client = client or await get_temporal_client()
        workflow_id = f"tradeloom-audit-{audit_id}"
        handle = temporal_client.get_workflow_handle(workflow_id)
        desc = await handle.describe()
        if desc.status == WorkflowExecutionStatus.RUNNING:
            return await handle.query(DocumentProcessingWorkflow.get_progress)
        return {
            "status": str(desc.status),
            "is_completed": desc.status == WorkflowExecutionStatus.COMPLETED,
        }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not query Temporal workflow for audit %s: %s", audit_id, exc)
        return None
