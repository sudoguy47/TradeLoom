# TradeLoom — Comprehensive Current-State Repository Audit

**Audit date:** 2026-12-15
**Repository root inspected:** `TradeLoom-main/` (the git repository; HEAD `7537f1e`)
**Audit type:** Discovery-only, evidence-based. No source code, configuration, schema, or dependency was modified. No external service was contacted. No email, webhook, Telegram, or provider call was sent.
**Method:** Full-tree file enumeration (564 files excluding `.git`/`node_modules`/caches), direct source reads of all backend routers/services/MCP/Temporal/notification/RAG modules, dependency-manifest inspection, decorator-level endpoint/model/rule extraction, keyword absence searches scoped to `backend/app/**` + `frontend/src/**`, and a non-destructive test run (`pytest tests`, isolated SQLite DB and storage under the OS temp directory, bytecode/cache writing disabled).

> **Superseded prior audit:** A previous version of this file existed in the working tree before this audit began. Its claims were checked against current source and found stale in load-bearing places (it denies the MCP client, SMTP email, Docker, CI, notifications UI, and Temporal compose profile that all exist in the tree inspected here; it lists an outdated MCP tool count and corpus size). This report replaces it wholesale. Where this report and the prior file disagree, trust this report's cited paths.

> **Git working-tree warning (pre-existing, preserved):** `git status` at audit start and finish is identical: 254 entries — **218 staged deletions (`D `) and 36 untracked paths**. The git index is empty (`git ls-files` returns 0) while all files exist on disk. This audit did not alter git state in any way. Rebuilding the index (`git add -A` + commit) is a repo-owner decision, not an audit action.

---

## 1. Executive Summary

