# TradeLoom Production SFT Dataset — Schema

Version 2.1.0. All examples are **synthetic** (no real customers, accounts, or documents).
`messages` is the training source; metadata lives outside the conversation.

## Envelope (one JSON object per line)

```json
{
  "id": "tl-000001",
  "task_type": "investigation | extraction",
  "scenario": "cross_document_quantity_mismatch",
  "expected_input": {},
  "expected_output": {},
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "<strict JSON string>"}
  ],
  "quality": {
    "verification_status": "verified",
    "regulatory_status": "corpus_verified | no_reference | not_applicable",
    "transaction_group_id": "TXN-2026-000123",
    "rule_id": "AMT-001 | required_field | null (extraction)",
    "bucket": "cross_document_discrepancy | financial_discrepancy | missing_or_insufficient_evidence | ambiguous_human_review | valid_presentation | ocr_degraded | missing_fields",
    "expected_validator_status": "completed | completed_with_warnings | inconclusive | null (extraction)",
    "synthetic_or_real": "synthetic"
  }
}
```

`expected_input`/`expected_output` are parsed forms of the user/assistant messages
(investigation user is a JSON string; extraction `expected_input` is
`{document_type, target_fields, document_text}`). Trainers should use `messages` only.

Deliberately **excluded** from conversations (backend-internal, not decision-relevant):
UUIDs (short synthetic `doc-…`/`finding-…` ids are used), bounding boxes, extraction-run
ids, API wrappers (`InvestigationResponse` envelope), token/latency fields, timestamps.

## Task A — Investigation (1,700 examples)

Assistant = `DiscrepancyInvestigationResult`
(`backend/app/services/discrepancy_ai/schemas.py:36-55`), the Pydantic-AI `output_type`.

- Required: `discrepancy_id, discrepancy_type, severity, explanation,
  affected_documents[], affected_fields[], suggested_review_action`.
- Defaulted: `evidence[]=[]`, `relevant_reference=null`, `uncertainty_notes=null`,
  `confidence_score=null`, `is_conclusive=false`, `confidence_explanation=null`.
- Nested `EvidenceItem`: `document_id, filename, field, value (normalized), evidence_text`
  required; `page>=1`, `is_verified=false` in targets (backend validator re-verifies and rewrites).
- Nested `RegulatoryReference`: `regulation, article, title, citation_text` required;
  `chunk_id`, `relevance_score∈[0,1]` optional; `is_verified=false` in targets.
- **Enums: none exist in code** (`severity`/`discrepancy_type` are free strings).
  Training convention: `severity` and `discrepancy_type` mirror the input finding's
  severity/category exactly; the deterministic engine remains sole compliance authority.
- `confidence_score` in targets is pre-calibrated to the backend validator's caps
  (`validator.py`): conclusive ≤ support cap (evidence-verification × extraction ×
  regulatory grounding), warnings ≤0.75, inconclusive ≤0.50 (≤0.25 with zero verified evidence).
- `confidence_explanation` is `null` in targets; the backend validator overwrites it.

User input (single-turn adaptation of the tool-calling runtime — tool *return shapes* inlined):
`{finding{…}, documents[{document_id,filename,document_type}], evidence[{document_id,filename,document_type,field,raw_value,normalized_value,page,evidence_text,validation_status,confidence[,disagreement_notes]}], retrieved_regulatory_rules[{chunk_id,regulation,article,title,content,score}]}`.
The three layers stay distinct: finding = deterministic verdict to mirror;
evidence = extracted fields to cite verbatim; retrieved rules = cite-only corpus chunks.

Rules covered (backend `comparison.CHECKS` ids): CUR-001, AMT-001, QTY-001, QTY-002,
GDS-001, GDS-002, PRT-001/002/003, REF-001/002, WGT-001, FIN-002, DAT-001, DAT-002,
SHP-001, SHP-002, SHP-003, INS-001, INS-002, COO-001, ISP-001, plus synthetic
`required_field` and `required_document` findings (no rule_id in backend; encoded as such).
Severity mirrors backend function severities where they override registry defaults
(e.g. INS-001 amount branch `high`, WGT-001 `high`, COO-001 LC branch `critical`).

