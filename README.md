# TradeLoom — AI-Assisted Trade Finance Document Examination & Discrepancy Intelligence

<div align="center">

[![Live Demo](https://img.shields.io/badge/Live_Demo-trade--loom--k3h3.vercel.app-000000?style=for-the-badge&logo=vercel&logoColor=white)](https://trade-loom-k3h3.vercel.app)
[![API Status](https://img.shields.io/badge/Backend_API-tradeloom--ykeh.onrender.com-46E3B7?style=for-the-badge&logo=fastapi&logoColor=black)](https://tradeloom-ykeh.onrender.com/api/v1/health)
[![API Docs](https://img.shields.io/badge/Swagger_Docs-Interactive_OpenAPI-009688?style=for-the-badge&logo=swagger&logoColor=white)](https://tradeloom-ykeh.onrender.com/docs)
[![Database](https://img.shields.io/badge/Database-Neon_Serverless_Postgres-00E599?style=for-the-badge&logo=postgresql&logoColor=black)](https://neon.tech)

[![Next.js 14](https://img.shields.io/badge/Next.js-14.2-black?logo=next.js)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python)](https://python.org)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-3178C6?logo=typescript)](https://www.typescriptlang.org/)
[![MCP Spec](https://img.shields.io/badge/MCP-2024--11--05-blue?logo=anthropic)](https://modelcontextprotocol.io/)
[![Compliance](https://img.shields.io/badge/Standard-UCP_600_%2B_ISBP_821-success)](#-deterministic-verification-engine-22-rules)
[![License](https://img.shields.io/badge/License-MIT-purple.svg)](LICENSE)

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
High-throughput, type-safe diagnostic pipeline orchestrating Pydantic AI agent tools, hybrid lexical + dense vector regulatory retrieval, and programmatic citation grounding.

[![TradeLoom RAG Architecture](docs/assets/rag_architecture.svg)](https://trade-loom-k3h3.vercel.app/rag-architecture.html)

> 🎮 **[Launch Fullscreen Interactive RAG Motion Simulator ↗](https://trade-loom-k3h3.vercel.app/rag-architecture.html)**  
> *(Click any stage, agent tool, knowledge source, or governance rule in the live simulator to highlight its exact data path and inspect specifications.)*

#### 🔄 The 5-Stage RAG Pipeline Breakdown:
1. **Verified Input Finding:** Emitted by TradeLoom's deterministic verification engine. Compliance status and severity remain immutable before AI investigation begins.
2. **Pydantic AI Investigation Agent:** Orchestrates 4 deterministic tools (`Finding Context`, `Cross-Document Evidence`, `Relevant Regulatory Rules`, `Presentation Document Info`).
3. **Dual Knowledge Base (RAG):** Indexes verified ICC **UCP 600** and **ISBP 821** corpora, querying via Hybrid Lexical (BM25) and Dense Vector retrieval with Reciprocal Rank Fusion.
4. **LLM Diagnostic Synthesis:** Synthesizes retrieved regulatory clauses and document spans into a typed Pydantic schema—strictly governed from altering legal compliance rulings.
5. **Deterministic Grounding Validator:** Programmatically verifies quoted document spans and regulatory articles against original files; unverified assertions are explicitly flagged as uncertain.

---

## 🌐 Live Deployments & Health Endpoints

| Component | Target URL | Status & Description |
|---|---|---|
| **Web Application (Frontend)** | [trade-loom-k3h3.vercel.app](https://trade-loom-k3h3.vercel.app) | Production Next.js 14 client deployed on **Vercel Global Edge Network**. |
| **Backend REST API** | [tradeloom-ykeh.onrender.com](https://tradeloom-ykeh.onrender.com) | FastAPI 0.115 engine running on **Render Cloud** in `Ohio (US East)`. |
| **System Health Check** | [/api/v1/health](https://tradeloom-ykeh.onrender.com/api/v1/health) | Real-time endpoint responding `{"ok": true, "service": "tradeloom-api"}` monitored 24/7. |
| **Interactive OpenAPI Docs** | [/docs](https://tradeloom-ykeh.onrender.com/docs) | Interactive Swagger UI for testing all REST endpoints with JWT authorization. |
| **Active Ruleset Specification** | [/api/v1/ruleset](https://tradeloom-ykeh.onrender.com/api/v1/ruleset) | Metadata endpoint reporting active UCP 600 + ISBP 821 rule engine version. |
| **Serverless Database** | Neon PostgreSQL | Highly available serverless PostgreSQL cluster with connection pooling. |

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
                      │  - PyMuPDF (High-speed Digital Vector) │
                      │  - OpenCV + RapidOCR (Scanned Images)  │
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
     │ - Pass / Fail Verdicts │                     │   (Pydantic AI Diagnostic)│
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
                      │  - Linear Precision Dark UI (Recharts) │
                      │  - Cross-Document Matrix (Single-Call) │
                      │  - Presentation Health Score (0-100%)  │
                      │  - RFC 4180 CSV / Audit PDF Export     │
                      └────────────────────────────────────────┘
```

---

## 🛡️ Deterministic Verification Engine (22 Rules)

TradeLoom implements 22 hardcoded, mathematically exact validation rules. LLMs are **never** permitted to decide whether an invoice is overdrawn or a shipment is late.

> 🛡️ **[Launch Interactive Compliance Verification Pipeline Simulator ↗](https://trade-loom-k3h3.vercel.app/deterministic-verification.html)**  
> *(Step through the 5-column deterministic pipeline: normalized inputs, cross-document comparison, rule evaluation across 6 domains, and immutable verified findings.)*

| Rule Code | Category | UCP 600 / ISBP 821 Citation | Description & Logic |
|---|---|---|---|
| `PTY-001` | Party | UCP 600 Art. 14(a), ISBP C1 | Beneficiary name and address match between LC and Commercial Invoice. |
| `PTY-002` | Party | UCP 600 Art. 14(a), ISBP C2 | Applicant name and address match between LC and Commercial Invoice. |
| `PTY-003` | Party | UCP 600 Art. 20(a)(i) | Carrier identity explicitly named on Bill of Lading. |
| `PTY-004` | Party | UCP 600 Art. 20(a)(i) | Shipper / Consignor linkage verified across transport documents. |
| `AMT-001` | Financial | UCP 600 Art. 18(b) | Invoice amount must not exceed the LC authorized credit amount. |
| `AMT-002` | Financial | UCP 600 Art. 30(b) | 5% tolerance allowance verified for bulk quantities (if applicable). |
| `AMT-003` | Financial | ISBP C5 | Unit price on Commercial Invoice mathematically equals Total / Quantity. |
| `CUR-001` | Financial | UCP 600 Art. 18(a)(iii) | Currency code on invoice strictly identical to LC currency code (e.g. USD vs EUR). |
| `SHP-001` | Shipping | UCP 600 Art. 20(a)(ii) | Bill of Lading indicates Clean "On Board" notation with date and vessel name. |
| `SHP-002` | Shipping | UCP 600 Art. 20(a)(iii) | Port of Loading on Bill of Lading corresponds to port specified in LC. |
| `SHP-003` | Shipping | UCP 600 Art. 20(a)(iii) | Port of Discharge on Bill of Lading corresponds to port specified in LC. |
| `SHP-004` | Shipping | UCP 600 Art. 27 | Bill of Lading must be clean; claused notation (defective goods/packing) raises discrepancy. |
| `DAT-001` | Date | UCP 600 Art. 14(c) | Transport document presented within 21 calendar days after shipment date. |
| `DAT-002` | Date | UCP 600 Art. 20(c) | On Board date does not exceed the Latest Shipment Date mandated in Field 44C. |
| `DAT-003` | Date | UCP 600 Art. 6(e) | Document presentation date does not exceed LC Expiry Date mandated in Field 31D. |
| `GDS-001` | Goods | UCP 600 Art. 18(c) | Description of goods on Commercial Invoice corresponds strictly with LC Field 45A. |
| `GDS-002` | Goods | UCP 600 Art. 14(e) | Goods description in other documents (Packing List, BL) is in general terms not in conflict. |
| `GDS-003` | Goods | ISBP C8 | Total quantity on Packing List matches quantity invoiced and shipped. |
| `COO-001` | Origin | ISBP L1, L2 | Certificate of Origin certifies goods origin in accordance with credit terms. |
| `INS-001` | Insurance | UCP 600 Art. 28(f)(ii) | Insurance coverage minimum 110% of CIF/CIP invoice value. |
| `INS-002` | Insurance | UCP 600 Art. 28(e) | Insurance policy date is on or before the shipment on-board date. |
| `ISP-001` | Inspection | ISBP M1 | Inspection certificate issued by authorized agency (e.g. SGS) prior to shipment. |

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

## 🛠️ Technology Stack

```
Frontend:
├── Framework: Next.js 14.2 (App Router, Server Components + Client Islands)
├── Language: TypeScript 5.0+
├── Styling: Tailwind CSS (Linear Precision Dark Obsidian System)
├── Charts & Data Viz: Recharts 2.15.3 (Declarative SVG, Zero Canvas SSR issues)
└── HTTP Client: Fetch API with automatic JWT Bearer injection

Backend:
├── Framework: FastAPI 0.115+ (ASGI, Async/Await)
├── Language: Python 3.12
├── Validation: Pydantic v2 & Pydantic-Settings
├── ORM & DB: SQLAlchemy 2.0 (QueuePool) + PostgreSQL (Neon Serverless)
├── PDF & OCR: PyMuPDF (fitz) + RapidOCR ONNX + OpenCV Headless
├── AI Agent: Pydantic AI 2.71+ (Grounded diagnostic reasoning)
├── PDF Generation: ReportLab 4.2+ (Vector tabular audit reports)
└── Protocol: Model Context Protocol (MCP 2.3.0 Streamable HTTP & SSE)

Infrastructure:
├── Frontend Hosting: Vercel Global Edge Network
├── Backend Hosting: Render Web Service (Ohio, US East)
├── Database: Neon Serverless PostgreSQL (Ohio, AWS)
└── Keep-Alive: UptimeRobot (Zero-sleep 24/7 pinger)
```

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

### 4. Running Backend Unit Tests
```bash
cd ../backend
pytest tests/unit -v
```
All 27 deterministic verification, normalization, matrix, and extraction unit tests pass in `< 0.5s`.

---

## 🤝 Model Context Protocol (MCP) Integration

TradeLoom includes an enterprise-grade MCP Server mounted directly on FastAPI. External AI assistants (Claude Desktop, Cursor, Windsurf) can connect to inspect trade documents and run investigations:

* **Streamable HTTP:** `https://tradeloom-ykeh.onrender.com/mcp/`
* **Server-Sent Events (SSE):** `https://tradeloom-ykeh.onrender.com/mcp-sse/sse`

For detailed client configuration for Claude Desktop and Cursor, see [docs/MCP_SERVER.md](docs/MCP_SERVER.md).

---

## 📄 License & Attribution

This project is open-source under the [MIT License](LICENSE).  
Document compliance rules follow the **International Chamber of Commerce (ICC) Uniform Customs and Practice for Documentary Credits (UCP 600)** and the **International Standard Banking Practice (ISBP 821)**.
