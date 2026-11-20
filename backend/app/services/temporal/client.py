"""Temporal Client integration for TradeLoom.

Handles client connection, workflow dispatching with idempotent workflow IDs,
and seamless fallback to local background processing when Temporal is not enabled.
"""
import logging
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
    host = settings.TEMPORAL_HOST
    namespace = settings.TEMPORAL_NAMESPACE
    logger.info("Connecting to Temporal server at %s (namespace: %s)", host, namespace)
    return await Client.connect(host, namespace=namespace)


async def start_temporal_document_workflow(
    audit_id: str,
    organization_id: str,
    actor_id: Optional[str] = None,
    client: Optional[Client] = None,
) -> dict[str, Any]:
    """Start durable DocumentProcessingWorkflow with idempotent workflow ID.

    Workflow ID convention: 'tradeloom-audit-{audit_id}'
    Prevents duplicate executions of the same audit simultaneously.
    """
    settings = get_settings()
    temporal_client = client or await get_temporal_client()
    workflow_id = f"tradeloom-audit-{audit_id}"
    task_queue = settings.TEMPORAL_TASK_QUEUE

    try:
        handle = await temporal_client.start_workflow(
            DocumentProcessingWorkflow.run,
            args=[audit_id, organization_id, actor_id],
            id=workflow_id,
            task_queue=task_queue,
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


async def get_workflow_progress(audit_id: str, client: Optional[Client] = None) -> Optional[dict[str, Any]]:
    """Query active Temporal workflow for current stage and progress."""
    try:
        temporal_client = client or await get_temporal_client()
        workflow_id = f"tradeloom-audit-{audit_id}"
        handle = temporal_client.get_workflow_handle(workflow_id)
        desc = await handle.describe()
        if desc.status == WorkflowExecutionStatus.RUNNING:
            progress = await handle.query(DocumentProcessingWorkflow.get_progress)
            return progress
        return {
            "status": str(desc.status),
            "is_completed": desc.status == WorkflowExecutionStatus.COMPLETED,
        }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not query Temporal workflow for audit %s: %s", audit_id, exc)
        return None
