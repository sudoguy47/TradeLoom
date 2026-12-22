# TradeLoom — Phase 0 Implementation Baseline

**Document:** `docs/engineering/IMPLEMENTATION_BASELINE.md`  
**Phase:** Phase 0 — Repository Discovery (Read-Only Baseline; no application code modified)  
**Date:** 2026-12-15  
**Source of Truth:** Verified directly against `backend/`, `frontend/`, `desktop/`, `dataset_engineering/`, `docs/`, and test execution outputs.

---

## 1. Actual Architecture

TradeLoom is an existing **multi-tenant SaaS application** built on **FastAPI + SQLAlchemy + Next.js 14** with an optional **MCP Server**, optional **Temporal** orchestration, optional **n8n** webhook notifications, and **Pydantic AI** discrepancy investigation.

### Architectural Reality vs. Documentation
- **Core Rule Engine (Verified Working):** Deterministic Python logic (`backend/app/services/comparison.py` + `verification/*.py`) executes **22 rules** (`CHECKS`) + 2 synthetic coverage checks over normalized `ExtractedField` records. LLMs never modify or override deterministic findings.
- **Ingestion & OCR (Verified Working):** PyMuPDF (`PDFReader`) extracts native text, spatial blocks, words, and tables (`find_tables()`), conditionally falling back per-page (`len(text.strip()) < 40`) to 200-DPI rendering + OpenCV preprocessing (Otsu deskew + CLAHE) + `rapidocr-onnxruntime`.
- **AI Layer (Optional / Bounded):**
  - Extraction refinement (`llm_extract` in `extraction.py`) uses direct `httpx.post` calls (not a unified gateway) and only accepts values grounded back to source text (`ground_value_in_pages()`).
  - Investigation (`discrepancy_ai/`) runs a single-turn `pydantic-ai` `Agent` with 4 read-only DB/RAG tools and post-execution validation (`validate_investigation_result()`). When unconfigured, it records `status="unavailable"` and `confidence_score=None`.
- **RAG Layer (Static In-Memory Baseline):** `ComplianceRAGService` (`services/rag/retrieval.py`) builds an in-memory `numpy` TF-IDF matrix + `rapidfuzz.fuzz.token_set_ratio` over **19 hardcoded entries** (`12` UCP 600 + `7` ISBP 821 in `corpus.py`). No vector DB (`pgvector`/Qdrant) or neural embeddings exist.
- **Orchestration & Integrations:** Default audit runs use FastAPI `BackgroundTasks` (`audits.py:354`). Temporal (`TEMPORAL_ENABLED=false`) and n8n (`N8N_WEBHOOK_URL=""`) are implemented in code but disabled/unconfigured by default. No SMTP/email, Telegram, Docker, or CI/CD exists.

---

## 2. Existing Modules

