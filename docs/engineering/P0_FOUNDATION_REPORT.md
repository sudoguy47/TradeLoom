# TradeLoom — Phase 1 (Track P0-A) Production Foundation Engineering Report

**Document:** `docs/engineering/P0_FOUNDATION_REPORT.md`  
**Phase:** Phase 1 — Track P0-A (Runtime, Schema, Security & Infrastructure Fixes)  
**Date:** 2026-12-15  

---

## 1. Status Summary

| Workstream | Status | Verification Summary |
|---|---|---|
| `FindingComment` & `CorrectionDraft` ORM/Router/UI alignment | **IMPLEMENTED & VERIFIED** | Verified via `pytest tests/test_p0_foundation.py` (`test_finding_comment_create_and_fetch`, `test_correction_draft_lifecycle_and_rbac`), `tsc --noEmit`, and `next build`. |
| `delete_audit()` cascade completeness | **IMPLEMENTED & VERIFIED** | Verified via `test_delete_audit_cascades_investigations_and_notifications` with `FindingInvestigation` and `NotificationLog` rows present. |
| AI settings RBAC & safe provider validation | **IMPLEMENTED & VERIFIED** | Verified via `test_ai_settings_rbac_and_safe_provider_validation` (`403` for viewer/auditor, `422` for unsupported DB provider, zero `AttributeError`). |
| Persisted single-use password reset tokens & secret enforcement | **IMPLEMENTED & VERIFIED** | Verified via `test_password_reset_persisted_single_use_and_no_log_leak` and `test_production_secret_validation`. |
| Alembic `env.py` fix + `c3e8b9d12f04` migration | **IMPLEMENTED & VERIFIED** | Verified via `alembic upgrade head` against a fresh SQLite DB (`test_alembic_upgrade_head_on_fresh_sqlite`). Postgres container execution **NOT LIVE-VERIFIED** (Docker unavailable on host). |
| Desktop native GUI canonical `"lc"` slot fix | **IMPLEMENTED & VERIFIED** | Verified `"letter_of_credit"` removed and canonical `"lc"` slot restored (`test_desktop_gui_uses_canonical_lc_slot`). Live GUI launch not run (`pywebview`/`tkinter` interactive). |
| MCP cross-org header consistency & transport security config | **IMPLEMENTED & VERIFIED** | `verify_mcp_audit`/`verify_mcp_finding` cross-org check verified via `test_mcp_expected_org_id_blocks_cross_org_mismatch`. `test_mcp_security.py` live-DB fixture still requires >=2 seeded orgs in `tradeloom.db`. |
| Docker / Docker Compose / Production override & CI workflow | **IMPLEMENTED BUT NOT LIVE-VERIFIED** | YAML & Dockerfile syntax checked via `test_deployment_manifests_valid`; container build/startup not run because `docker` is not installed on the local Windows host. |
| Backend Ruff lint, Pytest, Frontend TypeScript/Unit/Build gates | **IMPLEMENTED & VERIFIED** | `ruff check app` (`0` errors), `130 passed` across core backend suites, `tsc --noEmit` (`0` errors), `npm test` (`4 passed`), `npm run build` (`15/15` routes). |

---

## 2. What Changed

