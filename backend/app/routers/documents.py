"""Document upload, classification, download, reprocess, extraction review & verification with strict multi-tenant authorization."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..config import get_settings
from ..database import get_db
from ..deps import (
    get_current_user,
    get_user_org_membership,
    verify_audit_access,
    verify_document_access,
)
from ..models import (
    Document,
    ExtractedField,
    User,
)
from ..services.ai_config import resolve_ai_config
from ..services.audit_service import extract_document, log_event
from ..services.extraction import (
    classify_document,
    extract_pages,
)
from ..services.storage import (
    resolve_owned_path,
    safe_filename,
    save_document,
    sha256_bytes,
    validate_upload,
)

settings = get_settings()

router = APIRouter(prefix="/api/v1", tags=["documents"])

DOC_TYPES = {
    "lc",
    "commercial_invoice",
    "packing_list",
    "bill_of_lading",
    "certificate_of_origin",
    "insurance_certificate",
    "inspection_certificate",
    "other",
}
DOC_TYPE_LABELS = {
    "lc": "Letter of Credit",
    "commercial_invoice": "Commercial Invoice",
    "packing_list": "Packing List",
    "bill_of_lading": "Bill of Lading",
    "certificate_of_origin": "Certificate of Origin",
    "insurance_certificate": "Insurance Certificate",
    "inspection_certificate": "Inspection Certificate",
    "other": "Other",
}


def _serialize_doc(d: Document) -> dict:
    return {
        "id": d.id,
        "audit_id": d.audit_id,
        "document_type": d.document_type,
        "document_type_label": DOC_TYPE_LABELS.get(d.document_type, "Other"),
        "classification_confidence": d.classification_confidence,
        "classification_status": d.classification_status,
        "page_count": d.page_count,
        "original_filename": d.original_filename,
        "file_size": d.file_size,
        "mime_type": d.mime_type,
        "status": d.status,
        "sha256": d.sha256,
        "version": d.version,
        "parent_document_id": d.parent_document_id,
        "uploaded_by": d.uploaded_by,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


@router.post("/audits/{audit_id}/documents")
async def upload_documents(
    audit_id: str,
    files: list[UploadFile] = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    audit, membership = verify_audit_access(db, user, audit_id, min_role="auditor")
    org_id = audit.organization_id

    results = []
    for f in files:
        original_name = safe_filename(f.filename or "document.pdf")
        data = await f.read()
        try:
            mime, _ext = validate_upload(original_name, data)
        except ValueError as e:
            results.append({"filename": original_name, "ok": False, "error": str(e)})
            continue

        digest = sha256_bytes(data)
        duplicate = (
            db.query(Document)
            .filter(Document.audit_id == audit.id, Document.sha256 == digest)
            .first()
        )
        if duplicate:
            results.append({"filename": original_name, "ok": False, "error": f"Duplicate of “{duplicate.original_filename}”.", "duplicate": True})
            continue

        doc = Document(
            id=str(uuid.uuid4()),
            audit_id=audit.id,
            document_type="other",
            classification_confidence=0.0,
            classification_status="needs_review",
            original_filename=original_name,
            mime_type=mime,
            file_size=len(data),
            sha256=digest,
            status="uploaded",
            page_count=1,
            uploaded_by=user.id,
        )
        # Derive storage path, then classify
        doc.stored_path = save_document(org_id, audit.id, doc.id, original_name, data)

        from ..services.extraction import inspect_pdf
        try:
            # PDF inspection/rendering is CPU+IO heavy: keep it off the event loop.
            meta = await run_in_threadpool(inspect_pdf, doc.stored_path) if mime == "application/pdf" else {"page_count": 1, "text_chars": 0, "is_scanned": True}
            doc.page_count = meta["page_count"]
        except ValueError as e:
            from pathlib import Path
            try:
                Path(doc.stored_path).unlink(missing_ok=True)
            except Exception:  # nosec B110
                pass
            results.append({"filename": original_name, "ok": False, "error": str(e)})
            continue

        pages = await run_in_threadpool(extract_pages, doc.stored_path) if (mime == "application/pdf" or mime.startswith("image/")) else []
        text = "\n".join(p.text for p in pages)
        dtype, conf = classify_document(text, original_name) if text.strip() else ("other", 0.3)
        doc.document_type = dtype
        doc.classification_confidence = conf
        doc.classification_status = "confirmed" if conf >= 0.75 else "needs_review"

        db.add(doc)
        db.flush()
        log_event(db, org_id, audit.id, "document_uploaded", f"Uploaded {original_name} (classified as {dtype}, {doc.page_count} page(s)).", user)
        results.append({"filename": original_name, "ok": True, "document": _serialize_doc(doc)})

    if audit.status in ("draft", "uploading"):
        audit.status = "uploading"
    db.commit()
    return {"results": results}


@router.get("/audits/{audit_id}/documents")
def list_documents(audit_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit, _ = verify_audit_access(db, user, audit_id, min_role="viewer")
    docs = db.query(Document).filter(Document.audit_id == audit.id).order_by(Document.created_at).all()
    return {"items": [_serialize_doc(d) for d in docs]}


@router.get("/documents/{document_id}")
def get_document(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, _ = verify_document_access(db, user, document_id, min_role="viewer")
    return _serialize_doc(doc)


@router.get("/documents/{document_id}/download")
def download_document(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, _ = verify_document_access(db, user, document_id, min_role="viewer")
    try:
        path = resolve_owned_path(doc.stored_path)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    return FileResponse(path, media_type=doc.mime_type, filename=doc.original_filename)


@router.post("/documents/{document_id}/versions")
async def upload_document_version(
    document_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a new immutable version of an existing document and compute Revision Impact Analysis."""
    old_doc, audit, _ = verify_document_access(db, user, document_id, min_role="auditor")
    org_id = audit.organization_id
    original_name = safe_filename(file.filename or old_doc.original_filename)
    data = await file.read()
    try:
        mime, _ext = validate_upload(original_name, data)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e

    digest = sha256_bytes(data)
    root_id = old_doc.parent_document_id or old_doc.id
    max_v = (
        db.query(Document)
        .filter(
            Document.audit_id == audit.id,
            (Document.id == root_id) | (Document.parent_document_id == root_id),
        )
        .all()
    )
    next_version = max([d.version or 1 for d in max_v] + [old_doc.version or 1]) + 1

    new_doc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type=old_doc.document_type,
        classification_confidence=old_doc.classification_confidence,
        classification_status="confirmed",
        original_filename=original_name,
        mime_type=mime,
        file_size=len(data),
        sha256=digest,
        status="uploaded",
        page_count=1,
        version=next_version,
        parent_document_id=root_id,
        uploaded_by=user.id,
    )
    new_doc.stored_path = save_document(org_id, audit.id, new_doc.id, original_name, data)
    from ..services.extraction import inspect_pdf

    try:
        meta = await run_in_threadpool(inspect_pdf, new_doc.stored_path) if mime == "application/pdf" else {"page_count": 1}
        new_doc.page_count = meta["page_count"]
    except ValueError as e:
        from pathlib import Path

        Path(new_doc.stored_path).unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e

    db.add(new_doc)
    db.flush()

    pages = await run_in_threadpool(extract_pages, new_doc.stored_path) if (mime == "application/pdf" or mime.startswith("image/")) else []
    if pages:
        ai_config = resolve_ai_config(db, org_id)
        extract_document(db, new_doc, None, pages, ai_config)
        new_doc.status = "processed"
    db.flush()

    from ..services.replay import analyze_document_revision_impact

    impact = analyze_document_revision_impact(db, audit, old_doc, new_doc, actor=user)
    db.commit()
    db.refresh(new_doc)
    return {"document": _serialize_doc(new_doc), "revision_impact": impact}


