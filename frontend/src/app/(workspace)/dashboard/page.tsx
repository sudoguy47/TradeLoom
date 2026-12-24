"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import AppShell from "@/components/AppShell";
import { AuditStatusBadge } from "@/components/Badges";
import { EmptyState, Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { ChartCard, ChartTooltip, CHART_AXIS, CHART_GRID, SEVERITY_COLORS } from "@/components/charts";
import { api } from "@/lib/api";
import type { DashboardData, RulePerformance } from "@/lib/types";

const STATUS_DONUT_COLORS: Record<string, string> = {
  draft: "#5b5e66",
  uploading: "#70a5eb",
  processing: "#70a5eb",
  extraction_review: "#d7a642",
  ready_for_audit: "#d7a642",
  auditing: "#5e6ad2",
  review_required: "#d7a642",
  completed: "#4cb782",
  failed: "#eb5757",
};

const CATEGORY_BY_PREFIX: Record<string, string> = {
  CUR: "financial", AMT: "financial", FIN: "financial",
  QTY: "goods", GDS: "goods", WGT: "goods",
  PRT: "party", REF: "reference", DAT: "date", SHP: "shipment",
};

function relTime(iso: string | null): string {
  if (!iso) return "";
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function fmtDuration(seconds: number | null): string {
  if (seconds == null) return "—";
  if (seconds < 90) return `${Math.round(seconds)}s`;
  const mins = seconds / 60;
  if (mins < 90) return `${mins.toFixed(1)}m`;
  return `${(mins / 60).toFixed(1)}h`;
}

const humanize = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [auditQuery, setAuditQuery] = useState("");
  const [auditStatus, setAuditStatus] = useState("");
  const [sortKey, setSortKey] = useState<"created_at" | "reference" | "status">("created_at");
  const [sortDir, setSortDir] = useState<1 | -1>(-1);
  const [animationKey, setAnimationKey] = useState(0);
  const [refreshing, setRefreshing] = useState(false);

  const fetchDashboard = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    try {
      const res = await api.get<DashboardData>("/api/v1/dashboard");
      setData(res);
      setAnimationKey((k) => k + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load dashboard data.");
    } finally {
      if (isRefresh) setTimeout(() => setRefreshing(false), 450);
    }
  }, []);

  useEffect(() => {
    fetchDashboard(false);
  }, [fetchDashboard]);

  const totals = data?.totals;
  const analytics = data?.analytics;

  const severityData = useMemo(
    () =>
      Object.entries(analytics?.findings_by_severity ?? {})
        .map(([severity, count]) => ({ severity, name: humanize(severity), value: count }))
        .sort((a, b) => b.value - a.value),
    [analytics]
  );
  const totalSeverity = severityData.reduce((s, d) => s + d.value, 0);

  const categoryData = useMemo(
    () =>
      Object.entries(analytics?.findings_by_category ?? {})
        .map(([category, count]) => ({ category: humanize(category), count }))
        .sort((a, b) => a.count - b.count),
    [analytics]
  );

  const docStatusData = useMemo(() => {
    const byStatus = analytics?.documents_by_status ?? {};
    const entries = Object.entries(byStatus);
    const total = entries.reduce((s, [, v]) => s + v, 0);
    return { entries, total };
  }, [analytics]);

  const docTypeData = useMemo(
    () =>
      Object.entries(analytics?.documents_by_type ?? {})
        .map(([type, count]) => ({ type: humanize(type), count }))
        .sort((a, b) => b.count - a.count),
    [analytics]
  );

  const ruleCategoryData = useMemo(() => {
    const byCategory = new Map<string, { pass: number; total: number }>();
    for (const rule of analytics?.rule_performance ?? []) {
      const prefix = rule.rule_id.split("-")[0];
      const category = CATEGORY_BY_PREFIX[prefix] ?? "other";
      const entry = byCategory.get(category) ?? { pass: 0, total: 0 };
      entry.pass += rule.pass;
      entry.total += rule.total;
      byCategory.set(category, entry);
    }
    return [...byCategory.entries()]
      .map(([category, { pass, total }]) => ({ category: humanize(category), passRate: total ? Math.round((pass / total) * 100) : 0, total }))
      .sort((a, b) => a.passRate - b.passRate);
  }, [analytics]);

  const worstRules = useMemo(
    () =>
      [...(analytics?.rule_performance ?? [])]
        .filter((r) => r.potential_discrepancy > 0)
        .sort((a, b) => b.potential_discrepancy - a.potential_discrepancy || a.rule_id.localeCompare(b.rule_id))
        .slice(0, 6),
    [analytics]
  );

  const recentAudits = useMemo(() => {
    let rows = [...(data?.recent_audits ?? [])];
    const q = auditQuery.trim().toLowerCase();
    if (q) rows = rows.filter((a) => [a.reference, a.lc_number, a.beneficiary].some((v) => (v ?? "").toLowerCase().includes(q)));
    if (auditStatus) rows = rows.filter((a) => a.status === auditStatus);
    rows.sort((a, b) => {
      const av = (sortKey === "created_at" ? a.created_at : sortKey === "reference" ? a.reference : a.status) ?? "";
      const bv = (sortKey === "created_at" ? b.created_at : sortKey === "reference" ? b.reference : b.status) ?? "";
      return av.localeCompare(bv) * sortDir;
    });
    return rows;
  }, [data, auditQuery, auditStatus, sortKey, sortDir]);

  const toggleSort = (key: typeof sortKey) => {
    if (sortKey === key) setSortDir((d) => (d === 1 ? -1 : 1));
    else { setSortKey(key); setSortDir(-1); }
  };

  // Single solid brand color (logo teal #16A6A0) for every KPI box.
  const kpis = [
    { label: "Total Audits", value: totals?.audits, href: "/audits", icon: Icons.audits, tone: "bg-[#16A6A0]" },
    { label: "Completed", value: totals?.completed, href: "/audits?status=completed", icon: Icons.check, tone: "bg-[#16A6A0]" },
    { label: "Awaiting Review", value: totals?.review_required, href: "/audits?status=review_required", icon: Icons.alert, tone: "bg-[#16A6A0]" },
    { label: "Open Findings", value: totals?.open_findings, href: "/audits", icon: Icons.info, tone: "bg-[#16A6A0]" },
    { label: "High / Critical", value: totals?.potential_discrepancies, href: "/audits", icon: Icons.alert, tone: "bg-[#16A6A0]" },
    { label: "Doc Success", value: analytics?.document_success_rate == null ? undefined : `${analytics.document_success_rate}%`, href: "/documents", icon: Icons.documents, tone: "bg-[#16A6A0]" },
    { label: "Avg Completion", value: fmtDuration(analytics?.avg_completion_seconds ?? null), href: "/audits?status=completed", icon: Icons.refresh, tone: "bg-[#16A6A0]" },
  ];

  return (
    <AppShell>
      <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6">
        {/* Header */}
        <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-[10px] font-medium uppercase tracking-[0.2em] text-muted/80">Trade Finance Intelligence</p>
            <h1 className="mt-1 text-[24px] font-semibold leading-7 tracking-[-0.02em] text-ink">Audit Command Dashboard</h1>
            <p className="mt-1 text-[12px] text-muted">
              {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
              {" · "}Evidence before anything goes to the bank.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => fetchDashboard(true)}
              disabled={refreshing}
              className="btn-secondary h-9 gap-2 text-[13px]"
              title="Refresh dashboard metrics and replay animations"
            >
              <Icons.refresh width={14} height={14} className={refreshing ? "animate-spin text-accent" : "text-muted"} />
              <span>Refresh</span>
            </button>
            <Link href="/audits/new" className="btn-primary" data-tour="new-audit-btn">
              <Icons.plus width={16} height={16} /> New Audit
            </Link>
          </div>
        </div>

        {error && <p role="alert" className="mb-4 rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</p>}

        {/* KPI strip */}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-7 animate-fade-slide" data-tour="dashboard-metrics">
          {kpis.map((k) => {
            const Icon = k.icon;
            return (
              <Link key={k.label} href={k.href} className={`group flex flex-col justify-between gap-2 rounded-lg border border-transparent p-3 text-[#161719] shadow-card transition-[filter] duration-150 ease-unslop hover:brightness-110 motion-reduce:transition-none ${k.tone}`}>
                <span className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[#161719]/70">{k.label}</span>
                  <Icon width={14} height={14} className="shrink-0 text-[#161719]/60 transition-colors group-hover:text-[#161719]" aria-hidden="true" />
                </span>
                <span className="text-[24px] font-semibold leading-none tabular-nums tracking-[-0.02em]">
                  {k.value ?? <span className="text-[#161719]/40">—</span>}
                </span>
              </Link>
            );
          })}
        </div>

        {!data ? (
          <div className="mt-5 space-y-4 animate-fade-slide">
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
              <div className="card p-5 xl:col-span-2 h-64 animate-pulse bg-surface/50 border border-line flex flex-col justify-between">
                <div className="h-4 w-48 bg-white/[0.08] rounded" />
                <div className="h-40 w-full bg-white/[0.03] rounded flex items-center justify-center">
                  <Spinner className="h-8 w-8 text-accent animate-spin" />
                </div>
              </div>
              <div className="card p-5 h-64 animate-pulse bg-surface/50 border border-line flex flex-col items-center justify-center">
                <div className="h-32 w-32 rounded-full border-4 border-accent/20 border-t-accent animate-spin" />
              </div>
            </div>
          </div>
        ) : (
          <>
            {/* Activity + severity */}
            <div key={`dash-grid-1-${animationKey}`} className="mt-5 grid grid-cols-1 gap-4 xl:grid-cols-3 animate-fade-slide" data-tour="analytics-charts">
              <ChartCard
                className="xl:col-span-2"
                title="Audit Activity — trailing 14 days"
                subtitle={analytics?.activity_anchored_to_latest ? `Presentations per day — 14 days up to ${analytics.activity_series.at(-1)?.label ?? "latest audit"}` : "Presentations submitted for examination per day"}
                action={<Link href="/audits" className="text-[12px] font-medium text-[#a8b1f0] hover:underline">All audits →</Link>}
              >
                <div className="h-48 w-full" role="img" aria-label="Line chart of audits created per day over the trailing 14 days">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart key={`area-chart-${animationKey}`} data={analytics?.activity_series ?? []} margin={{ top: 8, right: 4, left: -14, bottom: 0 }}>
                      <CartesianGrid stroke={CHART_GRID} vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} interval="preserveStartEnd" />
                      <YAxis allowDecimals={false} tick={{ fill: CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} />
                      <Tooltip content={<ChartTooltip unit=" audits" />} />
                      <Area
                        type="monotone"
                        dataKey="audits"
                        name="Audits"
                        stroke="#5e6ad2"
                        strokeWidth={2}
                        fill="#5e6ad2"
                        fillOpacity={0.14}
                        dot={false}
                        activeDot={{ r: 4 }}
                        isAnimationActive={true}
                        animationDuration={1200}
                        animationEasing="ease-out"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </ChartCard>

              <ChartCard title="Discrepancy Severity" subtitle="Findings across all audits in this workspace">
                {totalSeverity === 0 ? (
                  <p className="py-8 text-center text-[12px] text-muted">No findings recorded yet.</p>
                ) : (
                  <div className="flex items-center gap-5">
                    <div className="relative h-40 w-40 shrink-0" role="img" aria-label={`Donut chart of findings by severity. Total ${totalSeverity} findings.`}>
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart key={`pie-chart-${animationKey}`}>
                          <Pie
                          data={severityData}
                          dataKey="value"
                          nameKey="name"
                          innerRadius={52}
                          outerRadius={72}
                          paddingAngle={2}
                          strokeWidth={2}
                          stroke="#0f1011"
                          isAnimationActive={true}
                          animationDuration={1000}
                          animationEasing="ease-out"
                        >
                            {severityData.map((entry) => (
                              <Cell key={entry.severity} fill={SEVERITY_COLORS[entry.severity] ?? "#9297a1"} />
                            ))}
                          </Pie>
                          <Tooltip content={<ChartTooltip unit=" findings" />} />
                        </PieChart>
                      </ResponsiveContainer>
                      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                        <span className="text-[22px] font-semibold leading-none tabular-nums text-ink">{totalSeverity}</span>
                        <span className="mt-0.5 text-[9px] font-medium uppercase tracking-[0.14em] text-muted">findings</span>
                      </div>
                    </div>
                    <ul className="flex-1 space-y-1.5">
                      {severityData.map((d) => (
                        <li key={d.severity} className="flex items-center gap-2 text-[12px]">
                          <span className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: SEVERITY_COLORS[d.severity] ?? "#9297a1" }} aria-hidden="true" />
                          <span className="text-muted">{d.name}</span>
                          <span className="ml-auto font-medium tabular-nums text-ink">{d.value}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </ChartCard>
            </div>

            {/* Categories + rule performance + documents */}
            <div key={`dash-grid-2-${animationKey}`} className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3 animate-fade-slide" data-tour="rules-breakdown">
              <ChartCard title="Discrepancy Categories" subtitle="Where presentations break down most often">
                {categoryData.length === 0 ? (
                  <p className="py-8 text-center text-[12px] text-muted">No findings to categorize.</p>
                ) : (
                  <div className="h-52 w-full" role="img" aria-label="Horizontal bar chart of findings by category">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart key={`bar-chart-cat-${animationKey}`} data={categoryData} layout="vertical" margin={{ top: 0, right: 8, left: 8, bottom: 0 }}>
                        <CartesianGrid stroke={CHART_GRID} horizontal={false} />
                        <XAxis type="number" allowDecimals={false} tick={{ fill: CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} />
                        <YAxis type="category" dataKey="category" width={108} tick={{ fill: "#c7c9cf", fontSize: 11 }} tickLine={false} axisLine={false} />
                        <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<ChartTooltip unit=" findings" />} />
                        <Bar
                          dataKey="count"
                          name="Findings"
                          fill="#5e6ad2"
                          radius={[0, 4, 4, 0]}
                          maxBarSize={18}
                          isAnimationActive={true}
                          animationDuration={1000}
                          animationEasing="ease-out"
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </ChartCard>

              <ChartCard title="Rule Pass Rate by Category" subtitle="Deterministic engine, all audits — lower means more friction">
                {ruleCategoryData.length === 0 ? (
                  <p className="py-8 text-center text-[12px] text-muted">Run an audit to see rule performance.</p>
                ) : (
                  <div className="h-52 w-full" role="img" aria-label="Horizontal bar chart of rule pass rate percentage by category">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart key={`bar-chart-rule-${animationKey}`} data={ruleCategoryData} layout="vertical" margin={{ top: 0, right: 28, left: 8, bottom: 0 }}>
                        <CartesianGrid stroke={CHART_GRID} horizontal={false} />
                        <XAxis type="number" domain={[0, 100]} tickFormatter={(v) => `${v}%`} tick={{ fill: CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} />
                        <YAxis type="category" dataKey="category" width={92} tick={{ fill: "#c7c9cf", fontSize: 11 }} tickLine={false} axisLine={false} />
                        <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<ChartTooltip unit="%" />} />
                        <Bar
                          dataKey="passRate"
                          name="Pass rate"
                          fill="#70a5eb"
                          radius={[0, 4, 4, 0]}
                          maxBarSize={18}
                          isAnimationActive={true}
                          animationDuration={1000}
                          animationEasing="ease-out"
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
                {worstRules.length > 0 && (
                  <div className="mt-3 border-t border-line pt-3">
                    <p className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted/80">Rules raising discrepancies</p>
                    <ul className="mt-1.5 flex flex-wrap gap-1.5">
                      {worstRules.map((r: RulePerformance) => (
                        <li key={r.rule_id} className="chip tone-danger" title={`${r.potential_discrepancy} potential discrepancy${r.potential_discrepancy > 1 ? "s" : ""} across ${r.total} executions`}>
                          <span className="font-mono">{r.rule_id}</span>×{r.potential_discrepancy}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </ChartCard>

              <ChartCard title="Document Processing & Mix" subtitle={`${docStatusData.total} documents processed across all audits`}>
                {/* Processing status segmented bar */}
                <p className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted/80">Processing status</p>
                <div className="mt-1.5 flex h-4 w-full overflow-hidden rounded-sm border border-line" role="img" aria-label={`Document status: ${docStatusData.entries.map(([s, v]) => `${v} ${s}`).join(", ")}`}>
                  {docStatusData.entries.map(([status, count]) => {
                    const widthPct = docStatusData.total ? (count / docStatusData.total) * 100 : 0;
                    const color = status === "processed" ? "#4cb782" : status === "failed" ? "#eb5757" : "#70a5eb";
                    return <div key={status} className="transition-all duration-700 ease-out" style={{ width: `${widthPct}%`, background: color }} title={`${humanize(status)}: ${count}`} />;
                  })}
                </div>
                <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
                  {docStatusData.entries.map(([status, count]) => (
                    <li key={status} className="flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-[2px]" style={{ background: status === "processed" ? "#4cb782" : status === "failed" ? "#eb5757" : "#70a5eb" }} aria-hidden="true" />
                      {humanize(status)} <span className="tabular-nums text-ink/80">{count}</span>
                    </li>
                  ))}
                </ul>
                {/* Document type mix */}
                <p className="mt-4 text-[10px] font-medium uppercase tracking-[0.08em] text-muted/80">Document type mix</p>
                <div className="mt-2 space-y-1.5">
                  {docTypeData.map((d) => {
                    const max = Math.max(...docTypeData.map((x) => x.count), 1);
                    return (
                      <div key={d.type} className="flex items-center gap-2 text-[11px]">
                        <span className="w-40 shrink-0 truncate text-muted" title={d.type}>{d.type}</span>
                        <div className="h-3 flex-1 overflow-hidden rounded-[3px] bg-interactive">
                          <div className="h-full rounded-[3px] bg-accent/70" style={{ width: `${(d.count / max) * 100}%` }} />
                        </div>
                        <span className="w-6 text-right tabular-nums text-ink/80">{d.count}</span>
                      </div>
                    );
                  })}
                </div>
              </ChartCard>
            </div>

            {/* Recent audits + rail */}
            <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
              <section className="card overflow-hidden xl:col-span-2">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3.5">
                  <h2 className="text-[14px] font-semibold text-ink">Recent Audits</h2>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="sr-only" htmlFor="recent-audit-filter">Filter recent audits</label>
                    <input
                      id="recent-audit-filter"
                      value={auditQuery}
                      onChange={(e) => setAuditQuery(e.target.value)}
                      placeholder="Filter reference, LC, beneficiary…"
                      className="input h-8 w-52 text-[12px]"
                    />
                    <label className="sr-only" htmlFor="recent-audit-status">Status</label>
                    <select id="recent-audit-status" value={auditStatus} onChange={(e) => setAuditStatus(e.target.value)} className="input h-8 w-40 text-[12px]">
                      <option value="">All statuses</option>
                      {["draft", "uploading", "processing", "review_required", "completed", "failed"].map((s) => (
                        <option key={s} value={s}>{humanize(s)}</option>
                      ))}
                    </select>
                  </div>
                </div>
                {recentAudits.length === 0 ? (
                  <div className="p-5">
                    <EmptyState title="No matching audits" hint="Adjust the filter or create a new audit."
                      action={<Link href="/audits/new" className="btn-primary"><Icons.plus width={15} height={15} /> New Audit</Link>} />
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[640px]">
                      <thead className="bg-white/[0.03]">
                        <tr>
                          <th className="th"><button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => toggleSort("reference")}>Reference {sortKey === "reference" ? (sortDir === 1 ? "↑" : "↓") : ""}</button></th>
                          <th className="th">LC Number</th>
                          <th className="th">Beneficiary</th>
                          <th className="th"><button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => toggleSort("status")}>Status {sortKey === "status" ? (sortDir === 1 ? "↑" : "↓") : ""}</button></th>
                          <th className="th"><button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => toggleSort("created_at")}>Created {sortKey === "created_at" ? (sortDir === 1 ? "↑" : "↓") : ""}</button></th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/5">
                        {recentAudits.map((a) => (
                          <tr key={a.id} className="transition-colors hover:bg-white/[0.04] motion-reduce:transition-none">
                            <td className="td"><Link href={`/audits/${a.id}`} className="font-medium text-[#a8b1f0] hover:underline">{a.reference}</Link></td>
                            <td className="td font-mono text-[12px] text-muted">{a.lc_number || "—"}</td>
                            <td className="td max-w-[180px] truncate text-ink/85" title={a.beneficiary}>{a.beneficiary || "—"}</td>
                            <td className="td"><AuditStatusBadge status={a.status ?? "draft"} /></td>
                            <td className="td whitespace-nowrap text-muted">{relTime(a.created_at ?? null)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* Right rail */}
              <div className="space-y-4">
                {totals && totals.review_required > 0 && (
                  <Link href="/audits?status=review_required" className="card flex items-start gap-3 border-warn/30 bg-warn/5 p-4 transition-colors hover:border-warn/50 motion-reduce:transition-none">
                    <div className="rounded-md bg-warn/15 p-2 text-warn"><Icons.alert width={18} height={18} /></div>
                    <div>
                      <p className="text-[13px] font-semibold text-[#e3c878]">{totals.review_required} audit{totals.review_required > 1 ? "s" : ""} awaiting human review</p>
                      <p className="mt-0.5 text-[11px] leading-4 text-muted">Findings are evidence-backed suggestions — a qualified reviewer must sign off before the LC can be presented.</p>
                    </div>
                  </Link>
                )}

                <section className="card p-5">
                  <h2 className="text-[13px] font-semibold text-ink">Recent Documents</h2>
                  {data.recent_documents.length === 0 ? (
                    <p className="mt-2 text-[12px] text-muted">Uploaded documents will appear here.</p>
                  ) : (
                    <ul className="mt-2 divide-y divide-white/5">
                      {data.recent_documents.map((d) => (
                        <li key={d.id} className="flex items-center gap-3 py-2">
                          <Icons.fileText width={16} height={16} className="shrink-0 text-accent" aria-hidden="true" />
                          <div className="min-w-0">
                            <p className="truncate text-[12px] font-medium text-ink/85" title={d.filename}>{d.filename}</p>
                            <p className="text-[10px] capitalize text-muted">{humanize(d.document_type)} · {d.audit_reference}</p>
                          </div>
                          <span className="ml-auto shrink-0 text-[10px] text-muted">{relTime(d.created_at)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="card p-5">
                  <h2 className="text-[13px] font-semibold text-ink">Audit Timeline</h2>
                  {data.recent_activity.length === 0 ? (
                    <p className="mt-2 text-[12px] text-muted">Actions taken on audits will appear here.</p>
                  ) : (
                    <ol className="relative ml-1.5 mt-3 space-y-3 border-l border-line pl-4">
                      {data.recent_activity.slice(0, 6).map((e) => (
                        <li key={e.id} className="relative text-[12px] leading-5">
                          <span aria-hidden="true" className="absolute -left-[21px] top-[5px] h-2 w-2 rounded-full bg-accent ring-2 ring-surface" />
                          <p className="text-ink/80">{e.message}</p>
                          <p className="mt-0.5 text-[10px] text-muted">{e.actor_name} · {relTime(e.created_at)}</p>
                        </li>
                      ))}
                    </ol>
                  )}
                </section>
              </div>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
