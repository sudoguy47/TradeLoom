"""Dedicated Insurance Certificate / Policy Extractor."""
import re
from decimal import Decimal
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class InsuranceExtractor:
    """Extracts insurance policy numbers, insured amounts, currency, effective dates, and clauses."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Policy Number
        m = re.search(r"(?:Policy\s+No\.?|Certificate\s+No\.?|Cover\s+Note\s+No\.?)[:\s]+([A-Z0-9\-\/]{4,30})", full_text, re.IGNORECASE)
        if m:
            pol_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, pol_no)
            results.append(ExtractedFieldResult(
                field="policy_number",
                raw_value=pol_no,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", pol_no).upper(),
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 2. Insurance Company
        m = re.search(r"(?:Insurance\s+Company|Underwriter|Insurer)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            comp = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, comp[:30])
            results.append(ExtractedFieldResult(
                field="insurance_company",
                raw_value=comp,
                normalized_value=comp.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or comp,
            ))

        # 3. Insured Party
        m = re.search(r"(?:Insured\s+Party|Assured|Name\s+of\s+Assured)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            assured = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, assured[:30])
            results.append(ExtractedFieldResult(
                field="insured_party",
                raw_value=assured,
                normalized_value=assured.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or assured,
            ))

        # 4. Insured Amount & Currency
        m = re.search(r"(?:Sum\s+Insured|Insured\s+Amount|Amount\s+Insured)[:\s]+([A-Z]{3})?\s*([0-9\.,]+)", full_text, re.IGNORECASE)
        if m:
            curr = (m.group(1) or "USD").upper()
            amt_str = m.group(2).replace(",", "")
            try:
                amt_dec = Decimal(amt_str)
                page, bbox, snippet = _find_bbox_for_text(pages, m.group(0))
                results.append(ExtractedFieldResult(
                    field="currency",
                    raw_value=curr,
                    normalized_value=curr,
                    confidence=0.95,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
                results.append(ExtractedFieldResult(
                    field="insured_amount",
                    raw_value=str(amt_dec),
                    normalized_value=float(amt_dec),
                    confidence=0.96,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
            except Exception:
                pass

        # 5. Effective Date
        m = re.search(r"(?:Effective\s+Date|Date\s+of\s+Issue|Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            eff_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, eff_date)
            results.append(ExtractedFieldResult(
                field="effective_date",
                raw_value=eff_date,
                normalized_value=eff_date,
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 6. Institute Cargo Clauses
        m = re.search(r"(?:Institute\s+Cargo\s+Clauses\s*(?:\([A-C]\)|[A-C])|All\s+Risks|ICC\s*(?:\([A-C]\)|[A-C]))", full_text, re.IGNORECASE)
        if m:
            clause = m.group(0).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, clause)
            results.append(ExtractedFieldResult(
                field="coverage_type",
                raw_value=clause,
                normalized_value=clause.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=f"Clause: {clause}",
            ))

        # 7. Claims Payable Location
        m = re.search(r"(?:Claims\s+Payable\s+at|Claims\s+Payable)[:\s]+([^\n,]+)", full_text, re.IGNORECASE)
        if m:
            loc = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, loc[:20])
            results.append(ExtractedFieldResult(
                field="claims_payable_location",
                raw_value=loc,
                normalized_value=loc.upper(),
                confidence=0.88,
                page=page,
                bbox=bbox,
                evidence_text=snippet or loc,
            ))

        return results
