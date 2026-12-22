"use client";

import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import AppShell from "@/components/AppShell";
import { CHART_AXIS, CHART_GRID, ChartCard, ChartTooltip } from "@/components/charts";
import { EmptyState, Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";

interface EvalDatasetItem {
  id: string;
  name: string;
  description: string;
  dataset_type: string;
  task_type: string;
  case_count: number;
  created_at: string | null;
}

interface EvalRunItem {
  id: string;
  dataset_id: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  metrics: Record<string, number>;
  avg_latency_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
  created_at: string | null;
}

interface FeedbackItem {
  id: string;
  audit_id: string | null;
  finding_id: string | null;
  feedback_type: string;
  notes: string;
  validation_status: string;
  created_at: string | null;
}

interface SFTManifestItem {
  id: string;
  name: string;
  total_samples: number;
  train_count: number;
  val_count: number;
  test_count: number;
  duplicates_removed: number;
  pii_redacted_count: number;
}

export default function EvalLabPage() {
  const [datasets, setDatasets] = useState<EvalDatasetItem[]>([]);
  const [runs, setRuns] = useState<EvalRunItem[]>([]);
  const [feedback, setFeedback] = useState<FeedbackItem[]>([]);
  const [sftLists, setSftLists] = useState<SFTManifestItem[]>([]);
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [provider, setProvider] = useState("deterministic-eval");
  const [modelName, setModelName] = useState("grounding-baseline-v1");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    const [dRes, rRes, fRes, sRes] = await Promise.all([
      api.get<{ items: EvalDatasetItem[] }>("/api/v1/eval-lab/datasets"),
      api.get<{ items: EvalRunItem[] }>("/api/v1/eval-lab/runs"),
      api.get<{ items: FeedbackItem[] }>("/api/v1/eval-lab/feedback"),
      api.get<{ items: SFTManifestItem[] }>("/api/v1/eval-lab/sft-datasets"),
    ]);
    setDatasets(dRes.items);
    setRuns(rRes.items);
    setFeedback(fRes.items);
    setSftLists(sRes.items);
    if (!selectedDatasetId && dRes.items[0]) {
      setSelectedDatasetId(dRes.items[0].id);
    }
  }, [selectedDatasetId]);

  useEffect(() => {
    loadAll().catch((e) => setError(e instanceof Error ? e.message : "Failed to load Evaluation Lab."));
  }, [loadAll]);

  async function handleSeedDataset() {
    setBusy("seed");
    setError(null);
    setMessage(null);
    try {
      const ds = await api.post<EvalDatasetItem>("/api/v1/eval-lab/datasets/seed", {});
      setSelectedDatasetId(ds.id);
      setMessage(`Seeded benchmark dataset "${ds.name}" (${ds.case_count} cases).`);
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to seed benchmark dataset.");
    } finally {
      setBusy(null);
    }
  }

  async function handleRunEval() {
    if (!selectedDatasetId) return;
    setBusy("run");
    setError(null);
    setMessage(null);
    try {
      const run = await api.post<EvalRunItem>("/api/v1/eval-lab/runs", {
        dataset_id: selectedDatasetId,
        provider,
        model_name: modelName,
        prompt_version: "v1",
        use_model_gateway: false,
      });
      setMessage(`Completed evaluation run (${run.provider}/${run.model_name}): exact_match=${Math.round((run.metrics.exact_match_accuracy ?? 0) * 100)}%.`);
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Evaluation run failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleValidateFeedback(id: string, decision: "validated" | "rejected") {
    setBusy(id);
    try {
      await api.post(`/api/v1/eval-lab/feedback/${id}/validate`, { decision });
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Feedback validation failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleCurateSFT() {
    setBusy("sft");
    setError(null);
    try {
      const cur = await api.post<SFTManifestItem>("/api/v1/eval-lab/sft-datasets/curate", {
        name: "TradeLoom Offline Curated SFT Split",
      });
      setMessage(`Curated ${cur.total_samples} verified samples (train=${cur.train_count}, val=${cur.val_count}, test=${cur.test_count}, deduped=${cur.duplicates_removed}).`);
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "SFT curation failed.");
    } finally {
      setBusy(null);
    }
  }

  const chartData = runs.slice(0, 6).map((r) => ({
    name: `${r.provider}/${r.model_name}`.slice(0, 22),
    exact: Math.round((r.metrics.exact_match_accuracy ?? 0) * 100),
    regAcc: Math.round((r.metrics.regulatory_ref_accuracy ?? 0) * 100),
    support: Math.round((r.metrics.evidence_support_rate ?? 0) * 100),
  }));

  return (
    <AppShell>
      <div className="mx-auto max-w-[1320px] space-y-5 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-ink">Model Evaluation Lab & Feedback Loop</h1>
            <p className="mt-1 text-[12px] text-muted">
              Reproducible benchmark evaluation, regulatory citation accuracy, reviewer feedback validation, and offline SFT curation without auto-swapping production models.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={handleSeedDataset} disabled={busy !== null} className="btn-secondary h-9 text-[12px]">
              <Icons.sparkles width={14} height={14} />
              <span>{busy === "seed" ? "Seeding…" : "Seed Benchmark Suite"}</span>
            </button>
            <button onClick={handleCurateSFT} disabled={busy !== null} className="btn-secondary h-9 text-[12px]">
              <Icons.fileText width={14} height={14} />
              <span>{busy === "sft" ? "Curating…" : "Curate Offline SFT Split"}</span>
            </button>
          </div>
        </div>

        {message && (
          <div className="rounded-md border border-ok/30 bg-ok/10 px-4 py-2.5 text-[12px] text-ok">{message}</div>
        )}
        {error && (
          <div role="alert" className="rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</div>
        )}

        {/* Evaluation Runner */}
        <div className="rounded-lg border border-line bg-surface p-4">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Evaluation dataset"
              value={selectedDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="h-9 rounded-md border border-line bg-surface-elevated px-3 text-[12px] text-ink"
            >
              <option value="">Select dataset…</option>
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>{d.name} ({d.case_count} cases)</option>
              ))}
            </select>
            <select
              aria-label="Evaluation provider"
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="h-9 rounded-md border border-line bg-surface-elevated px-3 text-[12px] text-ink"
            >
              <option value="deterministic-eval">deterministic-eval</option>
              <option value="openai">openai</option>
              <option value="gemini">gemini</option>
              <option value="anthropic">anthropic</option>
              <option value="deepseek">deepseek</option>
              <option value="llama">llama (local)</option>
            </select>
            <input
              aria-label="Model identifier"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              className="h-9 rounded-md border border-line bg-surface-elevated px-3 text-[12px] text-ink"
            />
            <button onClick={handleRunEval} disabled={!selectedDatasetId || busy !== null} className="btn-primary h-9 text-[12px]">
              {busy === "run" ? <Spinner className="h-4 w-4 text-white" /> : <Icons.refresh width={14} height={14} />}
              <span>Run Benchmark</span>
            </button>
          </div>
        </div>

        {/* Metrics Chart & Run History */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-6">
            <ChartCard title="Model Comparison Metrics (%)" subtitle="Exact Match vs Regulatory Citation Accuracy">
              {chartData.length === 0 ? (
                <EmptyState title="No evaluation runs yet" hint="Seed a dataset and launch a benchmark run to compare models." />
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={chartData}>
                    <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="name" stroke={CHART_AXIS} tick={{ fill: CHART_AXIS, fontSize: 11 }} />
                    <YAxis domain={[0, 100]} stroke={CHART_AXIS} tick={{ fill: CHART_AXIS, fontSize: 11 }} />
                    <Tooltip content={<ChartTooltip />} />
                    <Bar dataKey="exact" name="Exact Match %" fill="#6366f1" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="regAcc" name="Regulatory Accuracy %" fill="#4cb782" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </ChartCard>
          </div>

          <div className="rounded-lg border border-line bg-surface p-4 lg:col-span-6">
            <h3 className="text-[14px] font-semibold text-ink">Evaluation Runs ({runs.length})</h3>
            {runs.length === 0 ? (
              <p className="mt-3 text-[12px] text-muted">No recorded runs yet.</p>
            ) : (
              <div className="mt-3 max-h-60 space-y-2 overflow-y-auto">
                {runs.map((r) => (
                  <div key={r.id} className="rounded-md border border-line bg-surface-elevated p-3 text-[11px]">
                    <div className="flex items-center justify-between font-medium text-ink">
                      <span>{r.provider} / {r.model_name}</span>
                      <span className="font-mono text-ok">Exact {Math.round((r.metrics.exact_match_accuracy ?? 0) * 100)}%</span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-3 font-mono text-[10px] text-muted">
                      <span>RegAcc: {Math.round((r.metrics.regulatory_ref_accuracy ?? 0) * 100)}%</span>
                      <span>FAR: {Math.round((r.metrics.false_acceptance_rate ?? 0) * 100)}%</span>
                      <span>Disagreement: {Math.round((r.metrics.disagreement_detection_rate ?? 0) * 100)}%</span>
                      <span>Latency: {r.avg_latency_ms}ms</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Reviewer Feedback & Offline SFT Curation */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-line bg-surface p-4">
            <h3 className="text-[14px] font-semibold text-ink">Reviewer Feedback Governance ({feedback.length})</h3>
            <p className="mt-0.5 text-[11px] text-muted">Feedback remains pending until explicitly validated before curated dataset entry.</p>
            {feedback.length === 0 ? (
              <p className="mt-3 text-[12px] text-muted">No reviewer feedback entries recorded yet.</p>
            ) : (
              <div className="mt-3 space-y-2">
                {feedback.map((f) => (
                  <div key={f.id} className="flex items-center justify-between gap-2 rounded border border-line bg-surface-elevated p-2.5 text-[11px]">
                    <div>
                      <div className="font-mono text-ink">{f.feedback_type} · {f.validation_status}</div>
                      {f.notes && <div className="text-muted">{f.notes}</div>}
                    </div>
                    {f.validation_status === "pending_validation" && (
                      <div className="flex gap-1.5">
                        <button onClick={() => handleValidateFeedback(f.id, "validated")} className="btn-secondary h-7 px-2 text-[10px]">Validate</button>
                        <button onClick={() => handleValidateFeedback(f.id, "rejected")} className="btn-ghost h-7 px-2 text-[10px]">Reject</button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-lg border border-line bg-surface p-4">
            <h3 className="text-[14px] font-semibold text-ink">Offline Curated SFT Manifests ({sftLists.length})</h3>
            <p className="mt-0.5 text-[11px] text-muted">Deduplicated, PII-scrubbed train/val/test splits — training must be explicitly triggered offline.</p>
            {sftLists.length === 0 ? (
              <p className="mt-3 text-[12px] text-muted">Click &ldquo;Curate Offline SFT Split&rdquo; above to generate a validated dataset manifest.</p>
            ) : (
              <div className="mt-3 space-y-2">
                {sftLists.map((s) => (
                  <div key={s.id} className="rounded border border-line bg-surface-elevated p-2.5 text-[11px]">
                    <div className="font-medium text-ink">{s.name}</div>
                    <div className="mt-1 font-mono text-[10px] text-muted">
                      Total: {s.total_samples} (train {s.train_count} / val {s.val_count} / test {s.test_count}) · Dedup: {s.duplicates_removed} · PII scrubbed: {s.pii_redacted_count}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
