"""Investigation Runner coordinating Pydantic AI agent execution, persistence, and audit logging."""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ...deps import verify_audit_access, verify_finding_access
from ...models import Audit, AuditEvent, Finding, FindingInvestigation, User
from ..ai_config import resolve_ai_config
from ..audit_service import log_event
from ..rag import get_rag_service
from .agent import InvestigationDeps, discrepancy_investigation_agent
from .model_factory import build_pydantic_ai_model
from .schemas import (
    BatchInvestigationResponse,
    DiscrepancyInvestigationResult,
    InvestigationResponse,
)
from .validator import validate_investigation_result

logger = logging.getLogger("tradeloom.pydantic_ai.runner")


async def investigate_finding_async(
    db: Session,
    finding_id: str,
    user: User,
    force: bool = False,
    model_override: Optional[Any] = None,
    timeout_seconds: float = 30.0,
) -> FindingInvestigation:
    """Execute Pydantic AI discrepancy investigation asynchronously.

    Strictly honors:
    1. Deterministic authority: Never modifies finding status, severity, or rule verdicts.
    2. Tenant scoping: Enforces org and audit access controls.
    3. Idempotency: Returns recent completed investigation unless force=True.
    4. Failure resilience: Explicitly persists failed state on error without fabricating AI text.
    """
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="auditor")

    # 1. Idempotency check: recent investigation within 15 minutes
    if not force:
        recent = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .filter(FindingInvestigation.status.in_(["completed", "inconclusive"]))
            .order_by(FindingInvestigation.created_at.desc())
            .first()
        )
        if recent and recent.created_at:
            delta = (datetime.now(timezone.utc) - (recent.created_at if recent.created_at.tzinfo else recent.created_at.replace(tzinfo=timezone.utc))).total_seconds()
            if delta < 900:  # 15 minutes
                logger.info("Returning recent cached investigation %s for finding %s", recent.id, finding.id)
                return recent

    # 2. Model resolution
    ai_config = resolve_ai_config(db, audit.organization_id)
    model = model_override or build_pydantic_ai_model(ai_config)

    provider_name = getattr(model, "model_name", None) or (ai_config.provider if ai_config else "unknown")
    model_name = getattr(model, "model_name", None) or (ai_config.model if ai_config else "unknown")

    # If AI provider is unconfigured, return explicit failed record without inventing fake text
    if model is None:
        failed_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="failed",
            is_conclusive=False,
            provider="offline",
            model_name="",
            error_message="AI provider not configured. Please configure OpenAI, Gemini, or Claude in Organization AI Settings.",
            triggered_by_id=user.id,
        )
        db.add(failed_inv)
        db.commit()
        db.refresh(failed_inv)
        return failed_inv

    # 3. Setup Dependencies
    rag_service = get_rag_service()
    deps = InvestigationDeps(
        db=db,
        audit_id=audit.id,
        organization_id=audit.organization_id,
        finding=finding,
        rag_service=rag_service,
    )

    prompt = (
        f"Investigate discrepancy '{finding.title}' (category: {finding.category}, severity: {finding.severity}) "
        f"for Audit ID {audit.id}. "
        f"Verified difference: {finding.difference or 'None'}. "
        f"Expected: {finding.expected_value or '—'} vs Actual: {finding.actual_value or '—'}. "
        f"Governing reference: {finding.rule_reference or 'None'}."
    )

    started_at = time.perf_counter()
    try:
        # Bounded execution with strict timeout
        run_res = await asyncio.wait_for(
            discrepancy_investigation_agent.run(prompt, deps=deps, model=model),
            timeout=timeout_seconds,
        )
        latency_ms = int((time.perf_counter() - started_at) * 1000)

        # Post-execution validation against DB ground truth & RAG corpus
        validated_result: DiscrepancyInvestigationResult = validate_investigation_result(run_res.output, deps)

        # Standardized token consumption tracking
        usage = getattr(run_res, "usage", None)
        prompt_tokens = getattr(usage, "input_tokens", 0) or 0
        completion_tokens = getattr(usage, "output_tokens", 0) or 0
        total_tokens = prompt_tokens + completion_tokens

        inv_status = "completed" if validated_result.is_conclusive else "inconclusive"

        inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status=inv_status,
            is_conclusive=validated_result.is_conclusive,
            provider=str(provider_name),
            model_name=str(model_name),
            explanation=validated_result.explanation,
            suggested_review_action=validated_result.suggested_review_action,
            uncertainty_notes=validated_result.uncertainty_notes or "",
            confidence_score=validated_result.confidence_score,
            structured_result=validated_result.model_dump(),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            error_message="",
            triggered_by_id=user.id,
        )
        db.add(inv)
        log_event(
            db, audit.organization_id, audit.id, "finding_investigation_completed",
            f"AI Investigation for finding '{finding.title}' completed in {latency_ms}ms ({inv_status}).",
            actor=user,
            metadata={"finding_id": finding.id, "status": inv_status, "tokens": total_tokens},
        )
        db.commit()
        db.refresh(inv)
        return inv

    except asyncio.TimeoutError:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        logger.warning("Investigation timed out after %ds for finding %s", timeout_seconds, finding.id)
        failed_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="failed",
            is_conclusive=False,
            provider=str(provider_name),
            model_name=str(model_name),
            error_message=f"Investigation timed out after {timeout_seconds} seconds.",
            latency_ms=latency_ms,
            triggered_by_id=user.id,
        )
        db.add(failed_inv)
        db.commit()
        db.refresh(failed_inv)
        return failed_inv

    except Exception as exc:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        logger.exception("Investigation failed for finding %s: %s", finding.id, exc)
        failed_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="failed",
            is_conclusive=False,
            provider=str(provider_name),
            model_name=str(model_name),
            error_message=f"Model investigation failed: {exc}",
            latency_ms=latency_ms,
            triggered_by_id=user.id,
        )
        db.add(failed_inv)
        db.commit()
        db.refresh(failed_inv)
        return failed_inv


