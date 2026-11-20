"""Restore seeded demo audits to pristine state. Touches ONLY audits with reference LIKE 'TG-DEMO-%'.
User data (e.g. 'ihsid', TestOrg Apparel) is never touched."""
import shutil
from pathlib import Path

from app.config import get_settings
from app.database import SessionLocal
from app.models import (
    Audit, AuditEvent, ComparisonResult, CorrectionDraft, Document, ExtractedField,
    ExtractionRun, Finding, FindingComment, GeneratedReport, LetterOfCredit, OrganizationMember, User,
)
from app.seed import build_demo_audit, ensure_user, DEMO_PASSWORD
from app.services.demo_docs import make_bol_pdf, make_certificate_pdf

settings = get_settings()

db = SessionLocal()
try:
    org_row = db.query(__import__("app.models", fromlist=["Organization"]).Organization).filter_by(slug="apex-demo").first()
    if not org_row:
        print("demo org not found")
        raise SystemExit(1)
    admin = ensure_user(db, "demo@tradeloom.app", "Demo Admin", org_row, "owner")
    ensure_user(db, "auditor@tradeloom.app", "Demo Auditor", org_row, "auditor")
    ensure_user(db, "viewer@tradeloom.app", "Demo Viewer", org_row, "viewer")
    db.commit()

    demo_ids = [a.id for a in db.query(Audit).filter(Audit.organization_id == org_row.id, Audit.reference.like("TG-DEMO-%")).all()]
    print(f"removing {len(demo_ids)} demo audit(s)…")
    storage_root = Path(settings.STORAGE_DIR).resolve()
    org_dir = storage_root / org_row.id
    for audit_id in demo_ids:
        doc_ids = [d.id for d in db.query(Document).filter(Document.audit_id == audit_id).all()]
        if doc_ids:
            db.query(ExtractedField).filter(ExtractedField.document_id.in_(doc_ids)).delete(synchronize_session=False)
        finding_ids = [f.id for f in db.query(Finding).filter(Finding.audit_id == audit_id).all()]
        if finding_ids:
            db.query(FindingComment).filter(FindingComment.finding_id.in_(finding_ids)).delete(synchronize_session=False)
        for model in (Document, ExtractionRun, ComparisonResult, Finding, CorrectionDraft, GeneratedReport, LetterOfCredit):
            db.query(model).filter(model.audit_id == audit_id).delete(synchronize_session=False)
        db.query(AuditEvent).filter(AuditEvent.audit_id == audit_id).delete(synchronize_session=False)
        db.query(Audit).filter(Audit.id == audit_id).delete(synchronize_session=False)
        # remove only this audit's directories
        target = org_dir / audit_id
        if target.exists():
            shutil.rmtree(target)
        report_target = Path(settings.REPORTS_DIR) / audit_id
        if report_target.exists():
            shutil.rmtree(report_target)
    db.commit()

    print("rebuilding demo audits…")
    build_demo_audit(db, org_row, admin, "TG-DEMO-0001", "overdrawn",
                     "Export of 10,000 pcs 100% cotton T-shirts to Hamburg — SGS inspection required by LC.",
                     extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                 ("Certificate_of_Origin.pdf", make_certificate_pdf("origin"))])
    build_demo_audit(db, org_row, admin, "TG-DEMO-0002", "clean",
                     "Clean presentation: invoice within LC limits and tolerance.",
                     extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                 ("Certificate_of_Origin.pdf", make_certificate_pdf("origin")),
                                 ("Inspection_Certificate.pdf", make_certificate_pdf("inspection"))])
    build_demo_audit(db, org_row, admin, "TG-DEMO-0003", "wrong_goods",
                     "Goods description on invoice/packing list does not correspond with the credit.",
                     extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                 ("Certificate_of_Origin.pdf", make_certificate_pdf("origin"))])
    print("done")
finally:
    db.close()
