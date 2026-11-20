# TradeLoom UCP-600

**AI-assisted trade finance document auditing** — upload a Letter of Credit, Commercial Invoice and Packing List; TradeLoom extracts the fields, normalizes them, runs deterministic UCP 600 / ISBP checks, detects potential discrepancies with document-level evidence, and generates a professional audit report. Built for Bangladesh RMG / import-export / banking / C&F workflows.

> TradeLoom is an **AI-assisted examination tool**. It does not approve, refuse or settle any presentation, and it never alters original documents. Final decisions rest with the authorized examiner of the relevant bank or organization.

## What's in this build (Hackathon MVP, end-to-end)

- **Auth & organization** — register/login (JWT), org workspace, RBAC (Owner / Admin / Commercial Manager / Auditor / Viewer), enforced on the backend, plus team invites with role management.
- **Audit management** — create audit per document presentation, list with search/filter/pagination, statuses (Draft → Uploading → Processing → Review Required → Completed/Failed), full activity log.
- **Upload & validation** — PDF/JPG/PNG, MIME + magic-byte validation, size/page limits, duplicate-file detection (SHA-256), corrupt/password-protected PDF rejection, classification of LC / Invoice / Packing List / B/L / certificates with confidence scores (low-confidence is flagged for confirmation).
- **AI extraction engine** — hybrid: text PDFs via PyMuPDF, then a deterministic offline extractor (regex + heuristics, confidence-scored, evidence-anchored). When you add an API key (`OPENAI_API_KEY` or `GEMINI_API_KEY`), an LLM pass refines the extraction — validated the same way, merged with the heuristic baseline.
- **Normalization** — dates (with ambiguous-format day-first handling), ISO 4217 currencies, exact-decimal amounts, quantities with unit normalization, case/suffix-insensitive party names, port normalization, goods-description similarity.
- **Cross-document comparison + UCP 600 rule checks** — 16 deterministic checks (currency, amount vs LC + tolerance, quantities invoice↔LC↔PL, goods description semantic match vs LC and PL, party matching, LC reference, weight consistency, invoice arithmetic, date validity windows, expiry vs latest-shipment, LC required-documents coverage, missing-field detection). Results: Pass / Potential Discrepancy / Review Required / Insufficient Evidence / Not Applicable — each with expected/actual/difference, rule reference and evidence.
- **Findings workspace** — severity badges, evidence viewer (file + page + quoted text), rule references, reviewer workflow (confirm / false-positive / resolve / waive / close), comments, threaded correction drafts with approve/reject (approved drafts never modify originals).
- **Reports** — versioned, branded PDF reports (audit header, executive summary, documents examined, findings with evidence, ruleset version, AI-processing disclosure, human-review status, disclaimer) plus structured JSON snapshots.
- **Dashboard** — totals (audits/completed/processing/review-required/open findings), status distribution donut, recent audits, recent documents, recent activity feed.
- **Settings** — org name & retention, profile, password change, full ruleset transparency with professional-use disclaimer.

Seeded demo organization **Apex Garments Ltd (Demo)** with three complete audits (one overdrawn-invoice case, one clean presentation, one goods-description mismatch).

## Quickstart (Windows / macOS / Linux)

