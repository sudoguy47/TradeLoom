"""Typed contracts for Track P1-C Multi-Layer Independent Verification Pipeline."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

FinalVerificationStatus = Literal[
    "VERIFIED",
    "NEEDS_REVIEW",
    "INSUFFICIENT_EVIDENCE",
    "CONFLICTING_EVIDENCE",
    "REGULATORY_REFERENCE_UNVERIFIED",
    "UNAVAILABLE",
    "ERROR",
]


class VerifiedEvidenceItem(BaseModel):
    document_id: str
    document_type: str = ""
    page_number: int = 1
    field_name: str = ""
    extracted_value: str = ""
    evidence_reference: str = ""
    verification_status: str = "UNVERIFIED"  # VERIFIED | CONTRADICTED | UNVERIFIED | MISSING_EXTRACTION


class VerifiedRegulatoryRef(BaseModel):
    regulation: str
    article: str
    title: str = ""
    chunk_id: Optional[str] = None
    citation_excerpt: str = ""
    verification_status: str = "UNVERIFIED"  # VERIFIED | UNVERIFIED
    applicability_note: str = ""


class VerifierLayerOutput(BaseModel):
    verifier_role: str  # evidence_verifier | regulatory_verifier | independent_critic | decision_aggregator
    status: str
    provider: str = "deterministic"
    model_name: str = ""
    prompt_version: str = "v1"
    issues: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error_message: str = ""


class IndependentVerificationResult(BaseModel):
    finding_id: str
    audit_id: str
    investigation_id: Optional[str] = None
    risk_level: str
    summary: str
    suspected_root_cause: str
    supporting_evidence: List[VerifiedEvidenceItem] = Field(default_factory=list)
    contradicting_evidence: List[VerifiedEvidenceItem] = Field(default_factory=list)
    regulatory_references: List[VerifiedRegulatoryRef] = Field(default_factory=list)
    verifier_results: List[VerifierLayerOutput] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)
    confidence_score: Optional[float] = None
    confidence_explanation: Dict[str, Any] = Field(default_factory=dict)
    final_investigation_status: FinalVerificationStatus
    human_review_required: bool
