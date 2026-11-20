"""Dedicated Letter of Credit Extractor supporting SWIFT MT700 tag parsing & bank narrative layouts."""
import re
from decimal import Decimal
from typing import List, Optional

from ..evidence import ExtractedFieldResult
from ..pdf_reader import PageData


def _find_bbox_for_text(pages: List[PageData], needle: str) -> tuple[int, Optional[list[float]], str]:
    """Find source page, bounding box and snippet for a matched text string."""
    if not needle:
        return 1, None, ""
    cleaned = needle.strip().lower()
    for p in pages:
        for b in p.blocks:
            b_text = b.get("text", "")
            if cleaned in b_text.lower():
                return p.page_number, b.get("bbox"), b_text[:200]
        # Check OCR boxes if present
        for ob in getattr(p, "ocr_boxes", []):
            if cleaned in ob.text.lower():
                return p.page_number, ob.bbox, ob.text
    return 1, None, needle[:150]


class LCExtractor:
    """Extracts structured fields from Letter of Credit documents."""

    SWIFT_TAG_PATTERN = re.compile(r"^:([0-9]{2}[A-Z]?):", re.MULTILINE)

    @classmethod
    def parse_swift_mt700(cls, full_text: str) -> dict[str, str]:
        """Parse structured SWIFT MT700 tags (:20:, :31C:, etc.) into dictionary."""
        tags: dict[str, str] = {}
        lines = full_text.splitlines()
        current_tag = None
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
    def extract(cls, pages: List[PageData]) -> List[ExtractedFieldResult]:
        full_text = "\n".join(p.text for p in pages)
        results: List[ExtractedFieldResult] = []

        swift_tags = cls.parse_swift_mt700(full_text)
        is_swift = len(swift_tags) >= 3

        # 1. LC Number (:20: or narrative)
        lc_number = ""
        evidence_text = ""
        if is_swift and "20" in swift_tags:
            lc_number = swift_tags["20"].strip()
            evidence_text = f":20:{lc_number}"
        else:
            m = re.search(r"(?:Doc(?:umentary)?\s+Credit\s+No\.?|L/?C\s+No\.?|Credit\s+Number)[:\s]+([A-Z0-9\-\/]{5,30})", full_text, re.IGNORECASE)
            if m:
                lc_number = m.group(1).strip()
                evidence_text = m.group(0)

        if lc_number:
            page, bbox, snippet = _find_bbox_for_text(pages, lc_number)
            results.append(ExtractedFieldResult(
                field="lc_number",
                raw_value=lc_number,
                normalized_value=re.sub(r"[^A-Za-z0-9\-]", "", lc_number).upper(),
                confidence=0.98 if is_swift else 0.90,
                page=page,
                bbox=bbox,
                evidence_text=evidence_text or snippet,
                extraction_method="swift_mt700" if is_swift else "heuristic",
            ))

        # 2. Date of Issue (:31C:)
        issue_date = ""
        if is_swift and "31C" in swift_tags:
            issue_date = swift_tags["31C"].strip()
        else:
            m = re.search(r"(?:Date\s+of\s+Issue|Issue\s+Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4})", full_text, re.IGNORECASE)
            if m:
                issue_date = m.group(1).strip()

        if issue_date:
            page, bbox, snippet = _find_bbox_for_text(pages, issue_date)
            # Parse SWIFT YYMMDD or standard format
            norm_date = issue_date
            if re.match(r"^[0-9]{6}$", issue_date):
                yy, mm, dd = issue_date[:2], issue_date[2:4], issue_date[4:6]
                norm_date = f"20{yy}-{mm}-{dd}"
            results.append(ExtractedFieldResult(
                field="issue_date",
                raw_value=issue_date,
                normalized_value=norm_date,
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Issue Date: {issue_date}",
            ))

        # 3. Expiry Date & Place (:31D:)
        expiry_raw = ""
        if is_swift and "31D" in swift_tags:
            expiry_raw = swift_tags["31D"].strip()
        else:
            m = re.search(r"(?:Date\s+of\s+Expiry|Expiry\s+Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4}[^\n]*)", full_text, re.IGNORECASE)
            if m:
                expiry_raw = m.group(1).strip()

        if expiry_raw:
            page, bbox, snippet = _find_bbox_for_text(pages, expiry_raw[:15])
            norm_expiry = expiry_raw
            m_swift = re.match(r"^([0-9]{6})(.*)$", expiry_raw)
            if m_swift:
                yy, mm, dd = m_swift.group(1)[:2], m_swift.group(1)[2:4], m_swift.group(1)[4:6]
                norm_expiry = f"20{yy}-{mm}-{dd}"
            results.append(ExtractedFieldResult(
                field="expiry_date",
                raw_value=expiry_raw,
                normalized_value=norm_expiry,
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=snippet or expiry_raw,
            ))

        # 4. Currency and Amount (:32B:)
        curr_amt_raw = ""
        if is_swift and "32B" in swift_tags:
            curr_amt_raw = swift_tags["32B"].strip()
        else:
            m = re.search(r"(?:Credit\s+Amount|Amount)[:\s]+([A-Z]{3})\s*([0-9\.,]+)", full_text, re.IGNORECASE)
            if m:
                curr_amt_raw = f"{m.group(1)}{m.group(2)}"

        if curr_amt_raw:
            m_parsed = re.match(r"^([A-Z]{3})\s*([0-9\.,]+)$", curr_amt_raw.replace(" ", ""))
            if m_parsed:
                curr = m_parsed.group(1).upper()
                amt_str = m_parsed.group(2)
                # In SWIFT MT700 tag :32B:, a comma is the standard decimal delimiter (e.g. 150000,00)
                if "," in amt_str and "." not in amt_str:
                    amt_str = amt_str.replace(",", ".")
                elif "," in amt_str and "." in amt_str:
                    amt_str = amt_str.replace(",", "")
                try:
                    amt_dec = Decimal(amt_str)
                except Exception:
                    amt_dec = None

                page, bbox, snippet = _find_bbox_for_text(pages, curr_amt_raw[:10])
                results.append(ExtractedFieldResult(
                    field="currency",
                    raw_value=curr,
                    normalized_value=curr,
                    confidence=0.98,
                    page=page,
                    bbox=bbox,
                    evidence_text=snippet or curr_amt_raw,
                ))
                if amt_dec is not None:
                    results.append(ExtractedFieldResult(
                        field="amount",
                        raw_value=str(amt_dec),
                        normalized_value=float(amt_dec),
                        confidence=0.98,
                        page=page,
                        bbox=bbox,
                        evidence_text=snippet or curr_amt_raw,
                    ))

        # 5. Tolerance (:39A:)
        if is_swift and "39A" in swift_tags:
            tol_raw = swift_tags["39A"].strip()
            page, bbox, snippet = _find_bbox_for_text(pages, tol_raw)
            results.append(ExtractedFieldResult(
                field="tolerance",
                raw_value=tol_raw,
                normalized_value=tol_raw,
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f":39A:{tol_raw}",
            ))

        # 6. Applicant (:50:)
        applicant_raw = ""
        if is_swift and "50" in swift_tags:
            applicant_raw = swift_tags["50"].strip()
        else:
            m = re.search(r"Applicant[:\s]+([^\n]+(?:\n[^\n]+){1,3})", full_text, re.IGNORECASE)
            if m:
                applicant_raw = m.group(1).strip()

        if applicant_raw:
            page, bbox, snippet = _find_bbox_for_text(pages, applicant_raw.splitlines()[0])
            first_line = applicant_raw.splitlines()[0].strip()
            results.append(ExtractedFieldResult(
                field="applicant",
                raw_value=first_line,
                normalized_value=re.sub(r"\s+", " ", first_line).upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or applicant_raw[:150],
            ))

        # 7. Beneficiary (:59:)
        beneficiary_raw = ""
        if is_swift and "59" in swift_tags:
            beneficiary_raw = swift_tags["59"].strip()
        else:
            m = re.search(r"Beneficiary[:\s]+([^\n]+(?:\n[^\n]+){1,3})", full_text, re.IGNORECASE)
            if m:
                beneficiary_raw = m.group(1).strip()

        if beneficiary_raw:
            page, bbox, snippet = _find_bbox_for_text(pages, beneficiary_raw.splitlines()[0])
            first_line = beneficiary_raw.splitlines()[0].strip()
            results.append(ExtractedFieldResult(
                field="beneficiary",
                raw_value=first_line,
                normalized_value=re.sub(r"\s+", " ", first_line).upper(),
                confidence=0.92,
                page=page,
                bbox=bbox,
                evidence_text=snippet or beneficiary_raw[:150],
            ))

        # 8. Latest Shipment Date (:44C:)
        ship_date = ""
        if is_swift and "44C" in swift_tags:
            ship_date = swift_tags["44C"].strip()
        else:
            m = re.search(r"(?:Latest\s+Date\s+of\s+Shipment|Latest\s+Shipment\s+Date)[:\s]+([0-9]{2,4}[\-\/\.][0-9]{1,2}[\-\/\.][0-9]{2,4})", full_text, re.IGNORECASE)
            if m:
                ship_date = m.group(1).strip()

        if ship_date:
            page, bbox, snippet = _find_bbox_for_text(pages, ship_date)
            norm_ship = ship_date
            if re.match(r"^[0-9]{6}$", ship_date):
                yy, mm, dd = ship_date[:2], ship_date[2:4], ship_date[4:6]
                norm_ship = f"20{yy}-{mm}-{dd}"
            results.append(ExtractedFieldResult(
                field="latest_shipment_date",
                raw_value=ship_date,
                normalized_value=norm_ship,
                confidence=0.95,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Latest Shipment: {ship_date}",
            ))

        # 9. Ports (:44E: Port of Loading, :44F: Port of Discharge)
        pol = swift_tags.get("44E", "")
        if not pol:
            m = re.search(r"(?:Port\s+of\s+Loading|Airport\s+of\s+Departure)[:\s]+([^\n,]+)", full_text, re.IGNORECASE)
            if m:
                pol = m.group(1).strip()
        if pol:
            page, bbox, snippet = _find_bbox_for_text(pages, pol)
            results.append(ExtractedFieldResult(
                field="port_of_loading",
                raw_value=pol,
                normalized_value=pol.strip().upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Port of Loading: {pol}",
            ))

        pod = swift_tags.get("44F", "")
        if not pod:
            m = re.search(r"(?:Port\s+of\s+Discharge|Airport\s+of\s+Destination)[:\s]+([^\n,]+)", full_text, re.IGNORECASE)
            if m:
                pod = m.group(1).strip()
        if pod:
            page, bbox, snippet = _find_bbox_for_text(pages, pod)
            results.append(ExtractedFieldResult(
                field="port_of_discharge",
                raw_value=pod,
                normalized_value=pod.strip().upper(),
                confidence=0.90,
                page=page,
                bbox=bbox,
                evidence_text=snippet or f"Port of Discharge: {pod}",
            ))

        # 10. Goods Description (:45A:)
        goods = swift_tags.get("45A", "")
        if not goods:
            m = re.search(r"(?:Description\s+of\s+Goods|Goods\s+Description)[:\s]+([^\n]+(?:\n[^\n]+){1,5})", full_text, re.IGNORECASE)
            if m:
                goods = m.group(1).strip()
        if goods:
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

        return results
