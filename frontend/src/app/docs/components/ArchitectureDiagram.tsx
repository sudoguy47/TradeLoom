"use client";

import React from "react";

export function ArchitectureDiagram() {
  return (
    <div className="w-full overflow-x-auto rounded-lg border border-line bg-surface p-4 lg:p-6">
      <div className="min-w-[840px]">
        <svg
          viewBox="0 0 920 480"
          className="w-full h-auto"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <defs>
            <linearGradient id="grad-accent" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#5e6ad2" stopOpacity="0.8" />
              <stop offset="100%" stopColor="#16a6a0" stopOpacity="0.8" />
            </linearGradient>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 8 5 L 0 9 z" fill="#5e6ad2" />
            </marker>
            <marker
              id="arrow-teal"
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
              id="arrow-green"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 8 5 L 0 9 z" fill="#36b98a" />
            </marker>
          </defs>

          {/* Background grid markings */}
          <g stroke="rgba(255,255,255,0.03)" strokeWidth="1">
            <line x1="40" y1="0" x2="40" y2="480" />
            <line x1="260" y1="0" x2="260" y2="480" />
            <line x1="480" y1="0" x2="480" y2="480" />
            <line x1="700" y1="0" x2="700" y2="480" />
          </g>

          {/* LAYER 1: CLIENT PRESENTATION */}
          <g transform="translate(30, 40)">
            <rect width="180" height="390" rx="8" fill="#121316" stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
            <rect x="12" y="14" width="156" height="26" rx="4" fill="rgba(94, 106, 210, 0.12)" stroke="#5e6ad2" strokeWidth="1" />
            <text x="90" y="31" fill="#a8b1f0" fontSize="11" fontWeight="600" textAnchor="middle" letterSpacing="0.05em">CLIENT LAYER</text>

            {/* Next.js box */}
            <rect x="16" y="56" width="148" height="90" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="78" fill="#f7f8f8" fontSize="13" fontWeight="600">Next.js 14 App Router</text>
            <text x="28" y="98" fill="#9297a1" fontSize="10">Linear Precision Craft</text>
            <text x="28" y="114" fill="#9297a1" fontSize="10">Tabular Metrics & Charts</text>
            <text x="28" y="130" fill="#9297a1" fontSize="10">Real-time Telemetry</text>

            {/* Auditor Webhook / App */}
            <rect x="16" y="160" width="148" height="74" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="182" fill="#f7f8f8" fontSize="12" fontWeight="600">Document Examiner</text>
            <text x="28" y="200" fill="#9297a1" fontSize="10">Human-in-the-Loop Review</text>
            <text x="28" y="216" fill="#9297a1" fontSize="10">Split-Screen PDF BBoxes</text>

            {/* Live /docs Portal */}
            <rect x="16" y="248" width="148" height="74" rx="6" fill="#161719" stroke="rgba(94,106,210,0.4)" strokeWidth="1" />
            <text x="28" y="270" fill="#a8b1f0" fontSize="12" fontWeight="600">/docs Live Portal</text>
            <text x="28" y="288" fill="#9297a1" fontSize="10">YC Pitch Deck & Whitepaper</text>
            <text x="28" y="304" fill="#9297a1" fontSize="10">Admin Visibility Scheduler</text>
          </g>

          {/* CONNECTOR 1 -> 2 */}
          <path d="M 210 100 L 250 100" stroke="#5e6ad2" strokeWidth="1.5" markerEnd="url(#arrow)" />
          <path d="M 210 285 L 250 285" stroke="#5e6ad2" strokeWidth="1.5" markerEnd="url(#arrow)" />

          {/* LAYER 2: API GATEWAY & FASTAPI */}
          <g transform="translate(250, 40)">
            <rect width="190" height="390" rx="8" fill="#121316" stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
            <rect x="12" y="14" width="166" height="26" rx="4" fill="rgba(22, 166, 160, 0.12)" stroke="#16a6a0" strokeWidth="1" />
            <text x="95" y="31" fill="#16a6a0" fontSize="11" fontWeight="600" textAnchor="middle" letterSpacing="0.05em">API & SECURITY GATEWAY</text>

            <rect x="16" y="56" width="158" height="110" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="78" fill="#f7f8f8" fontSize="13" fontWeight="600">FastAPI 0.115 Core</text>
            <text x="28" y="98" fill="#9297a1" fontSize="10">• Pydantic v2 Type Safety</text>
            <text x="28" y="114" fill="#9297a1" fontSize="10">• Multi-tenant 5-Tier RBAC</text>
            <text x="28" y="130" fill="#9297a1" fontSize="10">• Fernet Key Encryption</text>
            <text x="28" y="146" fill="#9297a1" fontSize="10">• Correlation ID Logging</text>

            <rect x="16" y="180" width="158" height="96" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="202" fill="#f7f8f8" fontSize="12" fontWeight="600">Temporal Workflow Hub</text>
            <text x="28" y="222" fill="#9297a1" fontSize="10">• Durable Orchestrator</text>
            <text x="28" y="238" fill="#9297a1" fontSize="10">• 7 Resilient Stages</text>
            <text x="28" y="254" fill="#9297a1" fontSize="10">• Automated Resumption</text>

            <rect x="16" y="290" width="158" height="84" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="312" fill="#f7f8f8" fontSize="12" fontWeight="600">Audit & Telemetry Router</text>
            <text x="28" y="332" fill="#9297a1" fontSize="10">• Real-time Metrics</text>
            <text x="28" y="348" fill="#9297a1" fontSize="10">• Scheduled Access Guard</text>
          </g>

          {/* CONNECTOR 2 -> 3 */}
          <path d="M 440 100 L 480 100" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#arrow-teal)" />
          <path d="M 440 228 L 480 228" stroke="#16a6a0" strokeWidth="1.5" markerEnd="url(#arrow-teal)" />

          {/* LAYER 3: DUAL EXECUTION ENGINES */}
          <g transform="translate(480, 40)">
            <rect width="210" height="390" rx="8" fill="#121316" stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
            <rect x="12" y="14" width="186" height="26" rx="4" fill="rgba(54, 185, 138, 0.12)" stroke="#36b98a" strokeWidth="1" />
            <text x="105" y="31" fill="#36b98a" fontSize="11" fontWeight="600" textAnchor="middle" letterSpacing="0.05em">PROCESSING ENGINES</text>

            {/* OCR Engine */}
            <rect x="16" y="56" width="178" height="80" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="28" y="78" fill="#f7f8f8" fontSize="12" fontWeight="600">PyMuPDF & RapidOCR</text>
            <text x="28" y="98" fill="#9297a1" fontSize="10">• Spatial Bounding Boxes</text>
            <text x="28" y="114" fill="#9297a1" fontSize="10">• 1.18s/page CPU OCR</text>

            {/* Deterministic Verification Engine */}
            <rect x="16" y="148" width="178" height="110" rx="6" fill="#161719" stroke="rgba(54,185,138,0.5)" strokeWidth="1.5" />
            <text x="28" y="170" fill="#36b98a" fontSize="12" fontWeight="700">DETERMINISTIC ENGINE</text>
            <text x="28" y="188" fill="#f7f8f8" fontSize="11" fontWeight="500">Sole Compliance Authority</text>
            <text x="28" y="206" fill="#9297a1" fontSize="10">• Pure Python Rule Logic</text>
            <text x="28" y="222" fill="#9297a1" fontSize="10">• UCP 600 Art 14, 18, 20, 28</text>
            <text x="28" y="238" fill="#9297a1" fontSize="10">• ISBP 821 Paragraphs</text>

            {/* Pydantic AI Investigation Agent */}
            <rect x="16" y="270" width="178" height="106" rx="6" fill="#161719" stroke="rgba(94,106,210,0.5)" strokeWidth="1.5" />
            <text x="28" y="292" fill="#a8b1f0" fontSize="12" fontWeight="700">PYDANTIC AI AGENT</text>
            <text x="28" y="310" fill="#f7f8f8" fontSize="11" fontWeight="500">Discrepancy Investigator</text>
            <text x="28" y="328" fill="#9297a1" fontSize="10">• Evidence Cross-Check Tool</text>
            <text x="28" y="344" fill="#9297a1" fontSize="10">• Regulatory RAG Chunk Tool</text>
            <text x="28" y="360" fill="#9297a1" fontSize="10">• Zero-Hallucination Schema</text>
          </g>

          {/* CONNECTOR 3 -> 4 */}
          <path d="M 690 195 L 725 195" stroke="#36b98a" strokeWidth="1.5" markerEnd="url(#arrow-green)" />
          <path d="M 690 323 L 725 323" stroke="#5e6ad2" strokeWidth="1.5" markerEnd="url(#arrow)" />

          {/* LAYER 4: DATA, RAG & INTEGRATIONS */}
          <g transform="translate(725, 40)">
            <rect width="165" height="390" rx="8" fill="#121316" stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
            <rect x="12" y="14" width="141" height="26" rx="4" fill="rgba(215, 166, 66, 0.12)" stroke="#d7a642" strokeWidth="1" />
            <text x="82" y="31" fill="#d7a642" fontSize="11" fontWeight="600" textAnchor="middle" letterSpacing="0.05em">DATA & INTEGRATION</text>

            {/* Relational DB */}
            <rect x="14" y="56" width="137" height="96" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="24" y="78" fill="#f7f8f8" fontSize="12" fontWeight="600">SQL Database</text>
            <text x="24" y="98" fill="#9297a1" fontSize="10">SQLite / PostgreSQL</text>
            <text x="24" y="114" fill="#9297a1" fontSize="10">Immutable Findings</text>
            <text x="24" y="130" fill="#9297a1" fontSize="10">Audit History Log</text>

            {/* Regulatory RAG Index */}
            <rect x="14" y="164" width="137" height="96" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="24" y="186" fill="#f7f8f8" fontSize="12" fontWeight="600">Compliance RAG</text>
            <text x="24" y="206" fill="#9297a1" fontSize="10">UCP 600 Vector Store</text>
            <text x="24" y="222" fill="#9297a1" fontSize="10">ISBP 821 Corpus</text>
            <text x="24" y="238" fill="#9297a1" fontSize="10">Verifiable Chunk IDs</text>

            {/* n8n Webhook Dispatch */}
            <rect x="14" y="272" width="137" height="102" rx="6" fill="#161719" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
            <text x="24" y="294" fill="#f7f8f8" fontSize="12" fontWeight="600">n8n Automation</text>
            <text x="24" y="314" fill="#9297a1" fontSize="10">HMAC-SHA256 Sign</text>
            <text x="24" y="330" fill="#9297a1" fontSize="10">Email / Slack / SMS</text>
            <text x="24" y="346" fill="#9297a1" fontSize="10">Delivery Retries</text>
          </g>
        </svg>
      </div>
      <p className="mt-3 text-center text-[11px] text-muted">
        Figure 1: High-level distributed architecture displaying decoupled presentation, API security gateway, deterministic compliance verification, Pydantic AI discrepancy investigation, and resilient external integrations.
      </p>
    </div>
  );
}