### Backend (`backend/app/`)
| Module / Package | Role | Key Symbols |
|---|---|---|
| `app/main.py` | FastAPI app, lifespan (`init_db`, demo seed, `recover_interrupted_audits`, MCP session mgr), `CorrelationIdMiddleware`, CORS, `/health`, `/ruleset` | `app`, `lifespan`, `health`, `ruleset` |
| `app/config.py` | Pydantic `BaseSettings` reading `.env` | `Settings`, `get_settings` |
| `app/database.py` | SQLAlchemy engine (SQLite or PostgreSQL `QueuePool`), `SessionLocal`, `init_db()`, `_ensure_extracted_field_columns()` | `engine`, `Base`, `get_db`, `init_db` |
| `app/models.py` | 20 SQLAlchemy ORM models, status/severity/role constants | `Organization`, `User`, `Audit`, `Document`, `ExtractedField`, `Finding`, `FindingComment`, `CorrectionDraft`, `FindingInvestigation`, `NotificationLog`, etc. |
| `app/security.py` | PBKDF2-HMAC-SHA256 password hashing, HS256 JWT encode/decode | `hash_password`, `verify_password`, `create_access_token`, `create_refresh_token`, `decode_token` |
| `app/deps.py` | Auth dependencies, 5-tier RBAC (`ROLE_RANK`), tenant isolation guards, in-memory sliding-window `rate_limit` | `get_current_user`, `get_user_org_membership`, `require_roles`, `verify_audit_access`, `verify_document_access`, `verify_finding_access`, `rate_limit` |
| `app/seed.py` & `app/services/demo_docs.py` | Demo org/users (`demo@tradeloom.app`, `auditor@tradeloom.app`, `viewer@tradeloom.app`) + 3 seeded audits via ReportLab PDFs | `main`, `build_demo_audit`, `demo_docset` |
| `app/routers/` | 11 REST routers: `auth`, `audits`, `documents`, `findings`, `reports`, `notifications`, `dashboard`, `org`, `ai_settings`, `rag`, `docs` | 63 HTTP route decorators |
| `app/services/storage.py` | Upload validation (ext, 25MB, magic bytes), SHA-256 hash, local disk storage (`STORAGE_DIR/org/audit/`), path traversal guard | `validate_upload`, `save_document`, `resolve_owned_path`, `verify_file_integrity` |
| `app/services/extraction.py` | `extract_pages`, `inspect_pdf`, regex `classify_document`, `heuristic_extract`, `_llm_call`, `llm_extract`, `merge_extractions` | `PageText`, `classify_document`, `llm_extract`, `merge_extractions` |
| `app/services/normalization.py` | `Decimal` amount/quantity parsing, currency/unit aliases, ISO date parsing (`dayfirst=True`), RapidFuzz matching | `parse_amount`, `parse_quantity`, `normalize_date`, `normalize_currency`, `normalize_name`, `normalize_port`, `normalize_goods_pair` |
| `app/services/document_ai/` | `pdf_reader.py`, `ocr_engine.py`, `image_preprocessing.py`, `dispatcher.py`, `evidence.py`, 7 `extractors/`, 7 `schemas/` | `PDFReader`, `RapidOCREngine`, `DocumentExtractionDispatcher`, `locate_evidence`, `validate_field_evidence`, `ground_value_in_pages` |
| `app/services/comparison.py` & `verification/` | 22 deterministic checks (`CHECKS`), `ComparisonContext`, `VerificationEngine`, `RulesRegistry`, rule modules (`financial`, `shipment`, `insurance`, `document`) | `CHECKS`, `run_comparisons`, `ComparisonContext`, `VerificationEngine`, `registry` |
| `app/services/audit_service.py` | Pipeline orchestration (`extract` -> `upsert_lc` -> `run_comparisons` -> n8n hook), `save_extracted_fields`, `recover_interrupted_audits` | `run_audit_pipeline`, `save_extracted_fields`, `recover_interrupted_audits`, `log_event` |
| `app/services/ai_config.py` | Fernet key encryption (`SHA256(SECRET_KEY)`), `resolve_ai_config` (DB -> env -> offline), `test_connection` | `encrypt_key`, `decrypt_key`, `resolve_ai_config`, `describe_ai_config`, `test_connection` |
| `app/services/discrepancy_ai/` | `agent.py` (Pydantic AI `Agent` + 4 read tools), `model_factory.py`, `runner.py`, `schemas.py`, `validator.py` | `discrepancy_investigation_agent`, `build_pydantic_ai_model`, `investigate_finding_async`, `validate_investigation_result` |
| `app/services/rag/` | `corpus.py` (19 static entries), `chunking.py`, `retrieval.py` (TF-IDF + RapidFuzz hybrid search + template `multi_step_retrieval`) | `ComplianceRAGService`, `get_rag_service`, `chunk_regulatory_corpus` |
| `app/services/reports.py` | ReportLab PDF + JSON snapshot generator & persistence | `build_report_data`, `generate_pdf`, `persist_report` |
| `app/services/notifications/n8n_client.py` | Sanitized payload builder, HMAC-SHA256 signing/verification, idempotent `NotificationLog` HTTP delivery | `send_n8n_notification`, `trigger_appropriate_n8n_notifications`, `verify_hmac_signature` |
| `app/services/temporal/` | `workflows.py` (`DocumentProcessingWorkflow`), 7 `activities.py`, `client.py`, `worker.py` | `DocumentProcessingWorkflow`, `start_temporal_document_workflow`, `get_workflow_progress`, `run_worker` |
| `app/mcp/` | `server.py` (`MCPServer`), `transport.py` (Streamable HTTP `/mcp`, SSE `/mcp-sse`, stdio), `auth.py`, `tools/`, `resources/` | `mcp_server`, `mount_mcp`, `resolve_mcp_auth` |
| `app/services/docs_service.py` | Pitch deck/whitepaper JSON content, `/docs` schedule gate, global DB telemetry | `evaluate_docs_access`, `extract_live_system_telemetry` |