TradeLoom is a multi-tenant trade-finance document examination SaaS: a **FastAPI + SQLAlchemy backend** (`backend/app/`), a **Next.js 14 / React 18 frontend** (`frontend/src/`), an optional **Temporal** durable-workflow tier, an **n8n webhook** notification tier, a **Model Context Protocol (MCP)** server *and* client, two Windows desktop shells, a synthetic-dataset engineering package, and a pytest suite of **199 tests (197 passed, 2 failed in this audit's run — root causes in §16)**.

The honest one-paragraph characterization:

- **The deterministic core is real.** Upload validation → PyMuPDF native extraction with conditional RapidOCR fallback → 7 typed heuristic extractors → normalization (Decimal money) → **exactly 22 deterministic cross-document checks** (`CHECKS` registry) → persisted findings → ReportLab PDF/JSON reports. Compliance *decisions* are made by deterministic Python; no LLM vote can override them (`comparison.py` docstring + `discrepancy_ai/agent.py` system prompt laws).
- **The AI layer is real but bounded and optional.** A multi-provider `ModelGateway` (OpenAI/Gemini/Anthropic/DeepSeek/local-Llama) feeds (a) grounded LLM extraction refinement merged *under* deterministic values, and (b) a **single** pydantic-ai investigation agent with 4 read-only tools and a post-hoc validator. There is no multi-agent system, no LangGraph/LangChain/CrewAI/AutoGen/Autonomous planning, no chatbot, no streaming.
- **RAG is in-memory TF-IDF + RapidFuzz**, not a vector database and not neural embeddings: 20 hand-authored UCP 600/ISBP 821 chunks (`corpus.py`: 13 + 7) plus tenant chunks persisted in Postgres with a truncated JSON "embedding" that retrieval does not actually use for DB chunks (it recomputes TF-IDF from text).
- **MCP is the most complete integration surface:** a Tools+Resources server (23 tools, 8 resources, 0 prompts) mounted at `/mcp` (Streamable HTTP) and `/mcp-sse` (legacy SSE), standalone stdio/HTTP/SSE runners, JWT+RBAC+tenant isolation, per-tool policy/rate-limit/idempotency/approvals/audit-logging — plus an outbound MCP *client* with allowlists for external servers (no external server is configured in-repo).
- **Automation is real but opt-in and partly unverified:** `BackgroundTasks` pipeline by default; Temporal 10-stage workflow behind `TEMPORAL_ENABLED=false` + compose profile; SMTP email and HMAC-signed n8n webhooks with retries/preferences/quiet-hours/logs — with **no Telegram/Slack/Discord**, no Celery/Redis, no cron/scheduler (digest mode is preference-only).
- **Surprises a skeptic should note:** (1) password-reset tokens are **returned in the API response when `ENVIRONMENT=development` — which is the default** (`auth.py:165-166`); (2) `llm_extract` calls the gateway with `organization_id=""`, so extraction token/cost logging silently no-ops; (3) `pyproject.toml` dependencies diverge from `requirements.txt` (missing `temporalio`, `pydantic-ai`, `mcp`; non-headless OpenCV); (4) the Temporal end-to-end test fails because its test worker registers only 7 legacy activities while the workflow now calls 13+; (5) README/console docs describe rule IDs and corpus coverage that do not match the code (see §12, §21).

Everything below is categorized with exactly one of: **IMPLEMENTED / PARTIALLY IMPLEMENTED / CONFIGURED BUT UNVERIFIED / PLACEHOLDER / DOCUMENTED ONLY / NOT FOUND**, with file evidence.

---

## 2. Repository Overview

| Area | Path | Contents (verified) |
|---|---|---|
| Backend app | `backend/app/` | `main.py`, `config.py`, `database.py`, `deps.py`, `security.py`, `models.py` (38 tables), `seed.py`; 16 routers; services: `extraction`, `audit_service`, `comparison`, `normalization`, `reports`, `storage`, `ai_config`, `demo_docs`, `docs_service` + packages `document_ai/`, `verification/`, `verification_pipeline/`, `discrepancy_ai/`, `model_gateway/`, `rag/`, `temporal/`, `notifications/`, `evidence_graph/`, `replay/`, `eval_lab/` |
| MCP | `backend/app/mcp/`, `backend/app/mcp_client/` | Server (`server.py`, `transport.py`, `auth.py`, `policy.py`, tools/, resources/), client (`client.py`, `registry.py`) |
| Migrations | `backend/alembic/versions/` | 10 revisions, baseline `874d1b64ae40` → head `c9f6a3b31d07` |
| Frontend | `frontend/src/` | 14 `page.tsx` routes (`/`, `/login`, `/register`, `/dashboard`, `/documents`, `/audits`, `/audits/new`, `/audits/[id]`, `/reports`, `/notifications`, `/settings`, `/team`, `/docs`, `/eval-lab`), 18 components, `lib/api.ts` fetch wrapper, `lib/auth.tsx` |
| Desktop | `desktop/` | `desktop_webview.py` (pywebview shell), `tradeloom_native_gui.py` (37 KB native GUI), `TradeLoom.spec` (PyInstaller), README |
| Dataset engineering | `dataset_engineering/` | `build_schema.py`, `catalog.py`, `generators.py`, `renderers.py`, `run_pipeline.py`, `validator.py` (offline synthetic SFT generation; not imported by the app) |
| Datasets | `datasets/tradeloom_sft/pilot/` | 5 pilot JSONL files (classification/evidence/extraction/investigation/uncertainty) + validation report — consumed opportunistically by Eval Lab seeding |
| Samples | `sample_documents/` | 6 PDFs (LC, Commercial Invoice, Packing List, Ocean B/L, Certificate of Origin, Inspection Certificate). **No Insurance Certificate sample.** |
| Docs | `docs/` | `MCP_SERVER.md`, engineering reports (P0/P1/P2 …), `integrations/n8n_tradeloom_workflow.json`, assets, `rag_architecture.html` |
| Root docs | `README.md`, `CURRENT_ARCHITECTURE.md`, `BUG_AUDIT.md`, `EVIDENCE_VALIDATION.md`, `EXTRACTION_SCHEMA.md`, `FIX_PROGRESS.md`, `SECURITY.md`, `AGENTS.md`, `CLAUDE.md` | Mixed current/stale (see §21) |
| Editor/agent configs | `.mcp.json`, `opencode.json`, `.cursor/`, `.vscode/`, `.claude*/`, `.agents/` | `.mcp.json` registers `tradeloom` (`python3 -m app.mcp.transport --transport stdio`) + `unslop` (`npx …`) editor MCP servers |
| Launchers | `TradeLoom.bat`, `TradeLoom-Native.bat` | Windows native launchers |
| Infra | `docker-compose.yml`, `docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.github/workflows/ci.yml`, `.env.example` | See §17 |

**Languages/runtime:** Python ≥3.11 (Docker pins 3.12-slim; CI 3.12), TypeScript 5.6.2 / React 18.3.1 / Next 14.2.35 (Node 20 images; CI Node 22), SQL (Postgres 16 in compose; SQLite default locally), PowerShell/batch launchers, plain JS in `desktop/` shells (Python).

---

## 3. Complete Technology Stack

Versions are manifest specifiers (`>=`), not lockfile pins — there is **no lockfile** for Python (no `requirements.lock`/`poetry.lock`) and the frontend lockfile is optional in its Dockerfile (`package-lock.json*`).

| Technology | Version (manifest) | Purpose | Actual usage | Status |
|---|---|---|---|---|
| FastAPI | `requirements.txt:2` `>=0.115.0` | API framework | 16 routers, 109 routes + health/ruleset + MCP mounts (`main.py:134-152`) | IMPLEMENTED |
| Uvicorn | `>=0.30.0` | ASGI server | Dockerfile CMD, desktop shells | IMPLEMENTED |
| SQLAlchemy | `>=2.0.0` | ORM | 38 models, hand-written queries; **zero `relationship()` declarations** (FK columns only) | IMPLEMENTED |
| Alembic | `>=1.13.0` | Migrations | 10 revisions; Dockerfile runs `alembic upgrade head` | IMPLEMENTED |
| psycopg2-binary | `>=2.9.9` | Postgres driver | compose `DATABASE_URL`; SQLite default without it | IMPLEMENTED |
| Pydantic v2 + settings | `>=2.7.0` / `>=2.2.0` | Schemas/config | All request/response/env models | IMPLEMENTED |
| PyMuPDF (`pymupdf`) | `>=1.24.0` | PDF parse/render/tables | `pdf_reader.py`, `extraction.py` | IMPLEMENTED |
| RapidOCR-ONNXRuntime | `>=1.2.0` | OCR | `ocr_engine.py:63` `RapidOCR()` | IMPLEMENTED |
| OpenCV headless | `>=4.10.0` | Image preprocessing | `image_preprocessing.py` only (28 `cv2` hits, 1 file) | IMPLEMENTED (narrow) |
| Pillow (transitive via PyMuPDF/RapidOCR) | — | Raster images | `pdf_reader.py`, `ocr_engine.py`, image uploads | IMPLEMENTED (undeclared direct dep) |
| NumPy (transitive) | — | TF-IDF vectors, OCR arrays | `rag/retrieval.py`, `ocr_engine.py` | IMPLEMENTED (undeclared direct dep) |
| RapidFuzz | `>=3.9.0` | Fuzzy lexical search/name & goods matching | `rag/retrieval.py`, `normalization.py` | IMPLEMENTED |
| ReportLab | `>=4.2.0` | PDF reports | `services/reports.py` | IMPLEMENTED |
| httpx | `>=0.27.0` | HTTP client | LLM adapters, n8n client, AI-config tests | IMPLEMENTED |
| PyJWT | `>=2.8.0` | JWT HS256 | `security.py` (PBKDF2-HMAC-SHA256 200k rounds, stdlib) | IMPLEMENTED |
| cryptography (Fernet) | `>=42.0.0` | Encrypt org AI keys at rest | `ai_config.py:24-27` (key = SHA-256(`SECRET_KEY`)) | IMPLEMENTED |
| python-multipart / dateutil / email-validator | `>=0.0.9` / `>=2.9.0` / `>=2.0.0` | Uploads/dates/email fields | Routers, normalization, `EmailStr` | IMPLEMENTED |
| temporalio | `>=1.5.0` (requirements only) | Durable workflows | `services/temporal/*`; **absent from `pyproject.toml` dependencies** | PARTIALLY IMPLEMENTED (§9) |
| pydantic-ai | `>=2.71.0` (requirements only) | Investigation agent | `discrepancy_ai/*`; **absent from `pyproject.toml`** | IMPLEMENTED |
| mcp (Python SDK) | `>=2.3.0` (requirements only) | MCP server+client | `app/mcp/*`, `app/mcp_client/*`; **absent from `pyproject.toml`** | IMPLEMENTED |
| Next.js / React / Recharts | `^14.2.35` / `18.3.1` / `^2.15.3` | Frontend + charts | `frontend/src/**`; Recharts used by dashboard/charts components | IMPLEMENTED |
| Tailwind CSS | `3.4.12` (devDep) | Styling (token-driven per `AGENTS.md`) | Frontend | IMPLEMENTED |
| Postgres | `postgres:16-alpine` (compose) | Primary DB (compose) | Default dev DB is SQLite file (`config.py:20`) | CONFIGURED BUT UNVERIFIED (runtime) |
| Temporal server | `temporalio/auto-setup:1.25.2` (compose `automation` profile) | Workflow server | Profile-gated; default off | CONFIGURED BUT UNVERIFIED |
| n8n | `n8nio/n8n:1.68.0` (profile) | Webhook automation host | Profile-gated; workflow is a static JSON template | CONFIGURED BUT UNVERIFIED |
| Mailpit | `axllent/mailpit:v1.21` (profile) | Local SMTP sink | `email-sink`/`automation` profiles | CONFIGURED BUT UNVERIFIED |
| pywebview / PyInstaller | `pyproject.toml` optional `desktop` | Windows shells | `desktop/*.py`, `TradeLoom.spec` | CONFIGURED BUT UNVERIFIED |
| pytest / pytest-asyncio / ruff / bandit / pip-audit / hypothesis | `pyproject.toml` dev extras; CI installs subset | Tests/lint/security scan | CI runs ruff+bandit+pytest subset; hypothesis declared but unused in `backend/tests/**` (0 hits) | IMPLEMENTED (hypothesis: unused) |
| Celery, Redis, LangChain, LangGraph, CrewAI, transformers, sentence-transformers, FAISS/Qdrant/Chroma/Pinecone, PaddleOCR, EasyOCR, Tesseract, WeasyPrint, slack/telegram SDKs | — | — | 0 imports in app code (keyword scans §5/§9) | NOT FOUND |

**Dependency-drift finding:** `backend/pyproject.toml` `[project] dependencies` omits `temporalio`, `pydantic-ai`, `mcp`, `psycopg2-binary` (postgres is an extra) and pins `opencv-python` (GUI build) instead of `opencv-python-headless`, while `requirements.txt` (used by Docker + CI) includes all of them. `pip install .` from `pyproject.toml` yields a backend that crashes on Temporal/MCP imports. Evidence: `backend/pyproject.toml:36-53` vs `backend/requirements.txt:20-22`.

---

## 4. Product Feature Inventory

### A. Document Management

| Feature | Evidence | Status |
|---|---|---|
| Single + multiple upload | `POST /api/v1/audits/{id}/documents` accepts `list[UploadFile]` (`documents.py:84-159`) | IMPLEMENTED |
| Upload validation (ext + magic bytes + 25 MB + empty) | `storage.py:validate_upload` (`.pdf/.jpg/.jpeg/.png` only; TIFF/BMP accepted by OCR path but **rejected at upload**) | IMPLEMENTED |
| SHA-256 dedup within audit | `documents.py:104-112` | IMPLEMENTED |
| PDF processing (native text/blocks/words/tables, encrypted-PDF rejection) | `pdf_reader.py:41-67,69-171` | IMPLEMENTED |
| Image upload OCR (PNG/JPG) | `extraction.py:121-148` | IMPLEMENTED |
| Classification (7 types + other; content signals → filename fallback) | `extraction.py:classify_document`; confirm ≥0.75 (`documents.py:149`) | IMPLEMENTED |
| Manual reclassification | `PATCH /documents/{id}/classification` | IMPLEMENTED |
| Document preview / in-app PDF viewer | No viewer component in `frontend/src/components/**` (preview keyword hits are docs-admin only); download-only UX | NOT FOUND |
| Download (owning-storage path guard) | `GET /documents/{id}/download` + `storage.resolve_owned_path` | IMPLEMENTED |
| Local filesystem storage, org/audit-partitioned | `storage.py:save_document` (`STORAGE_DIR/<org>/<audit>/…`) | IMPLEMENTED |
| Cloud object storage (S3 etc.) | Docstring says "S3-compatible layout" (`storage.py:1`); no boto/S3/GCS code | DOCUMENTED ONLY |
| Document deletion (single) | No `DELETE /documents/{id}` route exists (0 hits in `documents.py`); only whole-audit delete | NOT FOUND |
| Versioning (immutable versions + parent link) | `POST/GET /documents/{id}/versions`, `version`, `parent_document_id` (`documents.py:187-261`) | IMPLEMENTED |
| Version compare / revision impact | `GET /documents/{id}/compare/{other_id}`; `replay/service.py:compare_document_versions` | IMPLEMENTED |
| Extraction history (`ExtractionRun` log) | `audit_service.py:159,204-208`; surfaced via `/audits/{id}/status` | IMPLEMENTED |
| Manual field correction on extraction | `PATCH /documents/{id}/extraction/fields`, `GET …/extraction` | IMPLEMENTED |
| Reprocess single document | `POST /documents/{id}/reprocess` | IMPLEMENTED |

### B. Trade Finance & Compliance

| Feature | Evidence | Status |
|---|---|---|
| LC (SWIFT MT700 + narrative) extraction | `document_ai/extractors/lc_extractor.py`, `schemas/lc_schema.py` | IMPLEMENTED |
| Commercial Invoice (incl. line-item/arithmetic inputs) | `invoice_extractor.py`, `invoice_schema.py` | IMPLEMENTED |
| Bill of Lading | `bill_of_lading_extractor.py` | IMPLEMENTED |
| Packing List | `packing_list_extractor.py` | IMPLEMENTED |
| Certificate of Origin | `coo_extractor.py` | IMPLEMENTED |
| Insurance Certificate | `insurance_extractor.py`; rules INS-001/002 | IMPLEMENTED (no sample PDF in `sample_documents/`) |
| Inspection Certificate | `inspection_extractor.py` | IMPLEMENTED |
| Cross-document comparison | `comparison.py:run_comparisons` over `ComparisonContext` | IMPLEMENTED |
| Discrepancy detection → Findings | `comparison.py:430-472` (+ synthetic missing-field/document findings) | IMPLEMENTED |
| UCP 600 / ISBP 821 rule refs per check | `CHECKS[].rule` strings, e.g. Art. 18(c), 20(a)(ii), 28(f)(ii) | IMPLEMENTED |
| Rule engine + registry | `verification/engine.py:VerificationEngine`, `rules_registry.py` (populated lazily from `CHECKS`) | IMPLEMENTED |
| Rule execution history | `RuleEvaluation` rows persisted per run (`comparison.py:426-429`) | IMPLEMENTED |
| Compliance reports (PDF+JSON) | `services/reports.py`, `POST/GET /audits/{id}/reports`, download routes | IMPLEMENTED |
| Financial calculations (Decimal, LC tolerance parsing) | `verification/financial_rules.py` (13 `Decimal` uses), `parse_lc_tolerance_ratio` | IMPLEMENTED |
| Deterministic risk/health scoring (surfaced via MCP + dashboard counts) | `mcp/tools` risk summary impl (`get_risk_summary_impl`); dashboard GROUP BY counts | IMPLEMENTED |

### C. Dashboard & Reporting

| Feature | Evidence | Status |
|---|---|---|
| Dashboard statistics (status/severity/category/status-of-findings) | `GET /api/v1/dashboard` (`dashboard.py:24+`) | IMPLEMENTED |
| Processing history / audit trail events | `AuditEvent` + `log_event` (`audit_service.py:43-50`) | IMPLEMENTED |
| Audit list/detail pages, create wizard | `frontend/src/app/audits/**` | IMPLEMENTED |
| Findings CSV export | `GET /audits/{id}/findings/export` → `StreamingResponse` (`audits.py:813`) | IMPLEMENTED |
| Comparison matrix | `GET /audits/{id}/comparison-matrix` (`audits.py:586`) + `CrossDocumentComparison.tsx` | IMPLEMENTED |
| PDF report generation + download | `reports.py` (ReportLab), `downloadFile` in `lib/api.ts` | IMPLEMENTED |
| Docs export (markdown) | `GET /api/v1/docs/export/markdown` | IMPLEMENTED |
| User activity history (global) | Per-audit events exist; no cross-audit user-activity endpoint/page found | PARTIALLY IMPLEMENTED |
| Recharts analytics visuals | `components/charts.tsx`, dashboard page | IMPLEMENTED |

### D. User & Organization Management

| Feature | Evidence | Status |
|---|---|---|
| Registration / login / refresh / logout | `auth.py:79-138` (logout is stateless no-op ack) | IMPLEMENTED |
| JWT access (120 min) + refresh (7 d), PBKDF2 passwords | `security.py:15-55`, `config.py:24-25` | IMPLEMENTED |
| Forgot/reset password | Token lifecycle implemented (`auth.py:141-190`, hashed, 30-min, rate-limited); **delivery not wired** — token returned in response when `ENVIRONMENT=development` (the default) | PARTIALLY IMPLEMENTED (security issue, §15) |
| Profiles + password change | `PATCH /me/profile`, `POST /me/password` (`org.py:194-220`) | IMPLEMENTED |
| Roles: viewer/auditor/commercial_manager/admin/owner (ranked) | `deps.py:13-19 ROLE_RANK`, `require_roles` | IMPLEMENTED |
| Organization CRUD (create-on-register, update) | `org.py:33-62` | IMPLEMENTED |
| Multi-tenancy + tenant isolation (404-masking) | `deps.py:verify_audit_access` etc.; tested in `tests/security/test_rbac.py`, adversarial suites | IMPLEMENTED |
| Team management + invites | `org.py:64-172` (`/team`, `/team/invite`, PATCH/DELETE member) | IMPLEMENTED |
| Admin functionality | Owner/admin gates via `require_roles`; docs admin config (`DocsConfiguration`, `/api/v1/docs/config`) | IMPLEMENTED (scattered, no single admin console) |
| Demo auto-seed on empty DB | `main.py:60-75` lifespan seeds `demo@tradeloom.app` if absent | IMPLEMENTED (risk: §15/§21) |

---

## 5. AI / LLM Architecture Inventory

### A. LLM infrastructure

| Aspect | Finding | Evidence |
|---|---|---|
| Providers | OpenAI, Google Gemini, Anthropic (Claude), DeepSeek, local OpenAI-compatible (Ollama/Llama) — 5 canonical | `model_gateway/providers.py:41-340` (5 `httpx` adapters, no vendor SDKs), `ai_config.py:50` |
| Vendor SDKs | **None installed or imported** — raw `httpx.post` to each API + pydantic-ai model classes for the agent path only | `providers.py`, `discrepancy_ai/model_factory.py` |
| Default models | `gpt-4o-mini`, `gemini-1.5-flash`, `claude-3-5-sonnet-20241022`, `deepseek-chat`, `llama3.1` | `config.py:36-44`, `ai_config.py:133-140` |
| OpenRouter / vLLM / Hugging Face / transformers | Canonical-name search across `backend/app/**`: 0 provider adapters; "ollama" only as alias → `llama` | `router.py:CANONICAL_PROVIDERS` |
| Config resolution | Org DB config (Fernet-encrypted keys, primary) → env vars → offline. `local_only_policy` forces local. Per-provider rows with priority | `ai_config.py:68-130` |
| Model routing | `ModelRouter.resolve_candidates`: task_routing → org provider → priority rows → env → canonical order; filters by `allowed_providers`, local-only, circuit breaker | `model_gateway/router.py` |
| Fallback | Gateway iterates candidates on failure; marks `fallback_used`, attempts | `gateway.py:71-113` |
| Retry | **No per-provider retry/backoff in gateway adapters** (single attempt each); fallback-to-next-provider only. (n8n client has retries; gateway does not.) | `providers.py`, `gateway.py` |
| Circuit breaker | In-process, per-org+provider | `model_gateway/circuit_breaker.py`, used `gateway.py:99,103` |
| Streaming | No `stream=True`, no SSE LLM streaming anywhere | keyword scan: 0 hits in app code |
| Token/cost tracking | Adapters parse usage → tokens + estimated USD (hardcoded 2024-era price table); persisted to `LLMUsageLog` **only when `organization_id` non-empty** | `providers.py:16-38`, `gateway.py:18-43` |
| Extraction logging gap | `extraction._llm_call` builds `GatewayRequest(organization_id="")` (`extraction.py:359-364`) → `_record_usage` no-ops → **LLM extraction usage/cost is never persisted** | IMPLEMENTED path, observability gap |
| Timeouts | Gateway request timeout (60 s extraction call), agent 30 s (`runner.py:47`), connection-test 20 s | `extraction.py:363` |
| Structured output | Anthropic/OpenAI/Gemini/DeepSeek `response_format`/JSON mode + Pydantic re-validation in gateway; extraction path validates via per-doc schemas then evidence-grounds every value | `gateway.py:86-96`, `extraction.py:397-425` |
| Prompt templates | Inline f-string prompts (extraction), `SYSTEM_PROMPT` constant (agent), critic prompt (verification pipeline). No prompt-template registry/versioning beyond `PROMPT_VERSION` strings in verifiers | `extraction.py:384-388`, `agent.py:37-60` |
| Offline default | `LLM_PROVIDER=""` → deterministic extractor only; investigation records `status="unavailable"`, confidence `None` | `config.py:34`, `runner.py:86-107` |
| Task routing | `task_routing` JSON on `AiConfiguration`; consumed by router | `ai_config.py:197`, `router.py` |

Conclusion: **a real LLM integration exists and is exercised by tests with test doubles (pydantic-ai `TestModel`, mocked gateways — `tests/test_multi_llm.py`, `tests/ai/*`); no live provider call was (or may be) made during this audit, so live connectivity/quality is CONFIGURED BUT UNVERIFIED.** `PUT /org/ai-settings` + `POST /org/ai-settings/test` perform real minimal probe calls when an operator supplies keys (`ai_config.py:test_connection`).

### B. AI features (execution paths)

| Capability | Execution path | Status |
|---|---|---|
| Document extraction (LLM refinement) | `audit_service.extract_document` → `extraction.llm_extract` (gateway → JSON → schema validate → `ground_value_in_pages` discard-ungrounded) → `merge_extractions` (deterministic wins ties; disagreement flagged) | IMPLEMENTED |
| Classification | Deterministic keyword/token rules (`classify_document`) — **not** LLM | IMPLEMENTED (non-AI) |
| Discrepancy explanation / investigation | `POST /findings/{id}/investigate` + batch `/audits/{id}/investigate-discrepancies` → pydantic-ai agent → `validate_investigation_result` → `FindingInvestigation` row | IMPLEMENTED |
| Compliance reasoning | Agent + deterministic critic layers (§6); verdicts never altered | IMPLEMENTED (bounded) |
| Recommendations | `suggested_action` (deterministic, per rule outcome) + agent `suggested_review_action` | IMPLEMENTED |
| Report generation | Deterministic ReportLab builder; LLM does not author reports | IMPLEMENTED (non-AI) |
| Summarization | No summarizer; RAG `multi_step_retrieval` synthesizes a template sentence | NOT FOUND (as LLM feature) |
| Chatbot / conversational AI | 0 chat UI/routes (keyword `chat` hits are model names only) | NOT FOUND |
| Function/tool calling | Pydantic-AI agent tools (4 read-only DB/RAG functions) | IMPLEMENTED (bounded, §6) |
| Model-generated decisions | Explicitly prohibited by system prompt law #1 + runner never mutates findings | NOT FOUND (by design — deterministic authority) |

### C. Agentic AI — see §6. **D. RAG — see §5.1 below.**

### 5.1 RAG & knowledge infrastructure

| Component | Finding | Status |
|---|---|---|
| Vector database (pgvector/Qdrant/Chroma/FAISS/Pinecone) | Absent. `pgvector` appears once as a string in `models.py`; no extension, no vector column type — chunks store `embedding_json` (JSON list, truncated to 128 dims at ingest, `retrieval.py:353`) | NOT FOUND |
| Embedding model | None. "Dense vector" = in-memory TF-IDF matrix (`numpy`, `retrieval.py:25-59`); query embedded against same vocab | NOT FOUND (neural); TF-IDF IMPLEMENTED |
| Lexical search | RapidFuzz `token_set_ratio` over full chunk text — docstring calls it "BM25 surrogate" (`retrieval.py:80`); **it is not BM25** | IMPLEMENTED (mislabeled) |
| Hybrid + rerank | `(1-α)·lex + α·vec` + title-overlap bonus (`retrieval.py:174-239`) | IMPLEMENTED |
| Chunking | Static hand-authored corpus entries (not a chunker over source PDFs); tenant ingest takes pre-chunked items | PARTIALLY IMPLEMENTED |
| Corpus | **20 entries total**: 13 UCP 600 articles + 7 ISBP 821 groups, 150-line `corpus.py` (~14 KB). Not the full 39-article UCP 600 / 821-paragraph ISBP | IMPLEMENTED (subset) |
| DB-backed tenant chunks | `RegulatoryChunkRecord` (org-nullable = public baseline), ingest endpoint with content-hash idempotency, metadata filters (regulation/edition/source_type/jurisdiction) | IMPLEMENTED |
| Citation generation/verification | `POST /compliance/rag/verify-citation` + `verify_citation` (fuzzy excerpt match ≥55) | IMPLEMENTED |
| Retrieval pipelines | `hybrid_search`, `multi_step_retrieval` (fixed 2-step UCP→ISBP; no agent loop) | IMPLEMENTED (fixed pipeline) |
| Semantic search with neural embeddings | — | NOT FOUND |
| "FTS5 / BM25 / dense embeddings" doc claims | `docs/`, `CURRENT_ARCHITECTURE.md` describe capabilities the code does not have | DOCUMENTED ONLY |

---

## 6. Agentic AI Inventory

**Verdict: one bounded, single-agent, tool-using diagnostic workflow exists. There is no autonomous agent system, no multi-agent orchestration, no planning/delegation/memory framework.**

| Question | Answer | Evidence |
|---|---|---|
| Frameworks (LangGraph/LangChain/CrewAI/AutoGen/Semantic Kernel) | None — 0 imports. Uses **pydantic-ai** `Agent` | `discrepancy_ai/agent.py:15,63-67` |
| Are agents implemented? | One: `discrepancy_investigation_agent` (`output_type=DiscrepancyInvestigationResult`, typed `InvestigationDeps`) | `agent.py:63-67` |
| Autonomous or predefined? | Predefined single-run: prompt → agent may call 4 tools → structured output → deterministic validator → persist. 30 s timeout, 15-min idempotency cache | `runner.py:41-220` |
| Can it call tools? | Yes — exactly 4 read-only tools: `get_finding_context`, `get_cross_document_evidence` (tenant-scoped join), `retrieve_regulatory_rule` (RAG), `list_presentation_documents`. No write tools, no generic execution | `agent.py:70-168` |
| Connected to real operations? | Yes — invoked from REST (single/batch), MCP tools (`investigate_finding`, `investigate_multiple_findings`), and Temporal activity | `findings.py`, `mcp/tools/*`, `temporal/activities.py` |
| Orchestration / supervisor / delegation | None. Batch = sequential `for` loop (`runner.py:279-296`). Temporal workflow is a fixed 10-stage pipeline, not agent planning | — |
| Memory/state | No agent memory. Stateless per run; persistence is the `FindingInvestigation` row + validator-cached `retrieved_chunks` in deps | `agent.py:34`, `runner.py:145-164` |
| Human-in-the-loop | Yes, outside the agent: correction approve/apply flow, MCP approval records, Temporal approval pause (§9) | `findings.py:261-354`, `mcp/policy.py` |
| Safeguards | System-prompt laws (no verdict authority, zero fabrication, must abstain `is_conclusive=False`), output validator re-grounds evidence/citations, unavailable≠failed semantics with `confidence=None`, role gate `auditor+` | `agent.py:37-60`, `validator.py`, `runner.py:58,86-107` |
| Independent verification (adjacent, not an "agent") | Deterministic evidence + regulatory verifiers always/conditionally run; critic is deterministic rule-consistency checks with **opt-in** LLM critique (`use_critic_llm=False` default, `POST /findings/{id}/verify-independent?use_critic_llm=…`), aggregator persists `VerifierExecution` rows | `verification_pipeline/pipeline.py:14-96` |

Classification: investigation agent **IMPLEMENTED** (bounded); autonomous/multi-agent system **NOT FOUND**; "agentic multi-step RAG" as marketed **PARTIALLY IMPLEMENTED** (fixed pipeline).

---

## 7. MCP Inventory

TradeLoom is **both an MCP server and an MCP client**. (The prior audit's "client not found / 5 tools" claims are false for this tree.)

### Server (`backend/app/mcp/`)

| Aspect | Finding | Evidence |
|---|---|---|
| SDK | `mcp>=2.3.0`, `MCPServer(name="tradeloom-mcp", version="1.1.0")` | `server.py:9,49-53` |
| Mounts | Streamable HTTP at `/mcp`, legacy SSE at `/mcp-sse` (mounted in FastAPI lifespan app, `main.py:88-107`) | `transport.py:57-67` |
| Standalone runners | `python -m app.mcp.transport --transport stdio\|streamable_http\|sse` (default streamable_http :8020); editor config uses stdio | `transport.py:70-97`, `.mcp.json` |
| **Tools (23)** | Read (8): `get_audit_status`, `get_audit_findings`, `get_finding_details`, `get_document_metadata`, `get_verification_report`, `get_risk_summary`, `compare_audits`, `get_investigation_history`. Action (9): `start_document_audit`, `investigate_finding`, `investigate_multiple_findings`, `generate_audit_report`, `draft_correction`, `validate_correction`, `request_human_approval`, `create_audit_revision`, `trigger_approved_notification`. Workflow (6): `start_audit_workflow`, `get_workflow_status`, `get_workflow_history`, `retry_failed_stage`, `cancel_eligible_workflow`, `get_pending_approvals` | `server.py:61-413` (23 `@mcp_server.tool()`) |
| **Resources (8)** | `tradeloom://regulations/ucp600[/{article_id}]`, `…/isbp821[/{paragraph_id}]`, `tradeloom://schemas/documents[/{doc_type}]`, `tradeloom://rules/verification[/{rule_id}]` — served from static corpus / `VerificationEngine` registry | `server.py:421-466`, `resources/*.py` |
| Prompts | 0 prompt registrations | `@mcp_server.prompt` search: 0 hits |
| AuthN/AuthZ | Bearer JWT (access token) via tool arg or `Authorization`/`X-Tradeloom-Key` headers → user + org membership; per-tool policy table (min role, rate limit, state-changing, approval-required) | `mcp/auth.py:70-103`, `mcp/policy.py:MCP_PERMISSION_POLICY` |
| Tenant isolation | `verify_mcp_audit/finding` wraps `deps.verify_*` (404-masking cross-tenant) | `mcp/auth.py:106-151` |
| Idempotency / approvals / audit | `MCPOperationRecord` idempotency keys, `ApprovalRecord` revision-bound approvals with TTL, `MCPToolAuditLog` + structured invocation logging, in-memory rate limits per org/tool | `mcp/policy.py`, `models.py:511-599` |
| Transport security | DNS-rebinding protection off by default in dev (`MCP_ENABLE_DNS_REBINDING_PROTECTION=false`, wildcard hosts), forced on in production; prod compose requires explicit allowlists | `transport.py:20-35`, `docker-compose.prod.yml` |
| REST admin surface | `/api/v1/approvals*`, `/api/v1/mcp/servers*` (CRUD + `/discover`), `/api/v1/mcp/audit-logs` (`mcp_integrations.py`) — **no frontend UI calls these** (settings page covers AI settings only) | IMPLEMENTED (API-only) |
| Tests | `tests/mcp/test_mcp_{transport,tools,security,resources,agentic_p0b}.py` — all passed in audit run | IMPLEMENTED |

Status: MCP server **IMPLEMENTED**; live external-client interop **CONFIGURED BUT UNVERIFIED** (no external client exercised this audit, per rules).

### Client (`backend/app/mcp_client/`)

| Aspect | Finding | Evidence |
|---|---|---|
| Transports | Outbound Streamable HTTP (`streamable_http_client`) + SSE (`sse_client`) via `ClientSession`; **stdio deliberately refused** for discovery and invocation from the API worker | `client.py:23-40,45-50,110-111` |
| Registry | `ExternalMCPServer` rows (org-scoped): endpoint, transport, allowlisted tools/resources, data-forwarding flag, timeout, last status | `models.py:580-599`, `registry.py:resolve_server_headers` |
| Discovery | `POST /mcp/servers/{id}/discover` → lists tools/resources, classifies allowlisted vs untrusted (never auto-trusted) | `client.py:43-89` |
| Invocation | `invoke_external_tool`: enabled + allowlist + confidential-data gate enforced; timeout-wrapped | `client.py:92-126` |
| Configured instances in-repo | None (blank DB by default) | CONFIGURED BUT UNVERIFIED |

Status: MCP client **PARTIALLY IMPLEMENTED** (complete code path, zero configured servers, stdio execution intentionally disabled).

---

## 8. TCP Inventory

| Search scope | Finding |
|---|---|
| `backend/app/**` for `socket`, `TCPServer`, `create_server`, `start_server`, `asyncio` servers | **0 hits.** No TCP server, socket protocol, or connection manager exists in the backend. |
| `desktop/desktop_webview.py` | Only a client-side probe: `socket.socket(AF_INET, SOCK_STREAM)` connect-check `_is_port_open()` (`desktop_webview.py:_is_port_open`) — verifies localhost :8010/:3000 are listening before opening the webview. This is not a product TCP feature. |
| `backend/tests/automation/test_notifications_p0c.py` | Test-only fake SMTP server (`TCPServer`, 1 hit) used to verify email delivery locally. Test infrastructure, not product capability. |

**Verdict: TCP as a product/integration capability — NOT FOUND.** The only sockets are (a) the desktop port probe and (b) a test SMTP sink. MCP's Streamable HTTP/SSE transports (§7) are HTTP-layer transports and are inventoried separately; nothing in the repo implements raw TCP-framed messaging, banking socket integration, or TCP listeners.

---

## 9. n8n & Automation Inventory

| Capability | Finding | Evidence | Status |
|---|---|---|---|
| n8n outbound webhook client | Versioned `DomainEvent` v1.0 payloads (privacy-sanitized: counts/rules/status/URLs only — no document text, amounts, secrets), HMAC-SHA256 `X-TradeLoom-Signature` + timestamp anti-replay (±300 s), exp backoff retries (default 3, 0.2 s base; no retry on 4xx except 429), idempotent `NotificationLog` | `notifications/n8n_client.py:82-309` | IMPLEMENTED |
| n8n inbound ack | `POST /api/v1/webhooks/n8n/ack` verifies HMAC+timestamp, records ack, flags replay duplicates | `routers/notifications.py:389+`, `n8n_client.py:434-448` | IMPLEMENTED |
| n8n container | `n8nio/n8n:1.68.0`, `automation` profile, healthcheck, shared `tradeloom-internal` network, `TRADELOOM_N8N_SECRET` env into workflow env | `docker-compose.yml:59-79` | CONFIGURED BUT UNVERIFIED |
| n8n workflow itself | Static export `docs/integrations/n8n_tradeloom_workflow.json` (Webhook→respond/ack shape). Not auto-imported by compose; no evidence it was ever imported into an instance | CONFIGURED BUT UNVERIFIED |
| Default posture | `N8N_WEBHOOK_URL=""` → logs `status="skipped"` ("not configured"), audit pipeline unaffected | `config.py:58`, `n8n_client.py:260-265` | IMPLEMENTED (safe-off) |
| Celery / Redis queue | 0 imports; `redis` keyword hits are the substring in "credit"/"discrepancy" | NOT FOUND |
| Background execution (default) | FastAPI `BackgroundTasks` → `run_audit_pipeline` in-process (`audits.py:345-385`) | IMPLEMENTED |
| Temporal durable workflow | 10-stage `DocumentProcessingWorkflow` (init→validate→extract→normalize→verify→AI→independent-verify→[approval pause]→report→notify→complete), 13 workflow activities + 3 auxiliary, signals/queries, retry policies, heartbeats; standalone worker registers 16 activities | `temporal/workflows.py`, `worker.py:33-50` | PARTIALLY IMPLEMENTED (below) |
| Temporal gating/fallback | `TEMPORAL_ENABLED=false` default; if enabled, `/run` tries Temporal then **silently falls back** to BackgroundTasks on any dispatch exception (`audits.py:370-385`) | IMPLEMENTED (fallback) |
| Temporal e2e verification | `tests/automation/test_temporal_workflow.py::test_temporal_workflow_e2e_with_test_environment` **FAILS**: test worker registers only 7 legacy activities; workflow calls `initialize_audit_activity`/`mark_workflow_failed_activity` → `NotFoundError: Activity … is not registered` (observed this audit). CI deliberately excludes this file (`.github/workflows/ci.yml:34` runs `test_temporal_p1a.py` only) | PARTIALLY IMPLEMENTED |
| Scheduled/cron jobs | No APScheduler/cron/`while True` schedulers in app code. Digest mode exists only as a preference flag (§10) | NOT FOUND |
| Zapier/Make/other automation | — | NOT FOUND |

---

## 10. Notification Infrastructure Inventory

Contrary to any "notifications don't exist" assumption: a **multi-channel notification subsystem is implemented** (SMTP email + n8n webhook), wired into the audit lifecycle, with preferences, history, and a frontend page. What does **not** exist: Telegram, Slack, Discord, in-app push (beyond polling the notifications page/API), digest scheduling, and password-reset delivery.

| Component | Evidence | Status |
|---|---|---|
| Event taxonomy | 11 canonical events (`document.uploaded`, `audit.started/completed/failed`, `finding.critical`, `approval.*`, `correction.approved`, `workflow.failed`, …) + 4 legacy aliases; Pydantic `DomainEvent` envelope v1.0 | `notifications/events.py:12-66` IMPLEMENTED |
| Email (SMTP) | `SMTPEmailProvider`: stdlib `smtplib`, TLS/SSL/auth, header sanitization, recipient validation; subject/text/HTML templates per event; **recipients restricted to active org members / org allowlist / owner-admin-commercial_manager fallback** | `email_provider.py:68-231` IMPLEMENTED |
| Email provider abstraction | `ses`/`resend`/`sendgrid` → `_UnconfiguredFutureAdapter` always returns `status="unavailable"` | PLACEHOLDER (by design, clearly labeled) |
| Webhook (n8n) | §9 | IMPLEMENTED |
| Preferences | Per-org + per-user override rows; event subscriptions, severity threshold, quiet hours (critical bypass), delivery mode (`immediate`/`digest`), webhook/email toggles, recipient allowlist | `events.py:153-190`, `models.py:398-411`, `PUT /notifications/preferences` IMPLEMENTED |
| Delivery history | `NotificationLog` (channel, event_id, status, attempts, response_code, payload, delivered/acknowledged timestamps); `GET /notifications`, `/audits/{id}/notifications`, `/notifications/status` | IMPLEMENTED |
| Retry | n8n: exp-backoff loop ( §9). Email: single attempt, failure logged | IMPLEMENTED (webhook) / PARTIALLY (email: no retry) |
| Test endpoints | `POST /notifications/test`, `POST /notifications/test-email` (rate-limited, admin-gated in router) | IMPLEMENTED |
| Frontend | `/notifications` page: status, preferences (org/user scope), history table, channel filter, test sends | IMPLEMENTED |
| In-app notifications (bell/push) | Nav link + page exist; no WebSocket/SSE push — data loads on page visit/poll | PARTIALLY IMPLEMENTED |
| Telegram / Slack / Discord | 0 hits in app+frontend code (keyword scan) | NOT FOUND |
| Digest delivery | Preference value + email template branch (`audit.digest`) + suppression logic for non-critical in digest mode; **no scheduler/flush job exists** | PLACEHOLDER |
| Password-reset email | Token created/hashed/expired correctly, but **never emailed**; in development the raw token is returned in the API response (`auth.py:165-166`) | PARTIALLY IMPLEMENTED ⚠ |

### Desired future workflows vs current support (§6 of brief)

| # | Workflow step | Supported today? |
|---|---|---|
| 1–2 | Upload → processing starts | **Yes** — upload classifies immediately; `/run` starts BackgroundTasks (or Temporal if enabled). `audit.started` is dispatched at pipeline start (`audit_service.py:221`). Note: `document.uploaded` is defined/exported but **never dispatched anywhere** (verified: no call site passes it; the upload path emits only a DB `log_event`) — wiring it is a one-line future change |
| 3 | "Audit in progress" notification | **Partially** — `EVENT_AUDIT_STARTED` → `dispatch_notification_event` honoring preferences; reaches email only if SMTP configured, webhook only if n8n URL set |
| 4–5 | Completion → email/Telegram | **Email: yes if SMTP configured. Telegram: no.** Completion triggers `trigger_appropriate_n8n_notifications` → completed/critical/review-required branches (`n8n_client.py:451-492`) |
| 6 | Dashboard report view | **Yes** — audit detail, findings, reports, evidence graph |
| 7 | Failure notification | **Yes (same channels)** — pipeline except-branch triggers failed notifications (`audit_service.py:297-300`) |
| 8 | Reviewer notification | **Partially** — `approval.requested` event + email template exist; MCP `request_human_approval` + Temporal pause create the record, but reviewer *routing* is recipients-by-role/allowlist, not assignee-based |

---

## 11. Document Processing Pipeline

Reconstructed actual flow (default BackgroundTasks path; Temporal activities mirror it):

```
Upload (validate_upload: ext+magic+size → SHA dedup → save_document)
  → inspect_pdf (encrypted? pages? scanned?) → extract_pages
      ├─ PDF: PDFReader.read_document per page:
      │     native text ≥40 chars → blocks+words+find_tables()      [pdf_reader.py:83-141]
      │     native text <40 chars → render 200 DPI → RapidOCR → OCR text/boxes/method
      │     OCR exception → extraction_method="ocr_error_fallback", native (empty) text kept
      └─ Image: RapidOCR directly (single "page")                    [extraction.py:121-148]
  → classify_document (content signals → filename tokens; ≥0.75 confirmed)
  → [audit run] heuristic_extract → DocumentExtractionDispatcher (7 typed extractors
      or generic date-only fallback) → validate_field_evidence per field
  → llm_extract (only if AI configured) → schema validate → ground in pages (discard ungrounded)
  → merge_extractions (deterministic authoritative; agreement→0.98 conf; disagreement→needs_review)
  → save_extracted_fields (raw+normalized+confidence+page+bbox+evidence+validation_status)
  → upsert_lc_record (denormalized LC projection)
  → run_comparisons (22 CHECKS + synthetic findings) → Findings/ComparisonResults/RuleEvaluations
  → audit.status = review_required | completed ; lifecycle notifications fired
```

| Component | Detail | Status |
|---|---|---|
| PyMuPDF native extraction | `get_text("text"/"blocks"/"words")` + `find_tables()` with headers/rows; per-page `PageData` | IMPLEMENTED |
| Scanned detection | `<40` stripped chars/page ⇒ scanned (`pdf_reader.py:57,85`); whole-doc `is_scanned` in `inspect_file` | IMPLEMENTED (heuristic threshold) |
| OCR | RapidOCR-ONNX (`RapidOCREngine`, singleton cache); **conditionally executed only for scanned pages / image uploads — never on native-text pages** | IMPLEMENTED |
| Image preprocessing | OpenCV deskew/CLAHE/grayscale via `preprocess_for_ocr` before OCR (`ocr_engine.py:80-81`) | IMPLEMENTED |
| PaddleOCR / EasyOCR / Tesseract | — | NOT FOUND |
| Table extraction | PyMuPDF `find_tables()` only; no camelot/tabula; tables feed typed extractors opportunistically | IMPLEMENTED (basic) |
| Layout detection / page segmentation | Blocks/words carry bboxes; no dedicated layout model (no docling/layoutparser) | PARTIALLY IMPLEMENTED |
| Classification | Deterministic signal cascade (§4A) | IMPLEMENTED |
| Field normalization | Per-field dispatch (`extraction.py:_normalize_for_field`): dates (`parse_date_value`), currency, names, ports, goods, LC refs, amounts (`Decimal` via `parse_amount`) | IMPLEMENTED |
| Validation | `validate_field_evidence` (grounding/status), ISO-date checks, arithmetic rule FIN-002 | IMPLEMENTED |
| Error recovery | PDFReader failure → raw PyMuPDF fallback → `[]`; OCR failure → `ocr_error_fallback`; audit failure → status `failed` + failed `ExtractionRun`/`WorkflowExecution` rows + failure notification; startup `recover_interrupted_audits` resets stuck audits to `review_required` | IMPLEMENTED |
| Typed extractors ×7 | LC (MT700 tags), Invoice, Packing List, B/L, COO, Insurance, Inspection under `document_ai/extractors/` with Pydantic schemas under `document_ai/schemas/` | IMPLEMENTED |
| Unclassified fallback | Regex-only generic date field (`dispatcher.py:36-50`) | PARTIALLY IMPLEMENTED |

Data flow to compliance: `ExtractedField` rows → `ComparisonContext` (per-doc field metas with evidence refs) → check functions → `CheckOutcome` → `ComparisonResult` + `RuleEvaluation` + `Finding` (with `evidence[]`, expected/actual/difference, rule_reference, suggested_action). **No LLM participates in this flow.**

---

## 12. Compliance Engine Inventory

### The "22 rules" — verified, with exact IDs

`backend/app/services/comparison.py:325-392` `CHECKS` contains **exactly 22 entries**, all executed by `run_comparisons` and mirrored into `RulesRegistry` via `verification/engine.py:_ensure_checks_registered`. Each has a `check_fn`, category, governing provision, and default severity.

| ID | Title (purpose) | Inputs | Logic summary | Output | Sev |
|---|---|---|---|---|---|
| CUR-001 | Invoice currency = LC currency | inv.currency, lc.currency | `normalize_currency` equality | pass/discrepancy/insufficient | high |
| AMT-001 | Invoice total ≤ LC amount + tolerance | inv.total_amount, lc.amount, lc.tolerance | `Decimal` limit = amt·(1+tol); tol parsed from `5/5`/`±5%` | pass/discrepancy | high |
| QTY-001 | Invoice qty vs LC qty (tolerance) | inv.quantity, lc.quantity | discrete-vs-bulk tolerance handling (`financial_rules.py`) | pass/discrepancy | high |
| QTY-002 | Invoice qty = packing-list qty | inv.quantity, pl.total_quantity | correspondence | pass/discrepancy | high |
| GDS-001 | Invoice goods desc ↔ LC description | inv.goods_description, lc.goods_description | RapidFuzz ratio ≥0.70 pass / ≥0.45 review / else discrepancy (Art. 18(c)) | pass/review/discrepancy | high |
| GDS-002 | Invoice goods ↔ packing list | inv/pl goods_description | general-terms allowance (Art. 14(e)) + conflict-keyword pairs | pass/discrepancy | medium |
| PRT-001 | Invoice exporter = LC beneficiary | inv.exporter, lc.beneficiary | `_party_check` name similarity ≥0.85/≥0.60 bands | pass/review/discrepancy | high |
| PRT-002 | Packing-list exporter = beneficiary | pl.exporter, lc.beneficiary | same | same | high |
| PRT-003 | Invoice buyer = LC applicant | inv.buyer, lc.applicant | same | same | high |
| REF-001 | Invoice cites LC number | inv.lc_reference, lc.lc_number | normalized equality | pass/discrepancy | high |
| REF-002 | Packing list cites LC number | pl.lc_reference, lc.lc_number | same | same | medium |
| WGT-001 | Gross ≥ net weight | pl.gross_weight, pl.net_weight | arithmetic | pass/discrepancy | medium |
| FIN-002 | qty × unit price = total | inv qty/unit_price/total | `Decimal` arithmetic consistency | pass/discrepancy | medium |
| DAT-001 | Invoice date within LC validity | inv.invoice_date, lc.issue/expiry | ≤expiry; pre-issue allowed Art. 14(i) note | pass/discrepancy | medium |
| DAT-002 | LC expiry ≥ latest shipment | lc.expiry, lc.latest_shipment | date order | pass/review | high |
| SHP-001 | B/L ports = LC ports | bl.port_of_loading/discharge, lc ports | normalized port match | pass/discrepancy | high |
| SHP-002 | Shipped-on-board ≤ LC latest shipment | bl.shipped_on_board_date, lc.latest_shipment | date order (Art. 20(a)(ii)) | pass/discrepancy | critical |
| SHP-003 | B/L clean on board | bl.clean_on_board_status | claused-notation detection (Art. 27) | pass/discrepancy | critical |
| INS-001 | Insurance ≥110% CIF/CIP in credit ccy | ins.insured_amount, inv total, currencies | `Decimal` 1.10× (Art. 28(f)(ii)) | pass/discrepancy | critical |
| INS-002 | Insurance effective ≤ shipment date | ins.effective_date, bl shipped date | date order (Art. 28(e)) | pass/discrepancy | critical |
| COO-001 | COO country/parties correspond | coo fields vs presentation | `document_rules.check_coo_parties_and_country` | pass/discrepancy | high |
| ISP-001 | Inspection certifies conformity, no adverse notation | inspection.conformity_statement | `document_rules.check_inspection_conformity` | pass/discrepancy | critical |

Plus two non-`CHECKS` synthetic generators in `run_comparisons`: missing-required-fields (LC: 6 fields; Invoice: 5; Packing List: 1 → low-severity `insufficient_evidence` findings) and missing-required-documents vs LC text (6 keyword types → medium findings). Rule *versioning*: `RulesetVersion` table + settings `RULESET_NAME/VERSION` exist, but evaluations don't stamp a ruleset-version FK per row (name/version live in settings/report payloads) — **PARTIALLY IMPLEMENTED**. Outcome taxonomy: `pass | potential_discrepancy | review_required | not_applicable | insufficient_evidence` (`verification/context.py`). Evidence refs: every outcome carries `EvidenceRef[]` (document/field/page/bbox) persisted onto findings/comparisons.

**Decision authority:** deterministic Python only. The LLM investigation and critic may explain/contest-with-flags but cannot change severity/status/verdict (`agent.py` law #1; `runner.py` never writes `Finding`).

**Test coverage:** `tests/unit/test_comparison_and_rules_consistency.py`, `test_verification.py`, `tests/adversarial/test_adversarial_rules.py` — passed this audit.

**Known gaps vs UCP 600 full examination (honest list):** no 21-day presentation-period check (Art. 14(c)/20), no carrier/signing-capacity verification, no "documents not called for disregarded" logic, no tolerance-wording nuance beyond first-number parse, no partial-shipment/drawing rules, no insurance-risk/endorsement checks beyond amount+date, no draft/BOP-specific types. The API itself discloses this: `GET /org/rules` returns `"This is the MVP rule subset. It has NOT been validated by qualified trade finance professionals…"` (`org.py`).

**Docs drift:** `README.md` rule table uses different IDs (e.g. `PTY-*`, `AMT-002/003`, `SHP-004`, `FIN-001`) than the code's 22. Trust `comparison.py:325-392`.

---

## 13. API Inventory

109 router endpoints + `GET /api/v1/health`, `GET /api/v1/ruleset` (`main.py:120-131`) + MCP mounts `/mcp`, `/mcp-sse`. **Auth pattern:** every `/api/v1/*` route requires `Authorization: Bearer <access JWT>` (`deps.get_current_user`) except `POST /auth/register|login|refresh|forgot-password|reset-password`, `GET /health`, and docs-public reads (`get_optional_user`). Per-route minimum roles use `verify_*_access(min_role=…)` / `require_roles`. Bodies are Pydantic models in-router; errors are `HTTPException(detail)` + global 500 handler (`main.py:155-161`); correlation IDs via middleware.

| Router (prefix) | Endpoints (method path — min role where distinctive) |
|---|---|
| `auth.py` (`/api/v1/auth`) | POST register, login, refresh, logout, forgot-password (rate-limited 5/300s), reset-password; GET me |
| `audits.py` (`/api/v1`) | POST/GET `/audits`, GET/PATCH/DELETE `/audits/{id}` (delete also `rmtree`s storage, `audits.py:303-342`), POST `/audits/{id}/run` (auditor+; Temporal-or-background), GET `/audits/{id}/status`, `/results`, POST `/audits/{id}/investigate-discrepancies`, GET `/audits/{id}/comparison-matrix`, `/audits/{id}/findings/export` (CSV stream) |
| `documents.py` (`/api/v1`) | POST/GET `/audits/{id}/documents`, GET `/documents/{id}`, `/download`, POST+GET `/documents/{id}/versions`, GET `/documents/{id}/compare/{other_id}`, PATCH `/documents/{id}/classification`, POST `/documents/{id}/reprocess`, GET `/documents/{id}/extraction`, PATCH `/documents/{id}/extraction/fields`, POST `/documents/{id}/verify`, GET `/documents` |
| `findings.py` (`/api/v1`) | GET `/audits/{id}/findings`, GET `/findings/{id}`, PATCH `/findings/{id}/status`, POST `/findings/{id}/comments`, POST+GET `/findings/{id}/corrections`, POST `/corrections/{id}/approve`, `/apply`, POST `/findings/{id}/investigate`, GET `/findings/{id}/investigation(s)`, POST `/findings/{id}/verify-independent`, GET `/findings/{id}/verifier-executions` |
| `reports.py` (`/api/v1`) | POST/GET `/audits/{id}/reports`, GET `/reports`, GET `/reports/{id}/download` (PDF/JSON) |
| `notifications.py` (`/api/v1`) | GET `/notifications/status`, GET/PUT `/notifications/preferences`, GET `/audits/{id}/notifications`, GET `/notifications`, POST `/notifications/test`, `/notifications/test-email`, POST `/webhooks/n8n/ack` (HMAC-verified, no JWT) |
| `dashboard.py` (`/api/v1`) | GET `/dashboard` (X-Organization-Id scoped) |
| `org.py` (`/api/v1`) | GET/PATCH `/org`, GET `/team`, POST `/team/invite`, PATCH/DELETE `/team/{member_id}`, GET `/org/rules`, PATCH `/me/profile`, POST `/me/password` |
| `ai_settings.py` (`/api/v1`) | GET/PUT `/org/ai-settings`, POST `/org/ai-settings/test` (rate-limited 5/60), GET `/org/ai-settings/usage` |
| `rag.py` (`/api/v1/compliance/rag`) | POST `/search`, `/explain-discrepancy`, `/ingest`, `/verify-citation`; GET `/sources`, `/corpus-stats` |
| `docs.py` (`/api/v1/docs`) | GET `/status`, `/content`, `/live-stats`, GET/PUT `/config`, GET `/export/markdown` (public-read with admin preview gate) |
| `eval_lab.py` (`/api/v1/eval-lab`) | GET/POST `/datasets`, POST `/datasets/seed`, GET/POST `/runs`, GET/POST `/feedback`, POST `/feedback/{id}/validate`, GET `/sft-datasets`, POST `/sft-datasets/curate` |
| `evidence_graph.py` (`/api/v1`) | GET `/audits/{id}/evidence-graph`, POST `…/evidence-graph/rebuild`, GET `/findings/{id}/evidence-graph` |
| `mcp_integrations.py` (`/api/v1`) | GET `/approvals`, POST `/approvals/{id}/decision`, GET/POST `/mcp/servers`, PATCH/DELETE `/mcp/servers/{id}`, POST `/mcp/servers/{id}/discover`, GET `/mcp/audit-logs` |
| `replay.py` (`/api/v1`) | POST `/audits/{id}/replay`, GET `/audits/{id}/replays` |
| `workflows.py` (`/api/v1`) | GET `/workflows`, GET `/audits/{id}/workflow`, `…/workflow/history`, POST `…/workflow/cancel` |
| MCP (mounted) | `/mcp` Streamable HTTP, `/mcp-sse` SSE (`transport.py:57-67`) |

**Frontend wiring gaps (backend implemented, no dedicated UI):** MCP servers/approvals admin REST (§7), `/workflows*` observability (audit page polls `/status`; no workflows page), `/compliance/rag/*` direct UI (used indirectly via investigation), `/audits/{id}/replay` (component `AuditReplayAndVersions.tsx` exists — check before deleting assumptions), document preview (§4A). **Disconnected/dead:** none of the 109 routes are unmounted — `main.py:134-152` includes all 16 routers. `logout` is a deliberate stateless no-op.

---

## 14. Database Inventory

SQLAlchemy declarative models in `backend/app/models.py` — **38 tables**. No `relationship()` mappings anywhere; associations are FK columns + hand-written joins (works, but N+1-prone and refactor-fragile). Default SQLite file; Postgres 16 via compose. IDs are UUID strings (except tenant-corpus chunks). JSON columns carry evidence/payloads/logs (SQLite+Postgres portable).

| Table | Tenant/audit scoping | Notes |
|---|---|---|
| `organizations`, `users` | root / global | `users` has no org FK (membership join) |
| `organization_members` | org+user FKs, role | RBAC source of truth |
| `ai_configurations` | org unique | legacy single-provider + `local_only_policy`, `allowed_providers`, `task_routing` |
| `ai_provider_configs` | org FK | per-provider encrypted key/model/priority/enabled |
| `llm_usage_logs` | org FK, audit FK nullable | gateway tokens/cost/latency/validation |
| `audits` | org FK, owner FK | status lifecycle, reference, LC headline fields |
| `letters_of_credit` | audit unique FK | denormalized LC projection (`upsert_lc_record`) |
| `documents` | audit FK, parent_document_id self-FK, uploaded_by | versioning, sha256, classification, stored_path |
| `extraction_runs` | audit FK | run log/status |
| `extracted_fields` | document FK, extraction_run FK | provenance: raw/normalized/confidence/page/bbox/method/validation/disagreement |
| `ruleset_versions`, `rule_evaluations` | audit FK (evaluations) | ruleset table exists; per-run version stamping partial (§12) |
| `comparison_results` | audit FK | per-check expected/actual/evidence |
| `findings`, `finding_comments` | audit FK / finding FK | comments support `comment_type`, corrections target fields |
| `correction_drafts` | finding+audit FKs, creator/approver | draft→approved→applied |
| `audit_events` | org FK, audit nullable | append-only trail |
| `generated_reports` | audit FK, creator | PDF/JSON versions |
| `notification_logs`, `notification_preferences` | org FK (pref: user nullable = org default) | channels/status/attempts/acks; quiet hours/subscriptions |
| `workflow_executions` | org+audit FKs | Temporal + background mirror (`orchestrator` column) |
| `finding_investigations` | finding+audit+org FKs | agent results; confidence nullable (migration `b2d7f1a43c90`) |
| `verifier_executions` | org+audit+finding FKs | pipeline layer audit trail |
| `docs_configurations` | singleton-ish | public-docs gating |
| `password_reset_tokens` | user FK | hashed tokens, used_at/expiry |
| `approval_records` | org+audit (+finding/correction nullable) | MCP/human approvals |
| `mcp_operations`, `mcp_tool_audit_logs` | org/audit/actor FKs | idempotency + tool audit |
| `external_mcp_servers` | org FK | client registry (§7) |
| `evidence_graph_edges` | org+audit FKs | persisted graph edges (nodes derived) |
| `regulatory_chunks` | org nullable (NULL=public baseline) | tenant RAG chunks + `embedding_json` (unused by retrieval, §5.1) |
| `audit_replay_runs` | org+audit FKs | replay snapshots |
| `eval_datasets`, `eval_cases`, `eval_runs`, `reviewer_feedback`, `sft_curated_datasets` | org FKs | Eval Lab |

**Migrations:** 10 files (`874d1b64ae40` baseline … `c9f6a3b31d07` P2). SQLite→head and fresh-DB paths exercised by CI (`alembic upgrade head`) and by `test_alembic_migration_preserves_existing_records` (migration itself succeeded in this audit's run; the test failed only on Windows temp-file cleanup, §16). **Unused/dead schema:** none obviously orphaned — every table has a writer; `ruleset_versions` is the weakest (written rarely, read for metadata only). No full-text-search or vector indexes exist (no FTS5/pgvector DDL anywhere).

---

## 15. Security Audit

| Control | Finding | Status |
|---|---|---|
| Password hashing | PBKDF2-HMAC-SHA256, 200k iterations, per-password salt, constant-time verify (`security.py:15-29`) | IMPLEMENTED |
| JWT | HS256 access/refresh separation by `type` claim; no `kid`/rotation; stateless (logout cannot revoke); 120-min access lifetime | IMPLEMENTED (no revocation list) |
| ⚠ Password-reset token exposure | `auth.py:165-166`: raw reset token included in JSON response when `ENVIRONMENT == "development"` — **the default value**. Any default deployment without env hardening leaks account-takeover tokens to whoever calls forgot-password. Tokens are hashed at rest + 30-min expiry + rate-limit, which limits but does not remove the issue | PARTIALLY IMPLEMENTED — **P0 fix** |
| Prod secret enforcement | `validate_production_security()` (`config.py:85-99`): refuses default/short `SECRET_KEY` in production/staging; prod compose uses `:?` guards for SECRET_KEY/DATABASE_URL/CORS/MCP hosts | IMPLEMENTED |
| Default dev secrets | `SECRET_KEY`, DB password, n8n secret have committed dev defaults (`config.py:8-9`, `docker-compose.yml:22,68,102`) — safe only because prod path refuses them | CONFIGURED (dev) |
| RBAC + tenant isolation | Ranked roles, `verify_*_access` with 404-masking, tested (`tests/security`, adversarial) | IMPLEMENTED |
| AI-key encryption | Fernet keyed by SHA-256(`SECRET_KEY`); responses expose only 4-char hint; decrypt failure → treated missing | IMPLEMENTED (key-rotation = re-encrypt-all; SECRET_KEY change orphans stored keys) |
| SQL injection | ORM bound-parameter queries throughout app code. Sole `text()` use is a hardcoded runtime ALTER-TABLE patcher (`database.py:87-100` builds `ALTER TABLE {table} ADD COLUMN …` from an in-code dict — not user-controlled, but string-built DDL outside Alembic) | IMPLEMENTED (with schema-path caveat) |
| XSS | React escaping default; report builder escapes untrusted text + latin-1 downgrade (`reports.py:58-77`); emails `html.escape` dynamic parts | IMPLEMENTED |
| CSRF | Bearer-token API (no cookies) → CSRF surface minimal; tokens in `localStorage` (XSS-adjacent tradeoff, standard for this arch) | IMPLEMENTED (by design) |
| CORS | Explicit origin list, credentials on, methods/headers `*`; prod requires env allowlist | IMPLEMENTED |
| File-upload security | Magic-byte sniffing (not extension-trusting alone), size cap, safe filenames, path traversal guard `resolve_owned_path`, org/audit-partitioned storage, encrypted-PDF rejection | IMPLEMENTED |
| Rate limiting | In-memory sliding window (`deps.py:185-196`) on login/forgot-password/AI-test/MCP-policy. **Per-process only** — multi-worker deployments multiply limits; buckets never cleaned (bounded by key cardinality in practice) | PARTIALLY IMPLEMENTED |
| Audit logging | `AuditEvent`, `MCPToolAuditLog`, `LLMUsageLog`, `NotificationLog`, `VerifierExecution` — unusually complete | IMPLEMENTED |
| Secrets in responses/logs | Key hints only; gateway/notifications redact (`redact_secrets`, safe-metadata builders strip credential keys) | IMPLEMENTED |
| Prompt injection | Extraction: untrusted doc text delimited `<<<>>>` with grounding discard; agent: must-tool-query + validator re-grounds citations/evidence; no tool can write. Residual: LLM *explanations* can still be manipulated in prose | PARTIALLY IMPLEMENTED (strong for structured data) |
| LLM tool permissions | Agent tools read-only + tenant-scoped; MCP action tools role-gated + approval-gated (`trigger_approved_notification` requires approval record) | IMPLEMENTED |
| MCP transport security | DNS-rebinding protection dev-off/wildcard, prod-on (§7); tool-arg `auth_token` alternative to header (tokens in tool-call logs risk — audit log redacts? `log_mcp_tool_call` logs user/org/target, not token) | PARTIALLY IMPLEMENTED |
| Webhook security | HMAC-SHA256 + timestamp anti-replay + ack replay detection; default secret is a committed dev value (prod guard exists) | IMPLEMENTED |
| Demo seeding | Lifespan auto-seeds a demo user/org on empty DBs (`main.py:60-75`) — convenient, dangerous if it ever runs against a fresh prod DB | IMPLEMENTED (risk) |
| TLS termination | None in-repo (assumes reverse proxy); backend binds `0.0.0.0:8000` in Docker, frontend `0.0.0.0:3000`, Postgres/Mailpit/n8n/Temporal bound to `127.0.0.1` in dev compose — prod override removes internal ports | PARTIALLY IMPLEMENTED (deployment-dependent) |
| Health checks | `/api/v1/health` + Docker/compose healthchecks everywhere | IMPLEMENTED |

Not found: WAF, secrets manager integration (env/Fernet only), token revocation/blocklist, login lockout beyond rate-limit, audit-log immutability/tamper-evidence, data-retention/erasure jobs, encryption-at-rest for documents (filesystem plaintext), malware scanning of uploads, SSRF allowlist for user-supplied `base_url`/webhook URLs beyond MCP-client policy (org admins can set arbitrary LLM `base_url` — by design for local models, governance note).

---

## 16. Testing & Quality Audit

**This audit's run** (non-destructive; DB+storage redirected to temp, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`):

```
python -m pytest tests -p no:cacheprovider -q
→ 197 passed, 2 failed, 5 warnings in 70.9s
```

| Failure | Root cause (observed) | Severity |
|---|---|---|
| `test_temporal_workflow_e2e_with_test_environment` | Test worker registers 7 legacy activities; current workflow calls `initialize_audit_activity`, `mark_workflow_failed_activity`, etc. → `NotFoundError: Activity function … is not registered on this worker` → `WorkflowFailureError`. Test is stale vs the 10-stage rewrite. Production worker (`worker.py:ALL_TEMPORAL_ACTIVITIES`) registers all 16, so prod path is plausible but **the e2e Temporal path has no passing test** | Medium — Temporal = PARTIALLY IMPLEMENTED |
| `test_alembic_migration_preserves_existing_records` | Migrations ran cleanly to head (logs show all 10 upgrades); failure is `PermissionError [WinError 32]` unlinking the temp SQLite file during cleanup on Windows (file still open) | Low — test-hygiene/platform |

Additional verified subset: `test_normalization + test_comparison_and_rules_consistency + test_rag` = 17 passed.

| Aspect | Finding |
|---|---|
| Suite shape | 33 files under `backend/tests/**` (~144 `def test_` by static count; 199 collected incl. parametrized) + 2 root script-style audits (`backend/test_full_system_audit.py`, `test_extended_audit.py`, not in `testpaths`) + 1 frontend test file (`frontend/tests/api.test.ts`, `node --test`) |
| Coverage areas | unit (extraction/normalization/evidence/confidence/matrix/recovery/verifier), adversarial (extraction/pipeline/rules/security), security/RBAC, MCP (5 files), automation (n8n/notifications/temporal×2), AI (gateway+verification, pydantic-ai with `TestModel`), OCR, RAG, docs, P0-foundation, evidence-graph, phase7, multi-LLM |
| Fixtures | In-memory SQLite + `StaticPool`, two-org seeded fixtures, `TestClient` with dependency-overridden DB (`tests/conftest.py`) — fast, hermetic, no external calls |
| CI | `.github/workflows/ci.yml`: ruff, bandit, alembic-head check, curated pytest subset (**excludes the failing temporal e2e and alembic-preservation test by filename list**), frontend typecheck+`node --test`+build. CI does not run the full suite |
| Frontend tests | Single file `api.test.ts` — thin; no component/E2E tests found | PARTIALLY IMPLEMENTED |
| Lint config | Ruff (E,F,W,C90,I; max-complexity 45 — lenient), Bandit (skips B101 asserts) in `backend/pyproject.toml` | IMPLEMENTED |
| Warnings observed | `fitz` deprecation (use `pymupdf`), Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation | Low (future breakage) |

---

## 17. Deployment & DevOps Audit

| Aspect | Finding | Status |
|---|---|---|
| Dev compose | Default profile: postgres+backend+frontend. `automation` profile adds temporal+n8n+temporal-worker+mailpit. Healthchecks on all; internal network; Postgres/Mailpit/n8n/Temporal localhost-bound | IMPLEMENTED |
| Prod compose override | Removes exposed internal ports, forces env secrets (`:?`), `ENVIRONMENT=production`, MCP DNS-rebinding on + required allowlists, Mailpit profile disabled | IMPLEMENTED |
| Backend image | `python:3.12-slim`, venv, non-root user, `alembic upgrade head && uvicorn` CMD, HEALTHCHECK | IMPLEMENTED |
| Frontend image | Multi-stage `node:20-alpine`, non-root, `next start`, build-arg API URL | IMPLEMENTED |
| CI/CD | GitHub Actions quality+tests (§16); **no deploy job** (no CD to any host) | PARTIALLY IMPLEMENTED |
| Native (non-Docker) run | `TradeLoom.bat` / `TradeLoom-Native.bat` + desktop shells spawn backend/frontend subprocesses on Windows | CONFIGURED BUT UNVERIFIED |
| Env config | Root `.env.example` (29 keys incl. LLM/MCP/email/temporal), `backend/.env.example` fully commented (2179 B, 0 active keys) | IMPLEMENTED |
| Migrations in deploy | Container CMD upgrades to head (also lifespan `init_db()` create-all for non-Docker runs — two schema paths, drift risk) | PARTIALLY IMPLEMENTED |
| Observability | Structured-ish logging + correlation IDs + DB audit tables; **no metrics/tracing/APM** (no prometheus/otel/sentry deps), no log aggregation config | PARTIALLY IMPLEMENTED |
| Backups/HA/scaling | None in-repo (single backend container, local volume storage, in-memory rate limits/circuit breakers, BackgroundTasks in-process) | NOT FOUND |

---

## 18. Current Architecture Diagrams

Only verified components are drawn. Dashed = opt-in/configured-but-unverified-at-runtime.

### 18.1 Overall system

```mermaid
flowchart LR
    subgraph ClientTier["Clients"]
        FE["Next.js 14 frontend<br/>frontend/src"]
        DX["Windows desktop shells<br/>desktop/"]
        MCPCLI["External MCP clients<br/>(unconfigured in-repo)"]
    end
    subgraph AppTier["Backend (FastAPI :8000)"]
        API["16 REST routers<br/>/api/v1/*"]
        PIPE["Audit pipeline<br/>audit_service.py"]
        DET["Deterministic engine<br/>comparison.py (22 CHECKS)"]
        AI["LLM extraction refinement<br/>extraction.llm_extract"]
        AG["Investigation agent<br/>pydantic-ai (1 agent, 4 tools)"]
        RAG["RAG service<br/>TF-IDF + RapidFuzz"]
        NOTIF["Notifications<br/>SMTP + n8n client"]
        MCPS["MCP server<br/>23 tools · 8 resources"]
        MCPCL["MCP client<br/>external servers"]
    end
    subgraph Infra["Infra (compose)"]
        PG[("PostgreSQL 16<br/>or SQLite")]
        FS[("Local filesystem<br/>storage/<br/>reports/")]
        TEMP["Temporal server<br/>automation profile"]
        N8N["n8n<br/>automation profile"]
        MAIL["Mailpit<br/>email-sink profile"]
    end
    subgraph Ext["External (operator-configured)"]
        LLMS["OpenAI · Gemini · Anthropic<br/>DeepSeek · local Ollama/Llama"]
        SMTP["Operator SMTP server"]
    end
    FE --> API
    DX --> FE
    DX --> API
    MCPCLI --> MCPS
    API --> PIPE --> DET
    PIPE --> AI --> LLMS
    API --> AG --> RAG
    AG -. "agent model calls" .-> LLMS
    PIPE -. "TEMPORAL_ENABLED" .-> TEMP
    NOTIF -. "webhook" .-> N8N
    NOTIF -. "SMTP" .-> SMTP
    NOTIF -. "profile only" .-> MAIL
    API --> PG
    PIPE --> FS
    MCPS --> DET
    MCPS --> AG
    MCPS --> NOTIF
    MCPCL -. "discover/invoke" .-> MCPS
```

### 18.2 Frontend → backend request flow

```mermaid
sequenceDiagram
    participant U as User browser
    participant FE as Next.js page
    participant API as lib/api.ts request()
    participant BE as FastAPI
    participant DB as DB
    U->>FE: navigate / interact
    FE->>API: api.get/post/patch/put/upload(path)
    API->>API: attach Bearer from localStorage
    API->>BE: fetch NEXT_PUBLIC_API_URL + path
    BE->>BE: CorrelationIdMiddleware · CORS
    BE->>BE: get_current_user (JWT) · verify_*_access (tenant+role)
    BE->>DB: SQLAlchemy query
    DB-->>BE: rows
    BE-->>API: JSON (401 → FE clears session → /login)
    API-->>FE: typed JSON / thrown Error(detail)
    FE->>U: render (poll /audits/{id}/status while auditing)
```

### 18.3 Document processing pipeline

```mermaid
flowchart TD
    UP["Upload files<br/>validate_upload · sha256 dedup"] --> CLS["classify_document<br/>content signals → filename"]
    CLS --> RUN["POST /run<br/>BackgroundTasks | Temporal"]
    RUN --> EP["extract_pages<br/>PDFReader / image OCR"]
    EP --> HE["heuristic_extract<br/>7 typed extractors"]
    HE --> LE{"AI configured?"}
    LE -- yes --> LLM["llm_extract<br/>gateway → schema → evidence-ground"]
    LE -- no --> MG["merge = heuristic only"]
    LLM --> MG["merge_extractions<br/>deterministic authoritative"]
    MG --> SAVE["save_extracted_fields<br/>provenance rows"]
    SAVE --> CMP["run_comparisons<br/>22 CHECKS (Decimal/fuzzy/dates)"]
    CMP --> FIND["Findings + ComparisonResults<br/>+ RuleEvaluations"]
    FIND --> ST["audit.status<br/>review_required | completed"]
    ST --> NT["notifications<br/>email / n8n (if configured)"]
```

### 18.4 OCR & extraction pipeline

```mermaid
flowchart TD
    F["PDF / PNG / JPG file"] --> IR{"inspect_pdf<br/>encrypted? · pages · chars"}
    IR -- encrypted/0 pages --> ERR["reject"]
    IR --> PG{"per page:<br/>native chars ≥ 40?"}
    PG -- yes --> NAT["PyMuPDF blocks+words<br/>+ find_tables()"]
    PG -- no --> RND["render 200 DPI<br/>OpenCV preprocess"]
    RND --> OCR["RapidOCR-ONNX<br/>boxes + confidences"]
    OCR --> OT["page text = OCR joins<br/>method=rapidocr_onnx"]
    NAT --> TX["PageText[]"]
    OT --> TX
    TX --> DSP["DocumentExtractionDispatcher"]
    DSP --> EV["validate_field_evidence<br/>grounding per field"]
```

### 18.5 Compliance engine

```mermaid
flowchart LR
    EF["ExtractedField rows"] --> CTX["ComparisonContext<br/>docs · FieldMeta · EvidenceRef"]
    CTX --> CHK["22 CHECKS<br/>financial · shipment · insurance<br/>document · party · goods · date"]
    CHK --> OUT{"CheckOutcome<br/>pass / discrepancy / review<br/>/ N-A / insufficient"}
    OUT --> CR["ComparisonResult + RuleEvaluation"]
    OUT -->|discrepancy/review/insufficient| FND["Finding<br/>expected/actual/diff/rule/evidence/action"]
    CTX --> SYN["synthetic generators<br/>missing fields · missing documents"]
    SYN --> FND
    FND --> INV["Optional: pydantic-ai investigation<br/>explain-only · validator-checked"]
    FND --> VER["Optional: independent verification<br/>evidence→regulatory→critic→aggregate"]
```

### 18.6 LLM integration

```mermaid
flowchart TD
    CFG["resolve_ai_config<br/>org DB (Fernet) → env → offline"] --> GW["ModelGateway"]
    GW --> RT["ModelRouter<br/>task routing · allowed providers<br/>local-only · circuit breaker"]
    RT --> AD["Adapters (httpx)<br/>OpenAI · Gemini · Anthropic<br/>DeepSeek · Ollama/Llama"]
    AD -->|failure| RT2["next candidate<br/>fallback_used"]
    RT2 --> AD
    AD --> VAL["Pydantic structured validation<br/>+ evidence grounding (extraction)"]
    AE["Agent path: model_factory<br/>pydantic-ai models"] -. "bypasses gateway" .-> AD2["same 5 providers<br/>via pydantic-ai"]
    VAL --> LOG["LLMUsageLog<br/>tokens · est. cost · latency<br/>⚠ extraction passes org='' → no-op"]
```

### 18.7 Agent / MCP architecture

```mermaid
flowchart LR
    subgraph MCPServer["TradeLoom MCP server (in-app)"]
        T23["23 tools<br/>read · action · workflow"]
        R8["8 resources<br/>UCP/ISBP · schemas · rules"]
        POL["policy.py<br/>roles · rate limits<br/>idempotency · approvals"]
        AUTH["auth.py JWT + tenant"]
        T23 --> POL --> AUTH
    end
    subgraph Agent["Investigation agent (pydantic-ai)"]
        A1["1 Agent · 4 read-only tools<br/>finding context · cross-doc evidence<br/>RAG lookup · doc list"]
        V1["validator.py<br/>re-ground output"]
        A1 --> V1
    end
    EXT["External MCP servers<br/>(registry rows, none configured)"] -. "discover / allowlisted invoke" .-> MCPC["mcp_client<br/>streamable-http + SSE · stdio refused"]
    MCPSRV["MCP clients"] -->|/mcp · /mcp-sse · stdio| MCPServer
    T23 --> A1
    T23 --> NOTIF["trigger_approved_notification<br/>(approval-gated)"]
```

### 18.8 Automation & notification architecture

```mermaid
sequenceDiagram
    participant PIPE as audit pipeline
    participant EV as events.py
    participant PREF as NotificationPreference
    participant EM as SMTP provider
    participant N8N as n8n webhook
    participant LOG as NotificationLog
    PIPE->>EV: dispatch_notification_event(audit.started/completed/failed…)
    EV->>PREF: subscriptions · severity · quiet hours
    PREF-->>EV: send_email? send_webhook?
    EV->>EM: render + send (org-member recipients only)
    EM-->>LOG: status delivered/skipped/failed
    EV->>N8N: POST DomainEvent + HMAC sig (retries ×3 exp)
    N8N-->>LOG: response_code · status
    N8N->>PIPE: POST /webhooks/n8n/ack (HMAC verified)
    PIPE->>LOG: acknowledged_at (replay-flagged)
```

### 18.9 Database architecture

```mermaid
erDiagram
    organizations ||--o{ organization_members : has
    organizations ||--o{ audits : owns
    organizations ||--o{ ai_configurations : configures
    organizations ||--o{ notification_logs : receives
    organizations ||--o{ workflow_executions : runs
    users ||--o{ organization_members : joins
    users ||--o{ documents : uploads
    audits ||--o{ documents : contains
    audits ||--o{ letters_of_credit : projects
    audits ||--o{ findings : raises
    audits ||--o{ comparison_results : produces
    audits ||--o{ rule_evaluations : records
    audits ||--o{ extraction_runs : executes
    audits ||--o{ generated_reports : emits
    audits ||--o{ audit_events : logs
    audits ||--o{ workflow_executions : orchestrates
    audits ||--o{ approval_records : gates
    audits ||--o{ evidence_graph_edges : traces
    audits ||--o{ audit_replay_runs : snapshots
    documents ||--o{ extracted_fields : yields
    documents ||--o{ documents : versions
    findings ||--o{ finding_comments : discusses
    findings ||--o{ correction_drafts : corrected_by
    findings ||--o{ finding_investigations : investigated_by
    finding_investigations ||--o{ verifier_executions : verified_by
    findings ||--o{ verifier_executions : checked_by
    organizations ||--o{ external_mcp_servers : registers
    organizations ||--o{ regulatory_chunks : curates
```

---

## 19. Existing Feature Status Matrix

One primary status per row. Counts (script-verified against the table): **IMPLEMENTED 40 · PARTIALLY IMPLEMENTED 10 · CONFIGURED BUT UNVERIFIED 3 · PLACEHOLDER 2 · DOCUMENTED ONLY 4 · NOT FOUND 16 = 75 rows.** (Matrix rows below are the counting source; §1/§22 refer to these numbers.)

| # | Feature | Status | Key evidence |
|---|---|---|---|
| 1 | Multi-tenancy, RBAC, tenant isolation | IMPLEMENTED | `deps.py`, `tests/security/test_rbac.py` |
| 2 | Auth (register/login/refresh/JWT/PBKDF2) | IMPLEMENTED | `auth.py`, `security.py` |
| 3 | Password-reset delivery | PARTIALLY IMPLEMENTED | token lifecycle yes; delivery no; dev-response leak `auth.py:165-166` |
| 4 | Team/org/profile management | IMPLEMENTED | `org.py` |
| 5 | Document upload (multi, validation, dedup) | IMPLEMENTED | `documents.py:84-159`, `storage.py` |
| 6 | Classification (7 types) | IMPLEMENTED | `extraction.py:classify_document` |
| 7 | PDF native extraction + tables | IMPLEMENTED | `pdf_reader.py` |
| 8 | Conditional OCR (RapidOCR+OpenCV) | IMPLEMENTED | `ocr_engine.py`, `pdf_reader.py:144-165` |
| 9 | Typed extractors ×7 + schemas | IMPLEMENTED | `document_ai/extractors|schemas/` |
| 10 | Generic fallback extractor | PARTIALLY IMPLEMENTED | date-only regex `dispatcher.py:36-50` |
| 11 | LLM extraction refinement (grounded merge) | IMPLEMENTED | `extraction.py:371-479` |
| 12 | Normalization (Decimal money/dates/names/ports) | IMPLEMENTED | `normalization.py`, `financial_rules.py` |
| 13 | 22 deterministic compliance checks | IMPLEMENTED | `comparison.py:325-392` |
| 14 | Synthetic missing-field/document findings | IMPLEMENTED | `comparison.py:437-472` |
| 15 | Rule registry + execution history | IMPLEMENTED | `engine.py`, `RuleEvaluation` |
| 16 | Ruleset versioning per evaluation | PARTIALLY IMPLEMENTED | settings-level only (§12) |
| 17 | Findings comments/status/corrections workflow | IMPLEMENTED | `findings.py:93-354` |
| 18 | Comparison matrix + CSV export | IMPLEMENTED | `audits.py:586,734-813` |
| 19 | PDF/JSON reports | IMPLEMENTED | `services/reports.py` |
| 20 | Dashboard analytics | IMPLEMENTED | `dashboard.py` |
| 21 | Document versioning + revision compare | IMPLEMENTED | `documents.py:187-283` |
| 22 | Audit replay | IMPLEMENTED | `replay/service.py`, `replay.py` |
| 23 | Evidence traceability graph | IMPLEMENTED | `evidence_graph/service.py` |
| 24 | BackgroundTasks pipeline + recovery | IMPLEMENTED | `audit_service.py`, `audits.py:345-385` |
| 25 | Temporal 10-stage workflow | PARTIALLY IMPLEMENTED | code complete; e2e test fails; default off (§9/§16) |
| 26 | Human-approval pause (Temporal + MCP) | IMPLEMENTED | `workflows.py:177-208`, `mcp/policy.py` |
| 27 | Pydantic-AI investigation agent | IMPLEMENTED | `discrepancy_ai/agent.py|runner.py` |
| 28 | Independent verification pipeline | IMPLEMENTED | `verification_pipeline/pipeline.py` (critic LLM opt-in) |
| 29 | Model gateway (routing/fallback/circuit-breaker) | IMPLEMENTED | `model_gateway/gateway.py|router.py` |
| 30 | Live LLM provider connectivity | CONFIGURED BUT UNVERIFIED | no keys in-repo; live calls barred by audit rules |
| 31 | LLM token/cost observability (extraction path) | PARTIALLY IMPLEMENTED | `org_id=""` no-op `extraction.py:359-364` |
| 32 | RAG hybrid search (TF-IDF+RapidFuzz) | IMPLEMENTED | `rag/retrieval.py` |
| 33 | Neural embeddings / vector DB semantic search | NOT FOUND | §5.1 |
| 34 | Regulatory corpus (full UCP 600 + ISBP 821) | PARTIALLY IMPLEMENTED | 20 chunks only `corpus.py` |
| 35 | Citation verification + tenant ingest | IMPLEMENTED | `retrieval.py:241-360` |
| 36 | MCP server (23 tools, 8 resources, 3 transports) | IMPLEMENTED | `mcp/server.py|transport.py` |
| 37 | MCP prompts | NOT FOUND | 0 registrations |
| 38 | MCP client (external servers) | PARTIALLY IMPLEMENTED | code complete; 0 configured servers (§7) |
| 39 | MCP admin REST (servers/approvals/audit-logs) | IMPLEMENTED | `mcp_integrations.py` (no UI) |
| 40 | SMTP email notifications | IMPLEMENTED | `email_provider.py` (delivery ⇒ operator SMTP) |
| 41 | SES/Resend/SendGrid adapters | PLACEHOLDER | `_UnconfiguredFutureAdapter` always unavailable |
| 42 | n8n webhook client + ack | IMPLEMENTED | `n8n_client.py` |
| 43 | n8n workflow instance | CONFIGURED BUT UNVERIFIED | static JSON template only |
| 44 | Notification preferences/history/UI | IMPLEMENTED | `notifications.py`, `/notifications` page |
| 45 | Digest notifications | PLACEHOLDER | preference+template, no scheduler |
| 46 | Telegram/Slack/Discord notifications | NOT FOUND | 0 hits app+frontend |
| 47 | In-app realtime push | PARTIALLY IMPLEMENTED | polling/API only; no WS/SSE push |
| 48 | Celery/Redis job queue | NOT FOUND | §9 |
| 49 | Cron/scheduled jobs | NOT FOUND | §9 |
| 50 | TCP socket product capability | NOT FOUND | §8 (desktop probe + test sink only) |
| 51 | Chatbot / conversational AI | NOT FOUND | §5B |
| 52 | Autonomous/multi-agent system | NOT FOUND | §6 |
| 53 | LangGraph/LangChain/CrewAI/AutoGen | NOT FOUND | 0 imports |
| 54 | LLM streaming responses | NOT FOUND | 0 hits |
| 55 | Document in-app preview/PDF viewer | NOT FOUND | download-only (§4A) |
| 56 | Single-document deletion endpoint | NOT FOUND | audit-delete only |
| 57 | Cloud object storage | DOCUMENTED ONLY | docstring claim `storage.py:1` |
| 58 | ERP/banking integrations | NOT FOUND | no connectors in tree |
| 59 | Tenant-specific rule policies | NOT FOUND | `/org/rules` is read-only global list |
| 60 | Frontend app (14 routes) | IMPLEMENTED | `frontend/src/app/**` |
| 61 | Desktop shells (webview + native GUI) | CONFIGURED BUT UNVERIFIED | `desktop/*.py` unexecuted this audit |
| 62 | Eval Lab (datasets/runs/feedback/SFT) | IMPLEMENTED | `eval_lab/service.py`, `/eval-lab` page |
| 63 | Synthetic dataset engineering + pilot SFT | IMPLEMENTED | `dataset_engineering/`, `datasets/` (offline tooling) |
| 64 | Docker (dev+prod compose, images) | IMPLEMENTED | §17 |
| 65 | CI (lint/bandit/migrate/test/build) | IMPLEMENTED | `.github/workflows/ci.yml` (curated subset) |
| 66 | CD / deployment automation | NOT FOUND | no deploy job/scripts |
| 67 | Metrics/tracing/APM | NOT FOUND | logging+DB audit only |
| 68 | "BM25 + dense embeddings + FTS5" RAG claims | DOCUMENTED ONLY | vs TF-IDF code (§5.1) |
| 69 | README rule-ID table | DOCUMENTED ONLY | IDs diverge from code (§12) |
| 70 | Full UCP 600/ISBP 821 examination coverage | DOCUMENTED ONLY | MVP-subset disclaimer in `/org/rules` |
| 71 | Health endpoint + correlation IDs | IMPLEMENTED | `main.py:39-49,120-122` |
| 72 | Rate limiting (auth/AI-test/MCP) | PARTIALLY IMPLEMENTED | in-memory per-process (§15) |
| 73 | Demo auto-seed | IMPLEMENTED | `main.py:60-75` (risk-noted) |
| 74 | Alembic migrations (10) | IMPLEMENTED | `backend/alembic/versions/` |
| 75 | Frontend test suite | PARTIALLY IMPLEMENTED | 1 file `api.test.ts` |

---

## 20. Missing Feature Gap Analysis (future roadmap — nothing here is implemented by this audit)

Complexity: L/M/H. Priority: P0 (do first) … P3.

| Proposed feature | Existing support to reuse | Missing | Complexity | Priority |
|---|---|---|---|---|
| Email notifications (productize) | SMTP provider, templates, preferences, logs, Mailpit profile — **mostly built** | Operator SMTP credentials in prod env; wire password-reset + team-invite mail (invite flow today returns credentials over HTTP — audit the `org.py` invite path before enabling); email retry queue | L | **P0** (reset-mail is a security fix, §15) |
| Telegram notifications | n8n webhook channel is the natural carrier (n8n → Telegram Bot API outside TradeLoom) | n8n workflow nodes + bot token in n8n vault; preference mapping | L (via n8n) / M (native) | P1 |
| Webhook events for customers | `DomainEvent` v1.0 + HMAC pattern exist for n8n | Generic customer webhook registrations (per-org URL/secret/subscriptions) distinct from n8n channel | M | P1 |
| Background processing hardening | Temporal workflow+worker code complete | Fix stale e2e test activity registration; run `histo­ry` replay tests; decide Temporal-on-by-default in prod compose + worker HA; until then BackgroundTasks is single-process | M | **P0** (verification debt) |
| Job status tracking (realtime) | `WorkflowExecution` rows, `/status` polling, stages | Push channel (SSE/WebSocket or short-poll contract documented); currently poll-only | M | P1 |
| Retry/failure handling (jobs) | Temporal retry policies; pipeline failure rows; recovery on restart | DLQ/alerting in BackgroundTasks mode; per-stage retry in default mode | M | P1 |
| n8n integration (first-class) | Client, ack endpoint, compose service, workflow JSON template | Auto-provision/import workflow on compose up; document credential setup; e2e test against Mailpit/n8n in CI | M | P1 |
| Evidence-grounded investigation (strengthen) | Validator, evidence verifier, grounding utils | Claim-level span citation rendering in UI; contradiction surfacing (critic output exists but UI exposure thin) | M | P1 |
| Claim-level provenance UI | `ExtractedField` bbox/page/evidence, evidence graph | Viewer showing highlighted source regions (needs §preview feature below) | H | P2 |
| Structured LLM output (harden) | Gateway JSON-mode + Pydantic validation | Retry-with-repair loop on validation failure (currently fail→next provider) | L | P2 |
| Independent output verification | Verification pipeline exists | Make critic-LLM default-on for high/critical when configured; persist critic traces in UI | L | P1 |
| Hallucination guardrails | Grounding discard (extraction), validator (agent), citation verify (RAG) | Adversarial prompt-injection suite metrics in Eval Lab (seeds exist; scoring thin) | M | P1 |
| Contradiction detection | Critic flags contradicting evidence | Cross-investigation contradiction reports; UI surfacing | M | P2 |
| Abstention | `is_conclusive=False` + `unavailable` semantics | Confidence calibration from Eval Lab feedback | M | P2 |
| Risk-based escalation | Severity ranks, approval records, Temporal pause | Org policy: auto-escalate thresholds by tenant (today fixed roles/flags) | M | P2 |
| AI observability | `LLMUsageLog`, tokens/latency on investigations | **Fix `org_id=""` extraction logging**; dashboards; per-model cost alerts; prompt-version registry | L | **P0** (one-line fix + test) |
| AI evaluation datasets | Eval Lab + pilot SFT + adversarial tests | Larger gold set with qualified-examiner labels; regression gates in CI | H | P2 |
| MCP tools (expand) | Server framework, policy, client | Prompts registration; vetted external-server presets; UI for servers/approvals admin (§7 gap) | M | P2 |
| ERP integration | MCP client (generic tool invocation) is the plausible bridge | Specific ERP connectors (none exist); contract specs | H | P3 |
| Banking workflow integration | Approval records, reports | Bank-side APIs/specs (none in repo) | H | P3 |
| Document preview/PDF viewer | Page/bbox data model ready | Viewer component rendering stored PDF + field overlays | M | P1 |
| Real-time processing status | Stage rows exist | SSE stream per audit (FastAPI `StreamingResponse` already used for CSV) | M | P1 |
| Reviewer notifications (assignee-based) | Approval records + email/webhook events | Assignee routing (today role/allowlist recipients) + in-app inbox state | M | P1 |
| Approval workflows (generalize) | Correction approvals, MCP approvals, Temporal pause | Unified approval inbox UX across the three mechanisms | M | P2 |
| Advanced analytics | Dashboard GROUP BYs | Time-series, per-rule/per-examiner analytics, export scheduling | M | P2 |
| Org-level automation | Preferences per org/user | Per-org webhook registrations (see above) | M | P1 |
| Tenant-specific policies | `local_only_policy`, `allowed_providers`, `task_routing` (AI side done) | Tenant rule toggles/tolerances/severity overrides (compliance side absent) | H | P2 |
| Vector search upgrade (if RAG must scale) | Chunk model + ingest path | pgvector (compose already Postgres) + embedding model choice + re-embed job; TF-IDF works for 20 chunks, breaks down with real corpora | H | P2 |
| Secrets/ops hardening | Prod guards, Fernet keys | External secret store, DB encryption at rest, upload AV scan, retention/erasure jobs, token revocation | H | P1–P2 |

---

## 21. Technical Debt & Architectural Risks (Top 10)

1. **Default-environment reset-token leak** (`auth.py:165-166`) — account-takeover primitive in the default configuration. Fix before any internet exposure.
2. **Git index wiped** (218 staged deletions, empty index) — the repo cannot be committed/reverted sanely until a human rebuilds it. Highest operational risk in this snapshot.
3. **Dependency-manifest divergence** (`pyproject.toml` vs `requirements.txt`) — `pip install .` produces a broken backend (missing `mcp`/`temporalio`/`pydantic-ai`); two OpenCV variants. Pick one manifest of truth + lockfile.
4. **Unverified Temporal path** — 10-stage workflow with a permanently failing e2e test (excluded in CI) and silent BackgroundTasks fallback masking dispatch failures (`audits.py:381-382`). Either fix the test + make fallback loud, or remove the pretense.
5. **AI observability blind spot** — extraction LLM calls log nothing (`org_id=""`), so cost/usage under-report exactly where volume is highest; no retry-with-repair; price table is stale-by-construction.
6. **RAG scale ceiling** — TF-IDF matrix rebuilt in-process over corpus+DB rows per query pool; `embedding_json` written but unused/mis-sized; lexical scorer mislabeled BM25. Fine at 20 chunks; misleading beyond ~10k.
7. **In-process everything** — rate-limit buckets, circuit breakers, RAG singleton, BackgroundTasks, MCP session manager: none survive multi-workerHorizontal scaling; limits and locks silently multiply.
8. **Schema-access fragility** — zero ORM `relationship()`s; stringly field-name contracts between extractors/normalization/comparison break silently (`KeyError`-free but wrong-result prone); `init_db()` create-all vs Alembic dual paths.
9. **Docs/code drift** — README rule IDs, architecture docs (BM25/FTS5/embeddings), and the superseded prior audit all describe systems that don't match the tree. Every future planning decision must re-verify against code, not docs.
10. **Blocking I/O in async paths** — LLM adapters are sync `httpx` in request handlers; n8n retries use `time.sleep`; OCR/extract runs CPU-heavy in-process. Works at demo scale; latency/throughput ceiling under load.

Secondary: `localStorage` JWTs (XSS blast radius), `Fernet⊕SECRET_KEY` rotation hazard, demo-seed-on-empty-DB in prod-shaped deployments, no upload AV/retention, `fitz`/Starlette deprecation warnings, frontend test thinness, MCP dev transport wildcards, sample set missing Insurance Certificate fixture.

---

## 22. Recommended Implementation Priorities

**P0 — before any broader exposure**
1. Stop returning reset tokens in responses (gate strictly behind an explicit dev flag defaulting off; email the token or print server-side only); audit invite-credential delivery the same way.
2. Fix `extraction._llm_call` to pass the real `organization_id` (+ audit id/correlation) so `LLMUsageLog` records extraction spend; add a test asserting a usage row.
3. Repair the Temporal e2e test (register the workflow's actual activities) and re-include it in CI; make the `/run` fallback log at ERROR with a metric/event, not a warning swallow.
4. Rebuild the git index deliberately (owner action; verify `git status` clean against HEAD `7537f1e` or a fresh baseline commit) and add a lockfile + single dependency manifest.
5. Disable/guard demo auto-seed outside explicit development/demo environments.

**P1 — productize what already exists**
6. Ship SMTP-backed reset/invite/lifecycle mail in prod compose (Mailpit already proves the path); add email retry via the existing log/retry patterns.
7. First-class n8n: auto-import the workflow JSON, document secrets, CI smoke against n8n+Mailpit; expose customer webhooks reusing `DomainEvent`/HMAC.
8. Document preview + reviewer inbox + assignee routing for approvals (the three mechanisms unified).
9. SSE status stream from `WorkflowExecution` stages (replace polling).
10. MCP admin UI (servers/approvals/audit-logs REST already exists) + at least one reference external MCP server/client proof.

**P2 — depth**
11. Critic-LLM default-on for high/critical; claim-level provenance rendering; contradiction report view.
12. Tenant rule policies (toggles/tolerance/severity) with per-evaluation `ruleset_versions` stamping.
13. RAG scale decision: pgvector + embeddings *or* explicit "small-corpus TF-IDF" documentation fix (delete BM25/FTS5 claims either way).
14. CI full-suite (no curated exclusions) + frontend component tests + gold-set Eval Lab scoring gates.

**P3 — horizon**
15. ERP/bank connectors via the MCP-client bridge (specs needed — none exist today).
16. Multi-worker hardening (Redis-backed rate limits/breakers or documented single-instance constraint), tracing/metrics, retention/erasure.

---

## 23. Evidence & File Reference Index

| Claim area | Primary evidence paths |
|---|---|
| App wiring, CORS, correlation IDs, health/ruleset, demo seed, recovery | `backend/app/main.py` |
| Config, prod-secret guard, provider defaults | `backend/app/config.py`, `.env.example`, `backend/.env.example` |
| AuthN/Z, RBAC, tenant isolation, rate limits | `backend/app/deps.py`, `backend/app/security.py`, `backend/app/routers/auth.py` |
| Models (38 tables) + FKs | `backend/app/models.py` |
| Migrations (10) | `backend/alembic/versions/*.py` |
| Pipeline orchestration + notifications hooks + recovery | `backend/app/services/audit_service.py` |
| Upload/classify/versions/download | `backend/app/routers/documents.py`, `services/storage.py` |
| PDF/OCR/extraction/LLM-merge/classify | `services/extraction.py`, `document_ai/pdf_reader.py`, `document_ai/ocr_engine.py`, `document_ai/image_preprocessing.py`, `document_ai/dispatcher.py`, `document_ai/evidence.py`, `document_ai/extractors/*.py`, `document_ai/schemas/*.py` |
| 22 rules + engine + registry | `services/comparison.py:325-475`, `services/verification/{engine,rules_registry,context,financial_rules,shipment_rules,insurance_rules,document_rules}.py` |
| Gateway/providers/router/breaker | `services/model_gateway/{gateway,providers,router,circuit_breaker,base}.py` |
| Org AI config + encrypted keys + resolution + probe tests | `services/ai_config.py`, `routers/ai_settings.py` |
| Investigation agent + runner + validator + factory | `services/discrepancy_ai/{agent,runner,validator,model_factory,schemas}.py` |
| Independent verification | `services/verification_pipeline/{pipeline,evidence_verifier,regulatory_verifier,critic,aggregator,schemas}.py` |
| RAG corpus/retrieval/chunking | `services/rag/{corpus,chunking,retrieval}.py`, `routers/rag.py` |
| Temporal workflow/worker/client/activities | `services/temporal/{workflows,activities,worker,client}.py`, `routers/workflows.py` |
| Notifications events/email/n8n | `services/notifications/{events,email_provider,n8n_client}.py`, `routers/notifications.py` |
| MCP server/transports/auth/policy/tools/resources | `app/mcp/{server,transport,auth,policy}.py`, `app/mcp/tools/*.py`, `app/mcp/resources/*.py` |
| MCP client | `app/mcp_client/{client,registry}.py`, `routers/mcp_integrations.py` |
| Reports (PDF/JSON) | `services/reports.py`, `routers/reports.py` |
| Evidence graph / replay / eval lab | `services/evidence_graph/*`, `services/replay/service.py`, `services/eval_lab/service.py` + matching routers |
| Frontend routes/components/API client | `frontend/src/app/**/page.tsx`, `frontend/src/components/*.tsx`, `frontend/src/lib/{api,auth,types}.ts(x)` |
| Desktop shells | `desktop/desktop_webview.py`, `desktop/tradeloom_native_gui.py`, `desktop/TradeLoom.spec` |
| Dataset engineering + pilots | `dataset_engineering/*.py`, `datasets/tradeloom_sft/pilot/*.jsonl` |
| Infra/CI | `docker-compose.yml`, `docker-compose.prod.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.github/workflows/ci.yml`, `TradeLoom*.bat` |
| Tests | `backend/tests/**` (33 files), `backend/test_*_audit.py` (scripts), `frontend/tests/api.test.ts` |
| Editor MCP config | `.mcp.json` (`tradeloom` stdio + `unslop`) |

### Absence-search scope (for NOT FOUND claims)
Keyword/import searches were run over `backend/app/**/*.py` and `frontend/src/**/*.{ts,tsx}` (imports, identifiers, and string literals), plus manifests (`requirements.txt`, `pyproject.toml`, `package.json`, compose files). NOT FOUND above means: no import, no implementation file, no route, and no config key for the capability in that scope — not merely "not in the README." Runtime-only properties (live LLM/MCP/n8n/SMTP/desktop behavior) could not be exercised under audit rules and are marked CONFIGURED BUT UNVERIFIED rather than implemented.

---

*End of audit. Generated as the sole new/changed file in the repository root; no other repository file was modified by this audit.*
