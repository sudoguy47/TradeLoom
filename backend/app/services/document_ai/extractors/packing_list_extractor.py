"""Dedicated Packing List Extractor."""
import re
from decimal import Decimal
from typing import List, Optional

from ..evidence import ExtractedFieldResult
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

_PL_STOPS = [
    "Total Quantity",
    "Quantity",
    "Total Cartons",
    "Cartons",
    "No. of Cartons",
    "Total Packages",
    "Packages",
    "Total Gross Weight",
    "Gross Weight",
    "Total Net Weight",
    "Net Weight",
    "Total Measurement",
    "Measurement",
    "Marks",
    "L/C",
    "LC No",
    "Invoice",
]


class PackingListExtractor:
    """Extracts structured packing list fields with exact document evidence anchors."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Packing List Number
        matched = extract_labeled_line(
            full_text,
            [r"Packing\s+List\s+No\.?", r"Packing\s+List\s+Number", r"P/?L\s+No\.?", r"Document\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            pl_no, anchor = matched
            results.append(build_field(
                pages, "packing_list_number", pl_no,
                anchor_text=anchor,
                normalized_value=clean_ref(pl_no),
                confidence=0.95,
            ))

        # 2. Packing List Date (canonical: packing_list_date)
        matched = extract_labeled_line(
            full_text,
            [r"Packing\s+List\s+Date", r"Date\s+of\s+Packing\s+List", r"Issue\s+Date", r"Date"],
            value_regex=rf"({DATE_VALUE_PATTERN})",
        )
        if matched:
            pl_date, anchor = matched
            results.append(build_field(
                pages, "packing_list_date", pl_date,
                anchor_text=anchor,
                normalized_value=parse_date_value(pl_date),
                confidence=0.92,
            ))

        # 3. LC Reference (canonical: lc_reference)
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
                confidence=0.94,
            ))

        # 4. Invoice Reference
        matched = extract_labeled_line(
            full_text,
            [r"Invoice\s+No\.?", r"Invoice\s+Reference", r"Inv\.?\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            inv_ref, anchor = matched
            results.append(build_field(
                pages, "invoice_reference", inv_ref,
                anchor_text=anchor,
                normalized_value=clean_ref(inv_ref),
                confidence=0.92,
            ))

        # 5. Exporter / Shipper & Consignee / Buyer
        matched_exp = extract_labeled_line(full_text, [r"Exporter", r"Shipper", r"Seller", r"Beneficiary"])
        if matched_exp:
            exp_val, anchor = matched_exp
            results.append(build_field(
                pages, "exporter", exp_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", exp_val).upper(),
                confidence=0.90,
            ))

        matched_con = extract_labeled_line(full_text, [r"Consignee", r"Buyer", r"Applicant", r"Sold\s+To"])
        if matched_con:
            con_val, anchor = matched_con
            results.append(build_field(
                pages, "consignee", con_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", con_val).upper(),
                confidence=0.90,
            ))

        # 6. Goods Description
        sec_goods = extract_multiline_section(
            full_text,
            [r"Description\s+of\s+Goods", r"Goods\s+Description", r"Product\s+Description"],
            stop_labels=_PL_STOPS,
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

        # 7. Total Quantity (canonical: total_quantity)
        matched_qty = extract_labeled_line(
            full_text,
            [r"Total\s+Quantity", r"Quantity", r"Qty\.?", r"Total\s+PCS"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z]{2,10})?)",
        )
        if matched_qty:
            qty_raw, anchor = matched_qty
            results.append(build_field(
                pages, "total_quantity", qty_raw,
                anchor_text=anchor,
                normalized_value=qty_raw.upper(),
                confidence=0.93,
            ))

        # 8. Total Cartons / Total Packages
        matched_ctn = extract_labeled_line(
            full_text,
            [r"Total\s+Cartons", r"No\.?\s+of\s+Cartons", r"Cartons"],
            value_regex=r"([0-9][0-9,]*)",
        )
        if matched_ctn:
            ctn_raw, anchor = matched_ctn
            results.append(build_field(
                pages, "total_cartons", ctn_raw,
                anchor_text=anchor,
                normalized_value=ctn_raw.replace(",", ""),
                confidence=0.92,
            ))

        matched_pkg = extract_labeled_line(
            full_text,
            [r"Total\s+Packages", r"No\.?\s+of\s+Packages", r"Packages"],
            value_regex=r"([0-9][0-9,]*(?:\s*[A-Za-z]{2,15})?)",
        )
        if matched_pkg:
            pkg_raw, anchor = matched_pkg
            results.append(build_field(
                pages, "total_packages", pkg_raw,
                anchor_text=anchor,
                normalized_value=pkg_raw.upper(),
                confidence=0.90,
            ))

        # 9. Weights (canonical: gross_weight, net_weight) + weight consistency check
        gross_num: Optional[Decimal] = None
        net_num: Optional[Decimal] = None

        matched_gw = extract_labeled_line(
            full_text,
            [r"Total\s+Gross\s+Weight", r"Gross\s+Weight"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z]{1,6})?)",
        )
        if matched_gw:
            gw_raw, anchor = matched_gw
            _, gw_dec = parse_currency_and_amount(gw_raw)
            if gw_dec is not None:
                gross_num = gw_dec
            results.append(build_field(
                pages, "gross_weight", gw_raw,
                anchor_text=anchor,
                normalized_value=str(gw_dec) if gw_dec is not None else gw_raw.upper(),
                confidence=0.93,
            ))

        matched_nw = extract_labeled_line(
            full_text,
            [r"Total\s+Net\s+Weight", r"Net\s+Weight"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z]{1,6})?)",
        )
        if matched_nw:
            nw_raw, anchor = matched_nw
            _, nw_dec = parse_currency_and_amount(nw_raw)
            if nw_dec is not None:
                net_num = nw_dec
            results.append(build_field(
                pages, "net_weight", nw_raw,
                anchor_text=anchor,
                normalized_value=str(nw_dec) if nw_dec is not None else nw_raw.upper(),
                confidence=0.93,
            ))

        if gross_num is not None and net_num is not None and net_num > gross_num:
            results.append(ExtractedFieldResult(
                field="weight_discrepancy",
                raw_value=f"Net Weight {net_num} > Gross Weight {gross_num}",
                normalized_value=f"Net Weight {net_num} > Gross Weight {gross_num}",
                confidence=0.99,
                page=1 if pages else None,
                bbox=None,
                evidence_text=f"Net weight ({net_num}) exceeds gross weight ({gross_num})",
                extraction_method="heuristic",
                is_valid=False,
            ))

        # 10. Measurement / Volume
        matched_meas = extract_labeled_line(
            full_text,
            [r"Total\s+Measurement", r"Measurement", r"Total\s+Volume", r"Volume"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z0-9\^\/]{1,10})?)",
        )
        if matched_meas:
            meas_raw, anchor = matched_meas
            results.append(build_field(
                pages, "measurement", meas_raw,
                anchor_text=anchor,
                normalized_value=meas_raw.upper(),
                confidence=0.90,
            ))

        # 11. Marks & Numbers (handles both inline and multi-line sections)
        sec_marks = extract_multiline_section(
            full_text,
            [r"Marks\s*(?:&|and)\s*Numbers", r"Shipping\s+Marks", r"Marks\s*(?:&|and)\s*Nos\.?", r"Marks"],
            stop_labels=_PL_STOPS,
            max_lines=4,
        )
        if sec_marks:
            marks, anchor = sec_marks
            results.append(build_field(
                pages, "marks_and_numbers", marks[:300],
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", marks[:300]).strip().upper(),
                confidence=0.88,
            ))

        return results
