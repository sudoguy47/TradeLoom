"""Extract canonical TradeLoom JSON schemas into datasets/tradeloom_sft/dataset_schema.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.mcp.resources.schemas import SCHEMA_REGISTRY  # noqa: E402
from app.services.discrepancy_ai.schemas import DiscrepancyInvestigationResult  # noqa: E402
from app.services.document_ai.evidence import (  # noqa: E402
    EvidenceValidationResult,
    ExtractedFieldResult,
    PersistedExtractedFieldSchema,
)
from app.services.extraction import DOCUMENT_TYPES, DOC_TYPE_LABELS  # noqa: E402
from app.services.rag.corpus import ISBP821_CORPUS, UCP600_CORPUS  # noqa: E402


class GroundedFieldOutput(BaseModel):
    """Canonical output item for Task B (Evidence Grounding), aligned with PersistedExtractedFieldSchema."""

    field_name: str = Field(..., description="Canonical field name from the target document Pydantic schema")
    original_value: Optional[str] = Field(default=None, description="Verbatim extracted value or null if absent/unreadable")
    normalized_value: Optional[str] = Field(default=None, description="Normalized representation per TradeLoom normalization rules")
    evidence_text: Optional[str] = Field(default=None, description="Exact verbatim excerpt from the supplied page text (<=500 chars)")
    page_number: Optional[int] = Field(default=None, ge=1, description="1-indexed page number from supplied input, or null if absent")
    bounding_box: Optional[List[float]] = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="[x0, y0, x1, y1] copied from supplied spatial blocks if available, else null",
    )
    validation_status: Literal["verified", "needs_review", "unverified"] = Field(
        ..., description="Evidence verification status per TradeLoom evidence.py"
    )
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Diagnostic confidence 0.0-1.0 or null")
    uncertainty_reason: Optional[str] = Field(default=None, description="Explicit reason when needs_review or unverified")


class EvidenceGroundingOutput(BaseModel):
    """Canonical Task B assistant JSON payload."""

    document_type: str
    fields: List[GroundedFieldOutput]


class ClassificationOutput(BaseModel):
    """Canonical Task D assistant JSON payload, aligned with Document model fields."""

    document_type: Literal[
        "lc",
        "commercial_invoice",
        "packing_list",
        "bill_of_lading",
        "certificate_of_origin",
        "insurance_certificate",
        "inspection_certificate",
        "other",
    ]
    confidence: float = Field(..., ge=0.0, le=1.0)
    classification_status: Literal["confirmed", "needs_review"] = Field(
        ..., description="'confirmed' if confidence >= 0.75 else 'needs_review' (per routers/documents.py)"
    )
    reasoning: str = Field(..., description="Grounded cues or uncertainty explanation")


class SampleMetadata(BaseModel):
    """Metadata attached to each SFT sample for lineage, validation, and leakage prevention."""

    sample_id: str
    task_type: Literal["extraction", "evidence", "investigation", "classification", "uncertainty"]
    underlying_task: Optional[Literal["extraction", "evidence", "investigation", "classification"]] = None
    document_type: str
    source_type: Literal["digital_pdf_text", "ocr_text", "ocr_spatial_blocks", "structured_audit_context"]
    synthetic_or_real: Literal["synthetic", "real_fixture_derived"]
    verification_status: Literal["verified", "needs_review", "rejected"]
    scenario_id: str
    scenario_family: str
    template_id: str
    split: Literal["train", "validation", "test", "pilot"]
    schema_version: str = "1.0.0"
    generation_seed: int


def build_schema_bundle() -> Dict[str, Any]:
    doc_schemas = {
        doc_type: {
            "title": entry["title"],
            "description": entry["description"],
            "fields": list(entry["model"].model_fields.keys()),
            "json_schema": entry["model"].model_json_schema(),
        }
        for doc_type, entry in SCHEMA_REGISTRY.items()
    }

    return {
        "schema_version": "1.0.0",
        "source_of_truth": "backend/app/services/document_ai/schemas + evidence.py + discrepancy_ai/schemas.py + models.py",
        "supported_document_types": DOCUMENT_TYPES,
        "document_type_labels": DOC_TYPE_LABELS,
        "tasks": {
            "extraction": {
                "description": "Dataset A: Extract structured fields matching the document's canonical Pydantic schema.",
                "document_schemas": doc_schemas,
            },
            "evidence": {
                "description": "Dataset B: Ground extracted values to verbatim evidence_text, 1-indexed page_number, and non-fabricated bounding_box.",
                "output_schema": EvidenceGroundingOutput.model_json_schema(),
                "backend_reference_schemas": {
                    "ExtractedFieldResult": ExtractedFieldResult.model_json_schema(),
                    "PersistedExtractedFieldSchema": PersistedExtractedFieldSchema.model_json_schema(),
                    "EvidenceValidationResult": EvidenceValidationResult.model_json_schema(),
                },
            },
            "investigation": {
                "description": "Dataset C: Explain deterministic Finding using verified cross-document evidence and ICC UCP 600 / ISBP 821 citations.",
                "output_schema": DiscrepancyInvestigationResult.model_json_schema(),
            },
            "classification": {
                "description": "Dataset D: Classify ambiguous/poor-OCR/unknown documents into DOCUMENT_TYPES with calibrated confidence.",
                "output_schema": ClassificationOutput.model_json_schema(),
            },
            "uncertainty": {
                "description": "Dataset E: Abstain or flag uncertainty across extraction, evidence, investigation, and classification contracts.",
                "note": "Each sample validates against the output_schema of its underlying_task.",
            },
        },
        "sample_metadata_schema": SampleMetadata.model_json_schema(),
        "regulatory_corpus_stats": {
            "ucp600_articles": len(UCP600_CORPUS),
            "isbp821_groups": len(ISBP821_CORPUS),
        },
    }


def main() -> None:
    out_path = REPO_ROOT / "datasets" / "tradeloom_sft" / "dataset_schema.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = build_schema_bundle()
    out_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(f"Wrote canonical dataset schema to {out_path}")


if __name__ == "__main__":
    main()
