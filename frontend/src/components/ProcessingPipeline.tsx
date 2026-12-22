"use client";

import { useMemo, useState } from "react";
import type { AuditDetail, Finding } from "@/lib/types";
import { Icons } from "./Icons";

export type StageStatus = "done" | "active" | "review" | "error" | "pending";

export interface FieldStats {
  extracted: number;
  verified: number;
  corrected: number;
}

interface Stage {
  id: string;
  label: string;
  short: string;
  status: StageStatus;
  summary: string;
  details: { label: string; value: string }[];
  action?: { label: string; tab: WorkspaceTab };
}

export type WorkspaceTab = "overview" | "documents" | "extraction" | "comparison" | "rules" | "findings" | "traceability" | "replay" | "report";

const STATUS_STYLE: Record<StageStatus, { ring: string; dot: string; text: string; label: string }> = {
  done: { ring: "border-ok/40", dot: "bg-ok", text: "text-ok", label: "Complete" },
  active: { ring: "border-accent/50", dot: "bg-accent", text: "text-[#a8b1f0]", label: "In progress" },
  review: { ring: "border-warn/50", dot: "bg-warn", text: "text-warn", label: "Review" },
  error: { ring: "border-danger/50", dot: "bg-danger", text: "text-danger", label: "Failed" },
  pending: { ring: "border-line", dot: "bg-muted/40", text: "text-muted", label: "Pending" },
};

