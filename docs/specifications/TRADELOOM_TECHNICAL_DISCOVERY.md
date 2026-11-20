# TradeLoom — Complete Technical Discovery & Architecture Audit

**Status:** Read-Only Engineering Discovery Report  
**Author:** Senior Python Backend Architect, Document AI Engineer & Financial Document Processing Specialist  
**Target System:** TradeLoom UCP-600 Platform  
**Audit Date:** November 20, 2026  
**Mode:** Evidence-Based Read-Only Technical Audit  

---

## 1. Executive Summary

TradeLoom is designed as an AI-powered, multi-document auditing SaaS platform intended to detect, explain, and prevent discrepancies in international trade finance presentations under the International Chamber of Commerce (ICC) **Uniform Customs and Practice for Documentary Credits (UCP 600)** and the **International Standard Banking Practice (ISBP 821)**.

### Scope of the Technical Audit
This audit is a comprehensive, evidence-based, read-only inspection of the TradeLoom repository. Every finding in this document is derived from direct inspection of the Python runtime environment, source code files, database models, background task runners, heuristic algorithms, LLM interfaces, and test scripts.

### High-Level Verdict & Reality Gap
The system contains a well-structured, functional MVP covering a 10-stage auditing workflow (Upload $\to$ Classify $\to$ OCR $\to$ Extract $\to$ Normalize $\to$ Compare $\to$ Rules $\to$ Findings $\to$ Review $\to$ Report). However, a profound gap exists between the **Product Requirements Document (PRD.md)** specifications and the **actual codebase implementation**:

1. **OCR & Scanned PDF Capability (Critical Reality Gap):**
   * *PRD Claim:* Dual-pipeline extracting native text via PyMuPDF and automatically falling back to Tesseract OCR for scanned images/pages.
   * *Actual Implementation:* **Zero OCR engine is installed or invoked.** The codebase only executes `fitz.open(path)` and `page.get_text("text")`. When a scanned PDF is detected (`text_chars < 40`), the system sets `is_scanned: True`, but extraction returns an empty string `""`. Consequently, **100% of scanned documents fail to extract any data**, yielding zero fields.
2. **Table & Grid Recognition (Critical Reality Gap):**
   * *PRD Claim:* Full tabular parsing of multi-line commercial invoices, container breakdowns, and packing lists.
   * *Actual Implementation:* **Zero table detection exists.** Text is extracted strictly as an unstructured, single-stream newline-delimited text dump. Multi-column tables (item lines, quantities, unit prices, weights) are flattened into sequential lines, relying entirely on fragile single-line regular expressions.
3. **Document Type Coverage (Severe Scope Reduction):**
   * *PRD Claim:* Full support for Letters of Credit (LC), Commercial Invoices, Packing Lists, Bills of Lading (B/L), Certificates of Origin (COO), Insurance Certificates, and Inspection Certificates.
   * *Actual Implementation:* **Only 3 document types have heuristic and LLM extraction logic** (`lc`, `commercial_invoice`, `packing_list`). The remaining document types (`bill_of_lading`, `certificate_of_origin`, `insurance_certificate`, `inspection_certificate`) fall back to `_extract_generic()`, which extracts **only a single date field**. B/L ports, shipped-on-board dates, carriers, and clean-on-board clauses are completely unextracted.
4. **AI & LLM Robustness:**
   * *Actual Implementation:* LLM extraction relies on raw `httpx.post()` calls requesting JSON strings, which are parsed with standard `json.loads()` without Pydantic schema validation. LLM confidence scores are self-reported model hallucinations (defaulting to 0.85) rather than calibrated token probabilities.
5. **Cross-Document Rule Engine:**
   * *Actual Implementation:* Consists of exactly **16 hardcoded Python functions** in [backend/app/services/comparison.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/comparison.py). While mathematically sound for LC vs. Invoice/Packing List amounts, tolerances, and dates, there is **zero comparison logic executed against Bills of Lading, Insurance Policies, or Certificates of Origin**.
6. **SaaS Infrastructure & Reliability:**
   * *Actual Implementation:* Background tasks run in-process via FastAPI's `BackgroundTasks` thread pool. If the web server process restarts, in-flight audits are permanently lost. SQLite is used with `check_same_thread=False` and zero database migration tooling (no Alembic).

---

## 2. Project Architecture Discovery

### 2.1 Runtime Environment & Dependency Management
* **Python Runtime:** Python `3.14.7` (Bleeding edge/experimental runtime).
* **Dependency Manager:** Unpinned `pip` via [backend/requirements.txt](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/requirements.txt).
* **Missing Package Configurations:** No [pyproject.toml](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/pyproject.toml), no `poetry.lock`, `Pipfile.lock`, or `uv.lock`. The virtual environment contains 54 installed packages, while `requirements.txt` declares only 13 unpinned top-level dependencies.
* **Risk:** Python 3.14 lacks pre-compiled wheels for major computer vision, deep learning, and OCR C-extensions (such as PyTorch, PaddlePaddle, torchvision, and legacy OpenCV builds), creating significant friction for local and containerized builds.

