"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { AuditDocument, ExtractedField } from "@/lib/types";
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
const TYPE_ORDER = ["lc", "commercial_invoice", "packing_list", "bill_of_lading", "certificate_of_origin", "insurance_certificate", "inspection_certificate", "other"];
const FIELD_PRIORITY = [
  "currency", "total_amount", "quantity", "unit", "unit_price", "goods_description",
  "lc_reference", "invoice_date", "issue_date", "expiry_date", "latest_shipment_date",
  "port_of_loading", "port_of_discharge", "beneficiary", "applicant", "issuing_bank",
  "gross_weight", "net_weight", "gross_value", "incoterm",
];
const humanize = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
const norm = (v: string) => v.trim().toLowerCase().replace(/\s+/g, " ");

type CellData = { value: string; field: ExtractedField } | null;
type RowState = "match" | "mismatch" | "missing" | "partial";

export function CrossDocumentComparison({ documents }: { documents: AuditDocument[] }) {
  const [fieldsByDoc, setFieldsByDoc] = useState<Record<string, ExtractedField[]>>({});
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selectedField, setSelectedField] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (documents.length === 0) {
      setFieldsByDoc({});
      setLoading(false);
      return;
    }
    setLoading(true);
    Promise.allSettled(
      documents.map((d) =>
        api.get<{ fields: ExtractedField[] }>(`/api/v1/documents/${d.id}/extraction`).then((r) => [d.id, r.fields] as const)
      )
    ).then((results) => {
      if (cancelled) return;
      const map: Record<string, ExtractedField[]> = {};
      let failures = 0;
      for (const r of results) {
        if (r.status === "fulfilled") map[r.value[0]] = r.value[1];
        else failures += 1;
      }
      setFieldsByDoc(map);
      setFailed(failures > 0 ? `${failures} document${failures > 1 ? "s" : ""} could not be read` : null);
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [documents]);

  // Column set: document types present, in canonical order.
  const columns = useMemo(() => {
    const present = new Set(documents.map((d) => d.document_type));
    return TYPE_ORDER.filter((t) => present.has(t));
  }, [documents]);

  const docFor = (type: string) => documents.find((d) => d.document_type === type) ?? null;

  const rows = useMemo(() => {
    const fieldNames = new Set<string>();
    for (const fields of Object.values(fieldsByDoc)) for (const f of fields) fieldNames.add(f.field);
    const ordered = [...fieldNames].sort((a, b) => {
      const ia = FIELD_PRIORITY.indexOf(a);
      const ib = FIELD_PRIORITY.indexOf(b);
      if (ia !== -1 || ib !== -1) return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
      return a.localeCompare(b);
    });
    return ordered.map((field) => {
      const cells: Record<string, CellData> = {};
      for (const col of columns) {
        const doc = docFor(col);
        const f = doc ? fieldsByDoc[doc.id]?.find((x) => x.field === field) : undefined;
        cells[col] = f ? { value: f.normalized_value || f.raw_value || "", field: f } : null;
      }
      const filled = columns.map((c) => cells[c]?.value ?? "").filter((v) => v.trim() !== "");
      const normalized = new Set(filled.map(norm));
      const state: RowState = filled.length === 0 ? "missing" : normalized.size > 1 ? "mismatch" : filled.length < columns.length ? "partial" : "match";
      return { field, cells, state };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fieldsByDoc, columns]);

  const filteredRows = useMemo(
    () => rows.filter((r) => !query.trim() || r.field.toLowerCase().includes(query.trim().toLowerCase()) || humanize(r.field).toLowerCase().includes(query.trim().toLowerCase())),
    [rows, query]
  );

  const counts = useMemo(() => {
    const c = { match: 0, mismatch: 0, partial: 0, missing: 0 };
    for (const r of rows) c[r.state] += 1;
    return c;
  }, [rows]);

  const selected = selectedField ? rows.find((r) => r.field === selectedField) ?? null : null;

  if (loading) {
    return (
      <div className="card flex items-center justify-center gap-3 p-14 text-muted">
        <Spinner className="h-6 w-6" />
        <span className="text-[13px]">Loading extracted fields for {documents.length} document{documents.length === 1 ? "" : "s"}…</span>
      </div>
    );
  }

  if (documents.length === 0) {
    return <div className="card p-10 text-center text-[13px] text-muted">Upload documents to build the cross-document comparison matrix.</div>;
  }

  const cellTone = (state: RowState, cell: CellData) => {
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
                placeholder="Filter fields…"
                aria-label="Filter comparison fields"
                className="input h-8 pl-9 text-[12px]"
              />
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted">
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-[3px] border border-line bg-white/[0.02]" aria-hidden="true" />Blank = not present</span>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-[3px] bg-[#eb5757]/25" aria-hidden="true" />Mismatch ({counts.mismatch})</span>
              <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-warn" aria-hidden="true" />Unverified</span>
              <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-info" aria-hidden="true" />Corrected</span>
            </div>
          </div>
          {failed && <p className="border-b border-line bg-warn/5 px-5 py-2 text-[11px] text-[#e3c878]">{failed} — showing the remainder.</p>}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse">
              <thead>
                <tr>
                  <th className="th w-56 border-b border-line bg-white/[0.02]" scope="col">Field</th>
                  {columns.map((col) => {
                    const doc = docFor(col)!;
                    return (
                      <th key={col} className="th border-b border-line bg-white/[0.02]" scope="col">
                        <span className="block">{TYPE_LABEL[col] ?? humanize(col)}</span>
                        <span className="mt-0.5 block max-w-[150px] truncate font-mono text-[10px] font-normal normal-case tracking-normal text-muted/70" title={doc.original_filename}>{doc.original_filename}</span>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {filteredRows.map(({ field, cells, state }) => (
                  <tr
                    key={field}
                    onClick={() => setSelectedField(field === selectedField ? null : field)}
                    className={`cursor-pointer transition-colors hover:bg-white/[0.03] ${selectedField === field ? "bg-accent/5" : ""}`}
                    aria-selected={selectedField === field}
                  >
                    <th scope="row" className="td font-medium text-ink/85">{humanize(field)}</th>
                    {columns.map((col) => {
                      const cell = cells[col];
                      const pending = cell?.field.verification_status === "pending";
                      const corrected = cell?.field.verification_status === "corrected";
                      return (
                        <td key={col} className={`td max-w-[220px] align-middle ${cellTone(state, cell)}`}>
                          {cell && cell.value.trim() ? (
                            <span className="flex items-start gap-1.5">
                              {pending && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warn" title="Not human-verified" aria-label="Not human-verified" />}
                              {corrected && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-info" title="Corrected by reviewer" aria-label="Corrected by reviewer" />}
                              <span className="break-words font-mono text-[11px] leading-5" title={cell.value}>{cell.value}</span>
                            </span>
                          ) : (
                            <span className="font-mono text-[11px]">—</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {filteredRows.length === 0 && (
                  <tr><td colSpan={columns.length + 1} className="td py-8 text-center text-muted">No fields match “{query}”.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-2.5 text-[11px] text-muted">
            <span>{rows.length} fields across {columns.length} document types · {counts.match} consistent · {counts.partial} partial · {counts.mismatch} mismatched</span>
            <span className="hidden sm:inline">Select a row for field-level detail →</span>
          </div>
        </div>
      </div>

      {/* Field detail panel */}
      <aside className="xl:col-span-1">
        <div className="card sticky top-4 p-5">
          {selected ? (
            <>
              <p className="label">Field detail</p>
              <h3 className="mt-1.5 text-[15px] font-semibold tracking-[-0.011em] text-ink">{humanize(selected.field)}</h3>
              <p className="mt-1 text-[11px] text-muted">Values are extraction estimates — a qualified reviewer must confirm against the originals.</p>
              <ul className="mt-4 space-y-3">
                {columns.map((col) => {
                  const cell = selected.cells[col];
                  const doc = docFor(col)!;
                  return (
                    <li key={col} className="rounded-md border border-line bg-surface-elevated p-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">{TYPE_LABEL[col]}</span>
                        {cell && <ConfidenceBar value={cell.field.confidence} />}
                      </div>
                      <p className="mt-1.5 break-words font-mono text-[12px] leading-5 text-ink/90">{cell?.value?.trim() ? cell.value : "— not extracted —"}</p>
                      {cell?.field.evidence_text && (
                        <p className="mt-1.5 border-l-2 border-accent/40 pl-2 text-[10px] italic leading-4 text-muted" title={cell.field.evidence_text}>“{cell.field.evidence_text}” <span className="not-italic">· p.{cell.field.page}</span></p>
                      )}
                      {cell && (
                        <p className="mt-1.5 text-[10px] font-medium uppercase tracking-wide">
                          <span className={cell.field.verification_status === "verified" ? "text-ok" : cell.field.verification_status === "corrected" ? "text-info" : "text-warn"}>
                            {cell.field.verification_status}
                          </span>
                          <span className="text-muted/60"> · {doc.original_filename}</span>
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
              <p className="mt-2 text-[12px] text-muted">Select any field row to inspect values, confidence, evidence and verification state per document.</p>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
