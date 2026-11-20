"""End-to-end API smoke test over the real FastAPI app (in-process)."""
import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
FAILURES = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(name)


# NOTE: lifespan (init_db + dirs) is exercised by the seed; TestClient here uses the seeded DB.

# --- health ---
r = client.get("/api/v1/health")
check("health endpoint", r.status_code == 200 and r.json()["ok"])

# --- auth ---
r = client.post("/api/v1/auth/login", json={"email": "demo@tradeloom.app", "password": "Demo@1234"})
check("login demo user", r.status_code == 200, r.text)
token = r.json()["access_token"]
h = {"Authorization": f"Bearer {token}"}
check("login returns org", r.json()["user"]["organization"]["slug"] == "apex-demo")

r = client.post("/api/v1/auth/login", json={"email": "demo@tradeloom.app", "password": "wrong-password"})
check("login rejects bad password", r.status_code == 401)

r = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever123"})
check("login rejects unknown user", r.status_code == 401)

r = client.get("/api/v1/auth/me", headers=h)
check("me returns profile", r.status_code == 200 and r.json()["email"] == "demo@tradeloom.app")

r = client.get("/api/v1/auth/me")
check("me rejects anonymous", r.status_code == 401)

# --- dashboard ---
r = client.get("/api/v1/dashboard", headers=h)
dash = r.json()
check("dashboard loads", r.status_code == 200)
check("dashboard shows seeded audits", dash["totals"]["audits"] >= 3, json.dumps(dash.get("totals")))
check("dashboard completed >= 1", dash["totals"]["completed"] >= 1)

# --- audits list ---
r = client.get("/api/v1/audits", headers=h)
audits = r.json()
check("list audits", r.status_code == 200 and audits["total"] >= 3)

r = client.get("/api/v1/audits?search=TG-DEMO-0001", headers=h)
check("audit search filters", r.json()["total"] == 1)

r = client.get("/api/v1/audits?status=completed", headers=h)
check("audit status filter", r.json()["total"] >= 1)

audit1_id = next(a["id"] for a in audits["items"] if a["reference"] == "TG-DEMO-0001")
r = client.get(f"/api/v1/audits/{audit1_id}", headers=h)
detail = r.json()
check("audit detail", r.status_code == 200 and detail["reference"] == "TG-DEMO-0001")
check("audit detail has docs", len(detail["documents"]) >= 3)
check("audit detail has events", len(detail["events"]) >= 1)
check("LC denormalized on detail", detail["letter_of_credit"]["lc_number"] == "LC-2026-00117")

# --- documents & extraction ---
docs = detail["documents"]
invoice = next(d for d in docs if d["document_type"] == "commercial_invoice")

r = client.get(f"/api/v1/documents/{invoice['id']}/download", headers=h)
check("document download", r.status_code == 200 and r.content.startswith(b"%PDF"))

r = client.get(f"/api/v1/documents/{invoice['id']}/extraction", headers=h)
ex = r.json()
check("extraction returns fields", ex["fields_total"] > 5, str(ex["fields_total"]))
total_field = next(f for f in ex["fields"] if f["field"] == "total_amount")

r = client.patch(f"/api/v1/documents/{invoice['id']}/extraction/fields", headers=h,
                 json={"fields": [{"field_id": total_field["id"], "verification_status": "verified"}]})
check("field verify patch", r.status_code == 200)

r = client.post(f"/api/v1/documents/{invoice['id']}/verify", headers=h, json={})
check("verify all fields", r.status_code == 200 and r.json()["verified"] >= 5)

r = client.get(f"/api/v1/documents/{invoice['id']}/extraction", headers=h)
check("fields now verified", r.json()["fields_verified"] == r.json()["fields_total"])

# --- results & comparisons ---
r = client.get(f"/api/v1/audits/{audit1_id}/results", headers=h)
res = r.json()
check("results endpoint", r.status_code == 200)
check("results include AMT-001 discrepancy", any(c["comparison_id"] == "AMT-001" and c["result"] == "potential_discrepancy" for c in res["comparisons"]))

# --- findings ---
r = client.get(f"/api/v1/audits/{audit1_id}/findings", headers=h)
findings = r.json()["items"]
check("findings listed", len(findings) >= 2)
amt_finding = next(f for f in findings if "Invoice total" in f["title"])
check("AMT finding has evidence", len(amt_finding["evidence"]) >= 1)
check("AMT finding has rule reference", "UCP 600" in amt_finding["rule_reference"])
check("AMT finding severity high", amt_finding["severity"] == "high")

r = client.patch(f"/api/v1/findings/{amt_finding['id']}/status", headers=h,
                 json={"status": "under_review", "reviewer_notes": "Reviewing with buyer."})
check("finding status patch", r.status_code == 200 and r.json()["status"] == "under_review")

r = client.post(f"/api/v1/findings/{amt_finding['id']}/comments", headers=h, json={"body": "Buyer notified — checking LC amendment."})
check("finding comment", r.status_code == 201)

