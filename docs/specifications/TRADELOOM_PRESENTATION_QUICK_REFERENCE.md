# TRADELOOM — HACKATHON PRESENTATION QUICK REFERENCE GUIDE

**Target Document:** Quick Reference for 3-Minute Video Submission & Live Judging Q&A  
**Platform:** TradeLoom — AI-Assisted UCP 600 / ISBP 821 Trade Finance Document Intelligence  
**Author:** Principal System Architect & Hackathon Technical Coach  
**Date:** November 20, 2026  

---

## 1. WHAT TRADELOOM DOES (THE ELEVATOR PITCH)

> **TradeLoom is an AI-assisted trade finance document intelligence platform that audits multi-document commercial presentations (Letters of Credit, Invoices, Bills of Lading, Packing Lists, Certificates) in under 30 seconds strictly under ICC UCP 600 and ISBP 821 international banking standards.**

It replaces 3 to 5 business days of manual bank document checking with instantaneous, mathematically exact cross-document verification and evidence-backed AI discrepancy investigation.

---

## 2. THE PROBLEM IT SOLVES

- **The \$32 Trillion Trade Bottleneck:** International merchandise trade depends on documentary credits (Letters of Credit) to guarantee cross-border payments.
- **65% to 75% First-Presentation Discrepancy Rate:** Approximately 7 out of 10 trade presentations contain errors when first presented to banks.
- **Costly Banking Penalties & Demurrage:** Discrepancies trap trade liquidity, cause costly document amendment fees (\$50–\$150/set), and trigger port cargo demurrage and container detention penalties.
- **Bangladesh RMG Impact:** In Bangladesh (world's 2nd largest garment exporter), textile mills and apparel exporters lose tens of millions annually due to delayed payments and rejected presentations.

---

## 3. TARGET USERS

1. **Commercial Trade Banks (Trade Operations Hubs):** Issuing, advising, and confirming banks examining presentations under UCP 600.
2. **Exporters & Commodity Trading Desks:** Apparel manufacturers, textile mills, agricultural exporters preparing presentations.
3. **Freight Forwarders & Transport Carriers:** Issuing Ocean Bills of Lading and multimodal transport receipts.
4. **Inspection Agencies & Surveyors:** (e.g. SGS, Bureau Veritas) issuing conformity and inspection certificates.

---

## 4. COMPLETE ARCHITECTURE IN ONE DIAGRAM

```mermaid
flowchart TD
    subgraph INTAKE["1. Document Ingestion"]
        A["Trade PDFs Upload<br/>(LC, Invoice, PL, B/L, COO, Insurance, Inspection)"]
        B["PDFReader<br/>PyMuPDF (309ms/page)<br/>Scanned Check (<40 chars)"]
        C["OpenCV Preprocessor<br/>Otsu Deskew & CLAHE Contrast"]
        D["RapidOCR-ONNX Engine<br/>CPU Inference (4.17s/page)"]
        A --> B
        B -- "Scanned" --> C --> D --> E["Dispatcher: 7 Typed Extractors + SWIFT MT700"]
        B -- "Digital" --> E
    end

    subgraph DETERMINISTIC["2. Deterministic Verification Authority (Sole Legal Truth)"]
        F["Normalization Layer<br/>RapidFuzz + Python Decimal Math"]
        G["Verification Engine<br/>22 Registered UCP 600 & ISBP 821 Rules"]
        H["Relational Comparison Matrix<br/>Tolerances, Dates, Arithmetic, Claused B/L, Insurance 110%"]
        E --> F --> G --> H
    end

    subgraph AI_INVESTIGATION["3. Forensic AI Investigation Layer"]
        I["Discrepancy Findings Raised<br/>(Critical, High, Medium, Low)"]
        J["Pydantic AI Investigation Agent<br/>(Dynamic Tool Calling)"]
        K["Statutory RAG Corpus<br/>(Hybrid BM25 + Dense TF-IDF Matrix)"]
        L["Anti-Hallucination Validator<br/>(Grounding Check against physical DB records)"]
        H --> I --> J
        J <--> K
        J --> L --> M["FindingInvestigation Record<br/>Explanation, Page Evidence, Review Actions"]
    end

    subgraph OUTPUTS["4. Output & Integration Layer"]
        N["Next.js 14 Web Workspace<br/>(7-Tab Linear Precision UI)"]
        O["ReportLab PDF Engine<br/>(Official Banking Audit Report)"]
        P["Model Context Protocol (MCP)<br/>(/mcp Streamable HTTP & SSE)"]
        Q["n8n Webhook Notifications<br/>(HMAC-SHA256 Authenticated Alerts)"]
        M --> N
        H --> O
        H --> P
        I --> Q
    end
```

---

## 5. MAIN TECHNOLOGY STACK

- **Frontend:** Next.js 14 (App Router), React 18, Tailwind CSS, Recharts (Linear Precision Obsidian Dark theme).
- **Desktop:** Standalone Windows Tkinter GUI (`tradeloom_native_gui.py`) bundled via PyInstaller (100% offline).
- **Backend:** FastAPI, Python 3.12/3.14, SQLAlchemy 2.0, Alembic migrations, Uvicorn ASGI.
- **Document AI:** PyMuPDF (fitz), RapidOCR-ONNXRuntime, OpenCV (`cv2`), RapidFuzz.
- **Verification Engine:** Pure Python with arbitrary-precision `Decimal` arithmetic.
- **AI Investigation:** Pydantic AI (`pydantic-ai` v2.71+), OpenAI / Gemini / Claude / DeepSeek / Ollama.
- **RAG Subsystem:** Contextual Semantic Chunker, Hybrid Lexical BM25 + Dense TF-IDF Cosine Similarity Matrix.
- **Protocol & Integration:** Model Context Protocol SDK (`mcp` v2.3.0), Temporal.io SDK, n8n HMAC Webhooks.
- **Security:** Fernet symmetric encryption for tenant AI keys, PBKDF2 (200k iterations), PyJWT, 5-tier RBAC.

---

## 6. ACTUAL AI WORKFLOW: HOW AI IS USED

AI is strictly utilized as a **forensic investigator**, never as a compliance decider:
1. **Unstructured Extraction:** When digital text is absent, RapidOCR extracts characters; typed extractors parse structured fields with Pydantic validation.
2. **Deterministic Trigger:** The deterministic rule engine evaluates 22 rules. When a discrepancy is detected (e.g. Late Shipment or Currency Mismatch), a `Finding` is generated.
3. **Forensic Investigation:** The examiner clicks *"Investigate with AI"*. Pydantic AI triggers tools to inspect physical document evidence and search the statutory RAG corpus.
4. **Anti-Hallucination Gate:** `validator.py` checks that every cited document ID, field, and UCP article genuinely exists in the database. If unverified, the investigation is marked `is_conclusive = False` with `uncertainty_notes`.

---

## 7. DETERMINISTIC VS AI: THE CORE DISTINCTION

| Feature | Deterministic Verification Engine | AI / Large Language Models |
|---|---|---|
| **What it executes** | Mathematical checks, tolerances, date ranges | Explanations, text extraction, review recommendations |
| **Technology** | Pure Python code with `Decimal` precision | Transformer neural networks (OpenAI, Gemini, Claude) |
| **Legal Authority** | **100% Sole Legal Compliance Authority** | **Zero Authority (Advisory / Diagnostic Only)** |
| **Hallucination Risk**| **0.0% (Zero Hallucination by Construction)**| Moderate (Guarded by deterministic validator) |
| **Speed** | $< 50\text{ ms}$ for all 22 rules | $1,200\text{ ms} - 4,500\text{ ms}$ per LLM call |

---

## 8. FIVE STRONGEST TECHNICAL DIFFERENTIATORS

1. **The Dual-Brain Architecture:** Unlike naive generative AI wrappers that delegate financial compliance to LLMs, TradeLoom enforces mathematical determinism for compliance while reserving AI for explanatory forensics.
2. **Zero-GPU, Lightweight Offline OCR:** Uses PyMuPDF (309ms/page) and an ONNX-runtime CPU OCR engine (~15MB model footprint) with OpenCV CLAHE deskewing, running air-gapped without external dependencies.
3. **Evidence-Grounded Pydantic AI Agent:** Discrepancy investigations must match physical page numbers and database records; ungrounded hallucinations are automatically marked inconclusive.
4. **Native Model Context Protocol (MCP) Server:** Implements official Python MCP SDK v2.3.0 over Streamable HTTP and SSE, allowing Claude Desktop and Cursor to query trade presentations natively.
5. **Air-Gapped Dual-Form Deployment:** In addition to modern Next.js 14 web SaaS, ships a standalone 132MB Windows desktop executable (`TradeLoom-UCP600.exe`) with zero web or Node.js runtime dependencies.

---

## 9. TEN IMPORTANT TECHNICAL TERMS (SIMPLE BANGLA)

1. **OCR (Optical Character Recognition):** ছবি বা স্ক্যান করা কাগজের লেখা কম্পিউটার দিয়ে পড়ে ডিজিটাল টেক্সটে রূপান্তর করার প্রযুক্তি।
2. **Deterministic Verification:** এমন প্রোগ্রাম যা কোনো আন্দাজ বা ভাগ্যের ওপর নির্ভর করে না; একই তথ্য দিলে প্রতিবার ১০০% নিখুঁত ও অপরিবর্তনীয় ফলাফল দেয়।
3. **LLM (Large Language Model):** বিশাল পরিমাণ টেক্সট দিয়ে প্রশিক্ষিত কৃত্রিম বুদ্ধিমত্তা মডেল যা মানুষের মতো ভাষা বুঝতে, বিশ্লেষণ করতে এবং প্রশ্নের উত্তর তৈরি করতে পারে।
4. **RAG (Retrieval-Augmented Generation):** এআইকে আন্দাজে উত্তর না দিয়ে, নির্দিষ্ট অফিশিয়াল আইনের বই বা ডাটাবেজ থেকে সঠিক অনুচ্ছেদ খুঁজে এনে সেই রেফারেন্সসহ উত্তর তৈরি করার কৌশল।
5. **Pydantic AI:** পাইথনের একটি আধুনিক এআই ফ্রেমওয়ার্ক যা নিশ্চিত করে এআই-এর আউটপুট যেন সবসময় নির্দিষ্ট ডেটা টাইপ, কঠোর নিয়ম ও প্রমাণের মধ্যে থাকে।
6. **Model Context Protocol (MCP):** একটি নতুন ওপেন স্ট্যান্ডার্ড প্রটোকল যার মাধ্যমে বাইরের যেকোনো এআই ক্লায়েন্ট (যেমন Claude Desktop) সরাসরি TradeLoom-এর ডেটা ও টুল ব্যবহার করতে পারে।
7. **UCP 600 & ISBP 821:** আন্তর্জাতিক বাণিজ্যে ব্যাংকগুলোর জন্য ডকুমেন্ট যাচাই করার অফিশিয়াল বিশ্বজনীন আন্তর্জাতিক আইন ও গাইডলাইন।
8. **Data Normalization:** বিভিন্ন ডকুমেন্টে বিভিন্ন স্টাইলে লেখা তথ্যগুলোকে (যেমন তারিখ বা টাকার পরিমাণ) একটি স্ট্যান্ডার্ড ফরম্যাটে নিয়ে আসা যাতে তুলনা করা যায়।
9. **Multi-Tenancy & RBAC:** একই সফটওয়্যার বিভিন্ন কোম্পানি আলাদাভাবে নিরাপদে ব্যবহার করা, যাতে এক কোম্পানির ডেটা অন্য কোম্পানি দেখতে না পারে এবং ইউজারের পদ অনুযায়ী ক্ষমতা ভাগ করা।
10. **Temporal Orchestration:** জটিল ও দীর্ঘমেয়াদী সফটওয়্যার কাজগুলোকে ধাপে ধাপে স্বয়ংক্রিয়ভাবে পরিচালনা করার সিস্টেম, যা সার্ভার রিস্টার্ট হলেও কোনো কাজ হারায় না।

---

## 10. BEST DEMO SEQUENCE (1:00 TO 2:00 MINUTE WALKTHROUGH)

1. **Step 1: Document Upload & Extraction (15 seconds)**  
   *Open:* `/audits/{id}?tab=documents`  
   *Show:* 6 uploaded trade PDFs (LC, Invoice, Packing List, B/L, COO, Inspection). Switch to **Extraction Tab** showing extracted fields, confidence bars, and page numbers.  
   *Say:* *"TradeLoom ingests multi-document presentations, extracting structured fields via native PyMuPDF and RapidOCR."*

2. **Step 2: Relational Graph & Comparison Matrix (15 seconds)**  
   *Open:* Overview Tab $\to$ click **Comparison Tab**  
   *Show:* The SVG Document Relationship Graph, followed by the side-by-side comparison matrix matching amounts, tolerances, and dates.  
   *Say:* *"Our deterministic engine executes 22 UCP 600 rules using exact Decimal arithmetic, evaluating 5% tolerances under Article 30(b)."*

3. **Step 3: Findings & AI Discrepancy Investigation (20 seconds)**  
   *Open:* **Findings Tab** $\to$ click a Critical discrepancy (e.g. *Late Shipment SHP-002*)  
   *Show:* Click **"Investigate with AI"**. The Pydantic AI drawer slides open with grounded root cause, physical B/L page evidence, and UCP 600 Article 20 statutory citations.  
   *Say:* *"Here, our Pydantic AI agent investigates why the bill of lading was late, cross-examining evidence with zero hallucination."*

4. **Step 4: Official Audit Report (10 seconds)**  
   *Open:* **Report Tab** $\to$ click "Download PDF Report"  
   *Show:* Formatted ReportLab PDF report complete with legal disclaimers, discrepancy summaries, and evidence provenance tables.  
   *Say:* *"In under 30 seconds, TradeLoom compiles a verifiable banking compliance report ready for presentation."*

---

## 11. FIVE THINGS THE DEVELOPER MUST UNDERSTAND BEFORE PRESENTING

1. **The LLM does NOT make pass/fail compliance decisions:** If a judge asks *"What model decides if an invoice passes?"*, answer: *"None! All 22 compliance evaluations are executed deterministically in pure Python using Decimal arithmetic. The LLM is used strictly for post-audit forensic diagnostics."*
2. **TradeLoom runs 100% offline:** The platform does not require an OpenAI or Gemini API key to audit presentations. The core rule engine, PyMuPDF, OpenCV, RapidOCR, and ReportLab run completely offline.
3. **RapidOCR CPU speed is ~4 seconds/page, NOT sub-second:** Do not claim OCR runs in 100 milliseconds. PyMuPDF digital vector extraction runs in 309ms, while RapidOCR CPU image inference takes ~4.17s per page.
4. **Pydantic AI has anti-hallucination gates:** Every evidence item and UCP article cited by the agent is cross-checked against database records. If unverified, the investigation is marked inconclusive.
5. **MCP is a protocol, not an AI model:** TradeLoom implements an official Model Context Protocol server exposing tools and resources to external AI assistants like Claude Desktop.

---

## 12. CLAIMS THAT MUST NOT BE MADE (UNSUPPORTED CLAIMS)

- ❌ **DO NOT CLAIM:** *"Our OCR runs in sub-seconds on CPU."* (Empirical benchmark is 4.17s/page for scanned images).
- ❌ **DO NOT CLAIM:** *"TradeLoom implements all 39 Articles of UCP 600."* (It implements the core operational subset of 14 articles and 22 rules).
- ❌ **DO NOT CLAIM:** *"Our AI model has a 99.9% accuracy rate on compliance decisions."* (Compliance decisions are made by deterministic code, not AI models).
- ❌ **DO NOT CLAIM:** *"We use Pinecone or ChromaDB in the cloud."* (TradeLoom uses an embedded, high-performance in-memory hybrid TF-IDF matrix).
- ❌ **DO NOT CLAIM:** *"Files are stored on AWS S3."* (Files are stored on multi-tenant isolated local POSIX filesystem storage).
- ❌ **DO NOT CLAIM:** *"The platform natively understands full Bangla trade documents today."* (It supports BDT/Taka currencies and South Asian number formatting; full Bangla OCR is a Phase 2 roadmap item).
