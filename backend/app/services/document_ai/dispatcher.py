"""Unified Document AI extraction dispatcher with Pydantic validation & provenance tracking."""
from typing import List

from .evidence import ExtractedFieldResult
from .extractors import (
    BillOfLadingExtractor,
    CertificateOfOriginExtractor,
    InspectionExtractor,
    InsuranceExtractor,
    InvoiceExtractor,
    LCExtractor,
    PackingListExtractor,
)
from .pdf_reader import PageData


class DocumentExtractionDispatcher:
    """Dispatches document extraction to dedicated typed extractors."""

    EXTRACTOR_MAP = {
        "lc": LCExtractor,
        "commercial_invoice": InvoiceExtractor,
        "packing_list": PackingListExtractor,
        "bill_of_lading": BillOfLadingExtractor,
        "certificate_of_origin": CertificateOfOriginExtractor,
        "insurance_certificate": InsuranceExtractor,
        "inspection_certificate": InspectionExtractor,
    }

    @classmethod
    def extract_fields(cls, document_type: str, pages: List[PageData]) -> List[ExtractedFieldResult]:
        extractor_cls = cls.EXTRACTOR_MAP.get(document_type)
        if extractor_cls:
            return extractor_cls.extract(pages)

        # Fallback generic extractor for unclassified documents
        results: List[ExtractedFieldResult] = []
        full_text = "\n".join(p.text for p in pages)
        import re
        m = re.search(r"\b([0-9]{4}-[0-9]{2}-[0-9]{2})\b", full_text)
        if m:
            results.append(ExtractedFieldResult(
                field="generic_date",
                raw_value=m.group(1),
                normalized_value=m.group(1),
                confidence=0.70,
                page=1,
                evidence_text=m.group(0),
            ))
        return results
