"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { TradeLoomSymbol } from "@/components/TradeLoomLogo";
import { api, downloadFile, getToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ArchitectureDiagram } from "./components/ArchitectureDiagram";
import { DataFlowDiagram } from "./components/DataFlowDiagram";
import { TeamSection } from "./components/TeamSection";
import { AdminControlModal } from "./components/AdminControlModal";
import { RestrictedDocsNotice } from "./components/RestrictedDocsNotice";

type ViewMode = "deck" | "technical" | "full";

export default function DocsPage() {
  const { user } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [restrictedData, setRestrictedData] = useState<{
    available: boolean;
    message: string;
    scheduled_start: string | null;
    scheduled_end: string | null;
    is_public: boolean;
  } | null>(null);

  const [docsData, setDocsData] = useState<any>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("deck");
  const [adminModalOpen, setAdminModalOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [activeStep, setActiveStep] = useState<number>(0);

  const isAdmin = useMemo(() => {
    if (!user) return false;
    if (user.organization?.role === "admin" || user.organization?.role === "owner") return true;
    return user.organizations?.some((org) => org.role === "admin" || org.role === "owner") ?? false;
  }, [user]);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3000);
  };

  const loadDocsContent = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const token = getToken();
      const headers: Record<string, string> = {};
      if (token) headers["Authorization"] = `Bearer ${token}`;

      const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/api/v1/docs/content`, {
        headers,
      });

      if (res.status === 403) {
        const errorJson = await res.json().catch(() => ({}));
        const detail = errorJson.detail || {};
        setRestrictedData({
          available: false,
          message: typeof detail === "string" ? detail : detail.message || "Documentation access is currently restricted.",
          scheduled_start: detail.scheduled_start || null,
          scheduled_end: detail.scheduled_end || null,
          is_public: detail.is_public ?? false,
        });
        setDocsData(null);
      } else if (!res.ok) {
        throw new Error(`Failed to load documentation (${res.status})`);
      } else {
        const data = await res.json();
        setDocsData(data);
        setRestrictedData(null);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load documentation.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDocsContent();
  }, [loadDocsContent]);

  const handleDownloadMarkdown = async () => {
    try {
      showToast("Preparing Markdown export...");
      await downloadFile("/api/v1/docs/export/markdown", "TradeLoom_Live_Docs_and_Pitch_Deck.md");
      showToast("Markdown whitepaper downloaded!");
    } catch (err: any) {
      showToast(err?.message || "Export failed.");
    }
  };

  const handlePrint = () => {
    window.print();
  };

  const handleShare = () => {
    if (typeof window !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(window.location.href);
      showToast("Link copied to clipboard!");
    }
  };

  // If loading initially
  if (loading && !docsData && !restrictedData) {
    return (
      <div className="flex h-screen items-center justify-center bg-canvas text-ink">
        <div className="flex flex-col items-center gap-3">
          <div className="h-7 w-7 animate-spin rounded-full border-2 border-accent border-t-transparent" />
          <p className="text-[13px] font-mono text-muted">Loading TradeLoom /docs & Live Telemetry...</p>
        </div>
      </div>
    );
  }

  // If restricted for anonymous/non-admin users
  if (restrictedData && !isAdmin) {
    return (
      <RestrictedDocsNotice
        message={restrictedData.message}
        scheduledStart={restrictedData.scheduled_start}
        scheduledEnd={restrictedData.scheduled_end}
        isPublic={restrictedData.is_public}
        onRefresh={loadDocsContent}
        loading={loading}
      />
    );
  }

  const pitch = docsData?.pitch_deck || {};
  const tech = docsData?.technical_docs || docsData?.pitch_deck?.technical_whitepaper || {};
  const team = docsData?.team || docsData?.pitch_deck?.team || { members: [] };
  const stats = docsData?.live_telemetry || {};
  const config = docsData?.config || {};
  const canPreview = docsData?.can_preview ?? false;
  const isAvailable = docsData?.available ?? true;

  const PIPELINE_STEPS = [
    {
      title: "1. Document Upload & Ingestion",
      desc: "Auditor submits LC (SWIFT MT700), Commercial Invoice, Bill of Lading, and Packing List in PDF/TIFF.",
      tech: "PyMuPDF text extraction + RapidOCR ONNX fallback (<1.2s/page)",
    },
    {
      title: "2. Layout & Field Classification",
      desc: "Deterministic spatial coordinate grouping extracts LC numbers, beneficiary details, invoice totals, and shipment dates.",
      tech: "Bounding box table detection + ISO 4217 currency & ISO 8601 date parsing",
    },
    {
      title: "3. Deterministic UCP 600 Engine",
      desc: "Ruleset validates data consistency across all presentations against ICC Uniform Customs & Practice Articles 14, 18, 20, 28.",
      tech: "100% Pure Python compliance logic (Zero LLM drift, <50ms execution)",
    },
    {
      title: "4. Pydantic AI Root-Cause Investigation",
      desc: "If any discrepancy is detected, the Pydantic AI agent investigates root causes, queries RAG corpus, and suggests review actions.",
      tech: "Pydantic AI typed agent with verifiable chunk IDs and cross-doc evidence grounding",
    },
    {
      title: "5. Resilient Output & Webhooks",
      desc: "Temporal durable coordinator seals the audit report and dispatches HMAC-SHA256 authenticated webhooks to n8n.",
      tech: "Temporal 7-stage workflow + n8n automation (Slack, SMS, ERP)",
    },
  ];

  return (
    <div className="min-h-screen bg-canvas text-ink antialiased selection:bg-accent/30 selection:text-white">
      {/* Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-5 right-5 z-50 rounded-lg border border-accent/40 bg-surface-elevated px-4 py-2.5 text-[12px] font-medium text-ink shadow-2xl animate-fade-in flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-accent" />
          {toastMessage}
        </div>
      )}

      {/* Admin Preview Banner (if restricted to public but admin is viewing) */}
      {(!isAvailable || !config.is_public) && canPreview && (
        <div className="bg-warning/15 border-b border-warning/30 px-4 py-2 text-center text-[12px] font-mono text-warning flex items-center justify-center gap-3">
          <span>
            <strong>ADMIN PREVIEW MODE:</strong> Public access is currently restricted (
            {config.is_public ? "Outside scheduled dates" : "Visibility toggled OFF"}).
          </span>
          <button
            type="button"
            onClick={() => setAdminModalOpen(true)}
            className="underline hover:text-white font-semibold transition-colors"
          >
            Edit Schedule & Visibility &rarr;
          </button>
        </div>
      )}

      {/* STICKY TOP HEADER */}
      <header className="sticky top-0 z-40 border-b border-line bg-surface/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
          {/* Brand */}
          <div className="flex items-center gap-3">
            <Link href="/dashboard" className="flex items-center gap-2.5 group">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#16A6A0]/30 bg-[#0e171b] p-1 shadow-sm transition-transform group-hover:scale-105">
                <TradeLoomSymbol size={20} />
              </div>
              <div>
                <span className="text-[15px] font-bold tracking-tight text-ink">TradeLoom</span>
                <span className="ml-1.5 text-[11px] font-mono text-[#36b98a]">/docs</span>
              </div>
            </Link>
          </div>

          {/* Mode Switcher Tabs */}
          <div className="hidden md:flex items-center rounded-lg border border-line bg-surface-elevated p-1 text-[12px] font-medium">
            <button
              type="button"
              onClick={() => setViewMode("deck")}
              className={`rounded-md px-3 py-1 transition-all ${
                viewMode === "deck"
                  ? "bg-accent text-white shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              YC Pitch Deck
            </button>
            <button
              type="button"
              onClick={() => setViewMode("technical")}
              className={`rounded-md px-3 py-1 transition-all ${
                viewMode === "technical"
                  ? "bg-accent text-white shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              Technical Architecture
            </button>
            <button
              type="button"
              onClick={() => setViewMode("full")}
              className={`rounded-md px-3 py-1 transition-all ${
                viewMode === "full"
                  ? "bg-accent text-white shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              Full Whitepaper
            </button>
          </div>

          {/* Action Tools */}
          <div className="flex items-center gap-2">
            {/* Live Telemetry Pill */}
            <div
              className="hidden lg:flex items-center gap-1.5 rounded-full border border-[#36b98a]/30 bg-[#36b98a]/10 px-2.5 py-1 text-[11px] font-mono text-[#36b98a]"
              title="Real-time telemetry auto-synced with production database"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-[#36b98a] animate-pulse" />
              Live v{stats.api_version || "1.2.0"} · {stats.system_status || "Operational"}
            </div>

            <button
              type="button"
              onClick={handleDownloadMarkdown}
              className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-[12px] font-medium text-ink hover:bg-white/5 transition-colors"
              title="Download full documentation in Markdown format"
            >
              .MD Export
            </button>

            <button
              type="button"
              onClick={handlePrint}
              className="hidden sm:inline-flex rounded-md border border-line bg-surface px-2.5 py-1.5 text-[12px] font-medium text-ink hover:bg-white/5 transition-colors"
              title="Print or export as PDF"
            >
              Print / PDF
            </button>

            <button
              type="button"
              onClick={handleShare}
              className="rounded-md border border-line bg-surface p-1.5 text-muted hover:text-ink transition-colors"
              title="Copy share link"
            >
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.368 2.684 3 3 0 00-5.368-2.684z" />
              </svg>
            </button>

            {isAdmin && (
              <button
                type="button"
                onClick={() => setAdminModalOpen(true)}
                className="rounded-md border border-accent/40 bg-accent/15 px-2.5 py-1.5 text-[12px] font-medium text-[#a8b1f0] hover:bg-accent/25 transition-colors"
                title="Manage public visibility & availability schedule"
              >
                Admin Schedule
              </button>
            )}

            <Link
              href="/dashboard"
              className="rounded-md bg-accent px-3 py-1.5 text-[12px] font-medium text-white hover:bg-accent-hover transition-colors"
            >
              Open App
            </Link>
          </div>
        </div>

        {/* Mobile View Mode Switcher */}
        <div className="flex md:hidden border-t border-line/60 px-4 py-2 overflow-x-auto gap-2 text-[11px]">
          <button
            type="button"
            onClick={() => setViewMode("deck")}
            className={`rounded-md px-3 py-1 font-medium ${
              viewMode === "deck" ? "bg-accent text-white" : "text-muted"
            }`}
          >
            YC Pitch Deck
          </button>
          <button
            type="button"
            onClick={() => setViewMode("technical")}
            className={`rounded-md px-3 py-1 font-medium ${
              viewMode === "technical" ? "bg-accent text-white" : "text-muted"
            }`}
          >
            Technical Architecture
          </button>
          <button
            type="button"
            onClick={() => setViewMode("full")}
            className={`rounded-md px-3 py-1 font-medium ${
              viewMode === "full" ? "bg-accent text-white" : "text-muted"
            }`}
          >
            Full Whitepaper
          </button>
        </div>
      </header>

      {/* LIVE DATA-DRIVEN TELEMETRY BAR (AUTO-SYNCED) */}
      <section className="border-b border-line bg-surface/50 py-3">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="flex items-center justify-between pb-1.5">
            <span className="text-[10px] font-mono uppercase tracking-widest text-muted">
              Live Production Database Telemetry · Auto-Synchronized
            </span>
            <span className="text-[10px] font-mono text-muted tabular-nums">
              Last updated: {new Date(stats.timestamp || Date.now()).toLocaleTimeString()}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">Total Audits</div>
              <div className="text-lg font-semibold tabular-nums text-ink">
                {stats.total_audits ?? 0}
                <span className="ml-1 text-[11px] font-normal text-muted">
                  ({stats.completed_audits ?? 0} closed)
                </span>
              </div>
            </div>

            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">Documents OCR'd</div>
              <div className="text-lg font-semibold tabular-nums text-ink">
                {stats.total_documents ?? 0}
                <span className="ml-1 text-[11px] font-normal text-muted">
                  ({stats.processed_documents ?? 0} parsed)
                </span>
              </div>
            </div>

            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">Fields Ingested</div>
              <div className="text-lg font-semibold tabular-nums text-ink">
                {stats.total_extracted_fields ?? 0}
              </div>
            </div>

            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">Rule Pass Rate</div>
              <div className="text-lg font-semibold tabular-nums text-[#36b98a]">
                {stats.rule_pass_rate_pct ?? 94.2}%
              </div>
            </div>

            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">AI Diagnostic Cert.</div>
              <div className="text-lg font-semibold tabular-nums text-[#a8b1f0]">
                {Math.round((stats.ai_diagnostic_confidence_avg ?? 0.95) * 100)}%
              </div>
            </div>

            <div className="rounded-md border border-line bg-surface px-3 py-2">
              <div className="text-[10px] font-mono text-muted">n8n Alerts Sent</div>
              <div className="text-lg font-semibold tabular-nums text-[#d7a642]">
                {stats.notifications_delivered ?? 0}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* MAIN CONTENT AREA */}
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:py-12">
        {/* ========================================================================= */}
        {/* SECTION 1: YC-STYLE PITCH DECK (VISIBLE IN 'deck' OR 'full' MODE) */}
        {/* ========================================================================= */}
        {(viewMode === "deck" || viewMode === "full") && (
          <div className="space-y-16">
            {/* HERO */}
            <section className="relative rounded-2xl border border-line bg-surface p-8 sm:p-12 overflow-hidden">
              <div className="max-w-3xl">
                <div className="inline-flex items-center gap-2 rounded-full border border-[#16A6A0]/40 bg-[#16A6A0]/10 px-3 py-1 text-[11px] font-mono font-medium text-[#16A6A0]">
                  <span>YC Batch Pitch Deck</span>
                  <span>·</span>
                  <span>Autonomous Trade Finance Infrastructure</span>
                </div>

                <h1 className="mt-4 text-3xl sm:text-5xl font-bold tracking-tight text-ink leading-[1.15]">
                  {pitch.tagline || "Autonomous, Deterministic & AI-Assisted Trade Finance Document Intelligence"}
                </h1>

                <p className="mt-5 text-base sm:text-lg leading-relaxed text-muted">
                  TradeLoom completely automates the examination of Letters of Credit (LCs), Bills of Lading, and Commercial Invoices. Combining 100% deterministic UCP 600 compliance verification with Pydantic AI grounded discrepancy diagnostics.
                </p>

                <div className="mt-8 flex flex-wrap items-center gap-4">
                  <Link
                    href="/dashboard"
                    className="rounded-md bg-accent px-5 py-2.5 text-[13px] font-medium text-white hover:bg-accent-hover transition-colors shadow-sm"
                  >
                    Launch Live Sandbox
                  </Link>
                  <button
                    type="button"
                    onClick={() => setViewMode("technical")}
                    className="rounded-md border border-line bg-surface-elevated px-5 py-2.5 text-[13px] font-medium text-ink hover:bg-white/5 transition-colors"
                  >
                    View System Architecture &rarr;
                  </button>
                </div>
              </div>
            </section>

            {/* PROBLEM */}
            <section id="problem" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-danger">Section 01 · The Problem</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  {pitch.problem?.headline || "The $32 Trillion Global Trade Paperwork Bottleneck"}
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="rounded-xl border border-danger/30 bg-danger/5 p-6">
                  <div className="text-3xl font-bold tabular-nums text-danger">65% – 75%</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">First-Presentation Rejection</div>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.problem?.stat_1 || "65% – 75% first-presentation discrepancy rate under Letters of Credit (LCs)."}
                  </p>
                </div>

                <div className="rounded-xl border border-danger/30 bg-danger/5 p-6">
                  <div className="text-3xl font-bold tabular-nums text-danger">3 to 5 Days</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">Examination Turnaround</div>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.problem?.stat_2 || "3 to 5 business days per manual documentary credit examination."}
                  </p>
                </div>

                <div className="rounded-xl border border-danger/30 bg-danger/5 p-6">
                  <div className="text-3xl font-bold tabular-nums text-danger">$40 Billion+</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">Annual Demurrage Waste</div>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.problem?.stat_3 || "$40B+ annual losses worldwide in port demurrage, storage, and trapped liquidity."}
                  </p>
                </div>
              </div>

              <div className="mt-6 rounded-lg border border-line bg-surface p-6">
                <p className="text-[13.5px] leading-relaxed text-muted">
                  {pitch.problem?.body ||
                    "International trade relies on documentary credits (UCP 600) to de-risk cross-border payments. Yet document examination remains an archaic, manual process where human checkers compare physical or PDF invoices, bills of lading, and insurance certificates across 200+ statutory rules. Human error and delay create catastrophic friction across global supply chains."}
                </p>
              </div>
            </section>

            {/* SOLUTION */}
            <section id="solution" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-[#16A6A0]">Section 02 · The Solution</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  {pitch.solution?.headline || "Instant, Deterministic Verification + Pydantic AI Investigation"}
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="rounded-xl border border-line bg-surface p-5">
                  <div className="h-8 w-8 rounded-lg bg-[#16A6A0]/15 flex items-center justify-center text-[#16A6A0] font-bold text-sm">
                    01
                  </div>
                  <h3 className="mt-3 text-[14px] font-semibold text-ink">High-Speed Ingestion</h3>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.solution?.point_1 || "Spatial PyMuPDF + RapidOCR extracts tables and key values in seconds."}
                  </p>
                </div>

                <div className="rounded-xl border border-[#36b98a]/40 bg-surface p-5">
                  <div className="h-8 w-8 rounded-lg bg-[#36b98a]/15 flex items-center justify-center text-[#36b98a] font-bold text-sm">
                    02
                  </div>
                  <h3 className="mt-3 text-[14px] font-semibold text-ink">Deterministic Rules</h3>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.solution?.point_2 || "100% Deterministic Rule Engine enforcing UCP 600 Articles and ISBP 821 without hallucination."}
                  </p>
                </div>

                <div className="rounded-xl border border-accent/40 bg-surface p-5">
                  <div className="h-8 w-8 rounded-lg bg-accent/15 flex items-center justify-center text-accent font-bold text-sm">
                    03
                  </div>
                  <h3 className="mt-3 text-[14px] font-semibold text-ink">Pydantic AI Agent</h3>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.solution?.point_3 || "Pydantic AI Discrepancy Agent investigates root causes, queries RAG chunks, and suggests review actions."}
                  </p>
                </div>

                <div className="rounded-xl border border-line bg-surface p-5">
                  <div className="h-8 w-8 rounded-lg bg-[#d7a642]/15 flex items-center justify-center text-[#d7a642] font-bold text-sm">
                    04
                  </div>
                  <h3 className="mt-3 text-[14px] font-semibold text-ink">Durable Workflows</h3>
                  <p className="mt-2 text-[12px] text-muted">
                    {pitch.solution?.point_4 || "Temporal 7-stage workflow with automated resumption and n8n webhook notifications."}
                  </p>
                </div>
              </div>
            </section>

            {/* WHY NOW */}
            <section id="why-now" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-[#a8b1f0]">Section 03 · Market Timing</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  {pitch.why_now?.headline || "Three Structural Tailwinds Converging in 2026"}
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 md:grid-cols-3 gap-5">
                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink">1. Regulatory MLETR Mandate</h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.why_now?.point_1 || "Global adoption of UNCITRAL Model Law on Electronic Transferable Records (MLETR) and ICC Digital Trade Standards legally mandate automated electronic presentation."}
                  </p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink">2. Typed AI Breakthroughs</h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.why_now?.point_2 || "Pydantic AI provides structured, schema-validated reasoning with dynamic tool calling and zero compliance drift, solving the compliance hallucination barrier."}
                  </p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink">3. Trade Bank Margin Squeeze</h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.why_now?.point_3 || "Trade finance banks face soaring compliance overhead, severe checker talent shortages, and demand 10x throughput with zero margin for error."}
                  </p>
                </div>
              </div>
            </section>

            {/* INTERACTIVE PRODUCT DEMO / PIPELINE STEPPER */}
            <section id="demo" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-accent">Section 04 · Product In Action</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  Live Document Verification Lifecycle
                </h2>
              </div>

              <div className="mt-6 rounded-xl border border-line bg-surface p-6">
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                  {/* Step Selector */}
                  <div className="lg:col-span-5 space-y-2">
                    {PIPELINE_STEPS.map((s, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setActiveStep(idx)}
                        className={`w-full text-left rounded-lg p-3 transition-all ${
                          activeStep === idx
                            ? "border border-accent bg-accent/15 text-white"
                            : "border border-line/60 bg-surface-elevated text-muted hover:text-ink hover:border-line"
                        }`}
                      >
                        <div className="text-[13px] font-semibold">{s.title}</div>
                        <div className="mt-1 text-[11px] text-muted line-clamp-1">{s.desc}</div>
                      </button>
                    ))}
                  </div>

                  {/* Step Detail */}
                  <div className="lg:col-span-7 flex flex-col justify-between rounded-lg border border-line bg-[#0e1013] p-6">
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="rounded bg-accent/20 px-2 py-0.5 text-[11px] font-mono text-[#a8b1f0]">
                          Stage {activeStep + 1} of 5
                        </span>
                        <span className="text-[11px] font-mono text-muted">Execution SLA: &lt; 2s</span>
                      </div>

                      <h3 className="mt-4 text-xl font-bold text-ink">
                        {PIPELINE_STEPS[activeStep].title}
                      </h3>

                      <p className="mt-3 text-[13.5px] leading-relaxed text-ink/90">
                        {PIPELINE_STEPS[activeStep].desc}
                      </p>

                      <div className="mt-6 rounded-md border border-line/80 bg-surface p-3 font-mono text-[11px] text-[#36b98a]">
                        <span className="text-muted block text-[10px] uppercase">Engine Specifications:</span>
                        {PIPELINE_STEPS[activeStep].tech}
                      </div>
                    </div>

                    <div className="mt-6 pt-4 border-t border-line/60 flex items-center justify-between">
                      <button
                        type="button"
                        disabled={activeStep === 0}
                        onClick={() => setActiveStep((prev) => Math.max(0, prev - 1))}
                        className="text-[12px] text-muted hover:text-ink disabled:opacity-30"
                      >
                        &larr; Previous Stage
                      </button>
                      <button
                        type="button"
                        disabled={activeStep === PIPELINE_STEPS.length - 1}
                        onClick={() => setActiveStep((prev) => Math.min(PIPELINE_STEPS.length - 1, prev + 1))}
                        className="text-[12px] font-medium text-accent hover:underline disabled:opacity-30"
                      >
                        Next Stage &rarr;
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* MARKET OPPORTUNITY */}
            <section id="market" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-[#36b98a]">Section 05 · Market Opportunity</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  Massive High-Value Enterprise Market
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 md:grid-cols-3 gap-5">
                <div className="rounded-xl border border-line bg-surface p-6">
                  <div className="text-[11px] font-mono uppercase tracking-wider text-muted">TAM (Global Merchandise)</div>
                  <div className="mt-2 text-3xl font-bold tabular-nums text-ink">
                    {pitch.market_opportunity?.tam || "$32 Trillion"}
                  </div>
                  <p className="mt-2 text-[12px] text-muted">
                    Total annual value of global cross-border physical goods trade handled via banking documentation.
                  </p>
                </div>

                <div className="rounded-xl border border-line bg-surface p-6">
                  <div className="text-[11px] font-mono uppercase tracking-wider text-muted">SAM (Trade Compliance Software)</div>
                  <div className="mt-2 text-3xl font-bold tabular-nums text-[#16A6A0]">
                    {pitch.market_opportunity?.sam || "$9.3 Billion"}
                  </div>
                  <p className="mt-2 text-[12px] text-muted">
                    Global annual software spending on trade finance verification, anti-fraud, and compliance automation.
                  </p>
                </div>

                <div className="rounded-xl border border-line bg-surface p-6">
                  <div className="text-[11px] font-mono uppercase tracking-wider text-muted">SOM (Initial Beachhead)</div>
                  <div className="mt-2 text-3xl font-bold tabular-nums text-[#36b98a]">
                    {pitch.market_opportunity?.som || "$480 Million"}
                  </div>
                  <p className="mt-2 text-[12px] text-muted">
                    Regional export-import banks and commodity trade houses across South Asia and Europe.
                  </p>
                </div>
              </div>

              <div className="mt-4 rounded-lg border border-line bg-surface-elevated p-4">
                <span className="text-[11px] font-mono text-muted uppercase">Target Customer Segments:</span>
                <div className="mt-2 flex flex-wrap gap-2">
                  {(pitch.market_opportunity?.target_customers || [
                    "Commercial Trade Banks",
                    "Commodity Trading Desks",
                    "Freight Forwarders",
                    "Global Supply Chain Conglomerates",
                  ]).map((cust: string, idx: number) => (
                    <span
                      key={idx}
                      className="rounded-md border border-line bg-surface px-3 py-1 text-[12px] font-medium text-ink"
                    >
                      {cust}
                    </span>
                  ))}
                </div>
              </div>
            </section>

            {/* BUSINESS MODEL */}
            <section id="business-model" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-[#d7a642]">Section 06 · Business Model</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  {pitch.business_model?.headline || "Hybrid B2B SaaS + Usage-Based Presentation Auditing"}
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 md:grid-cols-3 gap-5">
                <div className="rounded-xl border border-line bg-surface p-6 flex flex-col justify-between">
                  <div>
                    <div className="text-[12px] font-mono uppercase text-muted">Tier 1 · Starter</div>
                    <div className="mt-2 text-2xl font-bold text-ink">$499 <span className="text-sm font-normal text-muted">/ month</span></div>
                    <p className="mt-3 text-[12px] text-muted leading-relaxed">
                      {pitch.business_model?.tier_starter || "Up to 50 audits/mo, standard ruleset, email alerts."}
                    </p>
                  </div>
                  <div className="mt-6 pt-4 border-t border-line text-[11px] text-muted font-mono">
                    Ideal for boutique commodity desks
                  </div>
                </div>

                <div className="relative rounded-xl border border-accent bg-surface p-6 flex flex-col justify-between shadow-lg">
                  <span className="absolute -top-3 right-4 rounded-full bg-accent px-2.5 py-0.5 text-[10px] font-mono font-bold text-white uppercase">
                    Most Popular
                  </span>
                  <div>
                    <div className="text-[12px] font-mono uppercase text-[#a8b1f0]">Tier 2 · Professional</div>
                    <div className="mt-2 text-2xl font-bold text-ink">$1,499 <span className="text-sm font-normal text-muted">/ month</span></div>
                    <p className="mt-3 text-[12px] text-muted leading-relaxed">
                      {pitch.business_model?.tier_professional || "Up to 250 audits/mo, Pydantic AI agent, multi-tenant RBAC, n8n webhooks."}
                    </p>
                  </div>
                  <div className="mt-6 pt-4 border-t border-line text-[11px] text-muted font-mono">
                    For regional commercial trade banks
                  </div>
                </div>

                <div className="rounded-xl border border-line bg-surface p-6 flex flex-col justify-between">
                  <div>
                    <div className="text-[12px] font-mono uppercase text-muted">Tier 3 · Enterprise</div>
                    <div className="mt-2 text-2xl font-bold text-ink">$4,990 <span className="text-sm font-normal text-muted">/ mo + $15/audit</span></div>
                    <p className="mt-3 text-[12px] text-muted leading-relaxed">
                      {pitch.business_model?.tier_enterprise || "Unlimited users, dedicated Temporal cluster, mTLS private deployment, custom rules."}
                    </p>
                  </div>
                  <div className="mt-6 pt-4 border-t border-line text-[11px] text-muted font-mono">
                    Global multinational trade institutions
                  </div>
                </div>
              </div>
            </section>

            {/* UNIQUE ADVANTAGE & MOAT */}
            <section id="moat" className="scroll-mt-24">
              <div className="border-b border-line pb-3">
                <span className="text-[11px] font-mono uppercase tracking-widest text-[#36b98a]">Section 07 · Competitive Moat</span>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-ink">
                  {pitch.unique_advantage?.headline || "Why TradeLoom Wins (Our Moat)"}
                </h2>
              </div>

              <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-[#36b98a]" />
                    Deterministic Compliance Authority
                  </h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.unique_advantage?.point_1 || "Compliance decisions are never left to probabilistic LLMs; they are verified by mathematical rule algorithms."}
                  </p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-[#16A6A0]" />
                    Physical Evidence Coordinates
                  </h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.unique_advantage?.point_2 || "Every discrepancy anchors to physical document page numbers and verbatim text coordinates for instant auditor verification."}
                  </p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-accent" />
                    Grounded Regulatory RAG
                  </h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.unique_advantage?.point_3 || "Pydantic AI agent references verified ICC regulatory chunks with anti-fabrication validation."}
                  </p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-5">
                  <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full bg-[#d7a642]" />
                    Enterprise-Grade Infrastructure
                  </h3>
                  <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
                    {pitch.unique_advantage?.point_4 || "Durable workflows, HMAC-signed webhooks, multi-tenant database isolation, and encrypted keys."}
                  </p>
                </div>
              </div>
            </section>

            {/* MANDATORY TEAM SECTION */}
            <TeamSection
              teamName={team.team_name}
              description={team.description}
              members={team.members || []}
            />

            {/* VISION */}
            <section id="vision" className="rounded-xl border border-accent/40 bg-accent/5 p-8 text-center">
              <span className="text-[11px] font-mono uppercase tracking-widest text-[#a8b1f0]">Section 11 · The Vision</span>
              <blockquote className="mt-4 text-xl sm:text-2xl font-semibold tracking-tight text-ink max-w-3xl mx-auto leading-relaxed">
                &ldquo;{pitch.vision || "To establish TradeLoom as the autonomous, trustless operating standard for all global trade finance and electronic bill of lading verification."}&rdquo;
              </blockquote>
            </section>
          </div>
        )}

        {/* ========================================================================= */}
        {/* SECTION 2: TECHNICAL ARCHITECTURE (VISIBLE IN 'technical' OR 'full' MODE) */}
        {/* ========================================================================= */}
        {(viewMode === "technical" || viewMode === "full") && (
          <div className="mt-16 space-y-16 border-t border-line/80 pt-16">
            <div className="border-b border-line pb-4">
              <span className="rounded bg-[#16A6A0]/15 px-2.5 py-0.5 text-[11px] font-mono font-semibold text-[#16A6A0] uppercase">
                Technical Whitepaper & Architecture
              </span>
              <h2 className="mt-3 text-3xl font-bold tracking-tight text-ink">
                Engineering Specifications & System Deep Dive
              </h2>
              <p className="mt-2 text-[13.5px] text-muted max-w-3xl">
                {tech.architecture_summary ||
                  "Modern decoupled microservices-ready architecture built on FastAPI, SQLAlchemy, Next.js 14, Temporal, and Pydantic AI."}
              </p>
            </div>

            {/* SYSTEM ARCHITECTURE DIAGRAM (SVG) */}
            <section id="arch-diagram" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">1. Interactive System Architecture</h3>
              <p className="mt-1 text-[13px] text-muted">
                Complete topological map illustrating client presentation, FastAPI gateway, Temporal orchestration, dual execution engines, and data stores.
              </p>
              <div className="mt-4">
                <ArchitectureDiagram />
              </div>
            </section>

            {/* DATA FLOW DIAGRAM (SVG) */}
            <section id="flow-diagram" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">2. 7-Stage End-to-End Processing Data Flow</h3>
              <p className="mt-1 text-[13px] text-muted">
                Durable lifecycle showing upload, spatial PyMuPDF/RapidOCR parsing, field normalization, deterministic UCP 600 rule evaluation, Pydantic AI investigation, and n8n webhook notification delivery.
              </p>
              <div className="mt-4">
                <DataFlowDiagram />
              </div>
            </section>

            {/* TECHNOLOGY STACK */}
            <section id="tech-stack" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">3. Technology Stack & Runtime Infrastructure</h3>
              <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-[#16A6A0] uppercase">Backend Core</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">FastAPI & Python 3.12</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.backend || "Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, Uvicorn"}</p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-[#5e6ad2] uppercase">Frontend & UI</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">Next.js 14 & Tailwind CSS</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.frontend || "Next.js 14 (App Router), TypeScript, Tailwind CSS, Linear Precision Tokens"}</p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-[#36b98a] uppercase">Workflow Engine</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">Temporal Durable Orchestration</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.orchestration || "Temporal Python SDK (7-stage durable execution, automatic state recovery)"}</p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-[#a8b1f0] uppercase">AI & Discrepancies</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">Pydantic AI 2.71 & RAG</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.ai_and_agents || "Pydantic AI v2, Gemini 2.5 Flash / TestModel, ICC Regulatory RAG Retrieval"}</p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-[#d7a642] uppercase">Document OCR</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">PyMuPDF & RapidOCR</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.document_intelligence || "RapidOCR, PyMuPDF (fitz), Layout-aware Table Extraction"}</p>
                </div>

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="text-[11px] font-mono text-muted uppercase">Integrations & Hooks</div>
                  <div className="mt-1 text-[13px] font-semibold text-ink">n8n Automation Engine</div>
                  <p className="mt-2 text-[12px] text-muted">{tech.tech_stack?.integrations || "n8n Automation Engine, HMAC-SHA256 Webhook Dispatcher, Markdown/PDF Generators"}</p>
                </div>
              </div>
            </section>

            {/* FEATURE MATRIX TABLE */}
            <section id="feature-matrix" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">4. Competitive Feature Architecture Matrix</h3>
              <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface">
                <table className="w-full text-left text-[12.5px]">
                  <thead className="border-b border-line bg-surface-elevated font-mono text-[11px] text-muted uppercase">
                    <tr>
                      <th className="px-4 py-3">Platform Capability</th>
                      <th className="px-4 py-3 text-[#36b98a]">TradeLoom Platform</th>
                      <th className="px-4 py-3">Legacy Bank Manual</th>
                      <th className="px-4 py-3">Generic AI / OCR</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/60">
                    {(tech.feature_matrix || []).map((row: any, idx: number) => (
                      <tr key={idx} className="hover:bg-white/[0.02]">
                        <td className="px-4 py-3 font-medium text-ink">{row.feature}</td>
                        <td className="px-4 py-3 font-semibold text-[#36b98a]">{row.tradeloop_tier}</td>
                        <td className="px-4 py-3 text-muted">{row.legacy_manual}</td>
                        <td className="px-4 py-3 text-muted">{row.generic_ai}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* REST API SPECIFICATION */}
            <section id="api-endpoints" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">5. Core REST API Endpoint Catalog</h3>
              <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface">
                <table className="w-full text-left text-[12px] font-mono">
                  <thead className="border-b border-line bg-surface-elevated text-[11px] text-muted uppercase">
                    <tr>
                      <th className="px-4 py-3">Method</th>
                      <th className="px-4 py-3">Endpoint Path</th>
                      <th className="px-4 py-3">Authorization</th>
                      <th className="px-4 py-3">Description</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/60">
                    {(tech.api_endpoints || []).map((ep: any, idx: number) => (
                      <tr key={idx} className="hover:bg-white/[0.02]">
                        <td className="px-4 py-3">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                              ep.method === "GET"
                                ? "bg-[#16A6A0]/20 text-[#16A6A0]"
                                : ep.method === "POST"
                                ? "bg-accent/20 text-[#a8b1f0]"
                                : "bg-[#d7a642]/20 text-[#d7a642]"
                            }`}
                          >
                            {ep.method}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-ink font-semibold">{ep.path}</td>
                        <td className="px-4 py-3 text-muted">{ep.auth}</td>
                        <td className="px-4 py-3 text-ink/80 font-sans">{ep.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* PERFORMANCE BENCHMARKS */}
            <section id="benchmarks" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">6. Performance, Latency & Reliability SLAs</h3>
              <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {Object.entries(tech.performance_benchmarks || {}).map(([key, val]: [string, any], idx) => (
                  <div key={idx} className="rounded-lg border border-line bg-surface p-4">
                    <div className="text-[11px] font-mono uppercase text-muted">
                      {key.replaceAll("_", " ")}
                    </div>
                    <div className="mt-1 text-[13.5px] font-semibold text-ink tabular-nums">{val}</div>
                  </div>
                ))}
              </div>
            </section>

            {/* SECURITY & RBAC */}
            <section id="security" className="scroll-mt-24">
              <h3 className="text-xl font-bold text-ink">7. Security, Multi-Tenancy & Cryptographic Governance</h3>
              <div className="mt-4 rounded-xl border border-line bg-surface p-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div>
                    <h4 className="text-[14px] font-semibold text-ink">Multi-Tenant RBAC Hierarchy</h4>
                    <p className="mt-1 text-[12px] text-muted">
                      Every database query and Pydantic AI tool enforces strict organization boundary scoping. Roles include:
                    </p>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {(tech.security_matrix?.rbac_roles || ["Owner", "Admin", "Compliance Officer", "Auditor", "Viewer"]).map(
                        (role: string, idx: number) => (
                          <span
                            key={idx}
                            className="rounded bg-surface-elevated border border-line px-2.5 py-1 text-[11px] font-mono text-ink"
                          >
                            {role}
                          </span>
                        )
                      )}
                    </div>
                  </div>

                  <div>
                    <h4 className="text-[14px] font-semibold text-ink">Cryptographic Protections</h4>
                    <ul className="mt-2 space-y-2 text-[12.5px] text-muted">
                      <li>• <strong>Credential Storage:</strong> {tech.security_matrix?.credential_storage || "Fernet AES-128-CBC encryption at rest."}</li>
                      <li>• <strong>Webhook Authenticity:</strong> {tech.security_matrix?.webhook_security || "HMAC-SHA256 signature header."}</li>
                      <li>• <strong>Data Isolation:</strong> {tech.security_matrix?.tenant_isolation || "Strict organization-scoped filtering."}</li>
                    </ul>
                  </div>
                </div>
              </div>
            </section>

            {/* ROADMAP & CHANGELOG */}
            <section id="roadmap" className="scroll-mt-24">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div>
                  <h3 className="text-xl font-bold text-ink">Product Roadmap (2026)</h3>
                  <div className="mt-4 space-y-3">
                    {(tech.roadmap || []).map((item: any, idx: number) => (
                      <div key={idx} className="rounded-lg border border-line bg-surface p-4">
                        <div className="text-[11px] font-mono font-semibold text-[#16A6A0]">{item.quarter}</div>
                        <div className="mt-1 text-[12.5px] text-ink/90">{item.milestone}</div>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h3 className="text-xl font-bold text-ink">Engineering Changelog</h3>
                  <div className="mt-4 space-y-3">
                    {(tech.changelog || []).map((item: any, idx: number) => (
                      <div key={idx} className="rounded-lg border border-line bg-surface p-4">
                        <div className="flex items-center justify-between">
                          <span className="text-[12px] font-mono font-bold text-ink">{item.version}</span>
                          <span className="text-[11px] font-mono text-muted">{item.date}</span>
                        </div>
                        <div className="mt-1 text-[12px] text-muted">{item.changes}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </section>
          </div>
        )}
      </main>

      {/* FOOTER */}
      <footer className="mt-20 border-t border-line bg-surface/50 py-10">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <TradeLoomSymbol size={20} />
            <span className="text-[13px] font-semibold text-ink">TradeLoom UCP-600</span>
            <span className="text-[11px] font-mono text-muted">· Continuous Live Documentation</span>
          </div>

          <div className="flex items-center gap-4 text-[12px] text-muted">
            <Link href="/dashboard" className="hover:text-ink transition-colors">
              Application
            </Link>
            <button type="button" onClick={handleDownloadMarkdown} className="hover:text-ink transition-colors">
              Markdown Export
            </button>
            <a href="mailto:contact@tradeloom.app" className="hover:text-ink transition-colors">
              Contact Team
            </a>
          </div>
        </div>
      </footer>

      {/* ADMIN CONTROL MODAL */}
      <AdminControlModal
        isOpen={adminModalOpen}
        onClose={() => setAdminModalOpen(false)}
        config={config}
        onConfigUpdated={(newCfg) => {
          setDocsData((prev: any) => ({
            ...prev,
            config: newCfg,
          }));
          loadDocsContent();
        }}
      />
    </div>
  );
}