"""Generate synthetic-but-realistic trade documents as PDFs (for demo/seed/testing).

These are fictional documents for product demonstration only.
"""
from dataclasses import dataclass
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


@dataclass
class DemoDocSet:
    lc: bytes
    invoice: bytes
    packing_list: bytes


def _make_pdf(lines: list[tuple[str, str]], title: str, page_footer: str = "TradeLoom synthetic sample document — demo use only") -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    y = H - 22 * mm

    c.setFont("Helvetica-Bold", 16)
    c.setFillColorRGB(0.06, 0.30, 0.36)
    c.drawCentredString(W / 2, y, title)
    y -= 6 * mm
    c.setStrokeColorRGB(0.06, 0.30, 0.36)
    c.setLineWidth(1.4)
    c.line(18 * mm, y, W - 18 * mm, y)
    y -= 9 * mm
    c.setFillColorRGB(0, 0, 0)

    for label, value in lines:
        if label == "":
            y -= 4 * mm
            continue
        if label.startswith("#"):
            c.setFont("Helvetica-Bold", 10.5)
            c.setFillColorRGB(0.06, 0.30, 0.36)
            c.drawString(18 * mm, y, label[1:].strip())
            c.setFillColorRGB(0, 0, 0)
            y -= 6 * mm
            c.setFont("Helvetica", 9.5)
            continue
        c.setFont("Helvetica-Bold", 9)
        c.drawString(18 * mm, y, f"{label}:")
        c.setFont("Helvetica", 9)
        # wrap long values
        max_chars = 78
        text = str(value)
        while len(text) > max_chars:
            cut = text[:max_chars].rsplit(" ", 1)[0]
            c.drawString(52 * mm, y, cut)
            y -= 5 * mm
            text = text[len(cut):].lstrip()
            if y < 28 * mm:
                c.showPage()
                y = H - 22 * mm
                c.setFont("Helvetica", 9)
        c.drawString(52 * mm, y, text)
        y -= 5.5 * mm
        if y < 28 * mm:
            c.showPage()
            y = H - 22 * mm

    c.setFont("Helvetica-Oblique", 6.5)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.drawCentredString(W / 2, 12 * mm, page_footer)
    c.save()
    return buf.getvalue()


