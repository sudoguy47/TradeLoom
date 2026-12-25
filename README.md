# TradeLoom — AI-Assisted Trade Finance Document Examination & Discrepancy Intelligence

<div align="center">

[![Live Demo](https://img.shields.io/badge/Live_Demo-Production_Edge-000000?style=for-the-badge)](https://trade-loom-k3h3.vercel.app)
[![API Status](https://img.shields.io/badge/API_Status-Online-46E3B7?style=for-the-badge)](https://tradeloom-ykeh.onrender.com/api/v1/health)
[![Architecture](https://img.shields.io/badge/Architecture-Dual--Brain_Zero--Drift-4F8FF7?style=for-the-badge)](#-system-architecture-the-zero-drift-hybrid-design)
[![Compliance](https://img.shields.io/badge/Compliance-UCP_600_%2B_ISBP_821-success?style=for-the-badge)](#-deterministic-verification-engine-22-rules)
[![License](https://img.shields.io/badge/License-Proprietary_All_Rights_Reserved-red.svg?style=for-the-badge)](#-license--intellectual-property)

**Catch document discrepancies before the bank does.**  
Automated documentary credit examination under ICC UCP 600 and ISBP 821 rules. Built for exporters, RMG manufacturers, commercial banks, and trade finance audit teams.

[Explore Live Demo](https://trade-loom-k3h3.vercel.app) · [View API Docs](https://tradeloom-ykeh.onrender.com/docs) · [Health Check](https://tradeloom-ykeh.onrender.com/api/v1/health) · [MCP Server](docs/MCP_SERVER.md)

</div>

---

## 📸 Executive Visual Showcase

### 1. Audit Command Dashboard
The central command center providing executive visibility across presentations, critical bank refusal risks, discrepancy categories, rule pass rates, and document ingestion health.

![TradeLoom Audit Command Dashboard](docs/assets/dashboard.jpg)

### 2. Reports & Audit Analytics
Automated generation of versioned, bank-ready audit certificates (PDF) and structured discrepancy snapshots (JSON) backed by verbatim document citations.

![TradeLoom Reports & Audit Analytics](docs/assets/reports_analytics.jpg)

### 3. Interactive Architecture & Engineering Simulators Suite (Live 60fps)
TradeLoom features four standalone interactive visual simulators designed to demonstrate every core layer of the trade finance document examination lifecycle:

| Simulator | Focus Domain | Interactive Capabilities | Live Access |
|---|---|---|---|
| **01. Problem Friction** | Trade Discrepancy Lifecycle & Costs | 6-step friction pipeline showing manual cross-checking breakdown, bank discrepancies, and cashflow freeze. | [**Launch Problem Simulator ↗**](https://trade-loom-k3h3.vercel.app/hidden-cost.html) |
| **02. Dual-Brain System** | Architecture & Separation of Concerns | Two-column live interactive comparison: Deterministic Compliance vs. AI Investigation Engine with central handoff bridge. | [**Launch Architecture Simulator ↗**](https://trade-loom-k3h3.vercel.app/dual-brain.html) |
| **03. Rule Verification** | 5-Stage Deterministic Verification Engine | Interactive breakdown of normalized inputs, rule evaluation (Party, Financial, Shipping, Date, Goods), and classified findings. | [**Launch Rules Engine Simulator ↗**](https://trade-loom-k3h3.vercel.app/deterministic-verification.html) |
| **04. RAG Diagnostics** | Evidence-Grounded AI Investigation | 5-column live pipeline: Pydantic AI agent tools, UCP 600/ISBP 821 hybrid RAG, LLM synthesis, and deterministic grounding. | [**Launch RAG Simulator ↗**](https://trade-loom-k3h3.vercel.app/rag-architecture.html) |

---

### 4. Evidence-Grounded AI Investigation — RAG Architecture
High-throughput, type-safe diagnostic pipeline orchestrating proprietary AI agent tools, hybrid lexical + dense vector regulatory retrieval, and programmatic citation grounding.

[![TradeLoom RAG Architecture](docs/assets/rag_architecture.svg)](https://trade-loom-k3h3.vercel.app/rag-architecture.html)

> 🎮 **[Launch Fullscreen Interactive RAG Motion Simulator ↗](https://trade-loom-k3h3.vercel.app/rag-architecture.html)**  
> *(Click any stage, agent tool, knowledge source, or governance rule in the live simulator to highlight its exact data path and inspect specifications.)*

#### 🔄 The 5-Stage RAG Pipeline Breakdown:
1. **Verified Input Finding:** Emitted by TradeLoom's deterministic verification engine. Compliance status and severity remain immutable before AI investigation begins.
2. **TradeLoom AI Investigation Agent:** Orchestrates 4 deterministic tools (`Finding Context`, `Cross-Document Evidence`, `Relevant Regulatory Rules`, `Presentation Document Info`).
3. **Regulatory Knowledge Base (RAG):** Indexes **19 verified ICC UCP 600 and ISBP 821 regulatory entries** in memory using TF-IDF (`numpy`) and fuzzy token matching (`rapidfuzz`).
4. **AI Diagnostic Synthesis:** Synthesizes retrieved regulatory clauses and document spans into a typed schema—strictly governed from altering legal compliance rulings.
5. **Deterministic Grounding Validator:** Programmatically verifies quoted document spans and regulatory articles against original files; unverified assertions are explicitly flagged as uncertain.

---

## 🌐 Live Deployments & Health Endpoints

| Component | Target URL | Status & Description |
|---|---|---|
| **Web Application (Frontend)** | [trade-loom-k3h3.vercel.app](https://trade-loom-k3h3.vercel.app) | Production web client deployed on high-availability global edge network. |
| **Backend REST API** | [tradeloom-ykeh.onrender.com](https://tradeloom-ykeh.onrender.com) | Production high-performance asynchronous API service. |
| **System Health Check** | [/api/v1/health](https://tradeloom-ykeh.onrender.com/api/v1/health) | Real-time endpoint responding `{"ok": true, "service": "tradeloom-api"}` monitored 24/7. |
| **Interactive OpenAPI Docs** | [/docs](https://tradeloom-ykeh.onrender.com/docs) | Interactive Swagger UI for testing all REST endpoints with JWT authorization. |
| **Active Ruleset Specification** | [/api/v1/ruleset](https://tradeloom-ykeh.onrender.com/api/v1/ruleset) | Metadata endpoint reporting active UCP 600 + ISBP 821 rule engine version. |
| **Serverless Database** | Cloud PostgreSQL | Highly available serverless PostgreSQL cluster with connection pooling. |

### 🔑 Demo Credentials (Ready-to-Use)
You can explore the live application immediately using the pre-seeded demo organization:

| User Role | Email | Password | Organization |
|---|---|---|---|
| **Organization Owner** | `demo@tradeloom.app` | `Demo@1234` | Apex Garments Ltd (Demo) |
| **Auditor / Examiner** | `auditor@tradeloom.app` | `Demo@1234` | Apex Garments Ltd (Demo) |
| **Viewer / Read-Only** | `viewer@tradeloom.app` | `Demo@1234` | Apex Garments Ltd (Demo) |

*(You can also click **"Fill demo credentials"** on the [Login Page](https://trade-loom-k3h3.vercel.app/login) for one-click access, or register your own organization.)*

---

## 💡 The Core Problem

In global trade finance ($3 Trillion+ annually), **up to 70% of documentary presentations under Letters of Credit (LC) are rejected by commercial banks on first submission**. 

Discrepancies such as minor goods description mismatches, overdrawn invoices, late shipment dates, claused bills of lading, and under-insured cargo lead to:
* **Payment Delays:** Exporters wait 30–90 extra days to realize export proceeds.
* **Discrepancy Fees:** Banks charge \$80–\$150 per discrepant presentation.
* **Loss of Title & Cargo Detention:** Demurrage fees at destination ports.
* **Credit Default Risks:** Buyers use minor document flaws to renegotiate prices in volatile commodity markets.

> 📊 **[Launch Interactive Discrepancy Cost & Lifecycle Simulator ↗](https://trade-loom-k3h3.vercel.app/hidden-cost.html)**  
> *(Experience the 6-stage trade friction model comparing international export flows against costly bank discrepancy rejections.)*

**TradeLoom solves this:** Exporters and compliance teams upload their document presentation (LC, Commercial Invoice, Packing List, Bill of Lading, etc.), and within **under 2 minutes**, TradeLoom runs **22 deterministic compliance checks** and pinpoints bank refusal points before documents ever reach the counter.

---

## 🏛️ System Architecture: The "Zero Drift" Hybrid Design

TradeLoom is architected under a strict principle: **AI suggests and explains; deterministic code validates.**

> 🧠 **[Launch Interactive Dual-Brain Architecture Simulator ↗](https://trade-loom-k3h3.vercel.app/dual-brain.html)**  
> *(Live 60fps walkthrough showing the Deterministic Compliance Engine on the left, the AI Investigation Engine on the right, and the central handoff bridge.)*

```
                                  [ Trade Documents ]
                      (LC, Invoice, Packing List, BL, COO, Inspection)
                                          │
                                          ▼
                      ┌────────────────────────────────────────┐
                      │    Ingestion & Extraction Pipeline     │
                      │  - Multi-Format Document Ingestion     │
                      │  - High-Speed Text & Visual OCR Engine │
                      │  - Entity Classification (7 Doc Types) │
                      └───────────────────┬────────────────────┘
                                          │
                                          ▼
                      ┌────────────────────────────────────────┐
                      │     Normalized Extraction Schema       │
                      │  (Field-level Confidence & Page Locs)  │
                      └───────────────────┬────────────────────┘
                                          │
                                          ▼
                      ┌────────────────────────────────────────┐
                      │   Deterministic Rule Engine (22 Rules) │
                      │  - UCP 600 Article 14 (Standards)      │
                      │  - UCP 600 Article 18 (Invoices)       │
                      │  - UCP 600 Article 20, 28 (BL, Ins.)   │
                      │  - ISBP 821 Paragraphs                 │
                      └───────────────────┬────────────────────┘
                                          │
                  ┌───────────────────────┴───────────────────────┐
                  ▼                                               ▼
     ┌────────────────────────┐                     ┌───────────────────────────┐
     │ Discrepancy Findings   │                     │ Grounded AI Investigation │
     │ - Pass / Fail Verdicts │                     │   (AI Diagnostic Agent)   │
     │ - Severity Class       │                     │ - Root-Cause Analysis     │
     │ - Mathematical Delays  │                     │ - UCP 600 Article Quotes  │
     └────────────┬───────────┘                     │ - Verbatim Evidence Jump  │
                  │                                 └─────────────┬─────────────┘
                  │                                               │
                  └───────────────────────┬───────────────────────┘
                                          │
                                          ▼
                      ┌────────────────────────────────────────┐
                      │      Auditor Workspace & Reports       │
                      │  - High-Precision Responsive Dark UI   │
                      │  - Cross-Document Matrix Alignment     │
                      │  - Presentation Health Score (0-100%)  │
                      │  - Vector Audit Certificate Export     │
                      └────────────────────────────────────────┘
```

---

## 🛡️ Deterministic Verification Engine (22 Rules)

TradeLoom implements 22 hardcoded, mathematically exact validation rules. LLMs are **never** permitted to decide whether an invoice is overdrawn or a shipment is late.

> 🛡️ **[Launch Interactive Compliance Verification Pipeline Simulator ↗](https://trade-loom-k3h3.vercel.app/deterministic-verification.html)**  
> *(Step through the 5-column deterministic pipeline: normalized inputs, cross-document comparison, rule evaluation across 6 domains, and immutable verified findings.)*

| Rule Code | Category | UCP 600 / ISBP 821 Citation | Description & Logic |
|---|---|---|---|
| `CUR-001` | Financial | UCP 600 Art. 18(b); LC currency condition | Invoice currency must match LC currency. |
| `AMT-001` | Financial | UCP 600 Art. 18(a); LC amount & tolerance condition | Invoice total must not exceed LC amount (plus tolerance). |
| `QTY-001` | Goods | LC quantity condition; tolerance wording | Invoice quantity vs LC quantity (within tolerance). |
| `QTY-002` | Goods | ISBP 821 — consistency of the presentation (Art. A19–A21) | Invoice quantity must correspond with packing list. |
| `GDS-001` | Goods | UCP 600 Art. 18(c) | Invoice goods description must correspond with LC. |
| `GDS-002` | Goods | ISBP 821 — invoice & packing list consistency | Invoice goods description must correspond with packing list. |
| `PRT-001` | Party | UCP 600 Art. 18(a)(i); LC beneficiary condition | Invoice exporter must match LC beneficiary. |
| `PRT-002` | Party | UCP 600 Art. 14(a); LC beneficiary condition | Packing list exporter must match LC beneficiary. |
| `PRT-003` | Party | UCP 600 Art. 14(a); LC applicant condition | Invoice buyer must match LC applicant. |
| `REF-001` | Reference | LC condition — documents must cite the credit | Invoice must reference the LC number. |
| `REF-002` | Reference | LC condition — documents must cite the credit | Packing list must reference the LC number. |
| `WGT-001` | Goods | ISBP 821 — packing list weight consistency | Gross weight must not be less than net weight. |
| `FIN-002` | Financial | ISBP 821 — arithmetic consistency of invoice | Quantity × unit price must equal invoice total. |
| `DAT-001` | Date | UCP 600 Art. 14(i), 6(d)(i); LC validity window | Invoice date must fall within LC validity. |
| `DAT-002` | Date | UCP 600 Art. 6(d)(i); LC condition | LC expiry must be on/after latest shipment date. |
| `SHP-001` | Shipment | UCP 600 Art. 20(a)(iii); LC condition — ports of loading/discharge | B/L ports of loading/discharge must match LC. |
| `SHP-002` | Shipment | UCP 600 Art. 20(a)(ii) | B/L shipped on board date must not be later than LC latest shipment date. |
| `SHP-003` | Shipment | UCP 600 Art. 27 | Transport document must be clean on board without claused notations. |
| `INS-001` | Insurance | UCP 600 Art. 28(f)(ii), Art. 28(a) | Insurance cover must be at least 110% of CIF/CIP value in credit currency. |
| `INS-002` | Insurance | UCP 600 Art. 28(e) | Insurance effective date must not be later than shipment date. |
| `COO-001` | Document | ISBP 821 para L1; UCP 600 Art. 14 | Certificate of Origin country must correspond with presentation. |
| `ISP-001` | Document | ISBP 821; UCP 600 Art. 14 | Inspection certificate must certify conformity without adverse notation. |

---

## 🚀 Key Feature Highlights

### 1. Presentation Health Score & Bank Readiness Grade
* Computes a deterministic readiness score (0–100%) and Letter Grade (Grade A / B / C) on `OverviewTab`.
* Weights critical bank refusal points heavily (missing mandatory documents, overdrawn amounts, late shipment dates).

### 2. Consolidated Cross-Document Matrix
* Single fast query (`GET /api/v1/audits/{id}/comparison-matrix`) replaces client-side $N+1$ fetches.
* Displays field alignment (LC vs Invoice vs Packing List vs BL) side-by-side with match, mismatch, and missing badges.

### 3. Interactive Chart-to-Finding Drill-down
* Recharts Donut & Category horizontal bar charts in `FindingsTab` act as live filter triggers.
* Clicking a severity slice or category bar filters findings instantly with active filter tags and one-click reset.

### 4. Grounded AI Investigation (Pydantic AI)
* When an auditor investigates a discrepancy, Pydantic AI produces structured root-cause analysis citing relevant UCP 600 articles.
* **"View in Doc" Jump Navigation:** Clicking any cited evidence immediately switches to the document extraction viewer and focuses on the exact page number.

### 5. Multi-Format Export
* Streaming RFC 4180 CSV export (`/api/v1/audits/{id}/findings/export?format=csv`).
* Formal ReportLab PDF Audit Certificate (`/api/v1/reports/{id}/download`).

---

## 📡 REST API Endpoints Reference

All endpoints are hosted at `https://tradeloom-ykeh.onrender.com`.

### Core & Health
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/v1/health` | Service uptime and version check | No |
| `GET` | `/api/v1/ruleset` | Active UCP 600 & ISBP 821 rule engine metadata | No |
| `GET` | `/docs` | OpenAPI interactive Swagger UI | No |

### Authentication & Tenant Organizations
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Register new organization and owner account | No |
| `POST` | `/api/v1/auth/login` | Authenticate with email & password, returns JWT tokens | No |
| `POST` | `/api/v1/auth/refresh` | Refresh expired access token | Yes (Bearer) |
| `GET` | `/api/v1/auth/me` | Current authenticated user and organization memberships | Yes (Bearer) |

### Audits & Examinations
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/v1/audits` | List all audits scoped to caller's organization | Yes (Bearer) |
| `POST` | `/api/v1/audits` | Create new audit draft (LC reference, applicant, currency) | Yes (Bearer) |
| `GET` | `/api/v1/audits/{id}` | Detailed audit view with compliance health score & grading | Yes (Bearer) |
| `POST` | `/api/v1/audits/{id}/run` | Execute extraction and 22-rule verification pipeline | Yes (Bearer) |
| `GET` | `/api/v1/audits/{id}/comparison-matrix` | Consolidated cross-document alignment matrix | Yes (Bearer) |
| `GET` | `/api/v1/audits/{id}/findings/export` | Export audit findings in streaming CSV or structured JSON | Yes (Bearer) |

### Discrepancy Findings & AI Diagnostic
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/v1/audits/{id}/findings` | Retrieve all discrepancy findings for an audit | Yes (Bearer) |
| `GET` | `/api/v1/findings/{id}` | Granular finding detail with verbatim document quotations | Yes (Bearer) |
| `POST` | `/api/v1/findings/{id}/investigate` | Run Pydantic AI diagnostic agent on a discrepancy | Yes (Bearer) |
| `PATCH` | `/api/v1/findings/{id}/status` | Disposition finding (under review, confirmed, false positive) | Yes (Bearer) |

### Executive Dashboard & Reports
| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `GET` | `/api/v1/dashboard` | High-performance SQL-aggregated dashboard statistics | Yes (Bearer) |
| `GET` | `/api/v1/reports` | List generated PDF & JSON audit certificates | Yes (Bearer) |
| `GET` | `/api/v1/reports/{id}/download` | Download finalized audit certificate (PDF/JSON) | Yes (Bearer) |

---

## 🏛️ Proprietary Engineering & Core Capabilities

TradeLoom is engineered as an enterprise-grade trade compliance intelligence platform combining deterministic rule execution with grounded AI diagnostic intelligence:

* **Multi-Format Document Ingestion & Vision Engine:** High-speed document processing supporting digital and scanned trade documents with field-level bounding box and confidence telemetry.
* **Deterministic Verification Engine:** Zero-drift compliance engine running 22 hardcoded mathematical and legal validation rules under ICC UCP 600 and ISBP 821 standards.
* **Cross-Document Alignment Matrix:** Single-pass multidimensional field alignment across LC, Commercial Invoice, Packing List, Bill of Lading, and certificates.
* **Evidence-Grounded AI Diagnostic Agent:** Context-aware investigation subsystem generating verbatim-grounded root-cause analysis without modifying legal compliance findings.
* **Automated Vector Audit Certificate Generator:** Generates versioned, bank-ready audit certificates in PDF and machine-readable JSON formats.
* **High-Availability Cloud Edge Architecture:** Global edge-deployed web client backed by high-throughput asynchronous API services and resilient serverless persistence.
* **Model Context Protocol (MCP) Server:** Standardized enterprise integration layer enabling external AI assistants to securely inspect trade presentations and findings.

---

## 💻 Local Development Setup

### 1. Clone the Repository
```bash
git clone https://github.com/sudoguy47/TradeLoom.git
cd TradeLoom
```

### 2. Backend Setup
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Run database seed (creates demo organization, users, and 3 audits)
python -m app.seed

# Start FastAPI development server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Backend API will be live at `http://localhost:8000`. Test Swagger UI at `http://localhost:8000/docs`.

### 3. Frontend Setup
```bash
cd ../frontend
npm install
npm run dev
```
Open `http://localhost:3000` in your browser.

### 4. Running Verification & Quality Gates
```bash
# Backend lint + Alembic migrations + pytest
cd backend
ruff check app
alembic upgrade head
pytest -q

# Frontend TypeScript + unit tests + build
cd ../frontend
npm run typecheck
npm test
npm run build
```

### 5. Docker Compose Stack
```bash
cp .env.example .env
# Core stack (PostgreSQL + Backend API + Frontend):
docker compose up --build

# Full stack including Temporal, n8n, and Mailpit SMTP sink:
docker compose --profile automation --profile email-sink up --build
```
Production overrides are defined in `docker-compose.prod.yml` (enforces non-default `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, and MCP host/origin protection).

---

## 🤝 Model Context Protocol (MCP) Integration

TradeLoom includes an enterprise-grade MCP Server mounted directly on FastAPI. External AI assistants (Claude Desktop, Cursor, Windsurf) can connect to inspect trade documents and run investigations:

* **Streamable HTTP:** `https://tradeloom-ykeh.onrender.com/mcp/`
* **Server-Sent Events (SSE):** `https://tradeloom-ykeh.onrender.com/mcp-sse/sse`

For detailed client configuration for Claude Desktop and Cursor, see [docs/MCP_SERVER.md](docs/MCP_SERVER.md). Production remote MCP (PAT authentication, tool inventory, deployment): [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md).

---

## 📧 Email Notifications (SMTP / Resend)

Audit completion, critical-discrepancy, approval, and failure alerts are emailed to authorized organization recipients only (never raw document text). Delivery uses one of two methods — **SMTP** (`EMAIL_PROVIDER=smtp`, `SMTP_HOST`/`SMTP_PORT`/`SMTP_USERNAME`/`SMTP_PASSWORD`, `SMTP_USE_TLS`) or **Resend** (`EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `RESEND_FROM`) — both gated by `EMAIL_ENABLED=true`.

In **Notifications & Automation → Email Delivery**, organization admins/owners pick the method with the **SMTP / Resend switch**; the choice is stored per organization (blank = follow the server `EMAIL_PROVIDER` default), while credentials always stay in server environment variables. Use **Test email** to verify delivery end-to-end.

<img src="docs/assets/email-notification.jpg" width="720" alt="TradeLoom audit notification email — test notification with audit details, documents examined, and discrepancy findings">

---

## 🏗️ Enterprise Architecture & Engineering Documentation

TradeLoom combines deterministic UCP 600 / ISBP 821 compliance rules with governed agentic intelligence across the following verified subsystems:

- **[CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md):** System topology, data ownership, and verification flows.
- **[docs/engineering/IMPLEMENTATION_STATUS.md](docs/engineering/IMPLEMENTATION_STATUS.md):** Track-by-track status matrix (`P0-A` through `P2-C`) with exact verification evidence and host limitations.
- **[docs/engineering/ARCHITECTURE_DECISIONS.md](docs/engineering/ARCHITECTURE_DECISIONS.md):** Architecture Decision Records (ADRs) covering deterministic rule authority, relational evidence graph & RAG design, Temporal vs n8n orchestration, unified Model Gateway, and feedback governance.
- **Subsystem Engineering Reports:** [P0 Foundation](docs/engineering/P0_FOUNDATION_REPORT.md) · [MCP Agentic Interface](docs/engineering/P0_MCP_AGENTIC_INTERFACE.md) · [Notifications & Email](docs/engineering/P0_NOTIFICATION_AUTOMATION.md) · [Temporal Workflows](docs/engineering/P1_TEMPORAL_WORKFLOWS.md) · [Model Gateway](docs/engineering/P1_MODEL_GATEWAY.md) · [Independent Verification](docs/engineering/P1_INDEPENDENT_VERIFICATION.md) · [Evidence Traceability Graph](docs/engineering/P1_EVIDENCE_TRACEABILITY.md) · [Regulatory RAG](docs/engineering/P2_REGULATORY_RAG.md) · [Audit Replay & Revisions](docs/engineering/P2_AUDIT_REPLAY.md) · [Evaluation Lab](docs/engineering/P2_EVALUATION_LAB.md).

---

## 📄 License & Intellectual Property

**Copyright © 2026 Sreyas Chowhan. All rights reserved.**

TradeLoom is proprietary software. All source code, architecture designs, interactive simulators, and documentation contained in this repository are confidential and proprietary. Unauthorized copying, modification, distribution, public display, reverse engineering, or commercial use without prior written authorization from the copyright holder is strictly prohibited.

Compliance verification logic references standards defined by the **International Chamber of Commerce (ICC) Uniform Customs and Practice for Documentary Credits (UCP 600)** and the **International Standard Banking Practice (ISBP 821)**.

---

## 🙏 Credits & Open-Source Acknowledgements

TradeLoom is built on the following open-source projects and community tools. Each component remains under its own license (predominantly MIT / Apache-2.0 / BSD); this section is an attribution of gratitude, not a license transfer — TradeLoom itself remains proprietary as stated above.

**Backend & API**
- [FastAPI](https://fastapi.tiangolo.com) & [Uvicorn](https://www.uvicorn.org) — API framework and ASGI server
- [Pydantic](https://docs.pydantic.dev) (+ pydantic-settings, email-validator) — data validation and settings
- [SQLAlchemy](https://www.sqlalchemy.org) & [Alembic](https://alembic.sqlalchemy.org) — ORM and database migrations
- [PostgreSQL](https://www.postgresql.org) (via psycopg2) in production; SQLite for local development

**Documents, OCR & Reports**
- [PyMuPDF](https://pymupdf.readthedocs.io) — PDF parsing and inspection
- [RapidOCR](https://github.com/RapidAI/RapidOCR) (ONNX Runtime) & [OpenCV](https://opencv.org) — OCR and image preprocessing
- [RapidFuzz](https://github.com/maxbachmann/RapidFuzz) — fuzzy text matching for the regulatory knowledge base
- [ReportLab](https://www.reportlab.com) — PDF audit certificate generation

**AI, Workflows & MCP**
- [Model Context Protocol Python SDK](https://modelcontextprotocol.io) (official MCP SDK) — remote MCP server (`/mcp/`)
- [Pydantic AI](https://ai.pydantic.dev) — evidence-grounded discrepancy investigation agent
- [Temporal](https://temporal.io) Python SDK — durable 10-stage audit workflows (optional)

**Security & Auth**
- [PyJWT](https://pyjwt.readthedocs.io), [cryptography](https://cryptography.io), [argon2-cffi](https://argon2-cffi.readthedocs.io), [pyotp](https://pyauth.github.io/pyotp/) — tokens, encryption, Argon2id password hashing, TOTP MFA
- [httpx](https://www.python-httpx.org) — HTTP client for webhooks, Resend, and model providers

**Frontend**
- [Next.js](https://nextjs.org) & [React](https://react.dev) — web application
- [Recharts](https://recharts.org) — dashboard charts and drill-downs
- [Tailwind CSS](https://tailwindcss.com), [TypeScript](https://www.typescriptlang.org), PostCSS/Autoprefixer — styling and tooling

**Tooling & Infrastructure**
- [Docker](https://www.docker.com), [pytest](https://pytest.org), [Ruff](https://github.com/astral-sh/ruff), [Bandit](https://bandit.readthedocs.io), pip-audit, Gitleaks — testing, linting, and security scanning in CI
- [n8n](https://n8n.io) (optional webhook automation) and [Resend](https://resend.com) (optional email delivery, alongside SMTP)

**Standards**
- **ICC UCP 600** and **ISBP 821** — the documentary-credit examination standards the deterministic rule engine implements (see License above).

Thank you to every maintainer and contributor of the projects above — TradeLoom stands on their work.
