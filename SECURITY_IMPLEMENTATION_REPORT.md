# TradeLoom — Security Implementation Report

_Companion to `SECURITY_AUDIT_REPORT.md` (findings C-1…L-3 referenced as F-IDs below)._

## Implemented & tested

| Finding | Fix | Primary files |
|---|---|---|
| C-1 demo auto-seed | Lifespan seeds only when `ENVIRONMENT ∈ {development, local, test}` (`_should_auto_seed`); production/staging never auto-create the known demo owner | `app/main.py` |
| C-2 irrevocable JWTs | Per-user `token_version` claim (`tv`) checked in `get_current_user`, `get_optional_user`, and MCP auth; bumped on password change/reset and refresh-reuse | `security.py`, `deps.py`, `mcp/auth.py`, `models.py`, migration `e8f9a0b1c2d3` |
| H-1 refresh reuse | DB-backed single-use refresh tokens (`auth_tokens`, SHA-256 hashed, family-linked): rotation on every refresh, reuse → family revoke + token-version bump; logout revokes presented token/family | `routers/auth.py`, `models.AuthToken` |
| H-2 password hashing | Argon2id (m=64MiB, t=3, p=1) for new hashes; legacy PBKDF2 verifies and is transparently rehashed on login (`needs_rehash`) | `security.py` (+ `argon2-cffi` dep) |
| H-3 login throttling | DB-backed `LoginAttempt` tracking: ≥10 failures/(email,IP) or ≥30 failures/email per 15 min → 429; generic errors preserved; `TRUST_PROXY_HEADERS` gate for X-Forwarded-For | `routers/auth.py`, `models.LoginAttempt`, `config.py` |
| H-4 reset emails | Forgot-password now actually sends mail via the existing SMTP provider (best-effort, never breaks the response); reset sends a change notification; sessions revoked on reset | `routers/auth.py` |
| H-5 MFA | TOTP enrollment (Fernet-encrypted secret, otpauth URI), confirm, disable (password + code), 8 hashed single-use recovery codes; login returns a 5-min challenge token only — no bypass path; login page second-factor step; Settings UI (enroll/confirm/disable + recovery-code display) | `routers/auth.py`, `pyotp`, `frontend login/settings`, `lib/auth.tsx` |
| H-6 (partial) | Email verification tokens (hashed, single-use, 24h) at register/resend (rate-limited); `email_verified` exposed in user payload. Login intentionally **not** hard-blocked (soft migration for existing accounts) | `routers/auth.py`, `models.User.email_verified_at` |
| M-1 headers | `SecurityHeadersMiddleware`: nosniff, DENY framing, referrer-policy, permissions-policy, API-scoped CSP (`default-src 'none'`), no-store on auth, HSTS over HTTPS only | `app/main.py` |
| M-2 security events | `security_events` table + recording (login success/failure/throttled, MFA lifecycle, password change/reset, refresh reuse, register, logout); admin/owner-only `GET /api/v1/auth/security/events`; Settings → Security activity list | `models.SecurityEvent`, `routers/auth.py`, settings UI |
| M-3 path traversal | `resolve_owned_path` uses `Path.is_relative_to` (sibling-prefix bypass closed) | `services/storage.py` |
| M-4 PDF limits | `MAX_PAGES` enforced in `PDFReader.inspect_file` and the `inspect_pdf` fallback; validation `ValueError`s no longer fall through to the lenient path | `pdf_reader.py`, `extraction.py` |
| M-7 CORS | Methods/headers restricted to the used set (origins were already allowlisted) | `app/main.py` |
| Password policy | ≥8 chars (unchanged contract) + breached-password denylist at register/change/reset | `security.py:validate_password_strength` |
| Password change | Policy check, token-version bump, refresh-family revocation, security event (previously none of these) | `routers/org.py` |

