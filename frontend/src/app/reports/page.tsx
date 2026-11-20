"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Cell, Pie, PieChart, ResponsiveContainer, Tooltip,
} from "recharts";
import AppShell from "@/components/AppShell";
import { ChartCard, ChartTooltip, SEVERITY_COLORS } from "@/components/charts";
import { EmptyState, Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api, downloadFile } from "@/lib/api";
import type { DashboardData, GeneratedReport, ListResponse } from "@/lib/types";

const fmtDate = (iso: string | null) => iso ? new Date(iso).toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
const humanize = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

export default function ReportsPage() {
  const [items, setItems] = useState<GeneratedReport[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dash, setDash] = useState<DashboardData | null>(null);
  const pageSize = 12;

  useEffect(() => {
    setLoading(true);
    api.get<ListResponse<GeneratedReport>>(`/api/v1/reports?page=${page}&page_size=${pageSize}`)
      .then((res) => { setItems(res.items); setTotal(res.total); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [page]);

  useEffect(() => {
    api.get<DashboardData>("/api/v1/dashboard").then(setDash).catch(() => undefined);
  }, []);

  const analytics = dash?.analytics;
  const severityData = Object.entries(analytics?.findings_by_severity ?? {})
    .map(([severity, count]) => ({ name: humanize(severity), value: count, severity }))
    .sort((a, b) => b.value - a.value);
  const totalFindings = severityData.reduce((s, d) => s + d.value, 0);
  const processing = dash?.totals.processing ?? 0;
  const completed = dash?.totals.completed ?? 0;
  const docRate = analytics?.document_success_rate;

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-ink">Reports &amp; Audit Analytics</h1>
            <p className="mt-0.5 text-[12px] text-muted">Generated audit reports across your organization — PDF for the file, JSON for systems</p>
          </div>
          <Link href="/dashboard" className="btn-secondary h-8 text-[12px]">Open dashboard analytics <Icons.chevronRight width={13} height={13} aria-hidden="true" /></Link>
        </div>

        {error && <p className="mb-4 rounded-md border border-[#eb5757]/30 bg-[#eb5757]/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</p>}

        {/* Analytics strip — real aggregates from the workspace */}
        <div className="mb-5 grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
          <ChartCard title="Report Coverage" subtitle="Versioned PDF + JSON snapshots" className="p-4">
            <p className="text-[26px] font-semibold leading-none tabular-nums text-ink">{total}<span className="ml-1.5 text-[13px] font-medium text-muted">reports</span></p>
            <p className="mt-2 text-[11px] leading-4 text-muted">Signed-coverage across {completed + processing} tracked audits · {completed} completed</p>
          </ChartCard>

          <ChartCard title="Open Discrepancies" subtitle="Findings by severity · all audits" className="p-4">
            {totalFindings === 0 ? (
              <p className="py-5 text-center text-[11px] text-muted">No findings recorded.</p>
            ) : (
              <div className="flex items-center gap-3">
                <div className="relative h-24 w-24 shrink-0" role="img" aria-label={`Donut chart of ${totalFindings} findings by severity`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={severityData} dataKey="value" nameKey="name" innerRadius={30} outerRadius={44} paddingAngle={2} strokeWidth={2} stroke="#0f1011">
                        {severityData.map((entry) => <Cell key={entry.severity} fill={SEVERITY_COLORS[entry.severity] ?? "#9297a1"} />)}
                      </Pie>
                      <Tooltip content={<ChartTooltip unit="" />} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <ul className="min-w-0 flex-1 space-y-0.5">
                  {severityData.slice(0, 4).map((d) => (
                    <li key={d.severity} className="flex items-center gap-1.5 text-[10px]">
                      <span className="h-2 w-2 shrink-0 rounded-[2px]" style={{ background: SEVERITY_COLORS[d.severity] }} aria-hidden="true" />
                      <span className="truncate text-muted">{d.name}</span>
                      <span className="ml-auto tabular-nums text-ink/80">{d.value}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </ChartCard>

          <ChartCard title="Document Completeness" subtitle="Extraction success across all audits" className="p-4">
            <p className="text-[26px] font-semibold leading-none tabular-nums text-ink">{docRate == null ? "—" : `${docRate}%`}</p>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-interactive" role="progressbar" aria-valuenow={docRate ?? 0} aria-valuemin={0} aria-valuemax={100} aria-label="Document processing success rate">
              <div className="h-full rounded-full bg-ok" style={{ width: `${docRate ?? 0}%` }} />
            </div>
            <p className="mt-2 text-[10px] text-muted">Documents uploaded, classified and text-extracted</p>
          </ChartCard>

          <ChartCard title="Verification Discipline" subtitle="Human-review gate status" className="p-4">
            <p className="text-[26px] font-semibold leading-none tabular-nums text-warn">{dash?.totals.review_required ?? 0}</p>
            <p className="mt-2 text-[11px] leading-4 text-muted">audits await an authorized examiner before presentation</p>
            <p className="mt-1 text-[10px] text-muted/70">Reports never substitute this sign-off.</p>
          </ChartCard>
        </div>

        <div className="card overflow-hidden">
          {loading ? (
            <div className="flex justify-center py-20"><Spinner className="h-7 w-7" /></div>
          ) : items.length === 0 ? (
            <div className="p-6"><EmptyState title="No reports yet" hint="Open an audit that has finished processing and click “Generate PDF report”." /></div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px]">
                <thead className="bg-surface-elevated/[0.03]">
                  <tr>
                    <th className="th">Report</th>
                    <th className="th">Audit</th>
                    <th className="th">Format</th>
                    <th className="th">Generated</th>
                    <th className="th text-right">Download</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {items.map((r) => (
                    <tr key={r.id} className="transition hover:bg-white/[0.04]">
                      <td className="td">
                        <span className="flex items-center gap-2.5">
                          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 font-mono text-[11px] font-bold text-[#a8b1f0]">v{r.version}</span>
                          <span className="font-medium text-ink/80">{humanize(r.report_type)}</span>
                        </span>
                      </td>
                      <td className="td font-semibold text-[#a8b1f0]">{r.audit_reference ?? r.audit_id.slice(0, 8)}</td>
                      <td className="td"><span className="chip bg-interactive uppercase text-muted ring-1 ring-inset ring-line">{r.format} + JSON</span></td>
                      <td className="td whitespace-nowrap text-muted">{fmtDate(r.created_at)}</td>
                      <td className="td">
                        <div className="flex justify-end gap-1.5">
                          <button className="btn-secondary h-8 text-[11px]" onClick={() => downloadFile(`/api/v1/reports/${r.id}/download`, `TradeLoom_${r.audit_reference ?? "report"}_v${r.version}.pdf`)}>
                            <Icons.download width={13} height={13} /> PDF
                          </button>
                          <button className="btn-ghost h-8 text-[11px]" onClick={() => downloadFile(`/api/v1/reports/${r.id}/download?format=json`, `TradeLoom_report_v${r.version}.json`)}>JSON</button>
                        </div>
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
            <p className="text-[12px] text-muted">Page {page} of {totalPages} · {total} reports</p>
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
