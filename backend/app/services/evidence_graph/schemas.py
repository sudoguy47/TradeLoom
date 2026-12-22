"""Typed contracts for Track P1-D Evidence Traceability Graph."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

GraphNodeType = Literal[
    "Audit",
    "Document",
    "DocumentVersion",
    "ExtractedField",
    "ComparisonResult",
    "Finding",
    "ComplianceRule",
    "RegulatoryReference",
    "AIInvestigation",
    "VerifierResult",
    "ReviewerDecision",
    "CorrectionDraft",
]

GraphEdgeType = Literal[
    "CONTAINS_DOCUMENT",
    "EXTRACTED_FROM",
    "COMPARED_WITH",
    "TRIGGERED_BY_RULE",
    "SUPPORTED_BY",
    "CONTRADICTED_BY",
    "REFERENCES_REGULATION",
    "INVESTIGATED_BY",
    "VERIFIED_BY",
    "REVIEWED_BY",
    "CORRECTED_BY",
]


class EvidenceNode(BaseModel):
    id: str
    node_type: GraphNodeType
    label: str
    subtitle: str = ""
    status: str = ""
    resolvable: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class EvidenceEdge(BaseModel):
    id: str
    edge_type: GraphEdgeType
    source: str
    target: str
    label: str = ""
    evidence_status: str = "verified"  # verified | contradicted
    metadata: Dict[str, Any] = Field(default_factory=dict)


class UnresolvedEvidenceRef(BaseModel):
    source_entity: str  # finding | investigation | comparison | verifier
    source_id: str
    finding_id: Optional[str] = None
    document_id: str = ""
    filename: str = ""
    field_name: str = ""
    page_number: Optional[int] = None
    reason: str


class EvidenceTraceabilityGraph(BaseModel):
    audit_id: str
    organization_id: str
    finding_filter: Optional[str] = None
    integrity_verified: bool
    integrity_status: str  # verified | gaps_detected
    total_findings: int
    returned_findings: int
    limit: int
    offset: int
    nodes: List[EvidenceNode] = Field(default_factory=list)
    edges: List[EvidenceEdge] = Field(default_factory=list)
    unresolved_references: List[UnresolvedEvidenceRef] = Field(default_factory=list)
    node_counts: Dict[str, int] = Field(default_factory=dict)
    edge_counts: Dict[str, int] = Field(default_factory=dict)
