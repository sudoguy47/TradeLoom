"""Dedicated Letter of Credit Extractor supporting SWIFT MT700 tags and bank narrative layouts."""
import re
from decimal import Decimal
from typing import List, Optional

from ..evidence import ExtractedFieldResult, locate_evidence
from ..pdf_reader import PageData
from .common import (
    DATE_VALUE_PATTERN,
    build_field,
    clean_ref,
    extract_labeled_line,
    extract_multiline_section,
    parse_currency_and_amount,
    parse_date_value,
)


def _find_bbox_for_text(
    pages: List[PageData],
    needle: str,
    anchor_text: Optional[str] = None,
) -> tuple[Optional[int], Optional[list[float]], str]:
    """Find source page, bounding box and verbatim snippet for a matched text string."""
    return locate_evidence(pages, needle, anchor_text=anchor_text)


_LC_SECTION_STOPS = [
    "Documents Required",
    "Required Documents",
    "Additional Conditions",
    "Special Conditions",
    "Period for Presentation",
    "Confirmation",
    "Incoterm",
    "Incoterms",
    "Tolerance",
    "Quantity",
    "Port of Loading",
    "Port of Discharge",
    "Latest Shipment",
    "Latest Date",
    "Expiry Date",
    "Partial Shipment",
    "Transshipment",
    "Transhipment",
    "Issuing Bank",
    "Advising Bank",
]