Regulatory citations come only from the backend corpus
(`rag.chunking.chunk_regulatory_corpus`, 34 chunks; e.g. `UCP_600_Article_18_7_0`,
`ISBP_821_Paragraph_M1-M3_19_0`, Article 28 sub-chunks `_10_2`/`_10_3`), copied
verbatim into `citation_text`. REF-001/REF-002 cite `null` (no corpus chunk governs
LC-reference citation) — `regulatory_status:"no_reference"`. Corpus texts are excerpts,
not complete ICC publications; verification means exact match to this corpus.

## Task B — Extraction (800 examples)

Assistant = the per-document Pydantic schema (`document_ai/schemas/`):
`LCSchema` (26 fields), `InvoiceSchema` (23), `PackingListSchema` (18),
`BillOfLadingSchema` (25), `CertificateOfOriginSchema` (15),
`InsuranceCertificateSchema` (14), `InspectionCertificateSchema` (11).
All fields defaulted (`""`/`null`/`[]`); absent fields use the schema default for their
type. Dates `YYYY-MM-DD`; amounts numeric (no symbols/separators); currencies ISO codes.
OCR noise corrupts labels/long words only — digit tokens stay intact because the
backend grounder (`ground_value_in_pages`/`_ocr_fold`) rejects homoglyph-corrupted
numerics (verified limitation, see below). Unreadable/absent fields are null/empty, never guessed.

Compliant/valid presentations are represented **in this task only**: the backend creates
no Finding (hence no investigation) for passing checks. Investigation-side
"not supported" behaviour is taught via contradictory-evidence cases where a
review finding exists but evidence contradicts it — the model must not override
the deterministic verdict, only recommend human false-positive resolution.

## Splits

train 2,000 / validation 250 / test 250 (80/10/10), assigned by
`transaction_group_id` hash quota. Each group is a single synthetic transaction;
no group crosses splits (validator-verified). Templates/rendering styles are shared
across splits (backend document formats are finite); transactions, values, parties
combinations are disjoint and unseen in test.

## Known limitations (honest)

1. **Backend grounding vs OCR digits:** `ground_value_in_pages` returns `None` for
   homoglyph-corrupted numerics (`1OO%`, `1O,OOO`); dataset OCR noise therefore avoids
   digit corruption until the backend folder is fixed. `llm_extract` also `str()`-flattens
   nested lists (`line_items`/`items`) — targets emit schema-correct lists regardless.
2. **`LCSchema` duplicate alias:** `required_documents` populated, `documents_required=""`.
3. **Near-duplicates:** raw user-text Jaccard>0.90 pairs (701) are inflated by identical
   retrieved corpus text (backend behaviour). Adjusted metric (excluding retrieved
   text and finding boilerplate): **0 pairs, 0 cross-split** after the readiness-review
   removal of 18 redundant records (9 near-duplicate components; final total 2,482).
   Exact duplicates: 0. Leaked transaction groups: 0.
   Confidence note: target confidences are the backend validator's caps applied to
   synthetic sampled raw confidences (completed 0.70–0.95, warnings 0.70–0.75,
   inconclusive 0.25–0.50) — cap-consistent by recomputation (0 mismatches), but
   **not empirically calibrated** against any real model's outputs; the backend
   recomputes/caps confidence at inference regardless.
4. Investigation inputs are synthetic structured field-sets derived from the
   deterministic check definitions, not PDF renders; extraction inputs are rendered
   document texts. All regulatory interpretations are bounded to the 34-chunk corpus.
5. `verified` = machine-verified (backend schema + evidence exact-match/grounding +
   corpus exact-match + metadata assertions), not human-labelled.

## Rebuild / validate

```powershell
python dataset_engineering/production_sft/build_dataset.py
python datasets/production_sft/validate_dataset.py
```

Generation seed ranges are deterministic per transaction sequence; the builder is
kept separate from the dataset (`dataset_engineering/production_sft/`).
