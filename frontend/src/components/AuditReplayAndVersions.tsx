"use client";

import { ChangeEvent, useCallback, useEffect, useState } from "react";
import { api, API_URL, getToken } from "@/lib/api";
import type { AuditDocument } from "@/lib/types";
import { EmptyState, Spinner } from "./ConfidenceBar";
import { Icons } from "./Icons";

interface RevisionChange {
  field: string;
  change_type: string;
  old_value: string;
  new_value: string;
  old_page: number | null;
  new_page: number | null;
}

interface CompareResponse {
  base_document_id: string;
  base_version: number;
  target_document_id: string;
  target_version: number;
  changed_count: number;
  unchanged_count: number;
  changes: RevisionChange[];
}

interface ReplayRun {
  id: string;
  replay_mode: string;
  ruleset_version: string;
  regulatory_edition: string;
  model_provider: string;
  model_name: string;
  prompt_version: string;
  historical_summary: Record<string, number>;
  replay_summary: { discrepancies?: number; is_historical_mutation?: boolean; counts?: Record<string, number> };
  diff_summary: {
    unchanged?: number;
    new_discrepancy?: number;
    no_longer_triggered?: number;
    items?: { rule_id: string; title: string; historical_result: string; replay_result: string; delta: string }[];
  };
  created_at: string | null;
}