### Frontend (`frontend/src/`)
- **Core Lib (`src/lib/`):** `api.ts` (`localStorage` JWT fetch wrapper + `downloadFile`, no refresh-token retry), `auth.tsx` (`AuthProvider`, `useAuth`), `types.ts`.
- **Pages (`src/app/`):** `/`, `/login`, `/register`, `/dashboard`, `/audits`, `/audits/new`, `/audits/[id]` (2,064-line workspace with Overview, Documents, Extraction + inline PDF/image preview, Cross-Doc Matrix, Findings + Pydantic AI cards + Comments/Corrections UI, Rule Engine tab, Report tab), `/documents`, `/reports`, `/team`, `/settings` (AI OpenAI/Gemini + Org + Profile + Password + Ruleset), `/docs`.
- **Components (`src/components/`):** `AppShell` (sidebar + `Cmd+K` audit search palette), `Badges`, `charts`, `ConfidenceBar`, `CrossDocumentComparison`, `DocumentRelationshipGraph`, `Icons`, `ProcessingPipeline`, `RuleEngineDiagram`, `TourGuide`, `TradeLoomLogo`, `Providers`.

### Desktop & Dataset Engineering
- **`desktop/`:** `desktop_webview.py` (pywebview shell, TCP port probe, spawns uvicorn on `8010` & `npm run dev` on `3000`), `tradeloom_native_gui.py` (Tkinter offline GUI with in-memory SQLite), `TradeLoom.spec`, `README.md`.
- **`dataset_engineering/` & `datasets/`:** Synthetic SFT generator (`build_schema.py`, `catalog.py`, `generators.py`, `renderers.py`, `validator.py`, `run_pipeline.py`) with 108 validated pilot samples under `datasets/tradeloom_sft/pilot/`.

---

## 3. Existing Endpoints & MCP Surface

