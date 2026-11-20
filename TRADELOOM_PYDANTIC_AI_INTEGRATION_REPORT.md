# TradeLoom — Pydantic AI Integration Report

**Author:** Senior Python AI Engineer & Principal Backend Architect  
**Project:** TradeLoom  
**Date:** November 20, 2026  
**Status:** Implemented, Verified, and Ready for Review  

---

## 1. Existing AI Architecture Findings

Prior to this integration, TradeLoom's AI architecture consisted of:

1. **Imperative LLM Extraction (`_llm_call` in `app/services/extraction.py`)**:
   - Manually constructed raw HTTP POST requests via `httpx` to various provider endpoints (OpenAI, Gemini, Anthropic, DeepSeek, Llama/Ollama).
   - Prompts were assembled through manual string concatenation (`<<<{full_text}>>>`), requiring regular expression stripping (`re.sub(r"^```(json)?|```$", ...)`) and raw `json.loads()` deserialization.
   - While effective for initial text extraction, this approach lacked typed conversational structure, tool-calling capabilities, dependency injection, and automatic validation error recovery.

2. **Multi-Tier AI Provider Resolution (`app/services/ai_config.py`)**:
   - Supported a 3-tier resolution order: Organization-level encrypted credentials in `AiConfiguration` (Fernet-encrypted), fallback server environment variables (`LLM_PROVIDER`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, etc.), and an offline deterministic mode.
   - This provider configuration is well-structured and was reused without duplication.

3. **Deterministic Verification Ground Truth**:
   - The core verification engine (`app/services/comparison.py` and `app/services/verification/`) evaluates UCP 600 Articles (14, 18, 20, 28) and ISBP 821 standard banking practices deterministically.
   - Findings were generated with static text templates (`"Verified value: X vs expected Y. Governing reference: Z"`), leaving the human examiner to manually reconcile cross-document evidence, page provenance, and statutory nuances.

---

## 2. Pydantic AI Integration Design

Pydantic AI was introduced specifically for the **AI Discrepancy Investigation Agent**, avoiding duplication of OCR, spatial text extraction, or deterministic compliance rules.

```
+-----------------------------------------------------------------------------------+
|                            TradeLoom Processing Pipeline                          |
+-----------------------------------------------------------------------------------+
                                          |
  1. Document Upload & RapidOCR           v
  2. Classification & Field Extraction    v
  3. Normalization & LC Upsert            v
  4. Deterministic UCP 600 Verification   v  (SOLE SOURCE OF COMPLIANCE TRUTH)
                                          |
                                          +-----------------------------------------+
                                          | Discrepancy Findings Raised             |
                                          +-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|               Pydantic AI Discrepancy Investigation Agent                         |
|                   (Agent[InvestigationDeps, DiscrepancyInvestigationResult])      |
+-----------------------------------------------------------------------------------+
        |                                       |
        | Tool Call: retrieve_regulatory_rule   | Tool Call: get_cross_document_evidence
        v                                       v
+--------------------------------+   +----------------------------------------------+
| Compliance RAG Service         |   | Extracted Fields DB                          |
| - UCP 600 Articles             |   | - Cross-document fields (Invoice, BL, LC)   |
| - ISBP 821 Practice Rules      |   | - Physical page numbers & evidence snippets  |
+--------------------------------+   +----------------------------------------------+
        |                                       |
        +-------------------+-------------------+
                            |
                            v
+-----------------------------------------------------------------------------------+
|           Post-Execution Ground-Truth Validation (validator.py)                   |
|  - Validates document IDs and field existence against actual DB records          |
|  - Verifies cited UCP 600 / ISBP 821 articles against official RAG corpus         |
|  - Rejects hallucinated claims; marks incomplete evidence as 'inconclusive'      |
+-----------------------------------------------------------------------------------+
                            |
                            v
+-----------------------------------------------------------------------------------+
|                   Persisted FindingInvestigation Entity                           |
|  - finding_id, audit_id, organization_id                                          |
|  - status: 'completed' | 'inconclusive' | 'failed'                                |
|  - Structured DiscrepancyInvestigationResult JSON                                 |
|  - Token consumption: prompt_tokens, completion_tokens, total_tokens              |
|  - Latency (ms), provider, model name, and error message                          |
+-----------------------------------------------------------------------------------+
                            |
                            v
+-----------------------------------------------------------------------------------+
| Human Review Dashboard (GET /api/v1/findings/{id}/investigation)                  |
| Displays AI Diagnostic Certainty, Statutory Quotations, and Actionable Guidance   |
+-----------------------------------------------------------------------------------+
```

### Key Architectural Tenets & Mandatory Corrections

