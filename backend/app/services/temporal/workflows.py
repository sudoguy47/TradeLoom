"""Temporal Workflow for TradeLoom Core Document Processing.

Coordinates durable execution of the 7 processing stages:
1. Document upload and validation
2. PDF processing and OCR
3. Document classification and field extraction
4. Data normalization & LC denormalization
5. Deterministic UCP 600 / ISBP 821 verification
6. Report generation
7. Status finalization & business notifications

Features:
- Durable state across worker restarts
- Exponential backoff retries on transient errors
- Idempotency & resumption without re-running completed work
- Preserves 100% deterministic compliance rules
"""
from datetime import timedelta
from typing import Any, Optional

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import (
        classify_and_extract_activity,
        finalize_and_notify_activity,
        generate_report_activity,
        normalize_and_upsert_lc_activity,
        process_pdf_and_ocr_activity,
        validate_documents_activity,
        verify_ucp_rules_activity,
    )


@workflow.defn(sandboxed=False)
class DocumentProcessingWorkflow:
    """Orchestrates end-to-end document verification for trade finance presentations."""

    def __init__(self) -> None:
        self.current_stage: str = "initialized"
        self.stage_index: int = 0
        self.audit_id: str = ""
        self.organization_id: str = ""
        self.result_summary: dict[str, Any] = {}
        self.is_completed: bool = False

    @workflow.query
    def get_current_stage(self) -> str:
        """Query workflow for current active stage."""
        return self.current_stage

    @workflow.query
    def get_progress(self) -> dict[str, Any]:
        """Query workflow execution progress metadata."""
        return {
            "current_stage": self.current_stage,
            "stage_index": self.stage_index,
            "total_stages": 7,
            "audit_id": self.audit_id,
            "is_completed": self.is_completed,
            "result_summary": self.result_summary,
        }

    @workflow.run
    async def run(
        self,
        audit_id: str,
        organization_id: str,
        actor_id: Optional[str] = None,
    ) -> dict[str, Any]:
        self.audit_id = audit_id
        self.organization_id = organization_id

        # Standard retry policy for transient failures
        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            backoff_coefficient=2.0,
            maximum_interval=timedelta(seconds=10),
            maximum_attempts=3,
        )

        activity_timeout = timedelta(seconds=180)

        # Stage 1: Document Upload and Validation
        self.current_stage = "document_validation"
        self.stage_index = 1
        val_result = await workflow.execute_activity(
            validate_documents_activity,
            args=[audit_id, organization_id],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        # Stage 2: PDF Processing and OCR
        self.current_stage = "pdf_processing_and_ocr"
        self.stage_index = 2
        ocr_result = await workflow.execute_activity(
            process_pdf_and_ocr_activity,
            args=[audit_id, organization_id],
            start_to_close_timeout=activity_timeout,
            retry_policy=retry_policy,
        )

        # Stage 3: Classification and Field Extraction
        self.current_stage = "classification_and_extraction"
        self.stage_index = 3
        extract_result = await workflow.execute_activity(
            classify_and_extract_activity,
            args=[audit_id, organization_id],
            start_to_close_timeout=activity_timeout,
            retry_policy=retry_policy,
        )

        # Stage 4: Data Normalization & LC denormalization
        self.current_stage = "data_normalization"
        self.stage_index = 4
        norm_result = await workflow.execute_activity(
            normalize_and_upsert_lc_activity,
            args=[audit_id, organization_id],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        # Stage 5: Deterministic UCP 600 / ISBP 821 Verification
        self.current_stage = "ucp_rules_verification"
        self.stage_index = 5
        verification_counts = await workflow.execute_activity(
            verify_ucp_rules_activity,
            args=[audit_id, organization_id],
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=retry_policy,
        )

        # Stage 6: Report Generation (Idempotent)
        self.current_stage = "report_generation"
        self.stage_index = 6
        report_result = await workflow.execute_activity(
            generate_report_activity,
            args=[audit_id, organization_id, actor_id],
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=retry_policy,
        )

        # Stage 7: Processing Status Updates & Business Notifications
        self.current_stage = "status_finalization"
        self.stage_index = 7
        final_result = await workflow.execute_activity(
            finalize_and_notify_activity,
            args=[audit_id, organization_id, verification_counts, actor_id],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        self.current_stage = "completed"
        self.is_completed = True
        self.result_summary = {
            "ok": True,
            "status": final_result.get("status"),
            "counts": verification_counts,
            "report_id": report_result.get("report_id"),
            "report_version": report_result.get("version"),
            "documents_processed": val_result.get("document_count"),
            "notifications": final_result.get("notifications_dispatched", []),
        }

        return self.result_summary
