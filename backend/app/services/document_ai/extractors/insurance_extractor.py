"""Dedicated Marine / Cargo Insurance Certificate & Policy Extractor."""
import re
from decimal import Decimal
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .common import (
    DATE_VALUE_PATTERN,
    build_field,
    clean_ref,
    extract_labeled_line,
    parse_currency_and_amount,
    parse_date_value,
)


class InsuranceExtractor:
    """Extracts structured Insurance Certificate/Policy fields without fabricating defaults."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Policy / Certificate Number
        matched = extract_labeled_line(
            full_text,
            [
                r"Insurance\s+(?:Policy|Certificate)\s+No\.?",
                r"Policy\s*/\s*Certificate\s+No\.?",
                r"Policy\s+No\.?",
                r"Policy\s+Number",
                r"Certificate\s+No\.?",
            ],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            pol_no, anchor = matched
            results.append(build_field(
                pages, "policy_number", pol_no,
                anchor_text=anchor,
                normalized_value=clean_ref(pol_no),
                confidence=0.94,
            ))

        # 2. Issue Date, Effective Date, Expiry Date
        for field_name, labels in [
            ("issue_date", [r"Date\s+of\s+Issue", r"Issue\s+Date", r"Policy\s+Date", r"Dated", r"Date"]),
            ("effective_date", [r"Effective\s+Date", r"Date\s+of\s+Attachment", r"Cover\s+From"]),
            ("expiry_date", [r"Expiry\s+Date", r"Valid\s+Until", r"Cover\s+To"]),
        ]:
            m_dt = extract_labeled_line(full_text, labels, value_regex=rf"({DATE_VALUE_PATTERN})")
            if m_dt:
                dt, anchor = m_dt
                results.append(build_field(
                    pages, field_name, dt,
                    anchor_text=anchor,
                    normalized_value=parse_date_value(dt),
                    confidence=0.91,
                ))

        # 3. Insurance Company / Underwriter, Insured Party & Beneficiary / Loss Payee
        matched_co = extract_labeled_line(
            full_text,
            [r"Insurance\s+Company", r"Underwriter", r"Insurer", r"Issued\s+By"],
        )
        if matched_co:
            co_val, anchor = matched_co
            results.append(build_field(
                pages, "insurance_company", co_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", co_val).upper(),
                confidence=0.91,
            ))

        matched_ins = extract_labeled_line(
            full_text,
            [r"Insured\s+Party", r"Assured", r"Insured", r"In\s+Favor\s+Of"],
        )
        if matched_ins:
            ins_val, anchor = matched_ins
            results.append(build_field(
                pages, "insured_party", ins_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", ins_val).upper(),
                confidence=0.90,
            ))

        matched_ben = extract_labeled_line(
            full_text,
            [r"Beneficiary", r"Claims\s+Payable\s+To", r"Loss\s+Payee"],
        )
        if matched_ben:
            ben_val, anchor = matched_ben
            results.append(build_field(
                pages, "beneficiary", ben_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", ben_val).upper(),
                confidence=0.90,
            ))

        # 4. LC Reference
        matched_lc = extract_labeled_line(
            full_text,
            [r"LC\s+Reference", r"L/?C\s+No\.?", r"Letter\s+of\s+Credit\s+No\.?", r"Doc(?:umentary)?\s+Credit\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{4,35})",
        )
        if matched_lc:
            lc_ref, anchor = matched_lc
            results.append(build_field(
                pages, "lc_reference", lc_ref,
                anchor_text=anchor,
                normalized_value=clean_ref(lc_ref),
                confidence=0.92,
            ))

        # 5. Sum Insured / Insured Amount & Explicit Currency (never invent currency)
        matched_amt = extract_labeled_line(
            full_text,
            [r"Insured\s+Amount", r"Sum\s+Insured", r"Amount\s+Insured", r"Total\s+Insured\s+Value", r"Coverage\s+Amount"],
        )
        if matched_amt:
            val, anchor = matched_amt
            curr, amt_dec = parse_currency_and_amount(val)
            if curr:
                results.append(build_field(
                    pages, "currency", curr,
                    anchor_text=anchor,
                    normalized_value=curr,
                    confidence=0.95,
                ))
            if amt_dec is not None:
                results.append(build_field(
                    pages, "insured_amount", str(amt_dec),
                    anchor_text=anchor,
                    normalized_value=str(amt_dec),
                    confidence=0.95,
                ))

        # 6. Coverage Percentage (e.g., 110% of CIF Value)
        m_pct = re.search(
            r"\b(\d{2,3}(?:\.\d+)?)\s*%(?:\s*of\s+(?:CIF|CIP|FOB|Invoice)\s+(?:Value|Amount)?)?",
            full_text,
            re.IGNORECASE,
        )
        if m_pct:
            pct_str = m_pct.group(1)
            results.append(build_field(
                pages, "coverage_percentage", f"{pct_str}%",
                anchor_text=m_pct.group(0).strip(),
                normalized_value=str(Decimal(pct_str)),
                confidence=0.90,
            ))

        # 7. Coverage Type / Institute Cargo Clauses
        matched_icc = extract_labeled_line(
            full_text,
            [r"Coverage\s+Type", r"Conditions", r"Risks\s+Covered", r"Coverage\s+Conditions", r"Clauses"],
        )
        m_icc_inline = re.search(
            r"\b(Institute\s+Cargo\s+Clauses(?:\s*\([A-C]\)|\s+[A-C])(?:[^\n]*))",
            full_text,
            re.IGNORECASE,
        )
        if m_icc_inline:
            icc = m_icc_inline.group(1).strip()
            results.append(build_field(
                pages, "coverage_type", icc,
                anchor_text=icc,
                normalized_value=re.sub(r"\s+", " ", icc).upper(),
                confidence=0.93,
            ))
        elif matched_icc:
            icc, anchor = matched_icc
            results.append(build_field(
                pages, "coverage_type", icc,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", icc).upper(),
                confidence=0.88,
            ))

        # 8. Claims Payable Location & Shipment / Conveyance Details
        matched_cp = extract_labeled_line(
            full_text,
            [r"Claims\s+Payable\s+at", r"Claims\s+Payable\s+in", r"Claims\s+Payable"],
        )
        if matched_cp:
            cp, anchor = matched_cp
            results.append(build_field(
                pages, "claims_payable_location", cp,
                anchor_text=anchor,
                normalized_value=cp.upper(),
                confidence=0.89,
            ))

        matched_ship = extract_labeled_line(
            full_text,
            [r"Vessel\s*/\s*Voyage", r"Shipment\s+Details", r"Conveyance", r"Per\s+Vessel"],
        )
        if matched_ship:
            ship, anchor = matched_ship
            results.append(build_field(
                pages, "shipment_details", ship,
                anchor_text=anchor,
                normalized_value=ship,
                confidence=0.88,
            ))

        return results