1. **Deterministic Authority**: The AI agent has zero authority to alter finding severity, status (`open`, `confirmed`, `resolved`), or rule references. AI diagnostic confidence is explicitly documented as investigative certainty, not compliance confidence.
2. **Evidence Grounding & Anti-Fabrication**: Every cited piece of evidence is verified against `Document` and `ExtractedField` rows. If an evidence item cannot be verified in the presentation database, it is marked `is_verified=False`, the investigation is flagged `is_conclusive=False`, and an explicit warning is attached to `uncertainty_notes`.
3. **Statutory Reference Verification**: Regulatory citations are checked against the ICC UCP 600 and ISBP 821 chunks in `ComplianceRAGService`. If an agent invents an article number, it is flagged as unverified and the investigation becomes inconclusive.
4. **Dedicated Persistence Entity**: Rather than a fragile JSON column on `Finding`, a dedicated `FindingInvestigation` model was created to record full version history, execution status, latency, token consumption, and audit trails.
5. **Strict Multi-Tenancy & RBAC**: Triggering an investigation requires `min_role="auditor"`, while viewing results requires `min_role="viewer"`. Every database query in agent tools strictly scopes to `Document.audit_id == ctx.deps.audit_id`.
6. **Failure Resilience**: If an LLM provider fails or times out (30s timeout), the state is recorded as `status="failed"`, `error_message=str(e)`. The system never fabricates placeholder text or overwrites prior successful investigations.

---

## 3. Files Created and Modified

| File | Status | Description |
|---|---|---|
| `backend/requirements.txt` | Modified | Added `pydantic-ai>=2.71.0` dependency. |
| `backend/app/models.py` | Modified | Added `FindingInvestigation` entity tracking finding investigations, latency, token usage, and status. |
| `backend/app/services/discrepancy_ai/schemas.py` | Created | Pydantic v2 schemas: `DiscrepancyInvestigationResult`, `EvidenceItem`, `RegulatoryReference`, `InvestigationRequest`, `InvestigationResponse`, `BatchInvestigationResponse`. |
| `backend/app/services/discrepancy_ai/model_factory.py` | Created | Model factory bridging TradeLoom's `AiConfig` to Pydantic AI `OpenAIChatModel`, `GoogleModel`, `AnthropicModel`, and `TestModel`. |
| `backend/app/services/discrepancy_ai/agent.py` | Created | Pydantic AI `Agent[InvestigationDeps, DiscrepancyInvestigationResult]` with tools for finding details, cross-document evidence, regulatory RAG search, and document listings. |
| `backend/app/services/discrepancy_ai/validator.py` | Created | Post-execution validation verifying evidence against database records and regulatory provisions against the ICC RAG corpus. |
| `backend/app/services/discrepancy_ai/runner.py` | Created | Async and sync runners handling execution, idempotency, timeouts, token tracking, persistence, and batch operations. |
| `backend/app/services/discrepancy_ai/__init__.py` | Created | Package exports for the discrepancy AI module. |
| `backend/app/routers/findings.py` | Modified | Added `POST /findings/{id}/investigate`, `GET /findings/{id}/investigation`, and `GET /findings/{id}/investigations`. |
| `backend/app/routers/audits.py` | Modified | Added `POST /audits/{id}/investigate-discrepancies` for audit-level batch investigations. |
| `backend/tests/ai/test_pydantic_ai_investigation.py` | Created | 10 unit and integration tests covering structured output, fabricated evidence rejection, invalid references, missing evidence, failure resilience, idempotency, batch execution, RBAC, and sensitive data protection. |
| `frontend/src/lib/types.ts` | Modified | Added TypeScript interfaces for `FindingInvestigation`, `InvestigationEvidence`, `RegulatoryReference`, and `BatchInvestigationResponse`. |
| `frontend/src/app/audits/[id]/page.tsx` | Modified | Added Pydantic AI Investigation Card in `FindingCard` and batch investigation button in `FindingsTab` following Linear Precision design rules. |

---

## 4. Agent and Output Schema Design

### 4.1 Output Schema (`DiscrepancyInvestigationResult`)

```python
class EvidenceItem(BaseModel):
    document_id: str
    filename: str
    page: int
    field: str
    value: str
    evidence_text: str
    is_verified: bool = True

class RegulatoryReference(BaseModel):
    regulation: str  # "UCP 600" or "ISBP 821"
    article: str     # e.g., "Article 18"
    title: str       # e.g., "Commercial Invoice"
    citation_text: str
    chunk_id: Optional[str] = None
    relevance_score: float = 1.0
    is_verified: bool = True

class DiscrepancyInvestigationResult(BaseModel):
    discrepancy_id: str
    discrepancy_type: str
    severity: str
    explanation: str
    affected_documents: List[str]
    affected_fields: List[str]
    evidence: List[EvidenceItem] = Field(default_factory=list)
    relevant_reference: Optional[RegulatoryReference] = None
    suggested_review_action: str
    uncertainty_notes: Optional[str] = None
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)
    is_conclusive: bool = True
```

---

## 5. Provider Configuration Instructions

