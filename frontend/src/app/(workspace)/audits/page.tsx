"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import { AuditStatusBadge } from "@/components/Badges";
import { EmptyState, Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";
import type { AuditSummary, ListResponse } from "@/lib/types";

const STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "draft", label: "Draft" },
  { value: "uploading", label: "Uploading" },
  { value: "processing", label: "Processing" },
  { value: "review_required", label: "Review Required" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
];

function relDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function AuditsView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [items, setItems] = useState<AuditSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [status, setStatus] = useState(searchParams.get("status") ?? "");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pageSize = 12;

  useEffect(() => {
    // Reset to page 1 in the same batch as the debounced term so the fetch
    // below runs once with consistent params (no stale-page double fetch).
    const t = setTimeout(() => { setDebounced(search.trim()); setPage(1); }, 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    // Cancelled flag: rapid filter/page changes must not let a slower stale
    // response overwrite the newest selection.
    let cancelled = false;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (debounced) params.set("search", debounced);
    if (status) params.set("status", status);
    api.get<ListResponse<AuditSummary>>(`/api/v1/audits?${params.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load audits.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [page, debounced, status]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      {/* Header */}
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-bold tracking-tight text-ink">Audits</h1>
          <p className="mt-0.5 text-[12px] text-muted">{total} audit{total === 1 ? "" : "s"} in your organization</p>
        </div>
        <Link href="/audits/new" className="btn-primary"><Icons.plus width={16} height={16} /> New Audit</Link>
      </div>

      {/* Filters */}
      <div className="card mb-4 flex flex-wrap items-center gap-3 p-3">
        <div className="relative min-w-[220px] flex-1">
          <Icons.search width={16} height={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            aria-label="Search audits"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search reference, LC number, applicant, beneficiary…"
            className="input h-9 pl-9"
          />
        </div>
        <select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="input h-9 w-48">
          {STATUS_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
        {(debounced || status) && (
          <button className="btn-ghost h-9 text-[12px]" onClick={() => { setSearch(""); setStatus(""); setPage(1); }}>
            <Icons.x width={14} height={14} /> Clear
          </button>
        )}
      </div>

      {error && <p className="mb-4 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</p>}

      {/* Table */}
      <div className="card overflow-hidden">
        {loading ? (
          <div className="flex justify-center py-20"><Spinner className="h-7 w-7" /></div>
        ) : items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title={debounced || status ? "No audits match your filters" : "No audits yet"}
              hint={debounced || status ? "Try a different search term or status filter." : "Create your first audit for an LC presentation."}
              action={!debounced && !status ? <Link href="/audits/new" className="btn-primary"><Icons.plus width={15} height={15} /> New Audit</Link> : undefined}
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px]">
              <thead className="bg-surface-elevated/[0.03]">
                <tr>
                  <th className="th">Reference</th>
                  <th className="th">LC Number</th>
                  <th className="th">Beneficiary</th>
                  <th className="th">Type</th>
                  <th className="th">Currency</th>
                  <th className="th">Status</th>
                  <th className="th">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {items.map((a) => (
                  <tr key={a.id} onClick={() => router.push(`/audits/${a.id}`)} className="cursor-pointer transition hover:bg-white/[0.04]">
                    <td className="td font-semibold text-[#a8b1f0]">{a.reference}</td>
                    <td className="td font-mono text-[12px] text-muted">{a.lc_number || "—"}</td>
                    <td className="td max-w-[200px] truncate" title={a.beneficiary}>{a.beneficiary || "—"}</td>
                    <td className="td capitalize text-muted">{a.transaction_type}</td>
                    <td className="td">{a.currency}</td>
                    <td className="td"><AuditStatusBadge status={a.status} /></td>
                    <td className="td whitespace-nowrap text-muted">{relDate(a.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination */}
      {!loading && total > pageSize && (
        <div className="mt-4 flex items-center justify-between">
          <p className="text-[12px] text-muted">Page {page} of {totalPages}</p>
          <div className="flex gap-2">
            <button className="btn-secondary h-8 text-[12px]" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</button>
            <button className="btn-secondary h-8 text-[12px]" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function AuditsPage() {
  return (
    <AppShell>
      <Suspense fallback={<div className="flex justify-center py-24"><Spinner className="h-8 w-8" /></div>}>
        <AuditsView />
      </Suspense>
    </AppShell>
  );
}
