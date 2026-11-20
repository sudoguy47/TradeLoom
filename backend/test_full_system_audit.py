"""Comprehensive System Audit, Functional Testing & Compliance Verification for TradeLoom UCP-600.
Executes against FastAPI TestClient in-process to audit all API, pipeline, rule engine,
compliance, security, and edge-case behaviors.
"""
import io
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import (
    Audit, AuditEvent, ComparisonResult, CorrectionDraft, Document, ExtractedField,
    ExtractionRun, Finding, FindingComment, GeneratedReport, LetterOfCredit, Organization,
    OrganizationMember, User,
)
from app.services.demo_docs import (
    make_lc_pdf, make_invoice_pdf, make_packing_list_pdf, make_bol_pdf, make_certificate_pdf,
)

client = TestClient(app)

TEST_RESULTS = []

def record(test_id: str, scenario: str, expected: str, actual: str, status: str, details: str = ""):
    TEST_RESULTS.append({
        "test_id": test_id,
        "scenario": scenario,
        "expected": expected,
        "actual": actual,
        "status": status,
        "details": details,
    })
    mark = "PASS" if status == "PASS" else ("FAIL" if status == "FAIL" else "WARN")
    print(f"[{mark}] {test_id}: {scenario} -> {status}" + (f" ({details})" if details and status != "PASS" else ""))

print("=" * 80)
print("STARTING TRADELOOM FULL SYSTEM AUDIT TEST SUITE")
print("=" * 80)

# ===========================================================================
# 1. AUTHENTICATION & RBAC TESTS
# ===========================================================================
print("\n--- 1. AUTH & ACCESS CONTROL ---")

# 1.1 Login demo users
for role, email in [("Owner", "demo@tradeloom.app"), ("Auditor", "auditor@tradeloom.app"), ("Viewer", "viewer@tradeloom.app")]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "Demo@1234"})
    if r.status_code == 200 and "access_token" in r.json():
        record(f"AUTH-{role.upper()}-01", f"Login as {role}", "200 with JWT access token", f"Status {r.status_code}", "PASS")
    else:
        record(f"AUTH-{role.upper()}-01", f"Login as {role}", "200 with JWT access token", f"Status {r.status_code}: {r.text}", "FAIL")

# 1.2 Invalid password
r = client.post("/api/v1/auth/login", json={"email": "demo@tradeloom.app", "password": "WrongPassword!"})
record("AUTH-SEC-01", "Reject incorrect password", "401 Unauthorized", f"Status {r.status_code}", "PASS" if r.status_code == 401 else "FAIL")

# 1.3 Unknown user
r = client.post("/api/v1/auth/login", json={"email": "nonexistent@tradeloom.app", "password": "Demo@1234"})
record("AUTH-SEC-02", "Reject unknown email", "401 Unauthorized", f"Status {r.status_code}", "PASS" if r.status_code == 401 else "FAIL")

# 1.4 Token auth headers
owner_token = client.post("/api/v1/auth/login", json={"email": "demo@tradeloom.app", "password": "Demo@1234"}).json()["access_token"]
auditor_token = client.post("/api/v1/auth/login", json={"email": "auditor@tradeloom.app", "password": "Demo@1234"}).json()["access_token"]
viewer_token = client.post("/api/v1/auth/login", json={"email": "viewer@tradeloom.app", "password": "Demo@1234"}).json()["access_token"]

h_owner = {"Authorization": f"Bearer {owner_token}"}
h_auditor = {"Authorization": f"Bearer {auditor_token}"}
h_viewer = {"Authorization": f"Bearer {viewer_token}"}

# 1.5 Missing and invalid tokens
r = client.get("/api/v1/auth/me")
record("AUTH-SEC-03", "Reject missing Authorization header", "401 Unauthorized", f"Status {r.status_code}", "PASS" if r.status_code == 401 else "FAIL")

r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
record("AUTH-SEC-04", "Reject malformed JWT token", "401 Unauthorized", f"Status {r.status_code}", "PASS" if r.status_code == 401 else "FAIL")

# 1.6 Refresh token endpoint
refresh_tok = client.post("/api/v1/auth/login", json={"email": "demo@tradeloom.app", "password": "Demo@1234"}).json()["refresh_token"]
r = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_tok})
record("AUTH-REFRESH-01", "Token refresh with valid refresh token", "200 with new access token", f"Status {r.status_code}", "PASS" if r.status_code == 200 and "access_token" in r.json() else "FAIL")

# 1.7 Organization isolation / Multi-tenancy
print("\n--- 2. MULTI-TENANCY & DATA ISOLATION ---")
# Create a second organization and user
org2_email = f"org2_owner_{int(datetime.now().timestamp())}@test.com"
r = client.post("/api/v1/auth/register", json={
    "full_name": "Org2 Owner",
    "email": org2_email,
    "password": "Password@1234",
    "organization_name": "Second Org Ltd",
})
record("TENANT-01", "Register tenant organization 2", "201/200 with access token", f"Status {r.status_code}", "PASS" if r.status_code in (200, 201) else "FAIL")
org2_token = r.json()["access_token"]
h_org2 = {"Authorization": f"Bearer {org2_token}"}