### HTTP Endpoints (63 Route Decorators)
- **System (`main.py`):** `GET /api/v1/health`, `GET /api/v1/ruleset`
- **Auth (`routers/auth.py`):** `POST /api/v1/auth/{register,login,refresh,logout,forgot-password,reset-password}`, `GET /api/v1/auth/me`
- **Audits (`routers/audits.py`):** `POST /api/v1/audits`, `GET /api/v1/audits`, `GET /api/v1/audits/{id}`, `PATCH /api/v1/audits/{id}`, `DELETE /api/v1/audits/{id}`, `POST /api/v1/audits/{id}/run`, `GET /api/v1/audits/{id}/status`, `GET /api/v1/audits/{id}/results`, `POST /api/v1/audits/{id}/investigate-discrepancies`, `GET /api/v1/audits/{id}/comparison-matrix`, `GET /api/v1/audits/{id}/findings/export`
- **Documents (`routers/documents.py`):** `POST /api/v1/audits/{id}/documents`, `GET /api/v1/audits/{id}/documents`, `GET /api/v1/documents`, `GET /api/v1/documents/{id}`, `GET /api/v1/documents/{id}/download`, `PATCH /api/v1/documents/{id}/classification`, `POST /api/v1/documents/{id}/reprocess`, `GET /api/v1/documents/{id}/extraction`, `PATCH /api/v1/documents/{id}/extraction/fields`, `POST /api/v1/documents/{id}/verify`
- **Findings (`routers/findings.py`):** `GET /api/v1/audits/{id}/findings`, `GET /api/v1/findings/{id}`, `PATCH /api/v1/findings/{id}/status`, `POST /api/v1/findings/{id}/comments`, `POST /api/v1/findings/{id}/corrections`, `GET /api/v1/findings/{id}/corrections`, `POST /api/v1/corrections/{id}/approve`, `POST /api/v1/corrections/{id}/apply`, `POST /api/v1/findings/{id}/investigate`, `GET /api/v1/findings/{id}/investigation`, `GET /api/v1/findings/{id}/investigations`
- **Reports (`routers/reports.py`):** `POST /api/v1/audits/{id}/reports`, `GET /api/v1/audits/{id}/reports`, `GET /api/v1/reports`, `GET /api/v1/reports/{id}/download`
- **Notifications (`routers/notifications.py`):** `GET /api/v1/audits/{id}/notifications`, `GET /api/v1/notifications`, `POST /api/v1/notifications/test`, `POST /api/v1/webhooks/n8n/ack`
- **Dashboard (`routers/dashboard.py`):** `GET /api/v1/dashboard`
- **Org & Team (`routers/org.py`):** `GET /api/v1/org`, `PATCH /api/v1/org`, `GET /api/v1/team`, `POST /api/v1/team/invite`, `PATCH /api/v1/team/{id}`, `DELETE /api/v1/team/{id}`, `GET /api/v1/org/rules`, `PATCH /api/v1/me/profile`, `POST /api/v1/me/password`
- **AI Settings (`routers/ai_settings.py`):** `GET /api/v1/org/ai-settings`, `PUT /api/v1/org/ai-settings`, `POST /api/v1/org/ai-settings/test`
- **RAG (`routers/rag.py`):** `POST /api/v1/compliance/rag/search`, `POST /api/v1/compliance/rag/explain-discrepancy`, `GET /api/v1/compliance/rag/corpus-stats`
- **Docs (`routers/docs.py`):** `GET /api/v1/docs/{status,content,live-stats,config,export/markdown}`, `PUT /api/v1/docs/config`

### MCP Endpoints & Surface (`backend/app/mcp/`)
- **Mounts:** `/mcp` (Streamable HTTP), `/mcp-sse` (SSE), `stdio` via `python -m app.mcp.transport --transport stdio`.
- **5 Tools:** `get_audit_status`, `get_audit_findings`, `get_finding_details`, `investigate_finding`, `get_verification_report`.
- **8 Resources:** `tradeloom://regulations/ucp600`, `/{article_id}`, `tradeloom://regulations/isbp821`, `/{paragraph_id}`, `tradeloom://schemas/documents`, `/{doc_type}`, `tradeloom://rules/verification`, `/{rule_id}`.

---

## 4. Existing Database Models & Migrations

### Models (20 Tables in `backend/app/models.py`)
`organizations`, `users`, `organization_members`, `ai_configurations`, `audits`, `letters_of_credit`, `documents`, `extraction_runs`, `extracted_fields`, `ruleset_versions` (unused), `rule_evaluations`, `comparison_results`, `findings`, `finding_comments`, `correction_drafts`, `audit_events`, `generated_reports`, `notification_logs`, `finding_investigations`, `docs_configurations`.

