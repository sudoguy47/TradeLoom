"""Layer 5: Decision Aggregator synthesizing independent verifier outputs into calibrated status."""
import time
from typing import List, Optional

from ...models import Finding, FindingInvestigation
from .schemas import (
    FinalVerificationStatus,
    IndependentVerificationResult,
    VerifiedEvidenceItem,
    VerifiedRegulatoryRef,
    VerifierLayerOutput,
)

PROMPT_VERSION = "decision-aggregator-v1"


def aggregate_verification_decision(
    *,
    finding: Finding,
    investigation: Optional[FindingInvestigation],
    supporting: List[VerifiedEvidenceItem],
    contradicting: List[VerifiedEvidenceItem],
    reg_refs: List[VerifiedRegulatoryRef],
    verifier_layers: List[VerifierLayerOutput],
    unresolved_questions: List[str],
) -> IndependentVerificationResult:
    """Produce calibrated, non-inflated IndependentVerificationResult without altering Finding verdict."""
    started = time.perf_counter()
    risk = (finding.severity or "medium").lower()
    layer_statuses = {v.verifier_role: v.status for v in verifier_layers}

    has_error = any(v.status == "ERROR" for v in verifier_layers)
    has_conflict = bool(contradicting) or any(v.status == "CONFLICTING_EVIDENCE" for v in verifier_layers)
    has_unverified_reg = (
        any(r.verification_status != "VERIFIED" for r in reg_refs)
        or layer_statuses.get("regulatory_verifier") == "REGULATORY_REFERENCE_UNVERIFIED"
    )
    has_insufficient = (
        len(supporting) == 0
        or layer_statuses.get("evidence_verifier") == "INSUFFICIENT_EVIDENCE"
    )
    has_critic_flags = layer_statuses.get("independent_critic") == "NEEDS_REVIEW"

    final_status: FinalVerificationStatus
    if has_error:
        final_status = "ERROR"
        conf = None
        human_review = True
    elif has_conflict:
        final_status = "CONFLICTING_EVIDENCE"
        conf = 0.25
        human_review = True
    elif has_unverified_reg:
        final_status = "REGULATORY_REFERENCE_UNVERIFIED"
        conf = 0.30 if supporting else 0.15
        human_review = True
    elif has_insufficient:
        final_status = "INSUFFICIENT_EVIDENCE"
        conf = 0.20 if not supporting else 0.35
        human_review = True
    elif has_critic_flags or unresolved_questions:
        final_status = "NEEDS_REVIEW"
        conf = 0.65
        human_review = True
    else:
        final_status = "VERIFIED"
        # Calibrated confidence capped by evidence & risk rather than arbitrary 1.0
        base = 0.90 if reg_refs else 0.80
        if investigation and investigation.confidence_score is not None:
            conf = round(min(base, max(0.5, float(investigation.confidence_score))), 2)
        else:
            conf = base
        human_review = risk in ("critical", "high")

    summary = (
        f"Verification status: {final_status} "
        f"(supporting={len(supporting)}, contradicting={len(contradicting)}, "
        f"verified_regulations={sum(1 for r in reg_refs if r.verification_status == 'VERIFIED')})."
    )
    root_cause = (
        investigation.explanation
        if (investigation and investigation.explanation.strip())
        else f"Deterministic finding triggered by rule '{finding.rule_reference or finding.category}' "
             f"(expected '{finding.expected_value or '—'}', actual '{finding.actual_value or '—'}')."
    )

    agg_layer = VerifierLayerOutput(
        verifier_role="decision_aggregator",
        status=final_status,
        provider="deterministic",
        model_name="evidence-calibrated-aggregator",
        prompt_version=PROMPT_VERSION,
        details={
            "human_review_required": human_review,
            "confidence_score": conf,
            "risk_level": risk,
        },
        latency_ms=int((time.perf_counter() - started) * 1000),
    )

    return IndependentVerificationResult(
        finding_id=finding.id,
        audit_id=finding.audit_id,
        investigation_id=investigation.id if investigation else None,
        risk_level=risk,
        summary=summary,
        suspected_root_cause=root_cause,
        supporting_evidence=supporting,
        contradicting_evidence=contradicting,
        regulatory_references=reg_refs,
        verifier_results=[*verifier_layers, agg_layer],
        unresolved_questions=unresolved_questions,
        confidence_score=conf,
        confidence_explanation={
            "final_status": final_status,
            "supporting_evidence_count": len(supporting),
            "contradicting_evidence_count": len(contradicting),
            "verified_regulatory_count": sum(1 for r in reg_refs if r.verification_status == "VERIFIED"),
            "deterministic_finding_immutable": True,
            "layer_statuses": {v.verifier_role: v.status for v in [*verifier_layers, agg_layer]},
        },
        final_investigation_status=final_status,
        human_review_required=human_review,
    )
