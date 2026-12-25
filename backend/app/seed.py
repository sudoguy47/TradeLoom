"""Database seed: demo organization, users, and three complete demo audits.

Run:  python -m app.seed
Demo logins (password: Demo@1234):
  demo@tradeloom.app    — Organization Owner
  auditor@tradeloom.app — Auditor
  viewer@tradeloom.app  — Viewer
"""
import logging
from pathlib import Path

from .config import get_settings
from .database import SessionLocal, init_db
from .models import Audit, Document, Organization, OrganizationMember, User
from .security import hash_password
from .services.audit_service import log_event, run_audit_pipeline
from .services.demo_docs import demo_docset
from .services.extraction import classify_document, extract_pages
from .services.reports import persist_report
from .services.storage import save_document, sha256_bytes

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("tradeloom.seed")

DEMO_PASSWORD = "Demo@1234"  # nosec B105


def ensure_user(db, email, full_name, org, role):
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(email=email, full_name=full_name, password_hash=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.flush()
    if not db.query(OrganizationMember).filter(OrganizationMember.organization_id == org.id,
                                               OrganizationMember.user_id == user.id).first():
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role=role))
    return user


def add_demo_document(db, audit, user, org_id, filename, data, force_type=None):
    import uuid
    doc = Document(
        id=str(uuid.uuid4()), audit_id=audit.id, document_type="other",
        classification_confidence=0.0, classification_status="needs_review",
        original_filename=filename, mime_type="application/pdf", file_size=len(data),
        sha256=sha256_bytes(data), status="uploaded", page_count=1, uploaded_by=user.id,
    )
    doc.stored_path = save_document(org_id, audit.id, doc.id, filename, data)
    pages = extract_pages(doc.stored_path)
    doc.page_count = len(pages)
    text = "\n".join(p.text for p in pages)
    dtype, conf = classify_document(text, filename)
    doc.document_type = force_type or dtype
    doc.classification_confidence = conf
    doc.classification_status = "confirmed"
    db.add(doc)
    db.flush()
    return doc


def build_demo_audit(db, org, admin, reference, variant, description, extra_docs=()):
    existing = db.query(Audit).filter(Audit.organization_id == org.id, Audit.reference == reference).first()
    if existing:
        logger.info("Audit %s already exists — skipping.", reference)
        return existing
    audit = Audit(
        organization_id=org.id, reference=reference,
        lc_number="LC-2026-00117", applicant="GLOBAL RETAIL GMBH",
        beneficiary="APEX GARMENTS LTD", transaction_type="export",
        currency="USD", description=description, status="draft", owner_id=admin.id,
    )
    db.add(audit)
    db.flush()

    ds = demo_docset(variant)
    add_demo_document(db, audit, admin, org.id, "LC-2026-00117_SonaliBank.pdf", ds.lc, "lc")
    add_demo_document(db, audit, admin, org.id, "Invoice_INV-2026-0042.pdf", ds.invoice, "commercial_invoice")
    add_demo_document(db, audit, admin, org.id, "PackingList_PL-2026-0019.pdf", ds.packing_list, "packing_list")
    for filename, data in extra_docs:
        add_demo_document(db, audit, admin, org.id, filename, data)
    log_event(db, org.id, audit.id, "audit_created", f"Audit {reference} created (demo seed).", admin)
    db.commit()

    result = run_audit_pipeline(db, audit, admin)
    logger.info("Audit %s pipeline result: %s", reference, result)
    audit = db.get(Audit, audit.id)
    if audit.status != "failed":
        rec = persist_report(db, audit, org, admin, "full_discrepancy")
        logger.info("Report v%s generated for %s (%s).", rec.version, reference, Path(rec.path).name)
    db.commit()
    return audit


def main():
    init_db()
    Path(get_settings().STORAGE_DIR).mkdir(parents=True, exist_ok=True)
    Path(get_settings().REPORTS_DIR).mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.slug == "apex-demo").first()
        if not org:
            org = Organization(name="Apex Garments Ltd (Demo)", slug="apex-demo", retention_days=365)
            db.add(org)
            db.flush()
            log_event(db, org.id, None, "organization_created", "Demo organization created.")
            logger.info("Created demo organization.")

        admin = ensure_user(db, "demo@tradeloom.app", "Demo Admin", org, "owner")
        ensure_user(db, "auditor@tradeloom.app", "Demo Auditor", org, "auditor")
        ensure_user(db, "viewer@tradeloom.app", "Demo Viewer", org, "viewer")
        db.commit()

        from .services.demo_docs import make_bol_pdf, make_certificate_pdf

        build_demo_audit(db, org, admin, "TG-DEMO-0001", "overdrawn",
                         "Export of 10,000 pcs 100% cotton T-shirts to Hamburg — SGS inspection required by LC.",
                         extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                     ("Certificate_of_Origin.pdf", make_certificate_pdf("origin"))])
        build_demo_audit(db, org, admin, "TG-DEMO-0002", "clean",
                         "Clean presentation: invoice within LC limits and tolerance.",
                         extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                     ("Certificate_of_Origin.pdf", make_certificate_pdf("origin")),
                                     ("Inspection_Certificate.pdf", make_certificate_pdf("inspection"))])
        build_demo_audit(db, org, admin, "TG-DEMO-0003", "wrong_goods",
                         "Goods description on invoice/packing list does not correspond with the credit.",
                         extra_docs=[("BL_OOLU-924176583.pdf", make_bol_pdf()),
                                     ("Certificate_of_Origin.pdf", make_certificate_pdf("origin"))])

        logger.info("Seed complete. Login: demo@tradeloom.app / %s", DEMO_PASSWORD)
    finally:
        db.close()


if __name__ == "__main__":
    main()
