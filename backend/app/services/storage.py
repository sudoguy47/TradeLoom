"""Private local object storage (drop-in S3-compatible layout) + upload validation."""
import hashlib
import re
from pathlib import Path

from ..config import get_settings

settings = get_settings()

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_NAME = 180

_MAGIC = [
    (b"%PDF", "pdf", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_filename(name: str) -> str:
    name = Path(name or "document").name  # strip any path components
    name = re.sub(r"[^A-Za-z0-9._\- ]", "_", name).strip()
    return name[:MAX_NAME] or "document"


def validate_upload(filename: str, data: bytes) -> tuple[str, str]:
    """Returns (detected_mime, ext) or raises ValueError with a user-safe message."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"File type '{ext or 'unknown'}' is not supported. Upload PDF, JPG or PNG.")
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(data) == 0:
        raise ValueError("The uploaded file is empty.")
    if len(data) > limit:
        raise ValueError(f"File exceeds the {settings.MAX_UPLOAD_MB} MB limit.")
    head = data[:16]
    for magic, _ext, mime in _MAGIC:
        if head.startswith(magic):
            detected_ext = "jpg" if mime == "image/jpeg" else ("png" if mime == "image/png" else "pdf")
            return mime, detected_ext
    raise ValueError("File content does not match a supported format (PDF, JPG, PNG).")


def save_document(org_id: str, audit_id: str, doc_id: str, filename: str, data: bytes) -> str:
    """Store file at STORAGE_DIR/<org>/<audit>/<doc_id>_<safe_name>. Returns absolute path."""
    base = Path(settings.STORAGE_DIR).resolve() / org_id / audit_id
    base.mkdir(parents=True, exist_ok=True)
    dest = base / f"{doc_id}_{safe_filename(filename)}"
    dest.write_bytes(data)
    return str(dest)


def resolve_owned_path(path: str) -> Path:
    p = Path(path).resolve()
    base = Path(settings.STORAGE_DIR).resolve()
    if not str(p).startswith(str(base)):
        raise ValueError("Invalid file path")
    return p


def verify_file_integrity(file_path: str, expected_sha256: str) -> bool:
    """Verify SHA-256 checksum of stored file on disk matches expected digest."""
    p = resolve_owned_path(file_path)
    if not p.exists():
        return False
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    return digest.lower() == expected_sha256.lower()
