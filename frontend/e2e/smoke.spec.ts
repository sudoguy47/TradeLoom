/**
 * TradeLoom Frontend E2E Smoke Specification (Playwright-compatible runner script).
 * Run in CI or Docker environment when @playwright/test is installed and frontend/backend are running:
 *   E2E_BASE_URL=http://localhost:3000 npx playwright test e2e/smoke.spec.ts
 */
import assert from "node:assert/strict";

export async function runSmokeCheck(baseUrl = process.env.E2E_BASE_URL || "http://127.0.0.1:3000") {
  const res = await fetch(`${baseUrl}/login`);
  assert.equal(res.status, 200, "Expected /login page to respond with HTTP 200");
  const html = await res.text();
  assert.ok(html.includes("TradeLoom"), "Expected TradeLoom branding on /login");
}

if (import.meta.url === `file://${process.argv[1]}`) {
  runSmokeCheck().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
