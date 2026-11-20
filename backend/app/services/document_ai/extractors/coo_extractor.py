"""Dedicated Certificate of Origin (COO) Extractor."""
import re
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class CertificateOfOriginExtractor:
    """Extracts country of origin, issuing chamber, and certification details."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Certificate Number
        m = re.search(r"(?:Certificate\s+No\.?|Cert\s+No\.?|COO\s+No\.?)[:\s]+([A-Z0-9\-\/]{4,30})", full_text, re.IGNORECASE)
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

        # 2. Country of Origin
        m = re.search(r"(?:Country\s+of\s+Origin|Origin\s+Country)[:\s]+([A-Za-z\s]+?)(?:\n|,|\s{2,})", full_text, re.IGNORECASE)
        if m:
            coo = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, coo[:20])
            results.append(ExtractedFieldResult(
                field="country_of_origin",
                raw_value=coo,
                normalized_value=coo.upper(),
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Country of Origin: {coo}",
            ))

        # 3. Country of Destination
        m = re.search(r"(?:Country\s+of\s+Destination|Destination\s+Country)[:\s]+([A-Za-z\s]+?)(?:\n|,|\s{2,})", full_text, re.IGNORECASE)
        if m:
            cod = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, cod[:20])
            results.append(ExtractedFieldResult(
                field="country_of_destination",
                raw_value=cod,
                normalized_value=cod.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Destination: {cod}",
            ))

        # 4. Exporter
        m = re.search(r"(?:Exporter|Consignor)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            exp = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, exp[:30])
            results.append(ExtractedFieldResult(
                field="exporter",
                raw_value=exp,
                normalized_value=exp.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or exp,
            ))

        # 5. Consignee
        m = re.search(r"(?:Consignee)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            consignee = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, consignee[:30])
            results.append(ExtractedFieldResult(
                field="consignee",
                raw_value=consignee,
                normalized_value=consignee.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or consignee,
            ))

        # 6. Issuing Authority
        m = re.search(r"(?:Issuing\s+Authority|Chamber\s+of\s+Commerce|Issued\s+by)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            auth = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, auth[:30])
            results.append(ExtractedFieldResult(
                field="issuing_authority",
                raw_value=auth,
                normalized_value=auth.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or auth,
            ))

        # 7. Issue Date
        m = re.search(r"(?:Date\s+of\s+Issue|Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            issue_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, issue_date)
            results.append(ExtractedFieldResult(
                field="issue_date",
                raw_value=issue_date,
                normalized_value=issue_date,
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        return results
