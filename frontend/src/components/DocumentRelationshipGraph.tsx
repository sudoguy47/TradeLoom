"use client";

import { useMemo } from "react";
import type { AuditDocument, Finding } from "@/lib/types";

export interface ExtractionSummary {
  extracted: number;
  verified: number;
}

const TYPE_LABEL: Record<string, string> = {
  lc: "Letter of Credit",
  commercial_invoice: "Commercial Invoice",
  packing_list: "Packing List",
  bill_of_lading: "Bill of Lading",
  certificate_of_origin: "Certificate of Origin",
  insurance_certificate: "Insurance Certificate",
  inspection_certificate: "Inspection Certificate",
  other: "Other Document",
};

function statusColor(doc: AuditDocument): { fill: string; label: string } {
  if (doc.status === "failed") return { fill: "#eb5757", label: "Failed" };
  if (doc.status === "processing" || doc.status === "uploaded") return { fill: "#70a5eb", label: "Processing" };
  if (doc.classification_status === "needs_review") return { fill: "#d7a642", label: "Confirm type" };
  return { fill: "#4cb782", label: "Processed" };
}

function truncate(s: string, n: number) {
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

/**
 * Radial relationship map: the LC sits at the center; every supporting
 * document is a connected satellite. Field verification, processing status
 * and finding counts are encoded per node. Clicking a node opens the document.
 */
export function DocumentRelationshipGraph({
  documents,
  findings,
  extraction,
  focusedId,
  onSelect,
}: {
  documents: AuditDocument[];
  findings: Finding[];
  extraction: Record<string, ExtractionSummary>;
  focusedId?: string | null;
  onSelect: (documentId: string) => void;
}) {
  const lc = documents.find((d) => d.document_type === "lc") ?? null;
  const satellites = documents.filter((d) => d !== lc);

  const width = 980;
  const height = 540;
  const cx = width / 2;
  const cy = height / 2;
  const rx = 330;
  const ry = 165;

  const positions = useMemo(
    () =>
      satellites.map((_, i) => {
        const angle = (2 * Math.PI * i) / Math.max(satellites.length, 1) - Math.PI / 2;
        return { x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) };
      }),
    [satellites.length, cx, cy]
  );

  const discrepancyCount = (docId: string) =>
    findings.filter((f) => (f.related_documents ?? []).some((rd) => rd.document_id === docId)).length;

  const nodeW = 200;
  const nodeH = 84;

  const renderNode = (doc: AuditDocument, x: number, y: number, isLc: boolean) => {
    const status = statusColor(doc);
    const stats = extraction[doc.id];
    const disc = discrepancyCount(doc.id);
    const isFocused = focusedId === doc.id;
    const nx = x - nodeW / 2;
    const ny = y - nodeH / 2;
    return (
      <g
        key={doc.id}
        role="button"
        tabIndex={0}
        aria-label={`${TYPE_LABEL[doc.document_type] ?? doc.document_type}: ${doc.original_filename}. ${status.label}. ${disc} related finding${disc === 1 ? "" : "s"}. Activate to open.`}
        onClick={() => onSelect(doc.id)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(doc.id); } }}
        className="cursor-pointer outline-none"
        style={{ transition: "opacity 140ms cubic-bezier(0.25,0.46,0.45,0.94)" }}
      >
        <rect
          x={nx} y={ny} width={nodeW} height={nodeH} rx={10}
          fill={isLc ? "#161719" : "#0f1011"}
          stroke={isFocused ? "#5e6ad2" : isLc ? "#5e6ad2" : "rgba(255,255,255,0.14)"}
          strokeWidth={isLc || isFocused ? 1.5 : 1}
        />
        {/* Status dot */}
        <circle cx={nx + 16} cy={ny + 18} r={4.5} fill={status.fill} />
        <text x={nx + 28} y={ny + 22} fill={isLc ? "#a8b1f0" : "#f7f8f8"} fontSize={11.5} fontWeight={600} fontFamily="Inter, ui-sans-serif, system-ui, sans-serif">
          {truncate(TYPE_LABEL[doc.document_type] ?? doc.document_type, 26)}
        </text>
        <text x={nx + 12} y={ny + 40} fill="#9297a1" fontSize={10} fontFamily="'Berkeley Mono', SFMono-Regular, Consolas, monospace">
          {truncate(doc.original_filename, 30)}
        </text>
        <text x={nx + 12} y={ny + 58} fill="#9297a1" fontSize={10} fontFamily="Inter, ui-sans-serif, system-ui, sans-serif">
          {stats ? `${stats.verified}/${stats.extracted} fields verified` : "Fields not extracted"}
        </text>
        {disc > 0 && (
          <g>
            <rect x={nx + nodeW - 34} y={ny + nodeH - 22} width={22} height={16} rx={8} fill="rgba(235,87,87,0.18)" stroke="rgba(235,87,87,0.4)" strokeWidth={1} />
            <text x={nx + nodeW - 23} y={ny + nodeH - 10.5} fill="#f0a3a3" fontSize={10} fontWeight={600} textAnchor="middle" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif">
              {disc}
            </text>
          </g>
        )}
      </g>
    );
  };

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="group" aria-label="Document relationship map">
        {/* Edges from LC to satellites */}
        {lc && satellites.map((_, i) => {
          const p = positions[i];
          return (
            <g key={`edge-${i}`}>
              <line x1={cx} y1={cy} x2={p.x} y2={p.y} stroke="rgba(255,255,255,0.12)" strokeWidth={1.25} strokeDasharray="3 4" />
              <circle cx={(cx + p.x) / 2} cy={(cy + p.y) / 2} r={2} fill="rgba(255,255,255,0.18)" />
            </g>
          );
        })}

        {lc ? (
          renderNode(lc, cx, cy, true)
        ) : (
          <g>
            <rect x={cx - 110} y={cy - 32} width={220} height={64} rx={10} fill="none" stroke="#d7a642" strokeDasharray="4 4" />
            <text x={cx} y={cy + 1} fill="#e3c878" fontSize={11.5} fontWeight={600} textAnchor="middle" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif">Letter of Credit missing</text>
            <text x={cx} y={cy + 18} fill="#9297a1" fontSize={10} textAnchor="middle" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif">Upload the LC as the anchor document</text>
          </g>
        )}

        {satellites.map((doc, i) => renderNode(doc, positions[i].x, positions[i].y, false))}
      </svg>

      {/* Legend */}
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-muted">
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-ok" aria-hidden="true" />Processed</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-info" aria-hidden="true" />Processing</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-warn" aria-hidden="true" />Confirm type</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-danger" aria-hidden="true" />Failed</span>
        <span className="ml-auto flex items-center gap-1.5"><span className="inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-danger/20 px-1 text-[9px] font-semibold text-[#f0a3a3]">n</span> related findings · click a document to open</span>
      </div>
    </div>
  );
}
