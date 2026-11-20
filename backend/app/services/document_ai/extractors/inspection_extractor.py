"""Dedicated Inspection Certificate Extractor."""
import re
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class InspectionExtractor:
    """Extracts inspection agency, inspection dates, quality results, and conformity statements."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Certificate Number
        m = re.search(r"(?:Certificate\s+No\.?|Report\s+No\.?|Inspection\s+No\.?)[:\s]+([A-Z0-9\-\/]{4,30})", full_text, re.IGNORECASE)
        if m:
            cert_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, cert_no)
            results.append(ExtractedFieldResult(
                field="certificate_number",
                raw_value=cert_no,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", cert_no).upper(),
                confidence=0.94,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 2. Inspection Agency
        m = re.search(r"(?:Inspection\s+Company|Inspection\s+Agency|Issued\s+by)[:\s]+([^\n]+)|\b(SGS|Bureau\s+Veritas|Intertek|Cotecna|TUV|CCIC)\b", full_text, re.IGNORECASE)
        if m:
            agency = (m.group(1) or m.group(2)).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, agency[:20])
            results.append(ExtractedFieldResult(
                field="inspection_agency",
                raw_value=agency,
                normalized_value=agency.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or agency,
            ))

        # 3. Inspection Date
        m = re.search(r"(?:Date\s+of\s+Inspection|Inspection\s+Date|Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            insp_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, insp_date)
            results.append(ExtractedFieldResult(
                field="inspection_date",
                raw_value=insp_date,
                normalized_value=insp_date,
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 4. Conformity Statement / Quality Result
        m = re.search(r"(?:Result|Conclusion|Conformity)[:\s]+([^\n]+(?:\n[^\n]+){1,2})", full_text, re.IGNORECASE)
        if m:
            res_text = m.group(1).strip()
            is_passed = bool(re.search(r"\b(satisfactory|passed|conforming|accepted|in\s+order)\b", res_text, re.IGNORECASE))
            page, bbox, snippet = _find_bbox_for_text(pages, res_text[:30])
            results.append(ExtractedFieldResult(
                field="conformity_statement",
                raw_value=res_text[:300],
                normalized_value="PASSED" if is_passed else "REJECTED",
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or res_text[:150],
                is_valid=is_passed,
            ))

        return results
