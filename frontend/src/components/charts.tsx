"use client";

import type { ReactNode } from "react";

/** Titled panel wrapper for analytical visualizations. */
export function ChartCard({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card p-5 ${className}`}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-[14px] font-semibold tracking-[-0.011em] text-ink">{title}</h2>
          {subtitle && <p className="mt-0.5 text-[12px] leading-4 text-muted">{subtitle}</p>}
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
      {children}
    </section>
  );
}

/** Dark, compact tooltip shared by all recharts visualizations. */
export function ChartTooltip({
  active,
  payload,
  label,
  unit = "",
}: {
  active?: boolean;
  payload?: { name?: string; value?: number | string; color?: string; payload?: Record<string, unknown> }[];
  label?: string;
  unit?: string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-md border border-line bg-surface-elevated px-3 py-2 text-[12px] shadow-raised">
      {label && <p className="mb-1 font-medium text-ink">{label}</p>}
      {payload.map((entry, i) => (
        <p key={i} className="flex items-center gap-2 leading-5 text-muted">
          <span className="h-2 w-2 rounded-[2px]" style={{ background: entry.color ?? "#5e6ad2" }} aria-hidden="true" />
          <span>{entry.name}</span>
          <span className="ml-auto pl-3 font-medium tabular-nums text-ink">{entry.value}{unit}</span>
        </p>
      ))}
    </div>
  );
}

export const CHART_GRID = "rgba(255,255,255,0.06)";
export const CHART_AXIS = "#9297a1";
export const SEVERITY_COLORS: Record<string, string> = {
  critical: "#eb5757",
  high: "#eb8b5f",
  medium: "#d7a642",
  low: "#70a5eb",
  informational: "#9297a1",
};
export const RESULT_COLORS: Record<string, string> = {
  pass: "#4cb782",
  potential_discrepancy: "#eb5757",
  review_required: "#d7a642",
  insufficient_evidence: "#70a5eb",
  not_applicable: "#5b5e66",
};
