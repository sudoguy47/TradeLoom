"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ChangeEvent, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import AppShell from "@/components/AppShell";
import { AuditStatusBadge, FindingStatusBadge, SeverityBadge } from "@/components/Badges";
import { ChartCard, ChartTooltip, CHART_AXIS, CHART_GRID, SEVERITY_COLORS } from "@/components/charts";
import { ConfidenceBar, EmptyState, Spinner } from "@/components/ConfidenceBar";
import { AuditReplayAndVersions } from "@/components/AuditReplayAndVersions";
import { CrossDocumentComparison } from "@/components/CrossDocumentComparison";
import { DocumentRelationshipGraph, type ExtractionSummary } from "@/components/DocumentRelationshipGraph";
import { EvidenceTraceabilityGraph } from "@/components/EvidenceTraceabilityGraph";
import { Icons } from "@/components/Icons";
import { ProcessingPipeline, type FieldStats, type WorkspaceTab } from "@/components/ProcessingPipeline";
import { RuleEngineDiagram } from "@/components/RuleEngineDiagram";
import { api, API_URL, downloadFile, getToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  AuditDetail, AuditDocument, AuditWorkflowResponse, BatchInvestigationResponse, ComparisonRow, ExtractedField, Finding, FindingDetail, FindingInvestigation, FindingSeverity, IndependentVerificationResult,
  GeneratedReport,
} from "@/lib/types";

type Tab = WorkspaceTab;

const ROLE_RANK: Record<string, number> = { viewer: 1, auditor: 2, commercial_manager: 3, admin: 4, owner: 5 };

const DOC_TYPE_OPTIONS = [
  { value: "lc", label: "Letter of Credit" },
  { value: "commercial_invoice", label: "Commercial Invoice" },
  { value: "packing_list", label: "Packing List" },
  { value: "bill_of_lading", label: "Bill of Lading" },
  { value: "certificate_of_origin", label: "Certificate of Origin" },
  { value: "insurance_certificate", label: "Insurance Certificate" },
  { value: "inspection_certificate", label: "Inspection Certificate" },
  { value: "other", label: "Other" },
];
const humanize = (s: string) => s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
const docTypeLabel = (t: string) => DOC_TYPE_OPTIONS.find((o) => o.value === t)?.label ?? humanize(t);
const fmtSize = (bytes: number) => bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
const fmtDate = (iso: string | null) => iso ? new Date(iso).toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";

function AuditWorkspace() {
  const params = useParams<{ id: string }>();
  const auditId = params.id;
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useAuth();
  const role = user?.organization?.role ?? "viewer";
  const canEdit = (ROLE_RANK[role] ?? 0) >= 2;
  const canApprove = (ROLE_RANK[role] ?? 0) >= 3;
  const isAdmin = (ROLE_RANK[role] ?? 0) >= 4;

  const [audit, setAudit] = useState<AuditDetail | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [comparisons, setComparisons] = useState<ComparisonRow[]>([]);
  const [fieldStats, setFieldStats] = useState<FieldStats | null>(null);
  const [extractionByDoc, setExtractionByDoc] = useState<Record<string, ExtractionSummary>>({});
  const [focusDocId, setFocusDocId] = useState<string | null>(null);
  const [focusPage, setFocusPage] = useState<number | null>(null);

  const comparisonCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const row of comparisons) counts[row.result] = (counts[row.result] ?? 0) + 1;
    return Object.keys(counts).length ? counts : null;
  }, [comparisons]);

  const loadAudit = useCallback(async () => {
    const data = await api.get<AuditDetail>(`/api/v1/audits/${auditId}`);
    setAudit(data);
    return data;
  }, [auditId]);

  const loadFindings = useCallback(async () => {
    const data = await api.get<{ items: Finding[] }>(`/api/v1/audits/${auditId}/findings`);
    setFindings(data.items);
  }, [auditId]);

  const loadResults = useCallback(async () => {
    const data = await api.get<{ counts: Record<string, number>; comparisons: ComparisonRow[] }>(`/api/v1/audits/${auditId}/results`);
    setComparisons(data.comparisons ?? []);
  }, [auditId]);

  const loadExtractionSummaries = useCallback(async (docs: AuditDocument[]) => {
    if (docs.length === 0) {
      setFieldStats({ extracted: 0, verified: 0, corrected: 0 });
      setExtractionByDoc({});
      return;
    }
    const results = await Promise.allSettled(
      docs.map((d) =>
        api.get<{ fields: ExtractedField[]; fields_verified: number }>(`/api/v1/documents/${d.id}/extraction`)
          .then((r) => ({ id: d.id, fields: r.fields, verified: r.fields_verified }))
      )
    );
    const byDoc: Record<string, ExtractionSummary> = {};
    let extracted = 0, verified = 0, corrected = 0;
    for (const r of results) {
      if (r.status !== "fulfilled") continue;
      const { id, fields, verified: v } = r.value;
      byDoc[id] = { extracted: fields.length, verified: v };
      extracted += fields.length;
      verified += v;
      corrected += fields.filter((f) => f.verification_status === "corrected").length;
    }
    setExtractionByDoc(byDoc);
    setFieldStats({ extracted, verified, corrected });
  }, []);

  useEffect(() => {
    loadAudit().catch((e) => setError(e.message));
    loadFindings().catch(() => undefined);
    loadResults().catch(() => undefined);
  }, [loadAudit, loadFindings, loadResults]);

  useEffect(() => {
    if (audit) loadExtractionSummaries(audit.documents).catch(() => undefined);
  }, [audit?.documents, loadExtractionSummaries]); // eslint-disable-line react-hooks/exhaustive-deps

  // Deep-link: ?created=1 → open documents tab after create
  useEffect(() => {
    if (searchParams.get("created") === "1") setTab("documents");
  }, [searchParams]);

  async function runAudit() {
    setBusy("run");
    setError(null);
    try {
      await api.post(`/api/v1/audits/${auditId}/run`);
      setAudit((a) => (a ? { ...a, status: "auditing" } : a));
      // Poll until finished
      for (let i = 0; i < 60; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const s = await api.get<{ status: string; error_message: string }>(`/api/v1/audits/${auditId}/status`);
        if (s.status !== "auditing" && s.status !== "processing") break;
      }
      await loadAudit();
      await loadFindings();
      await loadResults();
      if (audit) await loadExtractionSummaries(audit.documents);
      setTab("findings");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Audit run failed.");
      await loadAudit().catch(() => undefined);
    } finally {
      setBusy(null);
    }
  }

  async function deleteAudit() {
    if (!window.confirm(`Delete audit ${audit?.reference} and all its documents, findings and reports? This cannot be undone.`)) return;
    setBusy("delete");
    try {
      await api.delete(`/api/v1/audits/${auditId}`);
      router.push("/audits");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed.");
      setBusy(null);
    }
  }

  const openDocument = useCallback((docId: string) => {
    setFocusDocId(docId);
    setTab("documents");
  }, []);

  if (!audit) {
    return (
      <AppShell>
        <div className="flex h-full items-center justify-center py-32">
          {error ? <p className="text-[13px] text-[#f0a3a3]">{error}</p> : <Spinner className="h-8 w-8" />}
        </div>
      </AppShell>
    );
  }

  const isRunning = audit.status === "auditing" || audit.status === "processing";

  return (
    <AppShell>
      <div className="mx-auto max-w-[1400px] px-4 py-5 sm:px-6">
        {/* Breadcrumb + header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <nav className="flex items-center gap-1.5 text-[11px] font-medium text-muted" aria-label="Breadcrumb">
              <Link href="/audits" className="hover:text-ink">Audits</Link>
              <Icons.chevronRight width={11} height={11} aria-hidden="true" />
              <span className="text-ink/80">{audit.reference}</span>
            </nav>
            <div className="mt-1.5 flex flex-wrap items-center gap-3">
              <h1 className="text-[22px] font-semibold tracking-[-0.02em] text-ink">{audit.reference}</h1>
              <AuditStatusBadge status={audit.status} />
              {audit.lc_number && <span className="rounded-md bg-interactive px-2 py-1 font-mono text-[11px] text-ink/80">{audit.lc_number}</span>}
            </div>
            <p className="mt-1 text-[11px] text-muted">
              Created {fmtDate(audit.created_at)}{audit.completed_at ? ` · Completed ${fmtDate(audit.completed_at)}` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {canEdit && (
              <button onClick={runAudit} disabled={busy !== null || isRunning} className="btn-primary">
                {busy === "run" || isRunning ? <Spinner className="h-4 w-4 text-white" /> : <Icons.refresh width={16} height={16} />}
                {audit.status === "draft" || audit.status === "uploading" ? "Run Audit" : "Re-run Audit"}
              </button>
            )}
            {isAdmin && (
              <button onClick={deleteAudit} disabled={busy !== null} className="btn-danger" title="Delete audit" aria-label="Delete audit">
                <Icons.trash width={16} height={16} />
              </button>
            )}
          </div>
        </div>

        {error && (
          <div role="alert" className="mt-4 flex items-start gap-2 rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] leading-5 text-[#f0a3a3]">
            <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}
        {audit.status === "failed" && audit.error_message && (
          <div role="alert" className="mt-4 flex items-start gap-2 rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] leading-5 text-[#f0a3a3]">
            <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span><strong>Processing failed:</strong> {audit.error_message}</span>
          </div>
        )}

        {/* Processing pipeline — the audit's spine */}
        <div className="mt-5">
          <ProcessingPipeline
            audit={audit}
            findings={findings}
            comparisonCounts={comparisonCounts}
            fieldStats={fieldStats}
            onNavigate={setTab}
          />
        </div>

        {/* Tabs */}
        <div className="mt-5 border-b border-line">
          <div className="flex gap-1 overflow-x-auto" role="tablist" aria-label="Audit workspace sections">
            {([
              { id: "overview", label: "Overview" },
              { id: "documents", label: `Documents (${audit.documents.length})` },
              { id: "extraction", label: "Extraction" },
              { id: "comparison", label: "Comparison" },
              { id: "rules", label: "Rule Engine" },
              { id: "findings", label: `Findings (${audit.findings_summary.unresolved})` },
              { id: "traceability", label: "Evidence Graph" },
              { id: "replay", label: "Revisions & Replay" },
              { id: "report", label: "Report" },
            ] as { id: Tab; label: string }[]).map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className={`tab ${tab === t.id ? "tab-active" : ""}`} onClick={() => setTab(t.id)}>
                {t.label}
              </button>
            ))}
          </div>
        </div>

        {/* Tab panels */}
        <div className="mt-5">
          {tab === "overview" && (
            <OverviewTab audit={audit} comparisonCounts={comparisonCounts} onGoFindings={() => setTab("findings")} onGoDocuments={() => setTab("documents")} />
          )}
          {tab === "documents" && (
            <DocumentsTab audit={audit} canEdit={canEdit} onChanged={loadAudit} focusDocId={focusDocId} extractionByDoc={extractionByDoc} findings={findings} onFocusDoc={setFocusDocId} onOpenExtraction={(docId) => { setFocusDocId(docId); setFocusPage(null); setTab("extraction"); }} />
          )}
          {tab === "extraction" && (
            <ExtractionTab audit={audit} canEdit={canEdit} initialDocId={focusDocId} initialPage={focusPage} onChanged={() => audit && loadExtractionSummaries(audit.documents)} />
          )}
          {tab === "comparison" && (
            <CrossDocumentComparison auditId={audit.id} documents={audit.documents} />
          )}
          {tab === "rules" && (
            <RuleEngineDiagram comparisonRows={comparisons} />
          )}
          {tab === "findings" && (
            <FindingsTab
              auditId={auditId}
              findings={findings}
              documents={audit.documents}
              canEdit={canEdit}
              canApprove={canApprove}
              onNavigateEvidence={(docId, pageNo) => {
                setFocusDocId(docId);
                setFocusPage(pageNo);
                setTab("extraction");
              }}
              onChanged={async () => { await Promise.all([loadFindings(), loadAudit(), loadResults()]); }}
            />
          )}
          {tab === "traceability" && (
            <EvidenceTraceabilityGraph
              auditId={auditId}
              findings={findings}
              canEdit={canEdit}
              onNavigateEvidence={(docId, pageNo) => {
                setFocusDocId(docId);
                setFocusPage(pageNo);
                setTab("extraction");
              }}
            />
          )}
          {tab === "replay" && (
            <AuditReplayAndVersions
              auditId={auditId}
              documents={audit.documents}
              canEdit={canEdit}
              onChanged={async () => { await Promise.all([loadFindings(), loadAudit(), loadResults()]); }}
            />
          )}
          {tab === "report" && (
            <ReportTab auditId={auditId} auditStatus={audit.status} canEdit={canEdit} audit={audit} comparisonCounts={comparisonCounts} fieldStats={fieldStats} />
          )}
        </div>
      </div>
    </AppShell>
  );
}