class LCExtractor:
    """Extracts structured fields from Letter of Credit documents."""

    SWIFT_TAG_PATTERN = re.compile(r"^:([0-9]{2}[A-Z]?):", re.MULTILINE)

    @classmethod
    def parse_swift_mt700(cls, full_text: str) -> dict[str, str]:
        """Parse structured SWIFT MT700 tags (:20:, :31C:, etc.) into dictionary."""
        tags: dict[str, str] = {}
        lines = full_text.splitlines()
        current_tag: Optional[str] = None
        current_content: list[str] = []

        for line in lines:
            tag_match = re.match(r"^:([0-9]{2}[A-Z]?):(.*)$", line.strip())
            if tag_match:
                if current_tag:
                    tags[current_tag] = "\n".join(current_content).strip()
                current_tag = tag_match.group(1)
                current_content = [tag_match.group(2).strip()]
            elif current_tag:
                current_content.append(line.strip())

        if current_tag:
            tags[current_tag] = "\n".join(current_content).strip()

        return tags

    @classmethod
    def _extract_core_and_dates(
        cls, pages: List[PageData], full_text: str, swift_tags: dict[str, str], is_swift: bool, method: str
    ) -> List[ExtractedFieldResult]:
        results: List[ExtractedFieldResult] = []

        # 1. LC Number (:20: or narrative)
        if is_swift and swift_tags.get("20", "").strip():
            lc_no = swift_tags["20"].strip()
            results.append(build_field(
                pages, "lc_number", lc_no, anchor_text=f":20:{lc_no}",
                normalized_value=clean_ref(lc_no), confidence=0.98, extraction_method="swift_mt700",
            ))
        else:
            matched = extract_labeled_line(
                full_text,
                [r"Doc(?:umentary)?\s+Credit\s+No\.?", r"L/?C\s+No\.?", r"LC\s+Number", r"Credit\s+Number"],
                value_regex=r"([A-Z0-9\-\/]{4,35})",
            )
            if matched:
                lc_no, anchor = matched
                results.append(build_field(
                    pages, "lc_number", lc_no, anchor_text=anchor,
                    normalized_value=clean_ref(lc_no), confidence=0.92, extraction_method=method,
                ))

        # 2. Issue Date (:31C: or narrative)
        if is_swift and swift_tags.get("31C", "").strip():
            raw_issue = swift_tags["31C"].strip()
            results.append(build_field(
                pages, "issue_date", raw_issue, anchor_text=f":31C:{raw_issue}",
                normalized_value=parse_date_value(raw_issue), confidence=0.96, extraction_method="swift_mt700",
            ))
        else:
            matched = extract_labeled_line(full_text, [r"Date\s+of\s+Issue", r"Issue\s+Date"], value_regex=rf"({DATE_VALUE_PATTERN})")
            if matched:
                raw_issue, anchor = matched
                results.append(build_field(
                    pages, "issue_date", raw_issue, anchor_text=anchor,
                    normalized_value=parse_date_value(raw_issue), confidence=0.93, extraction_method=method,
                ))

        # 3. Expiry Date & Place (:31D: or narrative)
        if is_swift and swift_tags.get("31D", "").strip():
            exp_full = swift_tags["31D"].strip()
            m_swift_exp = re.match(r"^([0-9]{6})(?:[ \t]+(.+))?$", exp_full)
            exp_date_raw = m_swift_exp.group(1) if m_swift_exp else exp_full
            exp_place = m_swift_exp.group(2).strip() if (m_swift_exp and m_swift_exp.group(2)) else ""
            results.append(build_field(
                pages, "expiry_date", exp_date_raw, anchor_text=f":31D:{exp_full}",
                normalized_value=parse_date_value(exp_date_raw), confidence=0.96, extraction_method="swift_mt700",
            ))
            if exp_place:
                results.append(build_field(
                    pages, "expiry_place", exp_place, anchor_text=f":31D:{exp_full}",
                    normalized_value=exp_place.upper(), confidence=0.90, extraction_method="swift_mt700",
                ))
        else:
            matched = extract_labeled_line(
                full_text,
                [r"Date\s+and\s+Place\s+of\s+Expiry", r"Date\s+of\s+Expiry", r"Expiry\s+Date"],
                value_regex=rf"({DATE_VALUE_PATTERN})(?:[^\n]*)",
            )
            if matched:
                exp_date_raw, anchor = matched
                results.append(build_field(
                    pages, "expiry_date", exp_date_raw, anchor_text=anchor,
                    normalized_value=parse_date_value(exp_date_raw), confidence=0.93, extraction_method=method,
                ))
                m_place = re.search(rf"{re.escape(exp_date_raw)}\s+(?:at|in|,)?\s*([^\n]+)$", anchor, re.IGNORECASE)
                if m_place and m_place.group(1).strip():
                    exp_place = m_place.group(1).strip()
                    results.append(build_field(
                        pages, "expiry_place", exp_place, anchor_text=anchor,
                        normalized_value=exp_place.upper(), confidence=0.88, extraction_method=method,
                    ))

        return results

    @classmethod
    def _extract_amounts_and_parties(
        cls, pages: List[PageData], full_text: str, swift_tags: dict[str, str], is_swift: bool, method: str
    ) -> List[ExtractedFieldResult]:
        results: List[ExtractedFieldResult] = []

        # 4. Currency and Amount (:32B: or narrative)
        curr: Optional[str] = None
        amt_dec: Optional[Decimal] = None
        amt_anchor = ""
        if is_swift and swift_tags.get("32B", "").strip():
            raw_32b = swift_tags["32B"].strip()
            amt_anchor = f":32B:{raw_32b}"
            m_32b = re.match(r"^([A-Za-z]{3})\s*([0-9\.,]+)$", raw_32b.replace(" ", ""))
            if m_32b:
                curr = m_32b.group(1).upper()
                amt_str = m_32b.group(2)
                if "," in amt_str and "." not in amt_str:
                    amt_str = amt_str.replace(",", ".")
                elif "," in amt_str and "." in amt_str:
                    amt_str = amt_str.replace(",", "")
                try:
                    amt_dec = Decimal(amt_str)
                except Exception:
                    amt_dec = None
        else:
            matched = extract_labeled_line(full_text, [r"Credit\s+Amount", r"LC\s+Amount", r"Amount\s+of\s+Credit", r"Amount"])
            if matched:
                val, amt_anchor = matched
                curr, amt_dec = parse_currency_and_amount(val)

        if curr:
            results.append(build_field(
                pages, "currency", curr, anchor_text=amt_anchor, normalized_value=curr,
                confidence=0.98 if is_swift else 0.94, extraction_method=method,
            ))
        if amt_dec is not None:
            results.append(build_field(
                pages, "amount", str(amt_dec), anchor_text=amt_anchor, normalized_value=float(amt_dec),
                confidence=0.98 if is_swift else 0.94, extraction_method=method,
            ))

        # 5. Tolerance (:39A: or narrative)
        if is_swift and swift_tags.get("39A", "").strip():
            tol_raw = swift_tags["39A"].strip()
            results.append(build_field(
                pages, "tolerance", tol_raw, anchor_text=f":39A:{tol_raw}",
                normalized_value=tol_raw, confidence=0.95, extraction_method="swift_mt700",
            ))
        else:
            matched = extract_labeled_line(
                full_text, [r"Percentage\s+Credit\s+Amount\s+Tolerance", r"Credit\s+Amount\s+Tolerance", r"Tolerance"]
            )
            if matched:
                tol_raw, anchor = matched
                results.append(build_field(
                    pages, "tolerance", tol_raw, anchor_text=anchor,
                    normalized_value=tol_raw, confidence=0.90, extraction_method=method,
                ))

        # 6. Issuing Bank & Advising Bank
        for fname, swift_keys, labels in [
            ("issuing_bank", ("52A", "52D"), [r"Issuing\s+Bank", r"Issuer\s+Bank", r"Opening\s+Bank"]),
            ("advising_bank", ("57A", "57D"), [r"Advising\s+Bank", r"Advised\s+Through(?:\s+Bank)?"]),
        ]:
            raw_tag = next((k for k in swift_keys if is_swift and swift_tags.get(k, "").strip()), None)
            if raw_tag:
                first_line = swift_tags[raw_tag].splitlines()[0].strip()
                results.append(build_field(
                    pages, fname, first_line, anchor_text=f":{raw_tag}:{first_line}",
                    normalized_value=first_line.upper(), confidence=0.94, extraction_method="swift_mt700",
                ))
            else:
                matched_b = extract_labeled_line(full_text, labels)
                if matched_b:
                    bank_val, anchor = matched_b
                    results.append(build_field(
                        pages, fname, bank_val, anchor_text=anchor,
                        normalized_value=re.sub(r"\s+", " ", bank_val).upper(), confidence=0.92, extraction_method=method,
                    ))

        # 7. Applicant (:50:) & Beneficiary (:59:)
        for fname, tag_k, labels in [
            ("applicant", "50", ["Applicant", "Account Party"]),
            ("beneficiary", "59", ["Beneficiary"]),
        ]:
            if is_swift and swift_tags.get(tag_k, "").strip():
                first_line = swift_tags[tag_k].splitlines()[0].strip()
                results.append(build_field(
                    pages, fname, first_line, anchor_text=f":{tag_k}:{first_line}",
                    normalized_value=re.sub(r"\s+", " ", first_line).upper(), confidence=0.94, extraction_method="swift_mt700",
                ))
            else:
                sec = extract_multiline_section(full_text, labels, stop_labels=_LC_SECTION_STOPS, max_lines=3)
                if sec:
                    val, anchor = sec
                    first_line = val.splitlines()[0].strip()
                    results.append(build_field(
                        pages, fname, first_line,
                        anchor_text=anchor.splitlines()[0] if ":" in anchor.splitlines()[0] else anchor,
                        normalized_value=re.sub(r"\s+", " ", first_line).upper(), confidence=0.92, extraction_method=method,
                    ))

        return results

    @classmethod
    def _extract_shipment_and_conditions(
        cls, pages: List[PageData], full_text: str, swift_tags: dict[str, str], is_swift: bool, method: str
    ) -> List[ExtractedFieldResult]:
        results: List[ExtractedFieldResult] = []

        # 8. Latest Shipment Date (:44C: or narrative)
        if is_swift and swift_tags.get("44C", "").strip():
            ship_date = swift_tags["44C"].strip()
            results.append(build_field(
                pages, "latest_shipment_date", ship_date, anchor_text=f":44C:{ship_date}",
                normalized_value=parse_date_value(ship_date), confidence=0.96, extraction_method="swift_mt700",
            ))
        else:
            matched = extract_labeled_line(
                full_text, [r"Latest\s+Date\s+of\s+Shipment", r"Latest\s+Shipment\s+Date", r"Latest\s+Shipment"],
                value_regex=rf"({DATE_VALUE_PATTERN})",
            )
            if matched:
                ship_date, anchor = matched
                results.append(build_field(
                    pages, "latest_shipment_date", ship_date, anchor_text=anchor,
                    normalized_value=parse_date_value(ship_date), confidence=0.94, extraction_method=method,
                ))

        # 9. Partial Shipments, Transshipment, Port of Loading, Port of Discharge
        for fname, tag_k, labels, conf_n in [
            ("partial_shipments", "43P", [r"Partial\s+Shipments?"], 0.90),
            ("transhipment", "43T", [r"Transshipments?", r"Transhipments?"], 0.90),
            ("port_of_loading", "44E", [r"Port\s+of\s+Loading", r"Loading\s+Port", r"Airport\s+of\s+Departure"], 0.92),
            ("port_of_discharge", "44F", [r"Port\s+of\s+Discharge", r"Discharge\s+Port", r"Airport\s+of\s+Destination"], 0.92),
        ]:
            if is_swift and swift_tags.get(tag_k, "").strip():
                val = swift_tags[tag_k].strip()
                results.append(build_field(
                    pages, fname, val, anchor_text=f":{tag_k}:{val}",
                    normalized_value=val.upper(), confidence=0.94, extraction_method="swift_mt700",
                ))
            else:
                matched = extract_labeled_line(full_text, labels)
                if matched:
                    val, anchor = matched
                    results.append(build_field(
                        pages, fname, val, anchor_text=anchor,
                        normalized_value=val.upper(), confidence=conf_n, extraction_method=method,
                    ))

        # 10. Incoterms
        matched_inco = extract_labeled_line(full_text, [r"Incoterms?", r"Trade\s+Terms", r"Delivery\s+Terms"])
        if matched_inco:
            inco, anchor = matched_inco
            results.append(build_field(
                pages, "incoterms", inco, anchor_text=anchor,
                normalized_value=inco.upper(), confidence=0.92, extraction_method=method,
            ))

        # 11. Goods Description (:45A: or bounded multiline) & Quantity
        goods, goods_anchor = "", ""
        if is_swift and swift_tags.get("45A", "").strip():
            goods = swift_tags["45A"].strip()
            goods_anchor = f":45A:{goods}"
        else:
            sec = extract_multiline_section(
                full_text, [r"Description\s+of\s+Goods(?:\s+and/or\s+Services)?", r"Goods\s+Description"],
                stop_labels=_LC_SECTION_STOPS, max_lines=6,
            )
            if sec:
                goods, goods_anchor = sec
        if goods:
            goods_clean = goods[:500]
            results.append(build_field(
                pages, "goods_description", goods_clean, anchor_text=goods_anchor,
                normalized_value=re.sub(r"\s+", " ", goods_clean).strip().upper(),
                confidence=0.90, extraction_method=method,
            ))

        matched_qty = extract_labeled_line(full_text, [r"Total\s+Quantity", r"Quantity"])
        if matched_qty:
            qty_raw, anchor = matched_qty
            results.append(build_field(
                pages, "quantity", qty_raw, anchor_text=anchor,
                normalized_value=qty_raw.upper(), confidence=0.92, extraction_method=method,
            ))
        elif goods:
            m_q = re.search(
                r"\b([0-9][0-9,\.]*\s*(?:PCS|PIECES|UNITS|SETS|CARTONS|CTNS|KGS|MT|TONS|DOZENS|PAIRS|BALES|METERS|MTR))\b",
                goods,
                re.IGNORECASE,
            )
            if m_q:
                qty_raw = m_q.group(1).strip()
                results.append(build_field(
                    pages, "quantity", qty_raw, anchor_text=goods_anchor,
                    normalized_value=qty_raw.upper(), confidence=0.85, extraction_method=method,
                ))

        # 12. Required Documents (:46A:), Additional Conditions (:47A:), Country of Origin, Insurance Conditions
        for fname, tag_k, labels, stops, max_l, conf_n in [
            ("required_documents", "46A", [r"Documents\s+Required", r"Required\s+Documents"], ["Additional Conditions", "Special Conditions", "Period for Presentation", "Confirmation"], 15, 0.90),
            ("additional_conditions", "47A", [r"Additional\s+Conditions", r"Special\s+Conditions"], ["Period for Presentation", "Confirmation"], 10, 0.88),
        ]:
            if is_swift and swift_tags.get(tag_k, "").strip():
                val = swift_tags[tag_k].strip()[:1500]
                results.append(build_field(
                    pages, fname, val, anchor_text=f":{tag_k}:{val.splitlines()[0]}",
                    normalized_value=val, confidence=conf_n, extraction_method="swift_mt700",
                ))
            else:
                sec = extract_multiline_section(full_text, labels, stop_labels=stops, max_lines=max_l)
                if sec:
                    val, anchor = sec
                    results.append(build_field(
                        pages, fname, val[:1500], anchor_text=anchor,
                        normalized_value=val[:1500], confidence=conf_n, extraction_method=method,
                    ))

        for fname, labels, upper_norm in [
            ("country_of_origin", [r"Country\s+of\s+Origin"], True),
            ("insurance_conditions", [r"Insurance\s+Conditions", r"Insurance\s+Coverage"], False),
        ]:
            matched_opt = extract_labeled_line(full_text, labels)
            if matched_opt:
                val, anchor = matched_opt
                results.append(build_field(
                    pages, fname, val, anchor_text=anchor,
                    normalized_value=val.upper() if upper_norm else val,
                    confidence=0.88, extraction_method=method,
                ))

        return results

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        swift_tags = cls.parse_swift_mt700(full_text)
        is_swift = len(swift_tags) >= 3
        method = "swift_mt700" if is_swift else "heuristic"

        results: List[ExtractedFieldResult] = []
        results.extend(cls._extract_core_and_dates(pages, full_text, swift_tags, is_swift, method))
        results.extend(cls._extract_amounts_and_parties(pages, full_text, swift_tags, is_swift, method))
        results.extend(cls._extract_shipment_and_conditions(pages, full_text, swift_tags, is_swift, method))
        return results
