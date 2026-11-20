"""Dedicated Commercial Invoice Extractor with line-item table parsing and arithmetic validation."""
import re
from decimal import Decimal
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class InvoiceExtractor:
    """Extracts structured invoice fields, line items, and verifies arithmetic."""

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. Invoice Number
        inv_no = ""
        m = re.search(r"(?:Invoice\s+No\.?|Invoice\s+Number|Inv\s+No\.?|Bill\s+No\.?)[:\s]+([A-Z0-9\-\/]{3,30})", full_text, re.IGNORECASE)
        if m:
            inv_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, inv_no)
            results.append(ExtractedFieldResult(
                field="invoice_number",
                raw_value=inv_no,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", inv_no).upper(),
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 2. Invoice Date
        m = re.search(r"(?:Invoice\s+Date|Date\s+of\s+Invoice|Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            inv_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, inv_date)
            results.append(ExtractedFieldResult(
                field="invoice_date",
                raw_value=inv_date,
                normalized_value=inv_date,
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 3. Exporter / Beneficiary
        m = re.search(r"(?:Exporter|Beneficiary|Seller|Shipper)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
        if m:
            exporter = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, exporter[:30])
            results.append(ExtractedFieldResult(
                field="exporter",
                raw_value=exporter,
                normalized_value=exporter.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 4. Buyer / Applicant
        m = re.search(r"(?:Buyer|Applicant|Consignee|Sold\s+To|Bill\s+To)[:\s]+([^\n]+)", full_text, re.IGNORECASE)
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
        m = re.search(r"(?:L/?C\s+No\.?|Letter\s+of\s+Credit\s+No\.?|Doc(?:umentary)?\s+Credit\s+No\.?)[:\s]+([A-Z0-9\-\/]{5,30})", full_text, re.IGNORECASE)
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

        # 6. Currency and Total Amount
        m = re.search(r"(?:Total\s+Amount|Grand\s+Total|Total\s+Invoice\s+Value|Invoice\s+Total)[:\s]+([A-Z]{3})?\s*([0-9\.,]+)", full_text, re.IGNORECASE)
        if m:
            curr = (m.group(1) or "USD").upper()
            amt_str = m.group(2).replace(",", "")
            try:
                amt_dec = Decimal(amt_str)
            except Exception:
                amt_dec = None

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
            if amt_dec is not None:
                results.append(ExtractedFieldResult(
                    field="total_amount",
                    raw_value=str(amt_dec),
                    normalized_value=float(amt_dec),
                    confidence=0.96,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))

        # 7. Total Quantity
        m = re.search(r"(?:Total\s+Quantity|Quantity|Total\s+PCS)[:\s]+([0-9\.,]+)\s*([A-Za-z]{2,5})?", full_text, re.IGNORECASE)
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
                    confidence=0.90,
                    page=page,
                    bbox=bbox,
                    evidence_text=m.group(0),
                ))
            except Exception:
                pass

        # 8. Incoterms
        m = re.search(r"\b(FOB|CIF|CFR|CIP|CPT|EXW|DAP|DDP|FCA)\b(?:\s+([A-Za-z\s]+))?", full_text)
        if m:
            inco = m.group(0).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, inco)
            results.append(ExtractedFieldResult(
                field="incoterms",
                raw_value=inco,
                normalized_value=inco.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=f"Incoterms: {inco}",
            ))

        # 9. Goods Description
        m = re.search(r"(?:Description\s+of\s+Goods|Goods\s+Description|Product\s+Description)[:\s]+([^\n]+(?:\n[^\n]+){1,4})", full_text, re.IGNORECASE)
        if m:
            goods = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, goods.splitlines()[0][:30])
            results.append(ExtractedFieldResult(
                field="goods_description",
                raw_value=goods[:500],
                normalized_value=re.sub(r"\s+", " ", goods[:500]).strip().upper(),
                confidence=0.88,
                page=page,
                bbox=bbox,
                evidence_text=snippet or goods[:150],
            ))

        # 10. Table Line-Item Arithmetic Validation
        # Check if tables were extracted
        for p in pages:
            for t in getattr(p, "tables", []):
                # Search for quantity, unit price, total columns in table rows
                if len(t.rows) > 1:
                    headers = [h.lower() for h in t.headers]
                    qty_col = next((i for i, h in enumerate(headers) if "qty" in h or "quantity" in h), None)
                    price_col = next((i for i, h in enumerate(headers) if "price" in h or "rate" in h), None)
                    total_col = next((i for i, h in enumerate(headers) if "total" in h or "amount" in h), None)

                    if qty_col is not None and price_col is not None and total_col is not None:
                        for row in t.rows[1:]:
                            if len(row) > max(qty_col, price_col, total_col):
                                try:
                                    q_val = Decimal(str(row[qty_col]).replace(",", "").strip())
                                    p_val = Decimal(str(row[price_col]).replace(",", "").strip())
                                    tot_val = Decimal(str(row[total_col]).replace(",", "").strip())
                                    expected = (q_val * p_val).quantize(Decimal("0.01"))
                                    if abs(expected - tot_val) > Decimal("0.05"):
                                        results.append(ExtractedFieldResult(
                                            field="line_item_arithmetic_discrepancy",
                                            raw_value=f"Qty {q_val} * Price {p_val} = {expected} != Row Total {tot_val}",
                                            normalized_value=float(expected - tot_val),
                                            confidence=0.99,
                                            page=t.page_number,
                                            bbox=t.bbox,
                                            evidence_text=f"Table row arithmetic discrepancy: {row}",
                                            is_valid=False,
                                        ))
                                except Exception:
                                    pass

        return results
