# TradeLoom UCP-600

**AI-assisted trade finance document auditing** — upload a Letter of Credit, Commercial Invoice and Packing List; TradeLoom extracts the fields, normalizes them, runs deterministic UCP 600 / ISBP checks, detects potential discrepancies with document-level evidence, and generates a professional audit report. Built for Bangladesh RMG / import-export / banking / C&F workflows.

> TradeLoom is an **AI-assisted examination tool**. It does not approve, refuse or settle any presentation, and it never alters original documents. Final decisions rest with the authorized examiner of the relevant bank or organization.

## What's in this build (Hackathon MVP, end-to-end)

- **Auth & organization** — register/login (JWT), org workspace, RBAC (Owner / Admin / Commercial Manager / Auditor / Viewer), enforced on the backend, plus team invites with role management.
- **Audit management** — create audit per document presentation, list with search/filter/pagination, statuses (Draft → Uploading → Processing → Review Required → Completed/Failed), full activity log.
- **Upload & validation** — PDF/JPG/PNG, MIME + magic-byte validation, size/page limits, duplicate-file detection (SHA-256), corrupt/password-protected PDF rejection, classification of LC / Invoice / Packing List / B/L / certificates with confidence scores (low-confidence is flagged for confirmation).
- **AI extraction engine** — hybrid: text PDFs via PyMuPDF, then a deterministic offline extractor (regex + heuristics, confidence-scored, evidence-anchored). When you add an API key (`OPENAI_API_KEY` or `GEMINI_API_KEY`), an LLM pass refines the extraction — validated the same way, merged with the heuristic baseline.
- **Normalization** — dates (with ambiguous-format day-first handling), ISO 4217 currencies, exact-decimal amounts, quantities with unit normalization, case/suffix-insensitive party names, port normalization, goods-description similarity.
- **Cross-document comparison + UCP 600 rule checks** — 22 deterministic checks (currency, amount vs LC + tolerance, quantities invoice↔LC↔PL, goods description semantic match vs LC and PL, party matching, LC reference, weight consistency, invoice arithmetic, date validity windows, expiry vs latest-shipment, LC required-documents coverage, missing-field detection). Results: Pass / Potential Discrepancy / Review Required / Insufficient Evidence / Not Applicable — each with expected/actual/difference, rule reference and evidence.
- **Pydantic AI Discrepancy Investigation Agent** — Explanatory diagnostic reasoning and regulatory backing for discrepancies, strictly preserving deterministic compliance authority.
- **Model Context Protocol (MCP) Server** — Official MCP 2024-11-05 SDK integration exposing tools (`get_audit_status`, `get_audit_findings`, `get_finding_details`, `investigate_finding`, `get_verification_report`) and read-only resources (UCP 600, ISBP 821, document schemas, and verification rules) over Streamable HTTP and SSE.
- **Live /docs Module** — YC-style pitch deck, interactive system documentation, and admin-scheduled visibility controls.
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
python -m uvicorn app.main:app --port 8010
```

> **Note on ports:** The backend runs by default on port `8010` (or `8000`), and mounts the MCP server directly at `/mcp` and `/mcp-sse`.

API docs: http://localhost:8010/docs  
MCP Streamable HTTP: http://localhost:8010/mcp/  
MCP Server-Sent Events (SSE): http://localhost:8010/mcp-sse/sse

### 2) Frontend (Next.js + TypeScript + Tailwind)

```bash
cd frontend
npm install
npm run dev                        # http://localhost:3000
```

### 3) Sign in

| Role | Email | Password |
|---|---|---|
| Owner | demo@tradeloom.app | Demo@1234 |
| Auditor | auditor@tradeloom.app | Demo@1234 |
| Viewer | viewer@tradeloom.app | Demo@1234 |

(Or click **“Fill demo credentials”** on the sign-in page.)

---

## Model Context Protocol (MCP) Server

TradeLoom includes an enterprise MCP server built with the official Python MCP SDK (`mcp` v2.3.0) compliant with the **MCP 2024-11-05 specification**. It allows external AI assistants (Claude Desktop, Cursor, autonomous agents) to query audit states, investigate discrepancies, inspect verified evidence, and read trade finance regulatory standards.

> Detailed guide available in [docs/MCP_SERVER.md](docs/MCP_SERVER.md) and [TRADELOOM_MCP_IMPLEMENTATION_REPORT.md](TRADELOOM_MCP_IMPLEMENTATION_REPORT.md).

### 1. Available MCP Tools

| Tool | Role Required | Description |
|---|---|---|
| `get_audit_status` | `viewer`+ | Retrieve audit processing state, current stage, and overall verification verdict. |
| `get_audit_findings` | `viewer`+ | List all discrepancy findings for an authorized audit with rule citations and severity. |
| `get_finding_details` | `viewer`+ | Retrieve granular finding details with verbatim document citations, page numbers, and field values. |
| `investigate_finding` | `auditor`+ | Invoke Pydantic AI diagnostic agent for root-cause analysis and regulatory backing. (Advisory only; never modifies compliance outcomes). |
| `get_verification_report`| `viewer`+ | Retrieve final verification report and discrepancy statistics. |

### 2. Read-Only MCP Resources (`tradeloom://...`)

