"""Audit report generation — PDF (reportlab) and structured JSON.

Every report references the audit snapshot and states: ruleset version,
AI-processing disclosure and human review status (PRD §14).
"""
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Audit,
    ComparisonResult,
    Document,
    Finding,
    GeneratedReport,
    Organization,
    User,
)

settings = get_settings()

BRAND = colors.HexColor("#0F4C5C")      # deep teal
BRAND_LIGHT = colors.HexColor("#E8F0F2")
INK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
SEV_COLORS = {
    "critical": colors.HexColor("#B91C1C"), "high": colors.HexColor("#DC2626"),
    "medium": colors.HexColor("#D97706"), "low": colors.HexColor("#2563EB"),
    "informational": colors.HexColor("#6B7280"),
}

_FALLBACK_BODY = ParagraphStyle("fallback_body", fontSize=8.5, textColor=INK, leading=12)

_UNICODE_MAP = {
    "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "…": "...",
    "≤": "<=", "≥": ">=", "•": "-", "✓": "OK", "Δ": "delta ", "±": "+/-",
}


def _unicode_safe(t) -> str:
    t = str(t)
    for k_, v_ in _UNICODE_MAP.items():
        t = t.replace(k_, v_)
    return t.encode("latin-1", errors="replace").decode("latin-1")


def P(text, style=_FALLBACK_BODY):
    """Untrusted text: strip markup-hostile chars + downgrade unicode to latin-1."""
    t = _unicode_safe(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(t, style)


def PD(markup, style=_FALLBACK_BODY):
    """Trusted markup (authored here only): unicode downgrade, no escaping."""
    return Paragraph(_unicode_safe(markup), style)


def _esc(t) -> str:
    return _unicode_safe(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_report_data(db: Session, audit: Audit, org: Organization, generated_by: User) -> dict:
    documents = db.query(Document).filter(Document.audit_id == audit.id).all()
    findings = (
        db.query(Finding).filter(Finding.audit_id == audit.id)
        .order_by(Finding.severity.asc(), Finding.created_at.asc()).all()
    )
    comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()
    counts = {
        "checks_run": len(comparisons),
        "passed": sum(1 for c in comparisons if c.result == "pass"),
        "potential_discrepancy": sum(1 for c in comparisons if c.result == "potential_discrepancy"),
        "review_required": sum(1 for c in comparisons if c.result == "review_required"),
        "insufficient_evidence": sum(1 for c in comparisons if c.result == "insufficient_evidence"),
        "not_applicable": sum(1 for c in comparisons if c.result == "not_applicable"),
    }
    unresolved = [f for f in findings if f.status in ("open", "under_review", "confirmed")]
    return {
        "report_type": "full_discrepancy",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ruleset": {"name": settings.RULESET_NAME, "version": settings.RULESET_VERSION},
        "organization": org.name,
        "audit": {
            "id": audit.id, "reference": audit.reference, "lc_number": audit.lc_number,
            "applicant": audit.applicant, "beneficiary": audit.beneficiary,
            "transaction_type": audit.transaction_type, "currency": audit.currency,
            "status": audit.status, "description": audit.description,
        },
        "generated_by": generated_by.full_name,
        "summary": {
            "documents_reviewed": len(documents),
            "documents_missing": [f.title for f in findings if f.category == "required_document"],
            **counts,
            "findings_total": len(findings),
            "findings_unresolved": len(unresolved),
        },
        "documents": [
            {"filename": d.original_filename, "type": d.document_type, "pages": d.page_count,
             "classification_confidence": d.classification_confidence, "version": d.version}
            for d in documents
        ],
        "findings": [
            {
                "finding_id": f.id, "category": f.category, "title": f.title,
                "description": f.description, "severity": f.severity, "status": f.status,
                "rule_reference": f.rule_reference,
                "expected_value": f.expected_value, "actual_value": f.actual_value,
                "difference": f.difference,
                "related_documents": f.related_documents, "related_fields": f.related_fields,
                "evidence": f.evidence, "suggested_action": f.suggested_action,
                "reviewer_notes": f.reviewer_notes,
            }
            for f in findings
        ],
        "disclaimer": (
            "TradeLoom is an AI-assisted document examination tool. It identifies potential discrepancies "
            "for human review and does NOT authorize, approve, refuse or settle any document presentation. "
            "Final examination decisions rest exclusively with the authorized examiner of the relevant bank "
            "or organization. AI confidence scores are estimates, not calibrated probabilities. This report "
            "reflects the data and ruleset available at generation time and is subject to human verification."
        ),
    }


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, f"TradeLoom UCP-600  •  Confidential — for the named organization only  •  Page {doc.page}")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, settings.RULESET_NAME + "  v" + settings.RULESET_VERSION)
    canvas.restoreState()


