"""Tests for worker recovery and interrupted audit resolution."""
import pytest
from sqlalchemy.orm import Session

from app.models import Audit, AuditEvent, Document, ExtractionRun, Organization, User
from app.services.audit_service import recover_interrupted_audits


def test_recover_interrupted_audits(db_session: Session):
    # Setup test org and user
    org = Organization(name="Recovery Org", slug="recovery-org")
    user = User(email="rec@example.com", full_name="Rec User", password_hash="hash")
    db_session.add_all([org, user])
    db_session.flush()

    # Create stuck audit
    stuck_audit = Audit(
        organization_id=org.id,
        reference="TG-STUCK-001",
        owner_id=user.id,
        status="auditing",
    )
    # Create normal audit
    normal_audit = Audit(
        organization_id=org.id,
        reference="TG-NORMAL-001",
        owner_id=user.id,
        status="completed",
    )
    db_session.add_all([stuck_audit, normal_audit])
    db_session.flush()

    # Create document mid-processing
    doc = Document(
        audit_id=stuck_audit.id,
        original_filename="invoice.pdf",
        stored_path="test/path.pdf",
        sha256="fakehash",
        document_type="commercial_invoice",
        status="processing",
        uploaded_by=user.id,
    )
    # Create active extraction run
    run = ExtractionRun(
        audit_id=stuck_audit.id,
        status="running",
        log=[{"ts": "2026-01-01T00:00:00Z", "message": "Starting"}],
    )
    db_session.add_all([doc, run])
    db_session.commit()

    # Run recovery
    count = recover_interrupted_audits(db_session)
    assert count == 1

    # Verify audit state
    db_session.refresh(stuck_audit)
    assert stuck_audit.status == "review_required"
    assert "interrupted" in stuck_audit.error_message.lower()

    # Verify document state
    db_session.refresh(doc)
    assert doc.status == "pending"

    # Verify run state
    db_session.refresh(run)
    assert run.status == "failed"
    assert "restart" in run.error.lower()

    # Verify audit event
    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.audit_id == stuck_audit.id, AuditEvent.event_type == "audit_recovered")
        .all()
    )
    assert len(events) == 1

    # Running recovery again should find 0 stuck audits
    assert recover_interrupted_audits(db_session) == 0
