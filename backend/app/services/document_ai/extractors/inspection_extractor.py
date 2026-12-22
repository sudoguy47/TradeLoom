"""Dedicated Pre-Shipment Inspection / Quality Certificate Extractor."""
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

_INSPECTION_STOPS = [
    "Quantity",
    "Quantity Inspected",
    "Inspection Result",
    "Result",
    "Conclusion",
    "Conformity",
    "Findings",
    "Remarks",
    "Inspector",
    "Authorized Signatory",
    "Signature",
    "L/C",
    "LC No",
    "Invoice",
]

_KNOWN_AGENCIES_RE = re.compile(
    r"(?:^|[ \t—–])((?:SGS|Intertek|Bureau\s+Veritas|TUV(?:\s+SUD|\s+Rheinland)?|Cotecna|Caleb\s+Brett|Alfred\s+H\.?\s+Knight)"
    r"(?![\-/A-Z0-9])(?:[ \t]+[A-Za-z0-9&\.\-]+){0,4}?\s+(?:LTD\.?|LIMITED|INC\.?|PLC|CORP\.?|GMBH|PVT\.?\s+LTD\.?|CO\.?)|"
    r"(?:^|[ \t—–])(?:SGS|Intertek|Bureau\s+Veritas|TUV(?:\s+SUD|\s+Rheinland)?|Cotecna|Caleb\s+Brett|Alfred\s+H\.?\s+Knight)"
    r"(?![\-/A-Z0-9])(?:[ \t]+[A-Za-z0-9&\-]+){0,3})",
    re.IGNORECASE,
)


