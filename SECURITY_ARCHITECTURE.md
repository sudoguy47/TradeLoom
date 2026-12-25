# TradeLoom — Security Architecture

_Last reviewed: 2026-12-25 (post-hardening pass). Companion: `SECURITY_AUDIT_REPORT.md` (findings), `SECURITY_IMPLEMENTATION_REPORT.md` (what changed), `SECURITY_TEST_REPORT.md` (evidence), `SECURITY_DEPLOYMENT_CHECKLIST.md` (release gates)._

## 1. Trust boundaries & principals

| Principal | Boundary enforced where |
|---|---|
| Anonymous | Only `POST /auth/register`, `POST /auth/login`, `POST /auth/forgot-password`, `POST /auth/reset-password`, `POST /auth/verify-email`, `POST /auth/mfa/verify` (challenge token), `GET /health`, `GET /ruleset`, `/docs` |
| Authenticated user | Bearer JWT (HS256, 120 min) verified in `deps.get_current_user`; `token_version` claim must match `users.token_version` |
| Organization member | Every tenant resource resolved through `verify_audit_access / verify_document_access / verify_finding_access` (404 cross-tenant, role-rank floors) |
| MCP client | Same JWT + membership resolution (`mcp/auth.resolve_mcp_auth`), plus per-tool role gates and call logging |
| Background workers (Temporal) | Activities receive explicit `org_id` from workflow args; DB access scoped by audit/org ids |

Client-supplied `organization_id` is never trusted: membership is resolved server-side from the token subject (`deps.get_user_org_membership`), and `X-Organization-Id` only *selects among the caller's own memberships*.

## 2. Identity lifecycle

- **Passwords:** Argon2id (m=64MiB, t=3, p=1; ~73ms/hash measured locally). Legacy PBKDF2-HMAC-SHA256 hashes verify transparently and are rehashed to Argon2id on next successful login. Policy: ≥8 chars + breached-password denylist; no composition rules.
- **Access tokens:** JWT, 120 min, claims `sub/type/iat/exp/tv/fam`. Revocation by `token_version` bump (password change/reset, refresh-reuse detection).
- **Refresh tokens:** JWT (7 d) **plus** a server-side `auth_tokens` row storing only its SHA-256 hash, family id, expiry, single-use `used_at`. Rotation issues a successor in the same family; presenting a used token revokes the family **and** bumps `token_version` (theft containment). Logout revokes the presented token/family.
- **MFA:** TOTP (RFC 6238 via `pyotp`), secret Fernet-encrypted at rest, enrollment pending until confirmed, 8 single-use recovery codes stored as SHA-256 hashes. Login for MFA-enabled accounts returns only a 5-minute `mfa_challenge` token; the *only* path to a token pair is `POST /auth/mfa/verify` (TOTP or recovery code). Disable requires current password + valid code.
- **Email verification:** hashed single-use tokens (24h) in `auth_tokens`; issued at register/resend (rate-limited); login is not hard-blocked for pre-existing unverified users (soft migration, documented residual risk).
- **Password reset:** hashed single-use tokens (30 min) in `password_reset_tokens`; generic responses; reset bumps `token_version` and revokes all refresh rows; notification email on completion (best-effort).
- **Throttling:** DB-backed `LoginAttempt` (shared across instances): ≥10 failures/(email,IP)/15 min or ≥30 failures/email/15 min → 429. `X-Forwarded-For` honored only with `TRUST_PROXY_HEADERS=true` behind a known proxy.

## 3. Authorization model

Roles: `viewer(1) < auditor(2) < commercial_manager(3) < admin(4) < owner(5)` (`deps.ROLE_RANK`). Enforcement points: route dependencies (`verify_*`, `get_user_org_membership`), MCP tool gates, AI-settings admin check, security-events admin check. Cross-tenant probes return 404 (existence not leaked). Org switching = selecting among the caller's own memberships only.

## 4. Data protection

- **In transit:** TLS at the deployment boundary (platform/proxy); HSTS emitted only when the request arrived over HTTPS.
- **At rest:** AI/MCP credentials Fernet-encrypted (key derived from `SECRET_KEY` — see residual risk R-2); only 4-char hints ever leave the server. Passwords Argon2id; all bearer/reset/verify/recovery tokens stored as SHA-256 hashes.
- **Documents:** private storage tree `STORAGE_DIR/<org>/<audit>/<doc_id>_<safe_name>`; downloads authorized via `verify_document_access` + `resolve_owned_path` (`is_relative_to` containment).

## 5. Document pipeline security

Upload: extension allowlist + magic-byte sniffing (PDF/PNG/JPEG) + 25MB cap (`MAX_UPLOAD_MB`) — client MIME is never trusted. PDFs: encrypted rejected, `MAX_PAGES` (30) enforced in both inspect paths (validation errors do not fall through to the lenient fallback). Heavy stages (inspect/parse/OCR) run in a threadpool off the event loop; OCR/LLM extraction is grounded against page text (ungrounded LLM values discarded, deterministic value wins disagreements).

## 6. API hardening

Allowlisted CORS origins (credentials on, methods/headers restricted); security-headers middleware (nosniff, DENY framing, referrer/policy, API-scoped CSP, no-store on auth, HSTS over HTTPS); generic 500s (no stack traces to clients); Pydantic validation on all inputs; SQLAlchemy parameterized queries throughout (no string-built SQL found in recon).

## 7. Monitoring

`security_events` append-only table (login success/failure/throttle, password change/reset, MFA lifecycle, email verification, refresh reuse, logout) with actor/org/IP/UA/outcome/metadata; admin/owner-only read endpoint `GET /api/v1/auth/security/events` surfaced in Settings → Security activity. Ordinary users have no write path to the table. Retention: database-lifecycle bound; export/archival is an ops decision (see deployment checklist).

## 8. Known residual risks (prioritized)

| # | Risk | Why not fixed in this pass |
|---|---|---|
| R-1 | Browser tokens in `localStorage` (XSS exfiltration) | httpOnly-cookie migration changes the auth contract for web + MCP + frontend; needs its own designed change (cookies + CSRF + refresh endpoint already rotation-ready) |
| R-2 | Single `SECRET_KEY` derives JWT signing **and** Fernet encryption | Key separation requires a rotation/data-re-encryption plan for stored provider keys |
| R-3 | Evidence-graph service loads unbounded rows before pagination | Query restructuring in a 700-line service; measured 163ms/77KB on demo data — perf task queued |
| R-4 | `RulesetVersion` model/table unused but created | Removal needs a schema-migration decision (drop table) |
| R-5 | Legacy `finalize_and_notify_activity` still registered | Temporal worker compatibility; current workflow doesn't call it |
| R-6 | Email-verification not enforced at login (soft migration) | Hard enforcement would lock out all pre-existing accounts; needs a comms/rollout plan |
| R-7 | Frontend never calls `/auth/refresh` (access expiry → forced re-login) | Backend rotation is ready; wiring an interceptor + retry is a separate UX change |
