"""Investigation Runner coordinating Pydantic AI agent execution, persistence, and audit logging."""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from ...deps import verify_audit_access, verify_finding_access
from ...models import Finding, FindingInvestigation, User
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


def _non_completed_explanation(status_val: str, reason: str) -> dict[str, Any]:
    return {
        "status": status_val,
        "model_confidence": None,
        "extraction_confidence": None,
        "evidence_verification_score": None,
        "regulatory_grounding_score": None,
        "rule_engine_certainty": "deterministic",
        "warnings": [],
        "final_confidence": None,
        "reason": reason,
    }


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
    3. Idempotency: Returns recent non-failed/non-unavailable investigation unless force=True.
    4. Failure & offline semantics: Unavailable AI sets status='unavailable' and confidence=None;
       failed/timeout runs set status='failed' and confidence=None (never 1.0).
    """
    finding, audit, _ = verify_finding_access(db, user, finding_id, min_role="auditor")

    # 1. Idempotency check: recent investigation within 15 minutes
    if not force:
        recent = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .filter(FindingInvestigation.status.in_(["completed", "completed_with_warnings", "inconclusive"]))
            .order_by(FindingInvestigation.created_at.desc())
            .first()
        )
        if recent and recent.created_at:
            delta = (
                datetime.now(timezone.utc)
                - (recent.created_at if recent.created_at.tzinfo else recent.created_at.replace(tzinfo=timezone.utc))
            ).total_seconds()
            if delta < 900:
                logger.info("Returning recent cached investigation %s for finding %s", recent.id, finding.id)
                return recent

    # 2. Model resolution
    ai_config = resolve_ai_config(db, audit.organization_id)
    model = model_override or build_pydantic_ai_model(ai_config)

    provider_name = getattr(model, "model_name", None) or (ai_config.provider if ai_config else "unknown")
    model_name = getattr(model, "model_name", None) or (ai_config.model if ai_config else "unknown")

    # Offline / unconfigured AI -> explicit unavailable status with null confidence
    if model is None:
        unavailable_reason = (
            "AI provider not configured. Offline deterministic compliance rules remain authoritative; "
            "configure an AI provider in Organization AI Settings to enable AI diagnostics."
        )
        unavailable_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="unavailable",
            is_conclusive=False,
            provider="offline",
            model_name="",
            confidence_score=None,
            structured_result={"confidence_explanation": _non_completed_explanation("unavailable", unavailable_reason)},
            error_message=unavailable_reason,
            triggered_by_id=user.id,
        )
        db.add(unavailable_inv)
        db.commit()
        db.refresh(unavailable_inv)
        return unavailable_inv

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
        run_res = await asyncio.wait_for(
            discrepancy_investigation_agent.run(prompt, deps=deps, model=model),
            timeout=timeout_seconds,
        )
        latency_ms = int((time.perf_counter() - started_at) * 1000)

        validated_result: DiscrepancyInvestigationResult = validate_investigation_result(run_res.output, deps)

        usage = getattr(run_res, "usage", None)
        prompt_tokens = getattr(usage, "input_tokens", 0) or 0
        completion_tokens = getattr(usage, "output_tokens", 0) or 0
        total_tokens = prompt_tokens + completion_tokens

        explanation_meta = validated_result.confidence_explanation or {}
        inv_status = explanation_meta.get("status") or ("completed" if validated_result.is_conclusive else "inconclusive")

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
        msg = f"Investigation timed out after {timeout_seconds} seconds."
        logger.warning("Investigation timed out after %ds for finding %s", timeout_seconds, finding.id)
        failed_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="failed",
            is_conclusive=False,
            provider=str(provider_name),
            model_name=str(model_name),
            confidence_score=None,
            structured_result={"confidence_explanation": _non_completed_explanation("failed", msg)},
            error_message=msg,
            latency_ms=latency_ms,
            triggered_by_id=user.id,
        )
        db.add(failed_inv)
        db.commit()
        db.refresh(failed_inv)
        return failed_inv

    except Exception as exc:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        msg = f"Model investigation failed: {exc}"
        logger.exception("Investigation failed for finding %s: %s", finding.id, exc)
        failed_inv = FindingInvestigation(
            finding_id=finding.id,
            audit_id=audit.id,
            organization_id=audit.organization_id,
            status="failed",
            is_conclusive=False,
            provider=str(provider_name),
            model_name=str(model_name),
            confidence_score=None,
            structured_result={"confidence_explanation": _non_completed_explanation("failed", msg)},
            error_message=msg,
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
    severities: Optional[List[str]] = None,
) -> BatchInvestigationResponse:
    """Batch investigate open discrepancy findings for an audit presentation.

    When `severities` is given (e.g. Temporal Stage 6 passes critical/high),
    only findings with those severities are investigated.
    """
    audit, _ = verify_audit_access(db, user, audit_id, min_role="auditor")

    findings_q = (
        db.query(Finding)
        .filter(Finding.audit_id == audit.id)
        .filter(Finding.status != "resolved")
    )
    if severities:
        findings_q = findings_q.filter(Finding.severity.in_(severities))
    findings = findings_q.order_by(Finding.created_at.asc()).all()

    results: List[InvestigationResponse] = []
    investigated = 0
    warnings_count = 0
    inconclusive = 0
    failed = 0
    unavailable = 0
    total_tokens = 0
    total_latency = 0

    for f in findings:
        inv = await investigate_finding_async(db, f.id, user, force=force, model_override=model_override)
        total_tokens += (inv.total_tokens or 0)
        total_latency += (inv.latency_ms or 0)

        if inv.status == "completed":
            investigated += 1
        elif inv.status == "completed_with_warnings":
            investigated += 1
            warnings_count += 1
        elif inv.status == "inconclusive":
            inconclusive += 1
        elif inv.status == "unavailable":
            unavailable += 1
        else:
            failed += 1

        results.append(serialize_investigation(inv))

    return BatchInvestigationResponse(
        audit_id=audit.id,
        total_findings=len(findings),
        investigated_count=investigated,
        completed_with_warnings_count=warnings_count,
        inconclusive_count=inconclusive,
        failed_count=failed,
        unavailable_count=unavailable,
        total_tokens_consumed=total_tokens,
        total_latency_ms=total_latency,
        results=results,
    )


def serialize_investigation(inv: FindingInvestigation) -> InvestigationResponse:
    """Serialize a FindingInvestigation entity without coercing missing confidence to 1.0."""
    structured = None
    confidence_explanation = None
    if inv.structured_result and isinstance(inv.structured_result, dict):
        confidence_explanation = inv.structured_result.get("confidence_explanation")
        if "discrepancy_id" in inv.structured_result:
            try:
                structured = DiscrepancyInvestigationResult.model_validate(inv.structured_result)
                if structured.confidence_explanation and not confidence_explanation:
                    confidence_explanation = structured.confidence_explanation
            except Exception:
                structured = None

    # Failed or unavailable investigations must never present a high or numeric confidence score
    if inv.status in ("failed", "unavailable"):
        confidence_score = None
        if not confidence_explanation:
            confidence_explanation = _non_completed_explanation(
                inv.status, inv.error_message or f"Investigation ended with status '{inv.status}'."
            )
    else:
        confidence_score = inv.confidence_score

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
        confidence_score=confidence_score,
        confidence_explanation=confidence_explanation,
        structured_result=structured,
        prompt_tokens=inv.prompt_tokens or 0,
        completion_tokens=inv.completion_tokens or 0,
        total_tokens=inv.total_tokens or 0,
        latency_ms=inv.latency_ms or 0,
        error_message=inv.error_message or None,
        created_at=inv.created_at.isoformat() if inv.created_at else "",
    )