export function AuditReplayAndVersions({
  auditId,
  documents,
  canEdit,
  onChanged,
}: {
  auditId: string;
  documents: AuditDocument[];
  canEdit: boolean;
  onChanged: () => Promise<void>;
}) {
  const [selectedDocId, setSelectedDocId] = useState<string>(documents[0]?.id ?? "");
  const [versions, setVersions] = useState<AuditDocument[]>([]);
  const [compare, setCompare] = useState<CompareResponse | null>(null);
  const [replays, setReplays] = useState<ReplayRun[]>([]);
  const [replayMode, setReplayMode] = useState<"original_config" | "updated_ruleset" | "model_override">("original_config");
  const [rulesetVersion, setRulesetVersion] = useState("1.0.0");
  const [regulatoryEdition, setRegulatoryEdition] = useState("UCP600-2007/ISBP821-2023");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadVersions = useCallback(async (docId: string) => {
    if (!docId) return;
    try {
      const res = await api.get<{ items: AuditDocument[] }>(`/api/v1/documents/${docId}/versions`);
      setVersions(res.items);
      if (res.items.length >= 2) {
        const prev = res.items[res.items.length - 2];
        const curr = res.items[res.items.length - 1];
        const diff = await api.get<CompareResponse>(`/api/v1/documents/${prev.id}/compare/${curr.id}`);
        setCompare(diff);
      } else {
        setCompare(null);
      }
    } catch {
      setVersions([]);
    }
  }, []);

  const loadReplays = useCallback(async () => {
    try {
      const res = await api.get<{ items: ReplayRun[] }>(`/api/v1/audits/${auditId}/replays`);
      setReplays(res.items);
    } catch {
      setReplays([]);
    }
  }, [auditId]);

  useEffect(() => {
    if (selectedDocId) loadVersions(selectedDocId).catch(() => undefined);
  }, [selectedDocId, loadVersions]);

  useEffect(() => {
    loadReplays().catch(() => undefined);
  }, [loadReplays]);

  async function handleUploadRevision(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !selectedDocId) return;
    setBusy("upload");
    setError(null);
    setMessage(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const token = getToken();
      const resp = await fetch(`${API_URL}/api/v1/documents/${selectedDocId}/versions`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: "Version upload failed." }));
        throw new Error(err.detail || "Version upload failed.");
      }
      const data = await resp.json();
      setMessage(
        `Uploaded v${data.document.version}: ${data.revision_impact.changed_count} changed field(s), ` +
        `${data.revision_impact.impacted_findings.length} prior finding(s) flagged for review.`
      );
      await loadVersions(data.document.id);
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload document revision.");
    } finally {
      setBusy(null);
      e.target.value = "";
    }
  }

  async function handleReplay() {
    setBusy("replay");
    setError(null);
    setMessage(null);
    try {
      const run = await api.post<ReplayRun>(`/api/v1/audits/${auditId}/replay`, {
        replay_mode: replayMode,
        ruleset_version: rulesetVersion,
        regulatory_edition: regulatoryEdition,
      });
      setMessage(
        `Audit replay (${run.replay_mode}) finished cleanly without modifying historical findings: ` +
        `${run.diff_summary.new_discrepancy ?? 0} new discrepancy, ${run.diff_summary.no_longer_triggered ?? 0} cleared.`
      );
      await loadReplays();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Audit replay failed.");
    } finally {
      setBusy(null);
    }
  }

  const latestReplay = replays[0] ?? null;

  return (
    <div className="space-y-5">
      {message && (
        <div className="rounded-md border border-ok/30 bg-ok/10 px-4 py-2.5 text-[12px] text-ok">
          {message}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">
          {error}
        </div>
      )}

      {/* Document Version Lineage & Side-by-Side Comparison */}
      <div className="rounded-lg border border-line bg-surface p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-[14px] font-semibold text-ink">Immutable Document Revisions & Impact Analysis</h3>
            <p className="text-[11px] text-muted">
              Original files are preserved immutably; uploading a revision compares fields and flags affected prior findings without silently closing history.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select document lineage"
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
              className="h-8 rounded-md border border-line bg-surface-elevated px-2.5 text-[12px] text-ink"
            >
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.original_filename} (v{d.version})
                </option>
              ))}
            </select>
            {canEdit && selectedDocId && (
              <label className="btn-secondary h-8 cursor-pointer text-[12px]">
                <Icons.upload width={13} height={13} />
                <span>{busy === "upload" ? "Uploading…" : "Upload New Version"}</span>
                <input type="file" accept=".pdf,image/*" className="hidden" onChange={handleUploadRevision} disabled={busy !== null} />
              </label>
            )}
          </div>
        </div>

        {versions.length > 0 ? (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {versions.map((v) => (
              <div key={v.id} className="rounded-md border border-line bg-surface-elevated p-3 text-[11px]">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-accent">v{v.version}</span>
                  <span className="rounded bg-surface px-1.5 py-0.5 text-[10px] text-muted">{v.status}</span>
                </div>
                <div className="mt-1 truncate font-medium text-ink">{v.original_filename}</div>
                <div className="mt-0.5 font-mono text-[10px] text-muted">SHA-256: {(v.sha256 || "").slice(0, 14)}…</div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState title="No document versions loaded" hint="Select a document to inspect immutable revision history." />
        )}

        {compare && (
          <div className="rounded-md border border-line bg-[#0f131c] p-3">
            <div className="text-[12px] font-semibold text-ink">
              Side-by-Side Comparison: v{compare.base_version} → v{compare.target_version} ({compare.changed_count} changed, {compare.unchanged_count} unchanged)
            </div>
            {compare.changes.length === 0 ? (
              <p className="mt-1 text-[11px] text-muted">No extracted field changes detected between these versions.</p>
            ) : (
              <div className="mt-2 space-y-1.5">
                {compare.changes.map((c, idx) => (
                  <div key={idx} className="grid grid-cols-1 gap-2 rounded border border-line/60 bg-surface px-3 py-2 text-[11px] md:grid-cols-4">
                    <span className="font-mono text-ink">{c.field} ({c.change_type})</span>
                    <span className="text-danger line-through">{c.old_value || "(empty)"}</span>
                    <span className="text-ok">{c.new_value || "(empty)"}</span>
                    <span className="text-muted">p.{c.old_page ?? "—"} → p.{c.new_page ?? "—"}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Reproducible Audit Replay */}
      <div className="rounded-lg border border-line bg-surface p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-[14px] font-semibold text-ink">Reproducible Audit Replay</h3>
            <p className="text-[11px] text-muted">
              Re-evaluate checks using pinned document versions without modifying historical findings.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Replay mode"
              value={replayMode}
              onChange={(e) => setReplayMode(e.target.value as "original_config" | "updated_ruleset" | "model_override")}
              className="h-8 rounded-md border border-line bg-surface-elevated px-2.5 text-[12px] text-ink"
            >
              <option value="original_config">Original Config</option>
              <option value="updated_ruleset">Updated Ruleset</option>
              <option value="model_override">Model Override</option>
            </select>
            <input
              aria-label="Ruleset version"
              value={rulesetVersion}
              onChange={(e) => setRulesetVersion(e.target.value)}
              placeholder="Ruleset version"
              className="h-8 w-24 rounded-md border border-line bg-surface-elevated px-2 text-[12px] text-ink"
            />
            <input
              aria-label="Regulatory edition"
              value={regulatoryEdition}
              onChange={(e) => setRegulatoryEdition(e.target.value)}
              placeholder="Regulatory edition"
              className="h-8 w-44 rounded-md border border-line bg-surface-elevated px-2 text-[12px] text-ink"
            />
            {canEdit && (
              <button onClick={handleReplay} disabled={busy !== null} className="btn-primary h-8 text-[12px]">
                {busy === "replay" ? <Spinner className="h-3.5 w-3.5 text-white" /> : <Icons.refresh width={13} height={13} />}
                <span>Run Audit Replay</span>
              </button>
            )}
          </div>
        </div>

        {latestReplay ? (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4 text-[11px]">
              <div className="rounded border border-line bg-surface-elevated p-2.5">
                <div className="text-muted">Historical Discrepancies</div>
                <div className="mt-1 text-[16px] font-semibold text-ink">{latestReplay.historical_summary.discrepancies ?? 0}</div>
              </div>
              <div className="rounded border border-line bg-surface-elevated p-2.5">
                <div className="text-muted">Replayed Discrepancies</div>
                <div className="mt-1 text-[16px] font-semibold text-ink">{latestReplay.replay_summary.discrepancies ?? 0}</div>
              </div>
              <div className="rounded border border-line bg-surface-elevated p-2.5">
                <div className="text-muted">New Discrepancies</div>
                <div className="mt-1 text-[16px] font-semibold text-warn">{latestReplay.diff_summary.new_discrepancy ?? 0}</div>
              </div>
              <div className="rounded border border-line bg-surface-elevated p-2.5">
                <div className="text-muted">No Longer Triggered</div>
                <div className="mt-1 text-[16px] font-semibold text-ok">{latestReplay.diff_summary.no_longer_triggered ?? 0}</div>
              </div>
            </div>
            <div className="max-h-60 overflow-y-auto rounded border border-line bg-[#0f131c] p-2.5 text-[11px]">
              {(latestReplay.diff_summary.items || []).filter((i) => i.delta !== "unchanged" || i.replay_result !== "not_applicable").slice(0, 12).map((item) => (
                <div key={item.rule_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line/40 py-1.5 last:border-b-0">
                  <span className="font-mono text-ink">{item.rule_id}: {item.title}</span>
                  <span className="font-mono text-muted">
                    {item.historical_result} → {item.replay_result} ({item.delta})
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <EmptyState title="No replay runs yet" hint="Run an audit replay to compare historical outputs against updated configurations safely." />
        )}
      </div>
    </div>
  );
}
