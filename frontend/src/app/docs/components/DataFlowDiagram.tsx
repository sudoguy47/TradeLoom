"use client";

import React from "react";

export function DataFlowDiagram() {
  return (
    <div className="w-full overflow-x-auto rounded-lg border border-line bg-surface p-4 lg:p-6">
      <div className="min-w-[800px]">
        <svg
          viewBox="0 0 880 340"
          className="w-full h-auto"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <defs>
            <marker
              id="flow-arrow"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 8 5 L 0 9 z" fill="#16a6a0" />
            </marker>
            <marker
              id="flow-arrow-accent"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 8 5 L 0 9 z" fill="#5e6ad2" />
            </marker>
          </defs>

          {/* STAGE 1: INGESTION */}
          <g transform="translate(20, 40)">
            <rect width="105" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="24" cy="24" r="10" fill="rgba(94,106,210,0.2)" stroke="#5e6ad2" strokeWidth="1" />
            <text x="24" y="28" fill="#a8b1f0" fontSize="10" fontWeight="700" textAnchor="middle">1</text>
            <text x="14" y="52" fill="#f7f8f8" fontSize="11" fontWeight="600">Upload & Valid.</text>
            <text x="14" y="70" fill="#9297a1" fontSize="9">LC + Commercial Inv.</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">Packing List / BL</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">MIME & Hash Check</text>
          </g>

          {/* ARROW 1 -> 2 */}
          <path d="M 125 95 L 145 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 2: OCR & SPATIAL */}
          <g transform="translate(145, 40)">
            <rect width="105" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="24" cy="24" r="10" fill="rgba(22,166,160,0.2)" stroke="#16a6a0" strokeWidth="1" />
            <text x="24" y="28" fill="#16a6a0" fontSize="10" fontWeight="700" textAnchor="middle">2</text>
            <text x="14" y="52" fill="#f7f8f8" fontSize="11" fontWeight="600">OCR & Spatial</text>
            <text x="14" y="70" fill="#9297a1" fontSize="9">PyMuPDF Vector</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">RapidOCR Fallback</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">Bounding Box Grid</text>
          </g>

          {/* ARROW 2 -> 3 */}
          <path d="M 250 95 L 270 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 3: CLASSIFY & EXTRACT */}
          <g transform="translate(270, 40)">
            <rect width="105" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="24" cy="24" r="10" fill="rgba(22,166,160,0.2)" stroke="#16a6a0" strokeWidth="1" />
            <text x="24" y="28" fill="#16a6a0" fontSize="10" fontWeight="700" textAnchor="middle">3</text>
            <text x="14" y="52" fill="#f7f8f8" fontSize="11" fontWeight="600">Field Extract</text>
            <text x="14" y="70" fill="#9297a1" fontSize="9">Regex + Layout Heur.</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">Amounts, Dates, Ports</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">Description Matching</text>
          </g>

          {/* ARROW 3 -> 4 */}
          <path d="M 375 95 L 395 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 4: NORMALIZATION */}
          <g transform="translate(395, 40)">
            <rect width="105" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="24" cy="24" r="10" fill="rgba(22,166,160,0.2)" stroke="#16a6a0" strokeWidth="1" />
            <text x="24" y="28" fill="#16a6a0" fontSize="10" fontWeight="700" textAnchor="middle">4</text>
            <text x="14" y="52" fill="#f7f8f8" fontSize="11" fontWeight="600">Normalize</text>
            <text x="14" y="70" fill="#9297a1" fontSize="9">ISO 4217 Currency</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">ISO 8601 Dates</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">Quantity Units (KG/MT)</text>
          </g>

          {/* ARROW 4 -> 5 */}
          <path d="M 500 95 L 520 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 5: DETERMINISTIC UCP 600 */}
          <g transform="translate(520, 30)">
            <rect width="125" height="130" rx="6" fill="#161719" stroke="#36b98a" strokeWidth="1.5" />
            <circle cx="24" cy="24" r="10" fill="rgba(54,185,138,0.2)" stroke="#36b98a" strokeWidth="1" />
            <text x="24" y="28" fill="#36b98a" fontSize="10" fontWeight="700" textAnchor="middle">5</text>
            <text x="14" y="52" fill="#36b98a" fontSize="11" fontWeight="700">DETERMINISTIC</text>
            <text x="14" y="66" fill="#f7f8f8" fontSize="10" fontWeight="600">UCP 600 / ISBP 821</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">• Art 14: Data consistency</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">• Art 18: Invoice match</text>
            <text x="14" y="112" fill="#9297a1" fontSize="9">• Art 20: BL Transport</text>
            <text x="14" y="126" fill="#9297a1" fontSize="9">• 100% Zero Drift Rule</text>
          </g>

          {/* ARROW 5 -> 6 (UPPER PATH: REPORT) */}
          <path d="M 645 95 L 675 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 6: REPORT & AUDIT PERSISTENCE */}
          <g transform="translate(675, 40)">
            <rect width="105" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="24" cy="24" r="10" fill="rgba(22,166,160,0.2)" stroke="#16a6a0" strokeWidth="1" />
            <text x="24" y="28" fill="#16a6a0" fontSize="10" fontWeight="700" textAnchor="middle">6</text>
            <text x="14" y="52" fill="#f7f8f8" fontSize="11" fontWeight="600">Audit Report</text>
            <text x="14" y="70" fill="#9297a1" fontSize="9">PDF & JSON Export</text>
            <text x="14" y="84" fill="#9297a1" fontSize="9">Evidence Coordinates</text>
            <text x="14" y="98" fill="#9297a1" fontSize="9">Status: Review / Comp</text>
          </g>

          {/* ARROW 6 -> 7 */}
          <path d="M 780 95 L 800 95" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#flow-arrow)" />

          {/* STAGE 7: n8n BUSINESS NOTIFICATIONS */}
          <g transform="translate(800, 40)">
            <rect width="65" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <circle cx="20" cy="24" r="10" fill="rgba(215,166,66,0.2)" stroke="#d7a642" strokeWidth="1" />
            <text x="20" y="28" fill="#d7a642" fontSize="10" fontWeight="700" textAnchor="middle">7</text>
            <text x="10" y="52" fill="#f7f8f8" fontSize="10" fontWeight="600">n8n</text>
            <text x="10" y="68" fill="#9297a1" fontSize="9">Webhook</text>
            <text x="10" y="82" fill="#9297a1" fontSize="9">HMAC</text>
            <text x="10" y="96" fill="#9297a1" fontSize="9">Slack / Mail</text>
          </g>

          {/* LOWER PATH: DISCREPANCY DETECTED -> PYDANTIC AI AGENT */}
          <path d="M 582 160 L 582 205" stroke="#eb5757" strokeWidth="1.5" strokeDasharray="3 3" />
          <text x="588" y="185" fill="#eb5757" fontSize="9" fontWeight="600">Discrepancy</text>

          <g transform="translate(470, 205)">
            <rect width="225" height="100" rx="8" fill="#121316" stroke="#5e6ad2" strokeWidth="1.5" />
            <rect x="12" y="10" width="201" height="22" rx="4" fill="rgba(94,106,210,0.15)" />
            <text x="112" y="25" fill="#a8b1f0" fontSize="10" fontWeight="700" textAnchor="middle">
              PYDANTIC AI INVESTIGATION AGENT
            </text>
            <text x="16" y="48" fill="#f7f8f8" fontSize="10" fontWeight="500">
              • Tool: search_regulatory_references (RAG chunk lookup)
            </text>
            <text x="16" y="64" fill="#f7f8f8" fontSize="10" fontWeight="500">
              • Tool: query_document_field_evidence (Physical doc grounding)
            </text>
            <text x="16" y="80" fill="#9297a1" fontSize="9">
              Outputs validated DiscrepancyInvestigationResponse schema.
            </text>
          </g>

          {/* AGENT -> AUDIT REPORT FEEDBACK */}
          <path d="M 695 255 L 727 255 L 727 150" stroke="#5e6ad2" strokeWidth="1.5" strokeDasharray="3 3" markerEnd="url(#flow-arrow-accent)" />
          <text x="735" y="200" fill="#a8b1f0" fontSize="9" fontWeight="600">Grounded Diagnostic</text>
        </svg>
      </div>
      <p className="mt-3 text-center text-[11px] text-muted">
        Figure 2: 7-Stage End-to-End Processing Workflow. Note strict architectural separation: Deterministic rules govern compliance decisions; Pydantic AI investigates root causes and retrieves verified regulatory citations.
      </p>
    </div>
  );
}