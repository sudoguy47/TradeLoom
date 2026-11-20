"use client";

import { useMemo, useState } from "react";
import type { ComparisonRow } from "@/lib/types";
import { ChartCard } from "./charts";
import { Icons } from "./Icons";

/**
 * The implemented rule engine, transcribed 1:1 from backend CHECKS
 * (backend/app/services/comparison.py). UCP 600 / ISBP 821 references are
 * the ruleset's own citations — not independently verified legal guidance.
 */
export const IMPLEMENTED_RULES: { id: string; category: string; field: string; title: string; rule: string; severity: string }[] = [
  { id: "CUR-001", category: "financial", field: "currency", title: "Invoice currency must match LC currency", rule: "UCP 600 Art. 18(b); LC currency condition", severity: "high" },
  { id: "AMT-001", category: "financial", field: "total_amount", title: "Invoice total must not exceed LC amount (+ tolerance)", rule: "UCP 600 Art. 18(a); LC amount & tolerance condition", severity: "high" },
  { id: "QTY-001", category: "goods", field: "quantity", title: "Invoice quantity vs LC quantity (within tolerance)", rule: "LC quantity condition; tolerance wording", severity: "high" },
  { id: "QTY-002", category: "goods", field: "quantity", title: "Invoice quantity must correspond with packing list", rule: "ISBP 821 — consistency of the presentation (Art. A19–A21)", severity: "high" },
  { id: "GDS-001", category: "goods", field: "goods_description", title: "Invoice goods description must correspond with LC", rule: "UCP 600 Art. 18(c)", severity: "high" },
  { id: "GDS-002", category: "goods", field: "goods_description", title: "Invoice goods description must correspond with packing list", rule: "ISBP 821 — invoice & packing list consistency", severity: "medium" },
  { id: "PRT-001", category: "party", field: "beneficiary", title: "Invoice exporter must match LC beneficiary", rule: "UCP 600 Art. 18(a)(i); LC beneficiary condition", severity: "high" },
  { id: "PRT-002", category: "party", field: "beneficiary", title: "Packing list exporter must match LC beneficiary", rule: "UCP 600 Art. 14(a); LC beneficiary condition", severity: "high" },
  { id: "PRT-003", category: "party", field: "applicant", title: "Invoice buyer must match LC applicant", rule: "UCP 600 Art. 14(a); LC applicant condition", severity: "high" },
  { id: "REF-001", category: "reference", field: "lc_reference", title: "Invoice must reference the LC number", rule: "LC condition — documents must cite the credit", severity: "high" },
  { id: "REF-002", category: "reference", field: "lc_reference", title: "Packing list must reference the LC number", rule: "LC condition — documents must cite the credit", severity: "medium" },
  { id: "WGT-001", category: "goods", field: "gross_weight", title: "Gross weight must not be less than net weight", rule: "ISBP 821 — packing list weight consistency", severity: "medium" },
  { id: "FIN-002", category: "financial", field: "total_amount", title: "Quantity × unit price must equal invoice total", rule: "ISBP 821 — arithmetic consistency of invoice", severity: "medium" },
  { id: "DAT-001", category: "date", field: "invoice_date", title: "Invoice date must fall within LC validity", rule: "UCP 600 Art. 6(d)(i); LC validity window", severity: "medium" },
  { id: "DAT-002", category: "date", field: "expiry_date", title: "LC expiry must be on/after latest shipment date", rule: "UCP 600 Art. 6(d)(i); LC condition", severity: "high" },
  { id: "SHP-001", category: "shipment", field: "port_of_loading", title: "Ports of loading/discharge recorded from LC", rule: "LC condition — ports of loading/discharge", severity: "informational" },
  { id: "SHP-002", category: "shipment", field: "shipped_on_board_date", title: "B/L shipped on board date must not be later than LC latest shipment date", rule: "UCP 600 Art. 20(a)(ii)", severity: "critical" },
  { id: "SHP-003", category: "shipment", field: "clean_on_board_status", title: "Transport document must be clean on board without claused notations", rule: "UCP 600 Art. 27", severity: "critical" },
  { id: "INS-001", category: "insurance", field: "insured_amount", title: "Insurance cover must be at least 110% of CIF/CIP value in credit currency", rule: "UCP 600 Art. 28(f)(ii), Art. 28(a)", severity: "critical" },
  { id: "INS-002", category: "insurance", field: "effective_date", title: "Insurance effective date must not be later than shipment date", rule: "UCP 600 Art. 28(e)", severity: "critical" },
  { id: "COO-001", category: "document", field: "country_of_origin", title: "Certificate of Origin country must correspond with presentation", rule: "ISBP 821 para L1; UCP 600 Art. 14", severity: "high" },
  { id: "ISP-001", category: "document", field: "conformity_statement", title: "Inspection certificate must certify conformity without adverse notation", rule: "ISBP 821; UCP 600 Art. 14", severity: "critical" },
];