| URI | Description |
|---|---|
| `tradeloom://regulatory/ucp600` | Full directory of UCP 600 rules |
| `tradeloom://regulatory/ucp600/{article_number}` | Text & interpretation of a specific UCP 600 article (e.g. `18`, `14`) |
| `tradeloom://regulatory/isbp821` | Full index of ISBP 821 paragraphs |
| `tradeloom://regulatory/isbp821/{paragraph_ref}` | Text of a specific ISBP 821 paragraph (e.g. `c1`, `a1-a5`) |
| `tradeloom://schemas` | Registry of all supported trade document schemas |
| `tradeloom://schemas/{document_type}` | JSON Schema for `lc`, `invoice`, `packing_list`, `bill_of_lading`, etc. |
| `tradeloom://rules` | Complete registry of all 22 deterministic verification rules |
| `tradeloom://rules/{rule_id}` | Logic description and regulatory mapping for a specific rule |

### 3. Connecting to MCP Clients

#### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "tradeloom": {
      "command": "/path/to/TradeLoom/backend/.venv-linux/bin/python",
      "args": ["-m", "app.mcp.transport", "--transport", "stdio"],
      "cwd": "/path/to/TradeLoom/backend",
      "env": {
        "TRADELOOM_DEFAULT_TOKEN": "YOUR_JWT_OR_API_KEY"
      }
    }
  }
}
```

#### Cursor IDE / Remote HTTP (.cursor/mcp.json)
```json
{
  "mcpServers": {
    "tradeloom": {
      "url": "http://127.0.0.1:8010/mcp/",
      "headers": {
        "Authorization": "Bearer YOUR_JWT_TOKEN"
      }
    }
  }
}
```

### 4. Deterministic Compliance Invariant

Whenever an external model invokes `investigate_finding`, the tool response enforces strict separation between deterministic rules and AI diagnostics:
- **Authority:** Compliance decisions, finding statuses, severities, and rule violations are strictly determined by TradeLoom's deterministic verification engine enforcing UCP 600 / ISBP 821.
- **AI Role:** AI investigation outputs are strictly explanatory and diagnostic advisory. AI models cannot modify, waive, or reverse compliance findings.

---

## Connecting a real LLM (Settings → AI Integration)

The app ships **offline-first**: a deterministic, evidence-anchored extractor works with zero keys. To make extraction stronger on real-world documents (like scanned LC MT700s or unusual invoice layouts), connect either provider — everything else (normalization, rule engine, evidence, review) stays identical and deterministic.

**In the app (recommended, no restart needed):**

1. Sign in as **Owner** or **Admin** → **Settings → AI Integration** (top card).
2. Pick a **Provider** (OpenAI or Google Gemini) and the model (defaults: `gpt-4o-mini` / `gemini-1.5-flash`).
3. Paste the **API key** → **Save AI settings** (optionally flip **Enable AI refinement**).
4. Click **Test connection** — a 1-token call is made server-side; you get latency or a clear error (e.g. “Provider rejected the API key (HTTP 401)”).
5. Run or re-run an audit — the processing log shows `AI refinement enabled via database: openai/gpt-4o-mini`.

Keys are **Fernet-encrypted at rest** in `ai_configurations` (derived from `SECRET_KEY`), are never returned by any endpoint (only a `••••last4` hint), and are affected by the org, not the whole server. Blank field on save keeps the stored key; **Remove stored key** deletes it.

**Via `.env` instead of the UI** (`backend/.env`, see `.env.example`):

```bash
LLM_PROVIDER=openai            # or "gemini" or "" (offline)
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
# GEMINI_API_KEY=AIza...
# GEMINI_MODEL=gemini-1.5-flash
```

## Testing

TradeLoom includes a full test suite with 111 passing automated tests covering all modules:

```bash
cd backend
source .venv-linux/bin/activate