### 1) Backend (FastAPI + SQLite out of the box, PostgreSQL-ready)

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python -m app.seed                 # creates DB, demo org + users + 3 audits + reports
python -m uvicorn app.main:app --port 8000
```

> **Port 8000 already in use on your machine?** Start the API on another port, e.g. `--port 8010`, then `cp frontend/.env.local.example frontend/.env.local` and set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8010` before `npm run dev`. (In this workspace the user's own `run.py` occupies 8000, so the app is served with 8010 via `frontend/.env.local`.)

API docs: http://localhost:8000/docs

### 2) Frontend (Next.js + TypeScript + Tailwind)

```bash
cd frontend
npm install
npm run dev                        # http://localhost:3000
```

> If the API runs elsewhere: `cp .env.local.example .env.local` and set `NEXT_PUBLIC_API_URL`.

### 3) Sign in

| Role | Email | Password |
|---|---|---|
| Owner | demo@tradeloom.app | Demo@1234 |
| Auditor | auditor@tradeloom.app | Demo@1234 |
| Viewer | viewer@tradeloom.app | Demo@1234 |

(Or click **“Fill demo credentials”** on the sign-in page.)

## Connecting a real LLM (Settings → AI Integration)

The app ships **offline-first**: a deterministic, evidence-anchored extractor works with zero keys. To make extraction stronger on real-world documents (like scanned LC MT700s or unusual invoice layouts), connect either provider — everything else (normalization, rule engine, evidence, review) stays identical and deterministic.

**In the app (recommended, no restart needed):**

1. Sign in as **Owner** or **Admin** → **Settings → AI Integration** (top card).
2. Pick a **Provider** (OpenAI or Google Gemini) and the model (defaults: `gpt-4o-mini` / `gemini-1.5-flash`).
3. Paste the **API key** → **Save AI settings** (optionally flip **Enable AI refinement**).
4. Click **Test connection** — a 1-token call is made server-side; you get latency or a clear error (e.g. “Provider rejected the API key (HTTP 401)”).
5. Run or re-run an audit — the processing log shows `AI refinement enabled via database: openai/gpt-4o-mini`.

Keys are **Fernet-encrypted at rest** in `ai_configurations` (derived from `SECRET_KEY`), are never returned by any endpoint (only a `••••last4` hint), and are affected by the org, not the whole server. Blank field on save keeps the stored key; **Remove stored key** deletes it.

**Resolution order** for every pipeline run: organization key → `backend/.env` (`LLM_PROVIDER` + `OPENAI_API_KEY`/`GEMINI_API_KEY`) → offline deterministic extractor. If the DB config exists but is disabled or unusable, it is skipped.

**Via `.env` instead of the UI** (`backend/.env`, see `.env.example`):

```bash
LLM_PROVIDER=openai            # or "gemini" or "" (offline)
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
# GEMINI_API_KEY=AIza...
# GEMINI_MODEL=gemini-1.5-flash
```

Restart the API. Safety invariants in both modes: LLM output is validated against the same field schema, merged with the heuristic baseline (LLM wins per field only when its confidence is higher), and any LLM failure silently falls back to the offline extractor. **The LLM never decides a finding** — severity, rules and statuses stay deterministic, and human review stays mandatory.

## PostgreSQL (when you have it)

```bash
# backend/.env
DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/tradeloom
```

`pip install psycopg2-binary` and restart — `create_all` builds the schema. All JSON columns are portable, so no code changes are required.

## Testing

```bash
cd backend
.\.venv\Scripts\python.exe smoke_test.py   # 53 end-to-end REST checks (in-process)
```

## Project structure

```
backend/
  app/
    main.py               FastAPI app, CORS, health
    config.py             env-driven settings
    models.py             SQLAlchemy models (UUID PKs, org isolation, ai_configurations)
    security.py           PBKDF2 password hashing, JWT issue/verify
    routers/              auth, audits, documents, findings, reports, dashboard, team/org, ai_settings
    services/
      ai_config.py        key encryption/resolution (DB→env→offline), connection testing
      extraction.py       PyMuPDF text + classifier + heuristic & LLM extractors
      comparison.py       normalization-aware, tolerance-based UCP 600 rule engine
      audit_service.py    pipeline: extract → compare → findings → log
      reports.py          PDF (reportlab) + JSON snapshot generation
      demo_docs.py        synthetic sample LC/Invoice/PackingList/B/L/certificates
      storage.py          local private storage (S3-compatible layout), validation
      demo seed           python -m app.seed     (reset demo data)
      restore_demo.py     targeted rebuild of TG-DEMO-* audits only (safe for user data)
  smoke_test.py
frontend/                 Next.js 14 App Router, all product surfaces
```

## PRD coverage & honest limitations

Implemented MVP per §4.1: auth, org mgmt, audit CRUD, upload+validation, classification, LC/Invoice/PL extraction with human verification, cross-document comparison, rule-based discrepancy detection, evidence-linked findings, human review workflow, PDF/JSON reports.

Not in this build (PRD Phase 2/3): B/L field extraction & deeper checks (transport docs, insurance, original-count validation), OCR for scanned images (text PDFs only — scanned files extract no fields and are flagged), Celery/Redis workers (pipeline runs in-process), S3 storage (local disk instead), email ingestion, split-portal approvals, org-specific rules, analytics, and ISBP 821 full coverage.

**Compliance note:** the ruleset (`UCP 600 (2007) + ISBP 821 (2013) — MVP subset v1.0.0`, shown on every report) has **not** been validated by qualified trade finance professionals. It must not be used as legal advice or as a complete UCP 600/ISBP examination. AI confidence scores are estimates, not calibrated probabilities.
