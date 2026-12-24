import type { AuditStatus, FindingSeverity, FindingStatus } from "@/lib/types";

const STATUS_STYLES: Record<AuditStatus, string> = {
  draft: "tone-neutral",
  uploading: "tone-info",
  processing: "tone-info",
  extraction_review: "tone-warn",
  ready_for_audit: "tone-warn",
  auditing: "tone-info",
  review_required: "tone-warn",
  completed: "tone-ok",
  failed: "tone-danger",
};

const STATUS_LABELS: Record<AuditStatus, string> = {
  draft: "Draft",
  uploading: "Uploading",
  processing: "Processing",
  extraction_review: "Extraction Review",
  ready_for_audit: "Ready for Audit",
  auditing: "Auditing",
  review_required: "Review Required",
  completed: "Completed",
  failed: "Failed",
};

export function AuditStatusBadge({ status }: { status: AuditStatus | string }) {
  const key = (status in STATUS_STYLES ? status : "draft") as AuditStatus;
  if (key === "review_required") {
    // Boxy solid warning yellow (matches the sidebar pending-count badge)
    // instead of the translucent pill used by the other statuses.
    return (
      <span className="chip rounded-md bg-warn font-semibold text-[#161719]">
        {STATUS_LABELS[key]}
      </span>
    );
  }
  return (
    <span className={`chip ${STATUS_STYLES[key]}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" aria-hidden="true" />
      {STATUS_LABELS[key]}
    </span>
  );
}

export const SEVERITY_STYLES: Record<FindingSeverity, string> = {
  critical: "bg-danger text-[#1a0505] ring-1 ring-inset ring-danger/60",
  high: "tone-danger",
  medium: "tone-warn",
  low: "tone-info",
  informational: "tone-neutral",
};

export const SEVERITY_LABELS: Record<FindingSeverity, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  informational: "Informational",
};

export function SeverityBadge({ severity }: { severity: FindingSeverity | string }) {
  const key = (["critical", "high", "medium", "low", "informational"].includes(severity)
    ? severity
    : "medium") as FindingSeverity;
  return <span className={`chip uppercase tracking-[0.06em] ${SEVERITY_STYLES[key]}`}>{SEVERITY_LABELS[key]}</span>;
}

const FINDING_STATUS_STYLES: Record<FindingStatus, string> = {
  open: "tone-danger",
  under_review: "tone-warn",
  confirmed: "tone-warn",
  false_positive: "tone-neutral",
  resolved: "tone-ok",
  waived: "tone-accent",
  closed: "tone-neutral",
};

export function FindingStatusBadge({ status }: { status: FindingStatus | string }) {
  const key = (status in FINDING_STATUS_STYLES ? status : "open") as FindingStatus;
  const label = key.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
  return <span className={`chip ${FINDING_STATUS_STYLES[key]}`}>{label}</span>;
}
