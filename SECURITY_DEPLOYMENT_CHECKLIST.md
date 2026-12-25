# TradeLoom — Security Deployment Checklist

_Release gates for production. Items marked ⛔ block release; items marked ⚠️ require explicit sign-off acknowledgment._

## Configuration & secrets
- ⛔ `ENVIRONMENT=production` (or `prod`/`staging`) — never `development` in production (dev-only behaviors: demo auto-seed, dev reset/verification tokens in responses).
- ⛔ `SECRET_KEY` set to a unique random value ≥32 chars (startup `validate_production_security()` will refuse to boot otherwise). Same for `N8N_WEBHOOK_SECRET` if `N8N_WEBHOOK_URL` is set.
- ⛔ `CORS_ORIGINS` contains only the real frontend origin(s) — no wildcards.
- ⛔ `TRUST_PROXY_HEADERS=true` **only** when a trusted reverse proxy in front strips/overwrites client `X-Forwarded-For`.
- ⚠️ `DATABASE_URL` uses a dedicated least-privilege DB user; credentials only via secret manager / env injection, never committed (`.env.example` contains placeholders only).
- ⚠️ TLS terminated in front of the app; HSTS activates automatically over HTTPS. Verify with an external scan after deploy.
- Run `alembic upgrade head` as part of release (adds MFA/token-version columns + `auth_tokens`, `login_attempts`, `security_events` tables + perf indexes). Existing sessions: pre-upgrade refresh tokens have no server row and will be rejected once → users re-login (expected, one-time).

## Identity & session gates
- ⛔ Demo credentials (`demo@tradeloom.app`) must not exist in production DBs (`SELECT count(*) FROM users WHERE email='demo@tradeloom.app'` → 0), or the account must be disabled/rotated by the operator.
- ⚠️ Confirm SMTP is configured (`EMAIL_ENABLED`, `SMTP_*`) if password-reset / verification emails must actually arrive — without it, reset tokens are only logger-emitted (dev) and users cannot self-serve resets.
- ⚠️ Decide the email-verification enforcement date (currently soft: login allowed unverified).
- Verify MFA enrollment path with a test account (Settings → Security → Enable MFA → confirm → re-login challenge).

## Infrastructure
- ⛔ Backend container runs non-root (`USER tradeloom` in Dockerfile). Keep it.
- ⚠️ Postgres binds to `127.0.0.1` only in `docker-compose.yml` — do not publish 5432 publicly.
- ⚠️ Storage volume (`backend_storage`) permissions: owned by the app user; never serve `STORAGE_DIR` via a static file server.
- ⚠️ Terminate TLS and redirect HTTP→HTTPS at the proxy; the app itself emits HSTS only over HTTPS requests.

## CI / release gates (`.github/workflows/ci.yml`)
- ⛔ Backend unit/security/adversarial/MCP suites pass (`pytest` in CI list).
- ⛔ `ruff check app` clean.
- ⛔ Bandit scan passes (justified `# nosec` annotations only — see `SECURITY_IMPLEMENTATION_REPORT.md`).
- ⛔ `pip-audit` passes with the single documented exception `CVE-2026-137940` (Pillow ImageMath; no fix published, feature unused, TIFF uploads rejected). Re-check monthly.
- ⛔ Gitleaks secret scan passes (`.gitleaks.toml` allowlists only synthetic test fixtures).
- ⛔ Alembic head verified on a fresh SQLite DB in CI.
- Frontend: typecheck + unit tests + production build pass.

## Incident response (summary — full playbook in `SECURITY_IMPLEMENTATION_REPORT.md` §IR)
- **Suspected account compromise:** force password reset (bumps token version, revokes refresh families), disable user (`is_active=false`) if needed, review `security_events`.
- **Leaked API keys (LLM/MCP):** rotate in Settings/provider dashboards; stored values are Fernet-encrypted — rotating `SECRET_KEY` requires re-saving provider keys (they become undecryptable).
- **JWT signing-key compromise:** rotate `SECRET_KEY` → all tokens invalid (users re-login; stored provider keys must be re-entered).
- **DB credential compromise:** rotate DB password, review `security_events` + audit logs for cross-tenant probes (404 spikes).
- **Malicious upload:** quarantine by audit, inspect extracted fields/`is_valid` flags, delete document version lineage, preserve evidence before deletion.
- **Restore verification:** restore backups to a scratch DB and run `alembic upgrade head` + smoke login at least quarterly — an untested backup is not a recovery mechanism.

## Post-deploy smoke (5 min)
1. `GET /api/v1/health` 200, security headers present (`curl -I`).
2. Login with a real account; confirm `Cache-Control: no-store` on auth responses.
3. Wrong-password ×11 from one IP → 429 expected.
4. Settings → Security activity shows the login events.
5. Upload a small valid PDF to a draft audit; confirm processing completes.
