"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { useTour } from "@/components/TourGuide";
import { Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const ROLE_RANK: Record<string, number> = { viewer: 1, auditor: 2, commercial_manager: 3, admin: 4, owner: 5 };

interface ProviderStatusEntry {
  provider: string;
  enabled: boolean;
  model_name: string;
  key_set: boolean;
  key_hint: string;
  base_url: string;
  is_local: boolean;
  priority: number;
}

interface AiUsageResponse {
  summary: {
    total_calls: number;
    total_tokens: number;
    total_estimated_cost_usd: number;
    avg_latency_ms: number;
    success_rate: number;
  };
}

interface AiSettings {
  enabled: boolean;
  provider: string;
  openai_model: string;
  gemini_model: string;
  openai_key_set: boolean;
  gemini_key_set: boolean;
  openai_key_hint: string;
  gemini_key_hint: string;
  local_only_policy?: boolean;
  allowed_providers?: string[];
  task_routing?: Record<string, { provider: string; model: string }>;
  providers?: ProviderStatusEntry[];
  active_mode: string;
  active_model: string;
  active_source: string;
  environment_fallback_available: boolean;
}

const PROVIDER_LABELS: Record<string, string> = {
  openai: "OpenAI",
  gemini: "Google Gemini",
  anthropic: "Anthropic Claude",
  deepseek: "DeepSeek",
  llama: "Local / Custom API (Ollama, Groq, OpenRouter)",
  "": "Offline (deterministic)",
};

const CUSTOM_API_PRESETS = [
  { id: "ollama", label: "Ollama (Fine-tuned Local)", url: "http://localhost:11434/v1", model: "tradeloom-qwen" },
  { id: "groq", label: "Groq (Free Cloud API)", url: "https://api.groq.com/openai/v1", model: "llama-3.3-70b-versatile" },
  { id: "openrouter", label: "OpenRouter (Free Cloud API)", url: "https://openrouter.ai/api/v1", model: "meta-llama/llama-3.3-70b-instruct:free" },
] as const;

const ALL_PROVIDER_KEYS = ["openai", "gemini", "anthropic", "deepseek", "llama"] as const;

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
  const [usage, setUsage] = useState<AiUsageResponse | null>(null);
  const [provider, setProvider] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [localOnlyPolicy, setLocalOnlyPolicy] = useState(false);
  const [modelsByProv, setModelsByProv] = useState<Record<string, string>>({
    openai: "gpt-4o-mini",
    gemini: "gemini-1.5-flash",
    anthropic: "claude-3-5-sonnet-20241022",
    deepseek: "deepseek-chat",
    llama: "llama3.1",
  });
  const [keysByProv, setKeysByProv] = useState<Record<string, string>>({});
  const [llamaUrl, setLlamaUrl] = useState("http://localhost:11434/v1");
  const [taskRouting, setTaskRouting] = useState<Record<string, { provider: string; model: string }>>({
    extraction: { provider: "", model: "" },
    investigation: { provider: "", model: "" },
    verification: { provider: "", model: "" },
  });
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [selectedProvider, setSelectedProvider] = useState("openai");

  const load = async () => {
    if (!isAdmin) return;
    try {
      const [data, uData] = await Promise.all([
        api.get<AiSettings>("/api/v1/org/ai-settings"),
        api.get<AiUsageResponse>("/api/v1/org/ai-settings/usage?limit=50").catch(() => null),
      ]);
      setAi(data);
      if (uData) setUsage(uData);
      setEnabled(data.enabled);
      setProvider(data.provider);
      setSelectedProvider(data.provider || "openai");
      setLocalOnlyPolicy(Boolean(data.local_only_policy));
      const nextModels: Record<string, string> = {
        openai: data.openai_model || "gpt-4o-mini",
        gemini: data.gemini_model || "gemini-1.5-flash",
        anthropic: "claude-3-5-sonnet-20241022",
        deepseek: "deepseek-chat",
        llama: "llama3.1",
      };
      for (const p of data.providers ?? []) {
        if (p.model_name) nextModels[p.provider] = p.model_name;
        if (p.provider === "llama" && p.base_url) setLlamaUrl(p.base_url);
      }
      setModelsByProv(nextModels);
      setKeysByProv({});
      if (data.task_routing) {
        setTaskRouting({
          extraction: data.task_routing.extraction ?? { provider: "", model: "" },
          investigation: data.task_routing.investigation ?? { provider: "", model: "" },
          verification: data.task_routing.verification ?? { provider: "", model: "" },
        });
      }
    } catch {
      /* card stays in skeleton state */
    }
  };

  useEffect(() => { load(); }, [isAdmin]);

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setNote(null);
    setTestResult(null);
    try {
      const providersUpdate = ALL_PROVIDER_KEYS.map((p, idx) => ({
        provider: p,
        enabled: p === provider && enabled,
        model_name: (modelsByProv[p] || "").trim(),
        api_key: (keysByProv[p] || "").trim() || undefined,
        base_url: p === "llama" ? llamaUrl.trim() : undefined,
        priority: p === provider ? 1 : idx + 2,
      }));
      const body: Record<string, unknown> = {
        enabled,
        provider,
        local_only_policy: localOnlyPolicy,
        task_routing: taskRouting,
        openai_model: (modelsByProv.openai || "gpt-4o-mini").trim(),
        gemini_model: (modelsByProv.gemini || "gemini-1.5-flash").trim(),
        providers_update: providersUpdate,
      };
      if (keysByProv.openai?.trim()) body.openai_api_key = keysByProv.openai.trim();
      if (keysByProv.gemini?.trim()) body.gemini_api_key = keysByProv.gemini.trim();
      await api.put("/api/v1/org/ai-settings", body);
      setNote(enabled ? `Saved. New audits will use ${PROVIDER_LABELS[provider] ?? provider}.` : "Saved. AI refinement is off (offline extractor).");
      await load();
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  }

  async function clearKey(which: string) {
    setNote(null);
    try {
      await api.put("/api/v1/org/ai-settings", {
        providers_update: [{ provider: which, api_key: "__clear__" }],
      });
      setNote(`${PROVIDER_LABELS[which] ?? which} key removed.`);
      await load();
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Could not clear key.");
    }
  }

  const activeProvider = selectedProvider;
  const activeModel = modelsByProv[activeProvider] || "";
  const storedEntry = ai?.providers?.find((p) => p.provider === activeProvider);
  const activeKeyPresent = activeProvider === "llama" || Boolean(keysByProv[activeProvider]?.trim()) || Boolean(storedEntry?.key_set);

  async function test() {
    setTesting(true);
    setTestResult(null);
    try {
      const body: Record<string, string> = { provider: activeProvider, model: activeModel.trim() };
      const typed = (keysByProv[activeProvider] || "").trim();
      if (typed) body.api_key = typed;
      if (activeProvider === "llama" && llamaUrl.trim()) {
        body.base_url = llamaUrl.trim();
      }
      const res = await api.post<{ ok: boolean; model?: string; latency_ms?: number; endpoint?: string; error?: string }>(
        "/api/v1/org/ai-settings/test", body
      );
      setTestResult(res.ok
        ? { ok: true, message: `Connected to ${PROVIDER_LABELS[activeProvider] ?? activeProvider} (${res.model}) in ${res.latency_ms} ms` }
        : { ok: false, message: res.error || "Connection failed." });
    } catch (err) {
      setTestResult({ ok: false, message: err instanceof Error ? err.message : "Connection test failed." });
    } finally {
      setTesting(false);
    }
  }

  const modeChip = ai?.active_mode && ai.active_mode !== "offline"
    ? { text: `Active: ${PROVIDER_LABELS[ai.active_mode] ?? ai.active_mode} · ${ai.active_model}${ai.active_source === "environment" ? " (from .env)" : ""}`, tone: "bg-[#4cb782]/10 text-[#7fd3a5] ring-[#4cb782]/30" }
    : { text: "Extraction: Offline deterministic — no API key needed", tone: "bg-interactive text-muted ring-line" };

  return (
    <section className="card p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-accent/10 p-2.5 text-[#a8b1f0]"><Icons.shield width={20} height={20} /></div>
          <div>
            <h2 className="text-[15px] font-bold text-ink">AI Model Gateway &amp; Providers</h2>
            <p className="mt-0.5 text-[11px] leading-5 text-muted">
              Unified 5-provider Model Gateway (OpenAI, Gemini, Anthropic, DeepSeek, Ollama/Llama). Deterministic compliance rules remain immutable regardless of LLM availability.
            </p>
          </div>
        </div>
        <span className={`chip ring-1 ring-inset ${modeChip.tone}`}>{modeChip.text}</span>
      </div>

      {!isAdmin ? (
        <p className="mt-4 text-[12px] leading-6 text-muted">Only Admins and Owners can view or change AI provider settings.</p>
      ) : !ai ? (
        <div className="flex justify-center py-6"><Spinner className="h-6 w-6" /></div>
      ) : (
        <form onSubmit={save} className="mt-5 space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="flex flex-col">
              <label htmlFor="aiProvider" className="label mb-1.5 block">Default Provider</label>
              <select id="aiProvider" value={provider} onChange={(e) => { setProvider(e.target.value); setSelectedProvider(e.target.value || "openai"); setTestResult(null); }} className="input min-h-10 flex-1">
                <option value="">Offline (deterministic — no key)</option>
                <option value="openai">OpenAI (GPT)</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="deepseek">DeepSeek</option>
                <option value="llama">Local / Custom API (Ollama, Groq, OpenRouter)</option>
              </select>
            </div>
            <div className="flex flex-col">
              <span className="label mb-1.5 block select-none opacity-0" aria-hidden="true">Default Provider</span>
              <label className={`flex flex-1 cursor-pointer items-center justify-between gap-3 rounded-xl border px-4 py-2.5 transition ${enabled ? "border-brand-500 bg-accent/10" : "border-line bg-surface-elevated"}`}>
                <span>
                  <span className="block text-[12px] font-semibold text-ink">Enable AI Gateway</span>
                  <span className="block text-[10px] text-muted">Runs extraction &amp; investigation</span>
                </span>
                <span className="relative inline-flex shrink-0 items-center">
                  <input type="checkbox" className="peer sr-only" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} aria-label="Enable AI Gateway" />
                  <span aria-hidden="true" className={`h-[22px] w-10 rounded-full border transition-colors duration-150 ease-unslop motion-reduce:transition-none peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-accent ${enabled ? "border-accent bg-accent" : "border-line bg-interactive"} after:absolute after:left-[2px] after:top-1/2 after:h-4 after:w-4 after:-translate-y-1/2 after:rounded-full after:bg-white after:shadow-card after:transition-transform after:duration-150 after:ease-unslop after:motion-reduce:transition-none ${enabled ? "after:translate-x-[18px]" : "after:translate-x-0"}`} />
                </span>
              </label>
            </div>
            <div className="flex flex-col">
              <span className="label mb-1.5 block select-none opacity-0" aria-hidden="true">Default Provider</span>
              <label className={`flex flex-1 cursor-pointer items-center justify-between gap-3 rounded-xl border px-4 py-2.5 transition ${localOnlyPolicy ? "border-brand-500 bg-accent/10" : "border-line bg-surface-elevated"}`}>
                <span>
                  <span className="block text-[12px] font-semibold text-ink">Local-Only Privacy Policy</span>
                  <span className="block text-[10px] text-muted">Block cloud LLM egress</span>
                </span>
                <span className="relative inline-flex shrink-0 items-center">
                  <input type="checkbox" className="peer sr-only" checked={localOnlyPolicy} onChange={(e) => setLocalOnlyPolicy(e.target.checked)} aria-label="Local-Only Privacy Policy" />
                  <span aria-hidden="true" className={`h-[22px] w-10 rounded-full border transition-colors duration-150 ease-unslop motion-reduce:transition-none peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-accent ${localOnlyPolicy ? "border-accent bg-accent" : "border-line bg-interactive"} after:absolute after:left-[2px] after:top-1/2 after:h-4 after:w-4 after:-translate-y-1/2 after:rounded-full after:bg-white after:shadow-card after:transition-transform after:duration-150 after:ease-unslop after:motion-reduce:transition-none ${localOnlyPolicy ? "after:translate-x-[18px]" : "after:translate-x-0"}`} />
                </span>
              </label>
            </div>
          </div>

          <div>
            <p className="label mb-2">Providers</p>
            <div className="flex flex-wrap gap-2" role="tablist" aria-label="AI providers">
              {ALL_PROVIDER_KEYS.map((pKey) => {
                const pInfo = ai.providers?.find((x) => x.provider === pKey);
                const isSelected = pKey === selectedProvider;
                const keyReady = pKey === "llama" || Boolean(pInfo?.key_set);
                return (
                  <button
                    key={pKey}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    onClick={() => { setSelectedProvider(pKey); setTestResult(null); }}
                    className={`inline-flex h-9 items-center gap-2 rounded-md border px-3 text-[12px] font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-accent ${
                      isSelected
                        ? "border-accent/50 bg-accent/10 text-ink"
                        : "border-line bg-surface-elevated text-muted hover:text-ink"
                    }`}
                  >
                    <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${keyReady ? "bg-[#4cb782]" : "bg-muted/50"}`} />
                    {PROVIDER_LABELS[pKey]}
                    {provider === pKey && <span className="chip bg-accent/10 text-[#a8b1f0] ring-1 ring-inset ring-brand-200">Default</span>}
                  </button>
                );
              })}
            </div>

            <div className="mt-3 rounded-xl border border-line bg-surface-elevated p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[13px] font-semibold text-ink">{PROVIDER_LABELS[selectedProvider]}</p>
                {provider === selectedProvider ? (
                  <span className="chip bg-accent/10 text-[#a8b1f0] ring-1 ring-inset ring-brand-200">Default provider</span>
                ) : (
                  <button
                    type="button"
                    className="btn-secondary h-7 px-2.5 text-[11px]"
                    onClick={() => { setProvider(selectedProvider); setTestResult(null); }}
                  >
                    Set as default provider
                  </button>
                )}
              </div>
              {selectedProvider === "llama" && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="label">Presets:</span>
                  {CUSTOM_API_PRESETS.map((preset) => {
                    const isPresetActive = llamaUrl.trim().replace(/\/+$/, "") === preset.url;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() => {
                          setLlamaUrl(preset.url);
                          setModelsByProv({ ...modelsByProv, llama: preset.model });
                          setTestResult(null);
                        }}
                        className={`inline-flex h-8 items-center rounded-md border px-2.5 text-[11px] font-medium transition-colors duration-150 ease-unslop motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent ${
                          isPresetActive
                            ? "border-accent/50 bg-accent/10 text-ink"
                            : "border-line bg-interactive text-muted hover:text-ink"
                        }`}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>
              )}
              <div className={`mt-3 grid grid-cols-1 gap-4 ${selectedProvider === "llama" ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}>
                <div>
                  <label htmlFor="providerModel" className="label mb-1.5 block">Model</label>
                  <input
                    id="providerModel"
                    value={modelsByProv[selectedProvider] || ""}
                    onChange={(e) => setModelsByProv({ ...modelsByProv, [selectedProvider]: e.target.value })}
                    className="input h-9 font-mono text-[12px]"
                    placeholder={selectedProvider === "llama" ? "tradeloom-qwen" : undefined}
                  />
                </div>
                {selectedProvider === "llama" && (
                  <div>
                    <label htmlFor="llamaBaseUrl" className="label mb-1.5 block">Endpoint Base URL</label>
                    <input
                      id="llamaBaseUrl"
                      value={llamaUrl}
                      onChange={(e) => setLlamaUrl(e.target.value)}
                      className="input h-9 font-mono text-[12px]"
                      placeholder="http://localhost:11434/v1"
                    />
                  </div>
                )}
                <div>
                  <label htmlFor="providerApiKey" className="label mb-1.5 block">
                    {selectedProvider === "llama" ? "API Key (optional for local)" : "API Key"}{" "}
                    {storedEntry?.key_set && <span className="ml-1 normal-case text-[#7fd3a5]">· stored ••••{storedEntry.key_hint}</span>}
                  </label>
                  <input
                    id="providerApiKey"
                    type="password"
                    autoComplete="off"
                    value={keysByProv[selectedProvider] || ""}
                    onChange={(e) => setKeysByProv({ ...keysByProv, [selectedProvider]: e.target.value })}
                    className="input h-9 font-mono text-[12px]"
                    placeholder={
                      storedEntry?.key_set
                        ? "Enter a new key to replace"
                        : selectedProvider === "llama"
                          ? "Blank for Ollama, or Groq / OpenRouter key…"
                          : "Enter API key…"
                    }
                  />
                  {storedEntry?.key_set && (
                    <button type="button" className="btn-ghost mt-2 h-7 px-2 text-[11px] text-[#f0a3a3]" onClick={() => clearKey(selectedProvider)}>
                      Remove stored key
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>

          <details className="group rounded-xl border border-line bg-surface-elevated p-4">
            <summary className="label flex cursor-pointer list-none items-center justify-between">
              Task Routing Overrides
              <span aria-hidden="true" className="text-[14px] leading-none transition-transform duration-150 group-open:rotate-180">▾</span>
            </summary>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
              {(["extraction", "investigation", "verification"] as const).map((task) => (
                <div key={task}>
                  <label className="label mb-1 block capitalize">{task}</label>
                  <select
                    className="input h-9 text-[12px]"
                    value={taskRouting[task]?.provider || ""}
                    onChange={(e) =>
                      setTaskRouting({
                        ...taskRouting,
                        [task]: { provider: e.target.value, model: modelsByProv[e.target.value] || "" },
                      })
                    }
                  >
                    <option value="">Use Default Provider</option>
                    {ALL_PROVIDER_KEYS.map((pk) => (
                      <option key={pk} value={pk}>{PROVIDER_LABELS[pk]}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </details>

          {usage && (
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-line bg-surface-elevated p-4 sm:grid-cols-4">
              <div><p className="label">Gateway Calls</p><p className="mt-1 text-[16px] font-semibold tabular-nums text-ink">{usage.summary.total_calls}</p></div>
              <div><p className="label">Total Tokens</p><p className="mt-1 text-[16px] font-semibold tabular-nums text-ink">{usage.summary.total_tokens}</p></div>
              <div><p className="label">Est. Cost (USD)</p><p className="mt-1 text-[16px] font-semibold tabular-nums text-ink">${usage.summary.total_estimated_cost_usd.toFixed(4)}</p></div>
              <div><p className="label">Avg Latency</p><p className="mt-1 text-[16px] font-semibold tabular-nums text-ink">{usage.summary.avg_latency_ms} ms</p></div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <button type="submit" disabled={saving} className="btn-primary h-9 text-[12px]">
              {saving ? <Spinner className="h-4 w-4 text-white" /> : "Save AI settings"}
            </button>
            <button
              type="button"
              onClick={test}
              disabled={testing || !activeKeyPresent}
              className="btn-secondary h-9 text-[12px]"
            >
              {testing ? <Spinner className="h-4 w-4" /> : <Icons.refresh width={15} height={15} />}
              Test {PROVIDER_LABELS[activeProvider] ?? activeProvider} connection
            </button>
            {note && <p className="text-[12px] text-muted">{note}</p>}
          </div>

          {testResult && (
            <p role="status" className={`flex items-start gap-2 rounded-lg border px-3 py-2.5 text-[12px] leading-5 ${
              testResult.ok ? "border-[#4cb782]/30 bg-[#4cb782]/10 text-[#7fd3a5]" : "border-[#eb5757]/30 bg-[#eb5757]/10 text-[#f0a3a3]"
            }`}>
              {testResult.ok ? <Icons.check width={15} height={15} className="mt-0.5 shrink-0" /> : <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />}
              <span>{testResult.message}</span>
            </p>
          )}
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

  const [mfaEnroll, setMfaEnroll] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [mfaMsg, setMfaMsg] = useState<string | null>(null);
  const [secEvents, setSecEvents] = useState<{ id: string; event_type: string; outcome: string; ip_address: string; created_at: string | null }[]>([]);

  const [ruleset, setRuleset] = useState<Ruleset | null>(null);
  const [showAllRules, setShowAllRules] = useState(false);

  useEffect(() => {
    api.get<OrgInfo>("/api/v1/org").then((o) => { setOrg(o); setOrgName(o.name); setRetentionDays(o.retention_days); }).catch(() => undefined);
    api.get<Ruleset>("/api/v1/org/rules").then(setRuleset).catch(() => undefined);
  }, []);

  useEffect(() => { setFullName(user?.full_name ?? ""); }, [user]);

  useEffect(() => {
    if (!isAdmin) return;
    api.get<{ items: typeof secEvents }>("/api/v1/auth/security/events?limit=10")
      .then((r) => setSecEvents(r.items))
      .catch(() => undefined);
  }, [isAdmin]);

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

  async function enrollMfa() {
    setMfaMsg(null);
    try {
      const r = await api.post<{ secret: string; otpauth_uri: string }>("/api/v1/auth/mfa/enroll");
      setMfaEnroll(r);
    } catch (err) {
      setMfaMsg(err instanceof Error ? err.message : "Enrollment failed.");
    }
  }

  async function confirmMfa() {
    setMfaMsg(null);
    try {
      const r = await api.post<{ recovery_codes: string[] }>("/api/v1/auth/mfa/confirm", { code: mfaCode.trim() });
      setRecoveryCodes(r.recovery_codes);
      setMfaEnroll(null);
      setMfaCode("");
      setMfaMsg("Two-factor authentication enabled. Save your recovery codes somewhere safe.");
      await refreshUser();
    } catch (err) {
      setMfaMsg(err instanceof Error ? err.message : "Confirmation failed.");
    }
  }

  async function disableMfa() {
    setMfaMsg(null);
    try {
      await api.post("/api/v1/auth/mfa/disable", { code: disableCode.trim(), password: disablePassword });
      setDisableCode("");
      setDisablePassword("");
      setRecoveryCodes(null);
      setMfaMsg("Two-factor authentication disabled.");
      await refreshUser();
    } catch (err) {
      setMfaMsg(err instanceof Error ? err.message : "Could not disable MFA.");
    }
  }

  return (
    <AppShell>
      <div className="mx-auto w-full max-w-[1400px] px-4 py-6 sm:px-6">
        <h1 className="text-[22px] font-bold tracking-tight text-ink">Settings</h1>
        <p className="mt-0.5 text-[12px] text-muted">AI provider, organization, profile, security and the ruleset applied to every audit.</p>

        <div className="mt-6 space-y-5">
          {/* AI integration (top of settings — the MVP differentiator) */}
          <AiIntegrationSection isAdmin={isAdmin} />

          {/* Organized two-column grid: account/workspace forms left, reference panels right */}
          <div className="grid items-start gap-5 xl:grid-cols-2">
            <div className="space-y-5">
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

            {/* Two-factor authentication */}
            <div className="mt-6 border-t border-line pt-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-[13px] font-semibold text-ink">Two-factor authentication</h3>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {user?.mfa_enabled
                      ? "Enabled — an authenticator code is required at sign-in."
                      : "Not enabled. Add an authenticator app for an extra sign-in step."}
                  </p>
                </div>
                <span className={`chip ${user?.mfa_enabled ? "tone-ok" : "tone-neutral"}`}>
                  {user?.mfa_enabled ? "On" : "Off"}
                </span>
              </div>
              {mfaMsg && <p role="status" className="mt-3 text-[12px] text-muted">{mfaMsg}</p>}
              {!user?.mfa_enabled && !mfaEnroll && (
                <button type="button" onClick={enrollMfa} className="btn-secondary mt-3 h-9 text-[12px]">
                  Enable MFA
                </button>
              )}
              {mfaEnroll && (
                <div className="mt-4 space-y-3">
                  <p className="max-w-prose text-[12px] leading-5 text-muted">
                    Add this secret (or the otpauth URI) to your authenticator app, then enter the 6-digit code to confirm:
                  </p>
                  <code className="block break-all rounded-md bg-interactive px-3 py-2 font-mono text-[11px] text-ink/90">{mfaEnroll.secret}</code>
                  <code className="block break-all rounded-md bg-interactive px-3 py-2 font-mono text-[11px] text-muted">{mfaEnroll.otpauth_uri}</code>
                  <div className="flex items-center gap-2">
                    <input
                      aria-label="Authenticator code"
                      value={mfaCode}
                      onChange={(e) => setMfaCode(e.target.value)}
                      className="input h-9 w-40"
                      placeholder="123456"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                    />
                    <button type="button" onClick={confirmMfa} className="btn-primary h-9 text-[12px]">Confirm &amp; enable</button>
                  </div>
                </div>
              )}
              {recoveryCodes && (
                <div role="alert" className="mt-4 rounded-lg border border-[#d7a642]/30 bg-[#d7a642]/10 px-4 py-3">
                  <p className="text-[12px] font-semibold text-[#e3c878]">Save these recovery codes now — each works once and they will not be shown again.</p>
                  <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-[12px] text-ink/90 sm:grid-cols-4">
                    {recoveryCodes.map((c) => <li key={c}>{c}</li>)}
                  </ul>
                </div>
              )}
              {user?.mfa_enabled && (
                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="disablePassword" className="label mb-1.5 block">Current password</label>
                    <input id="disablePassword" type="password" value={disablePassword} onChange={(e) => setDisablePassword(e.target.value)} className="input h-9" autoComplete="current-password" />
                  </div>
                  <div>
                    <label htmlFor="disableCode" className="label mb-1.5 block">Authenticator code</label>
                    <input id="disableCode" value={disableCode} onChange={(e) => setDisableCode(e.target.value)} className="input h-9" placeholder="123456" inputMode="numeric" autoComplete="one-time-code" />
                  </div>
                  <div className="sm:col-span-2">
                    <button type="button" onClick={disableMfa} className="btn-danger h-9 text-[12px]">Disable MFA</button>
                  </div>
                </div>
              )}
            </div>

            {/* Security activity (admins/owners) */}
            {isAdmin && (
              <div className="mt-6 border-t border-line pt-5">
                <h3 className="text-[13px] font-semibold text-ink">Security activity</h3>
                <p className="mt-0.5 text-[11px] text-muted">Recent sign-in and account security events for your organization.</p>
                {secEvents.length === 0 ? (
                  <p className="mt-3 text-[12px] text-muted">No security events recorded yet.</p>
                ) : (
                  <ul className="mt-3 divide-y divide-white/5">
                    {secEvents.map((e) => (
                      <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2 text-[12px]">
                        <span>
                          <span className="font-medium text-ink/90">{e.event_type}</span>{" "}
                          <span className="text-muted">· {e.outcome}</span>
                        </span>
                        <span className="tabular-nums text-muted">
                          {e.created_at ? new Date(e.created_at).toLocaleString() : ""}{e.ip_address ? ` · ${e.ip_address}` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </section>
            </div>
            <div className="space-y-5">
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
                      {(showAllRules ? ruleset.rules : ruleset.rules.slice(0, 6)).map((r) => (
                        <tr key={r.id}>
                          <td className="td font-mono text-[11px] text-muted">{r.id}</td>
                          <td className="td text-[12px] text-ink/80">{r.title}</td>
                          <td className="td max-w-[260px] text-[11px] leading-4 text-muted">{r.rule_reference}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {ruleset.rules.length > 6 && (
                  <div className="mt-4 flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => setShowAllRules((v) => !v)}
                      aria-expanded={showAllRules}
                      className="btn-secondary h-9 gap-2 text-[12px]"
                    >
                      <Icons.chevronDown
                        width={14}
                        height={14}
                        className={`transition-transform duration-150 ease-unslop motion-reduce:transition-none ${showAllRules ? "rotate-180" : ""}`}
                      />
                      {showAllRules ? "Show less" : `Show more (${ruleset.rules.length - 6} more checks)`}
                    </button>
                    <p className="tabular text-[11px] text-muted">
                      Showing {showAllRules ? ruleset.rules.length : 6} of {ruleset.rules.length} checks
                    </p>
                  </div>
                )}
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
                <Icons.compass width={14} height={14} />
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
        </div>
      </div>
    </AppShell>
  );
}
