import type { ReactNode } from "react";

export function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round((value ?? 0) * 100);
  const tone = pct >= 85 ? "bg-ok" : pct >= 70 ? "bg-warn" : "bg-danger";
  const label = pct >= 85 ? "High" : pct >= 70 ? "Medium" : "Low";
  return (
    <div className="flex items-center gap-2" title={`Extraction confidence ${pct}% (${label})`}>
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-interactive">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="w-9 text-right text-[11px] font-medium tabular-nums text-muted">{pct}%</span>
    </div>
  );
}

export function Spinner({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg className={`animate-spin text-[#a8b1f0] ${className}`} viewBox="0 0 24 24" fill="none" aria-label="Loading">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
    </svg>
  );
}

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-line bg-surface-elevated/50 px-6 py-14 text-center">
      <p className="text-[14px] font-semibold text-ink/80">{title}</p>
      {hint && <p className="max-w-md text-[12px] leading-5 text-muted">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
