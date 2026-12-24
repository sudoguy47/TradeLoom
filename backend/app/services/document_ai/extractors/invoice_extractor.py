"""Dedicated Commercial Invoice Extractor with line-item table parsing and arithmetic validation."""
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional

from ...normalization import parse_amount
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

_INVOICE_STOPS = [
    "Quantity",
    "Total Quantity",
    "Unit Price",
    "Price",
    "Total Amount",
    "Grand Total",
    "Total Invoice Value",
    "Incoterm",
    "Incoterms",
    "Country of Origin",
    "Gross Weight",
    "Net Weight",
    "Marks",
    "Purchase Order",
    "L/C",
    "LC No",
]


class InvoiceExtractor:
    """Extracts structured invoice fields, line items, and verifies arithmetic."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []
        detected_currency: Optional[str] = None

        # 1. Invoice Number
        matched = extract_labeled_line(
            full_text,
            [r"Commercial\s+Invoice\s+No\.?", r"Invoice\s+No\.?", r"Invoice\s+Number", r"Inv\.?\s+No\.?", r"Bill\s+No\.?"],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            inv_no, anchor = matched
            results.append(build_field(
                pages, "invoice_number", inv_no,
                anchor_text=anchor,
                normalized_value=clean_ref(inv_no),
                confidence=0.95,
            ))

        # 2. Invoice Date
        matched = extract_labeled_line(
            full_text,
            [r"Invoice\s+Date", r"Date\s+of\s+Invoice", r"Date"],
            value_regex=rf"({DATE_VALUE_PATTERN})",
        )
        if matched:
            inv_date, anchor = matched
            results.append(build_field(
                pages, "invoice_date", inv_date,
                anchor_text=anchor,
                normalized_value=parse_date_value(inv_date),
                confidence=0.93,
            ))

        # 3. Exporter / Beneficiary
        matched = extract_labeled_line(
            full_text,
            [r"Exporter\s*/\s*Seller", r"Exporter", r"Beneficiary", r"Seller", r"Shipper"],
        )
        if matched:
            exporter, anchor = matched
            results.append(build_field(
                pages, "exporter", exporter,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", exporter).upper(),
                confidence=0.91,
            ))

        # 4. Buyer / Applicant / Consignee
        matched = extract_labeled_line(
            full_text,
            [r"Buyer\s*/\s*Consignee", r"Buyer", r"Applicant", r"Consignee", r"Sold\s+To", r"Bill\s+To"],
        )
        if matched:
            buyer, anchor = matched
            results.append(build_field(
                pages, "buyer", buyer,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", buyer).upper(),
                confidence=0.91,
            ))

        # 5. LC Reference (canonical field name: lc_reference)
        matched = extract_labeled_line(
            full_text,
            [r"LC\s+Reference", r"L/?C\s+No\.?", r"Letter\s+of\s+Credit\s+No\.?", r"Doc(?:umentary)?\s+Credit\s+No\.?", r"Credit\s+No\.?"],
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

        # 6. Purchase Order Reference
        matched = extract_labeled_line(
            full_text,
            [r"Purchase\s+Order(?:\s+No\.?)?", r"P\.?O\.?\s+No\.?", r"Order\s+No\.?", r"Order\s+Ref(?:erence)?"],
            value_regex=r"([A-Z0-9\-\/]{3,35})",
        )
        if matched:
            po_ref, anchor = matched
            results.append(build_field(
                pages, "po_reference", po_ref,
                anchor_text=anchor,
                normalized_value=clean_ref(po_ref),
                confidence=0.90,
            ))

        # 7. Total Amount & Explicit Currency (never invent currency when missing)
        matched_tot = extract_labeled_line(
            full_text,
            [
                r"Total\s+(?:CIF|FOB|CFR|CIP|CPT|DAP|DDP|FCA|EXW)?\s*(?:Invoice\s+)?(?:Amount|Value)",
                r"Grand\s+Total",
                r"Invoice\s+Total",
                r"Total\s+Amount",
            ],
        )
        tot_anchor = ""
        if matched_tot:
            val, tot_anchor = matched_tot
            curr, amt_dec = parse_currency_and_amount(val)
            if curr:
                detected_currency = curr
                results.append(build_field(
                    pages, "currency", curr,
                    anchor_text=tot_anchor,
                    normalized_value=curr,
                    confidence=0.95,
                ))
            if amt_dec is not None:
                results.append(build_field(
                    pages, "total_amount", str(amt_dec),
                    anchor_text=tot_anchor,
                    normalized_value=str(amt_dec),
                    confidence=0.96,
                ))

        # 8. Unit Price (labeled first, also harvests currency if Total lacked it)
        matched_up = extract_labeled_line(full_text, [r"Unit\s+Price", r"Price\s+per\s+Unit", r"Unit\s+Rate"])
        if matched_up:
            up_val, up_anchor = matched_up
            up_curr, up_dec = parse_currency_and_amount(up_val)
            if up_curr and not detected_currency:
                detected_currency = up_curr
                results.append(build_field(
                    pages, "currency", up_curr,
                    anchor_text=up_anchor,
                    normalized_value=up_curr,
                    confidence=0.92,
                ))
            if up_dec is not None:
                results.append(build_field(
                    pages, "unit_price", str(up_dec),
                    anchor_text=up_anchor,
                    normalized_value=str(up_dec),
                    confidence=0.93,
                ))

        # Explicit Currency line fallback (if still missing)
        if not detected_currency:
            matched_curr = extract_labeled_line(full_text, [r"Currency"], value_regex=r"([A-Za-z]{3})\b")
            if matched_curr:
                c_raw, c_anchor = matched_curr
                c_norm, _ = parse_currency_and_amount(c_raw)
                if c_norm:
                    detected_currency = c_norm
                    results.append(build_field(
                        pages, "currency", c_norm,
                        anchor_text=c_anchor,
                        normalized_value=c_norm,
                        confidence=0.92,
                    ))

        # 9. Total Quantity
        matched_qty = extract_labeled_line(
            full_text,
            [r"Total\s+Quantity", r"Quantity", r"Qty\.?", r"Total\s+PCS"],
            value_regex=r"([0-9][0-9,\.]*(?:\s*[A-Za-z]{2,10})?)",
        )
        if matched_qty:
            qty_raw, anchor = matched_qty
            _, qty_dec = parse_currency_and_amount(qty_raw)
            results.append(build_field(
                pages, "quantity", qty_raw,
                anchor_text=anchor,
                normalized_value=str(qty_dec) if qty_dec is not None else qty_raw.upper(),
                confidence=0.92,
            ))

        # 10. Incoterms (labeled line first, then single-line trade term; never match across newlines)
        matched_inco = extract_labeled_line(
            full_text,
            [r"Incoterms?", r"Terms\s+of\s+Delivery", r"Delivery\s+Terms", r"Trade\s+Terms"],
        )
        if matched_inco:
            inco, anchor = matched_inco
            results.append(build_field(
                pages, "incoterms", inco,
                anchor_text=anchor,
                normalized_value=inco.upper(),
                confidence=0.93,
            ))
        else:
            m_inco = re.search(
                r"\b(FOB|CIF|CFR|CIP|CPT|EXW|DAP|DDP|FCA|FAS|DPU)\b(?:[ \t]+([A-Za-z][A-Za-z0-9 ,\-]{1,35}))?",
                full_text,
            )
            if m_inco:
                inco = m_inco.group(0).strip()
                results.append(build_field(
                    pages, "incoterms", inco,
                    anchor_text=inco,
                    normalized_value=inco.upper(),
                    confidence=0.86,
                ))

        # 11. Country of Origin
        matched_coo = extract_labeled_line(full_text, [r"Country\s+of\s+Origin", r"Origin\s+Country"])
        if matched_coo:
            coo_val, anchor = matched_coo
            results.append(build_field(
                pages, "country_of_origin", coo_val,
                anchor_text=anchor,
                normalized_value=re.sub(r"\s+", " ", coo_val).upper(),
                confidence=0.92,
            ))

        # 12. Goods Description (bounded section stopping cleanly before adjacent labels)
        sec_goods = extract_multiline_section(
            full_text,
            [r"Description\s+of\s+Goods(?:\s+and\s+Services)?", r"Goods\s+Description", r"Product\s+Description"],
            stop_labels=_INVOICE_STOPS,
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

        # 13. Weights (optional)
        for wf_field, wf_labels in [
            ("gross_weight", [r"Total\s+Gross\s+Weight", r"Gross\s+Weight"]),
            ("net_weight", [r"Total\s+Net\s+Weight", r"Net\s+Weight"]),
        ]:
            wm = extract_labeled_line(full_text, wf_labels)
            if wm:
                w_raw, anchor = wm
                results.append(build_field(
                    pages, wf_field, w_raw,
                    anchor_text=anchor,
                    normalized_value=w_raw.upper(),
                    confidence=0.88,
                ))

        # 14. Table Line-Item Arithmetic Validation & Unit Price Table Fallback
        has_unit_price = any(r.field == "unit_price" for r in results)
        for p in pages:
            for t in getattr(p, "tables", []):
                if len(t.rows) > 1:
                    headers = [h.lower() for h in t.headers]
                    qty_col = next((i for i, h in enumerate(headers) if "qty" in h or "quantity" in h), None)
                    price_col = next((i for i, h in enumerate(headers) if "price" in h or "rate" in h), None)
                    total_col = next((i for i, h in enumerate(headers) if "total" in h or "amount" in h), None)

                    if price_col is not None and not has_unit_price:
                        first_row = t.rows[1]
                        if len(first_row) > price_col:
                            p_curr, p_dec = parse_currency_and_amount(str(first_row[price_col]))
                            if p_dec is not None:
                                results.append(ExtractedFieldResult(
                                    field="unit_price",
                                    raw_value=str(p_dec),
                                    normalized_value=str(p_dec),
                                    confidence=0.86,
                                    page=t.page_number,
                                    bbox=t.bbox,
                                    evidence_text=f"Table unit price: {first_row[price_col]}",
                                    extraction_method="table_parser",
                                ))
                                has_unit_price = True
                                if p_curr and not detected_currency:
                                    detected_currency = p_curr
                                    results.append(ExtractedFieldResult(
                                        field="currency",
                                        raw_value=p_curr,
                                        normalized_value=p_curr,
                                        confidence=0.86,
                                        page=t.page_number,
                                        bbox=t.bbox,
                                        evidence_text=f"Table unit price: {first_row[price_col]}",
                                        extraction_method="table_parser",
                                    ))

                    if qty_col is not None and price_col is not None and total_col is not None:
                        for row in t.rows[1:]:
                            if len(row) > max(qty_col, price_col, total_col):
                                # Canonical parser: handles European formats and
                                # symbols that a bare Decimal(replace) rejected.
                                q_val = parse_amount(str(row[qty_col]))
                                p_val = parse_amount(str(row[price_col]))
                                tot_val = parse_amount(str(row[total_col]))
                                if q_val is None or p_val is None or tot_val is None:
                                    continue
                                expected = (q_val * p_val).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                                if abs(expected - tot_val) > Decimal("0.05"):
                                    results.append(ExtractedFieldResult(
                                        field="line_item_arithmetic_discrepancy",
                                        raw_value=f"Qty {q_val} * Price {p_val} = {expected} != Row Total {tot_val}",
                                        normalized_value=str(expected - tot_val),
                                        confidence=0.99,
                                        page=t.page_number,
                                        bbox=t.bbox,
                                        evidence_text=f"Table row arithmetic discrepancy: {row}",
                                        extraction_method="table_parser",
                                        is_valid=False,
                                    ))

        return results
