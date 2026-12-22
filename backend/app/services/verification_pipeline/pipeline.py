"""Risk-based adaptive orchestrator & VerifierExecution persistence for Track P1-C."""
from typing import List, Optional

from sqlalchemy.orm import Session

from ...models import Audit, Finding, FindingInvestigation, VerifierExecution
from .aggregator import aggregate_verification_decision
from .critic import run_independent_critic
from .evidence_verifier import run_evidence_verifier
from .regulatory_verifier import run_regulatory_verifier
from .schemas import IndependentVerificationResult, VerifierLayerOutput


def run_independent_verification(
    db: Session,
    finding: Finding,
    organization_id: str,
    investigation: Optional[FindingInvestigation] = None,
    *,
    use_critic_llm: bool = False,
) -> IndependentVerificationResult:
    """Execute risk-adapted independent verification layers and persist VerifierExecution rows."""
    if investigation is None:
        investigation = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == finding.id)
            .order_by(FindingInvestigation.created_at.desc())
            .first()
        )

    # Ensure relationship context available if critic uses ModelGateway
    audit_obj = db.get(Audit, finding.audit_id)
    if audit_obj is not None:
        setattr(finding, "audit", audit_obj)

    risk = (finding.severity or "medium").lower()
    layers: List[VerifierLayerOutput] = []

    # Layer 3A: Always run Evidence Verifier
    supporting, contradicting, ev_layer = run_evidence_verifier(db, finding, investigation)
    layers.append(ev_layer)

    # Layer 3B: Run Regulatory Verifier for medium/high/critical
    reg_refs = []
    if risk in ("medium", "high", "critical"):
        reg_refs, reg_layer = run_regulatory_verifier(finding, investigation)
        layers.append(reg_layer)

    # Layer 4: Run Independent Critic for high/critical (or whenever contradicting evidence appears)
    unresolved_questions: List[str] = []
    if risk in ("high", "critical") or contradicting:
        unresolved_questions, critic_layer = run_independent_critic(
            db,
            finding,
            investigation,
            supporting,
            contradicting,
            reg_refs,
            use_llm=use_critic_llm,
        )
        layers.append(critic_layer)

    # Layer 5: Decision Aggregator
    aggregated = aggregate_verification_decision(
        finding=finding,
        investigation=investigation,
        supporting=supporting,
        contradicting=contradicting,
        reg_refs=reg_refs,
        verifier_layers=layers,
        unresolved_questions=unresolved_questions,
    )

    ev_refs_json = [e.model_dump() for e in (supporting + contradicting)]
    for layer in aggregated.verifier_results:
        db.add(
            VerifierExecution(
                organization_id=organization_id,
                audit_id=finding.audit_id,
                finding_id=finding.id,
                investigation_id=investigation.id if investigation else None,
                verifier_role=layer.verifier_role,
                provider=layer.provider,
                model_name=layer.model_name,
                prompt_version=layer.prompt_version,
                status=layer.status,
                evidence_references=ev_refs_json,
                result_payload=layer.details,
                latency_ms=layer.latency_ms,
                prompt_tokens=layer.prompt_tokens,
                completion_tokens=layer.completion_tokens,
                error_message=layer.error_message,
            )
        )
    db.commit()
    return aggregated