def make_lc_pdf(*, lc_number="LC-2026-00117", currency="USD", amount="125,000.00",
                tolerance="5%", quantity="10,000 PCS", goods="100% COTTON MENS T-SHIRTS",
                total="", beneficiary="APEX GARMENTS LTD", applicant="GLOBAL RETAIL GMBH",
                invoice_ref="", invoice_total="") -> bytes:
    lines = [
        ("#", "SONALI BANK PLC — HEAD OFFICE, DHAKA"),
        ("Documentary Credit", "IRREVOCABLE — UCP 600"),
        ("L/C No", lc_number),
        ("Issue Date", "15 September 2026"),
        ("Advising Bank", "DEUTSCHE BANK AG, HAMBURG"),
        ("Issuing Bank", "SONALI BANK PLC, DHAKA"),
        ("", ""),
        ("#", "PARTIES"),
        ("Applicant", "MESSRS GLOBAL RETAIL GMBH, HERRENWEG 14, 20457 HAMBURG, GERMANY"),
        ("Beneficiary", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341, BANGLADESH"),
        ("", ""),
        ("#", "FINANCIAL TERMS"),
        ("Currency", currency),
        ("Amount", f"{currency} {amount}"),
        ("Tolerance", f"+/- {tolerance} both quantity and amount"),
        ("Available With / By", "ANY BANK BY NEGOTIATION"),
        ("Payment Terms", "AT SIGHT"),
        ("Quantity", quantity),
        ("Incoterm", "CIF CHITTAGONG"),
        ("", ""),
        ("#", "SHIPMENT"),
        ("Port of Loading", "CHITTAGONG, BANGLADESH"),
        ("Port of Discharge", "HAMBURG, GERMANY"),
        ("Latest Shipment Date", "30 November 2026"),
        ("Partial Shipment", "NOT ALLOWED"),
        ("Transshipment", "ALLOWED"),
        ("", ""),
        ("#", "PRESENTATION"),
        ("Expiry Date", "21 December 2026 at COUNTERS OF ADVISING BANK"),
        ("Presentation Period", "WITHIN 21 DAYS AFTER SHIPMENT, BUT WITHIN EXPIRY"),
        ("", ""),
        ("#", "GOODS"),
        ("Description of Goods", goods),
        ("Documents Required", "SIGNED COMMERCIAL INVOICE IN TRIPLICATE FULL SET OF CLEAN ON BOARD OCEAN BILL OF LADING MADE OUT TO ORDER OF SONALI BANK MARKED FREIGHT PREPAID PACKING LIST IN TRIPLICATE CERTIFICATE OF ORIGIN 1/3 RD ORIGINAL INSPECTION CERTIFICATE ISSUED BY SGS OR BUREAU VERITAS"),
        ("Special Conditions", "ALL DOCUMENTS MUST MENTION OUR LC NUMBER. THIRD PARTY DOCUMENTS EXCEPT DRAFT AND INVOICE ARE ACCEPTABLE."),
    ]
    return _make_pdf(lines, "LETTER OF CREDIT")


def make_invoice_pdf(*, invoice_number="INV-2026-0042", lc_number="LC-2026-00117", currency="USD",
                     quantity="10,000", unit="PCS", unit_price="13.25", total="132,500.00",
                     goods="100% COTTON MENS T-SHIRTS", exporter="APEX GARMENT LTD",
                     buyer="GLOBAL RETAIL GMBH", invoice_date="02 November 2026") -> bytes:
    lines = [
        ("#", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341, BANGLADESH"),
        ("#", "COMMERCIAL INVOICE — EXPORT"),
        ("Invoice No", invoice_number),
        ("Invoice Date", invoice_date),
        ("L/C No", lc_number),
        ("Purchase Order", "PO-GR-88213"),
        ("", ""),
        ("#", "PARTIES"),
        ("Exporter", exporter),
        ("Buyer", "MESSRS GLOBAL RETAIL GMBH, HERRENWEG 14, 20457 HAMBURG, GERMANY"),
        ("", ""),
        ("#", "GOODS"),
        ("Description of Goods", goods),
        ("Quantity", f"{quantity} {unit}"),
        ("Unit Price", f"{currency} {unit_price}"),
        ("Amount", f"{currency} {total}"),
        ("Currency", currency),
        ("Incoterm", "CIF HAMBURG"),
        ("Country of Origin", "BANGLADESH"),
        ("", ""),
        ("#", "TOTALS"),
        ("Total Amount", f"{currency} {total}"),
        ("Grand Total", f"{currency} {total}"),
    ]
    return _make_pdf(lines, "COMMERCIAL INVOICE")


def make_packing_list_pdf(*, pl_number="PL-2026-0019", lc_number="LC-2026-00117",
                          quantity="10,000", unit="PCS", cartons="500",
                          gross="5,250.00", net="4,980.00", goods="100% COTTON MENS T-SHIRTS",
                          exporter="APEX GARMENTS LTD") -> bytes:
    lines = [
        ("#", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341, BANGLADESH"),
        ("#", "PACKING LIST"),
        ("Packing List No", pl_number),
        ("Packing List Date", "02 November 2026"),
        ("L/C No", lc_number),
        ("", ""),
        ("#", "PARTIES"),
        ("Exporter", exporter),
        ("Buyer", "MESSRS GLOBAL RETAIL GMBH, HERRENWEG 14, 20457 HAMBURG, GERMANY"),
        ("", ""),
        ("#", "GOODS & PACKING"),
        ("Description of Goods", goods),
        ("Total Quantity", f"{quantity} {unit}"),
        ("Number of Cartons", f"{cartons} CTNS"),
        ("Gross Weight", f"{gross} KGS"),
        ("Net Weight", f"{net} KGS"),
        ("Measurement", "12.6 CBM"),
        ("Marks & Numbers", "APEX / GR-88213 / HAMBURG / CARTON 1-500"),
    ]
    return _make_pdf(lines, "PACKING LIST")


def make_bol_pdf() -> bytes:
    lines = [
        ("#", "OCEANIC SHIPPING LINES LTD — AGENT: SEALAND CARGO SERVICES, CHITTAGONG"),
        ("#", "OCEAN BILL OF LADING"),
        ("B/L No", "OOLU-924176583"),
        ("Date of Issue", "05 November 2026"),
        ("L/C No", "LC-2026-00117"),
        ("Shipper", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341, BANGLADESH"),
        ("Consignee", "TO ORDER OF SONALI BANK PLC, DHAKA"),
        ("Notify Party", "GLOBAL RETAIL GMBH, HERRENWEG 14, 20457 HAMBURG, GERMANY"),
        ("", ""),
        ("#", "SHIPMENT"),
        ("Vessel", "MSC ISKENDERUN V. 2511E"),
        ("Port of Loading", "CHITTAGONG, BANGLADESH"),
        ("Port of Discharge", "HAMBURG, GERMANY"),
        ("Port of Delivery", "HAMBURG, GERMANY"),
        ("On Board Date", "05 November 2026"),
        ("", ""),
        ("#", "CARGO"),
        ("Packages", "500 CTNS"),
        ("Gross Weight", "5,250.00 KGS"),
        ("Measurement", "12.6 CBM"),
        ("Description of Goods", "100% COTTON MENS T-SHIRTS (LC-2026-00117)"),
        ("Freight Terms", "FREIGHT PREPAID"),
        ("Number of Originals", "THREE (3)"),
    ]
    return _make_pdf(lines, "OCEAN BILL OF LADING")


def make_certificate_pdf(kind: str = "origin") -> bytes:
    """kind: 'origin' | 'inspection' — used to complete demo presentation sets."""
    if kind == "inspection":
        lines = [
            ("#", "SGS BANGLADESH LTD, HOUSE 50/A, ROAD 8, DHANMONDI, DHAKA-1209"),
            ("#", "INSPECTION CERTIFICATE"),
            ("Certificate No", "SGS-INS-2604177"),
            ("Date of Issue", "03 November 2026"),
            ("L/C No", "LC-2026-00117"),
            ("Exporter", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341"),
            ("Beneficiary", "APEX GARMENTS LTD"),
            ("Buyer", "GLOBAL RETAIL GMBH"),
            ("", ""),
            ("#", "INSPECTION RESULTS"),
            ("Description of Goods", "100% COTTON MENS T-SHIRTS"),
            ("Quantity Inspected", "10,000 PCS"),
            ("Result", "SATISFACTORY — GOODS CONFORM TO ORDER SPECIFICATION"),
            ("Inspector", "SGS BANGLADESH LTD. R. AHMED, LEAD INSPECTOR"),
        ]
        return _make_pdf(lines, "INSPECTION CERTIFICATE")
    lines = [
        ("#", "DHAKA CHAMBER OF COMMERCE & INDUSTRY, DHAKA, BANGLADESH"),
        ("#", "CERTIFICATE OF ORIGIN"),
        ("Certificate No", "DCCI-COO-22914"),
        ("Date of Issue", "02 November 2026"),
        ("L/C No", "LC-2026-00117"),
        ("Exporter", "APEX GARMENTS LTD, DEYONS ROAD, MAAWA, ASHULIA, SAVAR, DHAKA-1341"),
        ("Consignee", "GLOBAL RETAIL GMBH, HERRENWEG 14, 20457 HAMBURG, GERMANY"),
        ("", ""),
        ("#", "ORIGIN DECLARATION"),
        ("Description of Goods", "100% COTTON MENS T-SHIRTS"),
        ("Country of Origin", "BANGLADESH"),
        ("Quantity", "10,000 PCS"),
        ("Gross Weight", "5,250.00 KGS"),
        ("Marks & Numbers", "APEX / GR-88213 / HAMBURG / CARTON 1-500"),
        ("Certified By", "DHAKA CHAMBER OF COMMERCE & INDUSTRY"),
    ]
    return _make_pdf(lines, "CERTIFICATE OF ORIGIN")


def demo_docset(variant: str = "overdrawn") -> DemoDocSet:
    """Variants: 'overdrawn' (default demo), 'clean', 'wrong_goods'."""
    if variant == "clean":
        return DemoDocSet(
            lc=make_lc_pdf(),
            invoice=make_invoice_pdf(total="118,750.00", unit_price="11.8750", exporter="APEX GARMENTS LTD"),
            packing_list=make_packing_list_pdf(),
        )
    if variant == "wrong_goods":
        return DemoDocSet(
            lc=make_lc_pdf(),
            invoice=make_invoice_pdf(total="118,750.00", unit_price="11.8750", exporter="APEX GARMENTS LTD",
                                     goods="SYNTHETIC POLYESTER WINDBREAKER JACKETS"),
            packing_list=make_packing_list_pdf(goods="SYNTHETIC POLYESTER WINDBREAKER JACKETS"),
        )
    # default: overdrawn invoice + one missing required document (inspection certificate)
    return DemoDocSet(lc=make_lc_pdf(), invoice=make_invoice_pdf(), packing_list=make_packing_list_pdf())