class InspectionExtractor:
    """Extracts structured Inspection Certificate fields without false truncation or bleed."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Certificate / Report Number
        matched = extract_labeled_line(
            full_text,
            [r"Inspection\s+Certificate\s+No\.?", r"Certificate\s+of\s+Inspection\s+No\.?", r"Certificate\s+No\.?", r"Report\s+No\.?", r"Cert\.?\s+No\.?"],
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

        # 2. Inspection Date (supports Inspection Date, Date of Inspection, Date of Issue)
        matched = extract_labeled_line(
            full_text,
            [r"Inspection\s+Date", r"Date\s+of\s+Inspection", r"Date\s+of\s+Issue", r"Issue\s+Date", r"Dated", r"Date"],
            value_regex=rf"({DATE_VALUE_PATTERN})",
        )
        if matched:
            dt, anchor = matched
            results.append(build_field(
                pages, "inspection_date", dt,
                anchor_text=anchor,
                normalized_value=parse_date_value(dt),
                confidence=0.92,
            ))

        # 3. LC Reference & Invoice Reference
        matched_lc = extract_labeled_line(
            full_text,
            [r"LC\s+Reference", r"L/?C\s+No\.?", r"Letter\s+of\s+Credit\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{4,35})",
        )
        if matched_lc:
            lc_ref, anchor = matched_lc
            results.append(build_field(
                pages, "lc_reference", lc_ref,
                anchor_text=anchor,
                normalized_value=clean_ref(lc_ref),
                confidence=0.91,
            ))

        matched_loc = extract_labeled_line(full_text, [r"Place\s+of\s+Inspection", r"Inspection\s+Location", r"Location"])
        if matched_loc:
            loc, anchor = matched_loc
            results.append(build_field(
                pages, "inspection_location", loc,
                anchor_text=anchor,
                normalized_value=loc.upper(),
                confidence=0.90,
            ))

        # 4. Inspection Agency & Inspector Name (avoid truncating 'SGS' inside cert IDs like 'SGS-INS-2604177')
        agency_val = ""
        agency_anchor = ""
        matched_ag = extract_labeled_line(
            full_text,
            [r"Inspection\s+Agency", r"Inspection\s+Company", r"Surveyor\s+Agency", r"Issued\s+By"],
        )
        if matched_ag:
            agency_val, agency_anchor = matched_ag

        matched_insp = extract_labeled_line(full_text, [r"Inspector", r"Lead\s+Inspector", r"Surveyor"])
        if matched_insp:
            insp_raw, insp_anchor = matched_insp
            parts = re.split(r"\s*[—–]\s*", insp_raw, maxsplit=1)
            insp_name = parts[0].strip()
            if len(parts) > 1 and not agency_val:
                agency_val = parts[1].strip()
                agency_anchor = insp_anchor
            elif not agency_val:
                m_inline_ag = _KNOWN_AGENCIES_RE.search(insp_raw)
                if m_inline_ag:
                    cand_ag = (m_inline_ag.group(1) or m_inline_ag.group(0)).strip(" —–,-")
                    if cand_ag:
                        agency_val = cand_ag
                        agency_anchor = insp_anchor
                        remainder = insp_raw.replace(cand_ag, "", 1).strip(" —–,-")
                        if remainder:
                            insp_name = remainder
            if insp_name:
                results.append(build_field(
                    pages, "inspector_name", insp_name,
                    anchor_text=insp_anchor,
                    normalized_value=re.sub(r"\s+", " ", insp_name).upper(),
                    confidence=0.90,
                ))

        if not agency_val:
            for line in full_text.splitlines():
                s = line.strip()
                if not s or "certificate no" in s.lower():
                    continue
                m_ag = _KNOWN_AGENCIES_RE.search(s)
                if m_ag:
                    agency_val = (m_ag.group(1) or m_ag.group(0)).strip(" —–,-")
                    agency_anchor = s
                    break

        if agency_val:
            results.append(build_field(
                pages, "inspection_agency", agency_val,
                anchor_text=agency_anchor,
                normalized_value=re.sub(r"\s+", " ", agency_val).upper(),
                confidence=0.92,
            ))

        # 5. Goods Inspected & Quantity Inspected
        sec_goods = extract_multiline_section(
            full_text,
            [r"Goods\s+Inspected", r"Description\s+of\s+Goods", r"Goods\s+Description", r"Cargo\s+Inspected", r"Commodity"],
            stop_labels=_INSPECTION_STOPS,
            max_lines=5,
        )
        if sec_goods:
            goods, anchor = sec_goods
            goods_clean = goods[:500]
            results.append(build_field(
                pages, "goods_inspected", goods_clean,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", goods_clean).strip().upper(),
                confidence=0.90,
            ))

        matched_qty = extract_labeled_line(
            full_text,
            [r"Quantity\s+Inspected", r"Total\s+Quantity", r"Quantity"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z]{2,10})?)",
        )
        if matched_qty:
            qty_raw, anchor = matched_qty
            results.append(build_field(
                pages, "quantity_inspected", qty_raw,
                anchor_text=anchor,
                normalized_value=qty_raw.upper(),
                confidence=0.91,
            ))

        # 6. Conformity Statement (bounded, stops before Inspector / Signature)
        sec_conf = extract_multiline_section(
            full_text,
            [r"Inspection\s+Result", r"Conformity\s+Statement", r"Result", r"Conclusion", r"Conformity", r"Findings", r"Remarks"],
            stop_labels=_INSPECTION_STOPS,
            max_lines=3,
        )
        stmt = ""
        stmt_anchor = ""
        if sec_conf:
            stmt, stmt_anchor = sec_conf
        else:
            m_fb = re.search(
                r"(?im)^[ \t]*((?:SATISFACTORY|PASSED|GOODS\s+CONFORM|FAILED|REJECTED)[^\n]{0,120})$",
                full_text,
            )
            if m_fb:
                stmt = m_fb.group(1).strip()
                stmt_anchor = stmt

        if stmt:
            stmt_clean = re.sub(r"\s+", " ", stmt).strip()
            low = stmt_clean.lower()
            if any(w in low for w in ("fail", "failed", "reject", "rejected", "unsatisfactory", "non-conform", "discrepancy")):
                norm_status = "REJECTED"
                valid_flag = False
            elif any(w in low for w in ("pass", "passed", "satisfactory", "conform", "approved", "accepted", "comply", "complies")):
                norm_status = "PASSED"
                valid_flag = True
            else:
                norm_status = stmt_clean.upper()
                valid_flag = True
            results.append(build_field(
                pages, "conformity_statement", stmt_clean,
                anchor_text=stmt_anchor,
                normalized_value=norm_status,
                confidence=0.92,
                is_valid=valid_flag,
            ))

        return results
