# TradeLoom — Security Test Report

_Date: 2026-12-25 · Environment: local Windows workstation, SQLite test DBs (isolated, synthetic data only)._

## Results summary

| Suite | Result |
|---|---|
| Backend full suite (`pytest -q`) | **242 passed, 0 failed** (baseline at audit start: 201 passed / 2 failed temporal tests — both fixed, see below) |
| New hardening suite (`tests/security/test_security_hardening.py`) | **17 passed** |
| Frontend unit tests (`npm test`) | **4 passed** |
| Frontend typecheck (`tsc --noEmit`) | **pass** |
| Frontend production build (`next build`) | **pass** (19 routes incl. new `/forgot-password`, `/reset-password`) |
| Ruff | **clean** |
| Bandit (CI config) | **pass** (0 issues after 1 real fix + targeted nosec annotations) |
| pip-audit (local, `requirements.txt`) | **0 exploitable findings** (1 documented exception, below) |
| Gitleaks (local binary 8.28.0) | **clean on own code** with `.gitleaks.toml` allowlist; full-tree hits were `.venv` internals + 4 synthetic fixtures |
| Alembic | fresh-DB upgrade, record-preservation upgrade, local DB upgrade to `e8f9a0b1c2d3` — **pass**; indexes verified in `sqlite_master` |

## New security tests (17) — coverage map

| Area | Tests |
|---|---|
| Password hashing | Argon2id prefix + verify; legacy PBKDF2 still verifies and flags `needs_rehash`; denylist + length policy (unit + register endpoint 400) |
| Token lifecycle | Refresh rotation issues successor; reuse of rotated token revokes family **and** kills the successor access token (401); password change revokes access+refresh; password reset revokes tokens and reset token is single-use |
| Brute force | 10 failed logins from same IP+email → 11th attempt (even correct) returns 429 |
| Headers | `X-Content-Type-Options`, `X-Frame-Options`, API CSP on `/health`; `Cache-Control: no-store` on auth endpoints |
| Seed guard | `_should_auto_seed()` false for production/staging, true for development |
| File security | Sibling-prefix path traversal rejected; PDF over `MAX_PAGES` rejected; MIME-spoofed upload (text bytes named `.pdf`) rejected per-file |
| MFA | Enroll → otpauth URI issued → bad code rejected → confirm → recovery codes issued → login returns challenge only (no tokens) → wrong code 401 → TOTP verify success → recovery code works once, replay 401 → disable (password+code) → login direct again |
| Email verification | Register → dev verification token → verify 200 → replay 400 |
| Security events | Login failure + success recorded; admin can list, auditor gets 403 |
| Tenant isolation | Outsider token → 404 on foreign-org audit (regression spot-check; full matrix in `tests/security/test_rbac.py` + adversarial suites, all passing) |

## Pre-existing suites re-run green
`tests/security` (RBAC), `tests/adversarial` (security/rules/pipeline/extraction), `tests/mcp` (tools/transport/security/resources/agentic), `tests/automation` (temporal ×2 now passing after activity-registration fix), `tests/ai`, `tests/ocr`, `tests/unit`, root test files — all included in the 242-test full run above.

## Scanner evidence
- **Bandit:** initially 1 High (B324 SHA1 in evidence-graph slug → fixed to SHA-256), 26 Low. Remaining lows are proven false positives (token-type discriminator strings flagged as B105/B106, `RESULT_PASS="pass"`, deliberate best-effort except-blocks B110/B112, guarded dev defaults in config/seed) — each annotated inline with `# nosec <ID>`; re-run exits 0.
- **pip-audit:** one transitive finding — Pillow `CVE-2026-137940` (ImageMath INT32_MIN/-1 SIGFPE), **no fix version published**. Not exploitable here: `ImageMath` is never called (grep-verified) and TIFF uploads are rejected by extension+magic validation. CI step carries `--ignore-vuln CVE-2026-137940` with that justification; revisit when a fix ships.
- **Gitleaks:** 411 raw hits in a dirty working-tree scan, all but 4 inside `.venv` (not committed). The 4 own-code hits were synthetic (eval seed ids, a test password). `.gitleaks.toml` allowlists exactly those classes; `backend/app` scans clean locally. GitHub Action itself runs only in CI (noted as implemented-but-not-locally-verifiable for the hosted runner).

## Browser verification (production build, http://127.0.0.1:3001)
- `/forgot-password` renders with the generic-confirmation flow.
- Settings → Security shows the MFA panel (status chip, enroll/confirm/disable) and Security activity section; login page renders the MFA second step when challenged (backend-verified; full enroll→login browser walkthrough not executed against a fresh TOTP secret in-browser — covered by API tests instead).

## Flakiness note
The Temporal 10-stage approval test failed once during a full-suite run executed **in parallel with a production build** (CPU contention → approval poll window missed) and passes isolated (5.7s) and in the final full run. No test was modified to hide this; the poll window is in the test, not production code.

## Not tested here (explicit)
- GitHub-hosted CI itself (pip-audit/gitleaks actions) — first green/red signal arrives on the next push.
- Backup restore drill (no production backup exists locally to restore).
- Load/race testing of the login throttle across multiple app instances (DB-backed by design; single-instance tested).
- SMTP delivery against a live mailbox (provider stubbed by configuration absence; best-effort send path is unit-covered via configuration-off behavior).