### Migrations (`backend/alembic/versions/`)
1. `874d1b64ae40_initial_baseline.py`: Calls `Base.metadata.create_all(bind=bind, checkfirst=True)`.
2. `9c2e4a71b803_add_extracted_field_provenance.py`: Idempotently adds `bounding_box`, `extraction_method`, `is_valid`, `validation_status`, `disagreement_notes`, `created_at` to `extracted_fields`.
3. `b2d7f1a43c90_make_investigation_confidence_nullable.py`: Alters `finding_investigations.confidence_score` to `nullable=True`.

**Migration Gap:** `app/database.py:init_db()` calls `Base.metadata.create_all()` + `_ensure_extracted_field_columns()` directly at app startup, bypassing Alembic. `backend/tradeloom.db` has all 20 tables and **no `alembic_version` table**.

---

## 5. Existing Tests & Baseline Verification

- **Backend Test Files:** 26 files under `backend/tests/` (`unit/`, `security/`, `ai/`, `ocr/`, `automation/`, `mcp/`, `adversarial/`, `test_docs.py`, `test_multi_llm.py`, `test_rag.py`) + standalone scripts (`smoke_test.py`, `test_full_system_audit.py`, `test_extended_audit.py`).
- **Observed Passing Suites (Run in Phase 0 Discovery):**
  - `tests/unit`: **66 passed** (23.47s)
  - `tests/security`, `tests/ai`, `tests/ocr`, `tests/test_multi_llm.py`, `tests/test_rag.py`, `tests/automation/test_n8n_notifications.py`, `tests/adversarial`: **47 passed** (18.60s)
- **Known Failing / Unrun Suites:**
  - `tests/test_docs.py`: `test_docs_content_access_control_and_team` asserts `len(team["members"]) >= 4` against `DEFAULT_TEAM_MEMBERS` (1 member).
  - `tests/automation/test_temporal_workflow.py`: `test_temporal_workflow_e2e_with_test_environment` requires Temporal test server binary download (internet).
  - `tests/mcp/*`: Reads live `SessionLocal()` (`tradeloom.db`), and `test_mcp_security.py` requires 2 organizations in the live DB.
- **Frontend Tests:** None exist (`0` unit or E2E tests).

---

## 6. Broken Functionality & Critical Blockers (Verified in Code)

