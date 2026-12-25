# TradeLoom — Security Audit Report (Phase 0 Reconnaissance)

_Date: 2026-12-25 · Scope: full repo (FastAPI backend, Next.js frontend, Docker/CI) · Method: code inspection + executed baseline tests (backend 219 passed after Phase-1 fixes from prior pass; security/adversarial suites 17 passed at audit start)._

Severity scale: Critical / High / Medium / Low. Each finding lists evidence (file:line), attack scenario, impact, remediation, and verification method. Status column reflects the state **at audit start**; fixes are tracked in `SECURITY_IMPLEMENTATION_REPORT.md`.

## Critical

### C-1. Publicly-known demo owner account auto-seeded on any fresh database
- **Evidence:** `backend/app/main.py:60-71` — lifespan seeds `demo@tradeloom.app / Demo@1234` (owner) whenever that user is missing, regardless of environment.
- **Scenario:** Production deploy with a fresh DB → anyone who has read the public README/repo logs in as org owner.
- **Impact:** Full tenant compromise of the seeded org; foothold for further attacks.
- **Remediation:** Auto-seed only in `development`/`local` environments (never production/staging). Manual `python -m app.seed` remains the explicit path.
- **Verification:** Unit test of the seed guard + lifespan behavior test with `ENVIRONMENT=production`.

### C-2. Irrevocable stateless JWTs — logout, password change, and reset do not invalidate tokens
- **Evidence:** `backend/app/security.py` (HS256, access 120 min, refresh 7 days, no `tv`/version claim); `backend/app/deps.py:get_current_user` (signature+expiry only); `routers/auth.py:135` logout is a no-op; `routers/org.py:214` change-password and `auth.py:170` reset-password never invalidate existing tokens.
- **Scenario:** Stolen access/refresh token stays fully valid after the victim changes password or logs out.
- **Impact:** Persistent account takeover window of up to 7 days via refresh token.
- **Remediation:** Per-user `token_version` claim checked on every request; increment on password change/reset/MFA change/reuse detection; refresh-token family revocation on logout.
- **Verification:** Tests: old access and refresh tokens return 401 after password change/reset.

## High

### H-1. Refresh tokens never rotate; reuse is undetectable
- **Evidence:** `routers/auth.py:123-132` — `/refresh` mints a new access token but the same refresh token remains valid for 7 days, unlimited uses.
- **Scenario:** Leaked refresh token = silent permanent access; replay indistinguishable from legitimate use.
- **Remediation:** DB-backed refresh tokens (hashed, family-linked) with single-use rotation; reuse of a rotated token revokes the whole family and bumps `token_version`.
- **Verification:** Tests: rotation issues new pair, old token reuse → 401 + family revoked.

### H-2. Password hashing below current guidance (PBKDF2 200k, no Argon2id)
- **Evidence:** `security.py:15-18` — PBKDF2-HMAC-SHA256 at 200,000 iterations (OWASP currently recommends ≥600,000 for PBKDF2-SHA256; Argon2id preferred).
- **Impact:** Offline cracking cost ~3× lower than guidance if the DB leaks.
- **Remediation:** Argon2id (`argon2-cffi`, m=64MiB/t=3/p=1 measured 73ms locally) for new hashes; legacy PBKDF2 verified transparently and rehashed on next successful login.
- **Verification:** Tests: new hashes carry `$argon2id$`, legacy hashes still verify and upgrade on login.

### H-3. Login throttling is in-memory, per-process, email-only
- **Evidence:** `deps.py:155-166` — `defaultdict(deque)` buckets; `routers/auth.py:109` limits `login:{email}` 10/60s counting successes too. Resets on restart, not shared across instances, bucket dict grows unbounded.
- **Scenario:** Multi-instance deployments multiply the effective limit; password spraying across many accounts from one IP is unbounded; an attacker can also lock a victim out in 60s windows.
- **Remediation:** DB-backed `LoginAttempt` tracking keyed by (email, IP) with 15-min windows + account-wide failure ceiling; generic errors preserved; trusted-proxy IP extraction only behind `TRUST_PROXY_HEADERS`.
- **Verification:** Tests: 11th failed attempt from same IP+email → 429; different IP unaffected below account ceiling.

### H-4. Password-reset tokens are never emitted (reset flow unusable in production)
- **Evidence:** `routers/auth.py:141-167` — token is hashed/stored and only `logger.info`'d; email provider is never called. `dev_reset_token` is returned in the response whenever `ENVIRONMENT == "development"`.
- **Scenario:** Real users cannot reset passwords in production; a misconfigured production with `ENVIRONMENT=development` would leak live reset tokens to anyone who knows an email.
- **Remediation:** Send the reset email through the existing SMTP provider (best-effort, never blocks/fails the response); keep the dev-token convenience strictly development-only; revoke sessions on reset (see C-2).
- **Verification:** Tests with a stubbed email provider asserting a message is queued with the token link and generic response.