@router.get("/documents/{document_id}/versions")
def list_document_versions(
    document_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List immutable version lineage for a document."""
    doc, audit, _ = verify_document_access(db, user, document_id, min_role="viewer")
    root_id = doc.parent_document_id or doc.id
    versions = (
        db.query(Document)
        .filter(
            Document.audit_id == audit.id,
            (Document.id == root_id) | (Document.parent_document_id == root_id),
        )
        .order_by(Document.version.asc())
        .all()
    )
    return {"root_document_id": root_id, "items": [_serialize_doc(v) for v in versions]}


@router.get("/documents/{document_id}/compare/{other_id}")
def compare_versions_endpoint(
    document_id: str,
    other_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Side-by-side extracted field comparison between two immutable document versions."""
    base_doc, audit, _ = verify_document_access(db, user, document_id, min_role="viewer")
    target_doc, other_audit, _ = verify_document_access(db, user, other_id, min_role="viewer")
    if other_audit.id != audit.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Target document version not found in this audit.")
    from ..services.replay import compare_document_versions

    return compare_document_versions(db, base_doc, target_doc)


class ClassificationUpdate(BaseModel):
    document_type: str


@router.patch("/documents/{document_id}/classification")
def reclassify(document_id: str, payload: ClassificationUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, membership = verify_document_access(db, user, document_id, min_role="auditor")
    org_id = audit.organization_id
    if payload.document_type not in DOC_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown document type.")
    doc.document_type = payload.document_type
    doc.classification_status = "confirmed"
    doc.classification_confidence = 1.0
    pages = extract_pages(doc.stored_path) if (doc.mime_type == "application/pdf" or (doc.mime_type or "").startswith("image/")) else []
    if pages:
        doc.page_count = len(pages)
        ai_config = resolve_ai_config(db, org_id)
        extract_document(db, doc, None, pages, ai_config)
    log_event(db, org_id, audit.id, "document_reclassified", f"{doc.original_filename} reclassified as {payload.document_type}.", user)
    db.commit()
    return _serialize_doc(doc)


@router.post("/documents/{document_id}/reprocess")
def reprocess(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, membership = verify_document_access(db, user, document_id, min_role="auditor")
    org_id = audit.organization_id
    pages = extract_pages(doc.stored_path) if (doc.mime_type == "application/pdf" or (doc.mime_type or "").startswith("image/")) else []
    if not pages:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No text could be extracted from this file. OCR is required for scanned images.")
    doc.page_count = len(pages)
    ai_config = resolve_ai_config(db, org_id)
    fields = extract_document(db, doc, None, pages, ai_config)
    log_event(db, org_id, audit.id, "document_reprocessed", f"{doc.original_filename} reprocessed.", user)
    db.commit()
    return {"ok": True, "fields": len(fields)}


def _field_payload(f: ExtractedField) -> dict:
    return {
        "id": f.id,
        "document_id": f.document_id,
        "extraction_run_id": f.extraction_run_id,
        "field": f.field,
        "field_name": f.field,
        "raw_value": f.raw_value,
        "original_value": f.raw_value,
        "normalized_value": f.normalized_value,
        "confidence": f.confidence,
        "page": f.page,
        "page_number": f.page,
        "evidence_text": f.evidence_text,
        "bounding_box": f.bounding_box,
        "extraction_method": f.extraction_method,
        "is_valid": f.is_valid,
        "validation_status": f.validation_status,
        "verification_status": f.verification_status,
        "disagreement_notes": f.disagreement_notes,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


@router.get("/documents/{document_id}/extraction")
def get_extraction(document_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, _ = verify_document_access(db, user, document_id, min_role="viewer")
    fields = db.query(ExtractedField).filter(ExtractedField.document_id == doc.id).order_by(ExtractedField.field).all()
    return {
        "document": _serialize_doc(doc),
        "fields": [_field_payload(f) for f in fields],
        "fields_verified": sum(1 for f in fields if f.verification_status == "verified"),
        "fields_total": len(fields),
    }


class FieldPatch(BaseModel):
    field_id: str
    raw_value: Optional[str] = None
    normalized_value: Optional[str] = None
    verification_status: Optional[str] = None  # pending|verified|corrected


class FieldsPatchRequest(BaseModel):
    fields: list[FieldPatch]


@router.patch("/documents/{document_id}/extraction/fields")
def patch_fields(document_id: str, payload: FieldsPatchRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, membership = verify_document_access(db, user, document_id, min_role="auditor")
    org_id = audit.organization_id
    updated = 0
    for patch in payload.fields:
        row = db.get(ExtractedField, patch.field_id)
        if not row or row.document_id != doc.id:
            continue
        changed = False
        if patch.raw_value is not None and patch.raw_value != row.raw_value:
            row.raw_value = patch.raw_value
            changed = True
        if patch.normalized_value is not None and patch.normalized_value != row.normalized_value:
            row.normalized_value = patch.normalized_value
            changed = True
        if patch.verification_status in ("pending", "verified", "corrected"):
            if patch.verification_status == "verified":
                row.verification_status = "verified"
            elif changed:
                row.verification_status = "corrected"
            elif patch.verification_status != row.verification_status:
                row.verification_status = patch.verification_status
        elif changed:
            row.verification_status = "corrected"
        updated += 1
    if updated:
        log_event(db, org_id, audit.id, "fields_corrected", f"{updated} field(s) updated on {doc.original_filename}.", user)
    db.commit()
    return {"ok": True, "updated": updated}


class VerifyRequest(BaseModel):
    field_ids: Optional[list[str]] = None  # default: all


@router.post("/documents/{document_id}/verify")
def verify_fields(document_id: str, payload: VerifyRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc, audit, membership = verify_document_access(db, user, document_id, min_role="auditor")
    org_id = audit.organization_id
    q = db.query(ExtractedField).filter(ExtractedField.document_id == doc.id)
    if payload.field_ids:
        q = q.filter(ExtractedField.id.in_(payload.field_ids))
    count = q.update({"verification_status": "verified"}, synchronize_session=False)
    log_event(db, org_id, audit.id, "fields_verified", f"{count} field(s) verified on {doc.original_filename}.", user)
    db.commit()
    return {"ok": True, "verified": count}


@router.get("/documents")
def list_all_documents(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    membership = get_user_org_membership(user, db, org_id=x_organization_id)
    org_id = membership.organization_id
    from ..models import Audit as _Audit
    audit_ids = db.query(_Audit.id).filter(_Audit.organization_id == org_id).scalars().all()
    if not audit_ids:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}
    q = db.query(Document).filter(Document.audit_id.in_(audit_ids))
    total = q.count()
    docs = q.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serialize_doc(d) for d in docs], "total": total, "page": page, "page_size": page_size}