| # | Blocker | Exact Evidence | Impact |
|---|---|---|---|
| **B1** | **`FindingComment` ORM vs. Router Mismatch** | `models.py:246-254` defines `user_id` (no `author_id` or `comment_type`). `routers/findings.py:117, 175-178` reads `c.comment_type` and passes `author_id=user.id, comment_type=...`. | `POST /findings/{id}/comments` raises `TypeError` (500); `GET /findings/{id}` fails if comments exist. |
| **B2** | **`CorrectionDraft` ORM vs. Router vs. Frontend Mismatch** | `models.py:256-270` omits `document_type` & `target_field`. `routers/findings.py:63-64, 191-198, 213-214, 264, 274, 299` requires/reads them. Frontend `audits/[id]/page.tsx:1525` does not send them and checks `c.status === "approved"`, while `decide_correction` sets `"applied"`. | `POST /findings/{id}/corrections` returns 422 from UI or crashes with `TypeError` (500); approve/apply crash with `AttributeError`. |
| **B3** | **`delete_audit()` Missing Child Deletes** | `routers/audits.py:296-306` deletes 9 child tables but omits `FindingInvestigation` and `NotificationLog` (both hold `FK(audits.id)` and `FindingInvestigation` holds `FK(findings.id)`). | `DELETE /audits/{id}` will fail with `IntegrityError` on PostgreSQL when investigations/notifications exist. |
| **B4** | **`ai_settings` Provider Crash & RBAC Over-Exposure** | `routers/ai_settings.py:29` allows `anthropic`, `claude`, `deepseek`, `llama`, `ollama`, but lines `110, 151, 157` call `getattr(rec, f"{provider}_api_key_enc")` (only `openai`/`gemini` columns exist on `AiConfiguration`). Line `54` allows `viewer` (`min_rank=1`) to read `/org/ai-settings`. | Crashes with `AttributeError` for non-OpenAI/Gemini providers; leaks AI key hints/models to `viewer`. |
| **B5** | **Desktop Native GUI Broken LC Slot** | `desktop/tradeloom_native_gui.py:163, 666` sets slot key `"letter_of_credit"` instead of `"lc"` (and imports `llm_extract` unused). | Desktop app fails to run `LCExtractor` and skips all LC compliance rules. |
| **B6** | **Security Defaults & In-Memory Auth State** | `config.py:21, 56` hardcode default `SECRET_KEY` and `N8N_WEBHOOK_SECRET` with no production fail-closed check. `auth.py:22` stores `_reset_tokens` in process memory (also returns `dev_reset_token` in dev and prints to stdout). `deps.py:186` uses process-local `_buckets` rate limiter. `docs.py:107` exposes global telemetry publicly. | Multi-worker breakage, token/secret risks in production, cross-tenant global count disclosure. |
| **B7** | **MCP Auth & Transport Issues** | `mcp/transport.py:23-27, 39-43` disables DNS rebinding protection (`allowed_hosts=["*"]`). `mcp/auth.py` `X-Organization-Id` is not cross-checked against `verify_mcp_audit` target org; `audit_id` lookup only accepts UUID despite docstrings claiming reference support. | Permissive host/origin policy; potential org-header mismatch; doc vs behavior drift. |
| **B8** | **Rulebook & Doc Drift** | `README.md` lists rule IDs (`PTY-001..004`, `DAT-001` 21-day rule, `DAT-003`, `SHP-001..004`) that differ from `comparison.py` (`CHECKS`). `docs/MCP_SERVER.md` lists wrong URIs (`tradeloom://regulatory/...`) and port `8010`. `desktop/README.md` references missing `desktop/app.py` & `.exe`. | Misleads operators and external MCP clients; missing UCP 600 Art. 14(c) & Art. 31 enforcement. |
| **B9** | **No Deployment, Email, or Frontend Test Infra** | No `Dockerfile`, `docker-compose.yml`, CI workflows, SMTP client, or frontend tests exist. `pywebview`, `pyinstaller`, `bandit` are absent from `.venv`. | Cannot deploy reproducibly or send email notifications. |

---

## 7. Reusable Services Worth Keeping

- **`backend/app/services/document_ai/`** (`PDFReader`, `RapidOCREngine`, `image_preprocessing`, 7 typed extractors, `evidence.py`): Solid, well-tested ingestion & evidence-anchoring foundation.
- **`backend/app/services/normalization.py` & `verification/`**: Exact `Decimal` arithmetic, UCP 600 Art. 30(b) tolerance handling, `ComparisonContext`, `RulesRegistry`.
- **`backend/app/deps.py` & `security.py`**: Clean tenant-isolation pattern (`verify_audit_access`, 404 masking) and PBKDF2/JWT helpers.
- **`backend/app/services/discrepancy_ai/`**: Clean `InvestigationDeps`, read-only tools, and grounding/confidence semantics (`unavailable`/`failed` -> `confidence=None`)—ready to be wrapped behind the Model Gateway (P1-B) and extended for Independent Verification (P1-C).
- **`backend/app/services/notifications/n8n_client.py`**: Sanitized payload builder, HMAC-SHA256 verification, and `NotificationLog` persistence—ready to extend for P0-C event taxonomy & retries.
- **`backend/app/services/temporal/`**: Clean 7-stage activity/workflow skeleton—ready to expand to 10 stages + approval signals in P1-A.
- **`backend/app/mcp/`**: Working `MCPServer` with Streamable HTTP, SSE, and stdio transports—ready to extend in P0-B.
- **`dataset_engineering/`**: Deterministic SFT dataset generator & validator—ready to connect to Evaluation Lab (P2-C).

---

## 8. Missing Infrastructure (By Track)

