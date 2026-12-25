"""Verification Context, Outcome types, and Evidence references."""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from sqlalchemy import select

from ...models import Document, ExtractedField
from ..normalization import parse_amount, parse_quantity

RESULT_PASS = "pass"  # nosec B105
RESULT_DISCREPANCY = "potential_discrepancy"
RESULT_REVIEW = "review_required"
RESULT_NA = "not_applicable"
RESULT_INSUFFICIENT = "insufficient_evidence"


@dataclass
class EvidenceRef:
    document_id: str
    filename: str
    page: Optional[int]
    evidence_text: str
    field: str
    bounding_box: Optional[list[float]] = None

    def as_dict(self) -> dict:
        out = {
            "document_id": self.document_id,
            "filename": self.filename,
            "page": self.page,
            "evidence_text": self.evidence_text,
            "field": self.field,
        }
        if self.bounding_box is not None:
            out["bounding_box"] = self.bounding_box
        return out


@dataclass
class CheckOutcome:
    result: str
    expected: str = ""
    actual: str = ""
    difference: str = ""
    suggested_action: str = ""
    severity: Optional[str] = None
    evidence: list[EvidenceRef] = field(default_factory=list)


@dataclass
class FieldMeta:
    raw: str
    normalized: str
    confidence: Optional[float]
    page: Optional[int]
    evidence_text: str
    verification_status: str
    document_id: str
    filename: str
    bounding_box: Optional[list[float]] = None
    extraction_method: Optional[str] = None
    is_valid: Optional[bool] = None
    validation_status: Optional[str] = None
    disagreement_notes: Optional[str] = None


class ComparisonContext:
    def __init__(self, db, audit_id: str):
        self.db = db
        self.audit_id = audit_id
        self.docs = {}
        self.fields: dict[str, dict[str, FieldMeta]] = {}
        self._load()

    def _load(self):
        docs = self.db.execute(select(Document).where(Document.audit_id == self.audit_id)).scalars().all()
        by_type: dict[str, Document] = {}
        for d in docs:
            if d.document_type not in by_type or d.version >= by_type[d.document_type].version:
                by_type[d.document_type] = d
        self.docs = by_type
        active_by_id = {d.id: d for d in by_type.values()}
        if not active_by_id:
            return
        rows = self.db.execute(select(ExtractedField).where(ExtractedField.document_id.in_(list(active_by_id.keys())))).scalars().all()
        for row in rows:
            doc = active_by_id.get(row.document_id)
            if not doc:
                continue
            self.fields.setdefault(doc.document_type, {})[row.field] = FieldMeta(
                raw=row.raw_value,
                normalized=row.normalized_value,
                confidence=row.confidence,
                page=row.page,
                evidence_text=row.evidence_text or "",
                verification_status=row.verification_status,
                document_id=doc.id,
                filename=doc.original_filename,
                bounding_box=row.bounding_box,
                extraction_method=row.extraction_method,
                is_valid=row.is_valid,
                validation_status=row.validation_status,
                disagreement_notes=row.disagreement_notes,
            )

    def get(self, doc_type: str, field: str) -> Optional[FieldMeta]:
        return self.fields.get(doc_type, {}).get(field)

    def ev(self, doc_type: str, field: str) -> list[EvidenceRef]:
        f = self.get(doc_type, field)
        if not f:
            return []
        return [EvidenceRef(f.document_id, f.filename, f.page, f.evidence_text, field, bounding_box=f.bounding_box)]

    def num(self, doc_type: str, field: str) -> Optional[Decimal]:
        f = self.get(doc_type, field)
        if not f:
            return None
        val = parse_amount(f.normalized or f.raw)
        if val is None and f.normalized and f.raw != f.normalized:
            val = parse_amount(f.raw)
        return val

    def qty(self, doc_type: str, field: str) -> tuple[Optional[Decimal], str]:
        f = self.get(doc_type, field)
        if not f:
            return None, ""
        qty_val, unit = parse_quantity(f.normalized or f.raw)
        if qty_val is None and f.raw:
            qty_val, unit = parse_quantity(f.raw)
        elif not unit and f.raw:
            _, unit = parse_quantity(f.raw)
        return qty_val, unit