def investigate_finding_sync(
    db: Session,
    finding_id: str,
    user: User,
    force: bool = False,
    model_override: Optional[Any] = None,
    timeout_seconds: float = 30.0,
) -> FindingInvestigation:
    """Synchronous convenience wrapper for investigate_finding_async."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    if loop.is_running():
        # In a running loop (e.g. within an async worker), create a task or run via thread pool
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                asyncio.run,
                investigate_finding_async(db, finding_id, user, force, model_override, timeout_seconds),
            )
            return future.result()
    else:
        return loop.run_until_complete(
            investigate_finding_async(db, finding_id, user, force, model_override, timeout_seconds)
        )


async def investigate_audit_discrepancies_async(
    db: Session,
    audit_id: str,
    user: User,
    force: bool = False,
    model_override: Optional[Any] = None,
) -> BatchInvestigationResponse:
    """Batch investigate all open discrepancy findings for an audit presentation."""
    audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")

    findings = (
        db.query(Finding)
        .filter(Finding.audit_id == audit.id)
        .filter(Finding.status != "resolved")
        .order_by(Finding.created_at.asc())
        .all()
    )

    results: List[InvestigationResponse] = []
    investigated = 0
    inconclusive = 0
    failed = 0
    total_tokens = 0
    total_latency = 0

    for f in findings:
        inv = await investigate_finding_async(db, f.id, user, force=force, model_override=model_override)
        total_tokens += (inv.total_tokens or 0)
        total_latency += (inv.latency_ms or 0)

        if inv.status == "completed":
            investigated += 1
        elif inv.status == "inconclusive":
            inconclusive += 1
        else:
            failed += 1

        results.append(serialize_investigation(inv))

    return BatchInvestigationResponse(
        audit_id=audit.id,
        total_findings=len(findings),
        investigated_count=investigated,
        inconclusive_count=inconclusive,
        failed_count=failed,
        total_tokens_consumed=total_tokens,
        total_latency_ms=total_latency,
        results=results,
    )


def serialize_investigation(inv: FindingInvestigation) -> InvestigationResponse:
    """Serialize a FindingInvestigation entity into a response schema."""
    structured = None
    if inv.structured_result and isinstance(inv.structured_result, dict):
        try:
            structured = DiscrepancyInvestigationResult.model_validate(inv.structured_result)
        except Exception:
            structured = None

    return InvestigationResponse(
        investigation_id=inv.id,
        finding_id=inv.finding_id,
        audit_id=inv.audit_id,
        organization_id=inv.organization_id,
        status=inv.status,
        is_conclusive=inv.is_conclusive,
        provider=inv.provider or "",
        model_name=inv.model_name or "",
        explanation=inv.explanation or "",
        suggested_review_action=inv.suggested_review_action or "",
        uncertainty_notes=inv.uncertainty_notes or None,
        confidence_score=inv.confidence_score or 1.0,
        structured_result=structured,
        prompt_tokens=inv.prompt_tokens or 0,
        completion_tokens=inv.completion_tokens or 0,
        total_tokens=inv.total_tokens or 0,
        latency_ms=inv.latency_ms or 0,
        error_message=inv.error_message or None,
        created_at=inv.created_at.isoformat() if inv.created_at else "",
    )
