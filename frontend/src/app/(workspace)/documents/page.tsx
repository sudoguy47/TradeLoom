"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { ConfidenceBar, EmptyState, Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api, downloadFile } from "@/lib/api";
import type { AuditDocument, DashboardData, ListResponse } from "@/lib/types";

const docTypeLabel = (t: string) => t.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
const fmtDate = (iso: string | null) => iso ? new Date(iso).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" }) : "—";
const fmtSize = (bytes: number) => bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;

export default function DocumentsPage() {
  const [items, setItems] = useState<AuditDocument[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [docMix, setDocMix] = useState<[string, number][]>([]);
  const pageSize = 15;

  useEffect(() => {
    api.get<DashboardData>("/api/v1/dashboard")
      .then((d) => setDocMix(Object.entries(d.analytics?.documents_by_type ?? {}).sort((a, b) => b[1] - a[1])))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    setLoading(true);
    api.get<ListResponse<AuditDocument>>(`/api/v1/documents?page=${page}&page_size=${pageSize}`)
      .then((res) => { setItems(res.items); setTotal(res.total); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [page]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-bold tracking-tight text-ink">Documents</h1>
            <p className="mt-0.5 text-[12px] text-muted">Every uploaded source file across your audits · originals preserved</p>
          </div>
          <Link href="/audits/new" className="btn-primary"><Icons.plus width={16} height={16} /> New Audit</Link>
        </div>

        {error && <p className="mb-4 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</p>}

        {docMix.length > 0 && (
          <section className="card mb-4 p-4" aria-label="Document type distribution">
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
              <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-muted/80">Type Mix · All Audits</p>
              {docMix.map(([type, count]) => {
                const max = Math.max(...docMix.map(([, c]) => c));
                return (
                  <div key={type} className="flex items-center gap-2" title={`${docTypeLabel(type)}: ${count}`}>
                    <span className="w-32 truncate text-[11px] text-muted">{docTypeLabel(type)}</span>
                    <span className="h-2 w-24 overflow-hidden rounded-full bg-interactive">
                      <span className="block h-full rounded-full bg-accent/70" style={{ width: `${(count / max) * 100}%` }} />
                    </span>
                    <span className="w-6 text-right text-[11px] tabular-nums text-ink/80">{count}</span>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        <div className="card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-20"><Spinner className="h-7 w-7" /></div>
          ) : items.length === 0 ? (
            <div className="p-6"><EmptyState title="No documents yet" hint="Upload an LC, invoice and packing list inside an audit to get started." action={<Link href="/audits/new" className="btn-primary"><Icons.plus width={15} height={15} /> New Audit</Link>} /></div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px]">
                <thead className="bg-surface-elevated/[0.03]">
                  <tr>
                    <th className="th">File</th>
                    <th className="th">Type</th>
                    <th className="th">Confidence</th>
                    <th className="th">Pages</th>
                    <th className="th">Size</th>
                    <th className="th">Uploaded</th>
                    <th className="th text-right">Download</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {items.map((d) => (
                    <tr key={d.id} className="transition hover:bg-white/[0.04]">
                      <td className="td max-w-[260px]">
                        <Link href={`/audits/${d.audit_id}`} className="block truncate font-medium text-[#a8b1f0] hover:underline" title={d.original_filename}>{d.original_filename}</Link>
                        <p className="text-[10px] text-muted">Audit document · v{d.version}</p>
                      </td>
                      <td className="td text-muted">{docTypeLabel(d.document_type)}</td>
                      <td className="td"><ConfidenceBar value={d.classification_confidence} /></td>
                      <td className="td tabular-nums">{d.page_count}</td>
                      <td className="td">{fmtSize(d.file_size)}</td>
                      <td className="td whitespace-nowrap text-muted">{fmtDate(d.created_at)}</td>
                      <td className="td text-right">
                        <button className="icon-btn ml-auto" title="Download original" aria-label={`Download ${d.original_filename}`}
                          onClick={() => downloadFile(`/api/v1/documents/${d.id}/download`, d.original_filename)}>
                          <Icons.download width={15} height={15} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {!loading && total > pageSize && (
          <div className="mt-4 flex items-center justify-between">
            <p className="text-[12px] text-muted">Page {page} of {totalPages} · {total} documents</p>
            <div className="flex gap-2">
              <button className="btn-secondary h-8 text-[12px]" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</button>
              <button className="btn-secondary h-8 text-[12px]" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
