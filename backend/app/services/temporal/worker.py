"""Standalone Temporal Worker for TradeLoom 10-Stage Workflow."""
import asyncio
import concurrent.futures
import logging
import signal

from temporalio.client import Client
from temporalio.worker import Worker

from ...config import get_settings
from .activities import (
    classify_and_extract_activity,
    complete_workflow_activity,
    dispatch_notifications_activity,
    extract_documents_activity,
    finalize_and_notify_activity,
    generate_report_activity,
    independent_verification_activity,
    initialize_audit_activity,
    investigate_discrepancies_activity,
    mark_workflow_failed_activity,
    normalize_and_upsert_lc_activity,
    process_pdf_and_ocr_activity,
    record_waiting_for_approval_activity,
    resolve_approval_gate_activity,
    validate_documents_activity,
    verify_ucp_rules_activity,
)
from .workflows import DocumentProcessingWorkflow

logger = logging.getLogger("tradeloom.temporal.worker")

ALL_TEMPORAL_ACTIVITIES = [
    initialize_audit_activity,
    validate_documents_activity,
    process_pdf_and_ocr_activity,
    classify_and_extract_activity,
    extract_documents_activity,
    normalize_and_upsert_lc_activity,
    verify_ucp_rules_activity,
    investigate_discrepancies_activity,
    independent_verification_activity,
    record_waiting_for_approval_activity,
    resolve_approval_gate_activity,
    generate_report_activity,
    dispatch_notifications_activity,
    complete_workflow_activity,
    finalize_and_notify_activity,
    mark_workflow_failed_activity,
]


async def run_worker(client: Client = None, stop_event: asyncio.Event = None):
    """Run Temporal worker processing 10-stage document verification workflows."""
    settings = get_settings()
    temporal_client = client or await Client.connect(
        settings.TEMPORAL_HOST,
        namespace=settings.TEMPORAL_NAMESPACE,
    )
    task_queue = settings.TEMPORAL_TASK_QUEUE

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        worker = Worker(
            temporal_client,
            task_queue=task_queue,
            workflows=[DocumentProcessingWorkflow],
            activities=ALL_TEMPORAL_ACTIVITIES,
            activity_executor=executor,
        )

        logger.info("Starting TradeLoom Temporal worker on queue '%s'...", task_queue)
        if stop_event:
            async with worker:
                await stop_event.wait()
        else:
            await worker.run()


def main():
    """CLI entrypoint for standalone Temporal worker."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    stop_event = asyncio.Event()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        loop.run_until_complete(run_worker(stop_event=stop_event))
    except KeyboardInterrupt:
        logger.info("Temporal worker stopped by user.")


if __name__ == "__main__":
    main()
