# TradeLoom Extraction Schema & Persistence Contract

## `ExtractedField` Persistence Model (`backend/app/models.py`)

Table: `extracted_fields` (unique constraint on `(document_id, field)`).

| DB Column | Canonical / API Alias | Type | Nullable | Notes |
|---|---|---|---|---|
| `id` | `id` | `String` (UUID) | No | Primary key |
| `document_id` | `document_id` | `String` (FK `documents.id`) | No | Source document |
| `extraction_run_id` | `extraction_run_id` | `String` (FK `extraction_runs.id`) | Yes | Pipeline run provenance |
| `field` | `field_name` | `String(120)` | No | ORM `synonym("field")` |
| `raw_value` | `original_value` | `Text` | Yes | ORM `synonym("raw_value")` |
| `normalized_value` | `normalized_value` | `Text` | Yes | Normalized representation |
| `page` | `page_number` | `Integer` | Yes | 1-indexed page or `NULL` |
| `evidence_text` | `evidence_text` | `Text` | Yes | Source text excerpt |
| `bounding_box` | `bounding_box` | `JSON` (`list[float]`) | Yes | `[x0, y0, x1, y1]` or `NULL` |
| `extraction_method` | `extraction_method` | `String(60)` | Yes | `swift_mt700`, `heuristic`, `llm_grounded`, `deterministic_and_llm_confirmed`, etc. |
| `confidence` | `confidence` | `Float` | Yes | `0.0–1.0` or `NULL` |
| `is_valid` | `is_valid` | `Boolean` | Yes | Domain validity flag or `NULL` |
| `validation_status` | `validation_status` | `String(30)` | Yes | `valid`, `invalid`, `unverified`, `needs_review`, or `NULL` |
| `verification_status` | `verification_status` | `String(20)` | Yes | Human workflow status: `pending`, `verified`, `corrected`, `needs_review` |
| `disagreement_notes` | `disagreement_notes` | `Text` | Yes | Deterministic vs LLM disagreement details |
| `created_at` | `created_at` | `DateTime(tz)` | Yes | Creation timestamp |
| `updated_at` | `updated_at` | `DateTime(tz)` | Yes | Last update timestamp |

## Pydantic Provenance Models (`app/services/document_ai/evidence.py`)

- `ExtractedFieldResult`: extractor output DTO carrying `field`, `raw_value`, `normalized_value`, `confidence`, `page`, `evidence_text`, `bbox`, `extraction_method`, `is_valid`, `validation_status`, `disagreement_notes` (and `discrepancy_notes` alias).
- `PersistedExtractedFieldSchema`: `from_attributes=True` schema validated against persisted `ExtractedField` rows.

## Repository Layer (`app/services/audit_service.py`)

- `save_extracted_fields(db, document, fields, run_id=None)` is the single persistence entrypoint used by `extract_document()`, `run_audit_pipeline()`, `PATCH /documents/{id}/classification`, and `POST /documents/{id}/reprocess`.
- Missing metadata (`bounding_box`, `is_valid`, `validation_status`, `disagreement_notes`, `confidence`, `page`) is persisted as `None` (`NULL`) and never fabricated.

## Canonical Document Schema & Field Alignment (Phase 3)

All 7 Pydantic schemas (`backend/app/services/document_ai/schemas/`) use nullable or empty defaults rather than fabricated values (`currency=""`, `unit=""`, `number_of_originals=""`, `is_clean_on_board=None`, `is_approved=None`, `is_certified=None`, `coverage_percentage=None`):

- **LC Reference**: `lc_number` on `lc`; `lc_reference` on `commercial_invoice`, `packing_list`, `bill_of_lading`, `certificate_of_origin`, `inspection_certificate`, and `insurance_certificate`.
- **Packing List**: `packing_list_date`, `total_quantity`, `total_cartons`, `total_packages`, `gross_weight`, `net_weight`, `measurement`, `goods_description`, `marks_and_numbers`, `lc_reference`, `invoice_reference`.
- **Commercial Invoice**: `invoice_number`, `invoice_date`, `exporter`, `buyer`, `lc_reference`, `po_reference`, `country_of_origin`, `currency`, `total_amount`, `unit_price`, `quantity`, `incoterms`, `goods_description`, `gross_weight`, `net_weight`.
- **Bill of Lading**: `bl_number`, `lc_reference`, `carrier`, `shipper`, `consignee`, `notify_party`, `vessel`, `voyage_number`, `place_of_receipt`, `port_of_loading`, `port_of_discharge`, `place_of_delivery`, `shipped_on_board_date`, `clean_on_board_status`, `freight_terms`, `goods_description`, `number_of_originals`, `total_packages`, `gross_weight`, `measurement`, `marks_and_numbers`.
- **Certificate of Origin**: `certificate_number`, `issue_date`, `country_of_origin`, `exporter`, `consignee`, `issuing_authority`, `goods_description`, `lc_reference`, `invoice_reference`, `quantity`, `gross_weight`, `marks_and_numbers`.
- **Inspection Certificate**: `certificate_number`, `inspection_date`, `lc_reference`, `inspection_location`, `inspector_name`, `inspection_agency`, `goods_inspected`, `quantity_inspected`, `conformity_statement`.
- **Insurance Certificate**: `policy_number`, `issue_date`, `effective_date`, `expiry_date`, `insurance_company`, `insured_party`, `beneficiary`, `lc_reference`, `currency`, `insured_amount`, `coverage_percentage`, `coverage_type`, `claims_payable_location`, `shipment_details`.