export function ProcessingPipeline({
  audit,
  findings,
  comparisonCounts,
  fieldStats,
  onNavigate,
}: {
  audit: AuditDetail;
  findings: Finding[];
  comparisonCounts: Record<string, number> | null;
  fieldStats: FieldStats | null;
  onNavigate: (tab: WorkspaceTab) => void;
}) {
  const [selected, setSelected] = useState<string>("upload");

  const stages = useMemo<Stage[]>(() => {
    const docs = audit.documents;
    const totalDocs = docs.length;
    const processed = docs.filter((d) => d.status === "processed").length;
    const failedDocs = docs.filter((d) => d.status === "failed").length;
    const needsReview = docs.filter((d) => d.classification_status === "needs_review").length;
    const avgConf = totalDocs
      ? Math.round((docs.reduce((s, d) => s + (d.classification_confidence || 0), 0) / totalDocs) * 100)
      : 0;
    const cmpTotal = comparisonCounts ? Object.values(comparisonCounts).reduce((s, v) => s + v, 0) : 0;
    const cmpDiscrepancy = comparisonCounts?.potential_discrepancy ?? 0;
    const cmpReview = comparisonCounts?.review_required ?? 0;
    const unresolved = findings.filter((f) => ["open", "under_review", "confirmed"].includes(f.status)).length;
    const resolved = findings.length - unresolved;
    const isRunning = audit.status === "auditing" || audit.status === "processing" || audit.status === "uploading";
    const fields = fieldStats;

    const upload: StageStatus = totalDocs > 0 ? "done" : isRunning ? "active" : "pending";
    const classification: StageStatus = totalDocs === 0 ? "pending" : needsReview > 0 ? "review" : isRunning ? "active" : "done";
    const ocr: StageStatus = totalDocs === 0 ? "pending" : failedDocs > 0 ? "error" : isRunning ? "active" : processed === totalDocs ? "done" : "active";
    const extraction: StageStatus = !fields || fields.extracted === 0 ? (processed > 0 && !isRunning ? "review" : isRunning ? "active" : "pending") : fields.verified >= fields.extracted ? "done" : "review";
    const normalization: StageStatus = extraction === "done" ? "done" : extraction === "pending" ? "pending" : "active";
    const comparison: StageStatus = cmpTotal > 0 ? "done" : isRunning ? "active" : "pending";
    const rules: StageStatus = cmpTotal > 0 ? (cmpDiscrepancy > 0 ? "review" : "done") : isRunning ? "active" : "pending";
    const findingsStage: StageStatus = cmpTotal > 0 ? (unresolved > 0 ? "review" : "done") : isRunning ? "active" : "pending";
    const humanReview: StageStatus = findings.length === 0 ? (cmpTotal > 0 ? "done" : "pending") : unresolved === 0 ? "done" : "active";
    const report: StageStatus = audit.reports_count > 0 ? "done" : cmpTotal > 0 && unresolved === 0 ? "active" : "pending";

    return [
      {
        id: "upload", label: "Upload", short: "Upload", status: upload,
        summary: totalDocs > 0 ? `${totalDocs} document${totalDocs > 1 ? "s" : ""} in the presentation` : "No documents uploaded yet",
        details: [
          { label: "Documents", value: String(totalDocs) },
          { label: "Processed", value: `${processed}/${totalDocs || 0}` },
          { label: "Failed", value: String(failedDocs) },
        ],
        action: { label: "Open documents", tab: "documents" },
      },
      {
        id: "classification", label: "Classification", short: "Classify", status: classification,
        summary: needsReview > 0 ? `${needsReview} document${needsReview > 1 ? "s" : ""} need type confirmation` : `Automatic document typing · avg confidence ${avgConf}%`,
        details: [
          { label: "Avg confidence", value: totalDocs ? `${avgConf}%` : "—" },
          { label: "Needs review", value: String(needsReview) },
          { label: "Types covered", value: "LC · Invoice · PL · B/L · COO · Certs" },
        ],
        action: { label: "Confirm document types", tab: "documents" },
      },
      {
        id: "ocr", label: "OCR / Text Extraction", short: "OCR", status: ocr,
        summary: failedDocs > 0 ? `${failedDocs} document${failedDocs > 1 ? "s" : ""} failed text extraction` : `${processed}/${totalDocs} documents read (PDF/JPG/PNG)`,
        details: [
          { label: "Engine", value: "PyMuPDF text layer (scanned OCR not enabled)" },
          { label: "Processed", value: `${processed}/${totalDocs || 0}` },
          { label: "Failed", value: String(failedDocs) },
        ],
        action: { label: "View documents", tab: "documents" },
      },
      {
        id: "extraction", label: "Field Extraction", short: "Extract", status: extraction,
        summary: fields && fields.extracted > 0 ? `${fields.extracted} fields · ${fields.verified} verified · ${fields.extracted - fields.verified} pending` : "Fields extract when the audit runs",
        details: [
          { label: "Fields extracted", value: fields ? String(fields.extracted) : "—" },
          { label: "Verified", value: fields ? String(fields.verified) : "—" },
          { label: "Corrected", value: fields ? String(fields.corrected) : "—" },
        ],
        action: { label: "Verify extraction", tab: "extraction" },
      },
      {
        id: "normalization", label: "Normalization", short: "Normalize", status: normalization,
        summary: "Dates → ISO 8601 · currencies → ISO 4217 · amounts → exact decimal · quantities → base units · names → case/suffix-insensitive",
        details: [
          { label: "Dates", value: "ISO 8601, day-first ambiguity flagged" },
          { label: "Currency", value: "ISO 4217" },
          { label: "Amounts", value: "Exact decimal (no float drift)" },
        ],
        action: { label: "Review extracted values", tab: "extraction" },
      },
      {
        id: "comparison", label: "Cross-Document Comparison", short: "Compare", status: comparison,
        summary: cmpTotal > 0 ? `${cmpTotal} field-level comparisons across documents` : "Comparison runs after extraction",
        details: [
          { label: "Comparisons run", value: cmpTotal > 0 ? String(cmpTotal) : "—" },
          { label: "Discrepancies", value: String(cmpDiscrepancy) },
          { label: "Need review", value: String(cmpReview) },
        ],
        action: { label: "Open comparison matrix", tab: "comparison" },
      },
      {
        id: "rules", label: "Rule Engine", short: "Rules", status: rules,
        summary: cmpTotal > 0 ? "16 deterministic checks (UCP 600 / ISBP 821 MVP) + 2 coverage checks" : "Rules run after comparison",
        details: [
          { label: "Deterministic rules", value: "16 implemented" },
          { label: "Contextual layer", value: "Tolerance & similarity (in-registry)" },
          { label: "AI-assisted layer", value: "Extraction only — never decides findings" },
        ],
        action: { label: "Inspect rule execution", tab: "rules" },
      },
      {
        id: "findings", label: "Findings", short: "Findings", status: findingsStage,
        summary: findings.length > 0 ? `${findings.length} findings · ${unresolved} unresolved` : "No findings generated",
        details: [
          { label: "Total", value: String(findings.length) },
          { label: "Unresolved", value: String(unresolved) },
          { label: "Resolved / closed", value: String(resolved) },
        ],
        action: { label: "Open findings", tab: "findings" },
      },
      {
        id: "review", label: "Human Review", short: "Review", status: humanReview,
        summary: findings.length === 0 ? "Nothing awaits review" : unresolved === 0 ? "All findings reviewed" : `${unresolved} finding${unresolved > 1 ? "s" : ""} await a qualified reviewer`,
        details: [
          { label: "Awaiting review", value: String(unresolved) },
          { label: "Reviewed", value: String(resolved) },
          { label: "Policy", value: "Human sign-off mandatory before banking presentation" },
        ],
        action: { label: "Review findings", tab: "findings" },
      },
      {
        id: "report", label: "Report", short: "Report", status: report,
        summary: audit.reports_count > 0 ? `${audit.reports_count} report version${audit.reports_count > 1 ? "s" : ""} generated` : "Generate the evidence-backed PDF when review is complete",
        details: [
          { label: "Reports", value: String(audit.reports_count) },
          { label: "Formats", value: "PDF + JSON snapshot" },
          { label: "Ruleset", value: "UCP 600 (2007) + ISBP 821 (2013) · v1.0.0" },
        ],
        action: { label: "Go to report", tab: "report" },
      },
    ];
  }, [audit, findings, comparisonCounts, fieldStats]);

  const selectedStage = stages.find((s) => s.id === selected) ?? stages[0];

  return (
    <section aria-label="Document processing pipeline">
      {/* Stage rail */}
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-5 xl:grid-cols-10">
        {stages.map((stage, index) => {
          const style = STATUS_STYLE[stage.status];
          const isSelected = selected === stage.id;
          return (
            <li key={stage.id}>
              <button
                onClick={() => setSelected(stage.id)}
                aria-pressed={isSelected}
                aria-label={`${stage.label}: ${style.label}`}
                className={`group flex h-full w-full flex-col items-stretch rounded-md border bg-surface px-2 pb-2 pt-2.5 text-left transition-all duration-150 ease-unslop motion-reduce:transition-none ${
                  isSelected ? `border-accent/50 ring-1 ring-accent/40` : style.ring + " hover:border-white/20"
                }`}
              >
                <span className="flex items-center justify-between gap-1">
                  <span className="font-mono text-[10px] font-medium text-muted/70">{String(index + 1).padStart(2, "0")}</span>
                  <span className={`h-2 w-2 rounded-full ${style.dot}`} aria-hidden="true" />
                </span>
                <span className="mt-1.5 text-[11px] font-semibold leading-tight text-ink/90">{stage.short}</span>
                <span className={`mt-0.5 text-[10px] font-medium leading-tight ${style.text}`}>{style.label}</span>
              </button>
            </li>
          );
        })}
      </ol>

      {/* Detail panel for the selected stage */}
      <div className="mt-3 rounded-md border border-line bg-surface px-4 py-3" role="status">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <p className="text-[12px] font-semibold text-ink">
              {selectedStage.label}
              <span className={`ml-2 text-[11px] font-medium ${STATUS_STYLE[selectedStage.status].text}`}>· {STATUS_STYLE[selectedStage.status].label}</span>
            </p>
            <p className="mt-1 max-w-prose text-[12px] leading-5 text-muted">{selectedStage.summary}</p>
          </div>
          {selectedStage.action && (
            <button className="btn-secondary h-8 text-[12px]" onClick={() => onNavigate(selectedStage.action!.tab)}>
              {selectedStage.action.label}
              <Icons.chevronRight width={13} height={13} />
            </button>
          )}
        </div>
        <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-2 border-t border-line pt-3">
          {selectedStage.details.map((d) => (
            <div key={d.label}>
              <dt className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted/80">{d.label}</dt>
              <dd className="mt-0.5 text-[12px] font-medium tabular-nums text-ink/90">{d.value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
