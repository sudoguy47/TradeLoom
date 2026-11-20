"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { AuditDocument, ComparisonMatrixResponse, MatrixCell, MatrixColumn, MatrixRow } from "@/lib/types";
import { ConfidenceBar, Spinner } from "./ConfidenceBar";
import { Icons } from "./Icons";

const TYPE_LABEL: Record<string, string> = {
  lc: "LC",
  commercial_invoice: "Invoice",
  packing_list: "Packing List",
  bill_of_lading: "B/L",
  certificate_of_origin: "COO",
  insurance_certificate: "Insurance",
  inspection_certificate: "Inspection",
  other: "Other",
};

const humanize = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

export function CrossDocumentComparison({
  auditId,
  documents,
}: {
  auditId?: string;
  documents: AuditDocument[];
}) {
  const [matrix, setMatrix] = useState<ComparisonMatrixResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selectedField, setSelectedField] = useState<string | null>(null);
  const [stateFilter, setStateFilter] = useState<"all" | "match" | "mismatch" | "partial" | "missing">("all");

  useEffect(() => {
    let cancelled = false;
    if (!auditId) {
      setLoading(false);
      return;
    }

    setLoading(true);
    setFailed(null);

    api
      .get<ComparisonMatrixResponse>(`/api/v1/audits/${auditId}/comparison-matrix`)
      .then((data) => {
        if (cancelled) return;
        setMatrix(data);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setFailed(err instanceof Error ? err.message : "Failed to load comparison matrix.");
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [auditId]);

  const columns: MatrixColumn[] = useMemo(() => matrix?.columns ?? [], [matrix]);
  const rows: MatrixRow[] = useMemo(() => matrix?.rows ?? [], [matrix]);
  const counts = useMemo(
    () => matrix?.counts ?? { match: 0, mismatch: 0, partial: 0, missing: 0 },
    [matrix]
  );

  const filteredRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((r) => {
      if (stateFilter !== "all" && r.state !== stateFilter) return false;
      if (!q) return true;
      return (
        r.field.toLowerCase().includes(q) ||
        r.field_label.toLowerCase().includes(q) ||
        Object.values(r.cells).some((c) => (c?.value ?? "").toLowerCase().includes(q))
      );
    });
  }, [rows, query, stateFilter]);

  const selected = selectedField ? rows.find((r) => r.field === selectedField) ?? null : null;

  if (loading) {
    return (
      <div className="card flex items-center justify-center gap-3 p-14 text-muted">
        <Spinner className="h-6 w-6" />
        <span className="text-[13px]">Loading consolidated cross-document comparison matrix…</span>
      </div>
    );
  }

  if (documents.length === 0) {
    return <div className="card p-10 text-center text-[13px] text-muted">Upload documents to build the cross-document comparison matrix.</div>;
  }

  const cellTone = (state: string, cell: MatrixCell | null) => {
    if (!cell || !cell.value.trim()) return "bg-white/[0.02] text-muted/60";
    if (state === "mismatch") return "bg-[#eb5757]/10 text-[#f0a3a3]";
    return "text-ink/90";
  };

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-4">
      {/* Matrix */}
      <div className="xl:col-span-3">
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3.5">
            <div className="relative min-w-[200px] flex-1">
              <Icons.search width={15} height={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter by field name or value…"
                aria-label="Filter comparison fields"
                className="input h-8 pl-9 text-[12px]"
              />
            </div>

            {/* Quick status filter pills */}
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <button
                type="button"
                onClick={() => setStateFilter("all")}
                className={`rounded-full px-2.5 py-1 font-medium transition-colors ${
                  stateFilter === "all" ? "bg-accent text-white" : "bg-surface-elevated text-muted hover:text-ink"
                }`}
              >
                All ({rows.length})
              </button>
              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "mismatch" ? "all" : "mismatch")}
                className={`flex items-center gap-1 rounded-full px-2.5 py-1 font-medium transition-colors ${
                  stateFilter === "mismatch" ? "bg-danger text-white" : "bg-danger/10 text-[#f0a3a3] hover:bg-danger/20"
                }`}
              >
                <span className="h-1.5 w-1.5 rounded-full bg-danger" aria-hidden="true" />
                Mismatches ({counts.mismatch})
              </button>
              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "match" ? "all" : "match")}
                className={`flex items-center gap-1 rounded-full px-2.5 py-1 font-medium transition-colors ${
                  stateFilter === "match" ? "bg-ok text-white" : "bg-ok/10 text-[#72d49e] hover:bg-ok/20"
                }`}
              >
                <span className="h-1.5 w-1.5 rounded-full bg-ok" aria-hidden="true" />
                Matches ({counts.match})
              </button>
              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "partial" ? "all" : "partial")}
                className={`flex items-center gap-1 rounded-full px-2.5 py-1 font-medium transition-colors ${
                  stateFilter === "partial" ? "bg-warn text-surface" : "bg-warn/10 text-warn hover:bg-warn/20"
                }`}
              >
                Partial ({counts.partial})
              </button>
            </div>
          </div>

          {failed && <p className="border-b border-line bg-warn/5 px-5 py-2 text-[11px] text-[#e3c878]">{failed}</p>}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse">
              <thead>
                <tr>
                  <th className="th w-56 border-b border-line bg-white/[0.02]" scope="col">Field</th>
                  {columns.map((col) => (
                    <th key={col.document_id} className="th border-b border-line bg-white/[0.02]" scope="col">
                      <span className="block">{TYPE_LABEL[col.document_type] ?? humanize(col.document_type)}</span>
                      <span className="mt-0.5 block max-w-[150px] truncate font-mono text-[10px] font-normal normal-case tracking-normal text-muted/70" title={col.original_filename}>
                        {col.original_filename}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {filteredRows.map(({ field, field_label, cells, state }) => (
                  <tr
                    key={field}
                    onClick={() => setSelectedField(field === selectedField ? null : field)}
                    className={`cursor-pointer transition-colors hover:bg-white/[0.03] ${selectedField === field ? "bg-accent/5" : ""}`}
                    aria-selected={selectedField === field}
                  >
                    <th scope="row" className="td font-medium text-ink/85">
                      <div className="flex items-center gap-2">
                        <span>{field_label}</span>
                        {state === "mismatch" && (
                          <span className="rounded bg-danger/20 px-1.5 py-0.5 font-mono text-[9px] uppercase text-danger">
                            Diff
                          </span>
                        )}
                      </div>
                    </th>
                    {columns.map((col) => {
                      const cell = cells[col.document_type];
                      const pending = cell?.verification_status === "pending";
                      const corrected = cell?.verification_status === "corrected";
                      return (
                        <td key={col.document_id} className={`td max-w-[220px] align-middle ${cellTone(state, cell)}`}>
                          {cell && cell.value.trim() ? (
                            <span className="flex items-start gap-1.5">
                              {pending && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warn" title="Pending verification" aria-label="Pending verification" />}
                              {corrected && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-info" title="Corrected value" aria-label="Corrected value" />}
                              <span className="break-words font-mono text-[11px] leading-5" title={cell.value}>{cell.value}</span>
                            </span>
                          ) : (
                            <span className="font-mono text-[11px] text-muted/40">—</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {filteredRows.length === 0 && (
                  <tr>
                    <td colSpan={columns.length + 1} className="td py-8 text-center text-muted">
                      No fields match the current filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-2.5 text-[11px] text-muted">
            <span>
              {rows.length} fields across {columns.length} document types · {counts.match} matching · {counts.mismatch} discrepancies · {counts.partial} partial
            </span>
            <span className="hidden sm:inline">Select any row for field provenance →</span>
          </div>
        </div>
      </div>

      {/* Field detail panel */}
      <aside className="xl:col-span-1">
        <div className="card sticky top-4 p-5">
          {selected ? (
            <>
              <p className="label">Field Verification Provenance</p>
              <h3 className="mt-1.5 text-[15px] font-semibold tracking-[-0.011em] text-ink">{selected.field_label}</h3>
              <p className="mt-1 text-[11px] text-muted">Comparing extracted raw and normalized values with page anchors.</p>

              <ul className="mt-4 space-y-3">
                {columns.map((col) => {
                  const cell = selected.cells[col.document_type];
                  return (
                    <li key={col.document_id} className="rounded-md border border-line bg-surface-elevated p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">{col.label}</span>
                        {cell && <ConfidenceBar value={cell.confidence} />}
                      </div>
                      <p className="mt-1.5 break-words font-mono text-[12px] leading-5 text-ink/90">
                        {cell?.value?.trim() ? cell.value : <span className="text-muted/50">— not extracted —</span>}
                      </p>
                      {cell?.evidence_text && (
                        <p className="mt-1.5 border-l-2 border-accent/40 pl-2 text-[10px] italic leading-4 text-muted" title={cell.evidence_text}>
                          “{cell.evidence_text}” <span className="not-italic">· p.{cell.page}</span>
                        </p>
                      )}
                      {cell && (
                        <p className="mt-1.5 text-[10px] font-medium uppercase tracking-wide">
                          <span className={cell.verification_status === "verified" ? "text-ok" : cell.verification_status === "corrected" ? "text-info" : "text-warn"}>
                            {cell.verification_status}
                          </span>
                          <span className="text-muted/60"> · {col.original_filename}</span>
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </>
          ) : (
            <div className="py-6 text-center">
              <Icons.columns width={22} height={22} className="mx-auto text-muted/50" />
              <p className="mt-2 text-[12px] text-muted">Select any field row to inspect normalized values, confidence, evidence quotes, and per-document verification states.</p>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