## Implemented but not fully verified
- **Frontend refresh wiring:** backend rotation is complete and tested, but the web client still doesn't call `/auth/refresh` (access expiry → re-login). Wiring an interceptor+retry is a separate UX change (residual R-7 in `SECURITY_ARCHITECTURE.md`).
- **MFA QR rendering:** enrollment returns the otpauth URI + base32 secret for authenticator apps; no QR image is drawn in-app (no QR dependency added).
- **CI gitleaks step:** config verified locally (gitleaks 8.28.0: clean on `backend/app` with allowlist; full working-tree scan's 411 hits were all inside `.venv` plus 4 synthetic fixtures, now allowlisted). The GitHub Action itself runs only in GitHub CI.

## Partially implemented
- **Email verification enforcement:** tokens + endpoints + tests done; requiring verification at login is a rollout decision (would lock out existing unverified accounts) — tracked as R-6.
- **Security alert emails:** password-reset/change notifications implemented via the existing provider; new-device login alerts and suspicious-activity digests are not (would need device heuristics + templates).
- **Hash-at-rest for login throttling** is DB-backed (multi-instance safe for the auth path); the older in-memory `rate_limit` still guards forgot-password/MFA-verify per-process — acceptable short-window limits, documented.

## Not implemented (with reasons)
- **httpOnly cookie sessions / CSRF token flow** (R-1): changes the auth contract for web, MCP, and API clients simultaneously; needs its own migration design. Current mitigation: token-version revocation + rotation.
- **Encryption-key separation** (R-2): dedicated `ENCRYPTION_KEY` via HKDF + re-encryption of stored provider keys needs a rotation window; single-secret derivation remains, with production secret validation already enforced.
- **Malware scanning** (ClamAV etc.): no scanner exists in the deployment; upload pipeline already restricts types/signatures/sizes/pages. Adding AV is an infrastructure decision (see deployment checklist).
- **PostgreSQL RLS:** tenant isolation is enforced in the application layer and adversarially tested; RLS is incompatible with the current connection-pooling/session patterns without a dedicated design.

## CI/CD gates added (`.github/workflows/ci.yml`)
- `pip-audit` step (runs in CI; locally verified: 0 exploitable findings — one Pillow CVE with documented exception, no fix published, `ImageMath` unused, TIFF uploads rejected).
- `secret-scan` job: gitleaks-action with repo `.gitleaks.toml` (allowlist only for synthetic test fixtures + eval seed ids).
- Existing gates retained: ruff, bandit (now passing locally after one real fix — SHA1→SHA256 in evidence-graph slug hashing — plus targeted `# nosec` annotations on proven false positives: token-type discriminator strings and deliberate best-effort except-blocks), alembic fresh-DB check, full pytest selection, frontend typecheck/tests/build.

## Incident response (summary; release gates in `SECURITY_DEPLOYMENT_CHECKLIST.md`)
1. **Suspected account compromise:** reset password (revokes all tokens) or set `is_active=false`; review `security_events` for the user; check `LoginAttempt` for spray patterns.
2. **Leaked LLM/MCP keys:** rotate at the provider, re-save in Settings (Fernet re-encrypts); revoke affected org sessions via token-version bump (admin action).
3. **JWT signing-key compromise:** rotate `SECRET_KEY` — all tokens die; **stored provider keys become undecryptable** and must be re-entered (plan this comms step).
4. **DB credential compromise:** rotate DB password, force password resets for admins/owners, review security events + audit logs for cross-tenant 404 probes.
5. **Malicious upload:** quarantine the audit, preserve the file + extracted-field evidence before deletion, check `is_valid` flags and other audits by the same uploader.
6. **Recovery:** restore backups to a scratch DB, `alembic upgrade head`, smoke-login — and **restore-test quarterly**; an untested backup is not a recovery mechanism.

## Files changed
Backend: `app/security.py`, `app/models.py`, `app/deps.py`, `app/main.py`, `app/config.py`, `app/routers/auth.py`, `app/routers/org.py`, `app/mcp/auth.py`, `app/services/storage.py`, `app/services/extraction.py`, `app/services/document_ai/pdf_reader.py`, `app/services/evidence_graph/service.py` (SHA-256), `pyproject.toml`, `requirements.txt`, `alembic/versions/e8f9a0b1c2d3_security_hardening.py` (new), bandit `# nosec` annotations in 16 files.
Frontend: `src/lib/auth.tsx`, `src/lib/api.ts`, `src/lib/types.ts`, `src/app/login/page.tsx`, `src/app/forgot-password/page.tsx` (new), `src/app/reset-password/page.tsx` (new), `src/app/(workspace)/settings/page.tsx`.
CI/config: `.github/workflows/ci.yml`, `.gitleaks.toml` (new), `.env.example`.
Tests: `tests/security/test_security_hardening.py` (new, 17 tests), `tests/test_evidence_graph_p1d.py` (persist=true explicit).

## New dependencies
`argon2-cffi>=23.1.0`, `pyotp>=2.9.0` (backend only; no frontend deps).

## Database schema changes (migration `e8f9a0b1c2d3`, downgrade-safe, inspector-guarded)
- `users`: + `token_version`, `email_verified_at`, `mfa_secret_enc`, `mfa_enabled`, `mfa_recovery_hashes`
- New tables: `auth_tokens`, `login_attempts`, `security_events` (+indexes)
- Existing pre-upgrade refresh tokens have no server row → rejected once (users re-login). This is intentional.
