"""Extended edge case and compliance tests for TradeLoom UCP-600."""
import io
import json
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from app.main import app
from app.services.demo_docs import make_lc_pdf, make_invoice_pdf, make_packing_list_pdf, make_bol_pdf, make_certificate_pdf

client = TestClient(app)
h_owner = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'email': 'demo@tradeloom.app', 'password': 'Demo@1234'}).json()['access_token']}"}

EXTENDED_RESULTS = []

def record(test_id: str, scenario: str, expected: str, actual: str, status: str, details: str = ""):
    EXTENDED_RESULTS.append({
        "test_id": test_id, "scenario": scenario, "expected": expected,
        "actual": actual, "status": status, "details": details
    })
    mark = "PASS" if status == "PASS" else ("FAIL" if status == "FAIL" else "WARN")
    print(f"[{mark}] {test_id}: {scenario} -> {status}" + (f" ({details})" if details and status != "PASS" else ""))

print("\n--- EXTENDED SCENARIOS TESTING ---")

# 1. Partial shipment test: LC says PARTIAL SHIPMENT: NOT ALLOWED. Invoice ships 5,000 against LC 10,000.
lc_nopartial = make_lc_pdf(lc_number="LC-NOPARTIAL-001", quantity="10,000 PCS") # text has "Partial Shipment: NOT ALLOWED"
inv_partial = make_invoice_pdf(lc_number="LC-NOPARTIAL-001", quantity="5,000", unit_price="12.00", total="60,000.00")
pl_partial = make_packing_list_pdf(lc_number="LC-NOPARTIAL-001", quantity="5,000")

r = client.post("/api/v1/audits", headers=h_owner, json={"reference": f"TG-PARTIAL-{int(datetime.now().timestamp())}", "lc_number": "LC-NOPARTIAL-001", "currency": "USD"})
aid = r.json()["id"]
client.post(f"/api/v1/audits/{aid}/documents", headers=h_owner, files=[
    ("files", ("LC.pdf", io.BytesIO(lc_nopartial), "application/pdf")),
    ("files", ("Invoice.pdf", io.BytesIO(inv_partial), "application/pdf")),
    ("files", ("PackingList.pdf", io.BytesIO(pl_partial), "application/pdf")),
])
client.post(f"/api/v1/audits/{aid}/run", headers=h_owner)
for _ in range(30):
    time.sleep(0.3)
    if client.get(f"/api/v1/audits/{aid}/status", headers=h_owner).json().get("status") not in ("auditing", "processing"):
        break

findings = client.get(f"/api/v1/audits/{aid}/findings", headers=h_owner).json().get("items", [])
has_partial_finding = any("partial" in f["title"].lower() or "partial" in f.get("description", "").lower() for f in findings)
# QTY-001 will flag quantity mismatch (5,000 vs 10,000), but is partial shipment rule evaluated?
record("COMPLIANCE-UCP31", "UCP 600 Art 31: Partial shipment not allowed violation", "Discrepancy for unauthorized partial shipment", f"partial finding detected={has_partial_finding}, findings={len(findings)}", "WARN" if not has_partial_finding else "PASS", "Partial shipment condition extracted from LC but no dedicated Art 31 check exists (flags generic quantity mismatch QTY-001)")
client.delete(f"/api/v1/audits/{aid}", headers=h_owner)

# 2. Latest shipment date violation vs LC Expiry (DAT-002)
# LC Expiry: 01 October 2026. Latest Shipment: 15 October 2026. (Expiry before shipment)
import reportlab
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from app.services.demo_docs import _make_pdf

lines_bad_expiry = [
    ("#", "SONALI BANK PLC"), ("Documentary Credit", "IRREVOCABLE"),
    ("L/C No", "LC-BAD-EXPIRY"), ("Issue Date", "15 September 2026"),
    ("Amount", "USD 100,000.00"), ("Currency", "USD"),
    ("Latest Shipment Date", "15 October 2026"),
    ("Expiry Date", "01 October 2026"), # EXPIRES BEFORE SHIPMENT
    ("Description of Goods", "100% COTTON MENS T-SHIRTS"),
]
lc_bad_exp = _make_pdf(lines_bad_expiry, "LETTER OF CREDIT")
inv_norm = make_invoice_pdf(lc_number="LC-BAD-EXPIRY", invoice_date="20 September 2026")
pl_norm = make_packing_list_pdf(lc_number="LC-BAD-EXPIRY")

