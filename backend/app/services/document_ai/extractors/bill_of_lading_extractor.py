"""Dedicated Ocean / Multimodal Bill of Lading (B/L) Extractor."""
import re
from typing import List

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData
from .lc_extractor import _find_bbox_for_text


class BillOfLadingExtractor:
    """Extracts transport details, shipped-on-board dates, and clean/claused notations."""

    CLAUSED_PATTERNS = [
        r"\b(?:cargo|goods|packaging|cartons?|bags?|cases?|drums?)\s+damaged\b",
        r"\bdamaged\s+(?:cargo|goods|packaging|cartons?|bags?|cases?|drums?|condition)\b",
        r"\b(?:torn|wet|stained|crushed|broken|punctured)\s+(?:bags?|cartons?|packages?|cases?|crates?|containers?|drums?|bales?)\b",
        r"\b(?:bags?|cartons?|packages?|cases?|crates?|containers?|drums?|bales?)\s+(?:torn|wet|stained|crushed|broken|punctured)\b",
        r"\b(?:rusty|leaking)\s+(?:drums?|containers?|barrels?|cargo)\b",
        r"\b(?:drums?|containers?|barrels?)\s+(?:rusty|leaking)\b",
        r"\b(?:open\s+cartons?|re-?stitched\s+bags?|second[\s\-]hand\s+cartons?|defective\s+packaging|insufficient\s+packaging)\b",
        r"\b(?:goods|cargo)\s+in\s+damaged\s+condition\b",
    ]

    @classmethod
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        # 1. B/L Number
        m = re.search(r"(?:B/?L\s+No\.?|Bill\s+of\s+Lading\s+No\.?|Booking\s+No\.?)[:\s]+([A-Z0-9\-\/]{4,30})", full_text, re.IGNORECASE)
        if m:
            bl_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, bl_no)
            results.append(ExtractedFieldResult(
                field="bl_number",
                raw_value=bl_no,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", bl_no).upper(),
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 2. Shipper
        m = re.search(r"(?:Shipper|Consignor)[:\s]+([^\n]+(?:\n[^\n]+){1,2})", full_text, re.IGNORECASE)
        if m:
            shipper = m.group(1).splitlines()[0].strip()
            page, bbox, snippet = _find_bbox_for_text(pages, shipper[:30])
            results.append(ExtractedFieldResult(
                field="shipper",
                raw_value=shipper,
                normalized_value=shipper.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or shipper,
            ))

        # 3. Consignee
        m = re.search(r"(?:Consignee)[:\s]+([^\n]+(?:\n[^\n]+){1,2})", full_text, re.IGNORECASE)
        if m:
            consignee = m.group(1).splitlines()[0].strip()
            page, bbox, snippet = _find_bbox_for_text(pages, consignee[:30])
            results.append(ExtractedFieldResult(
                field="consignee",
                raw_value=consignee,
                normalized_value=consignee.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or consignee,
            ))

        # 4. Notify Party
        m = re.search(r"(?:Notify\s+Party|Notify\s+Address)[:\s]+([^\n]+(?:\n[^\n]+){1,2})", full_text, re.IGNORECASE)
        if m:
            notify = m.group(1).splitlines()[0].strip()
            page, bbox, snippet = _find_bbox_for_text(pages, notify[:30])
            results.append(ExtractedFieldResult(
                field="notify_party",
                raw_value=notify,
                normalized_value=notify.upper(),
                confidence=0.88,
                page=page,
                bbox=bbox,
                evidence_text=snippet or notify,
            ))

        # 5. Vessel & Voyage
        m = re.search(r"(?:Ocean\s+Vessel|Vessel(?:\s+Name)?|Vessel\s*/\s*Voyage)[:\s]+([A-Za-z0-9\s\.\-]+?)(?:\s+(?:Voyage|Voy\.?|Voy\s+No\.?)\s*([A-Za-z0-9\-]+)|\n)", full_text, re.IGNORECASE)
        if m:
            vessel = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, vessel[:20])
            results.append(ExtractedFieldResult(
                field="vessel",
                raw_value=vessel,
                normalized_value=vessel.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or vessel,
            ))

        # 6. Port of Loading
        m = re.search(r"(?:Port\s+of\s+Loading|Loading\s+Port)[:\s]+([A-Za-z0-9\s,\-]+?)(?:\n|\s{3,})", full_text, re.IGNORECASE)
        if m:
            pol = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, pol[:20])
            results.append(ExtractedFieldResult(
                field="port_of_loading",
                raw_value=pol,
                normalized_value=pol.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or pol,
            ))

        # 7. Port of Discharge
        m = re.search(r"(?:Port\s+of\s+Discharge|Discharge\s+Port)[:\s]+([A-Za-z0-9\s,\-]+?)(?:\n|\s{3,})", full_text, re.IGNORECASE)
        if m:
            pod = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, pod[:20])
            results.append(ExtractedFieldResult(
                field="port_of_discharge",
                raw_value=pod,
                normalized_value=pod.upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or pod,
            ))

        # 8. Shipped on Board Date (UCP 600 Article 20)
        m = re.search(r"(?:Shipped\s+on\s+Board(?:\s+Date)?|On\s+Board\s+Date|Date\s+of\s+Issue)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", full_text, re.IGNORECASE)
        if m:
            sob_date = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, sob_date)
            results.append(ExtractedFieldResult(
                field="shipped_on_board_date",
                raw_value=sob_date,
                normalized_value=sob_date,
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        # 9. Clean on Board vs Claused notation (UCP 600 Article 27)
        claused_matches = []
        for pat in cls.CLAUSED_PATTERNS:
            found = re.findall(pat, full_text, re.IGNORECASE)
            if found:
                claused_matches.extend(found)
        is_clean = len(claused_matches) == 0
        has_clean_notation = bool(re.search(r"\b(?:clean\s+on\s+board|clean\s+bill\s+of\s+lading|apparent\s+good\s+order)\b", full_text, re.IGNORECASE))
        results.append(ExtractedFieldResult(
            field="clean_on_board_status",
            raw_value="CLEAN" if is_clean else f"CLAUSED: {', '.join(claused_matches)}",
            normalized_value="CLEAN" if is_clean else "CLAUSED",
            confidence=0.95 if has_clean_notation else 0.88,
            page=1,
            evidence_text="Clean on board notation found" if has_clean_notation else f"Claused notations: {claused_matches}",
            is_valid=is_clean,
        ))

        # 10. Number of Original B/Ls
        m = re.search(r"(?:Number\s+of\s+Originals?|No\.\s+of\s+Original\s+B/?Ls?)[:\s]+([0-9]\s*/\s*[0-9]|[A-Za-z]+\s*\([0-9]\)|[0-9]+)", full_text, re.IGNORECASE)
        if m:
            orig_no = m.group(1).strip()
            page, bbox, snippet = _find_bbox_for_text(pages, orig_no)
            results.append(ExtractedFieldResult(
                field="number_of_originals",
                raw_value=orig_no,
                normalized_value=orig_no.upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=m.group(0),
            ))

        return results
