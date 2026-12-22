import assert from "node:assert/strict";
import test from "node:test";
import { api, API_URL, clearSession, getStoredUser, getToken, storeSession } from "../src/lib/api.ts";

function installMockStorage() {
  const store = new Map<string, string>();
  const mockWindow = {
    localStorage: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, String(v));
      },
      removeItem: (k: string) => {
        store.delete(k);
      },
    },
    location: {
      pathname: "/dashboard",
      href: "/dashboard",
    },
  };
  (globalThis as { window?: unknown }).window = mockWindow;
  return { store, mockWindow };
}

test("storeSession, getToken, getStoredUser, and clearSession manage auth state", () => {
  installMockStorage();
  assert.equal(getToken(), null);
  storeSession("access-123", "refresh-456", { email: "admin@tradeloom.app", role: "owner" });
  assert.equal(getToken(), "access-123");
  assert.deepEqual(JSON.parse(getStoredUser() ?? "{}"), {
    email: "admin@tradeloom.app",
    role: "owner",
  });
  clearSession();
  assert.equal(getToken(), null);
  assert.equal(getStoredUser(), null);
});

test("api client attaches Bearer token and handles 204 responses", async () => {
  installMockStorage();
  storeSession("jwt-token-xyz", "ref-xyz", { id: "u1" });

  let capturedUrl = "";
  let capturedAuth = "";
  let capturedMethod = "";

  const origFetch = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    capturedUrl = String(input);
    capturedMethod = init?.method ?? "GET";
    const h = new Headers(init?.headers);
    capturedAuth = h.get("Authorization") ?? "";
    return new Response(null, { status: 204 });
  }) as typeof fetch;

  try {
    const res = await api.delete("/api/v1/audits/audit-1");
    assert.equal(res, undefined);
    assert.equal(capturedUrl, `${API_URL}/api/v1/audits/audit-1`);
    assert.equal(capturedMethod, "DELETE");
    assert.equal(capturedAuth, "Bearer jwt-token-xyz");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("api client surfaces FastAPI detail errors cleanly", async () => {
  installMockStorage();
  const origFetch = globalThis.fetch;
  globalThis.fetch = (async () =>
    new Response(JSON.stringify({ detail: "Admin or owner required." }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    })) as typeof fetch;

  try {
    await assert.rejects(
      () => api.get("/api/v1/org/ai-settings"),
      (err: Error) => err.message === "Admin or owner required."
    );
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("api client clears session on 401 outside /api/v1/auth/", async () => {
  const { mockWindow } = installMockStorage();
  storeSession("expired-jwt", "ref", { id: "u1" });

  const origFetch = globalThis.fetch;
  globalThis.fetch = (async () => new Response("Unauthorized", { status: 401 })) as typeof fetch;

  try {
    await assert.rejects(
      () => api.get("/api/v1/audits"),
      (err: Error) => err.message.includes("session has expired")
    );
    assert.equal(getToken(), null);
    assert.equal(mockWindow.location.href, "/login");
  } finally {
    globalThis.fetch = origFetch;
  }
});