# List audits from Org 1
r1 = client.get("/api/v1/audits", headers=h_owner)
org1_audits = r1.json()["items"]
org1_audit_id = org1_audits[0]["id"] if org1_audits else None

# Org 2 attempts to access Org 1 audit detail
if org1_audit_id:
    r_leak = client.get(f"/api/v1/audits/{org1_audit_id}", headers=h_org2)
    record("TENANT-SEC-01", "Tenant 2 cannot view Tenant 1 audit", "404 Not Found", f"Status {r_leak.status_code}", "PASS" if r_leak.status_code == 404 else "FAIL")
    
    # Org 2 attempts to list documents of Tenant 1 audit
    r_leak_docs = client.get(f"/api/v1/audits/{org1_audit_id}/documents", headers=h_org2)
    record("TENANT-SEC-02", "Tenant 2 cannot list Tenant 1 documents", "404 Not Found", f"Status {r_leak_docs.status_code}", "PASS" if r_leak_docs.status_code == 404 else "FAIL")

    # Org 2 attempts to run Tenant 1 audit
    r_leak_run = client.post(f"/api/v1/audits/{org1_audit_id}/run", headers=h_org2)
    record("TENANT-SEC-03", "Tenant 2 cannot trigger run on Tenant 1 audit", "404 Not Found", f"Status {r_leak_run.status_code}", "PASS" if r_leak_run.status_code == 404 else "FAIL")

    # Org 2 attempts to delete Tenant 1 audit
    r_leak_del = client.delete(f"/api/v1/audits/{org1_audit_id}", headers=h_org2)
    record("TENANT-SEC-04", "Tenant 2 cannot delete Tenant 1 audit", "404 Not Found", f"Status {r_leak_del.status_code}", "PASS" if r_leak_del.status_code == 404 else "FAIL")

# 1.8 Role Permissions Matrix
print("\n--- 3. ROLE-BASED ACCESS CONTROL (RBAC) MATRIX ---")
# Viewer cannot create audit
r_v_create = client.post("/api/v1/audits", headers=h_viewer, json={"reference": "TG-V-001", "lc_number": "LC-TEST"})
record("RBAC-01", "Viewer cannot create audit", "403 Forbidden", f"Status {r_v_create.status_code}", "PASS" if r_v_create.status_code == 403 else "FAIL")

# Auditor can create audit
r_a_create = client.post("/api/v1/audits", headers=h_auditor, json={"reference": f"TG-AUD-{int(datetime.now().timestamp())}", "lc_number": "LC-TEST-AUD"})
record("RBAC-02", "Auditor can create audit", "201 Created", f"Status {r_a_create.status_code}", "PASS" if r_a_create.status_code == 201 else "FAIL")
aud_audit_id = r_a_create.json()["id"] if r_a_create.status_code == 201 else None

# Auditor cannot delete audit (requires Admin/Owner rank >= 4)
if aud_audit_id:
    r_a_del = client.delete(f"/api/v1/audits/{aud_audit_id}", headers=h_auditor)
    record("RBAC-03", "Auditor cannot delete audit (requires admin/owner)", "403 Forbidden", f"Status {r_a_del.status_code}", "PASS" if r_a_del.status_code == 403 else "FAIL")

# Viewer cannot upload documents
if aud_audit_id:
    dummy_pdf = io.BytesIO(b"%PDF-1.4 dummy content")
    r_v_up = client.post(f"/api/v1/audits/{aud_audit_id}/documents", headers=h_viewer, files=[("files", ("test.pdf", dummy_pdf, "application/pdf"))])
    record("RBAC-04", "Viewer cannot upload documents", "403 Forbidden", f"Status {r_v_up.status_code}", "PASS" if r_v_up.status_code == 403 else "FAIL")

# Clean up created test audit
if aud_audit_id:
    client.delete(f"/api/v1/audits/{aud_audit_id}", headers=h_owner)

# ===========================================================================
# 4. DOCUMENT UPLOAD & VALIDATION TESTS
# ===========================================================================
print("\n--- 4. DOCUMENT UPLOAD, INGESTION & STORAGE SECURITY ---")

# Create a dedicated test audit
r_audit = client.post("/api/v1/audits", headers=h_owner, json={
    "reference": f"TG-TEST-UPL-{int(datetime.now().timestamp())}",
    "lc_number": "LC-TEST-UPLOAD",
    "currency": "USD"
})
test_audit_id = r_audit.json()["id"]

