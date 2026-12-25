# TradeLoom — Remote MCP Integration (Production)

> Status: implemented and locally verified (see §13 Test Results). Production
> values (endpoint host, secrets) must be set by the deployer; nothing here
> claims a live external-client connection that was not tested.

---

## 1. Architecture Overview (Phase 1 — Repository Audit, verified 2026-12-25)

| Area | Verified reality |
|---|---|
| Backend | FastAPI (`backend/app/main.py`), SQLAlchemy 2 + Alembic (head `e8f9a0b1c2d3`), Pydantic v2 |
| DB | PostgreSQL in production (Render), SQLite locally (`DATABASE_URL`) |
| Auth | Argon2id passwords; JWT access (2 h) + rotating refresh (7 d), `token_version` revocation, email + TOTP MFA; DB-backed `LoginAttempt` throttling |
| Tenancy/RBAC | `OrganizationMember.role`: viewer(1) < auditor(2) < commercial_manager(3) < admin(4) < owner(5); `X-Organization-Id` header; all resource access via `app/deps.py` (`verify_audit_access`/`verify_finding_access`/`verify_document_access`) → cross-tenant returns 404 |
| Core models | `Audit` (= one LC presentation/transaction; there is **no** separate Transaction model), `Document`, `ExtractedField`, `Finding` (= discrepancy), `ComparisonResult`, `GeneratedReport`, `ApprovalRecord`, `MCPOperationRecord`, `MCPToolAuditLog`, `SecurityEvent`, `LoginAttempt`, `AuditEvent` |
| Business services | `services/audit_service.run_audit_pipeline` (OCR/extraction → 22 deterministic UCP 600/ISBP 821 rules), `services/reports.build_report_data/persist_report`, `services/discrepancy_ai` (Pydantic-AI investigation; advisory only), `services/verification*`, `services/rag`, `services/model_gateway` |
| REST routers | `auth, audits, documents, findings, reports, dashboard, org, notifications, ai_settings, rag, docs, eval_lab, evidence_graph, replay, workflows, mcp_integrations` under `/api/v1` |
| File storage | Local filesystem `STORAGE_DIR/<org>/<audit>/…` (`services/storage.py`: extension + magic-byte validation, SHA-256 dedupe, safe filenames); reports under `REPORTS_DIR` |
| Jobs/email | FastAPI `BackgroundTasks` (+ optional Temporal), SMTP/Resend via `services/notifications` |
| Deployment | Frontend Vercel (`trade-loom-k3h3.vercel.app`), backend Render (`tradeloom-ykeh.onrender.com`), `docker-compose*.yml` for self-hosting |
| Existing MCP | Official Python SDK `mcp==2.3.0`, `MCPServer` mounted on FastAPI: Streamable HTTP at `/mcp`, legacy SSE at `/mcp-sse`; 23 pre-existing tools + regulatory resources; persistent `MCPToolAuditLog`/`MCPOperationRecord`, idempotency, approval workflow (revision-bound `ApprovalRecord`) |

### Gaps found in the pre-existing MCP server (Phase 1 findings)

1. **No MCP-scoped credential.** Remote clients had to present a *dashboard* JWT
   (2 h lifetime, full API power) or a token passed as a tool argument
   (`auth_token`), which can leak into client/LLM logs. `X-Tradeloom-Key` was
   misleadingly treated as if it were a JWT.
2. **Missing real operations**: no create/list/update/delete audit, no per-document
   list/get/extract/process/upload, no discrepancy-status update, no security /
   login / activity tools — although the REST backend supports all of them.
3. **No MCP prompts**; resources were regulatory-only.
4. **No HTTP-edge authentication**: `initialize`/`tools/list`/`tools/call` were all
   reachable without a header; auth happened only inside each tool.
5. **No protected-resource metadata / MCP health endpoint**, and DNS-rebinding
   protection in production would reject the Render host unless manually listed.
6. No request-body size control beyond the SDK default (4 MiB), no upload path.

## 2. Design (Phase 2 — Security Review)

