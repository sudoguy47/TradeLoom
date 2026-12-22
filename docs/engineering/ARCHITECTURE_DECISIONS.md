# TradeLoom — Architecture Decisions Log (ADR)

**Document:** `docs/engineering/ARCHITECTURE_DECISIONS.md`  
**Date:** 2026-12-15  

---

## ADR-001: Deterministic Compliance Engine Remains Sole Source of Verdict Truth
- **Decision:** Keep the 22 deterministic cross-document checks (`backend/app/services/comparison.py` & `verification/`) purely deterministic in Python (`Decimal`, normalized dates, semantic thresholds). LLMs, Pydantic AI investigations, and the 5-layer Independent Verification Pipeline may explain, critique, inspect evidence, verify regulations, and request human review, but never mutate `Finding.status` or `Finding.severity`.
- **Rationale:** Guarantees repeatable regulatory decisions even when all external LLM providers are unavailable or disabled (`local_only_policy` / offline mode).

## ADR-002: Relational Evidence Traceability & Vector Storage on SQLAlchemy/PostgreSQL Before Dedicated Graph/Vector DBs
- **Decision:** Implement Evidence Traceability (`EvidenceGraphEdge`, P1-D) and Regulatory Chunk Storage (`RegulatoryChunkRecord` with `embedding_json`, P2-A) directly on SQLAlchemy/PostgreSQL rather than deploying Neo4j or Qdrant.
- **Rationale:** Avoids operational split-brain, multi-database transaction inconsistency, and extra container complexity in Phase 1–2 while preserving clean interfaces (`build_audit_traceability_graph`, `ComplianceRAGService._effective_pool`) for future `pgvector` indexes or external stores when dataset scale warrants them.

## ADR-003: Separation of Concerns Between Temporal (Core Pipeline) and n8n (External Notifications)
- **Decision:** Temporal orchestrates internal multi-stage audit durability (retries, heartbeats, `WAITING_FOR_APPROVAL` signals); n8n handles downstream HMAC-SHA256 webhook automation and email notifications as isolated side effects.
- **Rationale:** An unavailable n8n endpoint retries safely via `NotificationLog` without invalidating completed audits; an unavailable Temporal cluster falls back cleanly when `TEMPORAL_ENABLED=false`.

## ADR-004: Explicit Non-Fabrication & Human Approval Gates for Agentic Operations
- **Decision:** Neither the Independent Verification Pipeline (P1-C) nor the Evidence Traceability Graph (P1-D) nor the MCP interface (P0-B) may fabricate missing nodes, convert unverified citations to `VERIFIED`, or execute approvals without persisted `ApprovalRecord` lineage tied to an authenticated user and revision signature.
- **Rationale:** Protects documentary credit examinations from hallucinated UCP 600 citations and unauthorized state transitions.

## ADR-005: Unified 5-Provider Model Gateway with Circuit Breaker & Tenant Policies
- **Decision:** Consolidate LLM calls under `ModelGateway` (`openai`, `gemini`, `anthropic`, `deepseek`, `llama`) with Fernet-encrypted tenant keys (`AiProviderConfig`), per-org `allowed_providers` & `local_only_policy`, thread-safe `ProviderCircuitBreaker`, Pydantic schema validation, secret redaction, and `LLMUsageLog` tracking zero raw prompt text.
- **Rationale:** Eliminates provider-specific drift across services, provides graceful local-only fallback, and enforces strict multi-tenant credential isolation.

## ADR-006: Governed Human Feedback & Offline SFT Curation (No Auto-Production Deployment)
- **Decision:** `ReviewerFeedback` enters in `pending_validation` status and requires explicit `commercial_manager`/`admin`/`owner` validation before entering curated `SFTCuratedDataset` manifests (`auto_production_deploy: false`), with deduplication and PII scrubbing.
- **Rationale:** Prevents noisy or unverified feedback from poisoning benchmark metrics or production inference routing.
