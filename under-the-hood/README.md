# TradeLoom — Under the Hood

Interactive, bilingual (Bangla + English technical terminology) technical architecture explorer for **TradeLoom**, strictly verified against the actual repository source code.

## Isolation Guarantee

- Completely standalone inside `under-the-hood/`
- **Zero external dependencies** (`npm install` not required)
- **Zero modifications** to the existing `frontend/`, `backend/`, or database files
- **Read-only simulation** — never executes real document processing or mutates any database

## Launch Commands

Run from the TradeLoom repository root (`d:\Linux\Projects\TradeLoom-main\TradeLoom-main`):

### Option 1 — Node.js (Recommended)
```bash
node under-the-hood/server.mjs
```

### Option 2 — Python 3
```bash
python under-the-hood/serve.py
```

Open the printed URL (default):
- **http://localhost:5175**

If port `5175` is unavailable, the launcher automatically binds the next available port (`5176+`) and prints the exact URL. You can also override the port with `PORT=5180 node under-the-hood/server.mjs`.

## Interactive Sections Included

1. **System Overview** — Clickable animated topology with 8-point bilingual explanations
2. **Document Processing Pipeline** — 10-stage verified sequence + 7 trade document schemas
3. **OCR Deep Dive** — PyMuPDF (`<40` chars), OpenCV Deskew + LAB CLAHE, RapidOCR-ONNXRuntime & interactive scanned invoice bounding-box explorer
4. **Trade Compliance Rule Engine** — 7-document LC relationship graph, interactive live rule evaluator & full catalog of all 22 UCP 600 / ISBP 821 rules + 2 structural checks
5. **AI Investigation & RAG** — Dual-Brain architecture, PydanticAI vs ModelGateway stacks, 5-layer Independent Verification Pipeline, deterministic TF-IDF + RapidFuzz RAG & offline provider status
6. **Database & Data Lineage** — All 41 SQLAlchemy models across 7 domains + interactive 8-step data lifecycle
7. **Backend API Architecture** — Filterable explorer across all 17 router groups (118 HTTP endpoints + 2 MCP mounts)
8. **MCP & Automation** — 23 MCP tools, 8 read-only resources, outbound MCP client, opt-in Temporal & n8n/SMTP webhooks, and planned stubs
9. **Security Architecture** — 5-layer defense-in-depth flow + honest implemented vs partial controls ledger
10. **Technology Stack Explorer** — Full trade-off and codebase location inventory
11. **Complete End-to-End Simulation** — Animated **Run Document Journey** across 3 illustrative scenarios
12. **Presentation Mode** — Full-screen 3–5 minute technical deck with timer and speaker notes

## Presentation Mode Keyboard Shortcuts

- `P` — Open Presentation Mode
- `→` or `Space` — Next slide
- `←` — Previous slide
- `N` — Toggle Bangla + English Speaker Notes
- `Esc` — Exit Presentation Mode
