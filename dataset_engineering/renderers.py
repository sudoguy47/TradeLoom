"""Multi-layout synthetic trade document renderers (text, ReportLab PDF -> PyMuPDF blocks, OCR noise)."""
from __future__ import annotations

import os
import random
import sys
import tempfile
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.document_ai.pdf_reader import PageData, PDFReader  # noqa: E402

from .catalog import (  # noqa: E402
    PresentationScenario,
    format_amount_variant,
    format_currency_prefix,
    format_date_variant,
    inject_ocr_noise,
)


@dataclass
class RenderedDocument:
    doc_type: str
    filename: str
    pages: List[PageData]
    source_type: str  # digital_pdf_text | ocr_text | ocr_spatial_blocks
    ground_truth_schema: Dict[str, Any]  # Canonical Pydantic schema dict
    surface_values: Dict[str, str]  # Raw surface strings as printed in document
    ocr_noisy_fields: set[str] = field(default_factory=set)
    omitted_fields: set[str] = field(default_factory=set)
    ambiguous_fields: Dict[str, str] = field(default_factory=dict)


def _render_reportlab_pdf(sections: List[Tuple[str, List[Tuple[str, str]]]], title: str, template_id: str) -> bytes:
    """Render a multi-page realistic PDF with ReportLab and return PDF bytes."""
    from io import BytesIO

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    y = h - 20 * mm

    def draw_header(page_title: str) -> float:
        cur_y = h - 20 * mm
        c.setFont("Helvetica-Bold", 14)
        c.drawString(18 * mm, cur_y, page_title)
        cur_y -= 5 * mm
        c.setLineWidth(1.0)
        c.line(18 * mm, cur_y, w - 18 * mm, cur_y)
        return cur_y - 8 * mm

    y = draw_header(title)
    is_two_col = template_id in ("T2_TABULAR_MODERN", "T6_COMPACT_DENSE", "T10_CORPORATE_BANK_FORM")
    label_x = 18 * mm
    val_x = 64 * mm if not is_two_col else 60 * mm

    for sec_idx, (sec_name, rows) in enumerate(sections):
        if sec_idx > 0 and template_id in ("T3_MULTIPAGE_PORTAL", "T9_MULTIPAGE_OCR_DEGRADED") and y < h * 0.55:
            c.showPage()
            y = draw_header(f"{title} (Continued)")

        if sec_name:
            if y < 35 * mm:
                c.showPage()
                y = draw_header(f"{title} (Continued)")
            c.setFont("Helvetica-Bold", 10)
            c.drawString(label_x, y, sec_name)
            y -= 6 * mm

        for lbl, val in rows:
            if y < 28 * mm:
                c.showPage()
                y = draw_header(f"{title} (Continued)")
            c.setFont("Helvetica-Bold", 9)
            line_prefix = f"{lbl}: " if lbl else ""
            c.drawString(label_x, y, line_prefix)
            c.setFont("Helvetica", 9)
            text = str(val)
            max_chars = 66
            first_line = True
            while text:
                if len(text) <= max_chars:
                    chunk, text = text, ""
                else:
                    cut = text[:max_chars].rsplit(" ", 1)[0]
                    if not cut:
                        cut = text[:max_chars]
                    chunk = cut
                    text = text[len(cut):].lstrip()
                c.drawString(val_x if first_line else val_x, y, chunk)
                first_line = False
                y -= 4.8 * mm
                if y < 24 * mm and text:
                    c.showPage()
                    y = draw_header(f"{title} (Continued)")
                    c.setFont("Helvetica", 9)
            y -= 1.2 * mm

    c.save()
    return buf.getvalue()


def _pdf_bytes_to_pages(pdf_bytes: bytes) -> List[PageData]:
    reader = PDFReader()
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    try:
        os.close(fd)
        Path(tmp_path).write_bytes(pdf_bytes)
        return reader.read_document(tmp_path, run_ocr_if_scanned=False)
    finally:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass


def _pick_format_styles(template_id: str, rng: random.Random) -> Tuple[str, str, str]:
    if template_id == "T1_SWIFT_CLASSIC":
        return "swift", "swift", "plain"
    if template_id in ("T5_EUROPEAN_STYLE", "T8_BILINGUAL_FREIGHT_STYLE"):
        return rng.choice(["dmy_slash", "dmy_dash"]), "eu", rng.choice(["plain", "symbol"])
    if template_id == "T7_SOUTH_ASIAN_EXPORT":
        return rng.choice(["dmy_slash", "narrative_dmy"]), "south_asian", rng.choice(["plain", "us_dollar"])
    return rng.choice(["iso", "narrative_dmy", "narrative_mdy", "short_mon"]), "us", rng.choice(["plain", "symbol", "us_dollar"])


