"""Tests for ExtractedField provenance persistence, API serialization, and non-destructive migration."""
import sqlite3
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import fitz
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.models import Audit, Document, ExtractedField, LetterOfCredit
from app.services.audit_service import extract_document, run_audit_pipeline, save_extracted_fields
from app.services.document_ai.evidence import PersistedExtractedFieldSchema
from app.services.extraction import PageText


def _make_swift_lc_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()
    text = (
        ":20:LC-PERSIST-001\n"
        ":31C:260115\n"
        ":31D:261231DHAKA\n"
        ":32B:USD150000,00\n"
        ":39A:05/05\n"
        ":44E:CHITTAGONG\n"
        ":44F:HAMBURG\n"
        ":44C:261130\n"
        ":45A:100% COTTON SHIRTS\n"
        ":50:GLOBAL BUYER GMBH\n"
        ":59:APEX EXPORTS LTD\n"
    )
    page.insert_text((50, 60), text, fontsize=10)
    doc.save(str(path))
    doc.close()


def test_save_extracted_fields_preserves_provenance_without_fabrication(db_session, test_setup):
    audit = test_setup["audit_alpha"]
    user = test_setup["user_dual"]
    doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="lc",
        original_filename="lc.pdf",
        stored_path="/tmp/lc.pdf",
        status="uploaded",
        uploaded_by=user.id,
    )
    db_session.add(doc)
    db_session.flush()

    rows = save_extracted_fields(
        db_session,
        doc,
        [
            {
                "field": "lc_number",
                "raw_value": "LC-2026-001",
                "normalized_value": "LC2026001",
                "confidence": 0.98,
                "page": 1,
                "bbox": [10.5, 20.0, 120.5, 35.0],
                "evidence_text": ":20:LC-2026-001",
                "extraction_method": "swift_mt700",
                "is_valid": True,
                "validation_status": "valid",
                "verification_status": "pending",
                "disagreement_notes": None,
            },
            {
                # Missing optional provenance must remain None (never fabricated)
                "field": "currency",
                "raw_value": "USD",
                "normalized_value": "USD",
                "confidence": None,
                "page": None,
                "bbox": None,
                "evidence_text": "USD",
                "extraction_method": "llm_grounded",
                "is_valid": None,
                "validation_status": None,
                "disagreement_notes": None,
            },
        ],
    )
    db_session.commit()

    f_lc = db_session.query(ExtractedField).filter(ExtractedField.id == rows[0].id).one()
    assert f_lc.bounding_box == [10.5, 20.0, 120.5, 35.0]
    assert f_lc.extraction_method == "swift_mt700"
    assert f_lc.is_valid is True
    assert f_lc.validation_status == "valid"
    assert f_lc.disagreement_notes is None
    assert f_lc.created_at is not None
    assert f_lc.field_name == "lc_number"
    assert f_lc.original_value == "LC-2026-001"
    assert f_lc.page_number == 1

    # Validate Pydantic schema compatibility
    schema_obj = PersistedExtractedFieldSchema.model_validate(f_lc)
    assert schema_obj.bounding_box == [10.5, 20.0, 120.5, 35.0]
    assert schema_obj.extraction_method == "swift_mt700"

    f_curr = db_session.query(ExtractedField).filter(ExtractedField.id == rows[1].id).one()
    assert f_curr.bounding_box is None
    assert f_curr.is_valid is None
    assert f_curr.validation_status is None
    assert f_curr.confidence is None
    assert f_curr.page is None


