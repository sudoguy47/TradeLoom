"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { EvidenceGraphEdge, EvidenceGraphNode, EvidenceTraceabilityGraphResponse, Finding } from "@/lib/types";
import { EmptyState, Spinner } from "./ConfidenceBar";
import { Icons } from "./Icons";

const COLUMN_GROUPS: { title: string; types: string[]; accent: string }[] = [
  { title: "Audit & Docs", types: ["Audit", "Document", "DocumentVersion"], accent: "#70a5eb" },
  { title: "Fields & Checks", types: ["ExtractedField", "ComparisonResult"], accent: "#4cb782" },
  { title: "Rules & Standards", types: ["ComplianceRule", "RegulatoryReference"], accent: "#d7a642" },
  { title: "Discrepancy Findings", types: ["Finding"], accent: "#eb5757" },
  { title: "AI & Verifiers", types: ["AIInvestigation", "VerifierResult"], accent: "#a8b1f0" },
  { title: "Review & Corrections", types: ["ReviewerDecision", "CorrectionDraft"], accent: "#38bdf8" },
];

const EDGE_COLOR: Record<string, string> = {
  SUPPORTED_BY: "#4cb782",
  CONTRADICTED_BY: "#eb5757",
  TRIGGERED_BY_RULE: "#d7a642",
  REFERENCES_REGULATION: "#c084fc",
  INVESTIGATED_BY: "#818cf8",
  VERIFIED_BY: "#60a5fa",
  REVIEWED_BY: "#38bdf8",
  CORRECTED_BY: "#f472b6",
  COMPARED_WITH: "#94a3b8",
  CONTAINS_DOCUMENT: "#64748b",
  EXTRACTED_FROM: "#34d399",
};

function colIndexForType(nodeType: string): number {
  const idx = COLUMN_GROUPS.findIndex((g) => g.types.includes(nodeType));
  return idx >= 0 ? idx : 0;
}

function truncateLabel(s: string, n: number): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