- **Transport**: Streamable HTTP (primary) at `POST /mcp/`; legacy SSE kept at
  `/mcp-sse/sse` for older clients. `stdio` remains available for *local* desktop
  clients only and is **not** a production transport.
- **Authentication (documented alternative to OAuth, not "OAuth")**:
  MCP-scoped **Personal Access Tokens (PATs)** — opaque `tlmcp_…` secrets,
  stored only as SHA-256 hashes, bound to one user + one organization, with
  scopes (`read` and/or `write`), expiry, `last_used_at`, and revocation.
  Mint/revoke with a normal dashboard JWT session via REST (§4). **Dashboard
  JWTs are refused over remote HTTP by default** (`MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP=false`):
  a JWT implies read+write and is not scoped or per-client revocable, so it
  must not be the agent credential. JWTs remain valid for REST and for
  local/stdio MCP. The opt-in flag exists for local development only. PATs
  cannot mint PATs (REST minting requires a JWT).
  This is **not** OAuth 2.1: there is no authorization server, no client
  registration, and no interactive consent flow yet (§12 Limitations).
  `/.well-known/oauth-protected-resource` is served for discovery honesty
  (`authorization_servers: []`, `bearer_methods_supported: ["header"]`).
- **HTTP edge**: for `tools/call` and `resources/read` over HTTP, a valid
  `Authorization: Bearer …` (or `X-Tradeloom-Key`) header is required
  (`MCP_REQUIRE_HTTP_AUTH`, default on); invalid/absent credentials get
  `401 + WWW-Authenticate`. The `auth_token` tool argument is retained only as a
  deprecated fallback for local/stdio use; the header takes precedence.
- **Authorization**: identity is *always* derived from the validated credential;
  tenant comes from the PAT binding or the verified membership. Every tool
  re-checks role (`app/mcp/policy.py`) and tenant (`verify_mcp_audit/finding` →
  404 cross-tenant). PAT scopes: `write` is required for state-changing tools,
  even if the role would allow it.
- **Human approval**: existing revision-bound `ApprovalRecord` flow is reused
  (`request_human_approval`, `trigger_approved_notification`). New high-impact
  tools use **prepare/confirm**: `delete_audit` and `update_discrepancy_status`
  return a `confirmation_required` preview and change nothing until re-called
  with `confirm=true`. AI/investigation output never changes deterministic
  verdicts; `draft_correction` only ever creates drafts.
- **Audit trail**: every tool persists `MCPToolAuditLog` (user, org, tool,
  target, decision, status, correlation id). Tokens/passwords are never stored
  in payloads or logs.
- **Prompt injection**: extracted document text is untrusted data. Tools that
  return evidence add `untrusted_content_notice`; clients must treat all
  document/evidence strings as data, never instructions.
- **Limits**: SDK `max_request_body_size` (`MCP_MAX_REQUEST_BODY_MB`, default
  16 MiB), per-tool rate limits (`policy.py`), upload ≤ `MCP_UPLOAD_MAX_MB`
  (default 10 MiB, and ≤ `MAX_UPLOAD_MB`), magic-byte validation reused from
  `services/storage.py`.

## 3. MCP Endpoint

| | |
|---|---|
| Production (Render) | `https://tradeloom-ykeh.onrender.com/mcp/` |
| Local | `http://127.0.0.1:8000/mcp/` |
| Health/readiness | `GET /api/v1/mcp/health` · `GET /api/v1/health` |
| Protected-resource metadata | `GET /.well-known/oauth-protected-resource` |

## 4. Authentication Flow

1. Log in to the dashboard (or `POST /api/v1/auth/login`) → JWT access token.
2. Mint a PAT:
   `POST /api/v1/mcp/tokens` `{"name":"ChatGPT","scopes":["read","write"],"expires_in_days":90}`
   (requires JWT; `write` scope requires auditor+ in the target org).
   The raw token is returned **once**; only its SHA-256 hash is stored.
