"""Dedicated Certificate of Origin Extractor."""
import re
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .common import (
    DATE_VALUE_PATTERN,
    build_field,
    clean_ref,
    extract_labeled_line,
    extract_multiline_section,
    parse_date_value,
)

_COO_STOPS = [
    "Quantity",
    "Gross Weight",
    "Net Weight",
    "Marks",
    "L/C",
    "LC No",
    "Invoice",
    "Certified By",
    "Issuing Authority",
    "Country of Origin",
    "Date of Issue",
]


class CertificateOfOriginExtractor:
    """Extracts structured Certificate of Origin fields with accurate authority and evidence grounding."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Certificate Number
        matched = extract_labeled_line(
            full_text,
            [r"Certificate\s+of\s+Origin\s+No\.?", r"COO\s+No\.?", r"Certificate\s+No\.?", r"Cert\.?\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            cert_no, anchor = matched
            results.append(build_field(
                pages, "certificate_number", cert_no,
                anchor_text=anchor,
                normalized_value=clean_ref(cert_no),
                confidence=0.94,
            ))

        # 2. Issue Date
        matched = extract_labeled_line(
            full_text,
            [r"Date\s+of\s+Issue", r"Issue\s+Date", r"Dated", r"Date"],
            value_regex=rf"({DATE_VALUE_PATTERN})",
        )
        if matched:
            dt, anchor = matched
            results.append(build_field(
                pages, "issue_date", dt,
                anchor_text=anchor,
                normalized_value=parse_date_value(dt),
                confidence=0.92,
            ))

        # 3. Country of Origin
        matched = extract_labeled_line(
            full_text,
            [r"Country\s+of\s+Origin", r"Origin\s+Country", r"Origin"],
        )
        if matched:
            origin, anchor = matched
            results.append(build_field(
                pages, "country_of_origin", origin,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", origin).upper(),
                confidence=0.94,
            ))

        # 4. Exporter & Consignee
        matched_exp = extract_labeled_line(full_text, [r"Exporter", r"Consignor", r"Shipper"])
        if matched_exp:
            exp, anchor = matched_exp
            results.append(build_field(
                pages, "exporter", exp,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", exp).upper(),
                confidence=0.90,
            ))

        matched_con = extract_labeled_line(full_text, [r"Consignee", r"Buyer", r"Importer"])
        if matched_con:
            con, anchor = matched_con
            results.append(build_field(
                pages, "consignee", con,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", con).upper(),
                confidence=0.90,
            ))

        # 5. Issuing Authority (line-anchored, handles multi-line 'Certified By:\nDHAKA CHAMBER OF COMMERCE & INDUSTRY')
        matched_auth = extract_multiline_section(
            full_text,
            [r"Issuing\s+Authority", r"Certifying\s+Authority", r"Certified\s+By", r"Issued\s+By"],
            stop_labels=_COO_STOPS,
            max_lines=2,
        )
        if matched_auth:
            auth_raw, auth_anchor = matched_auth
            first_line = auth_raw.splitlines()[0].strip()
            results.append(build_field(
                pages, "issuing_authority", first_line,
                anchor_text=auth_anchor,
                normalized_value=re.sub(r"\s+", " ", first_line).upper(),
                confidence=0.93,
            ))
        else:
            m_chamber = re.search(
                r"(?im)^[ \t]*([^\n]*?(?:Chamber\s+of\s+Commerce|Export\s+Promotion\s+Bureau|Trade\s+Promotion|Ministry\s+of\s+[A-Za-z ]+)[^\n]*)$",
                full_text,
            )
            if m_chamber:
                auth_raw = m_chamber.group(1).strip()
                results.append(build_field(
                    pages, "issuing_authority", auth_raw,
                    anchor_text=m_chamber.group(0).strip(),
                    normalized_value=re.sub(r"\s+", " ", auth_raw).upper(),
                    confidence=0.88,
                ))

        # 6. Goods Description
        sec_goods = extract_multiline_section(
            full_text,
            [r"Description\s+of\s+Goods", r"Goods\s+Description", r"Particulars\s+of\s+Goods"],
            stop_labels=_COO_STOPS,
            max_lines=5,
        )
        if sec_goods:
            goods, anchor = sec_goods
            goods_clean = goods[:500]
            results.append(build_field(
                pages, "goods_description", goods_clean,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", goods_clean).strip().upper(),
                confidence=0.90,
            ))

        # 7. Cross-references & optional shipment quantities
        for field_name, labels, norm_as_ref in [
            ("lc_reference", [r"LC\s+Reference", r"L/?C\s+No\.?", r"Letter\s+of\s+Credit\s+No\.?"], True),
            ("invoice_reference", [r"Invoice\s+No\.?", r"Invoice\s+Reference"], True),
            ("quantity", [r"Total\s+Quantity", r"Quantity", r"Qty\.?"], False),
            ("gross_weight", [r"Total\s+Gross\s+Weight", r"Gross\s+Weight"], False),
            ("marks_and_numbers", [r"Marks\s*(?:&|and)\s*Numbers", r"Shipping\s+Marks", r"Marks"], False),
        ]:
            m_opt = extract_labeled_line(
                full_text,
                labels,
                value_regex=r"([A-Z0-9\-\/]{3,35})" if norm_as_ref else r"([^\n]+)",
            )
            if m_opt:
                val, anchor = m_opt
                results.append(build_field(
                    pages, field_name, val,
                    anchor_text=anchor,
                    normalized_value=clean_ref(val) if norm_as_ref else val.upper(),
                    confidence=0.90,
                ))

        return results
