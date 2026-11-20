"""Verification Context, Outcome types, and Evidence references."""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from sqlalchemy import select

from ...models import Document, ExtractedField
from ..normalization import parse_amount, parse_quantity

RESULT_PASS = "pass"
RESULT_DISCREPANCY = "potential_discrepancy"
RESULT_REVIEW = "review_required"
RESULT_NA = "not_applicable"
RESULT_INSUFFICIENT = "insufficient_evidence"


@dataclass
class EvidenceRef:
    document_id: str
    filename: str
    page: int
    evidence_text: str
    field: str

    def as_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "filename": self.filename,
            "page": self.page,
            "evidence_text": self.evidence_text,
            "field": self.field,
        }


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
    confidence: float
    page: int
    evidence_text: str
    verification_status: str
    document_id: str
    filename: str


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
        doc_ids = [d.id for d in docs]
        if not doc_ids:
            return
        rows = self.db.execute(select(ExtractedField).where(ExtractedField.document_id.in_(doc_ids))).scalars().all()
        for row in rows:
            doc = next((d for d in docs if d.id == row.document_id), None)
            if not doc:
                continue
            self.fields.setdefault(doc.document_type, {})[row.field] = FieldMeta(
                raw=row.raw_value,
                normalized=row.normalized_value,
                confidence=row.confidence,
                page=row.page or 1,
                evidence_text=row.evidence_text or "",
                verification_status=row.verification_status,
                document_id=doc.id,
                filename=doc.original_filename,
            )

    def get(self, doc_type: str, field: str) -> Optional[FieldMeta]:
        return self.fields.get(doc_type, {}).get(field)

    def num(self, doc_type: str, field: str) -> Optional[Decimal]:
        f = self.get(doc_type, field)
        if not f:
            return None
        return parse_amount(f.normalized or f.raw)

    def qty(self, doc_type: str, field: str) -> tuple[Optional[Decimal], str]:
        f = self.get(doc_type, field)
        if not f:
            return None, ""
        return parse_quantity(f.normalized or f.raw)

    def ev(self, doc_type: str, field: str) -> list[EvidenceRef]:
        f = self.get(doc_type, field)
        if not f:
            return []
        return [EvidenceRef(f.document_id, f.filename, f.page, f.evidence_text, field)]
