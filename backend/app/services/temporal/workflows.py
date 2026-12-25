"""Temporal 10-Stage Durable Workflow for TradeLoom Compliance Execution."""
from datetime import timedelta
from typing import Any, Optional

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import (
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


@workflow.defn(sandboxed=False)
class DocumentProcessingWorkflow:
    """10-stage durable compliance workflow with heartbeats, retries, and human approval signals."""

    def __init__(self) -> None:
        self.current_stage: str = "initialized"
        self.stage_index: int = 0
        self.total_stages: int = 10
        self.audit_id: str = ""
        self.organization_id: str = ""
        self.result_summary: dict[str, Any] = {}
        self.is_completed: bool = False
        self.waiting_for_approval: bool = False
        self.pending_approval_id: Optional[str] = None
        self._approval_decision: Optional[dict[str, str]] = None
        self._cancelled: bool = False
        self._cancel_reason: str = ""

    @workflow.query
    def get_current_stage(self) -> str:
        return self.current_stage

    @workflow.query
    def get_progress(self) -> dict[str, Any]:
        return {
            "current_stage": self.current_stage,
            "stage_index": self.stage_index,
            "total_stages": self.total_stages,
            "audit_id": self.audit_id,
            "waiting_for_approval": self.waiting_for_approval,
            "pending_approval_id": self.pending_approval_id,
            "is_completed": self.is_completed,
            "result_summary": self.result_summary,
        }

    @workflow.signal
    def submit_approval_decision(
        self,
        approval_id: str,
        decision: str,
        decided_by: str,
        notes: str = "",
    ) -> None:
        """Resume a WAITING_FOR_APPROVAL workflow when an authorized reviewer decides."""
        self._approval_decision = {
            "approval_id": approval_id,
            "decision": decision,
            "decided_by": decided_by,
            "notes": notes,
        }
        self.waiting_for_approval = False

    @workflow.signal
    def cancel_with_reason(self, reason: str = "Cancelled by operator") -> None:
        self._cancelled = True
        self._cancel_reason = reason

    @workflow.run
    async def run(
        self,
        audit_id: str,
        organization_id: str,
        actor_id: Optional[str] = None,
        require_approval_for_high_risk: bool = False,
    ) -> dict[str, Any]:
        self.audit_id = audit_id
        self.organization_id = organization_id
        wf_info = workflow.info()

        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            backoff_coefficient=2.0,
            maximum_interval=timedelta(seconds=15),
            maximum_attempts=3,
        )
        extraction_timeout = timedelta(seconds=180)
        heartbeat_timeout = timedelta(seconds=60)

        try:
            # Stage 1: Audit Initialization
            self.current_stage = "audit_initialization"
            self.stage_index = 1
            await workflow.execute_activity(
                initialize_audit_activity,
                args=[audit_id, organization_id, wf_info.workflow_id, wf_info.run_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            # Stage 2: Document Validation
            self.current_stage = "document_validation"
            self.stage_index = 2
            val_result = await workflow.execute_activity(
                validate_documents_activity,
                args=[audit_id, organization_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            # Stage 3: Document Extraction (PDF/OCR + Classification + Fields with heartbeats)
            self.current_stage = "document_extraction"
            self.stage_index = 3
            await workflow.execute_activity(
                extract_documents_activity,
                args=[audit_id, organization_id],
                start_to_close_timeout=extraction_timeout,
                heartbeat_timeout=heartbeat_timeout,
                retry_policy=retry_policy,
            )

            # Stage 4: Field Normalization
            self.current_stage = "field_normalization"
            self.stage_index = 4
            await workflow.execute_activity(
                normalize_and_upsert_lc_activity,
                args=[audit_id, organization_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            # Stage 5: Deterministic Compliance Checks
            self.current_stage = "deterministic_compliance_checks"
            self.stage_index = 5
            verification_counts = await workflow.execute_activity(
                verify_ucp_rules_activity,
                args=[audit_id, organization_id],
                start_to_close_timeout=timedelta(seconds=60),
                retry_policy=retry_policy,
            )

            # Stage 6: AI Investigation
            self.current_stage = "ai_investigation"
            self.stage_index = 6
            ai_summary = await workflow.execute_activity(
                investigate_discrepancies_activity,
                args=[audit_id, organization_id, actor_id],
                start_to_close_timeout=timedelta(seconds=120),
                heartbeat_timeout=timedelta(seconds=60),
                retry_policy=retry_policy,
            )

            # Stage 7: Independent Verification
            self.current_stage = "independent_verification"
            self.stage_index = 7
            verify_summary = await workflow.execute_activity(
                independent_verification_activity,
                args=[audit_id, organization_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            # Optional Durable Human Approval Pause
            approval_decision = None
            if require_approval_for_high_risk and verify_summary.get("human_review_required"):
                self.current_stage = "WAITING_FOR_APPROVAL"
                wait_rec = await workflow.execute_activity(
                    record_waiting_for_approval_activity,
                    args=[audit_id, organization_id, actor_id],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=retry_policy,
                )
                # Publish waiting state only WITH the approval id: progress
                # queries must never observe waiting=true + pending=None.
                self.pending_approval_id = wait_rec.get("approval_id")
                self.waiting_for_approval = True
                await workflow.wait_condition(
                    lambda: self._approval_decision is not None or self._cancelled,
                    timeout=timedelta(hours=24),
                )
                if self._cancelled:
                    raise RuntimeError(self._cancel_reason or "Workflow cancelled during approval wait.")
                approval_decision = self._approval_decision
                await workflow.execute_activity(
                    resolve_approval_gate_activity,
                    args=[
                        audit_id,
                        organization_id,
                        approval_decision.get("approval_id") or self.pending_approval_id or "",
                        approval_decision.get("decision", "approve"),
                        approval_decision.get("decided_by", "system"),
                        approval_decision.get("notes", ""),
                    ],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=retry_policy,
                )

            # Stage 8: Report Generation
            self.current_stage = "report_generation"
            self.stage_index = 8
            report_result = await workflow.execute_activity(
                generate_report_activity,
                args=[audit_id, organization_id, actor_id],
                start_to_close_timeout=timedelta(seconds=60),
                retry_policy=retry_policy,
            )

            # Stage 9: Notification Dispatch
            self.current_stage = "notification_dispatch"
            self.stage_index = 9
            notif_result = await workflow.execute_activity(
                dispatch_notifications_activity,
                args=[audit_id, organization_id, verification_counts],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            # Stage 10: Workflow Completion
            self.current_stage = "workflow_completion"
            self.stage_index = 10
            comp_result = await workflow.execute_activity(
                complete_workflow_activity,
                args=[audit_id, organization_id, verification_counts, actor_id],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )

            self.current_stage = "completed"
            self.is_completed = True
            self.result_summary = {
                "ok": True,
                "status": comp_result.get("status"),
                "counts": verification_counts,
                "ai_investigation": ai_summary,
                "verification": verify_summary,
                "approval": approval_decision,
                "report_id": report_result.get("report_id"),
                "report_version": report_result.get("version"),
                "documents_processed": val_result.get("document_count"),
                "notifications": notif_result.get("notifications_dispatched", []),
            }
            return self.result_summary
        except Exception as exc:
            await workflow.execute_activity(
                mark_workflow_failed_activity,
                args=[audit_id, organization_id, str(exc)[:400], self._cancelled],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=2),
            )
            raise
