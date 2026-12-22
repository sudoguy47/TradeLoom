"""Hermetic in-memory database setup for all MCP test suites (never mutates backend/tradeloom.db)."""
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as app_db
from app.database import Base
from app.models import (
    Audit,
    ComparisonResult,
    Document,
    ExtractedField,
    Finding,
    Organization,
    OrganizationMember,
    User,
)
from app.security import hash_password


def _seed_mcp_db(SessionCls) -> None:
    db = SessionCls()
    try:
        pwd = hash_password("Demo@1234")
        org_alpha = Organization(id=str(uuid.uuid4()), name="Apex Garments Ltd", slug="apex-garments-mcp")
        org_beta = Organization(id=str(uuid.uuid4()), name="Beta Logistics Ltd", slug="beta-logistics-mcp")
        db.add_all([org_alpha, org_beta])
        db.flush()

        u_owner = User(email="demo@tradeloom.app", full_name="Demo Owner", password_hash=pwd, is_active=True)
        u_auditor = User(email="auditor@tradeloom.app", full_name="Demo Auditor", password_hash=pwd, is_active=True)
        u_mgr = User(email="manager@tradeloom.app", full_name="Demo Manager", password_hash=pwd, is_active=True)
        u_viewer = User(email="viewer@tradeloom.app", full_name="Demo Viewer", password_hash=pwd, is_active=True)
        u_beta = User(email="beta@tradeloom.app", full_name="Beta Owner", password_hash=pwd, is_active=True)
        db.add_all([u_owner, u_auditor, u_mgr, u_viewer, u_beta])
        db.flush()

        db.add_all(
            [
                OrganizationMember(organization_id=org_alpha.id, user_id=u_owner.id, role="owner"),
                OrganizationMember(organization_id=org_alpha.id, user_id=u_auditor.id, role="auditor"),
                OrganizationMember(organization_id=org_alpha.id, user_id=u_mgr.id, role="commercial_manager"),
                OrganizationMember(organization_id=org_alpha.id, user_id=u_viewer.id, role="viewer"),
                OrganizationMember(organization_id=org_beta.id, user_id=u_beta.id, role="owner"),
            ]
        )
        db.flush()

        audit_alpha = Audit(
            organization_id=org_alpha.id,
            reference="TG-MCP-001",
            lc_number="LC-MCP-2026-01",
            applicant="Metro Apparel Inc.",
            beneficiary="Apex Garments Ltd",
            currency="USD",
            transaction_type="export",
            status="completed",
            owner_id=u_owner.id,
        )
        audit_alpha_2 = Audit(
            organization_id=org_alpha.id,
            reference="TG-MCP-002",
            lc_number="LC-MCP-2026-02",
            applicant="Metro Apparel Inc.",
            beneficiary="Apex Garments Ltd",
            currency="USD",
            transaction_type="export",
            status="completed",
            owner_id=u_owner.id,
        )
        audit_beta = Audit(
            organization_id=org_beta.id,
            reference="BETA-MCP-001",
            lc_number="LC-BETA-01",
            applicant="Beta Buyer",
            beneficiary="Beta Seller",
            currency="EUR",
            transaction_type="import",
            status="completed",
            owner_id=u_beta.id,
        )
        db.add_all([audit_alpha, audit_alpha_2, audit_beta])
        db.flush()

        doc_lc = Document(
            audit_id=audit_alpha.id,
            document_type="lc",
            classification_confidence=0.98,
            classification_status="confirmed",
            page_count=1,
            original_filename="LC_MCP.pdf",
            stored_path=":memory:LC_MCP.pdf",
            sha256="a" * 64,
            file_size=1024,
            mime_type="application/pdf",
            status="processed",
            version=1,
            uploaded_by=u_owner.id,
        )
        doc_inv = Document(
            audit_id=audit_alpha.id,
            document_type="commercial_invoice",
            classification_confidence=0.97,
            classification_status="confirmed",
            page_count=1,
            original_filename="INV_MCP.pdf",
            stored_path=":memory:INV_MCP.pdf",
            sha256="b" * 64,
            file_size=1024,
            mime_type="application/pdf",
            status="processed",
            version=1,
            uploaded_by=u_owner.id,
        )
        db.add_all([doc_lc, doc_inv])
        db.flush()

        db.add_all(
            [
                ExtractedField(
                    document_id=doc_lc.id,
                    field="amount",
                    raw_value="USD 100000.00",
                    normalized_value="100000.00",
                    confidence=0.99,
                    page=1,
                    evidence_text="AMOUNT USD 100,000.00",
                ),
                ExtractedField(
                    document_id=doc_inv.id,
                    field="total_amount",
                    raw_value="USD 105000.00",
                    normalized_value="105000.00",
                    confidence=0.98,
                    page=1,
                    evidence_text="TOTAL INVOICE AMOUNT: USD 105,000.00",
                ),
            ]
        )

        db.add(
            ComparisonResult(
                audit_id=audit_alpha.id,
                comparison_id="AMT-001",
                category="financial",
                field="total_amount",
                expected="100000.00",
                actual="105000.00",
                difference="+5000.00",
                rule_reference="UCP 600 Art. 18(b)",
                result="potential_discrepancy",
                evidence=[],
            )
        )

        finding_alpha = Finding(
            audit_id=audit_alpha.id,
            category="financial",
            title="Invoice total exceeds LC amount",
            description="Commercial invoice exceeds credit amount by USD 5,000.00.",
            severity="critical",
            status="open",
            rule_reference="UCP 600 Art. 18(b)",
            related_documents=[{"document_id": doc_inv.id, "filename": "INV_MCP.pdf"}],
            related_fields=["total_amount"],
            expected_value="100000.00",
            actual_value="105000.00",
            difference="+5000.00",
            evidence=[
                {
                    "document_id": doc_inv.id,
                    "filename": "INV_MCP.pdf",
                    "page": 1,
                    "field": "total_amount",
                    "evidence_text": "USD 105,000.00",
                }
            ],
            suggested_action="Obtain LC amendment or re-issue invoice within credit limit.",
        )
        finding_beta = Finding(
            audit_id=audit_beta.id,
            category="shipment",
            title="Beta late shipment",
            description="Shipment past latest shipment date.",
            severity="high",
            status="open",
            rule_reference="UCP 600 Art. 20",
        )
        db.add_all([finding_alpha, finding_beta])
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def isolated_mcp_db():
    """Reconfigure shared SessionLocal in-place to an isolated in-memory SQLite DB per MCP test module."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    _seed_mcp_db(TestSession)

    orig_engine = app_db.engine
    app_db.engine = engine
    app_db.SessionLocal.configure(bind=engine)

    from app.database import get_db
    from app.main import app

    def _override_get_db():
        db = app_db.SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield app_db.SessionLocal
    finally:
        app.dependency_overrides.clear()
        app_db.engine = orig_engine
        app_db.SessionLocal.configure(bind=orig_engine)
        Base.metadata.drop_all(bind=engine)