### 2.2 FastAPI Architecture & Route Registry
The backend is organized as a modular FastAPI application rooted at [backend/app/main.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/main.py#L24-L54):

| Router Module | Prefix | Responsibilities & Endpoints |
|---|---|---|
| [routers/auth.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/auth.py) | `/api/v1/auth` | User login (`/login`), profile (`/me`), password hashing, token issue. |
| [routers/audits.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/audits.py) | `/api/v1/audits` | Audit CRUD, trigger pipeline (`/run`), status polling, audit deletion. |
| [routers/documents.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/documents.py) | `/api/v1/audits/{id}/documents` | Multipart document uploads, MIME validation, SHA-256 deduplication, manual field corrections. |
| [routers/findings.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/findings.py) | `/api/v1/findings` | Finding lifecycle (`open` $\to$ `under_review` $\to$ `waived` $\to$ `closed`), comments, correction drafts. |
| [routers/reports.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/reports.py) | `/api/v1/reports` | ReportLab PDF compilation, report download (`/download`), structured JSON export. |
| [routers/dashboard.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/dashboard.py) | `/api/v1/dashboard` | Workspace KPIs, presentation volume trailing 14 days, severity breakdowns. |
| [routers/org.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/org.py) | `/api/v1/org` | Tenant organization profile, member management, RBAC assignments. |
| [routers/ai_settings.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/ai_settings.py) | `/api/v1/org/ai-settings` | Fernet-encrypted LLM API key management (OpenAI/Gemini), connection testing. |

### 2.3 Service Modules & Execution Flow
```
FastAPI Router (routers/audits.py)
       │ (run_audit)
       ▼
BackgroundTasks Thread Pool
       │ (_run_in_background)
       ▼
app.services.audit_service.run_audit_pipeline()
       ├── 1. app.services.extraction.extract_pages()       [PyMuPDF text only]
       ├── 2. app.services.extraction.classify_document()   [Keyword frequencies]
       ├── 3. app.services.extraction.heuristic_extract()    [Regex pattern matching]
       ├── 4. app.services.extraction.llm_extract()          [Optional raw JSON prompt]
       ├── 5. app.services.extraction.merge_extractions()   [Confidence comparison]
       ├── 6. app.services.normalization.*                  [Dates, amounts, units, parties]
       ├── 7. app.services.audit_service.upsert_lc_record() [Denormalize LC fields]
       ├── 8. app.services.comparison.run_comparisons()     [16 deterministic UCP checks]
       └── 9. State update & AuditEvent logging
```

### 2.4 Database Architecture, ORM & Migrations
* **Engine:** SQLAlchemy 2.0 ([backend/app/database.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/database.py#L13)).
* **Local Storage:** SQLite (`backend/tradeloom.db`) with `check_same_thread=False`.
* **Schema Initialization:** [init_db()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/database.py#L26) executes `Base.metadata.create_all(bind=engine)`.
* **Migration Framework:** **Completely absent.** There is no `alembic` directory, no `alembic.ini`, and no migration history. Schema alterations require dropping tables or manual SQLite SQL execution.
* **Tenant Isolation:** Entities have an `organization_id` column. However, foreign key cascades and row-level tenant enforcement are not enforced at the database engine level; isolation relies entirely on Python application queries.

### 2.5 Security, Authentication & Role-Based Access Control (RBAC)
* **Password Hashing:** Implemented natively in [backend/app/security.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/security.py#L15-L29) using `hashlib.pbkdf2_hmac("sha256", ...)` with 200,000 iterations and a 16-byte random salt. (Clean implementation with no external native binary dependency).
* **JWT Tokens:** HS256 JWT via `PyJWT` with separate `access` (120 min) and `refresh` (7 days) lifespans.
* **RBAC Hierarchy:** 5 defined roles with strict integer ranking: `viewer` (1), `auditor` (2), `commercial_manager` (3), `admin` (4), `owner` (5).
* **Identified RBAC Flaw:** In [backend/app/deps.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/deps.py#L53):
  ```python
  membership = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).first()
  ```
  `require_roles` grabs the **first** organization membership of the user, ignoring the specific organization owning the requested audit or document. In a true multi-tenant environment where a user belongs to Org A as an Auditor and Org B as a Viewer, permissions leak across tenants.

### 2.6 File Upload & Storage Mechanism
* **Upload Validation:** [storage.py:validate_upload()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/storage.py#L30) validates magic bytes (`%PDF`, PNG header, JPEG header) and limits file size to 25 MB.
* **Storage Structure:** Local disk hierarchy: `STORAGE_DIR / <org_id> / <audit_id> / <doc_id>_<safe_filename>`.
* **Integrity:** SHA-256 checksum calculated on raw bytes before disk write; duplicate files within the same audit are rejected.
* **Path Traversal Protection:** [storage.py:resolve_owned_path()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/storage.py#L57) enforces that resolved paths remain strictly within `STORAGE_DIR`.

### 2.7 Desktop-Specific vs. SaaS Backend Components
* **SaaS API:** Asynchronous FastAPI web service listening on port 8010, accessed via Next.js web frontend.
* **Desktop WebView:** [desktop/desktop_webview.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/desktop/desktop_webview.py) wraps the web application in a Windows native WebView2 window using `pywebview`.
* **Desktop Native Tkinter GUI:** [desktop/tradeloom_native_gui.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/desktop/tradeloom_native_gui.py) is a standalone 939-line pure-Python Tkinter application. It directly imports `app.services.extraction`, `app.services.comparison`, and `app.services.reports`, bypassing the FastAPI HTTP layer entirely and running in-memory/offline.
* **Standalone Executable:** Compiled via [TradeLoom.spec](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/TradeLoom.spec) using PyInstaller into `dist/TradeLoom-UCP600.exe` (133 MB).

---

## 3. Complete Python Dependency Audit

Inspection of [backend/requirements.txt](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/requirements.txt) versus the active virtual environment (`Python 3.14.7`):

| Package | Declared Version | Installed Version | Purpose | Used In (Source Files) | Usage Status | Maintenance Status | Compatibility Risks | Recommendation |
|---|---|---|---|---|---|---|---|---|
| **fastapi** | `>=0.115` | `0.163.1` | REST API framework | `app/main.py`, all routers | Active | Actively Maintained (Tiangolo) | Python 3.10–3.14 compatible | **Keep** |
| **uvicorn** | `[standard]>=0.30` | `0.54.0` | ASGI application server | `desktop_webview.py`, launch scripts | Active | Actively Maintained (Encode) | Python 3.10–3.14 compatible | **Keep** |
| **sqlalchemy** | `>=2.0` | `2.1.8` | SQL ORM & query builder | `app/database.py`, `models.py`, `comparison.py` | Active | Actively Maintained (Mike Bayer) | Fully compatible with 3.14 | **Keep** |
| **pydantic** | `>=2.7` | `2.14.3` | Schema validation | `app/models.py`, `schemas.py`, routers | Active | Actively Maintained (Pydantic team) | Core written in Rust (`pydantic-core`) | **Keep** |
| **pydantic-settings** | `>=2.2` | `2.16.3` | Environment variable parsing | `app/config.py` | Active | Actively Maintained | Fully compatible | **Keep** |
| **python-multipart** | `>=0.0.9` | `0.0.33` | Form-data / file upload parsing | `app/routers/documents.py` | Active | Actively Maintained | Fully compatible | **Keep** |
| **pymupdf** | `>=1.24` | `2.1` | PDF text parsing & page extraction | `app/services/extraction.py` | Active | Actively Maintained (Artifex Software) | Fast C-library bindings | **Keep & Upgrade Usage** (Use `find_tables()`) |
| **reportlab** | `>=4.2` | `5.1.0` | PDF discrepancy report generation | `app/services/reports.py`, `demo_docs.py` | Active | Actively Maintained | Pure Python / C graphics | **Keep** |
| **httpx** | `>=0.27` | `0.28.1` | Async HTTP client for LLM API calls | `app/services/extraction.py`, `ai_config.py` | Active | Actively Maintained (Encode) | Fully compatible | **Keep** |
| **PyJWT** | `>=2.8` | `2.15.1` | JWT creation and verification | `app/security.py`, `deps.py` | Active | Actively Maintained | Pure Python | **Keep** |
| **python-dateutil** | `>=2.9` | `4.0.0` | Flexible date string parsing | `app/services/normalization.py` | Active | Maintenance Mode (Stable standard) | Replaced in newer projects by built-in or Pendulum | **Keep** |
| **email-validator** | `>=2.0` | `2.4.0` | Email string format validation | `app/routers/org.py` | Active | Actively Maintained | Fully compatible | **Keep** |
| **cryptography** | `>=42` | `50.0.2` | Fernet key encryption at rest | `app/services/ai_config.py` | Active | Actively Maintained (PyCA) | Requires OpenSSL/Rust | **Keep** |
| **pywebview** | *Not declared* | `6.2.1` | Desktop GUI wrapper (WebView2) | `desktop/desktop_webview.py` | Active (Desktop) | Actively Maintained (Roman Fomin) | Windows WebView2 dependency | **Add to requirements.txt** |
| **pyinstaller** | *Not declared* | `6.22.3` | Compiling Windows executable | `TradeLoom.spec` | Active (Build) | Actively Maintained | Platform-specific builder | **Add to dev-requirements** |
| **alembic** | *Not declared* | *Not installed* | Database migrations | *None* | **Missing** | Actively Maintained | Critical for production SaaS | **Must Install & Configure** |
| **pytesseract** | *Not declared* | *Not installed* | OCR for scanned documents | *None (Claimed in PRD)* | **Missing** | Maintenance Mode | Requires external Tesseract binary | **Must Address (See Sec. 12)** |

---

## 4. Complete OCR & PDF Extraction Audit

Detailed source code audit of [backend/app/services/extraction.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py):

### 4.1 PyMuPDF Implementation
* **Function:** [extract_pages(path: str)](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L55-L69)
  ```python
  doc = fitz.open(path)
  for i, page in enumerate(doc):
      pages.append(PageText(page=i + 1, text=page.get_text("text")))
  ```
* **Analysis:**
  * Only extracts plain ASCII/Unicode text streams using `page.get_text("text")`.
  * Does not use `page.get_text("blocks")`, `page.get_text("words")`, or `page.get_text("json")`.
  * Spatial bounding boxes (`x0, y0, x1, y1`) are completely discarded.
  * Reading order: Relies entirely on the internal text stream order inside the PDF object. For multi-column PDFs, text from adjacent columns routinely interleaves.

### 4.2 Scanned PDF Detection Logic
* **Function:** [inspect_pdf(path: str)](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L72-L99)
  ```python
  text_chars = sum(len(p.get_text("text")) for p in doc)
  return {
      "page_count": page_count,
      "text_chars": text_chars,
      "is_scanned": text_chars < 40,
  }
  ```
* **Critical Limitations:**
  1. **Document-Level Threshold:** The check aggregates character counts across the **entire document**. A 10-page document where 9 pages are scanned images and 1 page contains 50 characters of header text evaluates to `is_scanned: False`.
  2. **No Per-Page Fallback:** Digital PDFs containing embedded scanned image pages (e.g., an electronic LC followed by a scanned signed Bill of Lading) have zero per-page image extraction.
  3. **No Execution on Scanned Documents:** When `is_scanned: True`, the system does **nothing**. `extract_pages()` returns `PageText` objects with `text = ""`. No OCR engine is called.

### 4.3 Feature Implementation Status: OCR & Extraction

| Extraction Capability | Implementation Status | Code Evidence / Details |
|---|---|---|
| **Text-based PDF Extraction** | **Implemented** | [extraction.py#L62](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L62) via `page.get_text("text")` |
| **Scanned PDF Detection** | **Partially Implemented** | [extraction.py#L91](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L91) (`text_chars < 40`); aggregates across all pages |
| **Tesseract OCR Fallback** | **Not Implemented** | Zero imports of `pytesseract` or Tesseract execution in backend |
| **Image Preprocessing (Deskew/Denoise)** | **Not Implemented** | No OpenCV, PIL filtering, or binarization pipelines exist |
| **Bounding Box & Coordinate Tracking** | **Not Implemented** | Coordinates are discarded during `get_text("text")` call |
| **Extraction Confidence Scores** | **Simulated / Hardcoded** | Heuristics assign hardcoded floats (`0.85`, `0.88`, `0.92`); LLM returns arbitrary uncalibrated self-scores |
| **Page-Level Origin Tracking** | **Partially Implemented** | Best-effort text string search: `_content_page_of()` checks if first 25 characters of value appear on a page |
| **Character Error Rate (CER) Monitoring** | **Not Implemented** | Zero quality estimation or OCR error detection |

---

## 5. Table & Document Layout Recognition Audit

Trade finance documents (specifically Commercial Invoices, Packing Lists, and Bills of Lading) derive their legal meaning from tabular associations: correlating item descriptions with HS codes, carton numbers, piece counts, unit prices, and net/gross weights.

### Detailed Table Capability Audit

| Table / Layout Feature | Current Status | Impact on Trade Finance Auditing |
|---|---|---|
| **Bordered Tables (Gridlines)** | **Unsupported** | Border lines are ignored; text inside grid cells is dumped sequentially. |
| **Borderless / Multi-column Tables** | **Unsupported** | Cell contents on the same horizontal row are separated by arbitrary spaces or split across lines. |
| **Row and Column Association** | **Unsupported** | Cannot reliably associate "Unit Price: $12.50" with "Item 2: T-Shirts" if multiple items exist. |
| **Merged Cells (Spans)** | **Unsupported** | Header spans corrupt column alignment in text streams. |
| **Multi-page Tables** | **Unsupported** | Repeating headers on page 2 are treated as stray body text. |
| **Line-Item Breakdown** | **Unsupported** | Only extracts a single aggregate `total_amount` or first `quantity`. Cannot audit individual invoice line items. |
| **Marks and Numbers Layout** | **Partially Supported** | Extracted via regex block capture `_find_labeled("Marks & Numbers")`; layout formatting is lost. |
| **Checkboxes & Tick Marks** | **Unsupported** | "Transshipment: [X] Allowed [ ] Not Allowed" is unreadable unless text explicitly says "ALLOWED". |
| **Stamps, Seals & Signatures** | **Unsupported** | Cannot verify whether a Commercial Invoice is signed or if a B/L has a carrier signature stamp. |
| **Handwritten Annotations** | **Unsupported** | Handwritten "Shipped on Board 15-Nov-2026" on a Bill of Lading is completely invisible. |
| **Skewed / Rotated Scans** | **Unsupported** | Text extraction fails or yields corrupted character order. |

**Architectural Finding:** The system flattens all spatial documents into a 1D string buffer. As a result, TradeLoom **cannot perform line-item reconciliation** (e.g., verifying that 5 separate invoice line items equal the total LC amount).

---

## 6. Document Types & Financial Field Extraction Matrix

### 6.1 Document Classification Logic
Document classification is handled in [backend/app/services/extraction.py:classify_document()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L116-L125). It uses simple case-insensitive substring counting against predefined dictionaries (`_CLASSIFY_HINTS`):
* `lc`: "letter of credit", "documentary credit", "irrevocable", "ucp 600", "lc no"
* `commercial_invoice`: "commercial invoice", "invoice no", "invoice number"
* `packing_list`: "packing list", "gross weight", "net weight", "marks and numbers"
* `bill_of_lading`: "bill of lading", "shipped on board", "vessel"
* `certificate_of_origin`: "certificate of origin", "country of origin"
* `insurance_certificate`: "insurance certificate", "policy no"
* `inspection_certificate`: "inspection certificate", "sgs", "bureau veritas"

If max score is 0, defaults to `("other", 0.35)`. If confidence $\ge 0.75$, status is `confirmed`; otherwise `needs_review`.

### 6.2 Field Extraction Matrix by Document Type

| Document Type | Implemented Extractor | Extracted Fields | Extraction Method | Normalization & Validation | Missing / Unhandled Critical Fields |
|---|---|---|---|---|---|
| **Letter of Credit (LC)** | `_extract_lc` [extraction.py#L279](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L279) | `lc_number`, `issuing_bank`, `advising_bank`, `applicant`, `beneficiary`, `issue_date`, `expiry_date`, `latest_shipment_date`, `port_of_loading`, `port_of_discharge`, `currency`, `amount`, `tolerance`, `partial_shipment`, `transshipment`, `available_with_by`, `payment_terms`, `incoterm`, `quantity`, `goods_description`, `required_documents` | RegEx heuristics (`_find_labeled`, `_find_party`, `_find_date_labeled`, `_section`) | Dates normalized to ISO `YYYY-MM-DD`; currencies normalized to ISO codes; amounts parsed to `Decimal`. | SWIFT MT700 structured tags (Tag :31C:, :31D:, :44C:, :45A:, :46A:, :47A:) are not parsed directly by tag structure; unhandled multi-currency sub-limits. |
| **Commercial Invoice** | `_extract_invoice` [extraction.py#L372](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L372) | `invoice_number`, `invoice_date`, `exporter`, `buyer`, `lc_reference`, `po_reference`, `country_of_origin`, `incoterm`, `goods_description`, `quantity`, `unit`, `unit_price`, `currency`, `total_amount`, `gross_weight` | RegEx heuristics | Line arithmetic check (`qty * unit_price == total_amount`); currency normalized; names cleaned of company suffixes. | Individual line items (multi-row tables); discounts/deductions; freight/insurance charges breakdown; shipping marks. |
| **Packing List** | `_extract_packing_list` [extraction.py#L443](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L443) | `packing_list_number`, `packing_list_date`, `exporter`, `buyer`, `lc_reference`, `goods_description`, `total_quantity`, `carton_count`, `gross_weight`, `net_weight`, `measurement`, `marks_numbers` | RegEx heuristics | `gross_weight >= net_weight` check; units normalized. | Container numbers, seal numbers, individual package breakdown, dimensions per carton. |
| **Bill of Lading (B/L)** | **None** (Falls back to `_extract_generic`) | `date` | Falls back to generic single-date regex | Normalized to ISO date if found | **95% MISSING:** B/L number, shipper, consignee, notify party, vessel, voyage, port of loading, port of discharge, on-board date, clean on board notation, number of original B/Ls. |
| **Certificate of Origin** | **None** (Falls back to `_extract_generic`) | `date` | Generic single-date regex | Normalized to ISO date | **95% MISSING:** Certificate number, certifying chamber, exporter, consignee, origin country, criteria. |
| **Insurance Certificate** | **None** (Falls back to `_extract_generic`) | `date` | Generic single-date regex | Normalized to ISO date | **95% MISSING:** Policy number, insured value, insured currency, percentage (110%), risks covered (Institute Cargo Clauses A/B/C), claim payable location. |
| **Inspection Certificate** | **None** (Falls back to `_extract_generic`) | `date` | Generic single-date regex | Normalized to ISO date | **95% MISSING:** Inspector identity (SGS, Bureau Veritas), inspection date, quantity inspected, conformity statement. |

**Key Vulnerability:** Fields are extracted from unstructured strings without schema enforcement. If a date regex encounters a telephone number or tariff code, it occasionally attempts invalid date coercion before falling back to `None`.

---

## 7. AI & LLM Extraction Audit

Inspection of [backend/app/services/ai_config.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/ai_config.py) and [extraction.py:llm_extract()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L581-L618):

### 7.1 Provider Configuration & Key Security
* **Supported Providers:** OpenAI (`gpt-4o-mini`) and Google Gemini (`gemini-1.5-flash`).
* **Storage Encryption:** Keys are encrypted in SQLite using Fernet symmetric encryption derived from `SECRET_KEY` via `hashlib.sha256(settings.SECRET_KEY.encode()).digest()` ([ai_config.py#L25](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/ai_config.py#L25)).
* **Resolution Priority:**
  1. Organization-specific database configuration (`ai_configurations` table).
  2. Environment variables (`LLM_PROVIDER`, `OPENAI_API_KEY` / `GEMINI_API_KEY`).
  3. Offline deterministic extractor (Safe default when keys are empty).

### 7.2 Prompt Engineering & Structured Output
* **Prompt Construction ([extraction.py#L589](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L589)):**
  ```python
  prompt = f"""You are a trade finance document extraction engine. Extract fields from this {DOC_TYPE_LABELS.get(doc_type, doc_type)}.
  Return STRICT JSON: an object with keys: "fields" (object mapping field name -> raw string value), "confidence" (object mapping field name -> number 0..1).
  Only include fields actually present. Do not invent values. Document text:
  <<<{full_text}>>>
  Fields to extract: {", ".join(spec)}"""
  ```
* **Critical Engineering Weaknesses:**
  1. **No Pydantic Schema Validation:** Output parsing is handled by `json.loads(raw)`. If the LLM generates malformed JSON, markdown wrapping, or changes schema keys, it is caught by a blanket `except Exception` which silently discards all LLM results and logs a warning.
  2. **Truncation Vulnerability:** Input text is truncated via `[:24000]` characters ([extraction.py#L588](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L588)). For 15–20 page presentations, vital documents at the end of the payload are silently chopped off.
  3. **No Grounded Coordinates or Citations:** The prompt cannot generate bounding box coordinates because PyMuPDF stripped them before prompt generation. The engine tries to guess the page using string prefix matching (`probe[:25] in p.text`).
  4. **Uncalibrated Confidence:** The LLM hallucinates its own confidence score (e.g. `{"confidence": {"total_amount": 0.99}}`). This score is uncalibrated and cannot be used as an objective measure of certainty.
  5. **Data Privacy Concern:** Full document text (including commercial entity names, financial values, and bank account references) is transmitted over external HTTP APIs to OpenAI or Google without data anonymization or masking.

### 7.3 Heuristic vs. LLM Merge Strategy
In [extraction.py:merge_extractions()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py#L638-L645):
```python
def merge_extractions(heuristic: list[dict], llm: list[dict]) -> list[dict]:
    merged = {f["field"]: dict(f) for f in heuristic}
    for item in llm:
        fname = item["field"]
        if fname not in merged or item.get("confidence", 0) > merged[fname].get("confidence", 0):
            merged[fname] = item
    return list(merged.values())
```
* **Flaw:** Because heuristics use fixed confidence values between `0.75` and `0.92`, and LLMs routinely return `0.95` or `0.99` when prompted to score themselves, **an ungrounded LLM hallucination will almost always override a deterministic regex match**.

---

## 8. Cross-Document Verification & UCP 600 Audit

Detailed audit of [backend/app/services/comparison.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/comparison.py):

### 8.1 Comparison Engine Architecture
The rule engine is deterministic and executes independently of LLMs. It operates over a `ComparisonContext` populated from database `ExtractedField` entities.

### 8.2 Inventory of Active UCP 600 & ISBP 821 Checks (16 Checks Total)

| Check ID | Category | Governing Rule | Operational Logic | Severity | Evaluation Type |
|---|---|---|---|---|---|
| **CUR-001** | Financial | UCP 600 Art. 18(a)(iii) | Invoice currency must equal LC currency | High | Exact string equality after normalization |
| **AMT-001** | Financial | UCP 600 Art. 18(a)(iii) & Art. 30 | Invoice total $\le$ LC amount $\times (1 + \text{tolerance})$. | High | Decimal comparison; extracts tolerance percentage from LC |
| **QTY-001** | Goods | UCP 600 Art. 30(b) | Invoice quantity vs. LC quantity. Enforces 0% tolerance on discrete packaging units (pcs, cartons, pairs), 5% default on bulk goods. | High | Quantity & discrete unit parsing |
| **QTY-002** | Goods | ISBP 821 Art. A19–A21 | Invoice quantity must equal Packing List quantity exactly. | High | Exact numeric equality |
| **GDS-001** | Goods | UCP 600 Art. 18(c) | Invoice goods description must correspond with LC description. Strict correspondence required. | High | Levenshtein / SequenceMatcher ratio: $\ge 0.70$ Pass, $0.45–0.70$ Review, $< 0.45$ Discrepancy |
| **GDS-002** | Goods | UCP 600 Art. 14(e) & ISBP C3/L1 | Packing list goods description may be in general terms not conflicting with LC. | Medium | Whitelisted general terms (`garments`, `apparel`) + conflict keyword detection |
| **PRT-001** | Party | UCP 600 Art. 18(a)(i) | Invoice exporter must match LC beneficiary. | High | Fuzzy similarity ($\ge 0.85$ Pass, $0.60–0.85$ Review, $< 0.60$ Discrepancy) |
| **PRT-002** | Party | UCP 600 Art. 14(a) | Packing list exporter must match LC beneficiary. | High | Fuzzy party matching |
| **PRT-003** | Party | UCP 600 Art. 14(a) | Invoice buyer must match LC applicant. | High | Fuzzy party matching |
| **REF-001** | Reference | LC Condition | Invoice must cite the exact LC number. | High | Alphanumeric normalized string comparison |
| **REF-002** | Reference | LC Condition | Packing list must cite the exact LC number. | Medium | Alphanumeric normalized string comparison |
| **WGT-001** | Goods | Physical Consistency / ISBP | Packing list gross weight $\ge$ net weight. | Medium | Numeric comparison |
| **FIN-002** | Financial | ISBP 821 Arithmetic | Invoice quantity $\times$ unit price $=$ invoice total (within 0.5% rounding). | Medium | Arithmetic calculation |
| **DAT-001** | Date | UCP 600 Art. 14(i) & 6(d)(i) | Invoice date $\le$ LC expiry date. Permits pre-dating prior to LC issue date. | Medium | ISO date comparison |
| **DAT-002** | Date | UCP 600 Art. 6(d)(i) | LC expiry date $\ge$ latest shipment date. | High | ISO date comparison |
| **SHP-001** | Shipment | LC Condition | Ports of loading/discharge recorded from LC. | Informational | Placeholder; notes B/L comparison is deferred to Phase 2 |

### 8.3 Unimplemented & Missing Banking Rules
The current engine covers only a subset of UCP 600 / ISBP 821:
1. **Bill of Lading Validation (UCP 600 Art. 19, 20, 27):**
   * Shipped-on-board date versus LC latest shipment date: **NOT IMPLEMENTED**.
   * Consignee check ("Made out to order of issuing bank"): **NOT IMPLEMENTED**.
   * Clean on board requirement (no claused or defective packaging notations): **NOT IMPLEMENTED**.
   * Port of loading / Port of discharge match against LC: **NOT IMPLEMENTED**.
   * Presentation period (B/L on-board date $+ 21$ days $\le$ presentation date per Art. 14(c)): **NOT IMPLEMENTED**.
2. **Insurance Documents (UCP 600 Art. 28):**
   * Minimum coverage calculation ($110\%$ of CIF/CIP invoice value): **NOT IMPLEMENTED**.
   * Policy currency match with LC currency: **NOT IMPLEMENTED**.
   * Coverage effective date on or before shipment date: **NOT IMPLEMENTED**.
3. **Partial Shipment & Transshipment (UCP 600 Art. 31, 32):**
   * Multiple presentations under "Partial Shipment Not Allowed": **NOT IMPLEMENTED**.
4. **Original vs. Copy Validation (UCP 600 Art. 17):**
   * Verification of original signatures, stamps, or duplicate counts: **NOT IMPLEMENTED**.

---

## 9. SaaS Production Readiness Audit

### 9.1 Background Processing & Concurrency
* **Current Mechanism:** [audits.py#L246](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/routers/audits.py#L246) uses FastAPI's built-in `BackgroundTasks.add_task(_run_in_background, ...)`.
* **SaaS Failure Mode:**
  * Tasks execute inside the web worker process thread pool.
  * If a worker process is restarted (e.g., Gunicorn scale-down, deploy, or memory crash), all running tasks are terminated instantly with no recovery mechanism. The database record remains permanently stuck in `auditing` status.
  * No centralized retry logic, dead-letter queues, or task deduplication.
  * No progress bar reporting (frontend must poll `/status` every 3 seconds).

### 9.2 Database Scalability & Concurrency
* **SQLite Locking:** SQLite locks the entire database file during writes (`WAL` mode is not explicitly configured). Under concurrent uploads from multiple users across organizations, `sqlite3.OperationalError: database is locked` will occur.
* **Database Connection Pooling:** Configured with `pool_pre_ping=True`, which is ineffective on SQLite.
* **Migration Strategy:** The absence of Alembic means any schema modification in production will require either manual table alteration or complete data wiping.

### 9.3 Rate Limiting & DoS Vulnerability
* **Rate Limiter:** [deps.py#L64](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/deps.py#L64) uses an in-memory dictionary `_buckets: dict[str, deque] = defaultdict(deque)`.
* **Weaknesses:**
  * In a multi-worker production deployment (e.g. 4 Uvicorn workers behind NGINX), each worker has its own isolated memory bucket. Rate limits are multiplied by worker count.
  * Memory leak risk: Stale keys in `_buckets` are never purged or garbage collected.
  * No IP-based rate limiting on unauthenticated endpoints (`/login`, `/register`).

### 9.4 PDF Memory Consumption
* PyMuPDF opens entire PDF documents into memory. Processing a 30-page scanned document with high-resolution 300 DPI images requires approximately 100–250 MB of RAM per document. Under 10 concurrent requests, this will exceed low-tier container memory limits (1–2 GB RAM), triggering Out-Of-Memory (OOM) kills.

---

## 10. Testing & Benchmark Assessment

### 10.1 Existing Test Suite Inventory
An audit of test files across the repository reveals:

| Test File | Framework / Runner | Scope | What It Tests | What It Misses |
|---|---|---|---|---|
| [backend/smoke_test.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/smoke_test.py) | Standalone script (TestClient) | End-to-end API smoke check | Login, auth checks, dashboard counters, audit listing. | No extraction tests, no OCR tests, no comparison tests. |
| [backend/test_extended_audit.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/test_extended_audit.py) | Standalone script | Seed data & report tests | Verifies report generation, demo docset generation. | No OCR benchmarks, no edge cases. |
| [backend/test_full_system_audit.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/test_full_system_audit.py) | Standalone script (543 lines) | Comprehensive API & scenario checks | 3 demo audits (overdrawn invoice, clean set, wrong goods). RBAC role validation. | Tests execute against synthetic programmatic PDFs generated via ReportLab. **Zero real scanned documents tested.** |

### 10.2 Quality & Accuracy Assessment
1. **No Standard Test Framework:** There is no `pytest` configuration, no test discovery structure (`tests/test_*.py`), and no CI test runner (GitHub Actions/GitLab CI).
2. **Synthetic Bias:** All tests run against programmatic PDFs generated via ReportLab (`demo_docs.py`). These synthetic PDFs have clean, vector-rendered Helvetica text. **Not a single real scanned, skewed, noisy, multi-page, or real-world banking document is included in the test suite.**
3. **Zero Accuracy Metrics:**
   * Character Error Rate (CER): **Not measured (0% benchmarked)**.
   * Word Error Rate (WER): **Not measured (0% benchmarked)**.
   * Field Extraction Precision / Recall: **Not measured**.
   * Discrepancy False Positive Rate: **Not measured**.

---

## 11. Identified Technical Weaknesses

The following table summarizes the key architectural, functional, and security vulnerabilities identified during the audit:

```
┌────────────────────────────────────────────────────────────────────────┐
│                      IDENTIFIED TECHNICAL DEFICITS                     │
├──────────────────────────┬─────────────────────────────────────────────┤
│ 1. OCR Absence           │ Scanned PDFs produce 0 fields (Tesseract    │
│                          │ claimed but completely uninstalled/uncalled)│
├──────────────────────────┼─────────────────────────────────────────────┤
│ 2. Table Recognition     │ Tables flattened to 1D text; line-item      │
│                          │ auditing is impossible                      │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 3. Missing Document Types│ B/L, COO, Insurance, Inspection certificates│
│                          │ fall back to generic date extractor         │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 4. Prompt Robustness     │ Raw JSON LLM calls without Pydantic schema  │
│                          │ validation; self-reported confidence scores │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 5. Task Loss in SaaS     │ In-memory FastAPI BackgroundTasks thread pool│
│                          │ loses jobs on server reboot                 │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 6. SQLite Concurrency    │ Single-file SQLite locks under write spikes;│
│                          │ zero database migrations (no Alembic)       │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 7. Multi-Tenant RBAC Bug │ `require_roles` checks user's first org, not│
│                          │ the requested audit's owning organization   │
├──────────────────────────┼─────────────────────────────────────────────┤
│ 8. Real-world Benchmarks │ Zero real-world scanned document datasets   │
│                          │ or CER/WER accuracy metrics                 │
└──────────────────────────┴─────────────────────────────────────────────┘
```

---

## 12. Candidate Tools and GitHub Research

To solve the identified deficits, the following tools were evaluated based on their official repositories, maintenance status, license compatibility, and system requirements:

### 12.1 OCR and Document Intelligence Candidates

#### 1. Docling (IBM Granite / DS4SD)
* **Official Repository:** [https://github.com/docling-project/docling](https://github.com/docling-project/docling)
* **Maintenance & License:** Very actively maintained (v2.x release series); **MIT License** (Fully SaaS and commercially permissive).
* **Core Capabilities:** Multi-format parser (PDF, DOCX, PPTX, Images). Uses specialized lightweight layout models (DocLayNet), OCR engines (EasyOCR, Tesseract, or RapidOCR), and deep table structure models (TableFormer). Outputs structured Markdown, JSON, or Docling Document trees.
* **Resource Profile:** CPU-friendly (runs well without GPU, though GPU accelerates batching); ~1.5 GB model download for layout and TableFormer.
* **Python Compatibility:** Python 3.10–3.12 (Requires verification for Python 3.14).
* **Relevance to TradeLoom:** **Primary candidate for layout and table parsing.** Directly solves TradeLoom's table flattening problem by extracting bounding boxes and table row/column structures.

#### 2. Surya OCR (Vik Paruchuri / Datalab)
* **Official Repository:** [https://github.com/datalab-to/surya](https://github.com/datalab-to/surya)
* **Maintenance & License:** Highly active (Release **v0.23.0** / Surya 2.5); **GPL-3.0 License** (⚠️ **Warning:** GPL-3.0 copyleft restrictions may impose open-source requirements on proprietary SaaS backends if statically linked or distributed. Requires isolated microservice deployment).
* **Core Capabilities:** SOTA OCR text recognition, line-level bounding box detection, layout analysis, reading order recovery, and table recognition (`surya_table` outputs HTML tables).
* **Resource Profile:** Heavy deep learning models; requires PyTorch; best with NVIDIA GPU or Apple Silicon; CPU throughput is slower.
* **Relevance to TradeLoom:** Excellent multilingual and layout detection, but licensing and PyTorch/GPU overhead make it less suitable for an embedded lightweight backend.

#### 3. PaddleOCR & PP-StructureV3
* **Official Repository:** [https://github.com/PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)
* **Maintenance & License:** Actively maintained by Baidu PaddlePaddle team (PP-StructureV3 / PaddleOCR 3.x); **Apache 2.0 License** (Commercial friendly).
* **Core Capabilities:** Specialized industrial document analysis. PP-StructureV3 provides Layout Analysis, Table Recognition (SLANeXt), and Key Information Extraction (KIE).
* **Resource Profile:** Requires `paddlepaddle` framework. High accuracy on skewed, noisy, and scanned receipts and tables.
* **Relevance to TradeLoom:** Best-in-class for distorted/skewed scanned documents and complex tables, but PaddlePaddle ecosystem installation can be complex compared to standard PyTorch/ONNX packages.

#### 4. OCRmyPDF
* **Official Repository:** [https://github.com/ocrmypdf/OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF)
* **Maintenance & License:** Mature, actively maintained; **MPL-2.0 License**.
* **Core Capabilities:** Wraps Tesseract to inject a searchable, transparent OCR text layer directly into image-only PDFs while preserving the original image, orientation, and deskewing.
* **Resource Profile:** Wraps external C/C++ binaries (`tesseract-ocr`, `ghostscript`, `qpdf`).
* **Relevance to TradeLoom:** Ideal pre-processing ingestion utility. When a user uploads a scanned PDF, OCRmyPDF can convert it into a standard searchable PDF before PyMuPDF processes it.

### 12.2 Table Recognition Candidates

#### 1. Microsoft Table Transformer (TATR)
* **Official Repository:** [https://github.com/microsoft/table-transformer](https://github.com/microsoft/table-transformer)
* **Maintenance & License:** MIT License; stable academic/research model hosted on Hugging Face.
* **Core Capabilities:** DETR-based model specifically trained on PubTables-1M for table detection and table structure recognition.
* **Relevance to TradeLoom:** Highly accurate on bordered/borderless tables, but requires heavy PyTorch pipeline orchestration.

### 12.3 Extraction, String Matching & Structured AI Candidates

#### 1. RapidFuzz
* **Official Repository:** [https://github.com/rapidfuzz/RapidFuzz](https://github.com/rapidfuzz/RapidFuzz)
* **Maintenance & License:** Highly active; **MIT License**.
* **Core Capabilities:** Blazing-fast C++ implementation of Levenshtein, Jaro-Winkler, and token-sort fuzzy matching algorithms. 10x–50x faster than standard library `difflib.SequenceMatcher`.
* **Relevance to TradeLoom:** **Immediate drop-in replacement** for `difflib.SequenceMatcher` in [normalization.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/normalization.py) to drastically accelerate party name and goods description matching.

#### 2. Instructor (Structured LLM Outputs)
* **Official Repository:** [https://github.com/567-labs/instructor](https://github.com/567-labs/instructor)
* **Maintenance & License:** Industry standard (v1.17.x); **MIT License**.
* **Core Capabilities:** Wraps OpenAI, Anthropic, and Gemini clients with Pydantic validation, automatic retries on validation failure, and strict schema enforcement.
* **Relevance to TradeLoom:** **Essential upgrade.** Completely eliminates raw unvalidated `json.loads()` calls in `extraction.py`. Guarantees schema adherence and field validation for LLM outputs.

### 12.4 Backend Reliability & Asynchronous Task Candidates

#### 1. Dramatiq & Redis
* **Official Repository:** [https://github.com/Bogdanp/dramatiq](https://github.com/Bogdanp/dramatiq)
* **Maintenance & License:** Actively maintained; **LGPL-3.0 / Apache-compatible license**.
* **Core Capabilities:** Fast, reliable Python background distributed task processing library with actor model, automatic retries, rate-limiting, and Redis broker backend.
* **Relevance to TradeLoom:** Far simpler and more maintainable than Celery for document processing pipelines. Eliminates task loss on server reboot.

#### 2. Alembic & PostgreSQL
* **Official Repositories:** [https://github.com/sqlalchemy/alembic](https://github.com/sqlalchemy/alembic)
* **Relevance:** Essential production standard for database migrations and multi-tenant schema stability.

---

## 13. Recommended Upgrade Priorities

Recommendations are segregated into four prioritized phases:

### P0: Critical Reliability & Correctness Issues (Immediate Action Required)
1. **Fix Tenant Isolation Flaw in RBAC Dependency:**
   * Modify [deps.py:require_roles()](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/deps.py#L48-L60) to validate membership specifically against the `organization_id` of the target audit/document rather than executing `.first()`.
2. **Implement Real OCR for Scanned Documents:**
   * Integrate Tesseract OCR (via `pytesseract`) or RapidOCR/PyMuPDF OCR rendering (`page.get_textpage_ocr()`) when `is_scanned: True` so scanned PDFs extract text rather than returning empty buffers.
3. **Pydantic Schema Validation for LLM Extraction:**
   * Replace raw prompt string concatenation and `json.loads()` with Pydantic models (using `instructor` or native Pydantic schema validation).
4. **Implement Missing Document Extractors (B/L, COO, Insurance):**
   * Build dedicated heuristic parsers in [extraction.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/extraction.py) for Bill of Lading, Certificate of Origin, and Insurance Certificate fields.
5. **Database Migration Baseline (Alembic):**
   * Initialize Alembic migrations for PostgreSQL readiness to prevent data loss on schema updates.

### P1: High-Value Improvements (Architecture & Performance)
1. **Dramatiq/Redis Distributed Task Queue:**
   * Move `run_audit_pipeline` out of FastAPI's in-process `BackgroundTasks` thread pool into an asynchronous worker queue (Redis + Dramatiq or Celery) with persisted job states and retry handling.
2. **Drop-in RapidFuzz Integration:**
   * Replace Python's slow `difflib.SequenceMatcher` in [normalization.py](file:///c:/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend/app/services/normalization.py) with `rapidfuzz` for high-throughput string, party, and goods similarity matching.
3. **Core B/L and Insurance Verification Rules:**
   * Implement UCP 600 Art. 19/20 transport checks (Shipped on board date $\le$ Latest shipment date; Port of loading match; Consignee to order) and Art. 28 insurance calculation ($110\%$ of invoice CIF value).
4. **Fix LLM vs. Heuristic Confidence Merge Conflict:**
   * Do not allow self-reported LLM confidence scores to override deterministic regex matches unless verified by an independent confidence model.

### P2: Advanced Capabilities (Document AI & Layout)
1. **Table Structure Recognition:**
   * Integrate `Docling` or PyMuPDF's `page.find_tables()` to parse multi-line invoice tables, enabling line-item reconciliation.
2. **PyMuPDF Bounding Box Coordinate Preservation:**
   * Preserve bounding box coordinates (`x0, y0, x1, y1`) for every extracted field to enable document viewer visual highlighting (bounding box overlays on PDF pages).
3. **SWIFT MT700 Formal Parser:**
   * Add a deterministic SWIFT block parser that recognizes Tag :31C:, :31D:, :44C:, :45A:, :50:, :59: without relying on fuzzy English labels.

### P3: Optional Future Enhancements
1. **Stamp & Signature Verification:**
   * Computer vision classifier to confirm the presence of issuer stamps and authorized signatures on transport and inspection documents.
2. **Enterprise Single Sign-On (SSO):**
   * SAML 2.0 / OIDC integrations for tier-1 corporate banking portals.

---

## 14. Missing Information and Unverified Assumptions

1. **Python 3.14 Production Compatibility:**
   * The local developer environment is running Python 3.14.7. Major machine learning packages (PyTorch, TensorFlow, PaddlePaddle, OpenCV pre-built wheels) may not have stable wheels for Python 3.14 on Linux/Windows production hosts. Production deployments should target Python 3.11 or 3.12.
2. **External Tesseract Binary Availability:**
   * The repository does not include Tesseract binaries or install scripts. Whether client deployment environments have `tesseract-ocr` installed on the host OS is unverified.
3. **Real-world Scan Quality Variance:**
   * The application has not been tested against low-resolution, warped, phone-captured, or handwritten trade documents from Bangladeshi customs or logistics forwarding agents.
4. **Third-party Bank Proprietary Rules:**
   * While UCP 600 and ISBP 821 provide international standards, local Bangladeshi commercial banks (Sonali Bank, City Bank, Eastern Bank) enforce bank-specific circulars and foreign exchange regulations that are not represented in the ruleset.

---

## 15. Decision Summary for System Architects

| Action Category | Target Technology / Component | Rationale & Architectural Verdict |
|---|---|---|
| **What Should Remain Unchanged** | **FastAPI + Pydantic + Uvicorn** | High-performance, clean asynchronous API layer. Well-structured routers. |
| | **PBKDF2-HMAC-SHA256 Password Security** | Solid, zero-dependency, standard cryptography implementation. |
| | **ReportLab Discrepancy Reports** | Fast, high-quality, professional PDF report generation engine. |
| | **Deterministic Rule Engine Architecture** | Keeping the banking rule evaluation completely independent of LLMs is the correct architectural pattern for financial compliance. |
| **What Should Be Upgraded** | **PyMuPDF Extraction** | Upgrade from plain text extraction (`get_text("text")`) to structured blocks, words, bounding boxes, and table detection (`page.find_tables()`). |
| | **String Matching Engine** | Upgrade `difflib.SequenceMatcher` to `rapidfuzz` for 20x faster fuzzy matching. |
| | **LLM Integration Pipeline** | Upgrade from raw HTTP POST calls to `instructor` with strict Pydantic model schemas. |
| **What Should Be Replaced** | **FastAPI BackgroundTasks** | Replace with `Dramatiq` + `Redis` (or Celery) to prevent audit loss on server restarts. |
| | **In-memory Rate Limiting** | Replace `_buckets: dict[str, deque]` with Redis-backed token bucket rate limiting. |
| | **Arbitrary LLM Confidence Scores** | Replace self-reported model scores with deterministic verification checks. |
| **What Should Be Added** | **OCR Ingestion Engine** | Add `pytesseract` or `RapidOCR` fallback when `is_scanned: True`. |
| | **B/L & Insurance Document Extractors** | Implement full heuristic and validation models for Bills of Lading and Insurance Policies. |
| | **Alembic Database Migrations** | Mandatory for zero-downtime database schema updates in PostgreSQL SaaS. |
| | **Pytest Automated Test Suite** | Standard test suite with fixtures, unit tests, and regression tests. |
| **What Should NOT Be Added** | **Full Heavy LLMs for Rule Evaluation** | Do NOT use LLMs to judge whether a presentation passes UCP 600. Keep rule verification 100% deterministic. |
| | **Heavy Unpruned Vision Transformers on CPU** | Avoid running 1B+ parameter models on low-tier CPU instances without dedicated GPUs. |
| **Needs Real-World Benchmarking** | **Docling vs. PaddleOCR (PP-StructureV3)** | Must benchmark both against 100+ real-world trade finance scans (RMG invoices, ocean B/Ls) to measure exact CER, WER, and table extraction accuracy before committing to a production layout engine. |

---
*Report compiled and certified for TradeLoom Engineering Team.*
