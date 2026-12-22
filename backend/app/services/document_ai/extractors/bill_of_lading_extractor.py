"""Dedicated Ocean / Multimodal Bill of Lading Extractor."""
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

_BL_STOPS = [
    "Packages",
    "Total Packages",
    "No. of Packages",
    "Gross Weight",
    "Net Weight",
    "Measurement",
    "Freight",
    "Marks",
    "Port of",
    "Place of",
    "On Board",
    "Shipped on Board",
    "Date of Issue",
    "L/C",
    "LC No",
]

# Contextual clause indicators guarded against legitimate commodity names (e.g. "Broken White Rice", "Used Machinery")
_NEGATIVE_CLAUSES = re.compile(
    r"\b(?:claused|damaged|wet\s+damaged|water\s+damaged|torn|stained|leaking|"
    r"short\s+shipped|short-shipped|shortage|repacked|crushed|holed|rusted)\b",
    re.IGNORECASE,
)


class BillOfLadingExtractor:
    """Extracts structured Bill of Lading fields with exact evidence grounding."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. B/L Number
        matched = extract_labeled_line(
            full_text,
            [r"Master\s+B/?L\s+No\.?", r"B/?L\s+No\.?", r"Bill\s+of\s+Lading\s+No\.?", r"B/?L\s+Number", r"Transport\s+Document\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{4,35})",
        )
        if matched:
            bl_no, anchor = matched
            results.append(build_field(
                pages, "bl_number", bl_no,
                anchor_text=anchor,
                normalized_value=clean_ref(bl_no),
                confidence=0.95,
            ))

        # 2. LC Reference
        matched = extract_labeled_line(
            full_text,
            [r"LC\s+Reference", r"L/?C\s+No\.?", r"Letter\s+of\s+Credit\s+No\.?", r"Doc(?:umentary)?\s+Credit\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{4,35})",
        )
        if matched:
            lc_ref, anchor = matched
            results.append(build_field(
                pages, "lc_reference", lc_ref,
                anchor_text=anchor,
                normalized_value=clean_ref(lc_ref),
                confidence=0.92,
            ))

        # 3. Carrier (labeled line or header company line)
        matched_carrier = extract_labeled_line(full_text, [r"Carrier", r"Shipping\s+Line", r"Carrier\s+Name"])
        if matched_carrier:
            carrier, anchor = matched_carrier
            results.append(build_field(
                pages, "carrier", carrier,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", carrier).upper(),
                confidence=0.91,
            ))
        else:
            for line in full_text.splitlines()[:6]:
                s = line.strip()
                if not s or "bill of lading" in s.lower() or "synthetic" in s.lower():
                    continue
                m_hdr = re.match(
                    r"^([A-Z0-9&\.\-\s]{4,60}?(?:SHIPPING\s+LINES?|LINES?|CARRIER|CONTAINER\s+LINE)(?:\s+(?:LTD|LIMITED|INC|PLC|GMBH|CORP))?)\b",
                    s,
                    re.IGNORECASE,
                )
                if m_hdr:
                    carrier = m_hdr.group(1).strip()
                    results.append(build_field(
                        pages, "carrier", carrier,
                        anchor_text=s,
                        normalized_value=re.sub(r"\s+", " ", carrier).upper(),
                        confidence=0.86,
                    ))
                    break

        # 4. Shipper, Consignee, Notify Party
        for field_name, labels in [
            ("shipper", [r"Shipper(?:\s*/\s*Exporter)?", r"Consignor"]),
            ("consignee", [r"Consignee"]),
            ("notify_party", [r"Notify\s+Party", r"Notify"]),
        ]:
            m_party = extract_labeled_line(full_text, labels)
            if m_party:
                val, anchor = m_party
                results.append(build_field(
                    pages, field_name, val,
                    anchor_text=anchor,
                    normalized_value=re.sub(r"\s+", " ", val).upper(),
                    confidence=0.91,
                ))

        # 5. Vessel & Voyage Number
        matched_vessel = extract_labeled_line(
            full_text,
            [r"Ocean\s+Vessel", r"Vessel(?:\s*/\s*Voyage)?", r"Vessel\s+Name", r"M/?V"],
        )
        voyage_found = False
        if matched_vessel:
            v_raw, v_anchor = matched_vessel
            m_split = re.match(
                r"^(.+?)\s+(?:V\.?|Voy\.?|Voyage(?:\s+No\.?)?)\s*[:.]?\s*([A-Z0-9\-]+)$",
                v_raw.strip(),
                re.IGNORECASE,
            )
            if not m_split:
                m_split = re.match(r"^([^/\n]+?)\s*/\s*([A-Z0-9\-]+)$", v_raw.strip())
            if m_split:
                vessel_name = m_split.group(1).strip()
                voyage_no = m_split.group(2).strip()
                results.append(build_field(
                    pages, "vessel", vessel_name,
                    anchor_text=v_anchor,
                    normalized_value=vessel_name.upper(),
                    confidence=0.93,
                ))
                results.append(build_field(
                    pages, "voyage_number", voyage_no,
                    anchor_text=v_anchor,
                    normalized_value=voyage_no.upper(),
                    confidence=0.92,
                ))
                voyage_found = True
            else:
                results.append(build_field(
                    pages, "vessel", v_raw.strip(),
                    anchor_text=v_anchor,
                    normalized_value=v_raw.strip().upper(),
                    confidence=0.90,
                ))

        if not voyage_found:
            matched_voy = extract_labeled_line(full_text, [r"Voyage\s+No\.?", r"Voyage\s+Number", r"Voyage"])
            if matched_voy:
                voy, anchor = matched_voy
                results.append(build_field(
                    pages, "voyage_number", voy,
                    anchor_text=anchor,
                    normalized_value=voy.upper(),
                    confidence=0.90,
                ))

        # 6. Ports & Places (full string anchored strictly to label line)
        for field_name, labels in [
            ("place_of_receipt", [r"Place\s+of\s+Receipt"]),
            ("port_of_loading", [r"Port\s+of\s+Loading", r"Loading\s+Port"]),
            ("port_of_discharge", [r"Port\s+of\s+Discharge", r"Discharge\s+Port"]),
            ("place_of_delivery", [r"Place\s+of\s+Delivery", r"Port\s+of\s+Delivery", r"Final\s+Destination"]),
        ]:
            m_port = extract_labeled_line(full_text, labels)
            if m_port:
                pval, anchor = m_port
                results.append(build_field(
                    pages, field_name, pval,
                    anchor_text=anchor,
                    normalized_value=pval.upper(),
                    confidence=0.92,
                ))

        # 7. Shipped on Board Date (strictly prioritize On Board Date over Date of Issue)
        on_board_anchor = ""
        matched_ob = extract_labeled_line(
            full_text,
            [r"Shipped\s+on\s+Board\s+Date", r"On\s+Board\s+Date", r"Laden\s+on\s+Board\s+Date", r"Laden\s+on\s+Board"],
            value_regex=rf"({DATE_VALUE_PATTERN})",
        )
        if not matched_ob:
            m_inline_ob = re.search(
                rf"(Shipped\s+on\s+Board[^\n]*?({DATE_VALUE_PATTERN}))",
                full_text,
                re.IGNORECASE,
            )
            if m_inline_ob:
                matched_ob = (m_inline_ob.group(2).strip(), m_inline_ob.group(1).strip())
        if not matched_ob:
            matched_ob = extract_labeled_line(
                full_text,
                [r"Date\s+of\s+Issue", r"Issue\s+Date"],
                value_regex=rf"({DATE_VALUE_PATTERN})",
            )

        if matched_ob:
            ob_date, on_board_anchor = matched_ob
            results.append(build_field(
                pages, "shipped_on_board_date", ob_date,
                anchor_text=on_board_anchor,
                normalized_value=parse_date_value(ob_date),
                confidence=0.94,
            ))

        # 8. Clean on Board Status (grounded to real document text, zero false positives on cargo words)
        m_claused = _NEGATIVE_CLAUSES.search(full_text)
        m_clean_phrase = re.search(r"\b(Clean\s+(?:Shipped\s+)?on\s+Board)\b", full_text, re.IGNORECASE)
        m_onboard_phrase = re.search(r"\b(Shipped\s+on\s+Board|Laden\s+on\s+Board)\b", full_text, re.IGNORECASE)

        if m_claused:
            claused_tok = m_claused.group(0).strip()
            results.append(build_field(
                pages, "clean_on_board_status", claused_tok,
                anchor_text=claused_tok,
                normalized_value="CLAUSED",
                confidence=0.88,
                is_valid=False,
            ))
        elif m_clean_phrase:
            phrase = m_clean_phrase.group(1).strip()
            results.append(build_field(
                pages, "clean_on_board_status", phrase,
                anchor_text=phrase,
                normalized_value="CLEAN",
                confidence=0.95,
            ))
        elif m_onboard_phrase or on_board_anchor:
            raw_phrase = m_onboard_phrase.group(1).strip() if m_onboard_phrase else on_board_anchor
            results.append(build_field(
                pages, "clean_on_board_status", raw_phrase,
                anchor_text=on_board_anchor or raw_phrase,
                normalized_value="CLEAN",
                confidence=0.90,
            ))

        # 9. Freight Terms
        matched_fr = extract_labeled_line(full_text, [r"Freight\s+Terms", r"Freight\s+Payment", r"Freight"])
        if matched_fr:
            fr_raw, anchor = matched_fr
            fr_upper = fr_raw.upper()
            fr_norm = "FREIGHT_COLLECT" if "COLLECT" in fr_upper else ("FREIGHT_PREPAID" if "PREPAID" in fr_upper else fr_upper)
            results.append(build_field(
                pages, "freight_terms", fr_raw,
                anchor_text=anchor,
                normalized_value=fr_norm,
                confidence=0.92,
            ))
        else:
            m_fr = re.search(r"\b(FREIGHT\s+PREPAID|FREIGHT\s+COLLECT)\b", full_text, re.IGNORECASE)
            if m_fr:
                fr_raw = m_fr.group(1).strip()
                fr_norm = "FREIGHT_COLLECT" if "COLLECT" in fr_raw.upper() else "FREIGHT_PREPAID"
                results.append(build_field(
                    pages, "freight_terms", fr_raw,
                    anchor_text=fr_raw,
                    normalized_value=fr_norm,
                    confidence=0.90,
                ))

        # 10. Goods Description
        sec_goods = extract_multiline_section(
            full_text,
            [r"Description\s+of\s+Goods", r"Goods\s+Description", r"Cargo\s+Description"],
            stop_labels=_BL_STOPS,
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

        # 11. Number of Originals, Packages, Gross Weight, Measurement, Marks & Numbers
        for field_name, labels in [
            ("number_of_originals", [r"Number\s+of\s+Originals?", r"No\.?\s+of\s+Originals?", r"Originals?\s+Issued"]),
            ("total_packages", [r"Total\s+Packages", r"No\.?\s+of\s+Packages", r"Packages"]),
            ("gross_weight", [r"Total\s+Gross\s+Weight", r"Gross\s+Weight"]),
            ("measurement", [r"Total\s+Measurement", r"Measurement", r"Volume"]),
            ("marks_and_numbers", [r"Marks\s*(?:&|and)\s*Numbers", r"Shipping\s+Marks", r"Marks"]),
        ]:
            m_val = extract_labeled_line(full_text, labels)
            if m_val:
                val, anchor = m_val
                results.append(build_field(
                    pages, field_name, val,
                    anchor_text=anchor,
                    normalized_value=val.upper(),
                    confidence=0.90,
                ))

        return results