def test_disagreement_and_invalid_status_survive_pipeline(db_session, test_setup):
    audit = test_setup["audit_alpha"]
    user = test_setup["user_dual"]
    doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="bill_of_lading",
        original_filename="bl.pdf",
        stored_path="/tmp/bl.pdf",
        status="uploaded",
        uploaded_by=user.id,
    )
    db_session.add(doc)
    db_session.flush()

    pages = [
        PageText(
            page=1,
            text="OCEAN BILL OF LADING\nB/L No: BL-100\nRemark: 5 cartons damaged\nShipped on Board Date: 2026-05-01",
            blocks=[{"bbox": [12.0, 44.0, 210.0, 58.0], "text": "B/L No: BL-100"}],
        )
    ]

    mock_llm = [
        {
            "field": "bl_number",
            "raw_value": "BL-999",
            "normalized_value": "BL999",
            "confidence": 0.85,
            "page": 1,
            "bbox": None,
            "bounding_box": None,
            "evidence_text": "BL-999",
            "verification_status": "pending",
            "extraction_method": "llm_grounded",
            "is_valid": None,
            "validation_status": None,
            "disagreement_notes": None,
        }
    ]
    with patch("app.services.audit_service.llm_extract", return_value=mock_llm):
        extract_document(db_session, doc, None, pages, ai_config=None)
    db_session.commit()

    bl_field = (
        db_session.query(ExtractedField)
        .filter(ExtractedField.document_id == doc.id, ExtractedField.field == "bl_number")
        .one()
    )
    assert bl_field.raw_value == "BL-100"
    assert bl_field.bounding_box == [12.0, 44.0, 210.0, 58.0]
    assert bl_field.verification_status == "needs_review"
    assert bl_field.validation_status == "needs_review"
    assert "BL-999" in (bl_field.disagreement_notes or "")

    clean_field = (
        db_session.query(ExtractedField)
        .filter(ExtractedField.document_id == doc.id, ExtractedField.field == "clean_on_board_status")
        .one()
    )
    assert clean_field.is_valid is False
    assert clean_field.validation_status == "invalid"


def test_api_reprocess_and_extraction_endpoints_preserve_provenance(client, db_session, test_setup):
    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]
    headers = {"Authorization": f"Bearer {test_setup['token_dual']}", "X-Organization-Id": org.id}

    with tempfile.TemporaryDirectory() as tmp_dir:
        pdf_path = Path(tmp_dir) / "swift_lc.pdf"
        _make_swift_lc_pdf(pdf_path)

        audit = Audit(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            reference="TG-PERSIST-API-01",
            owner_id=user.id,
            status="draft",
        )
        db_session.add(audit)
        db_session.flush()

        doc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="lc",
            original_filename="swift_lc.pdf",
            stored_path=str(pdf_path),
            mime_type="application/pdf",
            file_size=pdf_path.stat().st_size,
            sha256="persist_sha",
            status="uploaded",
            classification_status="confirmed",
            uploaded_by=user.id,
        )
        db_session.add(doc)
        db_session.commit()

        # 1. Run full pipeline
        res = run_audit_pipeline(db_session, audit, actor=user)
        assert res["ok"] is True

        # Verify LetterOfCredit.raw retains provenance
        lc_rec = db_session.query(LetterOfCredit).filter(LetterOfCredit.audit_id == audit.id).one()
        assert lc_rec.raw["lc_number"]["extraction_method"] == "swift_mt700"
        assert lc_rec.raw["lc_number"]["bounding_box"] is not None

        # 2. Reprocess endpoint must preserve provenance too
        reproc = client.post(f"/api/v1/documents/{doc.id}/reprocess", headers=headers)
        assert reproc.status_code == 200, reproc.text

        # 3. Extraction API returns provenance alongside legacy keys
        ext = client.get(f"/api/v1/documents/{doc.id}/extraction", headers=headers)
        assert ext.status_code == 200
        fields = ext.json()["fields"]
        lc_num = next(f for f in fields if f["field"] == "lc_number")
        assert lc_num["field_name"] == "lc_number"
        assert lc_num["original_value"] == "LC-PERSIST-001"
        assert lc_num["page_number"] == 1
        assert lc_num["extraction_method"] == "swift_mt700"
        assert isinstance(lc_num["bounding_box"], list) and len(lc_num["bounding_box"]) == 4
        assert lc_num["is_valid"] is True
        assert lc_num["created_at"] is not None

        # 4. Comparison matrix includes provenance
        mat = client.get(f"/api/v1/audits/{audit.id}/comparison-matrix", headers=headers)
        assert mat.status_code == 200
        lc_row = next(r for r in mat.json()["rows"] if r["field"] == "lc_number")
        assert lc_row["cells"]["lc"]["extraction_method"] == "swift_mt700"
        assert lc_row["cells"]["lc"]["bounding_box"] is not None


