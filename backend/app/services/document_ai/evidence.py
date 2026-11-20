"""Traceable evidence and provenance structures for extracted fields."""
from typing import Any, Optional

from pydantic import BaseModel


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float

    def to_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]


class EvidenceSpan(BaseModel):
    page: int = 1
    bbox: Optional[list[float]] = None
    raw_text: str = ""
    confidence: float = 1.0
    method: str = "pymupdf_text"  # pymupdf_text | rapidocr_onnx | table_extractor | heuristic


class ExtractedFieldResult(BaseModel):
    field: str
    raw_value: str
    normalized_value: Any = None
    confidence: float = 1.0
    page: int = 1
    evidence_text: str = ""
    bbox: Optional[list[float]] = None
    extraction_method: str = "heuristic"
    is_valid: bool = True
    discrepancy_notes: Optional[str] = None