/* ------------------------------------------------------------------ */
/* Overview tab                                                        */
/* ------------------------------------------------------------------ */

function OverviewTab({ audit, comparisonCounts, onGoFindings, onGoDocuments }: {
  audit: AuditDetail;
  comparisonCounts: Record<string, number> | null;
  onGoFindings: () => void;
  onGoDocuments: () => void;
}) {
  const [wfData, setWfData] = useState<AuditWorkflowResponse | null>(null);
  const [wfBusy, setWfBusy] = useState(false);

  const loadWorkflow = useCallback(async () => {
    try {
      const data = await api.get<AuditWorkflowResponse>(`/api/v1/audits/${audit.id}/workflow`);
      setWfData(data);
    } catch {
      /* ignore */
    }
  }, [audit.id]);

  useEffect(() => {
    loadWorkflow();
  }, [loadWorkflow, audit.status]);

  async function decideWorkflowApproval(approvalId: string, decision: "approve" | "reject") {
    setWfBusy(true);
    try {
      await api.post(`/api/v1/approvals/${approvalId}/decision`, { decision, notes: "" });
      await loadWorkflow();
    } finally {
      setWfBusy(false);
    }
  }

  const lc = audit.letter_of_credit;
  const infoRows: [string, string][] = [
    ["Audit Reference", audit.reference],
    ["Applicant", audit.applicant || "—"],
    ["Beneficiary", audit.beneficiary || "—"],
    ["Transaction Type", humanize(audit.transaction_type)],
    ["Currency", audit.currency],
    ["Description", audit.description || "—"],
  ];
  const lcRows: [string, string][] = lc ? [
    ["LC Number", lc.lc_number || "—"],
    ["Issuing Bank", lc.issuing_bank || "—"],
    ["Advising Bank", lc.advising_bank || "—"],
    ["Issue Date", lc.issue_date || "—"],
    ["Expiry Date", lc.expiry_date || "—"],
    ["Latest Shipment", lc.latest_shipment_date || "—"],
    ["Port of Loading", lc.port_of_loading || "—"],
    ["Port of Discharge", lc.port_of_discharge || "—"],
    ["Amount", lc.amount ? `${lc.currency || ""} ${lc.amount}` : "—"],
    ["Goods Description", lc.goods_description || "—"],
  ] : [];

  const checkChips = [
    { label: "Passed", value: comparisonCounts?.pass ?? 0, tone: "tone-ok" },
    { label: "Discrepancies", value: comparisonCounts?.potential_discrepancy ?? 0, tone: "tone-danger" },
    { label: "Need Review", value: comparisonCounts?.review_required ?? 0, tone: "tone-warn" },
    { label: "Insufficient Evidence", value: comparisonCounts?.insufficient_evidence ?? 0, tone: "tone-info" },
    { label: "Not Applicable", value: comparisonCounts?.not_applicable ?? 0, tone: "tone-neutral" },
  ];

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-5">
      <div className="space-y-5 xl:col-span-3">
        {/* Presentation Health Score (Deterministic UCP 600 Assessment) */}
        {audit.findings_summary?.health_score != null && (
          <section className="card p-5 border-l-4" style={{
            borderLeftColor: audit.findings_summary.compliance_grade === "A" ? "#4cb782" : audit.findings_summary.compliance_grade === "B" ? "#d7a642" : "#eb5757"
          }}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[10px] font-medium uppercase tracking-[0.1em] text-muted">Presentation Health Assessment</p>
                <div className="mt-1.5 flex items-center gap-3">
                  <span className={`inline-flex h-9 w-9 items-center justify-center rounded-md font-mono text-[17px] font-bold ${
                    audit.findings_summary.compliance_grade === "A" ? "bg-ok/15 text-ok border border-ok/30" :
                    audit.findings_summary.compliance_grade === "B" ? "bg-warn/15 text-warn border border-warn/30" :
                    "bg-danger/15 text-danger border border-danger/30"
                  }`}>
                    {audit.findings_summary.compliance_grade}
                  </span>
                  <div>
                    <h3 className="text-[15px] font-semibold tracking-[-0.011em] text-ink">{audit.findings_summary.compliance_label}</h3>
                    <p className="text-[11px] text-muted">Deterministic readiness score before bank submission</p>
                  </div>
                </div>
              </div>
              <div className="text-right">
                <span className="text-[26px] font-semibold tabular-nums text-ink">{audit.findings_summary.health_score}<span className="text-[15px] text-muted">%</span></span>
              </div>
            </div>

            <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-interactive">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${audit.findings_summary.health_score}%`,
                  background: audit.findings_summary.compliance_grade === "A" ? "#4cb782" : audit.findings_summary.compliance_grade === "B" ? "#d7a642" : "#eb5757"
                }}
              />
            </div>

            <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-[11px] text-muted">
              <span>Critical discrepancies: <strong className="tabular-nums text-ink">{audit.findings_summary.open_critical ?? 0}</strong></span>
              <span>High discrepancies: <strong className="tabular-nums text-ink">{audit.findings_summary.open_high ?? 0}</strong></span>
              <span>Unconfirmed doc types: <strong className="tabular-nums text-ink">{audit.findings_summary.unconfirmed_docs ?? 0}</strong></span>
            </div>
          </section>
        )}

        {/* Transaction overview */}
        <section className="card p-5">
          <h2 className="text-[14px] font-semibold text-ink">Transaction Overview</h2>
          <dl className="mt-3 grid grid-cols-1 gap-x-6 sm:grid-cols-2">
            {infoRows.map(([k, v]) => (
              <div key={k} className="border-b border-line py-2.5 last:border-0 sm:last:border-b">
                <dt className="label">{k}</dt>
                <dd className="mt-0.5 break-words text-[13px] font-medium text-ink/90">{v}</dd>
              </div>
            ))}
          </dl>
        </section>

        {/* LC information */}
        <section className="card p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-semibold text-ink">Letter of Credit</h2>
            {!lc && <span className="text-[11px] text-muted">Extracted after the audit runs</span>}
          </div>
          {lc ? (
            <dl className="mt-3 grid grid-cols-1 gap-x-6 sm:grid-cols-2">
              {lcRows.map(([k, v]) => (
                <div key={k} className="border-b border-line py-2.5 last:border-0 sm:last:border-b">
                  <dt className="label">{k}</dt>
                  <dd className="mt-0.5 break-words text-[13px] font-medium text-ink/90">{v}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="mt-3 rounded-md border border-dashed border-line bg-surface-elevated px-4 py-5 text-center text-[12px] text-muted">
              Upload the LC document and run the audit to see extracted credit terms here.
            </p>
          )}
        </section>

        {/* Rule checks summary */}
        {comparisonCounts && (
          <section className="card p-5">
            <h2 className="text-[14px] font-semibold text-ink">Rule Checks</h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {checkChips.map((chip) => (
                <span key={chip.label} className={`rounded-md px-3 py-2 text-[12px] font-medium ${chip.tone}`}>
                  <span className="mr-1.5 text-[16px] tabular-nums">{chip.value}</span>{chip.label}
                </span>
              ))}
            </div>
            {(audit.findings_summary.unresolved ?? 0) > 0 && (
              <button onClick={onGoFindings} className="btn-primary mt-4 h-9 text-[12px]">
                Review {audit.findings_summary.unresolved} unresolved finding{audit.findings_summary.unresolved > 1 ? "s" : ""}
                <Icons.chevronRight width={14} height={14} aria-hidden="true" />
              </button>
            )}
          </section>
        )}
      </div>

      {/* Right rail: workflow observability + processing log */}
      <div className="space-y-5 xl:col-span-2">
        {wfData?.workflow && (
          <section className="card p-5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-[14px] font-semibold text-ink">Workflow Execution</h2>
                <p className="text-[11px] text-muted">
                  {wfData.workflow.orchestrator} · Stage {wfData.workflow.stage_index}/{wfData.workflow.total_stages} · {wfData.workflow.current_stage}
                </p>
              </div>
              <span className={`chip ${
                wfData.workflow.status === "completed" ? "tone-ok"
                : wfData.workflow.status === "failed" || wfData.workflow.status === "cancelled" ? "tone-danger"
                : "tone-warn"
              }`}>
                {wfData.workflow.status}
              </span>
            </div>
            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-interactive">
              <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${wfData.workflow.progress_pct}%` }} />
            </div>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
              <span>Retries: <strong className="text-ink">{wfData.workflow.retry_count}</strong></span>
              <span>Stages logged: <strong className="text-ink">{wfData.workflow.stage_timings.length}</strong></span>
            </div>
            {wfData.workflow.last_error && (
              <p className="mt-2 rounded bg-[#eb5757]/10 px-2.5 py-1.5 text-[11px] text-[#f0a3a3]">
                {wfData.workflow.last_error}
              </p>
            )}
            {wfData.pending_approvals.length > 0 && (
              <div className="mt-3 space-y-2 border-t border-line pt-3">
                <p className="label text-warn">Pending Human Approvals ({wfData.pending_approvals.length})</p>
                {wfData.pending_approvals.map((ap) => (
                  <div key={ap.id} className="rounded-md border border-line bg-surface-elevated p-2.5 text-[11px]">
                    <p className="font-medium text-ink">{ap.reason || ap.approval_type}</p>
                    <div className="mt-2 flex gap-2">
                      <button
                        type="button"
                        disabled={wfBusy}
                        onClick={() => decideWorkflowApproval(ap.id, "approve")}
                        className="btn-secondary h-7 px-2 text-[11px]"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={wfBusy}
                        onClick={() => decideWorkflowApproval(ap.id, "reject")}
                        className="btn-ghost h-7 px-2 text-[11px]"
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        <section className="card p-5">
          <h2 className="text-[14px] font-semibold text-ink">Processing Log</h2>
          {audit.events.length === 0 ? (
            <p className="mt-3 text-[12px] text-muted">No events yet. Upload documents and run the audit.</p>
          ) : (
            <ol className="relative ml-1.5 mt-4 space-y-3.5 border-l border-line pl-4">
              {audit.events.map((e) => (
                <li key={e.id} className="relative text-[12px] leading-5">
                  <span aria-hidden="true" className="absolute -left-[21px] top-[5px] h-2 w-2 rounded-full bg-accent ring-2 ring-surface" />
                  <p className="text-ink/85">{e.message}</p>
                  <p className="mt-0.5 text-[10px] text-muted">{e.actor_name} · {fmtDate(e.created_at)}</p>
                </li>
              ))}
            </ol>
          )}
        </section>

        {audit.documents.length === 0 && (
          <button onClick={onGoDocuments} className="card mt-5 flex w-full items-center gap-3 p-5 text-left transition-colors hover:border-white/20 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent motion-reduce:transition-none">
            <div className="rounded-md bg-accent/15 p-2.5 text-[#a8b1f0]"><Icons.upload width={20} height={20} aria-hidden="true" /></div>
            <div>
              <p className="text-[13px] font-semibold text-ink">Upload documents to begin</p>
              <p className="text-[11px] text-muted">LC, commercial invoice and packing list (PDF/JPG/PNG).</p>
            </div>
            <Icons.chevronRight width={16} height={16} className="ml-auto text-muted" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Documents tab — relationship map + table                            */
/* ------------------------------------------------------------------ */

function DocumentsTab({ audit, canEdit, onChanged, focusDocId, extractionByDoc, findings, onFocusDoc, onOpenExtraction }: {
  audit: AuditDetail;
  canEdit: boolean;
  onChanged: () => Promise<unknown>;
  focusDocId: string | null;
  extractionByDoc: Record<string, ExtractionSummary>;
  findings: Finding[];
  onFocusDoc: (docId: string) => void;
  onOpenExtraction: (docId: string) => void;
}) {
  const [uploading, setUploading] = useState(false);
  const [busyDocId, setBusyDocId] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ name: string; state: "pending" | "done" | "error"; message?: string }[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (focusDocId) {
      document.getElementById(`doc-row-${focusDocId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [focusDocId]);

  async function uploadFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (list.length === 0) return;
    setUploading(true);
    setProgress(list.map((f) => ({ name: f.name, state: "pending" })));

    const form = new FormData();
    for (const f of list) form.append("files", f);
    try {
      const res = await api.upload<{ results: { filename: string; ok: boolean; error?: string }[] }>(
        `/api/v1/audits/${audit.id}/documents`, form
      );
      setProgress(res.results.map((r) => ({ name: r.filename, state: r.ok ? "done" : "error", message: r.error })));
      await onChanged();
    } catch (e) {
      setProgress(list.map((f) => ({ name: f.name, state: "error", message: e instanceof Error ? e.message : "Upload failed" })));
    } finally {
      setUploading(false);
    }
  }

  function onDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragOver(false);
    uploadFiles(e.dataTransfer.files);
  }

  async function reclassify(doc: AuditDocument, documentType: string) {
    // Re-extraction behind this select can take seconds (PDF parse + OCR +
    // optional LLM): mark the row busy and disable the control instead of
    // letting it look frozen and accept duplicate submissions.
    setBusyDocId(doc.id);
    try {
      await api.patch(`/api/v1/documents/${doc.id}/classification`, { document_type: documentType });
      await onChanged();
    } finally {
      setBusyDocId(null);
    }
  }

  async function reprocess(doc: AuditDocument) {
    setBusyDocId(doc.id);
    try {
      await api.post(`/api/v1/documents/${doc.id}/reprocess`);
      await onChanged();
    } finally {
      setBusyDocId(null);
    }
  }

  const focusedDoc = focusDocId ? audit.documents.find((d) => d.id === focusDocId) ?? null : null;

  return (
    <div className="space-y-5">
      {/* Relationship map */}
      {audit.documents.length > 0 && (
        <ChartCard
          title="Document Relationship Map"
          subtitle="How this presentation's documents cite and depend on the credit — click any node to locate it below"
          action={focusedDoc ? (
            <button className="btn-secondary h-8 text-[12px]" onClick={() => onOpenExtraction(focusedDoc.id)}>
              Open in Extraction <Icons.chevronRight width={13} height={13} aria-hidden="true" />
            </button>
          ) : undefined}
        >
          <DocumentRelationshipGraph
            documents={audit.documents}
            findings={findings}
            extraction={extractionByDoc}
            focusedId={focusDocId}
            onSelect={onFocusDoc}
          />
        </ChartCard>
      )}

      {/* Upload zone */}
      {canEdit && (
        <div
          role="button" tabIndex={0} aria-label="Upload documents"
          onClick={() => fileInput.current?.click()}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") fileInput.current?.click(); }}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
          className={`card flex cursor-pointer flex-col items-center justify-center gap-2 border-2 border-dashed px-6 py-8 text-center transition-colors duration-150 motion-reduce:transition-none ${
            dragOver ? "border-accent bg-accent/10" : "border-line hover:border-accent/50 hover:bg-white/[0.02]"
          }`}
        >
          <input ref={fileInput} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" className="hidden"
            onChange={(e: ChangeEvent<HTMLInputElement>) => { if (e.target.files) uploadFiles(e.target.files); e.target.value = ""; }} />
          <Icons.upload width={26} height={26} className="text-accent" aria-hidden="true" />
          <p className="text-[13px] font-semibold text-ink/85">Drag &amp; drop documents here, or <span className="text-[#a8b1f0] underline">browse</span></p>
          <p className="text-[11px] text-muted">PDF, JPG or PNG · max 25 MB each · up to 30 pages</p>
        </div>
      )}

      {/* Upload progress */}
      {progress.length > 0 && (
        <ul className="card divide-y divide-white/5">
          {progress.map((p) => (
            <li key={p.name} className="flex items-center gap-3 px-4 py-2.5 text-[12px]">
              {p.state === "pending" && <Spinner className="h-4 w-4" />}
              {p.state === "done" && <Icons.check width={16} height={16} className="text-ok" aria-hidden="true" />}
              {p.state === "error" && <Icons.x width={16} height={16} className="text-danger" aria-hidden="true" />}
              <span className="truncate font-medium text-ink/85">{p.name}</span>
              {p.message && <span className="ml-auto text-[#f0a3a3]">{p.message}</span>}
            </li>
          ))}
        </ul>
      )}

      {/* Document list */}
      {audit.documents.length === 0 ? (
        <EmptyState title="No documents uploaded yet"
          hint="Start with the LC (PDF). The system classifies each file, then extraction runs when you click Run Audit. Originals are preserved and never altered." />
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px]">
              <thead className="bg-white/[0.03]">
                <tr>
                  <th className="th">File</th>
                  <th className="th">Classified As</th>
                  <th className="th">Confidence</th>
                  <th className="th">Pages</th>
                  <th className="th">Size</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {audit.documents.map((doc) => (
                  <tr key={doc.id} id={`doc-row-${doc.id}`} className={`align-top transition-colors motion-reduce:transition-none hover:bg-white/[0.04] ${focusDocId === doc.id ? "bg-accent/10 outline outline-1 -outline-offset-1 outline-accent/50" : ""}`}>
                    <td className="td max-w-[220px]">
                      <p className="truncate font-medium text-ink/90" title={doc.original_filename}>{doc.original_filename}</p>
                      <p className="text-[10px] text-muted">v{doc.version} · {fmtDate(doc.created_at)}</p>
                    </td>
                    <td className="td">
                      {canEdit ? (
                        <select
                          aria-label={`Document type for ${doc.original_filename}`}
                          value={doc.document_type}
                          disabled={busyDocId === doc.id}
                          onChange={(e) => reclassify(doc, e.target.value)}
                          className="input h-8 w-44 text-[12px]"
                        >
                          {DOC_TYPE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                        </select>
                      ) : (
                        docTypeLabel(doc.document_type)
                      )}
                      {doc.classification_status === "needs_review" && (
                        <p className="mt-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-warn"><Icons.alert width={11} height={11} aria-hidden="true" /> Confirm type</p>
                      )}
                    </td>
                    <td className="td"><ConfidenceBar value={doc.classification_confidence} /></td>
                    <td className="td tabular-nums">{doc.page_count}</td>
                    <td className="td">{fmtSize(doc.file_size)}</td>
                    <td className="td"><span className="chip tone-neutral capitalize">{doc.status}</span></td>
                    <td className="td">
                      <div className="flex justify-end gap-1.5">
                        <button className="icon-btn" title="Download original" aria-label={`Download ${doc.original_filename}`}
                          onClick={() => downloadFile(`/api/v1/documents/${doc.id}/download`, doc.original_filename)}>
                          <Icons.download width={15} height={15} />
                        </button>
                        {canEdit && (
                          <button className="icon-btn" title="Re-extract fields" aria-label={`Re-extract ${doc.original_filename}`} disabled={busyDocId === doc.id} onClick={() => reprocess(doc)}>
                            <Icons.refresh width={15} height={15} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Extraction tab — Document Intelligence Viewer                       */
/* ------------------------------------------------------------------ */

function ExtractionTab({ audit, canEdit, initialDocId, initialPage, onChanged }: { audit: AuditDetail; canEdit: boolean; initialDocId?: string | null; initialPage?: number | null; onChanged?: () => void }) {
  const [selectedDocId, setSelectedDocId] = useState<string | null>(initialDocId ?? audit.documents[0]?.id ?? null);
  const [fields, setFields] = useState<ExtractedField[]>([]);
  const [verified, setVerified] = useState(0);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [page, setPage] = useState<number | "all">(initialPage && initialPage > 0 ? initialPage : "all");
  const [confidenceFilter, setConfidenceFilter] = useState<"all" | "unverified" | "low_confidence">("all");
  const [docUrl, setDocUrl] = useState<string | null>(null);
  const [docUrlFailed, setDocUrlFailed] = useState(false);
  const [zoom, setZoom] = useState(100);

  const selectedDoc = audit.documents.find((d) => d.id === selectedDocId) ?? null;

  useEffect(() => {
    if (initialDocId) setSelectedDocId(initialDocId);
  }, [initialDocId]);

  useEffect(() => {
    if (initialPage != null && initialPage > 0) {
      setPage(initialPage);
    }
  }, [initialPage]);

  const load = useCallback(async (docId: string, isCancelled: () => boolean = () => false) => {
    setLoading(true);
    try {
      const data = await api.get<{ fields: ExtractedField[]; fields_verified: number }>(`/api/v1/documents/${docId}/extraction`);
      if (isCancelled()) return;
      setFields(data.fields);
      setVerified(data.fields_verified);
    } catch {
      if (!isCancelled()) setFields([]);
    } finally {
      if (!isCancelled()) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedDocId) {
      setPage("all");
      let cancelled = false;
      load(selectedDocId, () => cancelled).catch(() => { if (!cancelled) setFields([]); });
      return () => { cancelled = true; };
    }
  }, [selectedDocId, load]);

  // Fetch the original document (authenticated) → object URL for inline preview
  useEffect(() => {
    if (!selectedDoc) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    setDocUrl(null);
    setDocUrlFailed(false);
    const token = getToken();
    fetch(`${API_URL}/api/v1/documents/${selectedDoc.id}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    })
      .then((res) => {
        if (!res.ok) throw new Error("preview unavailable");
        return res.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setDocUrl(objectUrl);
      })
      .catch(() => { if (!cancelled) setDocUrlFailed(true); });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [selectedDoc?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function saveEdit(field: ExtractedField) {
    setSaving(true);
    try {
      await api.patch(`/api/v1/documents/${selectedDocId}/extraction/fields`, {
        fields: [{ field_id: field.id, normalized_value: editValue, raw_value: editValue }],
      });
      setEditingId(null);
      await load(selectedDocId!);
      onChanged?.();
    } finally {
      setSaving(false);
    }
  }

  async function toggleVerify(field: ExtractedField) {
    const target = field.verification_status === "verified" ? "pending" : "verified";
    await api.patch(`/api/v1/documents/${selectedDocId}/extraction/fields`, {
      fields: [{ field_id: field.id, verification_status: target }],
    });
    await load(selectedDocId!);
    onChanged?.();
  }

  async function verifyAll() {
    if (!selectedDocId) return;
    await api.post(`/api/v1/documents/${selectedDocId}/verify`, {});
    await load(selectedDocId);
    onChanged?.();
  }

  const pageNumbers = useMemo(
    () => Array.from(new Set(fields.map((f) => f.page))).filter((p) => p > 0).sort((a, b) => a - b),
    [fields]
  );
  const visibleFields = useMemo(() => {
    let list = page === "all" ? fields : fields.filter((f) => f.page === page);
    if (confidenceFilter === "unverified") {
      list = list.filter((f) => f.verification_status === "pending");
    } else if (confidenceFilter === "low_confidence") {
      list = list.filter((f) => f.confidence < 0.75);
    }
    return list;
  }, [fields, page, confidenceFilter]);

  if (audit.documents.length === 0) {
    return <EmptyState title="Nothing to extract yet" hint="Upload documents first, then run the audit to extract fields." />;
  }

  const isImage = /\.(jpe?g|png)$/i.test(selectedDoc?.original_filename ?? "") || (selectedDoc?.mime_type ?? "").startsWith("image/");

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
      {/* Left rail — documents + page filter */}
      <div className="space-y-4 xl:col-span-3">
        <div className="card p-3">
          <p className="px-1 pb-2 text-[10px] font-medium uppercase tracking-[0.16em] text-muted/80">Document Navigator</p>
          <div className="space-y-1.5">
            {audit.documents.map((doc) => (
              <button key={doc.id} onClick={() => setSelectedDocId(doc.id)}
                aria-pressed={selectedDocId === doc.id}
                className={`flex w-full items-center gap-3 rounded-md border px-3 py-2.5 text-left transition-colors duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent ${
                  selectedDocId === doc.id ? "border-accent/50 bg-accent/10" : "border-line bg-surface hover:border-white/20"
                }`}>
                <Icons.fileText width={18} height={18} className="shrink-0 text-accent" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block truncate text-[12px] font-medium text-ink/90">{doc.original_filename}</span>
                  <span className="mt-0.5 block text-[10px] text-muted">{docTypeLabel(doc.document_type)} · {doc.page_count}p</span>
                </span>
              </button>
            ))}
          </div>
        </div>

        {pageNumbers.length > 0 && (
          <div className="card p-3">
            <p className="px-1 pb-2 text-[10px] font-medium uppercase tracking-[0.16em] text-muted/80">Pages with Fields</p>
            <div className="flex flex-wrap gap-1.5">
              <button onClick={() => setPage("all")} aria-pressed={page === "all"}
                className={`h-7 rounded-full px-2.5 text-[11px] font-medium transition-colors ${page === "all" ? "bg-accent text-white" : "bg-interactive text-muted hover:text-ink"}`}>All</button>
              {pageNumbers.map((p) => (
                <button key={p} onClick={() => setPage(p)} aria-pressed={page === p}
                  className={`h-7 w-7 rounded-full text-[11px] font-medium tabular-nums transition-colors ${page === p ? "bg-accent text-white" : "bg-interactive text-muted hover:text-ink"}`}>{p}</button>
              ))}
            </div>
          </div>
        )}

        <p className="px-1 text-[10px] leading-4 text-muted">
          Extracted values are estimates — verify against the original before the audit is finalized. Evidence quotes are stored per field, with page anchors.
        </p>
      </div>

      {/* Center — document preview */}
      <div className="xl:col-span-5">
        <div className="card flex h-full min-h-[420px] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5">
            <p className="min-w-0 truncate text-[12px] font-medium text-ink/85" title={selectedDoc?.original_filename}>
              {selectedDoc?.original_filename}
            </p>
            <div className="flex shrink-0 items-center gap-1.5">
              <button className="icon-btn h-7 w-7" onClick={() => setZoom((z) => Math.max(50, z - 25))} aria-label="Zoom out">
                <svg viewBox="0 0 24 24" width={14} height={14} fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" aria-hidden="true"><path d="M5 12h14" /></svg>
              </button>
              <span className="w-11 text-center text-[11px] font-medium tabular-nums text-muted">{zoom}%</span>
              <button className="icon-btn h-7 w-7" onClick={() => setZoom((z) => Math.min(200, z + 25))} aria-label="Zoom in">
                <Icons.plus width={14} height={14} />
              </button>
              {selectedDoc && (
                <button className="icon-btn h-7 w-7" aria-label="Download original" title="Download original"
                  onClick={() => downloadFile(`/api/v1/documents/${selectedDoc.id}/download`, selectedDoc.original_filename)}>
                  <Icons.download width={14} height={14} />
                </button>
              )}
            </div>
          </div>
          <div className="min-h-0 flex-1 bg-[#0a0b0d]">
            {docUrl ? (
              isImage ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={docUrl} alt={`Preview of ${selectedDoc?.original_filename}`} className="h-full w-full object-contain" style={{ transform: `scale(${zoom / 100})`, transformOrigin: "top center" }} />
              ) : (
                <iframe
                  key={`${selectedDocId}-${zoom}-${page}`}
                  src={`${docUrl}#zoom=${zoom}${page !== "all" ? `&page=${page}` : ""}`}
                  title={`Preview of ${selectedDoc?.original_filename}`}
                  className="h-full min-h-[420px] w-full border-0"
                />
              )
            ) : docUrlFailed ? (
              <div className="flex h-full min-h-[420px] flex-col items-center justify-center gap-2 p-6 text-center">
                <Icons.info width={22} height={22} className="text-muted" aria-hidden="true" />
                <p className="text-[12px] text-muted">Inline preview unavailable. Use the download button to open the original.</p>
              </div>
            ) : (
              <div className="flex h-full min-h-[420px] items-center justify-center"><Spinner className="h-6 w-6" /></div>
            )}
          </div>
        </div>
      </div>

      {/* Right — extracted fields for the selected page */}
      <div className="xl:col-span-4">
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
            <div>
              <h2 className="text-[13px] font-semibold text-ink">Extracted Fields</h2>
              <p className="text-[11px] tabular-nums text-muted">{verified} of {fields.length} verified{page !== "all" ? ` · page ${page}: ${visibleFields.length}` : ""}</p>
            </div>
            {canEdit && fields.length > 0 && (
              <button className="btn-secondary h-8 text-[12px]" onClick={verifyAll}>
                <Icons.check width={14} height={14} aria-hidden="true" /> Verify all
              </button>
            )}
          </div>

          {/* Confidence Triage Strip */}
          {fields.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 border-b border-line bg-surface-elevated/40 px-4 py-2 text-[10px]">
              <span className="text-muted/80">Triage:</span>
              <button
                type="button"
                onClick={() => setConfidenceFilter("all")}
                className={`rounded px-2 py-0.5 font-medium transition-colors ${
                  confidenceFilter === "all" ? "bg-accent text-white" : "text-muted hover:text-ink"
                }`}
              >
                All ({fields.length})
              </button>
              <button
                type="button"
                onClick={() => setConfidenceFilter(confidenceFilter === "unverified" ? "all" : "unverified")}
                className={`rounded px-2 py-0.5 font-medium transition-colors ${
                  confidenceFilter === "unverified" ? "bg-warn text-surface" : "text-warn hover:underline"
                }`}
              >
                Unverified ({fields.filter((f) => f.verification_status === "pending").length})
              </button>
              <button
                type="button"
                onClick={() => setConfidenceFilter(confidenceFilter === "low_confidence" ? "all" : "low_confidence")}
                className={`rounded px-2 py-0.5 font-medium transition-colors ${
                  confidenceFilter === "low_confidence" ? "bg-danger text-white" : "text-[#f0a3a3] hover:underline"
                }`}
              >
                Low Conf &lt;75% ({fields.filter((f) => f.confidence < 0.75).length})
              </button>
            </div>
          )}
          {loading ? (
            <div className="flex justify-center py-14"><Spinner className="h-6 w-6" /></div>
          ) : fields.length === 0 ? (
            <EmptyState title="No fields extracted" hint="Run the audit or re-extract this document. Scanned images may need OCR (not enabled locally)." />
          ) : (
            <ul className="max-h-[560px] divide-y divide-white/5 overflow-y-auto">
              {visibleFields.map((f) => (
                <li key={f.id} className="px-4 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">{humanize(f.field)}</span>
                        <span className="rounded bg-interactive px-1.5 py-0.5 font-mono text-[9px] text-muted">p.{f.page}</span>
                        <span className={`chip h-5 px-2 text-[9px] uppercase tracking-wide ${
                          f.verification_status === "verified" ? "tone-ok" : f.verification_status === "corrected" ? "tone-info" : "tone-warn"
                        }`}>{f.verification_status}</span>
                      </p>
                      {editingId === f.id ? (
                        <div className="mt-1.5 flex items-center gap-1.5">
                          <input autoFocus value={editValue} onChange={(e) => setEditValue(e.target.value)}
                            onKeyDown={(e) => { if (e.key === "Enter") saveEdit(f); if (e.key === "Escape") setEditingId(null); }}
                            className="input h-8 min-w-[120px]" aria-label={`Edit ${f.field}`} />
                          <button className="icon-btn" onClick={() => saveEdit(f)} disabled={saving} aria-label="Save"><Icons.check width={14} height={14} /></button>
                          <button className="icon-btn" onClick={() => setEditingId(null)} aria-label="Cancel"><Icons.x width={14} height={14} /></button>
                        </div>
                      ) : (
                        <button className="group mt-1 block w-full text-left" title="Click to edit value"
                          onClick={() => { setEditingId(f.id); setEditValue(f.normalized_value || f.raw_value); }}>
                          <span className="break-words text-[13px] leading-5 text-ink/90 group-hover:underline">{f.normalized_value || f.raw_value || "—"}</span>
                        </button>
                      )}
                      {f.evidence_text && (
                        <p className="mt-1 line-clamp-2 border-l-2 border-accent/40 pl-2 text-[10px] italic leading-4 text-muted" title={f.evidence_text}>“{f.evidence_text}”</p>
                      )}
                      <div className="mt-1.5"><ConfidenceBar value={f.confidence} /></div>
                    </div>
                    <button className="icon-btn shrink-0" title={f.verification_status === "verified" ? "Mark as pending" : "Mark verified"}
                      aria-label={`Toggle verification for ${f.field}`} aria-pressed={f.verification_status === "verified"}
                      onClick={() => toggleVerify(f)}>
                      <Icons.check width={14} height={14} className={f.verification_status === "verified" ? "text-ok" : "text-muted"} />
                    </button>
                  </div>
                </li>
              ))}
              {visibleFields.length === 0 && (
                <li className="px-4 py-8 text-center text-[12px] text-muted">No extracted fields on page {page}.</li>
              )}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Findings tab — Discrepancy Intelligence                             */
/* ------------------------------------------------------------------ */

const SEVERITY_ORDER: FindingSeverity[] = ["critical", "high", "medium", "low", "informational"];
const SEVERITY_FILTERS: { value: string; label: string }[] = [
  { value: "", label: "All" },
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
  { value: "informational", label: "Informational" },
];

function FindingsTab({ auditId, findings, documents, canEdit, canApprove, onNavigateEvidence, onChanged }: {
  auditId: string;
  findings: Finding[];
  documents: AuditDocument[];
  canEdit: boolean;
  canApprove: boolean;
  onNavigateEvidence?: (documentId: string, page: number) => void;
  onChanged: () => Promise<void>;
}) {
  const [severity, setSeverity] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [docFilter, setDocFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [expanded, setExpanded] = useState<string | null>(findings[0]?.id ?? null);
  const [batchInvestigating, setBatchInvestigating] = useState(false);
  const [batchMessage, setBatchMessage] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  async function handleExportCsv() {
    setExporting(true);
    try {
      await downloadFile(`/api/v1/audits/${auditId}/findings/export?format=csv`, `audit-${auditId.slice(0, 8)}-findings.csv`);
    } finally {
      setExporting(false);
    }
  }

  async function handleBatchInvestigate() {
    setBatchInvestigating(true);
    setBatchMessage(null);
    try {
      const res = await api.post<BatchInvestigationResponse>(`/api/v1/audits/${auditId}/investigate-discrepancies`, { force: false });
      setBatchMessage(`Pydantic AI investigated ${res.investigated_count} finding(s) (${res.total_tokens_consumed} tokens, ${res.total_latency_ms}ms).`);
      await onChanged();
    } catch (e) {
      setBatchMessage(e instanceof Error ? e.message : "Batch investigation failed.");
    } finally {
      setBatchInvestigating(false);
    }
  }

  const filtered = useMemo(() => {
    return findings
      .filter((f) => {
        if (severity && f.severity !== severity) return false;
        if (categoryFilter && f.category !== categoryFilter) return false;
        if (docFilter) {
          if (docFilter === "unassigned") {
            if ((f.related_documents || []).length > 0) return false;
          } else {
            const hasDoc = (f.related_documents || []).some(
              (rd) => rd.document_id === docFilter || rd.filename === docFilter
            );
            if (!hasDoc) return false;
          }
        }
        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase();
          const match =
            f.title.toLowerCase().includes(q) ||
            f.description.toLowerCase().includes(q) ||
            f.rule_reference.toLowerCase().includes(q) ||
            f.category.toLowerCase().includes(q) ||
            f.expected_value.toLowerCase().includes(q) ||
            f.actual_value.toLowerCase().includes(q);
          if (!match) return false;
        }
        return true;
      })
      .sort((a, b) => SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity));
  }, [findings, severity, categoryFilter, docFilter, searchQuery]);

  const severityData = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const f of findings) counts[f.severity] = (counts[f.severity] ?? 0) + 1;
    return SEVERITY_ORDER.filter((s) => counts[s]).map((s) => ({ name: humanize(s), value: counts[s], severity: s }));
  }, [findings]);

  const categoryData = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const f of findings) counts[f.category] = (counts[f.category] ?? 0) + 1;
    return Object.entries(counts)
      .map(([category, count]) => ({ category: humanize(category), rawCategory: category, count }))
      .sort((a, b) => a.count - b.count);
  }, [findings]);

  const documentData = useMemo(() => {
    const names = new Map<string, string>(documents.map((d) => [d.id, d.original_filename]));
    const counts = new Map<string, number>();
    let unassigned = 0;
    for (const f of findings) {
      const docs = f.related_documents ?? [];
      if (docs.length === 0) { unassigned += 1; continue; }
      for (const rd of docs) counts.set(rd.document_id, (counts.get(rd.document_id) ?? 0) + 1);
    }
    const rows = [...counts.entries()].map(([id, count]) => ({
      docId: id,
      doc: names.get(id) ?? "Unknown document",
      short: (names.get(id) ?? "Unknown").length > 26 ? (names.get(id) ?? "Unknown").slice(0, 25) + "…" : (names.get(id) ?? "Unknown"),
      count,
    })).sort((a, b) => a.count - b.count);
    if (unassigned > 0) rows.unshift({ docId: "unassigned", doc: "Unassigned", short: "Unassigned", count: unassigned });
    return rows;
  }, [findings, documents]);

  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const f of findings) counts[f.status] = (counts[f.status] ?? 0) + 1;
    return counts;
  }, [findings]);

  const openCount = useMemo(
    () => findings.filter((f) => ["open", "under_review", "confirmed"].includes(f.status)).length,
    [findings]
  );
  const reviewedPct = findings.length ? Math.round(((findings.length - openCount) / findings.length) * 100) : 0;

  if (findings.length === 0) {
    return <EmptyState title="No findings yet" hint="Run the audit to generate evidence-backed discrepancy findings." />;
  }

  const donutTotal = severityData.reduce((s, d) => s + d.value, 0);

  return (
    <div className="space-y-4">
      {/* Intelligence strip */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <ChartCard
          title="Severity"
          subtitle={severity ? `Filtered: ${humanize(severity)}` : "Click slice to filter"}
          className="p-4"
        >
          <div className="flex items-center gap-4">
            <div className="relative h-28 w-28 shrink-0" role="img" aria-label={`Donut chart of findings by severity, ${donutTotal} total`}>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={severityData} dataKey="value" nameKey="name" innerRadius={36} outerRadius={52} paddingAngle={2} strokeWidth={2} stroke="#0f1011">
                    {severityData.map((entry) => (
                      <Cell
                        key={entry.severity}
                        fill={SEVERITY_COLORS[entry.severity] ?? "#9297a1"}
                        stroke={severity === entry.severity ? "#ffffff" : "#0f1011"}
                        strokeWidth={severity === entry.severity ? 2.5 : 1}
                        className="cursor-pointer"
                        onClick={() => setSeverity(severity === entry.severity ? "" : entry.severity)}
                      />
                    ))}
                  </Pie>
                  <Tooltip content={<ChartTooltip unit=" findings" />} />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-[17px] font-semibold leading-none tabular-nums text-ink">{donutTotal}</span>
              </div>
            </div>
            <ul className="flex-1 space-y-1">
              {severityData.map((d) => (
                <li key={d.severity}>
                  <button
                    type="button"
                    onClick={() => setSeverity(severity === d.severity ? "" : d.severity)}
                    className={`flex w-full items-center gap-2 rounded px-1.5 py-0.5 text-[11px] transition-colors ${
                      severity === d.severity ? "bg-white/10 font-medium text-ink" : "text-muted hover:text-ink"
                    }`}
                  >
                    <span className="h-2 w-2 rounded-[2px]" style={{ background: SEVERITY_COLORS[d.severity] }} aria-hidden="true" />
                    <span className="text-muted">{d.name}</span>
                    <span className="ml-auto tabular-nums text-ink/85">{d.value}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </ChartCard>

        <ChartCard
          title="By Category"
          subtitle={categoryFilter ? `Filtered: ${humanize(categoryFilter)}` : "Click bar to filter"}
          className="p-4"
        >
          {categoryData.length === 0 ? <p className="py-6 text-center text-[11px] text-muted">No categories.</p> : (
            <div className="h-32 w-full" role="img" aria-label="Horizontal bar chart of findings by category">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={categoryData}
                  layout="vertical"
                  margin={{ top: 0, right: 4, left: 4, bottom: 0 }}
                  onClick={(e) => {
                    const raw = e?.activePayload?.[0]?.payload?.rawCategory;
                    if (raw) setCategoryFilter(categoryFilter === raw ? "" : raw);
                  }}
                >
                  <CartesianGrid stroke={CHART_GRID} horizontal={false} />
                  <XAxis type="number" allowDecimals={false} hide />
                  <YAxis type="category" dataKey="category" width={96} tick={{ fill: "#c7c9cf", fontSize: 10 }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<ChartTooltip unit=" findings" />} />
                  <Bar dataKey="count" name="Findings" radius={[0, 3, 3, 0]} maxBarSize={12}>
                    {categoryData.map((entry) => (
                      <Cell
                        key={entry.rawCategory}
                        fill={categoryFilter === entry.rawCategory ? "#7f8ae8" : "#5e6ad2"}
                        opacity={!categoryFilter || categoryFilter === entry.rawCategory ? 1 : 0.35}
                        className="cursor-pointer"
                        onClick={() => setCategoryFilter(categoryFilter === entry.rawCategory ? "" : entry.rawCategory)}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        <ChartCard
          title="By Document"
          subtitle={docFilter ? `Filtered: ${documentData.find((d) => d.docId === docFilter)?.short || docFilter}` : "Click bar to filter"}
          className="p-4"
        >
          {documentData.length === 0 ? <p className="py-6 text-center text-[11px] text-muted">No document linkage.</p> : (
            <div className="h-32 w-full" role="img" aria-label="Horizontal bar chart of findings per document">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={documentData}
                  layout="vertical"
                  margin={{ top: 0, right: 4, left: 4, bottom: 0 }}
                  onClick={(e) => {
                    const id = e?.activePayload?.[0]?.payload?.docId;
                    if (id) setDocFilter(docFilter === id ? "" : id);
                  }}
                >
                  <CartesianGrid stroke={CHART_GRID} horizontal={false} />
                  <XAxis type="number" allowDecimals={false} hide />
                  <YAxis type="category" dataKey="short" width={104} tick={{ fill: "#c7c9cf", fontSize: 9.5 }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }} content={<ChartTooltip unit=" findings" />} />
                  <Bar dataKey="count" name="Findings" radius={[0, 3, 3, 0]} maxBarSize={12}>
                    {documentData.map((entry) => (
                      <Cell
                        key={entry.docId}
                        fill={docFilter === entry.docId ? "#93c5fd" : "#70a5eb"}
                        opacity={!docFilter || docFilter === entry.docId ? 1 : 0.35}
                        className="cursor-pointer"
                        onClick={() => setDocFilter(docFilter === entry.docId ? "" : entry.docId)}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        <ChartCard title="Review Progress" subtitle={`${findings.length - openCount} of ${findings.length} findings dispositioned`} className="p-4">
          <div className="flex h-full flex-col justify-center">
            <p className="text-[28px] font-semibold leading-none tabular-nums text-ink">{reviewedPct}<span className="text-[18px] text-muted">%</span></p>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-interactive" role="progressbar" aria-valuenow={reviewedPct} aria-valuemin={0} aria-valuemax={100} aria-label="Findings review progress">
              <div className="h-full rounded-full bg-ok transition-all duration-300" style={{ width: `${reviewedPct}%` }} />
            </div>
            <ul className="mt-2.5 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-muted">
              {Object.entries(statusCounts).sort((a, b) => b[1] - a[1]).map(([s, n]) => (
                <li key={s} className="flex items-center gap-1"><span className="tabular-nums text-ink/80">{n}</span>{humanize(s)}</li>
              ))}
            </ul>
          </div>
        </ChartCard>
      </div>

      {/* Filter bar */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="label mr-1">Severity</span>
        {SEVERITY_FILTERS.map((f) => (
          <button key={f.value} onClick={() => setSeverity(f.value)} aria-pressed={severity === f.value}
            className={`h-7 rounded-full px-3 text-[12px] font-medium transition-colors duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent motion-reduce:transition-none ${
              severity === f.value ? "bg-accent text-white" : "bg-surface-elevated text-muted ring-1 ring-inset ring-line hover:text-ink"
            }`}>
            {f.label}
            <span className="ml-1.5 tabular-nums text-[10px] opacity-75">
              {f.value ? findings.filter((x) => x.severity === f.value).length : findings.length}
            </span>
          </button>
        ))}

        <div className="relative ml-1">
          <input
            type="text"
            placeholder="Search findings…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="input h-7 w-40 pl-7 text-[11px]"
            aria-label="Search findings"
          />
          <span className="pointer-events-none absolute left-2 top-2 text-muted">
            <Icons.search width={11} height={11} aria-hidden="true" />
          </span>
        </div>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={exporting}
            className="inline-flex h-7 items-center gap-1.5 rounded-full bg-interactive px-3 text-[11px] font-medium text-ink ring-1 ring-inset ring-line transition-colors hover:bg-white/[0.06] disabled:opacity-50"
            title="Export discrepancy findings as CSV"
          >
            {exporting ? <Spinner className="h-3 w-3" /> : <Icons.download width={12} height={12} />}
            <span>Export CSV</span>
          </button>

          {canEdit && (
            <button
              onClick={handleBatchInvestigate}
              disabled={batchInvestigating}
              className="inline-flex h-7 items-center gap-1.5 rounded-full bg-[#1c1e22] px-3 text-[11px] font-medium text-[#f7f8f8] ring-1 ring-inset ring-white/[0.09] transition-colors hover:bg-white/[0.06] disabled:opacity-50"
            >
              {batchInvestigating ? (
                <>
                  <Spinner className="h-3 w-3" />
                  <span>Investigating All…</span>
                </>
              ) : (
                <>
                  <Icons.sparkles width={12} height={12} className="text-[#5e6ad2]" />
                  <span>Investigate All (Pydantic AI)</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {/* Active filters strip */}
      {(severity || categoryFilter || docFilter || searchQuery) && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface-elevated/60 px-3 py-1.5 text-[11px]">
          <span className="text-muted">Active filters:</span>
          {severity && (
            <span className="inline-flex items-center gap-1 rounded bg-interactive px-2 py-0.5 font-medium text-ink ring-1 ring-inset ring-line">
              Severity: {humanize(severity)}
              <button type="button" onClick={() => setSeverity("")} className="ml-0.5 hover:text-danger" aria-label="Clear severity filter">
                <Icons.x width={10} height={10} />
              </button>
            </span>
          )}
          {categoryFilter && (
            <span className="inline-flex items-center gap-1 rounded bg-interactive px-2 py-0.5 font-medium text-ink ring-1 ring-inset ring-line">
              Category: {humanize(categoryFilter)}
              <button type="button" onClick={() => setCategoryFilter("")} className="ml-0.5 hover:text-danger" aria-label="Clear category filter">
                <Icons.x width={10} height={10} />
              </button>
            </span>
          )}
          {docFilter && (
            <span className="inline-flex items-center gap-1 rounded bg-interactive px-2 py-0.5 font-medium text-ink ring-1 ring-inset ring-line">
              Doc: {documentData.find((d) => d.docId === docFilter)?.short || docFilter}
              <button type="button" onClick={() => setDocFilter("")} className="ml-0.5 hover:text-danger" aria-label="Clear document filter">
                <Icons.x width={10} height={10} />
              </button>
            </span>
          )}
          {searchQuery && (
            <span className="inline-flex items-center gap-1 rounded bg-interactive px-2 py-0.5 font-medium text-ink ring-1 ring-inset ring-line">
              Search: "{searchQuery}"
              <button type="button" onClick={() => setSearchQuery("")} className="ml-0.5 hover:text-danger" aria-label="Clear search">
                <Icons.x width={10} height={10} />
              </button>
            </span>
          )}
          <button
            type="button"
            onClick={() => {
              setSeverity("");
              setCategoryFilter("");
              setDocFilter("");
              setSearchQuery("");
            }}
            className="ml-1 text-[10px] text-muted underline hover:text-ink"
          >
            Reset all
          </button>
          <span className="ml-auto text-[10px] tabular-nums text-muted">
            Showing {filtered.length} of {findings.length} findings
          </span>
        </div>
      )}

      {batchMessage && (
        <div className="rounded-md border border-[#5e6ad2]/30 bg-[#5e6ad2]/10 px-3 py-2 text-[11px] text-[#c9cdf5]">
          {batchMessage}
        </div>
      )}

      {filtered.length === 0 ? (
        <div className="rounded-md border border-line bg-surface p-8 text-center text-muted">
          <p className="text-[13px] font-medium text-ink">No findings match the current filters</p>
          <p className="mt-1 text-[11px]">Try resetting your severity, category, or document filters.</p>
          <button
            type="button"
            onClick={() => {
              setSeverity("");
              setCategoryFilter("");
              setDocFilter("");
              setSearchQuery("");
            }}
            className="btn-secondary mt-3 h-8 text-[11px]"
          >
            Clear all filters
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((finding) => (
            <FindingCard
              key={finding.id}
              finding={finding}
              expanded={expanded === finding.id}
              onToggle={() => setExpanded(expanded === finding.id ? null : finding.id)}
              canEdit={canEdit}
              canApprove={canApprove}
              onNavigateEvidence={onNavigateEvidence}
              onChanged={onChanged}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Finding card                                                       */
/* ------------------------------------------------------------------ */

function FindingCard({ finding, expanded, onToggle, canEdit, canApprove, onNavigateEvidence, onChanged }: {
  finding: Finding;
  expanded: boolean;
  onToggle: () => void;
  canEdit: boolean;
  canApprove: boolean;
  onNavigateEvidence?: (documentId: string, page: number) => void;
  onChanged: () => Promise<void>;
}) {
  const [detail, setDetail] = useState<FindingDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [busy, setBusy] = useState(false);
  const [comment, setComment] = useState("");
  const [correctionOpen, setCorrectionOpen] = useState(false);
  const [proposedValue, setProposedValue] = useState("");
  const [explanation, setExplanation] = useState("");
  const [correctionType, setCorrectionType] = useState("clarification_request");
  const [investigation, setInvestigation] = useState<FindingInvestigation | null>(null);
  const [investigating, setInvestigating] = useState(false);
  const [investigateError, setInvestigateError] = useState<string | null>(null);
  const [verification, setVerification] = useState<IndependentVerificationResult | null>(null);
  const [verifyingIndependently, setVerifyingIndependently] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoadingDetail(true);
    try {
      const data = await api.get<FindingDetail>(`/api/v1/findings/${finding.id}`);
      setDetail(data);
    } finally {
      setLoadingDetail(false);
    }
  }, [finding.id]);

  const loadInvestigation = useCallback(async () => {
    try {
      const inv = await api.get<FindingInvestigation>(`/api/v1/findings/${finding.id}/investigation`);
      setInvestigation(inv);
    } catch {
      setInvestigation(null);
    }
  }, [finding.id]);

  useEffect(() => {
    if (expanded && !detail) loadDetail().catch(() => undefined);
    if (expanded) loadInvestigation().catch(() => undefined);
  }, [expanded, detail, loadDetail, loadInvestigation]);

  async function triggerInvestigation(force = false) {
    setInvestigating(true);
    setInvestigateError(null);
    try {
      const res = await api.post<FindingInvestigation>(`/api/v1/findings/${finding.id}/investigate`, { force });
      setInvestigation(res);
      if (res.status === "failed" || res.status === "unavailable") {
        setInvestigateError(res.error_message || (res.status === "unavailable" ? "AI provider unavailable (offline)." : "Investigation failed."));
      }
    } catch (e) {
      setInvestigateError(e instanceof Error ? e.message : "Investigation failed.");
    } finally {
      setInvestigating(false);
    }
  }

  async function triggerIndependentVerification() {
    setVerifyingIndependently(true);
    setVerifyError(null);
    try {
      const res = await api.post<IndependentVerificationResult>(
        `/api/v1/findings/${finding.id}/verify-independent?use_critic_llm=false`,
        {}
      );
      setVerification(res);
    } catch (e) {
      setVerifyError(e instanceof Error ? e.message : "Independent verification failed.");
    } finally {
      setVerifyingIndependently(false);
    }
  }

  async function setStatus(status: string) {
    setBusy(true);
    try {
      await api.patch(`/api/v1/findings/${finding.id}/status`, { status });
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  async function submitComment() {
    if (!comment.trim()) return;
    setBusy(true);
    try {
      await api.post(`/api/v1/findings/${finding.id}/comments`, { body: comment.trim() });
      setComment("");
      await loadDetail();
    } finally {
      setBusy(false);
    }
  }

  async function submitCorrection() {
    if (!proposedValue.trim()) return;
    setBusy(true);
    try {
      await api.post(`/api/v1/findings/${finding.id}/corrections`, {
        document_type: "",
        target_field: finding.related_fields?.[0] ?? "",
        correction_type: correctionType,
        proposed_value: proposedValue.trim(),
        explanation: explanation.trim(),
      });
      setProposedValue("");
      setExplanation("");
      setCorrectionOpen(false);
      await loadDetail();
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  async function decideCorrection(correctionId: string, action: "approve" | "reject") {
    setBusy(true);
    try {
      await api.post(`/api/v1/corrections/${correctionId}/approve`, { action });
      await loadDetail();
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  const statusActions: { label: string; value: string }[] =
    finding.status === "open" ? [{ label: "Start review", value: "under_review" }, { label: "Confirm", value: "confirmed" }, { label: "False positive", value: "false_positive" }]
    : finding.status === "under_review" ? [{ label: "Confirm", value: "confirmed" }, { label: "False positive", value: "false_positive" }, { label: "Resolve", value: "resolved" }]
    : finding.status === "confirmed" ? [{ label: "Resolve", value: "resolved" }, { label: "Waive", value: "waived" }]
    : [];

  const severityIcon = finding.severity === "critical" || finding.severity === "high" ? "text-danger" : finding.severity === "medium" ? "text-warn" : "text-info";

  return (
    <article className="card overflow-hidden">
      {/* Card header (always visible) */}
      <button onClick={onToggle} aria-expanded={expanded} className="flex w-full items-start gap-3 px-5 py-4 text-left transition-colors hover:bg-white/[0.03] focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent motion-reduce:transition-none">
        <div className="mt-0.5"><Icons.alert width={18} height={18} className={severityIcon} aria-hidden="true" /></div>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={finding.severity} />
            <FindingStatusBadge status={finding.status} />
            <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-muted">{humanize(finding.category)}</span>
          </span>
          <span className="mt-1.5 block text-[14px] font-semibold leading-snug text-ink">{finding.title}</span>
          <span className="mt-1 block truncate font-mono text-[10px] text-muted" title={finding.rule_reference}>{finding.rule_reference}</span>
        </span>
        <Icons.chevronDown width={18} height={18} className={`mt-1 shrink-0 text-muted transition-transform duration-150 motion-reduce:transition-none ${expanded ? "rotate-180" : ""}`} aria-hidden="true" />
      </button>

      {/* Expanded body */}
      {expanded && (
        <div className="border-t border-line bg-white/[0.02] px-5 py-4">
          <p className="text-[12px] leading-6 text-ink/80">{finding.description}</p>

          {/* Expected vs actual */}
          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="rounded-md border border-line bg-surface-elevated p-3">
              <p className="label">Expected</p>
              <p className="mt-1 break-words font-mono text-[12px] text-ink/90">{finding.expected_value || "—"}</p>
            </div>
            <div className="rounded-md border border-danger/25 bg-danger/5 p-3">
              <p className="label">Actual</p>
              <p className="mt-1 break-words font-mono text-[12px] text-[#f0a3a3]">{finding.actual_value || "—"}</p>
            </div>
          </div>
          {finding.difference && <p className="mt-2 text-[11px] font-medium tabular-nums text-muted">Δ {finding.difference}</p>}

          {/* Evidence */}
          {finding.evidence.length > 0 && (
            <div className="mt-3">
              <p className="label">Evidence</p>
              <ul className="mt-1.5 space-y-1.5">
                {finding.evidence.map((ev, i) => (
                  <li key={i} className="rounded-md border border-accent/25 bg-accent/5 px-3 py-2 text-[11px] leading-5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[#c9cdf5]">
                        {ev.filename} <span className="font-normal text-muted">· p.{ev.page}</span>
                      </span>
                      {onNavigateEvidence && ev.document_id && (
                        <button
                          type="button"
                          onClick={() => onNavigateEvidence(ev.document_id, ev.page || 1)}
                          className="inline-flex items-center gap-1 rounded bg-interactive px-2 py-0.5 text-[10px] font-medium text-accent hover:bg-white/[0.08] hover:text-ink transition-colors"
                          title={`Open ${ev.filename} at page ${ev.page} in extraction viewer`}
                        >
                          <span>View in Doc</span>
                          <Icons.chevronRight width={11} height={11} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                    <q className="mt-0.5 block text-ink/70">{ev.evidence_text}</q>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Suggested action */}
          <div className="mt-3 flex items-start gap-2 rounded-md border border-warn/30 bg-warn/5 px-3 py-2.5 text-[12px] leading-5 text-[#e3c878]">
            <Icons.info width={15} height={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span><strong>Suggested action — </strong>{finding.suggested_action}</span>
          </div>

          {/* Pydantic AI Discrepancy Investigation Card */}
          <div className="mt-3.5 rounded-lg border border-line bg-surface p-4 text-ink">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded bg-accent/20 text-accent">
                  <Icons.sparkles width={13} height={13} aria-hidden="true" />
                </span>
                <h4 className="text-[13px] font-semibold tracking-[-0.011em] text-ink">AI Discrepancy Investigation</h4>
                <span className="rounded bg-surface-elevated px-2 py-0.5 text-[10px] font-mono text-muted ring-1 ring-inset ring-line">
                  Pydantic AI
                </span>
              </div>

              <div className="flex items-center gap-2">
                {investigation && (
                  <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium ${
                    investigation.status === "completed" ? "bg-ok/15 text-ok"
                    : investigation.status === "inconclusive" ? "bg-warn/15 text-warn"
                    : "bg-danger/15 text-danger"
                  }`}>
                    {investigation.status === "completed" ? "Grounded Analysis"
                     : investigation.status === "inconclusive" ? "Inconclusive Evidence"
                     : "Investigation Failed"}
                  </span>
                )}
                {canEdit && (
                  <button
                    onClick={() => triggerInvestigation(!!investigation)}
                    disabled={investigating}
                    className="inline-flex h-7 items-center gap-1.5 rounded-md bg-interactive px-2.5 text-[11px] font-medium text-ink ring-1 ring-inset ring-line transition-colors hover:bg-white/[0.06] disabled:opacity-50"
                  >
                    {investigating ? (
                      <>
                        <Spinner className="h-3 w-3" />
                        <span>Investigating…</span>
                      </>
                    ) : (
                      <>
                        <Icons.refresh width={11} height={11} className={investigation ? "" : "text-accent"} />
                        <span>{investigation ? "Re-investigate" : "Investigate with Pydantic AI"}</span>
                      </>
                    )}
                  </button>
                )}
              </div>
            </div>

            {investigateError && (
              <div className="mt-3 rounded-md border border-danger/30 bg-danger/10 p-2.5 text-[11px] text-[#f0a3a3]">
                {investigateError}
              </div>
            )}

            {investigation && investigation.status !== "failed" && investigation.status !== "unavailable" ? (
              <div className="mt-3 space-y-3">
                {/* Diagnostic Certainty Bar */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface-elevated px-3 py-2 text-[11px]">
                  <div className="flex items-center gap-2">
                    <span className="text-muted">AI Diagnostic Certainty:</span>
                    <span className="font-mono font-semibold tabular-nums text-ink">
                      {typeof investigation.confidence_score === "number"
                        ? `${Math.round(investigation.confidence_score * 100)}%`
                        : "N/A"}
                    </span>
                    <span className="text-[10px] text-muted">
                      ({investigation.status === "completed_with_warnings" ? "Completed with Warnings" : investigation.is_conclusive ? "Conclusive" : "Inconclusive"})
                    </span>
                  </div>
                  <span className="text-[10px] text-muted italic">
                    Diagnostic assessment only · Deterministic verification remains compliance authority
                  </span>
                </div>

                {/* Explanation */}
                <div>
                  <p className="text-[11px] font-medium uppercase tracking-[0.06em] text-muted">Root Cause Analysis</p>
                  <p className="mt-1 text-[12px] leading-relaxed text-ink">
                    {investigation.explanation}
                  </p>
                </div>

                {/* Relevant Regulatory Reference */}
                {investigation.structured_result?.relevant_reference && (
                  <div className="rounded-md border border-line bg-surface-elevated p-3 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-info">
                        {investigation.structured_result.relevant_reference.regulation} {investigation.structured_result.relevant_reference.article}
                        {investigation.structured_result.relevant_reference.title ? ` — ${investigation.structured_result.relevant_reference.title}` : ""}
                      </span>
                      {investigation.structured_result.relevant_reference.chunk_id && (
                        <span className="font-mono text-[9px] text-muted">
                          Chunk: {investigation.structured_result.relevant_reference.chunk_id}
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 italic text-muted leading-relaxed">
                      "{investigation.structured_result.relevant_reference.citation_text}"
                    </p>
                  </div>
                )}

                {/* Grounded Evidence Items */}
                {investigation.structured_result?.evidence && investigation.structured_result.evidence.length > 0 && (
                  <div>
                    <p className="text-[11px] font-medium uppercase tracking-[0.06em] text-muted">Verified Document Evidence</p>
                    <div className="mt-1.5 grid grid-cols-1 gap-2 md:grid-cols-2">
                      {investigation.structured_result.evidence.map((ev, idx) => (
                        <div key={idx} className="rounded-md border border-line bg-surface-elevated p-2.5 text-[11px]">
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-ink">{ev.filename}</span>
                            <span className="text-[10px] font-mono text-muted">p.{ev.page}</span>
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-muted">Field: {ev.field}</div>
                          <div className="mt-0.5 font-mono text-[11px] text-info">{ev.value}</div>
                          <p className="mt-1 text-[10px] text-muted line-clamp-2 italic">"{ev.evidence_text}"</p>
                          {onNavigateEvidence && ev.document_id && (
                            <div className="mt-2 pt-1.5 border-t border-line/40 flex justify-end">
                              <button
                                type="button"
                                onClick={() => onNavigateEvidence(ev.document_id, ev.page || 1)}
                                className="inline-flex items-center gap-1 text-[10px] font-medium text-accent hover:underline"
                              >
                                <span>Jump to page {ev.page}</span>
                                <Icons.chevronRight width={10} height={10} aria-hidden="true" />
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Suggested Action */}
                <div className="rounded-md border border-accent/20 bg-accent/5 p-3 text-[11px] leading-relaxed text-[#c9cdf5]">
                  <strong>Recommended Investigation Action:</strong> {investigation.suggested_review_action}
                </div>

                {/* Uncertainty Notes if inconclusive */}
                {investigation.uncertainty_notes && (
                  <div className="rounded-md border border-warn/30 bg-warn/10 p-2.5 text-[11px] text-[#e3c878]">
                    <strong>Uncertainty / Missing Evidence:</strong> {investigation.uncertainty_notes}
                  </div>
                )}

                {/* Telemetry metadata */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/50 pt-2 text-[10px] font-mono tabular-nums text-muted">
                  <span>Model: {investigation.provider}/{investigation.model_name}</span>
                  <span>Tokens: {investigation.prompt_tokens} in / {investigation.completion_tokens} out ({investigation.total_tokens} total)</span>
                  <span>Latency: {investigation.latency_ms}ms</span>
                </div>
              </div>
            ) : !investigation ? (
              <div className="mt-2 text-[11px] text-muted">
                <p>No Pydantic AI investigation generated yet. Click above to run grounded discrepancy analysis.</p>
              </div>
            ) : null}

            {/* Layer 3-5 Independent Verification Pipeline */}
            <div className="mt-4 border-t border-line pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-semibold text-ink">Independent Verification Pipeline</span>
                  {verification && (
                    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      verification.final_investigation_status === "VERIFIED"
                        ? "bg-ok/15 text-ok"
                        : verification.final_investigation_status === "CONFLICTING_EVIDENCE" || verification.final_investigation_status === "REGULATORY_REFERENCE_UNVERIFIED"
                        ? "bg-danger/15 text-danger"
                        : "bg-warn/15 text-warn"
                    }`}>
                      {verification.final_investigation_status}
                    </span>
                  )}
                  {verification?.human_review_required && (
                    <span className="rounded bg-warn/15 px-2 py-0.5 text-[10px] font-medium text-warn">
                      Human Review Required
                    </span>
                  )}
                </div>
                {canEdit && (
                  <button
                    onClick={triggerIndependentVerification}
                    disabled={verifyingIndependently}
                    className="inline-flex h-7 items-center gap-1.5 rounded-md bg-interactive px-2.5 text-[11px] font-medium text-ink ring-1 ring-inset ring-line transition-colors hover:bg-white/[0.06] disabled:opacity-50"
                  >
                    {verifyingIndependently ? "Verifying…" : verification ? "Re-verify Layers" : "Run Independent Verification"}
                  </button>
                )}
              </div>
              {verifyError && (
                <div className="mt-2 rounded-md border border-danger/30 bg-danger/10 p-2 text-[11px] text-[#f0a3a3]">
                  {verifyError}
                </div>
              )}
              {verification && (
                <div className="mt-2.5 space-y-2 text-[11px]">
                  <p className="text-ink/80">{verification.summary}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {verification.verifier_results.map((vr, idx) => (
                      <span key={idx} className="rounded bg-surface-elevated px-2 py-0.5 font-mono text-[10px] text-muted ring-1 ring-inset ring-line">
                        {vr.verifier_role}: {vr.status} ({vr.latency_ms}ms)
                      </span>
                    ))}
                  </div>
                  {verification.unresolved_questions.length > 0 && (
                    <ul className="list-disc pl-4 text-[#e3c878]">
                      {verification.unresolved_questions.map((q, idx) => (
                        <li key={idx}>{q}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </div>


          {/* Reviewer notes */}
          {finding.reviewer_notes && (
            <p className="mt-2 rounded-md bg-interactive px-3 py-2 text-[11px] leading-5 text-ink/75"><strong>Reviewer notes:</strong> {finding.reviewer_notes}</p>
          )}

          {/* Actions */}
          {canEdit && (
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
              {statusActions.map((a) => (
                <button key={a.value} disabled={busy} onClick={() => setStatus(a.value)} className="btn-secondary h-8 text-[12px]">{a.label}</button>
              ))}
              {finding.status !== "closed" && <button disabled={busy} onClick={() => setStatus("closed")} className="btn-ghost h-8 text-[12px]">Close</button>}
              {canApprove && (
                <button onClick={() => setCorrectionOpen((v) => !v)} className="btn-primary h-8 text-[12px]" aria-expanded={correctionOpen}>
                  <Icons.fileText width={13} height={13} aria-hidden="true" /> Correction draft
                </button>
              )}
            </div>
          )}

          {/* Correction draft form */}
          {correctionOpen && (
            <div className="mt-3 rounded-md border border-accent/30 bg-surface-elevated p-4">
              <p className="text-[12px] font-semibold text-ink">New correction draft <span className="font-normal text-muted">(never alters the original document)</span></p>
              <div className="mt-2 grid grid-cols-1 gap-3">
                <select value={correctionType} onChange={(e) => setCorrectionType(e.target.value)} className="input h-9" aria-label="Correction type">
                  {[
                    ["clarification_request", "Clarification request to issuer"],
                    ["document_reissuance", "Document re-issuance recommendation"],
                    ["text", "Text correction suggestion"],
                    ["numeric", "Numeric correction suggestion"],
                    ["date", "Date correction suggestion"],
                    ["missing_information", "Missing information request"],
                    ["manual_review", "Manual review recommendation"],
                  ].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <input value={proposedValue} onChange={(e) => setProposedValue(e.target.value)} className="input h-9" placeholder="Proposed value / wording…" aria-label="Proposed value" />
                <textarea value={explanation} onChange={(e) => setExplanation(e.target.value)} className="input min-h-[52px] resize-y py-2" placeholder="Why this correction is needed…" aria-label="Explanation" />
                <div className="flex gap-2">
                  <button className="btn-primary h-8 text-[12px]" disabled={busy || !proposedValue.trim()} onClick={submitCorrection}>Create draft</button>
                  <button className="btn-ghost h-8 text-[12px]" onClick={() => setCorrectionOpen(false)}>Cancel</button>
                </div>
              </div>
            </div>
          )}

          {/* Comments + corrections */}
          {loadingDetail ? (
            <div className="flex justify-center py-4"><Spinner className="h-5 w-5" /></div>
          ) : detail && (
            <div className="mt-3 space-y-3">
              {detail.corrections.length > 0 && (
                <div>
                  <p className="label">Correction Drafts</p>
                  <ul className="mt-1.5 space-y-1.5">
                    {detail.corrections.map((c) => (
                      <li key={c.id} className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface-elevated px-3 py-2 text-[11px]">
                        <span className={`chip ${c.status === "approved" || c.status === "applied" ? "tone-ok" : c.status === "rejected" ? "tone-danger" : "tone-warn"}`}>{c.status}</span>
                        <span className="min-w-0 flex-1 break-words text-ink/80">{c.proposed_value}</span>
                        {c.status === "draft" && canApprove && (
                          <span className="flex gap-1.5">
                            <button className="btn-secondary h-7 px-2 text-[11px]" disabled={busy} onClick={() => decideCorrection(c.id, "approve")}>Approve</button>
                            <button className="btn-ghost h-7 px-2 text-[11px]" disabled={busy} onClick={() => decideCorrection(c.id, "reject")}>Reject</button>
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div>
                <p className="label">Comments{detail.comments.length > 0 ? ` (${detail.comments.length})` : ""}</p>
                {detail.comments.map((c) => (
                  <div key={c.id} className="mt-1.5 rounded-md bg-surface-elevated px-3 py-2 text-[11px] leading-5 ring-1 ring-inset ring-line">
                    <span className="font-semibold text-ink/80">{c.author_name}</span>
                    <span className="text-muted"> · {fmtDate(c.created_at)}</span>
                    <p className="mt-0.5 text-ink/70">{c.body}</p>
                  </div>
                ))}
                {canEdit && (
                  <div className="mt-2 flex gap-2">
                    <input value={comment} onChange={(e) => setComment(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") submitComment(); }}
                      className="input h-8 flex-1 text-[12px]" placeholder="Add a review note…" aria-label="Add comment" />
                    <button className="btn-secondary h-8 text-[12px]" disabled={busy || !comment.trim()} onClick={submitComment}>Post</button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </article>
  );
}


/* ------------------------------------------------------------------ */
/* Report tab — audit analytics summary + report generation            */
/* ------------------------------------------------------------------ */

function ReportTab({ auditId, auditStatus, canEdit, audit, comparisonCounts, fieldStats }: {
  auditId: string;
  auditStatus: string;
  canEdit: boolean;
  audit: AuditDetail;
  comparisonCounts: Record<string, number> | null;
  fieldStats: FieldStats | null;
}) {
  const [reports, setReports] = useState<GeneratedReport[]>([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.get<{ items: GeneratedReport[] }>(`/api/v1/audits/${auditId}/reports`);
      setReports(data.items);
    } finally {
      setLoading(false);
    }
  }, [auditId]);

  useEffect(() => { load().catch(() => undefined); }, [load]);

  async function generate() {
    setGenerating(true);
    setError(null);
    try {
      await api.post(`/api/v1/audits/${auditId}/reports`, { report_type: "full_discrepancy" });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Report generation failed.");
    } finally {
      setGenerating(false);
    }
  }

  const ready = !["draft", "uploading", "processing", "auditing"].includes(auditStatus);
  const docsProcessed = audit.documents.filter((d) => d.status === "processed").length;
  const fieldsVerified = fieldStats?.verified ?? 0;
  const fieldsExtracted = fieldStats?.extracted ?? 0;
  const unresolved = audit.findings_summary.unresolved ?? 0;
  const discrepancies = comparisonCounts?.potential_discrepancy ?? 0;

  const checklist: { label: string; value: string; tone: "ok" | "warn" | "info" }[] = [
    { label: "Documents processed", value: `${docsProcessed}/${audit.documents.length}`, tone: docsProcessed === audit.documents.length && audit.documents.length > 0 ? "ok" : "warn" },
    { label: "Fields human-verified", value: fieldsExtracted > 0 ? `${fieldsVerified}/${fieldsExtracted}` : "Not extracted", tone: fieldsExtracted > 0 && fieldsVerified === fieldsExtracted ? "ok" : "warn" },
    { label: "Potential discrepancies", value: String(discrepancies), tone: discrepancies === 0 ? "ok" : "warn" },
    { label: "Findings unresolved", value: String(unresolved), tone: unresolved === 0 ? "ok" : "warn" },
    { label: "Ruleset", value: "UCP 600 (2007) + ISBP 821 (2013) · MVP v1.0.0", tone: "info" },
    { label: "Reports generated", value: String(audit.reports_count), tone: audit.reports_count > 0 ? "ok" : "info" },
  ];

  const toneClasses = { ok: "text-ok", warn: "text-warn", info: "text-info" } as const;
  const toneIcons = { ok: Icons.check, warn: Icons.alert, info: Icons.info } as const;

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
      {/* Left column — readiness + generate */}
      <div className="space-y-5 lg:col-span-2">
        <section className="card p-6">
          <div className="flex h-12 w-12 items-center justify-center rounded-md bg-accent/15 text-[#a8b1f0]"><Icons.fileText width={22} height={22} aria-hidden="true" /></div>
          <h2 className="mt-4 text-[16px] font-semibold tracking-[-0.011em] text-ink">Audit Report</h2>
          <p className="mt-1.5 text-[12px] leading-6 text-muted">
            Generates a versioned PDF snapshot with the audit reference, LC number, document list,
            executive summary, every finding with rule reference and evidence, the ruleset version,
            AI-processing disclosure, human-review status and the full disclaimer. A structured JSON copy is stored alongside.
          </p>

          {/* Readiness checklist */}
          <div className="mt-4 rounded-md border border-line bg-surface-elevated p-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-muted/80">Report Readiness</p>
            <ul className="mt-2 divide-y divide-white/5">
              {checklist.map((item) => {
                const ToneIcon = toneIcons[item.tone];
                return (
                  <li key={item.label} className="flex items-center gap-2.5 py-2 text-[12px]">
                    <ToneIcon width={14} height={14} className={`shrink-0 ${toneClasses[item.tone]}`} aria-hidden="true" />
                    <span className="text-muted">{item.label}</span>
                    <span className={`ml-auto font-medium tabular-nums ${item.tone === "ok" ? "text-ink/90" : toneClasses[item.tone]}`}>{item.value}</span>
                  </li>
                );
              })}
            </ul>
          </div>

          {!ready && (
            <p className="mt-3 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-[11px] text-[#e3c878]">
              Wait for the audit to finish processing before generating the report.
            </p>
          )}
          {error && <p role="alert" className="mt-3 rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-[11px] text-[#f0a3a3]">{error}</p>}
          {canEdit && (
            <button className="btn-primary mt-4" onClick={generate} disabled={generating || !ready}>
              {generating ? <Spinner className="h-4 w-4 text-white" /> : <Icons.download width={16} height={16} aria-hidden="true" />}
              Generate PDF report
            </button>
          )}
          <p className="mt-3 text-[10px] leading-4 text-muted/70">
            Reports are evidence-backed examination aids. They do not approve, refuse or settle any presentation.
          </p>
        </section>
      </div>

      {/* Right column — generated reports */}
      <div className="lg:col-span-3">
        <div className="card overflow-hidden">
          <div className="border-b border-line px-5 py-4">
            <h3 className="text-[13px] font-semibold text-ink">Generated Reports ({reports.length})</h3>
          </div>
          {loading ? (
            <div className="flex justify-center py-10"><Spinner className="h-6 w-6" /></div>
          ) : reports.length === 0 ? (
            <EmptyState title="No reports generated yet" hint="Generate the audit report to produce a shareable, evidence-backed PDF for your file or the bank." />
          ) : (
            <ul className="divide-y divide-white/5">
              {reports.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                  <span className="flex h-10 w-10 items-center justify-center rounded-md bg-accent/15 font-mono text-[12px] font-semibold text-[#a8b1f0]">v{r.version}</span>
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium text-ink/90">{humanize(r.report_type)}</p>
                    <p className="text-[11px] text-muted">{fmtDate(r.created_at)} · PDF + JSON snapshot</p>
                  </div>
                  <div className="ml-auto flex gap-1.5">
                    <button className="btn-secondary h-8 text-[11px]" onClick={() => downloadFile(`/api/v1/reports/${r.id}/download`, `TradeLoom_report_v${r.version}.pdf`)}>
                      <Icons.download width={13} height={13} aria-hidden="true" /> PDF
                    </button>
                    <button className="btn-ghost h-8 text-[11px]" onClick={() => downloadFile(`/api/v1/reports/${r.id}/download?format=json`, `TradeLoom_report_v${r.version}.json`)}>
                      JSON
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* What's inside the report */}
        <section className="card mt-5 p-5">
          <h3 className="text-[13px] font-semibold text-ink">Report Contents</h3>
          <ol className="mt-3 grid grid-cols-1 gap-x-6 gap-y-2 text-[11px] text-muted sm:grid-cols-2">
            {[
              "Audit header & LC reference",
              "Executive summary of findings",
              "Documents examined & classification",
              "Every finding with rule reference",
              "Evidence quotes anchored to pages",
              "Ruleset version & coverage map",
              "AI-processing disclosure",
              "Human-review status & decisions",
              "Correction drafts & outcomes",
              "Professional-use disclaimer",
            ].map((item, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="font-mono text-[10px] text-accent">{String(i + 1).padStart(2, "0")}</span>
                {item}
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}

export default function AuditWorkspacePage() {
  return (
    <Suspense fallback={<AppShell><div className="flex h-full items-center justify-center py-32"><Spinner className="h-8 w-8" /></div></AppShell>}>
      <AuditWorkspace />
    </Suspense>
  );
}