r = client.post(f"/api/v1/findings/{amt_finding['id']}/corrections", headers=h,
                json={"correction_type": "clarification_request", "proposed_value": "LC amount USD 135,000 or separate proforma invoice", "explanation": "Invoice exceeds credit by 1,250.00; buyer to amend or split."})
check("correction draft created", r.status_code == 201)
draft = r.json()
r = client.post(f"/api/v1/corrections/{draft['id']}/approve", headers=h, json={"action": "approve"})
check("correction approved", r.status_code == 200 and r.json()["status"] == "approved")

# --- reports ---
r = client.post(f"/api/v1/audits/{audit1_id}/reports", headers=h, json={"report_type": "full_discrepancy"})
check("report generation", r.status_code == 201, r.text)
report = r.json()
r = client.get(f"/api/v1/reports/{report['id']}/download", headers=h)
check("report PDF download", r.status_code == 200 and r.content.startswith(b"%PDF"))
r = client.get(f"/api/v1/reports/{report['id']}/download?format=json", headers=h)
check("report JSON download", r.status_code == 200 and r.json()["audit"]["reference"] == "TG-DEMO-0001")
r = client.get(f"/api/v1/audits/{audit1_id}/reports", headers=h)
check("audit reports listed", r.json()["items"][0]["id"] == report["id"])

# --- status polling ---
r = client.get(f"/api/v1/audits/{audit1_id}/status", headers=h)
check("status endpoint", r.status_code == 200 and r.json()["status"] == "review_required")

# --- team & org ---
r = client.get("/api/v1/team", headers=h)
members = r.json()["items"]
check("team lists members", len(members) >= 3)
import time
invite_email = f"manager-{int(time.time())}@apex.demo"
r = client.post("/api/v1/team/invite", headers=h, json={"email": invite_email, "full_name": "Demo Manager", "role": "commercial_manager"})
check("team invite creates member", r.status_code == 201 and "temporary_password" in r.json())
r = client.get("/api/v1/team", headers=h)
check("team gained a member", any(m["email"] == invite_email for m in r.json()["items"]))

# viewer cannot patch findings
r = client.post("/api/v1/auth/login", json={"email": "viewer@tradeloom.app", "password": "Demo@1234"})
viewer_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
r = client.patch(f"/api/v1/findings/{amt_finding['id']}/status", headers=viewer_h, json={"status": "resolved"})
check("viewer forbidden from reviewing", r.status_code == 403)
r = client.get("/api/v1/dashboard", headers=viewer_h)
check("viewer can read dashboard", r.status_code == 200)

# --- AI integration settings ---
r = client.get("/api/v1/org/ai-settings", headers=h)
check("ai settings readable", r.status_code == 200 and "active_mode" in r.json())
r = client.put("/api/v1/org/ai-settings", headers=h, json={"enabled": True, "provider": "gemini"})
check("enable without key rejected", r.status_code == 422)
r = client.put("/api/v1/org/ai-settings", headers=h,
               json={"enabled": True, "provider": "openai", "openai_api_key": "sk-smoke-0000DEADBEEF"})
check("save key enables AI refinement", r.status_code == 200 and r.json()["active_mode"] == "openai", r.text)
check("full key never echoed", "sk-smoke" not in r.text)
r = client.get("/api/v1/org/ai-settings", headers=h)
check("key hint masked", r.json().get("openai_key_hint") == "BEEF")
r = client.put("/api/v1/org/ai-settings", headers=h, json={"openai_api_key": "__clear__", "enabled": False})
check("clear key restores offline", r.status_code == 200 and r.json()["openai_key_set"] is False and r.json()["active_mode"] == "offline")
r = client.put("/api/v1/org/ai-settings", headers=viewer_h, json={"enabled": True})
check("viewer cannot change AI settings", r.status_code == 403)

# --- create new audit via API (empty audit flow) ---
r = client.post("/api/v1/audits", headers=h, json={"reference": "TG-SMOKE-0001", "lc_number": "LC-2026-00200", "applicant": "ACME CHIC", "beneficiary": "SMOKE TEXTILES LTD", "transaction_type": "import", "currency": "eur"})
check("create audit", r.status_code == 201 and r.json()["currency"] == "EUR", r.text)
new_audit = r.json()
r = client.post(f"/api/v1/audits/{new_audit['id']}/run", headers=h)
check("run without docs rejected", r.status_code == 422)
r = client.delete(f"/api/v1/audits/{new_audit['id']}", headers=h)
check("delete smoke audit", r.status_code == 204)
r = client.get("/api/v1/audits/TG-SMOKE-0001", headers=h)
check("deleted audit is gone", r.status_code in (404, 422))

print()
if FAILURES:
    print(f"SMOKE TEST FAILED: {len(FAILURES)} failure(s): {FAILURES}")
    raise SystemExit(1)
print("SMOKE TEST PASSED — all checks green.")