# 4.1 Empty file upload
empty_file = io.BytesIO(b"")
r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("empty.pdf", empty_file, "application/pdf"))])
res_data = r.json().get("results", [{}])[0]
record("UPL-VAL-01", "Reject empty file upload", "ok=False, empty file error", f"ok={res_data.get('ok')}, err={res_data.get('error')}", "PASS" if not res_data.get("ok") and "empty" in res_data.get("error", "").lower() else "FAIL")

# 4.2 Unsupported file extension (.exe, .docx, .txt)
txt_file = io.BytesIO(b"Hello world text document")
r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("test.txt", txt_file, "text/plain"))])
res_data = r.json().get("results", [{}])[0]
record("UPL-VAL-02", "Reject unsupported extension (.txt)", "ok=False, type not supported", f"ok={res_data.get('ok')}, err={res_data.get('error')}", "PASS" if not res_data.get("ok") and "not supported" in res_data.get("error", "").lower() else "FAIL")

# 4.3 Spoofed MIME / Extension (magic bytes mismatch: .pdf with exe/random content)
fake_pdf = io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00fake_executable")
r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("malicious.pdf", fake_pdf, "application/pdf"))])
res_data = r.json().get("results", [{}])[0]
record("UPL-VAL-03", "Reject spoofed PDF failing magic bytes check", "ok=False, magic byte error", f"ok={res_data.get('ok')}, err={res_data.get('error')}", "PASS" if not res_data.get("ok") and "does not match" in res_data.get("error", "").lower() else "FAIL")

# 4.4 Corrupted PDF with %PDF header but invalid PDF syntax
corrupt_pdf = io.BytesIO(b"%PDF-1.4\ncorrupt header and broken xref table with trailing garbage\x00\xff\xfe")
try:
    r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("corrupt.pdf", corrupt_pdf, "application/pdf"))])
    if r.status_code == 500:
        record("UPL-VAL-04", "Reject corrupted PDF without 500 crash", "400/422 or ok=False result", "500 Internal Server Error (WinError 32 PermissionError on unlink)", "FAIL", "PyMuPDF file handle leak locks file, causing PermissionError on Path.unlink() on Windows")
    else:
        res_data = r.json().get("results", [{}])[0]
        record("UPL-VAL-04", "Reject corrupted unreadable PDF file", "ok=False, corrupt/unreadable error", f"ok={res_data.get('ok')}, err={res_data.get('error')}", "PASS" if not res_data.get("ok") and ("corrupted" in res_data.get("error", "").lower() or "unreadable" in res_data.get("error", "").lower()) else "FAIL")
except Exception as exc:
    record("UPL-VAL-04", "Reject corrupted PDF without crash", "Handled rejection", f"Exception raised: {type(exc).__name__}: {exc}", "FAIL", "Uncaught exception on corrupt PDF upload")


# 4.5 Oversized file upload (> 25MB)
oversized_dummy = io.BytesIO(b"%PDF-1.4" + b"A" * (26 * 1024 * 1024))
r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("large.pdf", oversized_dummy, "application/pdf"))])
res_data = r.json().get("results", [{}])[0]
record("UPL-VAL-05", "Reject file exceeding MAX_UPLOAD_MB (25MB)", "ok=False, limit exceeded", f"ok={res_data.get('ok')}, err={res_data.get('error')}", "PASS" if not res_data.get("ok") and "limit" in res_data.get("error", "").lower() else "FAIL")

# 4.6 Valid PDF Upload and duplicate detection (SHA-256)
valid_lc_bytes = make_lc_pdf(lc_number="LC-AUDIT-DUP-001")
r = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("LC_Original.pdf", io.BytesIO(valid_lc_bytes), "application/pdf"))])
res_data = r.json().get("results", [{}])[0]
doc1_id = res_data.get("document", {}).get("id")
record("UPL-VALID-01", "Upload valid text-based LC PDF", "ok=True, document created", f"ok={res_data.get('ok')}, id={doc1_id}", "PASS" if res_data.get("ok") and doc1_id else "FAIL")

# Duplicate upload of exact same bytes
r_dup = client.post(f"/api/v1/audits/{test_audit_id}/documents", headers=h_owner, files=[("files", ("LC_Copy.pdf", io.BytesIO(valid_lc_bytes), "application/pdf"))])
res_dup = r_dup.json().get("results", [{}])[0]
record("UPL-DUP-01", "Reject duplicate document upload via SHA-256", "ok=False, duplicate detected", f"ok={res_dup.get('ok')}, duplicate={res_dup.get('duplicate')}", "PASS" if not res_dup.get("ok") and res_dup.get("duplicate") else "FAIL")

# Clean up upload test audit
client.delete(f"/api/v1/audits/{test_audit_id}", headers=h_owner)

# ===========================================================================
# 5. DOCUMENT PROCESSING, CLASSIFICATION & EXTRACTION AUDIT
# ===========================================================================
print("\n--- 5. DOCUMENT CLASSIFICATION & EXTRACTION CAPABILITIES ---")