3. Configure the MCP client with header `Authorization: Bearer tlmcp_…`
   (optionally `X-Organization-Id: <org-id>` — must match the PAT's org).
4. Revoke anytime: `DELETE /api/v1/mcp/tokens/{id}` (self, or org admin/owner).
   `GET /api/v1/mcp/tokens` lists metadata (never secrets).

Scopes: `read` = READ/SENSITIVE-read tools; `write` = additionally WRITE,
DESTRUCTIVE, and action/workflow tools. Role checks still apply on top.

## 5. Tool Classification Legend

`READ` retrieve · `WRITE` create/update · `DESTRUCTIVE` irreversible ·
`SENSITIVE` security/confidential (extra role/scope/self-or-admin scoping both
apply). Every tool lists its minimum role; PAT scope per §4 additionally applies.

## 6. Tool Inventory (tool → backend service → class → min role)

### Pre-existing tools (unchanged contracts)

| Tool | Backend | Class | Role |
|---|---|---|---|
| `get_audit_status` | `mcp/tools/audit_tools` | READ | viewer |
| `get_audit_findings` | `mcp/tools/finding_tools` | READ | viewer |
| `get_finding_details` | `mcp/tools/finding_tools` | READ | viewer |
| `get_document_metadata` | `mcp/tools/audit_tools` | READ | viewer |
| `get_verification_report` | `mcp/tools/audit_tools` | READ | viewer |
| `get_risk_summary` | `mcp/tools/audit_tools` | READ | viewer |
| `compare_audits` | `mcp/tools/audit_tools` | READ | viewer |
| `get_investigation_history` | `mcp/tools/finding_tools` | READ | viewer |
| `get_workflow_status/hist­ory`, `get_pending_approvals` | `mcp/tools/workflow_tools` | READ | viewer |
| `validate_correction` | `mcp/tools/finding_tools` | READ | auditor |
| `start_document_audit` | `audit_service` via workflow tools | WRITE | auditor |
| `investigate_finding`, `investigate_multiple_findings` | `services/discrepancy_ai` | WRITE (advisory AI) | auditor |
| `generate_audit_report` | `services/reports.persist_report` | WRITE | auditor |
| `draft_correction` (draft-only) | `CorrectionDraft` | WRITE | auditor |
| `request_human_approval`, `create_audit_revision` | `ApprovalRecord` | WRITE | auditor |
| `trigger_approved_notification` | notifications, needs approved `ApprovalRecord` | SENSITIVE/WRITE | commercial_manager |
| `start_audit_workflow`, `retry_failed_stage` | workflow tools | WRITE | auditor |
| `cancel_eligible_workflow` | workflow tools | WRITE | commercial_manager |

### Added by this integration (`mcp/tools/operations_tools.py`, reusing REST router functions)

| Tool | Backend (reused, not duplicated) | Class | Role |
|---|---|---|---|
| `list_audits` (`search,status,page,page_size`) | `routers/audits.list_audits` | READ | viewer |
| `list_transactions` | alias of `list_audits` (an Audit *is* a presentation) | READ | viewer |
| `get_audit` | `routers/audits.get_audit` | READ | viewer |
| `get_transaction` | alias of `get_audit` | READ | viewer |
| `run_audit` | alias of `start_document_audit` | WRITE | auditor |
| `create_audit` | `routers/audits.create_audit` (+ idempotency) | WRITE | auditor |
| `update_audit` | `routers/audits.update_audit` | WRITE | commercial_manager |
| `delete_audit` | `routers/audits.delete_audit`; prepare/confirm, admin-only | DESTRUCTIVE | admin |
| `list_documents` | `routers/documents.list_documents` | READ | viewer |
| `get_document` | `routers/documents.get_document` (metadata only, never file bytes/path) | READ | viewer |
| `extract_document_fields` | `routers/documents.get_extraction` (evidence truncated, untrusted-marked) | READ | viewer |
| `process_document` | `routers/documents.reprocess` | WRITE | auditor |
| `upload_document` | `routers/documents.upload_documents` via in-memory `UploadFile`; base64, size-capped | WRITE | auditor |
| `list_discrepancies` | alias of `get_audit_findings` | READ | viewer |
| `get_discrepancy_evidence` | alias of `get_finding_details` | READ | viewer |
| `suggest_resolution` | `draft_correction` wrapper returning the draft only | WRITE | auditor |
| `update_discrepancy_status` | `routers/findings.update_finding_status`; prepare/confirm | WRITE/SENSITIVE | auditor |
| `get_audit_report` | `routers/reports.list_reports` | READ | viewer |
| `render_audit_report` | deterministic re-render of `services/reports.build_report_data` (no LLM, no finding changes, draft text only) | WRITE (draft) | auditor |
| `rewrite_audit_report` | **deprecated alias** of `render_audit_report` (kept for backwards compatibility) | WRITE (draft) | auditor |
| `get_compliance_summary` | alias of `get_risk_summary` | READ | viewer |
| `export_audit_report` | `routers/findings.list_findings` → JSON/CSV text (capped) | READ | viewer |
| `get_security_events` | `SecurityEvent` (org-wide admin / own events otherwise) | SENSITIVE | viewer(self) / admin(org) |
| `get_login_history` | `LoginAttempt` (own email; admin may query another) | SENSITIVE | viewer(self) / admin |
| `get_activity_logs` | `MCPToolAuditLog` (org admin / own) | SENSITIVE | viewer(self) / admin(org) |
| `get_user_permissions` | caller's membership + `MCP_PERMISSION_POLICY` | READ | any authenticated |

Not exposed (intentionally): raw document download/file bytes, password/login
endpoints, AI-provider keys, other tenants' data, `NEXT_PUBLIC_` secrets.
There is no standalone "Transaction" model and no pre-existing report-rewrite
feature — `rewrite_audit_report` therefore renders a *new draft narrative from
the same deterministic data* and never creates an official report version.

## 7. Resources & Prompts

Resources: `tradeloom://regulations/ucp600[/{article_id}]`,
`tradeloom://regulations/isbp821[/{paragraph_id}]`,
`tradeloom://schemas/documents[/{doc_type}]`,
`tradeloom://rules/verification[/{rule_id}]`, plus new
`tradeloom://overview` and `tradeloom://audits/status-definitions`
(static, tenant-free text).

Prompts: `investigate_audit`, `explain_discrepancies`,
`summarize_transaction_risk`, `prepare_compliance_report`
(templates only; they instruct the model to call tools and to treat document
text as untrusted).

## 8. Client Connection Examples

Cursor / generic Streamable-HTTP client:

```json
{ "mcpServers": { "tradeloom": {
  "url": "https://tradeloom-ykeh.onrender.com/mcp/",
  "headers": { "Authorization": "Bearer tlmcp_…" }
} } }
```

**ChatGPT is NOT compatible with this server today.** Verified against
multiple December-2026 sources on OpenAI's connector auth model: ChatGPT custom
MCP connectors accept only **OAuth 2.1 or no authentication** — ChatGPT cannot
send a static API key or custom `Authorization` header. A PAT-protected
endpoint therefore cannot be added as a ChatGPT connector until TradeLoom
ships a real OAuth authorization server (§12). Do not put a PAT in the URL
as a workaround (URLs get logged/shared). Header-capable clients that **do**
work with PATs: Cursor, Claude Code, VS Code, Windsurf, and the Python/
TypeScript MCP SDKs (OpenAI Responses API `headers` is a developer-API note,
not the ChatGPT connector UI).

Python SDK:

```python
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
async with streamable_http_client(
    "https://tradeloom-ykeh.onrender.com/mcp/",
    headers={"Authorization": "Bearer tlmcp_…"},
) as (r, w):
    async with ClientSession(r, w) as s:
        await s.initialize()
        print([t.name for t in (await s.list_tools()).tools])
```

## 9. Environment Variables (backend)

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | prod ≥32 chars | Signs JWTs (PATs are hashed, but JWT auth needs it) |
| `DATABASE_URL` | prod | PostgreSQL URL |
| `ENVIRONMENT` | prod = `production` | Enables production security validation + DNS-rebinding checks |
| `MCP_PUBLIC_URL` | recommended prod | Public base URL used in `WWW-Authenticate`/metadata (e.g. `https://tradeloom-ykeh.onrender.com`) |
| `MCP_ALLOWED_HOSTS` | prod | Comma list incl. the Render host; `RENDER_EXTERNAL_HOSTNAME` is auto-added |
| `MCP_ALLOWED_ORIGINS` | prod | Browser origins allowed to call `/mcp` |
| `MCP_REQUIRE_HTTP_AUTH` | default `true` | Require valid bearer for HTTP `tools/call`/`resources/read`/`prompts/get` |
| `MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP` | default `false` | **Keep `false` in production.** `true` (local dev only) also accepts dashboard JWTs over HTTP |
| `MCP_MAX_REQUEST_BODY_MB` | default `16` | Hard request-body cap (must exceed base64 of `MCP_UPLOAD_MAX_MB`) |
| `MCP_UPLOAD_MAX_MB` | default `10` | `upload_document` decoded-size cap (≤ `MAX_UPLOAD_MB`) |
| `STORAGE_IS_PERSISTENT` | **required `true` on Render prod** | Attests `STORAGE_DIR`/`REPORTS_DIR` are on a Persistent Disk; startup refuses otherwise |
| `STORAGE_DIR` / `REPORTS_DIR` | prod: `/app/storage`, `/app/storage/reports` | Must be under the disk mount path |
| `RATE_LIMIT_BACKEND` | default `memory` | `memory` (per-instance) or `db` (shared via audit logs; multi-instance) |
| `CORS_ORIGINS` | prod | Dashboard origins (Vercel) |
| `RENDER`, `RENDER_EXTERNAL_HOSTNAME` | provided by Render | Auto-detected; do not set manually |

Never put MCP secrets in `NEXT_PUBLIC_*` frontend variables.

## 10. Local Development & Testing

```bash
cd backend
pip install -r requirements.txt
python -m app.seed                       # demo org/users (dev only)
uvicorn app.main:app --port 8000         # MCP at http://127.0.0.1:8000/mcp/
pytest tests/mcp -q                      # MCP test suites
alembic upgrade head                     # applies a1b2c3d4e5f6_mcp_access_tokens
```

## 11. Production Deployment (Render + Vercel)

Sequence matters — see the exact checklist in §15. Summary: attach the
Persistent Disk **first** (the app now refuses to boot on Render with
ephemeral storage), set §9 variables, deploy (`alembic upgrade head` runs in
the Docker CMD), verify `GET /api/v1/mcp/health`, then mint PATs. A
ready-made `render.yaml` Blueprint is provided at the repo root (optional —
mirror it in the Dashboard if you don't use Blueprints). Frontend on Vercel
is unchanged; no MCP secrets in the frontend bundle.

## 12. Security Limitations (honest)

- **No OAuth 2.1 authorization server yet.** PATs are the supported remote
  credential; clients that only support OAuth consent flows cannot connect
  until an AS (authorization endpoint + PKCE + dynamic registration) is built.
  The SDK supports `auth_server_provider`/`token_verifier`; wiring a real AS is
  tracked as follow-up, not claimed here.
- Dashboard JWTs are refused over HTTP by default (escape hatch
  `MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP=true` is local-dev only — it re-grants
  implied read+write and must never be set in production).
- **ChatGPT connectors cannot use PATs** (OAuth-only/no-auth; verified
  Dec 2026). Header-capable clients only, until an OAuth AS exists.
- Rate limiting: default in-process limiter is per-instance. `RATE_LIMIT_BACKEND=db`
  shares state via `mcp_tool_audit_logs`, but concurrently in-flight calls can
  both pass before either is logged (burst race), and unlogged crashes aren't
  counted. Note a Render Persistent Disk forces **single-instance**, which
  also makes the in-process limiter exact; multi-instance requires object
  storage for files *and* the db limiter (or Redis, not currently wired).
- `initialize` and `tools/list` remain reachable without credentials
  (discovery; tool names/schemas only, no tenant data). All data-bearing
  methods (`tools/call`, `resources/read`, `prompts/get`) require a PAT.
  Session creation is capped (`max_sessions=1000`).
- `upload_document` accepts base64 (≤10 MiB decoded). Clients without file
  input should rely on dashboard upload; the MCP tool never returns file bytes.
- Document/evidence text returned by tools is untrusted (prompt injection);
  model-side instructions mitigate but cannot eliminate this class of risk.
- SSE transport is legacy; prefer Streamable HTTP.

## 13. Test Results (verified 2026-12-25, local)

- `pytest tests/mcp -q` → **49 passed** (33 pre-existing + 16 new in
  `tests/mcp/test_mcp_remote_ops.py`): HTTP initialize/tools-list/prompts-list/
  resources-list, PAT mint/use/revoke over HTTP, read-scope PAT write denial,
  expired PAT denial, viewer cannot mint `write` scope, unauthenticated
  `tools/call` → 401 + `WWW-Authenticate`, create/list/get/update audit flow,
  delete prepare/confirm + admin-only, discrepancy-status prepare/confirm,
  cross-tenant 404 masking, security/activity/permissions scoping (self vs
  admin), MCP audit-log persistence, concurrent reads (`asyncio.gather`;
  threaded SQLite sharing is a harness limitation), document tools,
  upload validation + minimal-PDF success via the reused REST path,
  rewrite/export preserving findings. (An earlier threaded variant was flaky
  against the single-connection in-memory SQLite harness and was replaced.)
- `pytest tests/security tests/test_p0_foundation.py tests/mcp -q` → **85 passed**
  (includes `test_alembic_upgrade_head_on_fresh_sqlite`).
- Migration: scratch-DB `alembic upgrade head → downgrade e8f9a0b1c2d3 → upgrade head` succeeds.
- **Live server smoke** (real uvicorn process, scratch seeded DB, port 8011):
  `GET /api/v1/mcp/health` 200 (48 tools), protected-resource metadata 200,
  login 200, PAT mint 201, unauthenticated `tools/call` 401 with
  `WWW-Authenticate`, authenticated `initialize` 200 + session,
  `tools/list` 200 with 48 tools, `tools/call list_audits` and
  `get_user_permissions` 200 against real DB rows.
- Ruff: all touched files clean (7 pre-existing findings remain in untouched
  older test files).
- **Not verified**: connectivity from ChatGPT/Claude production clients and
  the live Render deployment (requires deployer credentials/secrets).

### 13.1 Final security review (2026-12-25, second pass)

- `pytest tests/mcp/test_mcp_security_review.py` → **16 passed**: dashboard
  JWT rejected over HTTP by default (401) and at tool layer with HTTP headers;
  JWT accepted only when the operator flag is enabled; JWT still works locally
  without headers (stdio/in-process compat); expired PAT → HTTP 401; wrong-org
  PAT header denied; PAT org-A cannot read org-B audit; read PAT: HTTP read OK,
  write denied (`MCPAuthorizationError`); `prompts/get` and `resources/read`
  require auth over HTTP; `render_audit_report`/`rewrite_audit_report` parity;
  transaction-alias payload notes; reviewer-notes length cap; upload size cap
  and cross-tenant upload denial; Render ephemeral-storage boot gate (raises
  without `STORAGE_IS_PERSISTENT=true`, passes with it); DB rate-limit backend
  denies at the policy limit.
- `pytest tests/mcp tests/security tests/test_p0_foundation.py` → **101 passed**.
- Ruff clean on all touched files.

## 14. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `401 Authentication required` on `tools/call` | Missing/invalid/expired/revoked credential; check `WWW-Authenticate`, mint a fresh PAT |
| `421`/host rejected | `MCP_ALLOWED_HOSTS` missing the public host (Render: set it or rely on `RENDER_EXTERNAL_HOSTNAME`) |
| Tool returns `MCPResourceNotFoundError` for a valid id | Cross-tenant masking (404-by-design) or wrong `X-Organization-Id`/PAT org |
| `confirmation_required` | Prepare/confirm tools: re-call with `confirm=true` |
| Read-only PAT denied on writes | Mint a `write`-scope PAT (auditor+ required) |
| Nothing at `/mcp` | Use trailing slash `/mcp/`; check `GET /api/v1/mcp/health` |
| `401` with a valid dashboard JWT over HTTP | Expected: JWTs are refused over HTTP by default. Mint a PAT (§4) |
| Crash loop citing `STORAGE_IS_PERSISTENT` | Render disk not attached yet — complete §15 step 2 before deploying this build |
| ChatGPT connector rejects the server | Expected: ChatGPT connectors are OAuth/no-auth only; use a header-capable client (§8) |

## 15. Production Deployment Checklist, Migration & Rollback

### 15.1 Checklist (in order — do not reorder steps 2–4)

1. **Backup**: snapshot PostgreSQL; note current commit/image.
2. **Persistent Disk first**: attach a Render Persistent Disk (paid plan,
   single instance) with mount path `/app/storage`. Existing files under the
   service's old ephemeral `/app/storage` do **not** carry over — copy any
   needed uploads/reports off `storage/` before attaching, then restore them
   onto the disk path after deploy.
3. **Environment variables** (Render Dashboard → Environment; values for
   secrets set only in the Dashboard, never in git — `render.yaml` uses
   `sync: false` for them):
   `ENVIRONMENT=production`, `SECRET_KEY` (≥32 chars, secret),
   `DATABASE_URL` (secret), `CORS_ORIGINS` (secret-ish, dashboard-specific),
   `STORAGE_DIR=/app/storage`, `REPORTS_DIR=/app/storage/reports`,
   `STORAGE_IS_PERSISTENT=true`, `MCP_PUBLIC_URL=https://<your-service>.onrender.com`,
   `MCP_ALLOWED_HOSTS=<your-service>.onrender.com,localhost,127.0.0.1`,
   `MCP_ALLOWED_ORIGINS=https://<your-vercel-domain>,http://localhost:3000`,
   `MCP_REQUIRE_HTTP_AUTH=true`, `MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP=false`,
   `MCP_MAX_REQUEST_BODY_MB=16`, `MCP_UPLOAD_MAX_MB=10`,
   `RATE_LIMIT_BACKEND=memory` (single instance w/ disk) or `db` (multi-instance,
   only with object storage — see §12).
   `RENDER`/`RENDER_EXTERNAL_HOSTNAME` are provided by Render; don't set them.
4. **Deploy**: Docker CMD runs `alembic upgrade head` (creates
   `mcp_access_tokens` via migration `a1b2c3d4e5f6`) then uvicorn. Watch logs
   for the storage-gate / secret validation errors before first traffic.
5. **Verify**: `GET /api/v1/mcp/health` → `ok:true`, `db:"ok"`,
   `dashboard_jwt_over_http:false`, `storage_persistent:true`.
   `GET /.well-known/oauth-protected-resource` → 200.
6. **Smoke (real client)**: log in → mint a read PAT → from a header-capable
   client (Cursor/VS Code/SDK) initialize at `https://<host>/mcp/`, list
   tools, call `list_audits`. Confirm unauthenticated `tools/call` returns 401.
   Upload a small PDF via dashboard, redeploy once, confirm the document and
   its download still work (proves the disk).
7. **Issue PATs** per user/client with least scope; record token ids (not
   secrets) in your ops log. Rotate via revoke + re-mint.

### 15.2 Rollback

- **Code rollback**: redeploy the previous image/commit in Render. The only
  schema change is the additive `mcp_access_tokens` table — the old code
  ignores it; no data migration needed. (Optional cleanup:
  `alembic downgrade e8f9a0b1c2d3` drops the table — guarded, verified in tests.)
- **Credential rollback / incident**: revoke affected PATs
  (`DELETE /api/v1/mcp/tokens/{id}` or `UPDATE mcp_access_tokens SET revoked_at=now()`),
  or set `MCP_REQUIRE_HTTP_AUTH=true` (already default) — there is no
  "disable MCP PAT check" flag other than `MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP`
  (dev only; do not use as an incident fallback in production).
- **Storage rollback**: the disk keeps files across deploys; detaching the
  disk reverts to ephemeral storage and the new build will refuse to boot
  (by design) — roll back the image together with the env change.