Pydantic AI automatically resolves the active provider through TradeLoom's existing configuration system:

### Option A: Organization Settings (UI / Database)
In TradeLoom UI -> **Settings -> AI Configuration**, configure an organization key:
- **Provider**: `OpenAI`, `Gemini`, or `Anthropic`
- **Model**: e.g., `gpt-4o-mini`, `gemini-1.5-flash`, `claude-3-5-sonnet-20241022`
- **API Key**: Entered securely (encrypted at rest with Fernet in the SQLite/Postgres DB)

### Option B: Environment Variables (`backend/.env`)
```ini
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini

# Or Gemini:
# LLM_PROVIDER=gemini
# GEMINI_API_KEY=AIza...
# GEMINI_MODEL=gemini-1.5-flash

# Or Anthropic:
# LLM_PROVIDER=anthropic
# ANTHROPIC_API_KEY=sk-ant-...
# CLAUDE_MODEL=claude-3-5-sonnet-20241022
```

---

## 6. Actual Test Results

All **78 automated tests** in TradeLoom passed with 100% success rate:

```
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0
rootdir: /media/sudoguy/D85E92735E9249E0/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend
collected 78 items

backend/tests/adversarial/test_adversarial_extraction.py: 3 passed
backend/tests/adversarial/test_adversarial_pipeline.py: 3 passed
backend/tests/adversarial/test_adversarial_rules.py: 3 passed
backend/tests/adversarial/test_adversarial_security.py: 2 passed
backend/tests/ai/test_pydantic_ai_investigation.py: 10 passed
  - test_investigation_valid_structured_output PASSED
  - test_investigation_fabricated_evidence_rejected PASSED
  - test_investigation_unsupported_regulatory_reference_rejected PASSED
  - test_investigation_missing_evidence_marked_inconclusive PASSED
  - test_investigation_provider_failure_resilience PASSED
  - test_investigation_idempotency_duplicate_prevention PASSED
  - test_batch_investigate_audit_discrepancies PASSED
  - test_investigation_api_tenant_isolation_and_rbac PASSED
  - test_investigation_invalid_output_retries_exceeded PASSED
  - test_investigation_sensitive_data_protection PASSED
backend/tests/automation/test_n8n_notifications.py: 7 passed
backend/tests/automation/test_temporal_workflow.py: 5 passed
backend/tests/ocr/test_ocr_pipeline.py: 3 passed
backend/tests/security/test_rbac.py: 6 passed
backend/tests/test_multi_llm.py: 5 passed
backend/tests/test_rag.py: 5 passed
backend/tests/unit/test_extraction.py: 7 passed
backend/tests/unit/test_normalization.py: 7 passed
backend/tests/unit/test_recovery.py: 1 passed
backend/tests/unit/test_verification.py: 11 passed

======================== 78 passed, 1 warning in 9.91s =========================
```

Frontend production build (`npm run build`):
- Compiled successfully with 14 static and dynamic routes.
- Zero TypeScript compiler errors.

---

## 7. Token Usage & Latency Measurement Approach

1. **Token Measurement**: Standardized across providers via Pydantic AI's `run_result.usage`:
   - `prompt_tokens = usage.input_tokens`
   - `completion_tokens = usage.output_tokens`
   - `total_tokens = usage.input_tokens + usage.output_tokens`
2. **Latency Tracking**: Measured using high-resolution monotonic clocks (`time.perf_counter()`).
3. **Database Auditability**: Persisted in `finding_investigations` table (`prompt_tokens`, `completion_tokens`, `total_tokens`, `latency_ms`).
4. **UI Telemetry**: Displayed in the investigation card footer for transparency:
   `Model: openai/gpt-4o-mini · Tokens: 412 in / 148 out (560 total) · Latency: 842ms`

---

## 8. Security Considerations

1. **Multi-Tenant Scoping**: All tool queries strictly filter by `Document.audit_id == ctx.deps.audit_id`. Attempting to query cross-tenant evidence returns an empty list.
2. **Access Control (RBAC)**:
   - `POST /findings/{id}/investigate`: Enforces `min_role="auditor"` (viewers cannot consume LLM quota).
   - `GET /findings/{id}/investigation`: Requires `min_role="viewer"`.
3. **Sensitive Data Protection**: Passwords, hashes, and internal keys are never included in prompts or investigation records.
4. **Anti-Hallucination Guardrails**: Claims that fail database validation or RAG regulatory verification are rejected and automatically flagged as unverified in `uncertainty_notes`.

---

## 9. Known Limitations

1. **Live Provider API Keys**: Automated CI/CD runs use `pydantic_ai.models.test.TestModel` for isolated deterministic execution. Real API calls in production require valid provider keys and network access.
2. **Idempotency Window**: Investigations are cached for 15 minutes by default; users can pass `{ "force": true }` to execute an on-demand re-investigation when desired.
