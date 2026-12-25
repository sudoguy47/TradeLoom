# TradeLoom Bug Audit

Tracked bugs verified directly against source code, `sample_documents/`, and test execution.

## P0 — Persistence & Provenance
- **[FIXED in Phase 1] `ExtractedField` provenance loss** (`app/models.py`, `app/services/audit_service.py`, `app/services/extraction.py`, `app/routers/documents.py`): `bounding_box`, `extraction_method`, `is_valid`, `validation_status`, `disagreement_notes`, and `created_at` were omitted from `ExtractedField` and discarded on DB save; `reclassify`/`reprocess` duplicated persistence logic.
- **[OPEN] Router vs ORM drift on `FindingComment` and `CorrectionDraft`** (`app/models.py` vs `app/routers/findings.py`): `FindingComment` defines `user_id` (not `author_id`/`comment_type`) and `CorrectionDraft` omits `document_type`/`target_field`.

## P0 — Evidence Grounding
- **[FIXED in Phase 2] 20-char prefix matching in `llm_extract`** (`app/services/extraction.py`): replaced with `ground_value_in_pages()` supporting whitespace, multiline, numeric, currency, percentage, date (including SWIFT `YYMMDD`), and controlled OCR-error matching while preserving verbatim source text.
- **[FIXED in Phase 2] Naive `_find_bbox_for_text()` anchoring** (`app/services/document_ai/extractors/lc_extractor.py`, `evidence.py`): replaced with `locate_evidence()` supporting `anchor_text` disambiguation, tightest multi-block union bboxes, OCR boxes, and non-fabrication (`(None, None, "")` on miss). *(Extractor-specific anchor calls will be wired per extractor in Phase 3.)*

## P0 — Document Extractors (Verified on `sample_documents/`)
- **[FIXED in Phase 3] `LCExtractor`**: fixed narrative date parsing (`issue_date`, `expiry_date`, `expiry_place`, `latest_shipment_date`), `tolerance`, `quantity`, `issuing_bank`, `advising_bank`, bounded `required_documents` & `goods_description`, and anchored `port_of_loading`/`port_of_discharge` bounding boxes.
- **[FIXED in Phase 3] `InvoiceExtractor`**: fixed `goods_description` & `incoterms` over-capture, added `unit_price` (labeled + table fallback), `country_of_origin`, `po_reference`, removed `"USD"` currency fabrication, and standardized `lc_number` -> `lc_reference`.
- **[FIXED in Phase 3] `PackingListExtractor`**: added `goods_description` & `measurement`, fixed `Marks & Numbers` multiline extraction, aligned field names (`packing_list_date`, `total_quantity`, `total_cartons`, `gross_weight`, `net_weight`, `lc_reference`).
- **[FIXED in Phase 3] `BillOfLadingExtractor`**: prioritized `On Board Date` over `Date of Issue`, anchored `port_of_discharge` cleanly, split `vessel`/`voyage_number`, added `carrier`, `freight_terms`, `goods_description`, `total_packages`, `measurement`, `number_of_originals`, preserved commodity false-positive guards, and removed fabricated `evidence_text`.
- **[FIXED in Phase 3] `CertificateOfOriginExtractor`**: fixed multiline `issuing_authority` (`Certified By:\nDHAKA CHAMBER OF COMMERCE & INDUSTRY`) and added `goods_description`, `lc_reference`, `quantity`, `gross_weight`, `marks_and_numbers`.
- **[FIXED in Phase 3] `InspectionExtractor`**: prevented agency truncation inside certificate numbers, split `inspection_agency` from `inspector_name`, added `inspection_date` (`Date of Issue` fallback) and `goods_inspected`, and bounded `conformity_statement`.
- **[FIXED in Phase 3] `InsuranceExtractor` & `InsuranceCertificateSchema`**: added `insurance_company`, `beneficiary`, `expiry_date`, `coverage_percentage`, `lc_reference`, `claims_payable_location`, `shipment_details`; removed fake default values (`currency="USD"`, `coverage_percentage=110.0`).
- **[FIXED in Phase 3] `classify_document` & image uploads**: replaced substring filename matching with content-first + token-bounded filename fallback (`welcome.pdf`, `blank.pdf`, `cookbook.pdf`, `invitation.pdf` safely classify as `"other"`); added RapidOCR image support in `extract_pages()` and `documents.py`.

## P0 — Comparison & Rule Engine Consistency
- **[FIXED in Phase 4] `SHP-001` stub**: replaced placeholder `check_ports_consistency()` in `comparison.py` with the real implementation in `verification/shipment_rules.py` supporting `normalize_port()`, `RESULT_NA` when B/L absent, `RESULT_INSUFFICIENT` when ports missing, and bounding-box evidence preservation.
- **[FIXED in Phase 4] Duplicate/divergent rule functions**: consolidated all 6 financial/weight checks in `verification/financial_rules.py` and delegated `comparison.py` to them, enforcing UCP 600 Art. 30(b) 0% discrete-unit tolerance and decimal LC tolerances consistently.
- **[FIXED in Phase 4] False findings, version scoping, matrix drift & health scoring**: fixed `ComparisonContext._load()` to load active latest-version documents only and preserve quantity units from `raw_value`; refactored `get_comparison_matrix()` to normalize comparable fields and separate document-specific rows (`12 match, 2 mismatch, 38 partial` on `sample_documents/` vs `0 match, 7 mismatch, 50 partial`); wired valid `ComparisonResult` rule outcomes and evidence-gap separation into `get_audit()` health scoring.

## P0 — Confidence & AI Status Semantics
- **[FIXED in Phase 5] `confidence_score = 1.0` on failed/unavailable investigations**: removed `default=1.0` from `FindingInvestigation.confidence_score`, `DiscrepancyInvestigationResult`, `EvidenceSpan`, and `ExtractedFieldResult` (with Alembic migration `b2d7f1a43c90`); removed `inv.confidence_score or 1.0` coercion in `serialize_investigation()` and `avg_confidence` fabrication in `docs_service.py`.
- **[FIXED in Phase 5] Offline/warning AI status & explainable confidence**: offline unconfigured AI now emits `status="unavailable"` with `confidence_score=None`; failed/timed-out runs emit `status="failed"` with `confidence_score=None`; `validate_investigation_result()` separates model confidence, extraction confidence, evidence verification, regulatory grounding, and deterministic rule certainty (`completed`, `completed_with_warnings`, `inconclusive`).

## P1 — Security, Offline AI, RAG & Test Baseline
- **[OPEN — Phase 6] Security & config exposure**: `/api/v1/ruleset` exposes `llm_provider`; `GET /org/ai-settings` allows `viewer` role to view key hints/presence; `update_ai_settings` crashes with `AttributeError` for `anthropic`/`deepseek`/`llama`; `runner.py` exposes raw exceptions in `error_message`.
- **[OPEN — Phase 7] RAG limitations**: small static corpus without source/version metadata; `multi_step_retrieval()` fabricates default citations; `_verify_regulatory_reference()` uses permissive substring matching.
- **[OPEN — Baseline Tests] Existing suite failures**: `test_temporal_workflow_e2e_with_test_environment` requires internet download; `test_docs_content_access_control_and_team` expects `>= 4` team members; `test_mcp_security.py` requires 2 orgs in live DB.