def _apply_ocr_to_pages(
    pages: List[PageData],
    rng: random.Random,
    severity: str = "mild",
) -> Tuple[List[PageData], List[str]]:
    """Apply OCR noise uniformly to both page.text and page.blocks so spatial grounding remains exact."""
    noisy_pages: List[PageData] = []
    perturbed_snippets: List[str] = []
    for p in pages:
        new_blocks = []
        block_texts = []
        for b in p.blocks:
            orig_t = b.get("text", "")
            noisy_t = inject_ocr_noise(orig_t, rng, severity=severity)
            if noisy_t != orig_t:
                perturbed_snippets.append(noisy_t)
            nb = dict(b)
            nb["text"] = noisy_t
            new_blocks.append(nb)
            block_texts.append(noisy_t)
        new_text = "\n".join(block_texts) if block_texts else inject_ocr_noise(p.text, rng, severity=severity)
        noisy_pages.append(
            PageData(
                page_number=p.page_number,
                text=new_text,
                blocks=new_blocks,
                tables=p.tables,
                is_scanned=True,
                extraction_method="rapidocr_onnx",
                width=p.width,
                height=p.height,
            )
        )
    return noisy_pages, perturbed_snippets


def _build_lc(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, amt_style, curr_style = _pick_format_styles(sc.template_id, rng)
    is_swift = sc.template_id in ("T1_SWIFT_CLASSIC", "T6_COMPACT_DENSE")

    issue_raw = format_date_variant(sc.issue_date, "swift" if is_swift else date_style)
    exp_raw = format_date_variant(sc.expiry_date, "swift" if is_swift else date_style)
    ship_raw = format_date_variant(sc.latest_shipment_date, "swift" if is_swift else date_style)
    amt_raw = format_amount_variant(sc.lc_amount, "swift" if is_swift else amt_style)
    curr_pref = format_currency_prefix(sc.currency, "plain" if is_swift else curr_style)
    amt_display = f"{sc.currency} {amt_raw}" if is_swift else f"{curr_pref}{amt_raw}"

    tol_raw = sc.tolerance_str if not is_swift else (f"{int(sc.tolerance_pct):02d}/{int(sc.tolerance_pct):02d}")
    req_docs = (
        "SIGNED COMMERCIAL INVOICE IN TRIPLICATE; FULL SET 3/3 CLEAN ON BOARD OCEAN BILL OF LADING "
        "MADE OUT TO ORDER OF ISSUING BANK MARKED FREIGHT PREPAID; PACKING LIST IN TRIPLICATE; "
        "CERTIFICATE OF ORIGIN ISSUED BY CHAMBER OF COMMERCE; MARINE INSURANCE CERTIFICATE FOR 110% CIF VALUE; "
        "PRE-SHIPMENT INSPECTION CERTIFICATE."
    )
    add_cond = "ALL DOCUMENTS MUST MENTION LC NUMBER. THIRD PARTY DOCUMENTS EXCEPT INVOICE ACCEPTABLE."
    qty_raw = f"{int(sc.quantity):,} {sc.unit}"
    ins_cond = "110% OF INVOICE CIF VALUE COVERING ALL RISKS ICC(A)"

    gt: Dict[str, Any] = {
        "lc_number": sc.lc_number,
        "issue_date": sc.issue_date.isoformat(),
        "expiry_date": sc.expiry_date.isoformat(),
        "expiry_place": sc.expiry_place,
        "currency": sc.currency,
        "amount": str(sc.lc_amount.quantize(Decimal("0.01"))),
        "tolerance": tol_raw,
        "tolerance_plus": str(sc.tolerance_pct),
        "tolerance_minus": str(sc.tolerance_pct),
        "quantity": qty_raw,
        "applicant": f"{sc.applicant}, {sc.applicant_addr}",
        "beneficiary": f"{sc.beneficiary}, {sc.beneficiary_addr}",
        "issuing_bank": sc.issuing_bank,
        "advising_bank": sc.advising_bank,
        "port_of_loading": sc.port_of_loading,
        "port_of_discharge": sc.port_of_discharge,
        "latest_shipment_date": sc.latest_shipment_date.isoformat(),
        "partial_shipments": sc.partial_shipments,
        "transhipment": sc.transhipment,
        "incoterms": f"{sc.incoterm} {sc.port_of_discharge.split(',')[0]}",
        "goods_description": sc.goods_description,
        "required_documents": req_docs,
        "documents_required": "",
        "additional_conditions": add_cond,
        "country_of_origin": sc.country_of_origin,
        "insurance_conditions": ins_cond,
    }

    surface = {
        "lc_number": sc.lc_number,
        "issue_date": issue_raw,
        "expiry_date": exp_raw,
        "expiry_place": sc.expiry_place,
        "currency": sc.currency if is_swift else curr_pref.strip(),
        "amount": amt_display,
        "tolerance": tol_raw,
        "tolerance_plus": tol_raw,
        "tolerance_minus": tol_raw,
        "quantity": qty_raw,
        "applicant": gt["applicant"],
        "beneficiary": gt["beneficiary"],
        "issuing_bank": sc.issuing_bank,
        "advising_bank": sc.advising_bank,
        "port_of_loading": sc.port_of_loading,
        "port_of_discharge": sc.port_of_discharge,
        "latest_shipment_date": ship_raw,
        "partial_shipments": sc.partial_shipments,
        "transhipment": sc.transhipment,
        "incoterms": gt["incoterms"],
        "goods_description": sc.goods_description,
        "required_documents": req_docs,
        "additional_conditions": add_cond,
        "country_of_origin": sc.country_of_origin,
        "insurance_conditions": ins_cond,
    }

    for f in omit_fields:
        if f in ("issue_date", "expiry_date", "expiry_place", "amount", "tolerance", "tolerance_plus", "tolerance_minus",
                 "quantity", "latest_shipment_date", "partial_shipments", "transhipment", "incoterms",
                 "country_of_origin", "insurance_conditions"):
            gt[f] = None
        else:
            gt[f] = ""
        surface.pop(f, None)
    if "amount" in omit_fields and "currency" not in omit_fields:
        # Ensure currency is explicitly omitted if amount tag was the sole currency carrier, or print Currency line
        surface["currency"] = sc.currency

    if is_swift:
        swift_lines = [
            "SWIFT MT700 ISSUE OF A DOCUMENTARY CREDIT",
            f":20:{surface['lc_number']}" if "lc_number" in surface else "",
            f":31C:{surface['issue_date']}" if "issue_date" in surface else "",
            (f":31D:{surface['expiry_date']} {surface.get('expiry_place', '')}".strip() if "expiry_date" in surface else (f"Expiry Place: {surface['expiry_place']}" if "expiry_place" in surface else "")),
            f":52A:{surface['issuing_bank']}" if "issuing_bank" in surface else "",
            f":57A:{surface['advising_bank']}" if "advising_bank" in surface else "",
            f":50:{surface['applicant']}" if "applicant" in surface else "",
            f":59:{surface['beneficiary']}" if "beneficiary" in surface else "",
            (f":32B:{surface['amount']}" if "amount" in surface else (f"Currency: {surface['currency']}" if "currency" in surface else "")),
            f":39A:{surface['tolerance']}" if "tolerance" in surface else "",
            f":43P:{surface['partial_shipments']}" if "partial_shipments" in surface else "",
            f":43T:{surface['transhipment']}" if "transhipment" in surface else "",
            f":44E:{surface['port_of_loading']}" if "port_of_loading" in surface else "",
            f":44F:{surface['port_of_discharge']}" if "port_of_discharge" in surface else "",
            f":44C:{surface['latest_shipment_date']}" if "latest_shipment_date" in surface else "",
            f":45A:{surface['goods_description']}" if "goods_description" in surface else "",
            f"Quantity: {surface['quantity']}" if "quantity" in surface else "",
            f"Incoterms: {surface['incoterms']}" if "incoterms" in surface else "",
            f"Country of Origin: {surface['country_of_origin']}" if "country_of_origin" in surface else "",
            f":46A:{surface['required_documents']}" if "required_documents" in surface else "",
            f":47A:{surface['additional_conditions']}" if "additional_conditions" in surface else "",
            f"Insurance Conditions: {surface['insurance_conditions']}" if "insurance_conditions" in surface else "",
        ]
        swift_lines = [ln for ln in swift_lines if ln]
        rows = [("", ln) for ln in swift_lines]
        pdf_bytes = _render_reportlab_pdf([("MT700 MESSAGE", rows)], "IRREVOCABLE DOCUMENTARY CREDIT (MT700)", sc.template_id)
    else:
        sec1 = [(k, v) for k, v in [
            ("Documentary Credit No", surface.get("lc_number")),
            ("Date of Issue", surface.get("issue_date")),
            ("Date and Place of Expiry", f"{surface.get('expiry_date', '')} {surface.get('expiry_place', '')}".strip() or None),
            ("Issuing Bank", surface.get("issuing_bank")),
            ("Advising Bank", surface.get("advising_bank")),
            ("Applicant", surface.get("applicant")),
            ("Beneficiary", surface.get("beneficiary")),
        ] if v]
        sec2 = [(k, v) for k, v in [
            ("Credit Amount", surface.get("amount")),
            ("Tolerance", surface.get("tolerance")),
            ("Quantity", surface.get("quantity")),
            ("Incoterms", surface.get("incoterms")),
            ("Port of Loading", surface.get("port_of_loading")),
            ("Port of Discharge", surface.get("port_of_discharge")),
            ("Latest Shipment Date", surface.get("latest_shipment_date")),
            ("Partial Shipments", surface.get("partial_shipments")),
            ("Transhipment", surface.get("transhipment")),
        ] if v]
        sec3 = [(k, v) for k, v in [
            ("Description of Goods", surface.get("goods_description")),
            ("Country of Origin", surface.get("country_of_origin")),
            ("Documents Required", surface.get("required_documents")),
            ("Additional Conditions", surface.get("additional_conditions")),
            ("Insurance Conditions", surface.get("insurance_conditions")),
        ] if v]
        pdf_bytes = _render_reportlab_pdf(
            [("CREDIT HEADER", sec1), ("FINANCIAL & SHIPMENT TERMS", sec2), ("GOODS & DOCUMENTARY CONDITIONS", sec3)],
            "IRREVOCABLE LETTER OF CREDIT",
            sc.template_id,
        )

    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        for k, v in surface.items():
            full_t = "\n".join(p.text for p in pages)
            if v not in full_t:
                noisy_fields.add(k)
    return RenderedDocument(
        doc_type="lc",
        filename=f"LC_{sc.lc_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_invoice(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, amt_style, curr_style = _pick_format_styles(sc.template_id, rng)
    inv_date_raw = format_date_variant(sc.invoice_date, date_style)
    curr_pref = format_currency_prefix(sc.invoice_currency, curr_style)
    up_raw = f"{curr_pref}{format_amount_variant(sc.invoice_unit_price, amt_style)}"
    tot_raw = f"{curr_pref}{format_amount_variant(sc.invoice_total_amount, amt_style)}"
    qty_raw = f"{int(sc.invoice_quantity):,} {sc.unit}"

    gt: Dict[str, Any] = {
        "invoice_number": sc.invoice_number,
        "invoice_date": sc.invoice_date.isoformat(),
        "exporter": sc.invoice_exporter,
        "buyer": sc.invoice_buyer,
        "lc_reference": sc.lc_number,
        "po_reference": sc.po_reference,
        "country_of_origin": sc.invoice_country_of_origin,
        "incoterms": f"{sc.incoterm} {sc.port_of_discharge.split(',')[0]}",
        "currency": sc.invoice_currency,
        "goods_description": sc.invoice_goods_description,
        "quantity": qty_raw,
        "unit_price": str(sc.invoice_unit_price.quantize(Decimal("0.01"))),
        "total_amount": str(sc.invoice_total_amount.quantize(Decimal("0.01"))),
        "subtotal": str(sc.invoice_total_amount.quantize(Decimal("0.01"))),
        "freight": None,
        "insurance": None,
        "discount": None,
        "tax": None,
        "total_quantity": str(sc.invoice_quantity),
        "quantity_unit": sc.unit,
        "gross_weight": f"{sc.pl_gross_weight} KGS",
        "net_weight": f"{sc.pl_net_weight} KGS",
        "line_items": [
            {
                "item_number": "1",
                "description": sc.invoice_goods_description,
                "hs_code": sc.hs_code,
                "quantity": str(sc.invoice_quantity),
                "unit": sc.unit,
                "unit_price": str(sc.invoice_unit_price.quantize(Decimal("0.01"))),
                "total_amount": str(sc.invoice_total_amount.quantize(Decimal("0.01"))),
            }
        ],
    }

    surface = {
        "invoice_number": sc.invoice_number,
        "invoice_date": inv_date_raw,
        "exporter": sc.invoice_exporter,
        "buyer": sc.invoice_buyer,
        "lc_reference": sc.lc_number,
        "po_reference": sc.po_reference,
        "country_of_origin": sc.invoice_country_of_origin,
        "incoterms": gt["incoterms"],
        "currency": curr_pref.strip(),
        "goods_description": sc.invoice_goods_description,
        "quantity": qty_raw,
        "unit_price": up_raw,
        "total_amount": tot_raw,
        "subtotal": tot_raw,
        "gross_weight": gt["gross_weight"],
        "net_weight": gt["net_weight"],
    }

    for f in omit_fields:
        if f in ("invoice_date", "quantity", "unit_price", "total_amount", "subtotal", "total_quantity", "gross_weight", "net_weight"):
            gt[f] = None
        elif f == "line_items":
            gt[f] = []
        else:
            gt[f] = ""
        surface.pop(f, None)

    sec1 = [(k, v) for k, v in [
        ("Commercial Invoice No", surface.get("invoice_number")),
        ("Invoice Date", surface.get("invoice_date")),
        ("LC Reference", surface.get("lc_reference")),
        ("Purchase Order No", surface.get("po_reference")),
        ("Exporter / Seller", surface.get("exporter")),
        ("Buyer / Applicant", surface.get("buyer")),
    ] if v]
    sec2 = [(k, v) for k, v in [
        ("Description of Goods", surface.get("goods_description")),
        ("Quantity", surface.get("quantity")),
        ("Unit Price", surface.get("unit_price")),
        ("Subtotal", surface.get("subtotal")),
        ("Total Amount", surface.get("total_amount")),
        ("Currency", surface.get("currency")),
        ("Incoterms", surface.get("incoterms")),
        ("Country of Origin", surface.get("country_of_origin")),
        ("Gross Weight", surface.get("gross_weight")),
        ("Net Weight", surface.get("net_weight")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("INVOICE DETAILS", sec1), ("LINE ITEMS & TOTALS", sec2)], "COMMERCIAL INVOICE", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="commercial_invoice",
        filename=f"Commercial_Invoice_{sc.invoice_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_packing_list(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, _, _ = _pick_format_styles(sc.template_id, rng)
    pl_date_raw = format_date_variant(sc.pl_date, date_style)
    qty_raw = f"{int(sc.pl_quantity):,} {sc.unit}"
    gw_raw = f"{sc.pl_gross_weight:,.2f} KGS"
    nw_raw = f"{sc.pl_net_weight:,.2f} KGS"

    gt: Dict[str, Any] = {
        "packing_list_number": sc.pl_number,
        "packing_list_date": sc.pl_date.isoformat(),
        "exporter": sc.beneficiary,
        "buyer": sc.applicant,
        "lc_reference": sc.lc_number,
        "invoice_reference": sc.invoice_number,
        "goods_description": sc.pl_goods_description,
        "total_packages": sc.pl_cartons,
        "total_cartons": sc.pl_cartons,
        "total_quantity": qty_raw,
        "quantity_unit": sc.unit,
        "gross_weight": gw_raw,
        "net_weight": nw_raw,
        "measurement": sc.pl_measurement,
        "marks_and_numbers": sc.marks_and_numbers,
        "container_numbers": [],
        "seal_numbers": [],
        "items": [],
    }
    surface = {
        "packing_list_number": sc.pl_number,
        "packing_list_date": pl_date_raw,
        "exporter": sc.beneficiary,
        "buyer": sc.applicant,
        "lc_reference": sc.lc_number,
        "invoice_reference": sc.invoice_number,
        "goods_description": sc.pl_goods_description,
        "total_packages": f"{sc.pl_cartons} CTNS",
        "total_cartons": str(sc.pl_cartons),
        "total_quantity": qty_raw,
        "gross_weight": gw_raw,
        "net_weight": nw_raw,
        "measurement": sc.pl_measurement,
        "marks_and_numbers": sc.marks_and_numbers,
    }

    for f in omit_fields:
        if f in ("packing_list_date", "total_packages", "total_cartons", "total_quantity", "gross_weight", "net_weight", "measurement"):
            gt[f] = None
        else:
            gt[f] = ""
        surface.pop(f, None)

    rows = [(k, v) for k, v in [
        ("Packing List No", surface.get("packing_list_number")),
        ("Packing List Date", surface.get("packing_list_date")),
        ("LC Reference", surface.get("lc_reference")),
        ("Invoice No", surface.get("invoice_reference")),
        ("Exporter", surface.get("exporter")),
        ("Buyer", surface.get("buyer")),
        ("Description of Goods", surface.get("goods_description")),
        ("Total Quantity", surface.get("total_quantity")),
        ("Total Cartons", surface.get("total_cartons")),
        ("Total Packages", surface.get("total_packages")),
        ("Gross Weight", surface.get("gross_weight")),
        ("Net Weight", surface.get("net_weight")),
        ("Measurement", surface.get("measurement")),
        ("Marks & Numbers", surface.get("marks_and_numbers")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("PACKING SPECIFICATION", rows)], "PACKING LIST", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="packing_list",
        filename=f"Packing_List_{sc.pl_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_bol(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, _, _ = _pick_format_styles(sc.template_id, rng)
    ob_raw = format_date_variant(sc.bl_onboard_date, date_style)
    pol = sc.injected_notes.get("bl_port_of_loading_override", sc.port_of_loading)
    clean_phrase = "CLEAN ON BOARD" if sc.is_clean_on_board else f"CLAUSED: {'; '.join(sc.bl_clauses)}"
    gw_raw = f"{sc.pl_gross_weight:,.2f} KGS"

    gt: Dict[str, Any] = {
        "bl_number": sc.bl_number,
        "lc_reference": sc.lc_number,
        "shipper": sc.beneficiary,
        "consignee": f"TO ORDER OF {sc.issuing_bank}",
        "notify_party": f"{sc.applicant}, {sc.applicant_addr}",
        "carrier": sc.carrier,
        "vessel": sc.vessel,
        "voyage_number": sc.voyage_number,
        "port_of_loading": pol,
        "port_of_discharge": sc.port_of_discharge,
        "place_of_receipt": pol,
        "place_of_delivery": sc.port_of_discharge,
        "shipped_on_board_date": sc.bl_onboard_date.isoformat(),
        "freight_terms": sc.freight_terms,
        "number_of_originals": sc.number_of_originals,
        "clean_on_board_status": sc.clean_on_board_status,
        "is_clean_on_board": sc.is_clean_on_board,
        "clauses": list(sc.bl_clauses),
        "total_packages": f"{sc.pl_cartons} CTNS",
        "gross_weight": gw_raw,
        "measurement": sc.pl_measurement,
        "container_numbers": [],
        "seal_numbers": [],
        "marks_and_numbers": sc.marks_and_numbers,
        "goods_description": sc.goods_description,
    }
    surface = {
        "bl_number": sc.bl_number,
        "lc_reference": sc.lc_number,
        "shipper": sc.beneficiary,
        "consignee": gt["consignee"],
        "notify_party": gt["notify_party"],
        "carrier": sc.carrier,
        "vessel": sc.vessel,
        "voyage_number": sc.voyage_number,
        "port_of_loading": pol,
        "port_of_discharge": sc.port_of_discharge,
        "place_of_receipt": pol,
        "place_of_delivery": sc.port_of_discharge,
        "shipped_on_board_date": ob_raw,
        "freight_terms": sc.freight_terms,
        "number_of_originals": sc.number_of_originals,
        "clean_on_board_status": clean_phrase,
        "total_packages": gt["total_packages"],
        "gross_weight": gw_raw,
        "measurement": sc.pl_measurement,
        "marks_and_numbers": sc.marks_and_numbers,
        "goods_description": sc.goods_description,
    }

    for f in omit_fields:
        if f in ("place_of_receipt", "place_of_delivery", "shipped_on_board_date", "is_clean_on_board", "total_packages", "gross_weight", "measurement"):
            gt[f] = None
        elif f in ("clauses", "container_numbers", "seal_numbers"):
            gt[f] = []
        else:
            gt[f] = ""
        surface.pop(f, None)

    sec1 = [(k, v) for k, v in [
        ("B/L No", surface.get("bl_number")),
        ("LC Reference", surface.get("lc_reference")),
        ("Carrier", surface.get("carrier")),
        ("Shipper", surface.get("shipper")),
        ("Consignee", surface.get("consignee")),
        ("Notify Party", surface.get("notify_party")),
    ] if v]
    sec2 = [(k, v) for k, v in [
        ("Ocean Vessel", surface.get("vessel")),
        ("Voyage No", surface.get("voyage_number")),
        ("Place of Receipt", surface.get("place_of_receipt")),
        ("Port of Loading", surface.get("port_of_loading")),
        ("Port of Discharge", surface.get("port_of_discharge")),
        ("Place of Delivery", surface.get("place_of_delivery")),
        ("Shipped on Board Date", surface.get("shipped_on_board_date")),
        ("On Board Notation", surface.get("clean_on_board_status")),
        ("Freight Terms", surface.get("freight_terms")),
        ("Number of Originals", surface.get("number_of_originals")),
        ("Total Packages", surface.get("total_packages")),
        ("Gross Weight", surface.get("gross_weight")),
        ("Measurement", surface.get("measurement")),
        ("Marks & Numbers", surface.get("marks_and_numbers")),
        ("Description of Goods", surface.get("goods_description")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("PARTIES & REFERENCE", sec1), ("VOYAGE & CARGO PARTICULARS", sec2)], "OCEAN BILL OF LADING", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="bill_of_lading",
        filename=f"Bill_of_Lading_{sc.bl_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_coo(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, _, _ = _pick_format_styles(sc.template_id, rng)
    dt_raw = format_date_variant(sc.coo_date, date_style)
    qty_raw = f"{int(sc.quantity):,} {sc.unit}"
    gw_raw = f"{sc.pl_gross_weight:,.2f} KGS"

    gt: Dict[str, Any] = {
        "certificate_number": sc.coo_number,
        "lc_reference": sc.lc_number,
        "exporter": sc.beneficiary,
        "consignee": sc.applicant,
        "country_of_origin": sc.coo_country_of_origin,
        "country_of_destination": sc.country_of_destination,
        "issuing_authority": sc.coo_issuing_authority,
        "issue_date": sc.coo_date.isoformat(),
        "goods_description": sc.goods_description,
        "quantity": qty_raw,
        "gross_weight": gw_raw,
        "marks_and_numbers": sc.marks_and_numbers,
        "hs_codes": [sc.hs_code],
        "origin_criteria": "WHOLLY OBTAINED / MANUFACTURED IN ORIGIN COUNTRY",
        "is_certified": True,
    }
    surface = {
        "certificate_number": sc.coo_number,
        "lc_reference": sc.lc_number,
        "exporter": sc.beneficiary,
        "consignee": sc.applicant,
        "country_of_origin": sc.coo_country_of_origin,
        "country_of_destination": sc.country_of_destination,
        "issuing_authority": sc.coo_issuing_authority,
        "issue_date": dt_raw,
        "goods_description": sc.goods_description,
        "quantity": qty_raw,
        "gross_weight": gw_raw,
        "marks_and_numbers": sc.marks_and_numbers,
        "hs_codes": sc.hs_code,
        "origin_criteria": gt["origin_criteria"],
    }

    for f in omit_fields:
        if f in ("issue_date", "quantity", "gross_weight", "origin_criteria", "is_certified"):
            gt[f] = None
        elif f == "hs_codes":
            gt[f] = []
        else:
            gt[f] = ""
        surface.pop(f, None)

    rows = [(k, v) for k, v in [
        ("Certificate No", surface.get("certificate_number")),
        ("Date of Issue", surface.get("issue_date")),
        ("LC Reference", surface.get("lc_reference")),
        ("Exporter", surface.get("exporter")),
        ("Consignee", surface.get("consignee")),
        ("Country of Origin", surface.get("country_of_origin")),
        ("Country of Destination", surface.get("country_of_destination")),
        ("Description of Goods", surface.get("goods_description")),
        ("HS Code", surface.get("hs_codes")),
        ("Quantity", surface.get("quantity")),
        ("Gross Weight", surface.get("gross_weight")),
        ("Marks & Numbers", surface.get("marks_and_numbers")),
        ("Origin Criteria", surface.get("origin_criteria")),
        ("Issuing Authority", surface.get("issuing_authority")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("ORIGIN CERTIFICATION", rows)], "CERTIFICATE OF ORIGIN", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="certificate_of_origin",
        filename=f"Certificate_of_Origin_{sc.coo_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_insurance(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, amt_style, curr_style = _pick_format_styles(sc.template_id, rng)
    eff_raw = format_date_variant(sc.ins_effective_date, date_style)
    iss_raw = format_date_variant(sc.ins_issue_date, date_style)
    curr_pref = format_currency_prefix(sc.ins_currency, curr_style)
    amt_raw = f"{curr_pref}{format_amount_variant(sc.ins_amount, amt_style)}"
    ship_det = f"{sc.vessel} VOY {sc.voyage_number} FROM {sc.port_of_loading} TO {sc.port_of_discharge}"
    pct_raw = f"{int(sc.ins_coverage_pct)}% OF CIF VALUE"

    gt: Dict[str, Any] = {
        "policy_number": sc.ins_policy_number,
        "lc_reference": sc.lc_number,
        "insurance_company": sc.ins_company,
        "insured_party": sc.beneficiary,
        "beneficiary": sc.issuing_bank,
        "currency": sc.ins_currency,
        "insured_amount": str(sc.ins_amount.quantize(Decimal("0.01"))),
        "coverage_percentage": str(sc.ins_coverage_pct),
        "coverage_type": sc.ins_coverage_type,
        "institute_cargo_clauses": ["ICC(A)", "War", "Strikes"],
        "effective_date": sc.ins_effective_date.isoformat(),
        "expiry_date": None,
        "claims_payable_location": sc.ins_claims_place,
        "shipment_details": ship_det,
    }
    surface = {
        "policy_number": sc.ins_policy_number,
        "lc_reference": sc.lc_number,
        "insurance_company": sc.ins_company,
        "insured_party": sc.beneficiary,
        "beneficiary": sc.issuing_bank,
        "currency": curr_pref.strip(),
        "insured_amount": amt_raw,
        "coverage_percentage": pct_raw,
        "coverage_type": sc.ins_coverage_type,
        "effective_date": eff_raw,
        "claims_payable_location": sc.ins_claims_place,
        "shipment_details": ship_det,
    }

    for f in omit_fields:
        if f in ("beneficiary", "insured_amount", "coverage_percentage", "effective_date", "expiry_date", "claims_payable_location", "shipment_details"):
            gt[f] = None
        elif f == "institute_cargo_clauses":
            gt[f] = []
        else:
            gt[f] = ""
        surface.pop(f, None)

    rows = [(k, v) for k, v in [
        ("Insurance Policy No", surface.get("policy_number")),
        ("Date of Issue", iss_raw),
        ("Effective Date", surface.get("effective_date")),
        ("LC Reference", surface.get("lc_reference")),
        ("Insurance Company", surface.get("insurance_company")),
        ("Insured Party", surface.get("insured_party")),
        ("Loss Payee / Beneficiary", surface.get("beneficiary")),
        ("Sum Insured", surface.get("insured_amount")),
        ("Coverage Percentage", surface.get("coverage_percentage")),
        ("Coverage Type", surface.get("coverage_type")),
        ("Claims Payable at", surface.get("claims_payable_location")),
        ("Shipment Details", surface.get("shipment_details")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("POLICY CERTIFICATE", rows)], "MARINE INSURANCE CERTIFICATE", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="insurance_certificate",
        filename=f"Insurance_Certificate_{sc.ins_policy_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


def _build_inspection(sc: PresentationScenario, rng: random.Random, omit_fields: set[str], ocr_mode: Optional[str]) -> RenderedDocument:
    date_style, _, _ = _pick_format_styles(sc.template_id, rng)
    dt_raw = format_date_variant(sc.insp_date, date_style)
    qty_raw = f"{int(sc.quantity):,} {sc.unit}"
    loc_raw = sc.port_of_loading

    gt: Dict[str, Any] = {
        "certificate_number": sc.insp_cert_number,
        "lc_reference": sc.lc_number,
        "inspection_agency": sc.insp_agency,
        "inspector_name": sc.insp_inspector,
        "inspection_date": sc.insp_date.isoformat(),
        "inspection_location": loc_raw,
        "goods_inspected": sc.goods_description,
        "quantity_inspected": qty_raw,
        "quality_result": "PASSED" if sc.insp_is_approved else "REJECTED",
        "conformity_statement": sc.insp_conformity,
        "is_approved": sc.insp_is_approved,
    }
    surface = {
        "certificate_number": sc.insp_cert_number,
        "lc_reference": sc.lc_number,
        "inspection_agency": sc.insp_agency,
        "inspector_name": sc.insp_inspector,
        "inspection_date": dt_raw,
        "inspection_location": loc_raw,
        "goods_inspected": sc.goods_description,
        "quantity_inspected": qty_raw,
        "quality_result": gt["quality_result"],
        "conformity_statement": sc.insp_conformity,
    }

    for f in omit_fields:
        if f in ("inspector_name", "inspection_date", "inspection_location", "quantity_inspected", "is_approved"):
            gt[f] = None
        else:
            gt[f] = ""
        surface.pop(f, None)

    rows = [(k, v) for k, v in [
        ("Inspection Certificate No", surface.get("certificate_number")),
        ("Inspection Date", surface.get("inspection_date")),
        ("LC Reference", surface.get("lc_reference")),
        ("Inspection Agency", surface.get("inspection_agency")),
        ("Inspector", surface.get("inspector_name")),
        ("Place of Inspection", surface.get("inspection_location")),
        ("Goods Inspected", surface.get("goods_inspected")),
        ("Quantity Inspected", surface.get("quantity_inspected")),
        ("Inspection Result", surface.get("quality_result")),
        ("Conformity Statement", surface.get("conformity_statement")),
    ] if v]

    pdf_bytes = _render_reportlab_pdf([("INSPECTION FINDINGS", rows)], "PRE-SHIPMENT INSPECTION CERTIFICATE", sc.template_id)
    pages = _pdf_bytes_to_pages(pdf_bytes)
    src_type = "digital_pdf_text"
    noisy_fields: set[str] = set()
    if ocr_mode:
        pages, _ = _apply_ocr_to_pages(pages, rng, severity=ocr_mode)
        src_type = "ocr_spatial_blocks"
        full_t = "\n".join(p.text for p in pages)
        for k, v in surface.items():
            if v not in full_t:
                noisy_fields.add(k)

    return RenderedDocument(
        doc_type="inspection_certificate",
        filename=f"Inspection_Certificate_{sc.insp_cert_number}.pdf",
        pages=pages,
        source_type=src_type,
        ground_truth_schema=gt,
        surface_values=surface,
        ocr_noisy_fields=noisy_fields,
        omitted_fields=omit_fields,
    )


DOC_BUILDERS = {
    "lc": _build_lc,
    "commercial_invoice": _build_invoice,
    "packing_list": _build_packing_list,
    "bill_of_lading": _build_bol,
    "certificate_of_origin": _build_coo,
    "insurance_certificate": _build_insurance,
    "inspection_certificate": _build_inspection,
}


def _expand_coupled_omissions(doc_type: str, omit_fields: set[str]) -> set[str]:
    expanded = set(omit_fields)
    if doc_type == "lc" and "tolerance" in expanded:
        expanded.update({"tolerance_plus", "tolerance_minus"})
    if doc_type == "commercial_invoice":
        if "quantity" in expanded:
            expanded.update({"total_quantity", "quantity_unit"})
        if "total_amount" in expanded:
            expanded.add("subtotal")
    if doc_type == "packing_list" and "total_quantity" in expanded:
        expanded.add("quantity_unit")
    if doc_type == "bill_of_lading" and "clean_on_board_status" in expanded:
        expanded.update({"is_clean_on_board", "clauses"})
    if doc_type == "inspection_certificate" and "conformity_statement" in expanded:
        expanded.add("is_approved")
    return expanded


def render_document(
    sc: PresentationScenario,
    doc_type: str,
    rng: random.Random,
    omit_fields: Optional[set[str]] = None,
    ocr_mode: Optional[str] = None,
) -> RenderedDocument:
    builder = DOC_BUILDERS[doc_type]
    return builder(sc, rng, _expand_coupled_omissions(doc_type, omit_fields or set()), ocr_mode)
