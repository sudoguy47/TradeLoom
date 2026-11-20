"""Pytest fixtures: in-memory isolated database, test client, and seeded test users."""
import os
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure tests know where backend root is
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import Base, get_db
from app.main import app
from app.models import Audit, Document, Finding, Organization, OrganizationMember, User
from app.security import create_access_token, hash_password


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session(test_engine):
    connection = test_engine.connect()
    transaction = connection.begin()
    session_factory = sessionmaker(bind=connection, autocommit=False, autoflush=False)
    session = session_factory()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(scope="function")
def client(db_session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def test_setup(db_session):
    """
    Set up two organizations:
      - Org Alpha
      - Org Beta
    Users:
      - user_dual: 'owner' in Org Alpha, 'viewer' in Org Beta
      - user_beta_auditor: 'auditor' in Org Beta only
      - user_outsider: active user with no org membership
    Audits:
      - audit_alpha: in Org Alpha
      - audit_beta: in Org Beta
    Documents:
      - doc_alpha: in audit_alpha
      - doc_beta: in audit_beta
    Findings:
      - finding_alpha: in audit_alpha
      - finding_beta: in audit_beta
    """
    pwd = hash_password("Secret123!")

    # Organizations
    org_alpha = Organization(id="org-alpha-111", name="Alpha Export Ltd", slug="alpha-export")
    org_beta = Organization(id="org-beta-222", name="Beta Logistics Corp", slug="beta-logistics")
    db_session.add_all([org_alpha, org_beta])
    db_session.flush()

    # Users
    user_dual = User(
        id=str(uuid.uuid4()),
        email="dual@tradeloom.app",
        password_hash=pwd,
        full_name="Dual Org User",
        is_active=True,
    )
    user_beta_auditor = User(
        id=str(uuid.uuid4()),
        email="beta_auditor@tradeloom.app",
        password_hash=pwd,
        full_name="Beta Auditor",
        is_active=True,
    )
    user_outsider = User(
        id=str(uuid.uuid4()),
        email="outsider@tradeloom.app",
        password_hash=pwd,
        full_name="No Org User",
        is_active=True,
    )
    db_session.add_all([user_dual, user_beta_auditor, user_outsider])
    db_session.flush()

    # Memberships
    m_dual_alpha = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=org_alpha.id,
        user_id=user_dual.id,
        role="owner",
    )
    m_dual_beta = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=org_beta.id,
        user_id=user_dual.id,
        role="viewer",
    )
    m_beta_auditor = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=org_beta.id,
        user_id=user_beta_auditor.id,
        role="auditor",
    )
    db_session.add_all([m_dual_alpha, m_dual_beta, m_beta_auditor])
    db_session.flush()

    # Audits
    audit_alpha = Audit(
        id=str(uuid.uuid4()),
        organization_id=org_alpha.id,
        reference="TG-ALPHA-001",
        lc_number="LC-ALPHA-99",
        applicant="Alpha Applicant",
        beneficiary="Alpha Beneficiary",
        status="review_required",
        owner_id=user_dual.id,
    )
    audit_beta = Audit(
        id=str(uuid.uuid4()),
        organization_id=org_beta.id,
        reference="TG-BETA-001",
        lc_number="LC-BETA-88",
        applicant="Beta Applicant",
        beneficiary="Beta Beneficiary",
        status="review_required",
        owner_id=user_beta_auditor.id,
    )
    db_session.add_all([audit_alpha, audit_beta])
    db_session.flush()

    # Documents
    doc_alpha = Document(
        id=str(uuid.uuid4()),
        audit_id=audit_alpha.id,
        document_type="commercial_invoice",
        original_filename="alpha_invoice.pdf",
        stored_path="storage/org-alpha-111/doc_alpha.pdf",
        mime_type="application/pdf",
        file_size=1024,
        sha256="alpha_hash",
        status="processed",
        uploaded_by=user_dual.id,
    )
    doc_beta = Document(
        id=str(uuid.uuid4()),
        audit_id=audit_beta.id,
        document_type="packing_list",
        original_filename="beta_packing.pdf",
        stored_path="storage/org-beta-222/doc_beta.pdf",
        mime_type="application/pdf",
        file_size=2048,
        sha256="beta_hash",
        status="processed",
        uploaded_by=user_beta_auditor.id,
    )
    db_session.add_all([doc_alpha, doc_beta])
    db_session.flush()

    # Findings
    finding_alpha = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit_alpha.id,
        category="amount",
        title="Amount mismatch in Alpha",
        description="Invoice exceeds LC amount",
        severity="high",
        status="open",
        rule_reference="UCP600-Art18",
    )
    finding_beta = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit_beta.id,
        category="date",
        title="Late shipment in Beta",
        description="Shipment past expiry",
        severity="critical",
        status="open",
        rule_reference="UCP600-Art14c",
    )
    db_session.add_all([finding_alpha, finding_beta])
    db_session.commit()

    return {
        "org_alpha": org_alpha,
        "org_beta": org_beta,
        "user_dual": user_dual,
        "token_dual": create_access_token(user_dual.id),
        "user_beta_auditor": user_beta_auditor,
        "token_beta_auditor": create_access_token(user_beta_auditor.id),
        "user_outsider": user_outsider,
        "token_outsider": create_access_token(user_outsider.id),
        "audit_alpha": audit_alpha,
        "audit_beta": audit_beta,
        "doc_alpha": doc_alpha,
        "doc_beta": doc_beta,
        "finding_alpha": finding_alpha,
        "finding_beta": finding_beta,
    }
