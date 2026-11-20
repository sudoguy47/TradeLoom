"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useTour } from "@/components/TourGuide";
import { Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const ROLE_RANK: Record<string, number> = { viewer: 1, auditor: 2, commercial_manager: 3, admin: 4, owner: 5 };

interface AiSettings {
  enabled: boolean;
  provider: string;
  openai_model: string;
  gemini_model: string;
  openai_key_set: boolean;
  gemini_key_set: boolean;
  openai_key_hint: string;
  gemini_key_hint: string;
  active_mode: string;
  active_model: string;
  active_source: string;
  environment_fallback_available: boolean;
}

const PROVIDER_LABELS: Record<string, string> = { openai: "OpenAI", gemini: "Google Gemini", "": "Offline (deterministic)" };

interface OrgInfo {
  id: string;
  name: string;
  slug: string;
  retention_days: number;
  role: string;
}

interface Ruleset {
  ruleset: { name: string; version: string; disclaimer: string };
  rules: { id: string; category: string; field: string; title: string; rule_reference: string }[];
}

function AiIntegrationSection({ isAdmin }: { isAdmin: boolean }) {
  const [ai, setAi] = useState<AiSettings | null>(null);
  const [provider, setProvider] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [openaiModel, setOpenaiModel] = useState("gpt-4o-mini");
  const [geminiModel, setGeminiModel] = useState("gemini-1.5-flash");
  const [openaiKey, setOpenaiKey] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

  const load = async () => {
    try {
      const data = await api.get<AiSettings>("/api/v1/org/ai-settings");
      setAi(data);
      setEnabled(data.enabled);
      setProvider(data.provider);
      setOpenaiModel(data.openai_model || "gpt-4o-mini");
      setGeminiModel(data.gemini_model || "gemini-1.5-flash");
      setOpenaiKey("");
      setGeminiKey("");
    } catch {
      /* card stays in skeleton state */
    }
  };

  useEffect(() => { load(); }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setNote(null);
    setTestResult(null);
    try {
      const body: Record<string, unknown> = { enabled, provider, openai_model: openaiModel.trim(), gemini_model: geminiModel.trim() };
      if (openaiKey.trim()) body.openai_api_key = openaiKey.trim();
      if (geminiKey.trim()) body.gemini_api_key = geminiKey.trim();
      await api.put("/api/v1/org/ai-settings", body);
      setNote(enabled ? `Saved. New audits will use ${PROVIDER_LABELS[provider]}.` : "Saved. AI refinement is off (offline extractor).");
      await load();
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  }

  async function clearKey(which: "openai" | "gemini") {
    setNote(null);
    try {
      await api.put("/api/v1/org/ai-settings", { [which + "_api_key"]: "__clear__" });
      setNote(which === "openai" ? "OpenAI key removed." : "Gemini key removed.");
      await load();
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Could not clear key.");
    }
  }

  const activeProvider = provider === "gemini" ? "gemini" : "openai";
  const activeModel = activeProvider === "gemini" ? geminiModel : openaiModel;
  const activeKeyPresent = activeProvider === "gemini" ? Boolean(geminiKey.trim()) || Boolean(ai?.gemini_key_set) : Boolean(openaiKey.trim()) || Boolean(ai?.openai_key_set);

  async function test() {
    setTesting(true);
    setTestResult(null);
    try {
      const body: Record<string, string> = { provider: activeProvider, model: activeModel.trim() };
      // Test the freshly typed key if present; otherwise the stored/env key is used
      const typed = activeProvider === "gemini" ? geminiKey.trim() : openaiKey.trim();
      if (typed) body.api_key = typed;
      const res = await api.post<{ ok: boolean; model?: string; latency_ms?: number; error?: string }>(
        "/api/v1/org/ai-settings/test", body
      );
      setTestResult(res.ok
        ? { ok: true, message: `Connected to ${PROVIDER_LABELS[activeProvider]} (${res.model}) in ${res.latency_ms} ms` }
        : { ok: false, message: res.error || "Connection failed." });
    } catch (err) {
      setTestResult({ ok: false, message: err instanceof Error ? err.message : "Connection test failed." });
    } finally {
      setTesting(false);
    }
  }

  const modeChip = ai?.active_mode && ai.active_mode !== "offline"
    ? { text: `Active: ${PROVIDER_LABELS[ai.active_mode]} · ${ai.active_model}${ai.active_source === "environment" ? " (from .env)" : ""}`, tone: "bg-[#4cb782]/10 text-[#7fd3a5] ring-[#4cb782]/30" }
    : { text: "Extraction: Offline deterministic — no API key needed", tone: "bg-interactive text-muted ring-line" };

  return (
    <section className="card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-accent/10 p-2.5 text-[#a8b1f0]"><Icons.shield width={20} height={20} /></div>
          <div>
            <h2 className="text-[15px] font-bold text-ink">AI Integration</h2>
            <p className="mt-0.5 text-[11px] leading-5 text-muted">
              Optional LLM refinement of document extraction (OpenAI or Gemini). The deterministic rule engine,
              evidence requirements and human review are identical either way — the LLM never decides a finding.
            </p>
          </div>
        </div>
        <span className={`chip ring-1 ring-inset ${modeChip.tone}`}>{modeChip.text}</span>
      </div>

      {!isAdmin ? (
        <p className="mt-4 text-[12px] leading-6 text-muted">Only Admins and Owners can view or change AI provider settings. The extraction mode above is what this organization currently uses.</p>
      ) : !ai ? (
        <div className="flex justify-center py-6"><Spinner className="h-6 w-6" /></div>
      ) : (
        <form onSubmit={save} className="mt-5">
          {/* Provider + enable row */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="aiProvider" className="label mb-1.5 block">Provider</label>
              <select id="aiProvider" value={provider} onChange={(e) => { setProvider(e.target.value); setTestResult(null); }} className="input h-10">
                <option value="">Offline (deterministic — no key)</option>
                <option value="openai">OpenAI (GPT models)</option>
                <option value="gemini">Google Gemini</option>
              </select>
            </div>
            <div className="flex items-end pb-0.5">
              <label className={`flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl border px-4 py-2.5 transition ${enabled ? "border-brand-500 bg-accent/10" : "border-line bg-surface-elevated"}`}>
                <span>
                  <span className="block text-[12px] font-semibold text-ink">Enable AI refinement</span>
                  <span className="block text-[10px] text-muted">Runs on every new audit &amp; re-extract</span>
                </span>
                <input type="checkbox" className="h-5 w-5 accent-[#14667A]" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} aria-label="Enable AI refinement" />
              </label>
            </div>
          </div>

          {/* Provider panels */}
          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* OpenAI */}
            <fieldset className={`rounded-xl border p-4 transition ${provider === "openai" ? "border-brand-400 bg-surface-elevated ring-1 ring-brand-200" : "border-line bg-surface-elevated/50"}`}>
              <legend className="px-1 text-[11px] font-bold uppercase tracking-wider text-muted">OpenAI</legend>
              <label htmlFor="openaiModel" className="label mb-1 block">Model</label>
              <input id="openaiModel" value={openaiModel} onChange={(e) => setOpenaiModel(e.target.value)} className="input h-9 font-mono text-[12px]" placeholder="gpt-4o-mini" />
              <label htmlFor="openaiKey" className="label mb-1 mt-3 block">API key {ai.openai_key_set && <span className="ml-1 normal-case text-[#7fd3a5]">· stored ••••{ai.openai_key_hint}</span>}</label>
              <input id="openaiKey" type="password" autoComplete="off" value={openaiKey} onChange={(e) => setOpenaiKey(e.target.value)}
                className="input h-9 font-mono text-[12px]" placeholder={ai.openai_key_set ? "Enter a new key to replace" : "sk-…"} />
              {ai.openai_key_set && (
                <button type="button" className="btn-ghost mt-2 h-7 px-2 text-[11px] text-[#f0a3a3] hover:bg-[#eb5757]/10" onClick={() => clearKey("openai")}>Remove stored key</button>
              )}
            </fieldset>

            {/* Gemini */}
            <fieldset className={`rounded-xl border p-4 transition ${provider === "gemini" ? "border-brand-400 bg-surface-elevated ring-1 ring-brand-200" : "border-line bg-surface-elevated/50"}`}>
              <legend className="px-1 text-[11px] font-bold uppercase tracking-wider text-muted">Google Gemini</legend>
              <label htmlFor="geminiModel" className="label mb-1 block">Model</label>
              <input id="geminiModel" value={geminiModel} onChange={(e) => setGeminiModel(e.target.value)} className="input h-9 font-mono text-[12px]" placeholder="gemini-1.5-flash" />
              <label htmlFor="geminiKey" className="label mb-1 mt-3 block">API key {ai.gemini_key_set && <span className="ml-1 normal-case text-[#7fd3a5]">· stored ••••{ai.gemini_key_hint}</span>}</label>
              <input id="geminiKey" type="password" autoComplete="off" value={geminiKey} onChange={(e) => setGeminiKey(e.target.value)}
                className="input h-9 font-mono text-[12px]" placeholder={ai.gemini_key_set ? "Enter a new key to replace" : "AIza…"} />
              {ai.gemini_key_set && (
                <button type="button" className="btn-ghost mt-2 h-7 px-2 text-[11px] text-[#f0a3a3] hover:bg-[#eb5757]/10" onClick={() => clearKey("gemini")}>Remove stored key</button>
              )}
            </fieldset>
          </div>

          {/* Actions */}
          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <button type="submit" disabled={saving} className="btn-primary h-9 text-[12px]">
              {saving ? <Spinner className="h-4 w-4 text-white" /> : "Save AI settings"}
            </button>
            <button type="button" onClick={test} disabled={testing || !activeKeyPresent || provider === ""}
              title={provider === "" ? "Select a provider to test" : "Send one token to the provider"}
              className="btn-secondary h-9 text-[12px]">
              {testing ? <Spinner className="h-4 w-4" /> : <Icons.refresh width={15} height={15} />}
              Test {PROVIDER_LABELS[activeProvider]} connection
            </button>
            {note && <p className="text-[12px] text-muted">{note}</p>}
          </div>

          {testResult && (
            <p role="status" className={`mt-3 flex items-start gap-2 rounded-lg border px-3 py-2.5 text-[12px] leading-5 ${
              testResult.ok ? "border-[#4cb782]/30 bg-[#4cb782]/10 text-[#7fd3a5]" : "border-[#eb5757]/30 bg-[#eb5757]/10 text-[#f0a3a3]"
            }`}>
              {testResult.ok ? <Icons.check width={15} height={15} className="mt-0.5 shrink-0" /> : <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />}
              <span>{testResult.message}</span>
            </p>
          )}

          <p className="mt-4 rounded-lg border border-line bg-surface-elevated px-4 py-3 text-[10px] leading-5 text-muted">
            Keys are encrypted at rest (Fernet) and are never displayed or logged again. You can also leave this disabled and set
            <code className="mx-1 rounded bg-surface-elevated px-1 py-0.5 font-mono">LLM_PROVIDER</code>/<code className="rounded bg-surface-elevated px-1 py-0.5 font-mono">OPENAI_API_KEY</code>/<code className="rounded bg-surface-elevated px-1 py-0.5 font-mono">GEMINI_API_KEY</code>
            in <code className="rounded bg-surface-elevated px-1 py-0.5 font-mono">backend/.env</code> — environment keys are used when no organization key is configured.
            {ai?.environment_fallback_available && <span className="mt-1 block font-semibold text-[#e3c878]">An environment fallback key is currently configured on this server.</span>}
          </p>
        </form>
      )}
    </section>
  );
}

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { startTour } = useTour();
  const myRole = user?.organization?.role ?? "viewer";
  const isAdmin = (ROLE_RANK[myRole] ?? 0) >= 4;

  const [org, setOrg] = useState<OrgInfo | null>(null);
  const [orgName, setOrgName] = useState("");
  const [retentionDays, setRetentionDays] = useState(365);
  const [orgSaving, setOrgSaving] = useState(false);
  const [orgNote, setOrgNote] = useState<string | null>(null);

  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [profileNote, setProfileNote] = useState<string | null>(null);
  const [passwordNote, setPasswordNote] = useState<string | null>(null);

  const [ruleset, setRuleset] = useState<Ruleset | null>(null);

  useEffect(() => {
    api.get<OrgInfo>("/api/v1/org").then((o) => { setOrg(o); setOrgName(o.name); setRetentionDays(o.retention_days); }).catch(() => undefined);
    api.get<Ruleset>("/api/v1/org/rules").then(setRuleset).catch(() => undefined);
  }, []);

  useEffect(() => { setFullName(user?.full_name ?? ""); }, [user]);

  async function saveOrg(e: FormEvent) {
    e.preventDefault();
    setOrgNote(null);
    setOrgSaving(true);
    try {
      const updated = await api.patch<OrgInfo>("/api/v1/org", { name: orgName, retention_days: retentionDays });
      setOrg(updated);
      await refreshUser();
      setOrgNote("Organization settings saved.");
    } catch (err) {
      setOrgNote(err instanceof Error ? err.message : "Save failed.");
    } finally {
      setOrgSaving(false);
    }
  }

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    setProfileNote(null);
    try {
      await api.patch("/api/v1/me/profile", { full_name: fullName.trim() });
      await refreshUser();
      setProfileNote("Profile updated.");
    } catch (err) {
      setProfileNote(err instanceof Error ? err.message : "Update failed.");
    }
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setPasswordNote(null);
    if (newPassword.length < 8) {
      setPasswordNote("New password must be at least 8 characters.");
      return;
    }
    try {
      await api.post("/api/v1/me/password", { current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setPasswordNote("Password changed. Use it on next sign-in.");
    } catch (err) {
      setPasswordNote(err instanceof Error ? err.message : "Change failed.");
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6">
        <h1 className="text-[22px] font-bold tracking-tight text-ink">Settings</h1>
        <p className="mt-0.5 text-[12px] text-muted">AI provider, organization, profile, security and the ruleset applied to every audit.</p>

        <div className="mt-6 space-y-5">
          {/* AI integration (top of settings — the MVP differentiator) */}
          <AiIntegrationSection isAdmin={isAdmin} />

          {/* Organization */}
          <section className="card p-6">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-bold text-ink">Organization</h2>
                <p className="text-[11px] text-muted">Workspace identity and document retention</p>
              </div>
              <span className="chip bg-accent/10 uppercase text-[#a8b1f0] ring-1 ring-inset ring-brand-200">{myRole.replaceAll("_", " ")}</span>
            </div>
            <form onSubmit={saveOrg} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="orgName" className="label mb-1.5 block">Organization name</label>
                <input id="orgName" value={orgName} onChange={(e) => setOrgName(e.target.value)} className="input h-10" disabled={!isAdmin} required />
              </div>
              <div>
                <label htmlFor="retention" className="label mb-1.5 block">Document retention (days)</label>
                <input id="retention" type="number" min={7} max={3650} value={retentionDays} onChange={(e) => setRetentionDays(Number(e.target.value))} className="input h-10" disabled={!isAdmin} />
              </div>
              <div className="sm:col-span-2">
                <label className="label mb-1.5 block">Workspace slug</label>
                <code className="inline-block rounded-lg bg-interactive px-3 py-2 font-mono text-[12px] text-muted">{org?.slug ?? "…"}</code>
              </div>
              {isAdmin && (
                <div className="sm:col-span-2 flex items-center gap-3">
                  <button type="submit" disabled={orgSaving} className="btn-primary h-9 text-[12px]">
                    {orgSaving ? <Spinner className="h-4 w-4 text-white" /> : "Save changes"}
                  </button>
                  {orgNote && <p className="text-[12px] text-muted">{orgNote}</p>}
                </div>
              )}
            </form>
            {!isAdmin && <p className="mt-3 text-[11px] text-muted">Only Admins and Owners can change these settings.</p>}
          </section>

          {/* Profile */}
          <section className="card p-6">
            <h2 className="text-[15px] font-bold text-ink">Profile</h2>
            <form onSubmit={saveProfile} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="fullName" className="label mb-1.5 block">Full name</label>
                <input id="fullName" value={fullName} onChange={(e) => setFullName(e.target.value)} className="input h-10" required />
              </div>
              <div>
                <label className="label mb-1.5 block">Email</label>
                <input value={user?.email ?? ""} disabled className="input h-10 bg-surface-elevated text-muted" aria-label="Email (read only)" />
              </div>
              <div className="sm:col-span-2 flex items-center gap-3">
                <button type="submit" className="btn-primary h-9 text-[12px]">Save profile</button>
                {profileNote && <p className="text-[12px] text-muted">{profileNote}</p>}
              </div>
            </form>
          </section>

          {/* Security */}
          <section className="card p-6">
            <h2 className="text-[15px] font-bold text-ink">Security</h2>
            <p className="mt-0.5 text-[11px] text-muted">Change your password. Sessions are short-lived JWTs; sign out on shared machines.</p>
            <form onSubmit={changePassword} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="currentPassword" className="label mb-1.5 block">Current password</label>
                <input id="currentPassword" type="password" required value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} className="input h-10" autoComplete="current-password" />
              </div>
              <div>
                <label htmlFor="newPassword" className="label mb-1.5 block">New password</label>
                <input id="newPassword" type="password" required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className="input h-10" placeholder="Minimum 8 characters" autoComplete="new-password" />
              </div>
              <div className="sm:col-span-2 flex items-center gap-3">
                <button type="submit" className="btn-primary h-9 text-[12px]">Change password</button>
                {passwordNote && <p className="text-[12px] text-muted">{passwordNote}</p>}
              </div>
            </form>
          </section>

          {/* Ruleset transparency */}
          <section className="card p-6">
            <h2 className="text-[15px] font-bold text-ink">Ruleset Applied to Every Audit</h2>
            {ruleset ? (
              <>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="chip bg-accent/10 text-[#a8b1f0] ring-1 ring-inset ring-brand-200">{ruleset.ruleset.name}</span>
                  <span className="chip bg-interactive text-muted ring-1 ring-inset ring-line">v{ruleset.ruleset.version}</span>
                </div>
                <p className="mt-3 rounded-lg border border-[#d7a642]/30 bg-[#d7a642]/10 px-4 py-3 text-[11px] leading-5 text-[#e3c878]">
                  <strong>Professional-use notice — </strong>{ruleset.ruleset.disclaimer}
                </p>
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-[640px]">
                    <thead className="bg-surface-elevated/[0.03]">
                      <tr><th className="th">Check</th><th className="th">Title</th><th className="th">Reference</th></tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {ruleset.rules.map((r) => (
                        <tr key={r.id}>
                          <td className="td font-mono text-[11px] text-muted">{r.id}</td>
                          <td className="td text-[12px] text-ink/80">{r.title}</td>
                          <td className="td max-w-[260px] text-[11px] leading-4 text-muted">{r.rule_reference}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <div className="flex justify-center py-6"><Spinner className="h-6 w-6" /></div>
            )}
          </section>

          {/* Interactive Product Tour */}
          <section className="card p-6" data-tour="settings-tour">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-[15px] font-bold text-ink">Interactive Product Tour</h2>
                <p className="mt-1 text-[12px] text-muted max-w-prose leading-relaxed">
                  Relaunch the guided walkthrough covering the audit command dashboard, intake workflows, and UCP 600 rulesets.
                </p>
              </div>
              <button
                type="button"
                onClick={startTour}
                className="btn-secondary h-9 gap-2 text-[12px]"
              >
                <Icons.sparkles width={14} height={14} className="text-accent" />
                <span>Replay Product Tour</span>
              </button>
            </div>
          </section>

          {/* Data & AI disclosure */}
          <section className="card p-6">
            <h2 className="text-[15px] font-bold text-ink">Data &amp; AI Disclosure</h2>
            <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12px] leading-6 text-muted">
              <li>Original documents are immutable — corrections are tracked as separate drafts, never written back into source files.</li>
              <li>Values extracted by the AI pipeline carry confidence estimates, which are not calibrated probabilities until validated on a held-out dataset.</li>
              <li>The rule engine is deterministic and independent of the LLM; AI explanations never invent rule references or document values.</li>
              <li>All audit actions are recorded in an immutable activity log visible on the audit overview.</li>
              <li>Documents are stored in private storage and are only accessible to your organization.</li>
            </ul>
            <p className="mt-4 border-t border-line pt-3 text-[10px] uppercase tracking-wider text-muted">TradeLoom v1.0.0 · UCP-600 Audit · Demo environment</p>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
