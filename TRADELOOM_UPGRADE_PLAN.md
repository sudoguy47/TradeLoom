# TradeLoom Master Engineering Upgrade Plan

**Platform:** TradeLoom — Production-Grade Document Intelligence & Trade Finance Verification Platform  
**Target:** Production SaaS Backend & Local Desktop Engine  
**Author:** Principal Software Architect, Senior Backend & Document AI Engineer  
**Date:** 2026-11-20  
**Status:** Approved & Ready for Execution  

---

## 1. Executive Baseline & Runtime Compatibility Assessment

### 1.1 Runtime Environment
- **Python Version:** Python 3.14.7 (tags/v3.14.7:823f032, MSC v.1944 64 bit AMD64).
- **Operating System:** Windows 11 AMD64.
- **Active Servers:**
  - Backend: FastAPI on `http://127.0.0.1:8010` (PID / daemon task-961)
  - Frontend: Next.js on `http://localhost:3000` (PID / daemon task-963)
  - Database: `backend/tradeloom.db` (SQLite 3, contains live user demo data — MUST NOT be deleted)
  - Storage: `backend/storage/` (local multi-tenant file storage)

### 1.2 OCR and AI Candidates Evaluation & Benchmark Results
We evaluated candidate engines directly against Python 3.14 wheel availability, dependency footprint, license, CPU inference speed, and desktop PyInstaller compatibility:

| Candidate | License | Python 3.14 Wheel Status | Dependencies & Footprint | Evaluation Result |
| :--- | :--- | :--- | :--- | :--- |
| **RapidOCR-ONNXRuntime** | Apache 2.0 | **Direct Wheel Available** | Leverages already installed `onnxruntime` (1.32.0), `numpy` (2.5.4), `pillow` (13.0.0). Adds only `pyclipper`, `shapely`, `six` (~5MB). Models: ~15MB ONNX weights. Sub-second CPU latency. | **SELECTED as Primary Scanned OCR Engine** |
| **PyMuPDF 2.1 (Native)** | AGPL-3.0 / Commercial | **Already Installed** | Zero extra dependencies. Direct block, word, bbox, and `page.find_tables()` support. | **SELECTED as Primary Digital PDF & Table Engine** |
| **PaddleOCR / PP-StructureV3** | Apache 2.0 | High friction | Pulls in 40+ packages (`paddlex`, `opencv-contrib-python`, `modelscope`, `huggingface-hub`). Attempts to downgrade `numpy` to 2.3.5. Heavy memory footprint (>1.2GB). | Evaluated — Rejected for core runtime due to bloat & wheel downgrades; supported via modular abstraction |
| **Docling (IBM)** | MIT | High friction | Pulls in PyTorch (`torch-2.15.0`), `torchvision`, `transformers`, `accelerate`, `scipy`, `tree-sitter` (>2.5 GB download, >3GB RAM). | Evaluated — Overkill for lightweight CPU production & desktop EXE; supported via pluggable interface |
| **Surya OCR** | GPL-3.0 | Legal review barrier | GPL-3.0 copyleft license imposes distribution hazards for SaaS backend and commercial desktop distribution. | Deferred pending formal legal IP clearance |
| **Tesseract / OCRmyPDF** | Apache 2.0 / MPL 2.0 | System binary required | Requires external C++ `tesseract.exe` and Leptonica binaries installed in Windows PATH. | Secondary fallback interface available if external binary present |

**Decision:**
1. **Digital PDFs:** Upgraded PyMuPDF 2.1 native extraction extracting spatial text blocks, bounding boxes, word spans, and table detection via `page.find_tables()`.
2. **Scanned PDFs / Images:** `rapidocr-onnxruntime` utilizing existing ONNXRuntime on CPU with OpenCV preprocessing (deskewing, adaptive thresholding).
3. **Pluggable Architecture:** `BaseOCREngine` abstract interface so any engine (PaddleOCR, Docling, Tesseract) can be plugged in without changing downstream extraction code.

### 1.3 Dependency Strategy & Modern Packaging
- Create `pyproject.toml` following PEP 621 with clear separation:
  - `[project.dependencies]`: Core SaaS backend (FastAPI, SQLAlchemy, PyMuPDF, rapidfuzz, rapidocr-onnxruntime, opencv-python, alembic, etc.)
  - `[project.optional-dependencies]`:
    - `dev`: `pytest`, `pytest-asyncio`, `ruff`, `bandit`, `pip-audit`, `hypothesis`
    - `desktop`: `pywebview`, `pyinstaller`
    - `postgres`: `psycopg2-binary`, `asyncpg`