# Run all 111 tests (MCP, Pydantic AI, Temporal, rules, security, unit)
pytest

# Run MCP server test suite (26 tests)
pytest tests/mcp/
```

Test breakdown:
- `backend/tests/mcp/` — 26 tests (tools, resources, security boundaries, Streamable HTTP & SSE transports)
- `backend/tests/ai/` — 10 tests (Pydantic AI discrepancy investigation agent)
- `backend/tests/automation/` — 12 tests (Temporal workflows and n8n notification webhooks)
- `backend/tests/adversarial/` — 11 tests (adversarial extraction, pipeline, and security injections)
- `backend/tests/unit/` & `backend/tests/security/` — 52 tests (deterministic UCP 600 rules, normalization, RBAC, recovery)

## Project structure

```
TradeLoom/
  docs/
    MCP_SERVER.md                 # MCP Server architecture & integration guide
  backend/
    app/
      main.py                     # FastAPI app, lifespan, CORS, MCP mounting
      config.py                   # env-driven settings
      models.py                   # SQLAlchemy models (audits, findings, docs, orgs)
      security.py                 # PBKDF2 password hashing, JWT issue/verify
      mcp/                        # Model Context Protocol (MCP) server
        server.py                 # MCPServer instance & tool/resource registration
        auth.py                   # Multi-tenant isolation & JWT/API key auth
        transport.py              # Streamable HTTP, SSE, and stdio runners
        tools/                    # get_audit_status, findings, investigate, report
        resources/                # UCP 600, ISBP 821, schemas, rules
      routers/                    # auth, audits, documents, findings, reports, docs
      services/
        discrepancy_ai/           # Pydantic AI Discrepancy Investigation Agent
        temporal/                 # Temporal workflow orchestration
        notifications/            # n8n webhook automation
        verification/             # Deterministic UCP 600 / ISBP 821 rule engine
        document_ai/              # Hybrid PDF extractor & OCR
        reports.py                # Versioned PDF (reportlab) & JSON generation
    tests/
      mcp/                        # MCP server unit and transport tests
      ai/                         # Pydantic AI test suite
      automation/                 # Temporal & n8n tests
  frontend/                       # Next.js 14 App Router, all UI surfaces & /docs
```

## PRD coverage & honest limitations

Implemented MVP per §4.1: auth, org mgmt, audit CRUD, upload+validation, classification, LC/Invoice/PL extraction with human verification, cross-document comparison, rule-based discrepancy detection, evidence-linked findings, human review workflow, PDF/JSON reports, MCP Server integration, Pydantic AI investigations, and interactive documentation.

**Compliance note:** the ruleset (`UCP 600 (2007) + ISBP 821 (2013) — MVP subset v1.0.0`, shown on every report) has **not** been validated by qualified trade finance professionals. It must not be used as legal advice or as a complete UCP 600/ISBP examination. AI confidence scores are estimates, not calibrated probabilities.