# Test classification for each document type
doc_types_to_test = [
    ("LC", make_lc_pdf(), "lc"),
    ("Commercial Invoice", make_invoice_pdf(), "commercial_invoice"),
    ("Packing List", make_packing_list_pdf(), "packing_list"),
    ("Bill of Lading", make_bol_pdf(), "bill_of_lading"),
    ("Certificate of Origin", make_certificate_pdf("origin"), "certificate_of_origin"),
    ("Inspection Certificate", make_certificate_pdf("inspection"), "inspection_certificate"),
]

r_audit_cls = client.post("/api/v1/audits", headers=h_owner, json={
    "reference": f"TG-TEST-CLS-{int(datetime.now().timestamp())}",
    "lc_number": "LC-CLS-TEST",
})
cls_audit_id = r_audit_cls.json()["id"]

cls_results = {}
for name, doc_bytes, expected_type in doc_types_to_test:
    r = client.post(f"/api/v1/audits/{cls_audit_id}/documents", headers=h_owner, files=[("files", (f"{expected_type}.pdf", io.BytesIO(doc_bytes), "application/pdf"))])
    doc_info = r.json().get("results", [{}])[0].get("document", {})
    actual_type = doc_info.get("document_type")
    conf = doc_info.get("classification_confidence", 0)
    cls_results[expected_type] = (actual_type, conf, doc_info.get("id"))
    status = "PASS" if actual_type == expected_type else "FAIL"
    record(f"CLS-{expected_type.upper()}", f"Classify {name}", f"type='{expected_type}'", f"actual='{actual_type}', conf={conf}", status)

# Now run pipeline on this multi-document audit to inspect extraction on all document types
r_run = client.post(f"/api/v1/audits/{cls_audit_id}/run", headers=h_owner)
# Poll status
import time
for _ in range(30):
    time.sleep(0.5)
    st = client.get(f"/api/v1/audits/{cls_audit_id}/status", headers=h_owner).json()
    if st.get("status") not in ("auditing", "processing"):
        break

# Inspect extraction results for each document type
print("\n--- FIELD EXTRACTION AUDIT PER DOCUMENT TYPE ---")
for expected_type, (actual_type, conf, doc_id) in cls_results.items():
    if not doc_id:
        continue
    r_ex = client.get(f"/api/v1/documents/{doc_id}/extraction", headers=h_owner)
    fields = r_ex.json().get("fields", [])
    field_names = [f["field"] for f in fields]
    
    # Assess completeness
    if expected_type in ("lc", "commercial_invoice", "packing_list"):
        has_fields = len(fields) >= 5
        record(f"EXT-{expected_type.upper()}-01", f"Extract fields from {expected_type}", ">= 5 fields extracted with evidence", f"{len(fields)} fields: {', '.join(field_names[:5])}...", "PASS" if has_fields else "FAIL")
        # Check evidence text & page numbers
        ev_ok = all(f.get("page", 0) >= 1 and bool(f.get("evidence_text")) for f in fields)
        record(f"EXT-{expected_type.upper()}-EV", f"Evidence anchoring on {expected_type}", "Page number >= 1 and non-empty evidence text for all fields", f"ev_ok={ev_ok}", "PASS" if ev_ok else "FAIL")
    else:
        # B/L, COO, Inspection Certificate
        record(f"EXT-{expected_type.upper()}-01", f"Extract fields from {expected_type}", f"Extract {expected_type} specific fields", f"{len(fields)} fields extracted: {field_names}", "FAIL" if len(fields) <= 1 else "PASS", f"Only {len(fields)} fields extracted (generic extractor)")

# Test Scanned PDF handling & Reprocess endpoint
print("\n--- 6. SCANNED / IMAGE / REPROCESS BEHAVIOR ---")
# Create a scanned PDF (render text to pixmap image then wrap back into PDF without text layer)
import fitz
img_doc = fitz.open()
page = img_doc.new_page()
# Insert an image or empty page
pix = fitz.Pixmap(fitz.csRGB, (0, 0, 200, 200), False)
pix.clear_with(255)
page.insert_image(page.rect, pixmap=pix)
scanned_pdf_bytes = img_doc.tobytes()
img_doc.close()

r_scanned = client.post(f"/api/v1/audits/{cls_audit_id}/documents", headers=h_owner, files=[("files", ("scanned_invoice.pdf", io.BytesIO(scanned_pdf_bytes), "application/pdf"))])
scanned_doc = r_scanned.json().get("results", [{}])[0].get("document", {})
scanned_doc_id = scanned_doc.get("id")

if scanned_doc_id:
    # Check classification on scanned doc
    record("SCAN-01", "Scanned PDF classification", "Confidence low / needs_review", f"type={scanned_doc.get('document_type')}, status={scanned_doc.get('classification_status')}", "PASS" if scanned_doc.get("classification_status") == "needs_review" else "WARN")
    
    # Try reprocess endpoint on scanned doc
    r_reproc = client.post(f"/api/v1/documents/{scanned_doc_id}/reprocess", headers=h_owner)
    record("SCAN-02", "Reprocess scanned document behavior", "Informative error or handled without crash", f"Status {r_reproc.status_code}: {r_reproc.text[:100]}", "PASS" if r_reproc.status_code in (200, 422) else "FAIL")