- **P0-A (Foundation):** `Dockerfile` (backend/frontend), `docker-compose.yml` (Postgres, Temporal, n8n, backend, frontend), Alembic baseline stamping/CI check, `frontend` Vitest/Playwright setup, GitHub Actions CI, `bandit`/`mypy`/`tsc` gates.
- **P0-B (MCP Action & Client):** Centralized permission policy matrix, async job/workflow MCP tools (`start_document_audit`, `get_workflow_status`, etc.), persisted `ApprovalRecord` model tied to user + audit/doc revision, outbound `mcp_client` registry + encrypted server creds + allowlists.
- **P0-C (Notifications & Email):** Typed versioned `DomainEvent` / outbox model, SMTP email provider abstraction (`aiosmtplib`/`smtplib` + adapter interface for SES/Resend/SendGrid), `NotificationPreference` model (org/user), retry/backoff dispatcher, frontend Notifications settings & delivery log UI.
- **P1-A (Temporal):** Expanded 10-stage workflow, activity heartbeats, `WAITING_FOR_APPROVAL` Temporal signals/queries, workflow status API & UI timeline, failure notification handler on exhausted retries.
- **P1-B (Model Gateway):** Unified `ModelGateway` + provider adapters (`OpenAI`, `Gemini`, `Anthropic`, `DeepSeek`, `Ollama`), task-based `ModelRouter`, circuit breaker + retries, `LLMUsageLog` (cost/latency/tokens/validation), generalized `AiConfiguration` DB schema & UI.
- **P1-C (Independent Verification):** Separate `EvidenceVerifier`, `RegulatoryVerifier`, `IndependentCritic`, `DecisionAggregator`, risk-based adaptive routing, `VerifierExecution` audit table.
- **P1-D (Evidence Traceability Graph):** Relational graph query service + API over audit/doc/field/rule/finding/investigation/verifier/approval nodes & edges, interactive frontend graph explorer.
- **P2-A (Regulatory RAG):** PostgreSQL `pgvector` extension (or documented fallback), `RegulatorySource` & `RegulatoryChunk` DB models with edition/version metadata, embedding provider integration, ingestion CLI/service.
- **P2-B (Audit Replay & Document Versioning):** New-version upload endpoint (`Document.version`, `parent_document_id`), field-diff & rule-impact analyzer, `AuditSnapshot` / replay execution engine & comparison UI.
- **P2-C (Evaluation Lab):** `EvalDataset`, `EvalRun`, `EvalResult`, `HumanFeedback` models, metric computation runner reusing `dataset_engineering/`, Evaluation Lab UI.

---

## 9. Dependency Map

```
frontend (Next.js 14) ──HTTP+JWT──▶ backend/app/main.py (FastAPI)
                                        ├── routers/* ──▶ deps.py (Auth/RBAC) & database.py
                                        ├── routers/audits.py ──▶ audit_service.py (BackgroundTasks)
                                        │                     └── temporal/client.py (if TEMPORAL_ENABLED)
                                        ├── audit_service.py ──▶ extraction.py ──▶ document_ai/* (PyMuPDF, RapidOCR, OpenCV)
                                        │                    │                 └── httpx (optional LLM)
                                        │                    ├── comparison.py ──▶ verification/* & normalization.py
                                        │                    └── notifications/n8n_client.py ──▶ httpx (n8n webhook)
                                        ├── routers/findings.py ──▶ discrepancy_ai/* (pydantic-ai) ──▶ rag/retrieval.py
                                        ├── routers/reports.py ──▶ reports.py (ReportLab)
                                        └── mcp/* (MCPServer) ──▶ discrepancy_ai/*, reports.py, services/verification/*
```

---

## 10. Risks, Testing Strategy & Recommended Execution Order