export function EvidenceTraceabilityGraph({
  auditId,
  findings,
  canEdit,
  onNavigateEvidence,
}: {
  auditId: string;
  findings: Finding[];
  canEdit: boolean;
  onNavigateEvidence?: (docId: string, pageNo: number | null) => void;
}) {
  const [graph, setGraph] = useState<EvidenceTraceabilityGraphResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [rebuilding, setRebuilding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [findingFilter, setFindingFilter] = useState<string>("");
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [limit] = useState<number>(15);
  const [offset, setOffset] = useState<number>(0);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const loadGraph = useCallback(async (isCancelled: () => boolean = () => false) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      qs.set("limit", String(limit));
      qs.set("offset", String(offset));
      if (findingFilter) qs.set("finding_id", findingFilter);
      const data = await api.get<EvidenceTraceabilityGraphResponse>(`/api/v1/audits/${auditId}/evidence-graph?${qs.toString()}`);
      if (isCancelled()) return;
      setGraph(data);
      // Functional update so selecting a node never refetches the graph:
      // keep the current selection when it still exists in the new graph.
      setSelectedNodeId((prev) => {
        if (prev && data.nodes.some((n) => n.id === prev)) return prev;
        const firstFinding = data.nodes.find((n) => n.node_type === "Finding") ?? data.nodes[0];
        return firstFinding?.id ?? prev;
      });
    } catch (e) {
      if (!isCancelled()) setError(e instanceof Error ? e.message : "Failed to load evidence traceability graph.");
    } finally {
      if (!isCancelled()) setLoading(false);
    }
  }, [auditId, findingFilter, limit, offset]);

  useEffect(() => {
    let cancelled = false;
    loadGraph(() => cancelled).catch(() => undefined);
    return () => { cancelled = true; };
  }, [loadGraph]);

  async function handleRebuild() {
    setRebuilding(true);
    setError(null);
    try {
      const data = await api.post<EvidenceTraceabilityGraphResponse>(`/api/v1/audits/${auditId}/evidence-graph/rebuild`, {});
      setGraph(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to rebuild graph.");
    } finally {
      setRebuilding(false);
    }
  }

  const visibleNodes = useMemo(() => {
    if (!graph) return [];
    if (typeFilter === "all") return graph.nodes;
    return graph.nodes.filter((n) => n.node_type === typeFilter);
  }, [graph, typeFilter]);

  const visibleEdges = useMemo(() => {
    if (!graph) return [];
    const nodeIds = new Set(visibleNodes.map((n) => n.id));
    return graph.edges.filter((e) => nodeIds.has(e.source) && nodeIds.has(e.target));
  }, [graph, visibleNodes]);

  // Compute columnar SVG coordinates
  const layout = useMemo(() => {
    const colWidth = 225;
    const rowHeight = 68;
    const padX = 20;
    const padY = 48;

    const buckets: EvidenceGraphNode[][] = COLUMN_GROUPS.map(() => []);
    for (const n of visibleNodes) {
      buckets[colIndexForType(n.node_type)].push(n);
    }
    const maxRows = Math.max(1, ...buckets.map((b) => b.length));
    const svgWidth = COLUMN_GROUPS.length * colWidth + padX * 2;
    const svgHeight = Math.max(360, maxRows * rowHeight + padY + 30);

    const pos = new Map<string, { x: number; y: number; node: EvidenceGraphNode; accent: string }>();
    buckets.forEach((colNodes, cIdx) => {
      const x = padX + cIdx * colWidth;
      const accent = COLUMN_GROUPS[cIdx]?.accent ?? "#8b93a7";
      colNodes.forEach((node, rIdx) => {
        const y = padY + rIdx * rowHeight;
        pos.set(node.id, { x, y, node, accent });
      });
    });
    return { svgWidth, svgHeight, pos, colWidth, padX };
  }, [visibleNodes]);

  const selectedNode = useMemo(
    () => visibleNodes.find((n) => n.id === selectedNodeId) ?? null,
    [visibleNodes, selectedNodeId]
  );

  const incidentEdges = useMemo(() => {
    if (!selectedNode) return [] as EvidenceGraphEdge[];
    return visibleEdges.filter((e) => e.source === selectedNode.id || e.target === selectedNode.id);
  }, [visibleEdges, selectedNode]);

  const nodeById = useMemo(() => {
    const m = new Map<string, EvidenceGraphNode>();
    for (const n of graph?.nodes ?? []) m.set(n.id, n);
    return m;
  }, [graph]);

  if (loading && !graph) {
    return (
      <div className="flex items-center justify-center rounded-lg border border-line bg-surface py-16">
        <Spinner className="h-6 w-6" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Controls & Integrity Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface p-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[14px] font-semibold text-ink">Evidence Traceability Graph</h3>
            {graph && (
              <span
                className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                  graph.integrity_verified ? "bg-ok/15 text-ok" : "bg-warn/15 text-warn"
                }`}
              >
                {graph.integrity_verified
                  ? "All Citations Resolved"
                  : `${graph.unresolved_references.length} Unresolved Reference(s)`}
              </span>
            )}
          </div>
          <p className="text-[11px] text-muted">
            Traces every deterministic finding to source documents, extracted fields, regulatory clauses, independent verifiers, reviewer decisions, and corrections.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter graph by finding"
            value={findingFilter}
            onChange={(e) => {
              setOffset(0);
              setFindingFilter(e.target.value);
            }}
            className="h-8 rounded-md border border-line bg-surface-elevated px-2.5 text-[12px] text-ink"
          >
            <option value="">All Findings (Paginated)</option>
            {findings.map((f) => (
              <option key={f.id} value={f.id}>
                [{f.severity.toUpperCase()}] {truncateLabel(f.title, 48)}
              </option>
            ))}
          </select>

          {!findingFilter && graph && graph.total_findings > limit && (
            <div className="flex items-center gap-1.5 text-[11px] text-muted">
              <button
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="btn-secondary h-8 px-2.5 text-[11px]"
              >
                Prev
              </button>
              <span className="font-mono tabular-nums">
                {offset + 1}-{Math.min(offset + limit, graph.total_findings)} / {graph.total_findings}
              </span>
              <button
                disabled={offset + limit >= graph.total_findings}
                onClick={() => setOffset(offset + limit)}
                className="btn-secondary h-8 px-2.5 text-[11px]"
              >
                Next
              </button>
            </div>
          )}

          {canEdit && (
            <button onClick={handleRebuild} disabled={rebuilding} className="btn-secondary h-8 text-[12px]">
              <Icons.refresh width={13} height={13} />
              <span>{rebuilding ? "Rebuilding…" : "Rebuild Graph"}</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">
          {error}
        </div>
      )}

      {/* Node Type Filter Strip */}
      {graph && (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => setTypeFilter("all")}
            className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
              typeFilter === "all" ? "bg-accent text-white" : "bg-surface-elevated text-muted hover:text-ink"
            }`}
          >
            All ({graph.nodes.length})
          </button>
          {Object.entries(graph.node_counts).map(([nt, cnt]) => (
            <button
              key={nt}
              onClick={() => setTypeFilter(nt)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
                typeFilter === nt ? "bg-accent text-white" : "bg-surface-elevated text-muted hover:text-ink"
              }`}
            >
              {nt} ({cnt})
            </button>
          ))}
        </div>
      )}

      {/* Unresolved / Missing Evidence Banner */}
      {graph && graph.unresolved_references.length > 0 && (
        <div className="rounded-lg border border-warn/40 bg-warn/10 p-3.5 text-[12px] text-[#e3c878]">
          <div className="font-semibold">Missing / Unresolvable Evidence References Detected</div>
          <p className="mt-0.5 text-[11px] text-[#e3c878]/85">
            No fabricated edges were created for the references below because backing records are absent from the database:
          </p>
          <ul className="mt-2 space-y-1 text-[11px]">
            {graph.unresolved_references.map((u, i) => (
              <li key={i} className="font-mono">
                [{u.source_entity}] doc={u.filename || u.document_id || "unknown"} field={u.field_name || "—"} page={u.page_number ?? "—"} — {u.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Main Split: Interactive SVG Graph + Selected Node Provenance Drawer */}
      {!graph || visibleNodes.length === 0 ? (
        <EmptyState
          title="No graph nodes to display"
          hint="Run document extraction and compliance checks or clear filters to inspect traceability edges."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="overflow-x-auto rounded-lg border border-line bg-[#0f131c] p-3 lg:col-span-8">
            <svg width={layout.svgWidth} height={layout.svgHeight} className="block">
              {/* Column headers */}
              {COLUMN_GROUPS.map((g, idx) => (
                <text
                  key={g.title}
                  x={layout.padX + idx * layout.colWidth + 4}
                  y={24}
                  fill="#94a3b8"
                  fontSize="11"
                  fontWeight="600"
                >
                  {g.title}
                </text>
              ))}

              {/* Edges */}
              {visibleEdges.map((edge) => {
                const s = layout.pos.get(edge.source);
                const t = layout.pos.get(edge.target);
                if (!s || !t) return null;
                const x1 = s.x + 188;
                const y1 = s.y + 24;
                const x2 = t.x;
                const y2 = t.y + 24;
                const midX = (x1 + x2) / 2;
                const active = selectedNodeId === edge.source || selectedNodeId === edge.target;
                const stroke = EDGE_COLOR[edge.edge_type] ?? "#64748b";
                return (
                  <path
                    key={edge.id}
                    d={`M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={active ? 2.2 : 1.1}
                    strokeOpacity={selectedNodeId ? (active ? 0.95 : 0.16) : 0.48}
                    strokeDasharray={edge.evidence_status === "contradicted" ? "5 3" : undefined}
                  />
                );
              })}

              {/* Nodes */}
              {Array.from(layout.pos.values()).map(({ x, y, node, accent }) => {
                const selected = node.id === selectedNodeId;
                const connected = selectedNodeId
                  ? incidentEdges.some((e) => e.source === node.id || e.target === node.id)
                  : true;
                return (
                  <g
                    key={node.id}
                    transform={`translate(${x}, ${y})`}
                    onClick={() => setSelectedNodeId(node.id)}
                    style={{ cursor: "pointer", opacity: selected || connected ? 1 : 0.4 }}
                  >
                    <rect
                      width={188}
                      height={50}
                      rx={8}
                      fill={selected ? "#1f293d" : "#151b28"}
                      stroke={selected ? "#ffffff" : accent}
                      strokeWidth={selected ? 2 : 1.1}
                    />
                    <text x={10} y={18} fill={accent} fontSize="9.5" fontWeight="600">
                      {node.node_type}
                    </text>
                    <text x={10} y={33} fill="#e2e8f0" fontSize="11" fontWeight="500">
                      {truncateLabel(node.label, 24)}
                    </text>
                    {node.subtitle && (
                      <text x={10} y={45} fill="#94a3b8" fontSize="9">
                        {truncateLabel(node.subtitle, 28)}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Provenance Inspector Panel */}
          <div className="rounded-lg border border-line bg-surface p-4 lg:col-span-4">
            {selectedNode ? (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2 border-b border-line pb-3">
                  <div>
                    <span className="font-mono text-[10px] uppercase tracking-wide text-accent">{selectedNode.node_type}</span>
                    <h4 className="mt-0.5 text-[14px] font-semibold text-ink">{selectedNode.label}</h4>
                    {selectedNode.subtitle && <p className="text-[11px] text-muted">{selectedNode.subtitle}</p>}
                  </div>
                  {selectedNode.status && (
                    <span className="rounded bg-surface-elevated px-2 py-0.5 font-mono text-[10px] text-ink ring-1 ring-inset ring-line">
                      {selectedNode.status}
                    </span>
                  )}
                </div>

                {typeof selectedNode.metadata.document_id === "string" && onNavigateEvidence && (
                  <button
                    onClick={() =>
                      onNavigateEvidence(
                        String(selectedNode.metadata.document_id),
                        typeof selectedNode.metadata.page === "number" ? selectedNode.metadata.page : null
                      )
                    }
                    className="btn-secondary w-full justify-center text-[12px]"
                  >
                    <Icons.fileText width={13} height={13} />
                    <span>
                      Inspect Source Document
                      {typeof selectedNode.metadata.page === "number" ? ` (Page ${selectedNode.metadata.page})` : ""}
                    </span>
                  </button>
                )}

                <div>
                  <div className="text-[11px] font-semibold text-ink/80">Connected Relationships ({incidentEdges.length})</div>
                  <div className="mt-1.5 max-h-52 space-y-1.5 overflow-y-auto pr-1">
                    {incidentEdges.map((e) => {
                      const isOutgoing = e.source === selectedNode.id;
                      const peer = nodeById.get(isOutgoing ? e.target : e.source);
                      return (
                        <button
                          key={e.id}
                          onClick={() => peer && setSelectedNodeId(peer.id)}
                          className="w-full rounded border border-line bg-surface-elevated px-2.5 py-1.5 text-left text-[11px] transition-colors hover:border-accent/50"
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-mono text-[10px]" style={{ color: EDGE_COLOR[e.edge_type] ?? "#94a3b8" }}>
                              {isOutgoing ? `→ ${e.edge_type}` : `← ${e.edge_type}`}
                            </span>
                            {e.evidence_status === "contradicted" && (
                              <span className="rounded bg-danger/20 px-1.5 py-0.2 text-[9px] text-danger">CONTRADICTED</span>
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-ink">
                            {peer ? `${peer.node_type}: ${peer.label}` : (isOutgoing ? e.target : e.source)}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <div className="text-[11px] font-semibold text-ink/80">Provenance Metadata</div>
                  <pre className="mt-1.5 max-h-48 overflow-auto rounded bg-[#0f131c] p-2.5 font-mono text-[10px] leading-relaxed text-muted">
                    {JSON.stringify(selectedNode.metadata, null, 2)}
                  </pre>
                </div>
              </div>
            ) : (
              <p className="text-[12px] text-muted">Select any node on the graph to inspect its database provenance and connected links.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