# Clean up classification audit
client.delete(f"/api/v1/audits/{cls_audit_id}", headers=h_owner)

# ===========================================================================
# 7. CRITICAL BUSINESS LOGIC & COMPLIANCE RULES VERIFICATION
# ===========================================================================
print("\n--- 7. CRITICAL BUSINESS LOGIC & UCP 600 COMPLIANCE TESTS ---")

def run_test_audit(ref: str, lc_bytes: bytes, inv_bytes: bytes, pl_bytes: bytes, desc: str = "") -> dict:
    """Helper to create audit, upload 3 docs, run pipeline, and return results & findings."""
    r = client.post("/api/v1/audits", headers=h_owner, json={"reference": ref, "lc_number": "LC-AUTO-TEST", "currency": "USD", "description": desc})
    audit_id = r.json()["id"]
    
    # Upload docs
    client.post(f"/api/v1/audits/{audit_id}/documents", headers=h_owner, files=[
        ("files", ("LC.pdf", io.BytesIO(lc_bytes), "application/pdf")),
        ("files", ("Invoice.pdf", io.BytesIO(inv_bytes), "application/pdf")),
        ("files", ("PackingList.pdf", io.BytesIO(pl_bytes), "application/pdf")),
    ])
    
    # Run audit pipeline
    client.post(f"/api/v1/audits/{audit_id}/run", headers=h_owner)
    
    # Wait for completion
    for _ in range(40):
        time.sleep(0.3)
        st = client.get(f"/api/v1/audits/{audit_id}/status", headers=h_owner).json()
        if st.get("status") not in ("auditing", "processing"):
            break
            
    res = client.get(f"/api/v1/audits/{audit_id}/results", headers=h_owner).json()
    findings = client.get(f"/api/v1/audits/{audit_id}/findings", headers=h_owner).json().get("items", [])
    
    return {"audit_id": audit_id, "status": st.get("status"), "comparisons": res.get("comparisons", []), "findings": findings}

# ---------------------------------------------------------------------------
# Test Case A: Clean Presentation
# ---------------------------------------------------------------------------
print("\n[Scenario A] Clean Complying Presentation")
lc_clean = make_lc_pdf(lc_number="LC-CLEAN-001", currency="USD", amount="125,000.00", tolerance="5%", quantity="10,000 PCS", goods="100% COTTON MENS T-SHIRTS", beneficiary="APEX GARMENTS LTD", applicant="GLOBAL RETAIL GMBH")
inv_clean = make_invoice_pdf(invoice_number="INV-001", lc_number="LC-CLEAN-001", currency="USD", quantity="10,000", unit="PCS", unit_price="12.00", total="120,000.00", goods="100% COTTON MENS T-SHIRTS", exporter="APEX GARMENTS LTD", buyer="GLOBAL RETAIL GMBH", invoice_date="02 November 2026")
pl_clean = make_packing_list_pdf(pl_number="PL-001", lc_number="LC-CLEAN-001", quantity="10,000", unit="PCS", cartons="500", gross="5,250.00", net="4,980.00", goods="100% COTTON MENS T-SHIRTS", exporter="APEX GARMENTS LTD")