### Key Risks
1. **Alembic vs. `create_all()` Drift:** Adding new tables/columns across P0–P2 requires moving from `init_db()`'s ad-hoc `ALTER TABLE` to proper Alembic migrations while keeping existing `tradeloom.db` SQLite databases upgradable.
2. **PostgreSQL vs. SQLite Differences:** Strict FK enforcement (e.g., `delete_audit`), `pgvector` availability, and `ALTER COLUMN` behavior differ between SQLite and PostgreSQL. All new migrations and queries must be tested on SQLite (CI/unit) and validated against PostgreSQL syntax.
3. **Sync vs. Async Boundaries:** FastAPI routes mix `def` (threadpool) and `async def`; `SessionLocal` is synchronous SQLAlchemy. Temporal activities and MCP tools must manage session lifecycles cleanly without cross-thread session sharing.
4. **LLM / External Service Unavailability:** Every AI, MCP client, Temporal, n8n, and SMTP integration must degrade gracefully and report explicit `unavailable` / `not_live_verified` states rather than blocking deterministic examination.

### Testing Strategy
- **Unit & Regression (`pytest`):** Every track adds isolated unit tests, RBAC/permission tests, tenant-isolation negative tests, idempotency tests, and adversarial failure/hallucination tests.
- **Integration (`TestClient` + Docker Compose):** Real HTTP tests against SQLite/Postgres, real MCP Streamable HTTP/SSE protocol tests, real Temporal `WorkflowEnvironment` / worker tests, and controlled SMTP (Mailpit/local sink) + n8n tests when containers run.
- **Frontend (`Vitest` + `Playwright` / `tsc --noEmit`):** Component/lib tests + E2E smoke flows for login, upload, audit run, findings, settings, and notifications.
- **Static & Security Gates:** `ruff check`, `mypy` / `tsc --noEmit`, `pip-audit`, `bandit` (installed in dev/CI).

### Recommended Execution Sequence & Estimated Complexity

| Phase | Track | Scope Summary | Complexity | Dependencies |
|---|---|---|---|---|
| **Phase 1** | **P0-A: Foundation** | Fix `FindingComment`, `CorrectionDraft`, `delete_audit`, `ai_settings`, desktop LC slot, security hardening, DB password reset tokens, Alembic alignment, Docker/Compose (API, Web, Postgres, Temporal, n8n, Mailpit), CI + frontend tests, reconcile docs | **High** | None (unblocks everything) |
| **Phase 2** | **P0-B: MCP Action & Client** | Permission policy, async workflow/action MCP tools, persisted `ApprovalRecord`, tenant/org consistency, outbound MCP client registry with allowlists & encrypted creds | **High** | Phase 1 (RBAC, fixed `CorrectionDraft`, async job status) |
| **Phase 3** | **P0-C: Notifications & Email** | Versioned event schemas, SMTP provider + SES/Resend/SendGrid interface, n8n retries & ack persistence, `NotificationPreference`, frontend Notifications UI & E2E test | **Medium–High** | Phase 1 (Docker n8n/SMTP test sink, secrets/config) |
| **Phase 4** | **P1-A: Temporal Workflows** | 10-stage workflow, heartbeats, durable `WAITING_FOR_APPROVAL` signal/resume, failure alerts, workflow observability API & UI | **High** | Phase 1, 2, 3 |
| **Phase 5** | **P1-B & P1-C: Model Gateway & Independent Verification** | Unified `ModelGateway`, `ModelRouter`, circuit breaker, cost/token observability, `AiConfiguration` 5-provider UI, 5-layer independent verifier pipeline + critic | **High** | Phase 1, 4 |
| **Phase 6** | **P1-D: Evidence Traceability Graph** | Relational graph query API over audit/doc/field/rule/finding/verifier/approval nodes & edges, interactive frontend graph explorer | **Medium** | Phase 1, 5 |
| **Phase 7** | **P2-A, P2-B, P2-C: RAG, Replay & Eval Lab** | `pgvector` versioned regulatory RAG, document v2+ upload/diff/impact & audit replay, `dataset_engineering` Evaluation Lab + human feedback UI | **High** | Phase 1, 5, 6 |
