"""Pydantic AI Schemas for Trade Finance Discrepancy Investigation.

All models enforce strict typing, evidence grounding, and regulatory citation verification.
Deterministic compliance decisions remain the sole authority; AI confidence reflects
diagnostic certainty only.
"""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    """Specific piece of cross-document evidence cited in the investigation."""

    document_id: str = Field(..., description="Database ID of the source document")
    filename: str = Field(..., description="Original filename of the source document")
    page: int = Field(default=1, ge=1, description="Physical page number where the evidence appears")
    field: str = Field(..., description="Extracted field name (e.g., 'total_amount', 'port_of_loading')")
    value: str = Field(..., description="Observed raw or normalized value")
    evidence_text: str = Field(..., description="Exact textual excerpt from the document establishing this value")
    is_verified: bool = Field(default=False, description="True only after verified against database extracted fields")


class RegulatoryReference(BaseModel):
    """Governing ICC trade finance statutory rule (UCP 600 or ISBP 821)."""

    regulation: str = Field(..., description="Governing regulatory framework ('UCP 600' or 'ISBP 821')")
    article: str = Field(..., description="Article or paragraph number (e.g., 'Article 14', 'Paragraph L2')")
    title: str = Field(..., description="Official title of the regulatory provision")
    citation_text: str = Field(..., description="Verbatim statutory text retrieved from verified compliance corpus")
    chunk_id: Optional[str] = Field(default=None, description="Provenance ID of the retrieved regulatory corpus chunk")
    relevance_score: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Relevance score from RAG retrieval")
    is_verified: bool = Field(default=False, description="True only after verified against ICC regulatory corpus")


class DiscrepancyInvestigationResult(BaseModel):
    """Structured, verified AI discrepancy investigation analysis.

    Notice: AI-generated confidence_score reflects diagnostic certainty only,
    and must never be interpreted as an override of deterministic compliance decisions.
    """

    discrepancy_id: str = Field(..., description="ID of the Finding being investigated")
    discrepancy_type: str = Field(..., description="Category of the discrepancy (e.g., 'amount', 'date', 'port', 'description_of_goods')")
    severity: str = Field(..., description="Deterministic severity of the discrepancy: 'critical', 'high', 'medium', 'low', 'informational'")
    explanation: str = Field(..., description="Grounded, plain-language explanation of why this discrepancy occurred based on evidence")
    affected_documents: List[str] = Field(..., description="List of filenames or document identifiers involved in this discrepancy")
    affected_fields: List[str] = Field(..., description="List of specific field names where mismatch or inconsistency was identified")
    evidence: List[EvidenceItem] = Field(default_factory=list, description="Grounding evidence items supporting the explanation")
    relevant_reference: Optional[RegulatoryReference] = Field(default=None, description="Verified UCP 600 or ISBP 821 statutory rule")
    suggested_review_action: str = Field(..., description="Actionable recommendation for human document checker or compliance officer")
    uncertainty_notes: Optional[str] = Field(default=None, description="Explicit statement of any missing, partial, or ambiguous evidence.")
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="AI diagnostic analysis confidence score (0.0 to 1.0) or null if unavailable.")
    is_conclusive: bool = Field(default=False, description="False if evidence is missing, conflicting, or unverified; True only when fully supported")
    confidence_explanation: Optional[Dict[str, Any]] = Field(default=None, description="Explainable breakdown separating model, extraction, verification, and deterministic rule certainty.")


class InvestigationRequest(BaseModel):
    """Request payload for triggering an on-demand investigation."""

    force: bool = Field(default=False, description="Whether to bypass recent cached investigation and execute a new LLM run")


class InvestigationResponse(BaseModel):
    """API response model for a single finding investigation."""

    investigation_id: str
    finding_id: str
    audit_id: str
    organization_id: str
    status: str  # "completed" | "completed_with_warnings" | "inconclusive" | "failed" | "unavailable"
    is_conclusive: bool
    provider: str
    model_name: str
    explanation: str
    suggested_review_action: str
    uncertainty_notes: Optional[str] = None
    confidence_score: Optional[float] = None
    confidence_explanation: Optional[Dict[str, Any]] = None
    structured_result: Optional[DiscrepancyInvestigationResult] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0
    error_message: Optional[str] = None
    created_at: str


class BatchInvestigationResponse(BaseModel):
    """API response model for batch audit investigations."""

    audit_id: str
    total_findings: int
    investigated_count: int
    completed_with_warnings_count: int = 0
    inconclusive_count: int
    failed_count: int
    unavailable_count: int = 0
    total_tokens_consumed: int
    total_latency_ms: int
    results: List[InvestigationResponse]