res_a = run_test_audit(f"TG-TEST-CLEAN-{int(datetime.now().timestamp())}", lc_clean, inv_clean, pl_clean, "Clean presentation test")
cmp_a = {c["comparison_id"]: c["result"] for c in res_a["comparisons"]}
amt_001 = cmp_a.get("AMT-001")
cur_001 = cmp_a.get("CUR-001")
qty_001 = cmp_a.get("QTY-001")
gds_001 = cmp_a.get("GDS-001")
prt_001 = cmp_a.get("PRT-001")
record("RULE-CLEAN-01", "Clean Presentation: Financial checks (AMT-001, CUR-001)", "Both pass", f"AMT-001={amt_001}, CUR-001={cur_001}", "PASS" if amt_001 == "pass" and cur_001 == "pass" else "FAIL")
record("RULE-CLEAN-02", "Clean Presentation: Goods & Quantity (QTY-001, GDS-001)", "Both pass", f"QTY-001={qty_001}, GDS-001={gds_001}", "PASS" if qty_001 == "pass" and gds_001 == "pass" else "FAIL")
record("RULE-CLEAN-03", "Clean Presentation: Party check (PRT-001)", "pass", f"PRT-001={prt_001}", "PASS" if prt_001 == "pass" else "FAIL")
client.delete(f"/api/v1/audits/{res_a['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case B: Overdrawn Invoice (Exceeds LC + Tolerance)
# ---------------------------------------------------------------------------
print("\n[Scenario B] Overdrawn Invoice Amount")
# LC is 100,000 + 5% tol = 105,000 max. Invoice is 115,000.
lc_amt_test = make_lc_pdf(lc_number="LC-AMT-001", amount="100,000.00", tolerance="5%")
inv_amt_test = make_invoice_pdf(lc_number="LC-AMT-001", total="115,000.00", unit_price="11.50", quantity="10,000")
pl_amt_test = make_packing_list_pdf(lc_number="LC-AMT-001", quantity="10,000")

res_b = run_test_audit(f"TG-TEST-AMT-{int(datetime.now().timestamp())}", lc_amt_test, inv_amt_test, pl_amt_test, "Overdrawn invoice test")
cmp_b = {c["comparison_id"]: c["result"] for c in res_b["comparisons"]}
record("RULE-AMT-001", "Overdrawn invoice exceeds LC amount + tolerance", "potential_discrepancy (high)", f"result={cmp_b.get('AMT-001')}", "PASS" if cmp_b.get("AMT-001") == "potential_discrepancy" else "FAIL")
client.delete(f"/api/v1/audits/{res_b['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case C: Currency Mismatch
# ---------------------------------------------------------------------------
print("\n[Scenario C] Currency Mismatch")
lc_cur = make_lc_pdf(lc_number="LC-CUR-001", currency="USD")
inv_cur = make_invoice_pdf(lc_number="LC-CUR-001", currency="EUR")
pl_cur = make_packing_list_pdf(lc_number="LC-CUR-001")

res_c = run_test_audit(f"TG-TEST-CUR-{int(datetime.now().timestamp())}", lc_cur, inv_cur, pl_cur, "Currency mismatch test")
cmp_c = {c["comparison_id"]: c["result"] for c in res_c["comparisons"]}
record("RULE-CUR-001", "Invoice currency EUR != LC currency USD", "potential_discrepancy (high)", f"result={cmp_c.get('CUR-001')}", "PASS" if cmp_c.get("CUR-001") == "potential_discrepancy" else "FAIL")
client.delete(f"/api/v1/audits/{res_c['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case D: Quantity Tolerance & Discrete Counts (UCP 600 Art 30(b))
# ---------------------------------------------------------------------------
print("\n[Scenario D] Quantity Tolerance & Discrete Units (UCP 600 Art 30(b))")
# LC states 10,000 PCS without tolerance. Invoice has 10,400 PCS (+4%).
# Under UCP 600 Art 30(b), tolerance DOES NOT apply to discrete items/packing units!
# This should be a discrepancy under UCP 600.
lc_qty = make_lc_pdf(lc_number="LC-QTY-001", quantity="10,000 PCS", tolerance="0%")
inv_qty = make_invoice_pdf(lc_number="LC-QTY-001", quantity="10,400", unit="PCS", unit_price="10.00", total="104,000.00")
pl_qty = make_packing_list_pdf(lc_number="LC-QTY-001", quantity="10,400", unit="PCS")

res_d = run_test_audit(f"TG-TEST-QTY-{int(datetime.now().timestamp())}", lc_qty, inv_qty, pl_qty, "Quantity discrete units test")
cmp_d = {c["comparison_id"]: c for c in res_d["comparisons"]}
qty_res = cmp_d.get("QTY-001", {}).get("result")
diff_text = cmp_d.get("QTY-001", {}).get("difference", "")
# In TradeLoom, tol = max(lc_tol, Decimal("0.05")), so 4% delta passes!
record("COMPLIANCE-UCP30B", "UCP 600 Art 30(b): Discrete unit (PCS) should not allow default 5% tolerance", "potential_discrepancy", f"TradeLoom returned: {qty_res} ({diff_text})", "FAIL" if qty_res == "pass" else "PASS", "Flaw: unconditional max(tol, 0.05) applied to discrete items")
client.delete(f"/api/v1/audits/{res_d['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case E: Pre-Dated Invoice vs LC Issuance (UCP 600 Art 14(i) & ISBP A14(a))
# ---------------------------------------------------------------------------
print("\n[Scenario E] Pre-Dated Invoice vs LC Issuance (UCP 600 Art 14(i))")
# LC issued 15 September 2026. Invoice dated 01 September 2026.
# Under UCP 600 Art 14(i), documents MAY be dated prior to LC issue date.
lc_date = make_lc_pdf(lc_number="LC-DAT-001") # Issue Date: 15 September 2026
inv_predated = make_invoice_pdf(lc_number="LC-DAT-001", invoice_date="01 September 2026") # Pre-dates LC by 14 days
pl_date = make_packing_list_pdf(lc_number="LC-DAT-001")

res_e = run_test_audit(f"TG-TEST-DAT-{int(datetime.now().timestamp())}", lc_date, inv_predated, pl_date, "Pre-dated invoice test")
cmp_e = {c["comparison_id"]: c for c in res_e["comparisons"]}
dat_res = cmp_e.get("DAT-001", {}).get("result")
dat_diff = cmp_e.get("DAT-001", {}).get("difference", "")
record("COMPLIANCE-UCP14I", "UCP 600 Art 14(i): Pre-dated invoice is complying", "pass", f"TradeLoom returned: {dat_res} ({dat_diff})", "FAIL" if dat_res == "potential_discrepancy" else "PASS", "Violation: Art 14(i) permits pre-dated documents")
client.delete(f"/api/v1/audits/{res_e['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case F: General Goods Description on Packing List (UCP 600 Art 14(e))
# ---------------------------------------------------------------------------
print("\n[Scenario F] General Goods Description on Packing List (UCP 600 Art 14(e))")
# LC & Invoice say: 100% COTTON MENS T-SHIRTS. Packing list says: READY MADE GARMENTS.
# Under UCP 600 Art 14(e), non-invoice documents may describe goods in general terms.
lc_gds = make_lc_pdf(lc_number="LC-GDS-001", goods="100% COTTON MENS T-SHIRTS")
inv_gds = make_invoice_pdf(lc_number="LC-GDS-001", goods="100% COTTON MENS T-SHIRTS")
pl_general = make_packing_list_pdf(lc_number="LC-GDS-001", goods="READY MADE GARMENTS")

res_f = run_test_audit(f"TG-TEST-GDS-{int(datetime.now().timestamp())}", lc_gds, inv_gds, pl_general, "General goods on PL test")
cmp_f = {c["comparison_id"]: c for c in res_f["comparisons"]}
gds2_res = cmp_f.get("GDS-002", {}).get("result")
gds2_diff = cmp_f.get("GDS-002", {}).get("difference", "")
record("COMPLIANCE-UCP14E", "UCP 600 Art 14(e): Packing List in general terms (Ready Made Garments)", "pass / review_required", f"TradeLoom returned: {gds2_res} ({gds2_diff})", "FAIL" if gds2_res == "potential_discrepancy" else "PASS", "Flagged as discrepancy instead of recognizing general terms per Art 14(e)")
client.delete(f"/api/v1/audits/{res_f['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case G: Weight Consistency (Gross < Net)
# ---------------------------------------------------------------------------
print("\n[Scenario G] Weight Inconsistency (Gross < Net)")
lc_wgt = make_lc_pdf(lc_number="LC-WGT-001")
inv_wgt = make_invoice_pdf(lc_number="LC-WGT-001")
pl_bad_wgt = make_packing_list_pdf(lc_number="LC-WGT-001", gross="4,000.00", net="4,980.00") # gross < net

res_g = run_test_audit(f"TG-TEST-WGT-{int(datetime.now().timestamp())}", lc_wgt, inv_wgt, pl_bad_wgt, "Weight inconsistency test")
cmp_g = {c["comparison_id"]: c for c in res_g["comparisons"]}
wgt_res = cmp_g.get("WGT-001", {}).get("result")
record("RULE-WGT-001", "Gross weight < Net weight inconsistency", "review_required / potential_discrepancy", f"result={wgt_res}", "PASS" if wgt_res in ("review_required", "potential_discrepancy") else "FAIL")
client.delete(f"/api/v1/audits/{res_g['audit_id']}", headers=h_owner)

# ---------------------------------------------------------------------------
# Test Case H: Invoice Arithmetic Error
# ---------------------------------------------------------------------------
print("\n[Scenario H] Invoice Arithmetic Error")
lc_fin = make_lc_pdf(lc_number="LC-FIN-001")
# qty 10,000 * unit 12.00 = 120,000.00. Invoice total printed as 130,000.00.
inv_bad_math = make_invoice_pdf(lc_number="LC-FIN-001", quantity="10,000", unit_price="12.00", total="130,000.00")
pl_fin = make_packing_list_pdf(lc_number="LC-FIN-001")

res_h = run_test_audit(f"TG-TEST-FIN-{int(datetime.now().timestamp())}", lc_fin, inv_bad_math, pl_fin, "Invoice arithmetic test")
cmp_h = {c["comparison_id"]: c for c in res_h["comparisons"]}
fin_res = cmp_h.get("FIN-002", {}).get("result")
record("RULE-FIN-002", "Unit price * quantity != total arithmetic error", "potential_discrepancy", f"result={fin_res}", "PASS" if fin_res == "potential_discrepancy" else "FAIL")
client.delete(f"/api/v1/audits/{res_h['audit_id']}", headers=h_owner)

# ===========================================================================
# 8. HUMAN REVIEW & REPORT GENERATION AUDIT
# ===========================================================================
print("\n--- 8. HUMAN REVIEW WORKFLOW & REPORT GENERATION ---")
# Use pre-seeded TG-DEMO-0001
r_audits = client.get("/api/v1/audits?search=TG-DEMO-0001", headers=h_owner)
demo1 = r_audits.json()["items"][0]
demo1_id = demo1["id"]

# Fetch findings
r_findings = client.get(f"/api/v1/audits/{demo1_id}/findings", headers=h_owner)
findings = r_findings.json()["items"]
f0 = findings[0]
f0_id = f0["id"]

# Reviewer status transitions
for target_status in ["under_review", "confirmed", "resolved"]:
    r_patch = client.patch(f"/api/v1/findings/{f0_id}/status", headers=h_auditor, json={"status": target_status, "reviewer_notes": f"Testing transition to {target_status}"})
    record(f"REV-STAT-{target_status.upper()}", f"Transition finding to {target_status}", f"status={target_status}", f"status={r_patch.json().get('status')}", "PASS" if r_patch.status_code == 200 and r_patch.json().get("status") == target_status else "FAIL")

# Add comment
r_cmt = client.post(f"/api/v1/findings/{f0_id}/comments", headers=h_auditor, json={"body": "Audit comment from senior reviewer."})
record("REV-CMT-01", "Post comment on finding", "201 Created", f"Status {r_cmt.status_code}", "PASS" if r_cmt.status_code == 201 else "FAIL")

# Correction draft creation (Auditor lacks commercial_manager rank)
r_corr_aud = client.post(f"/api/v1/findings/{f0_id}/corrections", headers=h_auditor, json={"correction_type": "text", "proposed_value": "Correct value", "explanation": "test"})
record("REV-CORR-01", "Auditor cannot draft correction (requires commercial_manager+)", "403 Forbidden", f"Status {r_corr_aud.status_code}", "PASS" if r_corr_aud.status_code == 403 else "FAIL")

# Owner creates correction draft
r_corr_own = client.post(f"/api/v1/findings/{f0_id}/corrections", headers=h_owner, json={"correction_type": "text", "proposed_value": "Correct value", "explanation": "test explanation"})
record("REV-CORR-02", "Owner can draft correction", "201 Created", f"Status {r_corr_own.status_code}", "PASS" if r_corr_own.status_code == 201 else "FAIL")
draft_id = r_corr_own.json().get("id")

if draft_id:
    # Approve correction draft
    r_app = client.post(f"/api/v1/corrections/{draft_id}/approve", headers=h_owner, json={"action": "approve"})
    record("REV-CORR-03", "Owner approves correction draft", "200 Approved", f"Status {r_app.status_code}, status={r_app.json().get('status')}", "PASS" if r_app.status_code == 200 and r_app.json().get("status") == "approved" else "FAIL")

# Report Generation (PDF & JSON)
r_rep = client.post(f"/api/v1/audits/{demo1_id}/reports", headers=h_owner, json={"report_type": "full_discrepancy"})
record("REP-GEN-01", "Generate report snapshot", "201 Created", f"Status {r_rep.status_code}", "PASS" if r_rep.status_code == 201 else "FAIL")
rep_id = r_rep.json().get("id")

if rep_id:
    # PDF Download
    r_pdf = client.get(f"/api/v1/reports/{rep_id}/download?format=pdf", headers=h_owner)
    is_valid_pdf = r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF")
    record("REP-DL-PDF", "Download generated PDF report", "200 with valid PDF bytes", f"Status {r_pdf.status_code}, len={len(r_pdf.content)}", "PASS" if is_valid_pdf else "FAIL")
    
    # JSON Download
    r_json = client.get(f"/api/v1/reports/{rep_id}/download?format=json", headers=h_owner)
    is_valid_json = r_json.status_code == 200 and "ruleset" in r_json.json() and "findings" in r_json.json()
    record("REP-DL-JSON", "Download generated JSON report snapshot", "200 with structured JSON", f"Status {r_json.status_code}", "PASS" if is_valid_json else "FAIL")

    # Disclaimer and disclosure presence in report JSON
    rep_dict = r_json.json()
    has_disclaimer = bool(rep_dict.get("disclaimer"))
    has_ruleset = bool(rep_dict.get("ruleset", {}).get("name"))
    record("REP-COMPLY-01", "Report contains mandatory disclaimer & ruleset version", "Disclaimer and ruleset present", f"disclaimer={has_disclaimer}, ruleset={has_ruleset}", "PASS" if has_disclaimer and has_ruleset else "FAIL")

# ===========================================================================
# SUMMARY
# ===========================================================================
print("\n" + "=" * 80)
passes = sum(1 for t in TEST_RESULTS if t["status"] == "PASS")
fails = sum(1 for t in TEST_RESULTS if t["status"] == "FAIL")
warns = sum(1 for t in TEST_RESULTS if t["status"] == "WARN")
total = len(TEST_RESULTS)
print(f"AUDIT TEST SUITE COMPLETE: {total} tests run: {passes} PASSED, {fails} FAILED, {warns} WARNINGS.")
print("=" * 80)

# Save JSON results for report embedding
results_path = backend_dir / "audit_test_results.json"
results_path.write_text(json.dumps(TEST_RESULTS, indent=2))
print(f"Results saved to {results_path}")