def test_alembic_migration_preserves_existing_records():
    """Verify non-destructive Alembic upgrade/downgrade on a pre-migration SQLite DB."""
    backend_dir = Path(__file__).resolve().parents[2]
    alembic_ini = backend_dir / "alembic.ini"

    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "legacy.db"
        db_url = f"sqlite:///{db_path.as_posix()}"

        cfg = Config(str(alembic_ini))
        cfg.set_main_option("sqlalchemy.url", db_url)

        # Simulate legacy baseline database at 874d1b64ae40 without new columns
        conn = sqlite3.connect(db_path)
        conn.executescript(
            """
            CREATE TABLE organizations (id TEXT PRIMARY KEY, name TEXT NOT NULL, slug TEXT NOT NULL UNIQUE, retention_days INTEGER, created_at DATETIME);
            CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL, password_hash TEXT NOT NULL, is_active BOOLEAN, created_at DATETIME);
            CREATE TABLE audits (id TEXT PRIMARY KEY, organization_id TEXT NOT NULL, reference TEXT NOT NULL, lc_number TEXT, applicant TEXT, beneficiary TEXT, transaction_type TEXT, currency TEXT, description TEXT, status TEXT, owner_id TEXT NOT NULL, error_message TEXT, completed_at DATETIME, created_at DATETIME, updated_at DATETIME);
            CREATE TABLE documents (id TEXT PRIMARY KEY, audit_id TEXT NOT NULL, document_type TEXT, classification_confidence FLOAT, classification_status TEXT, page_count INTEGER, original_filename TEXT NOT NULL, stored_path TEXT NOT NULL, sha256 TEXT, mime_type TEXT, file_size INTEGER, status TEXT, version INTEGER, parent_document_id TEXT, uploaded_by TEXT NOT NULL, created_at DATETIME);
            CREATE TABLE extraction_runs (id TEXT PRIMARY KEY, audit_id TEXT NOT NULL, status TEXT, log TEXT, error TEXT, started_at DATETIME, completed_at DATETIME);
            CREATE TABLE extracted_fields (
                id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                extraction_run_id TEXT,
                field VARCHAR(120) NOT NULL,
                raw_value TEXT,
                normalized_value TEXT,
                confidence FLOAT,
                page INTEGER,
                evidence_text TEXT,
                verification_status VARCHAR(20),
                updated_at DATETIME
            );
            INSERT INTO extracted_fields (id, document_id, field, raw_value, normalized_value, confidence, page, evidence_text, verification_status)
            VALUES ('legacy-1', 'doc-1', 'lc_number', 'LC-OLD-1', 'LCOLD1', 0.9, 1, 'LC-OLD-1', 'verified');
            """
        )
        conn.commit()
        conn.close()

        command.stamp(cfg, "874d1b64ae40")
        command.upgrade(cfg, "head")

        engine = create_engine(db_url)
        cols = {c["name"] for c in inspect(engine).get_columns("extracted_fields")}
        for expected_col in (
            "bounding_box",
            "extraction_method",
            "is_valid",
            "validation_status",
            "disagreement_notes",
            "created_at",
        ):
            assert expected_col in cols

        # Existing record survived intact
        conn = sqlite3.connect(db_path)
        row = conn.execute(
            "SELECT id, field, raw_value, verification_status, bounding_box FROM extracted_fields WHERE id='legacy-1'"
        ).fetchone()
        conn.close()
        assert row == ("legacy-1", "lc_number", "LC-OLD-1", "verified", None)

        # Downgrade cleanly drops only added columns while preserving existing record
        command.downgrade(cfg, "874d1b64ae40")
        cols_after_down = {c["name"] for c in inspect(engine).get_columns("extracted_fields")}
        assert "bounding_box" not in cols_after_down
        assert "field" in cols_after_down

        # Re-upgrade to head works idempotently
        command.upgrade(cfg, "head")
        engine.dispose()
