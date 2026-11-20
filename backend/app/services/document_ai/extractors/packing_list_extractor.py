"""Dedicated Packing List Extractor."""
import re
from decimal import Decimal
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class PackingListExtractor:
    """Extracts structured packing list fields, carton counts, weights, marks."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Packing List Number
        m = re.search(r"(?:Packing\s+List\s+No\.?|P/?L\s+No\.?)[:\s]+([A-Z0-9\-\/]{3,30})", full_text, re.IGNORECASE)
        if m:
            pl_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, pl_no)
            results.append(ExtractedFieldResult(
                field="packing_list_number",
                raw_value=pl_no,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", pl_no).upper(),
                confidence=0.94,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 2. Packing List Date
        m = re.search(r"(?:Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            pl_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, pl_date)
            results.append(ExtractedFieldResult(
                field="packing_list_date",
                raw_value=pl_date,
                normalized_value=pl_date,
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 3. Exporter
        m = re.search(r"(?:Exporter|Shipper|Manufacturer)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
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
                evidence_text=m.group(0),
            ))

        # 4. Buyer
        m = re.search(r"(?:Buyer|Consignee)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            buyer = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, buyer[:30])
            results.append(ExtractedFieldResult(
                field="buyer",
                raw_value=buyer,
                normalized_value=buyer.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 5. LC Reference
        m = re.search(r"(?:L/?C\s+No\.?|Letter\s+of\s+Credit\s+No\.?)[:\s]+([A-Z0-9\-\/]{5,30})", full_text, re.IGNORECASE)
        if m:
            lc_ref = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, lc_ref)
            results.append(ExtractedFieldResult(
                field="lc_number",
                raw_value=lc_ref,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", lc_ref).upper(),
                confidence=0.94,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 6. Total Quantity
        m = re.search(r"(?:Total\s+Quantity|Total\s+Pieces|Quantity)[:\s]+([0-9\.,]+)\s*([A-Za-z]{2,5})?", full_text, re.IGNORECASE)
        if m:
            qty_str = m.group(1).replace(",", "")
            unit = (m.group(2) or "PCS").upper()
            try:
                qty_dec = Decimal(qty_str)
                page, bbox, snippet = _find_bbox_for_text(pages, m.group(0))
                results.append(ExtractedFieldResult(
                    field="quantity",
                    raw_value=f"{qty_dec} {unit}",
                    normalized_value=float(qty_dec),
                    confidence=0.92,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
            except Exception:
                pass

        # 7. Cartons / Packages
        m = re.search(r"(?:Total\s+Cartons|Total\s+Packages|Cartons|Packages)[:\s]+([0-9]+)\s*(?:CTNS|CARTONS|PKGS|PACKAGES)?", full_text, re.IGNORECASE)
        if m:
            ctn_count = int(m.group(1))
            page, bbox, snippet = _find_bbox_for_text(pages, m.group(0))
            results.append(ExtractedFieldResult(
                field="cartons_count",
                raw_value=str(ctn_count),
                normalized_value=ctn_count,
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 8. Gross Weight
        m = re.search(r"(?:Gross\s+Weight|G\.?\s*W\.?)[:\s]+([0-9\.,]+)\s*(KGS?|LBS?|MT)", full_text, re.IGNORECASE)
        if m:
            gw_str = m.group(1).replace(",", "")
            gw_unit = m.group(2).upper()
            try:
                gw_dec = Decimal(gw_str)
                page, bbox, snippet = _find_bbox_for_text(pages, m.group(0))
                results.append(ExtractedFieldResult(
                    field="gross_weight",
                    raw_value=f"{gw_dec} {gw_unit}",
                    normalized_value=float(gw_dec),
                    confidence=0.91,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
            except Exception:
                pass

        # 9. Net Weight
        m = re.search(r"(?:Net\s+Weight|N\.?\s*W\.?)[:\s]+([0-9\.,]+)\s*(KGS?|LBS?|MT)", full_text, re.IGNORECASE)
        if m:
            nw_str = m.group(1).replace(",", "")
            nw_unit = m.group(2).upper()
            try:
                nw_dec = Decimal(nw_str)
                page, bbox, snippet = _find_bbox_for_text(pages, m.group(0))
                results.append(ExtractedFieldResult(
                    field="net_weight",
                    raw_value=f"{nw_dec} {nw_unit}",
                    normalized_value=float(nw_dec),
                    confidence=0.91,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
            except Exception:
                pass

        # 10. Marks and Numbers
        m = re.search(r"(?:Shipping\s+Marks|Marks\s+and\s+Numbers|Marks\s*&?\s*Nos\.?)[:\s]+([^\n]+(?:\n[^\n]+){1,3})", full_text, re.IGNORECASE)
        if m:
            marks = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, marks.splitlines()[0][:30])
            results.append(ExtractedFieldResult(
                field="marks_and_numbers",
                raw_value=marks[:300],
                normalized_value=re.sub(r"\s+", " ", marks[:300]).strip().upper(),
                confidence=0.88,
                page=page,
                bbox=bbox,
                evidence_text=snippet or marks[:150],
            ))

        return results