- Generate deterministic `requirements.lock` using tested versions.

### 1.4 API Contract Preservation
- 42 API endpoints captured in `backend/openapi_baseline.json`.
- All routes, method signatures, status codes, and JSON response models will maintain 100% backward compatibility.
- New capabilities (bounding boxes, table preview, OCR metadata) are added as optional additive fields.

---

## 2. Phase-by-Phase Implementation Plan

### Phase 1: Critical Correctness (Security P0 & Database Baseline)
1. **Fix Multi-Tenant RBAC in `backend/app/deps.py` & Routers:**
   - Implement `get_user_membership_for_org(db, user, org_id)`: Verifies user's exact membership in the specific tenant organization.
   - Implement resource-aware resolution:
     - Audits: Look up `Audit.organization_id`, ensure user belongs to that organization with appropriate role rank.
     - Documents: Look up `Document.audit_id` -> `Audit.organization_id`, ensure user belongs to that org.
     - Findings: Look up `Finding.audit_id` -> `Audit.organization_id`.
   - Prevent cross-tenant document, audit, and finding manipulation.
   - Support `X-Organization-Id` header for multi-org users.
   - Add negative and multi-org security regression tests in `backend/tests/security/test_rbac.py`.
2. **Database Migration Framework (Alembic):**
   - Initialize Alembic under `backend/alembic/`.
   - Configure `env.py` with SQLAlchemy Base metadata and `DATABASE_URL`.
   - Generate initial migration baseline capturing all existing tables without dropping live SQLite records.
   - Provide PostgreSQL-compatible configuration and connection pooling.
3. **Pydantic Schema Validation for LLM Extraction:**
   - Define strict Pydantic schemas in `backend/app/services/document_ai/schemas/`.
   - If an LLM suggests values, validate through Pydantic; reject hallucinated fields; attach field-level provenance and record disagreements against deterministic extractions.
4. **Fix Silent Extraction Failures:**
   - Track `extraction_method` per page: `"pymupdf_text"`, `"rapidocr_onnx"`, `"failed"`.
   - Never convert empty OCR results into silent passes. If OCR fails or is empty, flag document as `needs_review` / `insufficient_evidence`.

### Phase 2: Advanced OCR & Document Intelligence
1. **PyMuPDF Spatial Extraction Upgrade:**
   - Extract text blocks (`page.get_text("blocks")`) with bounding boxes `[x0, y0, x1, y1]`.
   - Extract words (`page.get_text("words")`) for precise word-level coordinates.
   - Detect scanned pages per-page (`has_renderable_text = len(page.get_text("text").strip()) >= 40`).
   - Extract tables via `page.find_tables()`.
2. **Modular OCR Engine Layer (`backend/app/services/document_ai/`):**
   - `ocr_engine.py`: Abstract `BaseOCREngine` with `OCRResult(text, bbox, confidence, page_num, engine_name)`.
   - `RapidOCREngine`: Production ONNX-based OCR with sub-second CPU latency.
   - `NullOCREngine`: For digital text pages.
3. **OpenCV Preprocessing (`image_preprocessing.py`):**
   - Deskew angle calculation via minimum area bounding rectangle of thresholded text components.
   - Adaptive thresholding & contrast enhancement without degrading decimal points or thin lines.
   - Coordinate mapping back to original unrotated page coordinates.