def generate_pdf(data: dict) -> bytes:
    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                          topMargin=16 * mm, bottomMargin=16 * mm,
                          title=f"TradeLoom Audit Report {data['audit']['reference']}")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=_footer)])

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=20, textColor=BRAND, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, textColor=BRAND, spaceBefore=14, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=8.5, textColor=INK, leading=12)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, textColor=MUTED, leading=10)
    cell = ParagraphStyle("cell", parent=body, fontSize=8, leading=11)
    cell_b = ParagraphStyle("cell_b", parent=body, fontSize=8, leading=11, textColor=BRAND)

    story = []

    # Brand band
    band = Table(
        [[Paragraph('<font size="17" color="white"><b>TradeLoom</b></font>', body),
          Paragraph('<font size="8" color="white">UCP-600 AUDIT REPORT</font>', body)]],
        colWidths=[doc.width * 0.6, doc.width * 0.4],
    )
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(band)
    story.append(Spacer(1, 10))

    story.append(P(f"Audit Report — {data['audit']['reference']}", h1))
    story.append(P(f"Letter of Credit No. {data['audit']['lc_number'] or '—'}  •  {data['organization']}", small))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=1, color=BRAND))
    story.append(Spacer(1, 6))

    meta_rows = [
        ["Audit Reference", data["audit"]["reference"], "Report Version", "1.0"],
        ["LC Number", data["audit"]["lc_number"] or "—", "Audit Status", data["audit"]["status"].replace("_", " ").title()],
        ["Applicant", data["audit"]["applicant"] or "—", "Beneficiary", data["audit"]["beneficiary"] or "—"],
        ["Transaction Type", data["audit"]["transaction_type"].title(), "Currency", data["audit"]["currency"]],
        ["Ruleset Applied", f"{data['ruleset']['name']}  v{data['ruleset']['version']}", "Generated By", data["generated_by"]],
        ["Generated At", data["generated_at"].replace("T", " ").split(".")[0] + " UTC", "Human Review",
         "Pending" if data["summary"]["findings_unresolved"] else "Complete"],
    ]
    meta = Table([[P(a, cell_b), P(b, cell), P(c, cell_b), P(d, cell)] for a, b, c, d in meta_rows],
                 colWidths=[doc.width * 0.18, doc.width * 0.32, doc.width * 0.16, doc.width * 0.34])
    meta.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (0, -1), BRAND_LIGHT), ("BACKGROUND", (2, 0), (2, -1), BRAND_LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(meta)

    story.append(P("Executive Summary", h2))
    s = data["summary"]
    summary_rows = [
        ["Documents Reviewed", str(s["documents_reviewed"]), "Checks Passed", str(s["passed"])],
        ["Potential Discrepancies", str(s["potential_discrepancy"]), "Items Needing Review", str(s["review_required"])],
        ["Insufficient Evidence", str(s["insufficient_evidence"]), "Findings (Total / Unresolved)", f"{s['findings_total']} / {s['findings_unresolved']}"],
    ]
    st = Table([[P(a, cell_b), P(b, cell), P(c, cell_b), P(d, cell)] for a, b, c, d in summary_rows],
               colWidths=[doc.width * 0.22, doc.width * 0.28, doc.width * 0.22, doc.width * 0.28])
    st.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (0, -1), BRAND_LIGHT), ("BACKGROUND", (2, 0), (2, -1), BRAND_LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(st)

    if s["documents_missing"]:
        story.append(Spacer(1, 6))
        safe_items = "<br/>".join("- " + _unicode_safe(m).replace("&", "&amp;").replace("<", "&lt;") for m in s["documents_missing"])
        story.append(PD("<b>Missing stipulated documents:</b><br/>" + safe_items, body))

    story.append(P("Documents Examined", h2))
    drows = [[P("File", cell_b), P("Type", cell_b), P("Pages", cell_b), P("Classification Conf.", cell_b), P("Version", cell_b)]]
    for d in data["documents"]:
        drows.append([P(d["filename"], cell), P(d["type"].replace("_", " ").title(), cell), P(str(d["pages"]), cell),
                      P(f"{d['classification_confidence'] * 100:.0f}%", cell), P(str(d["version"]), cell)])
    dt = Table(drows, colWidths=[doc.width * 0.32, doc.width * 0.24, doc.width * 0.1, doc.width * 0.2, doc.width * 0.14])
    dt.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(dt)

    story.append(P("Findings", h2))
    if not data["findings"]:
        story.append(P("No findings were raised. All automated checks passed or were not applicable. Human review is still required before any presentation to a bank.", body))
    for i, f in enumerate(data["findings"], start=1):
        sev = f["severity"].upper()
        safe_title = _unicode_safe(f["title"]).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        head = Table([[PD(f'<font color="white"><b>F-{i:03d}</b></font>', cell), PD(f'<font color="white"><b>{sev}</b></font>', cell), PD(f'<font color="white"><b>{safe_title}</b></font>', cell)]],
                     colWidths=[doc.width * 0.1, doc.width * 0.14, doc.width * 0.76])
        color = SEV_COLORS.get(f["severity"], MUTED)
        head.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), BRAND), ("BACKGROUND", (1, 0), (1, 0), color),
            ("BACKGROUND", (2, 0), (2, 0), INK), ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(head)
        detail_rows = [
            ["Description", f["description"]],
            ["Rule Reference", f["rule_reference"] or "—"],
            ["Expected", f["expected_value"] or "—"], ["Actual", f["actual_value"] or "—"],
            ["Difference", f["difference"] or "—"],
            ["Status", f["status"].replace("_", " ").title()],
            ["Suggested Action", f["suggested_action"] or "—"],
        ]
        if f["evidence"]:
            ev_text = "<br/>".join(
                f'- {_esc(e.get("filename", ""))} (p.{e.get("page", "?")}): "{_esc(str(e.get("evidence_text", ""))[:180])}"'
                for e in f["evidence"]
            )
            detail_rows.append(["Evidence", PD(ev_text, cell)])
        if f["reviewer_notes"]:
            detail_rows.append(["Reviewer Notes", f["reviewer_notes"]])
        def cell_wrap(v, style):
            return v if isinstance(v, Paragraph) else P(v, style)

        ft = Table([[cell_wrap(a, cell_b), cell_wrap(b, cell)] for a, b in detail_rows], colWidths=[doc.width * 0.22, doc.width * 0.78])
        ft.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("BACKGROUND", (0, 0), (0, -1), BRAND_LIGHT),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(ft)
        story.append(Spacer(1, 8))

    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=0.7, color=MUTED))
    story.append(Spacer(1, 4))
    story.append(P("Disclaimer", h2))
    story.append(P(data["disclaimer"], small))
    story.append(P(f"Ruleset: {data['ruleset']['name']} — version {data['ruleset']['version']}. Findings are limited to the implemented MVP rule subset and do not constitute a full UCP 600 / ISBP examination.", small))

    doc.build(story)
    return buf.getvalue()


def persist_report(db: Session, audit: Audit, org: Organization, user: User, report_type: str = "full_discrepancy") -> GeneratedReport:
    data = build_report_data(db, audit, org, user)
    version = (db.query(GeneratedReport).filter(GeneratedReport.audit_id == audit.id).count()) + 1
    data["version"] = version

    out_dir = Path(settings.REPORTS_DIR) / audit.id
    out_dir.mkdir(parents=True, exist_ok=True)
    report_id = f"rpt_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{version}"
    pdf_path = out_dir / f"{report_id}.pdf"
    json_path = out_dir / f"{report_id}.json"

    pdf_path.write_bytes(generate_pdf(data))
    json_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    rec = GeneratedReport(
        audit_id=audit.id, report_type=report_type, format="pdf",
        path=str(pdf_path), version=version, created_by=user.id,
    )
    db.add(rec)
    return rec
