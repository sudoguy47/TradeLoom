"""Layer 4: Independent Critic detecting contradictions, unsupported assumptions & reasoning gaps."""
import time
from typing import List, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...models import Finding, FindingInvestigation
from ..model_gateway import GatewayRequest, default_gateway
from .schemas import VerifiedEvidenceItem, VerifiedRegulatoryRef, VerifierLayerOutput

PROMPT_VERSION = "independent-critic-v1"


class CriticLLMSchema(BaseModel):
    agrees_with_investigation: bool
    contradictions_found: List[str] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)
    critique_summary: str


def run_independent_critic(
    db: Session,
    finding: Finding,
    investigation: Optional[FindingInvestigation],
    supporting: List[VerifiedEvidenceItem],
    contradicting: List[VerifiedEvidenceItem],
    reg_refs: List[VerifiedRegulatoryRef],
    *,
    use_llm: bool = False,
) -> Tuple[List[str], VerifierLayerOutput]:
    """Review investigator, evidence verifier, and regulatory verifier independently."""
    started = time.perf_counter()
    issues: List[str] = []
    unresolved_questions: List[str] = []
    provider = "deterministic-critic"
    model_name = "rule-consistency-critic"
    in_tok = 0
    out_tok = 0
    err_msg = ""

    # 1. Deterministic structural & contradiction critique
    if investigation:
        if investigation.is_conclusive and not supporting:
            issues.append("Reasoning gap: investigation marked conclusive without verified supporting evidence.")
        if investigation.is_conclusive and contradicting:
            issues.append("Contradiction: investigation marked conclusive despite contradicting evidence items.")
        if investigation.is_conclusive and any(r.verification_status != "VERIFIED" for r in reg_refs):
            issues.append("Unverified regulation: investigation marked conclusive while regulatory reference failed verification.")
        if not investigation.explanation.strip():
            issues.append("Investigation provides empty explanation text.")
    else:
        unresolved_questions.append("No LLM investigation has been executed; human review of raw evidence required.")

    if contradicting:
        for c in contradicting:
            unresolved_questions.append(
                f"Resolve discrepancy on '{c.field_name or c.document_id}' (status={c.verification_status})."
            )

    if not finding.expected_value and not finding.actual_value:
        unresolved_questions.append("Deterministic finding lacks expected/actual comparison strings.")

    # 2. Optional independent LLM critique via ModelGateway for high-risk findings when configured
    if use_llm and investigation is not None:
        prompt = (
            f"Critique this compliance finding investigation without trusting prior claims.\n"
            f"Finding: {finding.title} (severity={finding.severity}, expected={finding.expected_value}, actual={finding.actual_value})\n"
            f"Investigation explanation: {investigation.explanation[:800]}\n"
            f"Verified evidence count: {len(supporting)}; Contradicting count: {len(contradicting)}\n"
            f"Return JSON: agrees_with_investigation (bool), contradictions_found (list), "
            f"unresolved_questions (list), critique_summary (str)."
        )
        req = GatewayRequest(
            organization_id=finding.audit.organization_id if getattr(finding, "audit", None) else "",
            audit_id=finding.audit_id,
            task_type="verification",
            risk_level=finding.severity,
            prompt=prompt,
            system_prompt="You are an independent adversarial trade compliance critic. Highlight unsupported assumptions.",
            output_schema=CriticLLMSchema,
        )
        gw_res = default_gateway.generate_structured(req, db=db)
        if gw_res.ok and gw_res.parsed:
            provider = gw_res.provider
            model_name = gw_res.model_name
            in_tok = gw_res.prompt_tokens
            out_tok = gw_res.completion_tokens
            parsed = gw_res.parsed
            for c_item in parsed.get("contradictions_found") or []:
                issues.append(f"LLM Critic contradiction: {c_item}")
            for q_item in parsed.get("unresolved_questions") or []:
                unresolved_questions.append(str(q_item))
            if not parsed.get("agrees_with_investigation", True):
                issues.append(f"LLM Critic flagged disagreement: {parsed.get('critique_summary', '')}")
        elif gw_res.error and "No healthy or policy-permitted LLM" not in gw_res.error:
            err_msg = gw_res.error
            issues.append(f"Independent critic LLM error: {err_msg}")

    if err_msg:
        status = "ERROR"
    elif issues or unresolved_questions:
        status = "CONFLICTING_EVIDENCE" if contradicting else "NEEDS_REVIEW"
    else:
        status = "VERIFIED"

    layer = VerifierLayerOutput(
        verifier_role="independent_critic",
        status=status,
        provider=provider,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        issues=issues,
        details={"unresolved_questions_count": len(unresolved_questions)},
        latency_ms=int((time.perf_counter() - started) * 1000),
        prompt_tokens=in_tok,
        completion_tokens=out_tok,
        error_message=err_msg,
    )
    return unresolved_questions, layer