const CONTEXTUAL_RULES: { id: string; context: string }[] = [
  { id: "AMT-001", context: "LC amount tolerance parsed from credit text (e.g. ±5% / ±10% / “about”); flags only when exceeded" },
  { id: "QTY-001", context: "Quantity tolerance wording from the LC (“about”, tolerance percentage) applied before flagging" },
  { id: "GDS-001", context: "Semantic goods-description similarity scored against the LC — not literal string equality" },
  { id: "GDS-002", context: "Invoice ↔ packing list description similarity with token-level alignment" },
  { id: "PRT-001", context: "Case/suffix-insensitive party name match (Ltd / Limited / Co / Company folded)" },
  { id: "PRT-002", context: "Packing list exporter matched with the same normalization" },
  { id: "PRT-003", context: "Buyer matched against applicant with the same normalization" },
  { id: "DAT-002", context: "Expiry vs latest-shipment temporal reasoning (both parsed to absolute dates)" },
  { id: "SHP-002", context: "B/L shipped on board date compared against LC field 44C; on board notation parsed" },
  { id: "SHP-003", context: "Clean notation verified; defect or damaged packaging clauses flagged" },
  { id: "INS-001", context: "110% CIF calculation verified against invoice total; credit currency verified" },
  { id: "INS-002", context: "Insurance effective date verified on or prior to B/L on board date" },
  { id: "COO-001", context: "Origin country matched against credit and invoice origin criteria" },
  { id: "ISP-001", context: "Conformity statements inspected for adverse or failing inspection results" },
];

const CATEGORY_FILTERS = ["all", "financial", "goods", "party", "reference", "date", "shipment", "insurance", "document"] as const;

const RESULT_TONE: Record<string, string> = {
  pass: "text-ok",
  potential_discrepancy: "text-danger",
  review_required: "text-warn",
  insufficient_evidence: "text-info",
  not_applicable: "text-muted",
};