### H-5. No MFA, no email verification
- **Evidence:** No TOTP/MFA code anywhere (`grep totp|mfa` → none in identity paths); registration (`auth.py:79`) activates the account immediately with no verification token.
- **Impact:** Single-factor auth on a financial SaaS; mistyped/attacker-registered emails unverified.
- **Remediation:** TOTP enrollment (Fernet-encrypted secret), confirm/disable flows, one-time recovery codes (hashed), login challenge step; email verification tokens (hashed, single-use, 24h) issued at register/resend with rate limiting (login not hard-blocked for existing users — soft migration).
- **Verification:** Tests: enroll→confirm→login challenge→verify, recovery-code single-use, disable requires code.

### H-6. Tokens in browser `localStorage`
- **Evidence:** `frontend/src/lib/api.ts` stores `tradeloom.token`/`tradeloom.refresh` in localStorage; any XSS reads them.
- **Remediation:** Short-term: token-version revocation + refresh rotation bound blast radius. Full httpOnly-cookie migration requires a coordinated frontend/API contract change (CSRF tokens, cookie auth for MCP unchanged) — tracked as residual risk R-1 with a migration plan, not rushed.
- **Verification:** XSS surface review; no `dangerouslySetInnerHTML` of user content found in recon.

## Medium

### M-1. No security headers on API responses
- **Evidence:** `main.py` — only CORS + correlation-id middleware. No `X-Content-Type-Options`, framing, referrer, permissions, or HSTS anywhere.
- **Remediation:** Add headers middleware (nosniff, DENY framing, referrer-policy, permissions-policy, API CSP `default-src 'none'` excluding Swagger UI, HSTS only over HTTPS, `Cache-Control: no-store` on auth responses).
- **Verification:** Tests assert headers on `/api/v1/health` and auth endpoints.

### M-2. No structured security-event log for identity events
- **Evidence:** `AuditEvent` covers org/audit activity; logins (success/failure), password changes, and token misuse are not recorded as queryable security events.
- **Remediation:** `SecurityEvent` table + recording in auth flows + admin-only `GET /security/events`.
- **Verification:** Tests: failed/successful login and password change produce events; viewer gets 403.

### M-3. `resolve_owned_path` prefix check is bypassable by sibling-prefix paths
- **Evidence:** `services/storage.py:57-62` — `str(p).startswith(str(base))` accepts `/storage-evil/x` for base `/storage`.
- **Remediation:** `Path.is_relative_to(base)`.
- **Verification:** Unit test with sibling-prefix path raises `ValueError`.

### M-4. `MAX_PAGES` configured but never enforced (PDF resource exhaustion)
- **Evidence:** `config.py MAX_PAGES=30`; `pdf_reader.inspect_file` and the `extraction.inspect_pdf` fallback check page minimums/encryption only. A 10,000-page (or decompression-bomb) PDF flows into per-page OCR.
- **Remediation:** Enforce `MAX_PAGES` in both inspect paths; `ValueError` must not fall through to the lenient fallback.
- **Verification:** Test with a generated multi-page PDF and a lowered limit.

### M-5. Single secret derives both JWT signing and credential encryption
- **Evidence:** `services/ai_config.py:_fernet()` derives the Fernet key from `SECRET_KEY` (also the HS256 key).
- **Impact:** Rotating one secret breaks the other; compromise of one compromises both.
- **Remediation:** Documented as residual risk with a key-separation migration path (dedicated `ENCRYPTION_KEY` via HKDF once a rotation window exists); short-term, production secret validation already enforced (`validate_production_security`).
- **Verification:** Config review; no behavior change in this pass.

### M-6. CI installs `pip-audit` but never runs it; no secret scanning
- **Evidence:** `.github/workflows/ci.yml:24` installs bandit/pip-audit; only bandit runs. No gitleaks/trufflehog step.
- **Remediation:** Add `pip-audit` and gitleaks steps as release gates.
- **Verification:** Local `pip-audit` run recorded in test report.

### M-7. CORS wildcard methods/headers with credentials
- **Evidence:** `main.py:109-116` — `allow_methods=["*"]`, `allow_headers=["*"]` with `allow_credentials=True` (origins are allowlisted, so impact is limited).
- **Remediation:** Restrict to the methods/headers the API actually uses.

## Low

### L-1. Registration email enumeration (409 on duplicate)
- Accepted tradeoff for UX; login itself is generic. Documented.

### L-2. `dev_reset_token` response field (development only)
- Gated to `ENVIRONMENT == "development"`; combined with C-1's guard philosophy, production-like environments never receive it. Checklist item: never run `ENVIRONMENT=development` in production.

### L-3. Deprecation warnings (`fitz` import, Starlette 422 constant)
- No security impact; noted for maintenance.

## Verified-good controls (recon confirmed working)
- Tenant isolation helpers (`verify_audit_access/document/finding`) return 404 cross-tenant (no existence leak), role-rank enforced server-side; adversarial/RBAC suites pass.
- Upload validation: extension allowlist + magic-byte sniffing + 25MB cap (`storage.validate_upload`); randomized storage ids; safe filenames.
- AI provider keys Fernet-encrypted at rest, only 4-char hints leave the server.
- Global 500 handler returns generic detail (no stack traces to clients).
- Production secret validation exists (`validate_production_security` in lifespan).
- Docker runs non-root (`USER tradeloom`); Postgres binds localhost in compose.
- MCP auth resolves JWT + tenant membership per tool, with role gates; 26 MCP tests pass.