### A. ORM, Schema, Router & Frontend Consistency
1. **`FindingComment` ([models.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/models.py#L246-L254), [findings.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/findings.py)):**
   - Added `comment_type` (`String(40)`, default `"general"`) to `FindingComment`.
   - Fixed `add_comment` and `get_finding` to use `user_id=user.id`, validate `comment_type` against `{"general", "review", "dispute", "resolution", "evidence"}`, and serialize cleanly via `_serialize_comment`.
2. **`CorrectionDraft` ([models.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/models.py#L257-L273), [findings.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/findings.py), [types.ts](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/src/lib/types.ts), [audits/[id]/page.tsx](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/src/app/audits/%5Bid%5D/page.tsx)):**
   - Added `document_type` and `target_field` columns (default `""`) on `CorrectionDraft` and made both optional in `CorrectionCreate` (falling back to `finding.related_fields[0]` and `finding.actual_value` when omitted by the UI).
   - Fixed approval lifecycle: `"approve"` transitions `draft -> approved` and sets `approved_by = user.id`; `"reject"` transitions `draft -> rejected`; `POST /corrections/{id}/apply` requires `status == "approved"` (returning `409 Conflict` otherwise) before moving to `"applied"`.
   - Updated frontend `CorrectionDraft` type and UI chip handling (`approved` or `applied` -> `tone-ok`).
3. **`delete_audit()` Cascade ([audits.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/audits.py)):**
   - Added deletion of `FindingInvestigation` (by `finding_ids` and `audit_id`) and `NotificationLog` (by `audit_id`) prior to deleting `Finding` and `Audit` rows.

### B. Security, Auth, RBAC & MCP Hygiene
1. **Production Secret Validation ([config.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/config.py), [main.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/main.py)):**
   - Added `Settings.is_production` and `Settings.validate_production_security()` executed at FastAPI startup (`lifespan`): staging/production environments fail closed on default or `<32`-char `SECRET_KEY`, or default `N8N_WEBHOOK_SECRET` when `N8N_WEBHOOK_URL` is configured.
2. **Persisted Password Reset Tokens ([models.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/models.py), [auth.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/auth.py)):**
   - Replaced process-local `_reset_tokens` dict with `PasswordResetToken` DB table storing SHA-256 hashes only (`expires_at`, `used_at`, invalidating prior active tokens on re-issue).
   - Removed raw token `print(...)` to stdout; `dev_reset_token` is returned only when `ENVIRONMENT == "development"`.
3. **AI Settings RBAC & Safe Provider Validation ([ai_settings.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/ai_settings.py), [settings/page.tsx](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/src/app/settings/page.tsx)):**
   - Restricted `GET /api/v1/org/ai-settings` to `min_rank=4` (Admin/Owner) and skipped unnecessary `/org/ai-settings` fetch in the UI when `!isAdmin`.
   - Replaced dynamic `getattr(rec, f"{provider}_api_key_enc")` with explicit column maps (`_PROVIDER_KEY_COLUMN`, `_PROVIDER_MODEL_COLUMN`), rejecting unsupported DB-persisted providers with `422`.
4. **MCP Org-Context Consistency & Transport Security ([mcp/auth.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/auth.py), [mcp/transport.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/transport.py), [audit_tools.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/audit_tools.py), [finding_tools.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/finding_tools.py)):**
   - Added `expected_org_id` cross-check in `verify_mcp_audit` and `verify_mcp_finding`, enforced across all 5 MCP tools.
   - Replaced hardcoded `allowed_hosts=["*"]` with configurable `MCP_ENABLE_DNS_REBINDING_PROTECTION`, `MCP_ALLOWED_HOSTS`, and `MCP_ALLOWED_ORIGINS` (enabled automatically in staging/production).
5. **Desktop Native GUI Slot Fix ([desktop/tradeloom_native_gui.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/desktop/tradeloom_native_gui.py)):**
   - Changed `"letter_of_credit"` -> `"lc"` across slot and widget mappings so `heuristic_extract("lc", pages)` invokes `LCExtractor` and LC compliance rules execute.

### C. Database Migrations, Deployment, CI & Docs
- **Alembic Fix & Migration:** Fixed [backend/alembic/env.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/alembic/env.py) to ignore the placeholder `driver://...` string in `alembic.ini` and prioritize `os.environ["DATABASE_URL"]` / `settings.DATABASE_URL`. Added [c3e8b9d12f04_p0_foundation_schema_alignment.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/alembic/versions/c3e8b9d12f04_p0_foundation_schema_alignment.py) and updated `_ensure_legacy_columns()` in [database.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/database.py).
- **Docker & CI:** Added backend/frontend `Dockerfile`s & `.dockerignore`s, `docker-compose.yml`, `docker-compose.prod.yml`, updated `.env.example` / `backend/.env.example`, and `.github/workflows/ci.yml`.
- **Lint & Doc Reconciliation:** Fixed all 21 Ruff lint errors in `backend/app/`, updated [backend/tests/test_docs.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/tests/test_docs.py) team assertion to match single-founder `DEFAULT_TEAM_MEMBERS`, and reconciled [README.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/README.md), [CURRENT_ARCHITECTURE.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/CURRENT_ARCHITECTURE.md), [docs/MCP_SERVER.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docs/MCP_SERVER.md), and [desktop/README.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/desktop/README.md).

---

## 3. Files Created & Modified

### Created
- [backend/alembic/versions/c3e8b9d12f04_p0_foundation_schema_alignment.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/alembic/versions/c3e8b9d12f04_p0_foundation_schema_alignment.py)
- [backend/tests/test_p0_foundation.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/tests/test_p0_foundation.py)
- [backend/Dockerfile](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/Dockerfile) & [backend/.dockerignore](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/.dockerignore)
- [frontend/Dockerfile](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/Dockerfile) & [frontend/.dockerignore](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/.dockerignore)
- [frontend/tests/api.test.ts](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/tests/api.test.ts) & [frontend/e2e/smoke.spec.ts](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/frontend/e2e/smoke.spec.ts)
- [docker-compose.yml](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docker-compose.yml), [docker-compose.prod.yml](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docker-compose.prod.yml), [.env.example](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/.env.example)
- [.github/workflows/ci.yml](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/.github/workflows/ci.yml)
- [docs/engineering/P0_FOUNDATION_REPORT.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docs/engineering/P0_FOUNDATION_REPORT.md)

### Modified
- Backend: `backend/app/{config.py,models.py,database.py,main.py}`, `backend/app/routers/{findings.py,audits.py,ai_settings.py,auth.py,docs.py,notifications.py}`, `backend/app/services/temporal/{activities.py,workflows.py}`, `backend/app/mcp/{auth.py,transport.py,resources/regulatory.py,resources/rules.py,resources/schemas.py,tools/audit_tools.py,tools/finding_tools.py}`, `backend/alembic/env.py`, `backend/pyproject.toml`, `backend/.env.example`, `backend/tests/test_docs.py`
- Frontend: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/src/lib/types.ts`, `frontend/src/app/audits/[id]/page.tsx`, `frontend/src/app/settings/page.tsx`
- Desktop & Docs: `desktop/tradeloom_native_gui.py`, `desktop/README.md`, `README.md`, `CURRENT_ARCHITECTURE.md`, `docs/MCP_SERVER.md`

---

## 4. Verification Evidence (Observed Test Runs After Final Code Edits)

1. **Backend Lint (`ruff check app`):**
   - Result: **`All checks passed!`** (`0` errors, exit code `0`).
2. **Backend Core + P0-A Suite:**
   - Command: `.venv\Scripts\python.exe -m pytest tests/unit tests/security tests/ai tests/ocr tests/test_docs.py tests/test_multi_llm.py tests/test_rag.py tests/automation/test_n8n_notifications.py tests/adversarial tests/test_p0_foundation.py -q --tb=short`
   - Result: **`130 passed, 5 warnings in 106.23s`** (exit code `0`). Includes `alembic upgrade head` against a fresh SQLite DB.
3. **Backend MCP Suite:**
   - Command: `.venv\Scripts\python.exe -m pytest tests/mcp -q --tb=short`
   - Result: **`24 passed, 2 errors in 6.74s`**. Both setup errors are in `tests/mcp/test_mcp_security.py` (`AssertionError: Need at least two organizations in test DB`) because that pre-existing test queries the live `SessionLocal()` DB directly instead of an isolated two-org fixture (to be isolated in Phase 2 / P0-B).
4. **Frontend Typecheck, Unit Tests & Production Build:**
   - `npm run typecheck` (`tsc --noEmit`): **Passed (`0` errors)**.
   - `npm test` (`node --test tests/*.test.ts`): **`4 passed, 0 failed`** (`682ms`).
   - `npm run build` (`next build`): **Passed (`exit code 0`, `15/15` routes compiled)**.

---

## 5. Known Limitations & Remaining Tasks
- **Docker / Postgres / Temporal Live Startup:** `docker` is not installed on the local Windows environment, so `docker compose up --build` and PostgreSQL container execution remain **IMPLEMENTED BUT NOT LIVE-VERIFIED**.
- **Security Scanners (`bandit`, `pip-audit`) & Playwright CLI:** Wired in `.github/workflows/ci.yml`, but `bandit`, `pip-audit`, and `@playwright/test` are not installed in the local virtualenvs.
- **Process-Local Sliding-Window Rate Limiter:** `backend/app/deps.py` still uses in-memory `_buckets`; multi-worker deployments will need Redis or DB-backed rate limiting in a later hardening pass.
- **Next Phase (Phase 2 — Track P0-B):** Isolate `tests/mcp/` onto test fixtures, build centralized MCP permission policy matrix, async action/workflow MCP tools, persisted `ApprovalRecord`, and outbound MCP client registry.
