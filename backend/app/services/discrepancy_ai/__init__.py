"""Pydantic AI Discrepancy Investigation Package for TradeLoom.

Provides structured, evidence-grounded AI analysis of deterministic UCP 600 / ISBP 821
audit findings without modifying deterministic compliance decisions.
"""
from .agent import InvestigationDeps, discrepancy_investigation_agent
from .model_factory import build_pydantic_ai_model
from .runner import (
    investigate_audit_discrepancies_async,
    investigate_finding_async,
    investigate_finding_sync,
    serialize_investigation,
)
from .schemas import (
    BatchInvestigationResponse,
    DiscrepancyInvestigationResult,
    EvidenceItem,
    InvestigationRequest,
    InvestigationResponse,
    RegulatoryReference,
)
from .validator import validate_investigation_result

__all__ = [
    "discrepancy_investigation_agent",
    "InvestigationDeps",
    "DiscrepancyInvestigationResult",
    "EvidenceItem",
    "RegulatoryReference",
    "InvestigationRequest",
    "InvestigationResponse",
    "BatchInvestigationResponse",
    "build_pydantic_ai_model",
    "investigate_finding_async",
    "investigate_finding_sync",
    "investigate_audit_discrepancies_async",
    "serialize_investigation",
    "validate_investigation_result",
]