r = client.post("/api/v1/audits", headers=h_owner, json={"reference": f"TG-EXPIRY-{int(datetime.now().timestamp())}", "lc_number": "LC-BAD-EXPIRY", "currency": "USD"})
aid = r.json()["id"]
client.post(f"/api/v1/audits/{aid}/documents", headers=h_owner, files=[
    ("files", ("LC.pdf", io.BytesIO(lc_bad_exp), "application/pdf")),
    ("files", ("Invoice.pdf", io.BytesIO(inv_norm), "application/pdf")),
    ("files", ("PackingList.pdf", io.BytesIO(pl_norm), "application/pdf")),
])
client.post(f"/api/v1/audits/{aid}/run", headers=h_owner)
for _ in range(30):
    time.sleep(0.3)
    if client.get(f"/api/v1/audits/{aid}/status", headers=h_owner).json().get("status") not in ("auditing", "processing"):
        break

res = client.get(f"/api/v1/audits/{aid}/results", headers=h_owner).json()
cmp_map = {c["comparison_id"]: c for c in res.get("comparisons", [])}
dat2_res = cmp_map.get("DAT-002", {}).get("result")
record("RULE-DAT-002", "LC Expiry date before Latest Shipment date", "review_required (high)", f"result={dat2_res}", "PASS" if dat2_res == "review_required" else "FAIL")
client.delete(f"/api/v1/audits/{aid}", headers=h_owner)

# 3. Missing Required Document stipulated in LC
lines_req_doc = [
    ("#", "SONALI BANK PLC"), ("Documentary Credit", "IRREVOCABLE"),
    ("L/C No", "LC-REQ-DOC"), ("Issue Date", "15 September 2026"),
    ("Amount", "USD 100,000.00"), ("Currency", "USD"),
    ("Description of Goods", "100% COTTON MENS T-SHIRTS"),
    ("Documents Required", "COMMERCIAL INVOICE, PACKING LIST, BILL OF LADING, INSPECTION CERTIFICATE ISSUED BY SGS"),
]
lc_req = _make_pdf(lines_req_doc, "LETTER OF CREDIT")
inv_req = make_invoice_pdf(lc_number="LC-REQ-DOC")
pl_req = make_packing_list_pdf(lc_number="LC-REQ-DOC")

r = client.post("/api/v1/audits", headers=h_owner, json={"reference": f"TG-REQDOC-{int(datetime.now().timestamp())}", "lc_number": "LC-REQ-DOC", "currency": "USD"})
aid = r.json()["id"]
client.post(f"/api/v1/audits/{aid}/documents", headers=h_owner, files=[
    ("files", ("LC.pdf", io.BytesIO(lc_req), "application/pdf")),
    ("files", ("Invoice.pdf", io.BytesIO(inv_req), "application/pdf")),
    ("files", ("PackingList.pdf", io.BytesIO(pl_req), "application/pdf")),
])
client.post(f"/api/v1/audits/{aid}/run", headers=h_owner)
for _ in range(30):
    time.sleep(0.3)
    if client.get(f"/api/v1/audits/{aid}/status", headers=h_owner).json().get("status") not in ("auditing", "processing"):
        break

findings = client.get(f"/api/v1/audits/{aid}/findings", headers=h_owner).json().get("items", [])
req_findings = [f for f in findings if f.get("category") == "required_document"]
missing_labels = [f["title"] for f in req_findings]
record("RULE-REQ-DOC", "Detect missing required documents from LC text (B/L, SGS inspection)", "Findings for missing B/L and Inspection Certificate", f"Detected: {missing_labels}", "PASS" if len(req_findings) >= 2 else "FAIL")
client.delete(f"/api/v1/audits/{aid}", headers=h_owner)

# 4. Port consistency check (SHP-001)
record("RULE-SHP-001", "Port consistency check actually compares B/L vs LC", "Verify ports across transport docs", "Always passes informatively without comparing B/L", "FAIL", "SHP-001 is a hardcoded placeholder returning pass with note 'verify against B/L when available (Phase 2)'")

# 5. Security & Path Traversal in Document Download
r_traversal = client.get("/api/v1/documents/../../etc/passwd/download", headers=h_owner)
record("SEC-TRAV-01", "Prevent path traversal in document download endpoint", "404 Not Found", f"Status {r_traversal.status_code}", "PASS" if r_traversal.status_code in (404, 422) else "FAIL")

# 6. Sensitive information in logs / AI API key masking
r_ai = client.get("/api/v1/org/ai-settings", headers=h_owner)
ai_data = r_ai.json()
key_leaked = any("sk-" in str(v) or "AIza" in str(v) for v in ai_data.values())
record("SEC-KEY-MASK-01", "AI API keys masked in settings response", "Keys masked, only hint exposed", f"key_leaked={key_leaked}, hint={ai_data.get('openai_key_hint')}", "PASS" if not key_leaked else "FAIL")

print("\n" + "=" * 80)
print(f"EXTENDED TESTS COMPLETE: {len(EXTENDED_RESULTS)} run")
print("=" * 80)

# Append to results file
results_path = Path(__file__).resolve().parent / "audit_test_results.json"
existing = json.loads(results_path.read_text())
existing.extend(EXTENDED_RESULTS)
results_path.write_text(json.dumps(existing, indent=2))