### Phase 3: Structured Financial Document Extraction
1. **Document-Specific Extractors (`backend/app/services/document_ai/extractors/`):**
   - `lc_extractor.py`: Support both SWIFT MT700 tags (`:20:`, `:31C:`, `:31D:`, `:32B:`, `:39A:`, `:41A:`, `:44A:`, `:44E:`, `:44F:`, `:44C:`, `:45A:`, `:46A:`, `:47A:`, `:50:`, `:59:`) and standard narrative bank formats.
   - `invoice_extractor.py`: Line items table, arithmetic verification (`quantity * unit_price == total`), taxes, freight, Incoterms, HS codes.
   - `packing_list_extractor.py`: Packages, carton breakdown, gross/net weight, marks and numbers, container & seal numbers.
   - `bill_of_lading_extractor.py`: B/L number, shipper, consignee, notify party, vessel, voyage, ports of loading/discharge, shipped-on-board date, clean vs claused status notation.
   - `certificate_of_origin_extractor.py`: Certificate number, exporter, consignee, country of origin, issuing chamber, origin criteria.
   - `insurance_certificate_extractor.py`: Policy number, insurer, insured amount, currency, Institute Cargo Clauses (A/B/C), effective date, claims payable location.
   - `inspection_certificate_extractor.py`: Certificate number, inspection agency, inspector, date, conformity statement, passed/failed status.
2. **Line-Item Arithmetic & Normalization:**
   - Use Python `Decimal` for all currency amounts, subtotals, line items, and quantities.
   - RapidFuzz entity matching for party names and descriptions.

### Phase 4: Deterministic Verification Engine (UCP 600 & ISBP 821)
1. **Modular Architecture (`backend/app/services/verification/`):**
   - `rules_registry.py`: Registry preserving all 16 existing rule IDs and adding traceable rules.
   - `financial_rules.py`: CUR-001, AMT-001, QTY-001, QTY-002, FIN-002, line-item math.
   - `goods_rules.py`: GDS-001, GDS-002 (UCP 600 Art. 18c vs Art. 14e).
   - `party_rules.py`: PRT-001, PRT-002, PRT-003.
   - `date_rules.py`: DAT-001, DAT-002 (UCP 600 Art. 14c 21-day presentation rule).
   - `shipment_rules.py`: B/L shipped-on-board date vs LC latest shipment date (UCP 600 Art. 20), port of loading/discharge match.
   - `insurance_rules.py`: Coverage amount verification (UCP 600 Art. 28 - CIF/CIP 110% when applicable), effective date prior to shipment.
   - `document_rules.py`: Required document presence, original count, clean transport document check (UCP 600 Art. 27).
2. **Traceable Findings:**
   - Every finding carries: `rule_id`, `governing_provision`, `severity`, `source_document_id`, `field_name`, `page_number`, `bounding_box`, `raw_value`, `normalized_value`, `explanation`.

### Phase 5: Production Reliability & SaaS Infrastructure
1. **Background Processing & Job Persistence:**
   - Store detailed execution stages and progress in `Audit` and `ExtractionRun`.
   - Graceful recovery: On backend startup, auto-recover any orphaned `"processing"` audits.
2. **PostgreSQL Compatibility:**
   - Gated connection pooling: SQLite uses `StaticPool` or standard threading; PostgreSQL uses `QueuePool(pool_size=10, max_overflow=20)`.
3. **Structured Logging & Observability:**
   - Request correlation IDs (`X-Correlation-ID`) across API handlers, extraction pipelines, and audit runs.
   - No sensitive passwords, full secret tokens, or private key leakage in logs.

### Phase 6: Testing, Benchmarking & Verification
1. **Automated Pytest Suite (`backend/tests/`):**
   - `conftest.py`: Isolated in-memory SQLite fixtures.
   - `security/test_rbac.py`: Multi-tenant isolation, cross-tenant 404/403 tests.
   - `unit/test_normalization.py`: Decimal math, RapidFuzz string comparison.
   - `unit/test_extraction.py`: SWIFT MT700 and 7 document types.
   - `unit/test_verification.py`: Verification rules with known clean and discrepancy cases.
2. **Security & Quality Audits:**
   - Ruff linting.
   - Bandit security scan.
   - pip-audit vulnerability analysis.
   - Existing smoke tests & full system audit scripts.
3. **OCR Benchmark Script (`backend/benchmark_ocr.py`):**
   - Benchmarking digital vs scanned PDF extraction latency, word counts, and bounding box retention.
4. **Final Deliverable:**
   - `TRADELOOM_UPGRADE_REPORT.md` documenting all 17 required sections.

---

## 3. Risk Mitigation & Desktop Compatibility
- The desktop application (`dist/TradeLoom-UCP600.exe`) imports `app.services.*`.
- Backward-compatible facades are maintained in `extraction.py` and `comparison.py` so legacy imports continue functioning without breakages.
- Zero breaking changes to existing REST response contracts.
