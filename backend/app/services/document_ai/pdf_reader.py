"""Native PyMuPDF spatial reader with per-page scanned detection, table recognition, and OCR fallback."""
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import List

import pymupdf
from PIL import Image

from ...config import get_settings
from .ocr_engine import OCRBox, get_ocr_engine


@dataclass
class ExtractedTable:
    page_number: int
    bbox: list[float]
    rows: list[list[str]]
    headers: list[str]


@dataclass
class PageData:
    page_number: int
    text: str
    blocks: list[dict] = field(default_factory=list)
    words: list[dict] = field(default_factory=list)
    tables: list[ExtractedTable] = field(default_factory=list)
    is_scanned: bool = False
    extraction_method: str = "pymupdf_text"
    ocr_boxes: list[OCRBox] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0


class PDFReader:
    """Production PDF Reader combining native PyMuPDF spatial extraction and RapidOCR fallback."""

    def __init__(self, ocr_engine_name: str = "rapidocr"):
        self.ocr_engine_name = ocr_engine_name

    def inspect_file(self, file_path: str | Path) -> dict:
        """Inspect PDF basic metadata, page count, and scanned estimate."""
        doc = pymupdf.open(str(file_path))
        try:
            if doc.needs_pass or doc.is_encrypted:
                raise ValueError("Password-protected PDFs are not accepted")
            total_pages = len(doc)
            if total_pages < 1:
                raise ValueError("PDF has no pages")
            max_pages = get_settings().MAX_PAGES
            if max_pages and total_pages > max_pages:
                raise ValueError(f"PDF exceeds the {max_pages}-page limit.")
            total_chars = 0
            scanned_pages = 0

            for page in doc:
                text = page.get_text("text").strip()
                chars = len(text)
                total_chars += chars
                if chars < 40:
                    scanned_pages += 1

            return {
                "page_count": total_pages,
                "text_chars": total_chars,
                "scanned_pages": scanned_pages,
                "is_scanned": (scanned_pages == total_pages) or (total_chars < 50),
            }
        finally:
            doc.close()

    def read_document(self, file_path: str | Path, run_ocr_if_scanned: bool = True) -> List[PageData]:
        """
        Extract structured page data from PDF.
        Performs per-page inspection:
        - If page has native text (>= 40 chars), uses PyMuPDF blocks, words, and find_tables().
        - If page is scanned (< 40 chars), renders page pixmap and runs RapidOCR.
        """
        doc = pymupdf.open(str(file_path))
        pages_out: List[PageData] = []
        ocr_engine = None

        try:
            for idx, page in enumerate(doc, start=1):
                rect = page.rect
                raw_text = page.get_text("text") or ""
                stripped = raw_text.strip()
                is_scanned = len(stripped) < 40

                # Native spatial extraction
                blocks_raw = page.get_text("blocks") or []
                blocks = [
                    {
                        "bbox": [round(b[0], 2), round(b[1], 2), round(b[2], 2), round(b[3], 2)],
                        "text": b[4].strip() if len(b) > 4 else "",
                        "type": b[5] if len(b) > 5 else 0,
                    }
                    for b in blocks_raw
                    if len(b) > 4 and str(b[4]).strip()
                ]

                # Native word extraction
                words_raw = page.get_text("words") or []
                words = [
                    {
                        "bbox": [round(w[0], 2), round(w[1], 2), round(w[2], 2), round(w[3], 2)],
                        "word": w[4],
                        "block_no": w[5],
                        "line_no": w[6],
                    }
                    for w in words_raw
                    if len(w) > 4
                ]

                # Native Table Extraction (PyMuPDF find_tables)
                extracted_tables: List[ExtractedTable] = []
                try:
                    tabs = page.find_tables()
                    for t in tabs:
                        rows = t.extract()
                        if rows and len(rows) > 1:
                            headers = [str(cell or "").strip() for cell in rows[0]]
                            extracted_tables.append(
                                ExtractedTable(
                                    page_number=idx,
                                    bbox=[round(t.bbox[0], 2), round(t.bbox[1], 2), round(t.bbox[2], 2), round(t.bbox[3], 2)],
                                    rows=rows,
                                    headers=headers,
                                )
                            )
                except Exception:  # nosec B110
                    pass

                page_data = PageData(
                    page_number=idx,
                    text=raw_text,
                    blocks=blocks,
                    words=words,
                    tables=extracted_tables,
                    is_scanned=is_scanned,
                    extraction_method="pymupdf_text",
                    width=round(rect.width, 2),
                    height=round(rect.height, 2),
                )

                # Fallback to OCR if scanned and requested
                if is_scanned and run_ocr_if_scanned:
                    try:
                        if ocr_engine is None:
                            ocr_engine = get_ocr_engine(self.ocr_engine_name)

                        # Render page at 200 DPI for high-accuracy OCR
                        pix = page.get_pixmap(dpi=200)
                        img = Image.open(BytesIO(pix.tobytes("png")))
                        ocr_boxes = ocr_engine.process_image(img, page_number=idx)

                        if ocr_boxes:
                            ocr_text = "\n".join(b.text for b in ocr_boxes)
                            page_data.text = ocr_text
                            page_data.extraction_method = ocr_boxes[0].engine_name
                            page_data.ocr_boxes = ocr_boxes
                            # Convert OCR boxes to spatial blocks format
                            page_data.blocks = [
                                {"bbox": b.bbox, "text": b.text, "confidence": b.confidence}
                                for b in ocr_boxes
                            ]
                    except Exception:
                        page_data.extraction_method = "ocr_error_fallback"

                pages_out.append(page_data)

            return pages_out
        finally:
            doc.close()