export function RuleEngineDiagram({ comparisonRows }: { comparisonRows: ComparisonRow[] }) {
  const [category, setCategory] = useState<(typeof CATEGORY_FILTERS)[number]>("all");

  const statsByRule = useMemo(() => {
    const map = new Map<string, Record<string, number>>();
    for (const row of comparisonRows) {
      const entry = map.get(row.comparison_id) ?? {};
      entry[row.result] = (entry[row.result] ?? 0) + 1;
      map.set(row.comparison_id, entry);
    }
    return map;
  }, [comparisonRows]);

  const totals = useMemo(() => {
    const t: Record<string, number> = {};
    for (const row of comparisonRows) t[row.result] = (t[row.result] ?? 0) + 1;
    return t;
  }, [comparisonRows]);

  const evidenceRefs = useMemo(
    () => comparisonRows.reduce((s, r) => s + (r.evidence?.length ?? 0), 0),
    [comparisonRows]
  );

  const flowNodes = [
    { label: "Document Data", hint: "Normalized fields", value: String(comparisonRows.length ? new Set(comparisonRows.flatMap((r) => r.source_documents ?? [])).size : 0) + " sources" },
    { label: "Rule Selection", hint: "Registry lookup", value: `${IMPLEMENTED_RULES.length} rules + 2 coverage checks` },
    { label: "Rule Execution", hint: "Deterministic pass", value: `${comparisonRows.length} checks run` },
    { label: "Context Evaluation", hint: "Tolerance & similarity", value: `${CONTEXTUAL_RULES.length} contextual rules` },
    { label: "Evidence Validation", hint: "Anchored quotes", value: `${evidenceRefs} evidence refs` },
    { label: "Finding Generation", hint: "Severity assigned", value: `${totals.potential_discrepancy ?? 0} discrepancies` },
  ];

  const filteredRules = IMPLEMENTED_RULES.filter((r) => category === "all" || r.category === category);

  return (
    <div className="space-y-5">
      {/* Execution flow */}
      <ChartCard title="Rule Execution Flow" subtitle="Every finding is the end of a deterministic chain — no black box decides anything.">
        <ol className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {flowNodes.map((node, i) => (
            <li key={node.label} className="relative rounded-md border border-line bg-surface-elevated px-3 py-2.5">
              <span className="font-mono text-[10px] font-medium text-muted/70">{String(i + 1).padStart(2, "0")}</span>
              <p className="mt-1 text-[12px] font-semibold leading-tight text-ink/90">{node.label}</p>
              <p className="mt-0.5 text-[10px] text-muted">{node.hint}</p>
              <p className="mt-1.5 text-[11px] font-medium tabular-nums text-[#a8b1f0]">{node.value}</p>
              {i < flowNodes.length - 1 && (
                <span aria-hidden="true" className="absolute -right-[9px] top-1/2 hidden h-[2px] w-[9px] bg-accent/50 xl:block" />
              )}
            </li>
          ))}
        </ol>
      </ChartCard>

      {/* Three layers */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <section className="card border-accent/30 p-5" aria-label="Layer 1 deterministic">
          <div className="flex items-center justify-between gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-accent/15 font-mono text-[11px] font-semibold text-[#a8b1f0]">1</span>
            <span className="chip tone-ok">Implemented · v1.0.0</span>
          </div>
          <h3 className="mt-3 text-[14px] font-semibold text-ink">Deterministic Rule Layer</h3>
          <p className="mt-1 text-[12px] leading-5 text-muted">Exact-decimal amount checks, ISO date windows, unit-aware quantity comparison, tolerance wording and set operations. Same inputs → same result, every time.</p>
          <p className="mt-3 border-t border-line pt-3 text-[11px] font-medium uppercase tracking-[0.08em] text-muted/80">16 rules live</p>
        </section>

        <section className="card p-5" aria-label="Layer 2 contextual">
          <div className="flex items-center justify-between gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-warn/15 font-mono text-[11px] font-semibold text-warn">2</span>
            <span className="chip tone-warn">Partial · in-registry</span>
          </div>
          <h3 className="mt-3 text-[14px] font-semibold text-ink">Contextual Validation Layer</h3>
          <p className="mt-1 text-[12px] leading-5 text-muted">Tolerance wording, similarity thresholds and party-name normalization — applied inside the deterministic registry today. A dedicated ISBP 821 contextual pack is planned, not yet released.</p>
          <ul className="mt-3 space-y-1 border-t border-line pt-3">
            {CONTEXTUAL_RULES.slice(0, 4).map((r) => (
              <li key={r.id} className="text-[11px] leading-4 text-muted"><span className="font-mono text-[10px] text-[#a8b1f0]">{r.id}</span> — {r.context}</li>
            ))}
            <li className="text-[10px] text-muted/60">+ {CONTEXTUAL_RULES.length - 4} more (party names, expiry-vs-shipment)</li>
          </ul>
        </section>

        <section className="card p-5" aria-label="Layer 3 AI-assisted">
          <div className="flex items-center justify-between gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-info/15 font-mono text-[11px] font-semibold text-info">3</span>
            <span className="chip tone-info">Optional · extraction only</span>
          </div>
          <h3 className="mt-3 text-[14px] font-semibold text-ink">AI-Assisted Analysis Layer</h3>
          <p className="mt-1 text-[12px] leading-5 text-muted">When an organization API key is configured, an LLM pass refines field extraction — merged field-by-field only when it beats the heuristic baseline, always evidence-anchored. It never assigns severity, never opens or closes a finding, and is off by default (offline deterministic extractor).</p>
          <ul className="mt-3 space-y-1 border-t border-line pt-3 text-[11px] leading-4 text-muted">
            <li><span className="font-medium text-ink/80">Live:</span> OpenAI / Gemini extraction refinement (Settings → AI Integration)</li>
            <li><span className="font-medium text-ink/80">Planned:</span> LLM-written finding explanations, document summarization — assistive text only</li>
            <li><span className="font-medium text-ink/80">Never:</span> AI-generated findings, auto-approval, auto-rejection</li>
          </ul>
        </section>
      </div>

      {/* Registry with live results */}
      <ChartCard
        title="Implemented Rule Registry"
        subtitle="Transcribed from the backend ruleset · live pass / discrepancy counts for this audit"
        action={
          <div className="flex flex-wrap gap-1" role="group" aria-label="Filter rules by category">
            {CATEGORY_FILTERS.map((c) => (
              <button
                key={c}
                onClick={() => setCategory(c)}
                aria-pressed={category === c}
                className={`h-7 rounded-full px-2.5 text-[11px] font-medium capitalize transition-colors ${category === c ? "bg-accent text-white" : "bg-interactive text-muted hover:text-ink"}`}
              >
                {c}
              </button>
            ))}
          </div>
        }
      >
        <div className="overflow-x-auto -mx-5 px-5">
          <table className="w-full min-w-[880px]">
            <thead>
              <tr className="border-b border-line">
                <th className="th">Rule</th>
                <th className="th">Title</th>
                <th className="th">UCP 600 / ISBP Reference</th>
                <th className="th text-right">Pass</th>
                <th className="th text-right">Disc.</th>
                <th className="th text-right">Review</th>
                <th className="th">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filteredRules.map((rule) => {
                const stats = statsByRule.get(rule.id) ?? {};
                const ran = Object.values(stats).reduce((s, v) => s + v, 0) > 0;
                return (
                  <tr key={rule.id} className="transition-colors hover:bg-white/[0.03]">
                    <td className="td"><span className="font-mono text-[11px] font-semibold text-[#a8b1f0]">{rule.id}</span><span className="block text-[10px] capitalize text-muted/70">{rule.category}</span></td>
                    <td className="td max-w-[260px] text-[12px] leading-5 text-ink/85">{rule.title}</td>
                    <td className="td max-w-[240px] text-[11px] leading-4 text-muted">{rule.rule}</td>
                    <td className="td text-right tabular-nums text-ok">{stats.pass ?? 0}</td>
                    <td className={`td text-right tabular-nums ${(stats.potential_discrepancy ?? 0) > 0 ? "font-semibold text-danger" : "text-muted"}`}>{stats.potential_discrepancy ?? 0}</td>
                    <td className={`td text-right tabular-nums ${(stats.review_required ?? 0) > 0 ? "text-warn" : "text-muted"}`}>{stats.review_required ?? 0}</td>
                    <td className="td"><span className={`chip ${ran ? "tone-ok" : "tone-neutral"}`}>{ran ? "Executed" : "Implemented"}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 flex items-start gap-2 border-t border-line pt-3 text-[11px] leading-5 text-muted">
          <Icons.info width={14} height={14} className="mt-0.5 shrink-0 text-info" aria-hidden="true" />
          <span><strong className="text-ink/80">Review required.</strong> UCP 600 (2007) + ISBP 821 (2013) references describe ruleset MVP v1.0.0, which has not been validated by qualified trade finance professionals. An AI-assisted finding is a suggestion for a human examiner — never a legal, banking or compliance decision.</span>
        </p>
      </ChartCard>
    </div>
  );
}
