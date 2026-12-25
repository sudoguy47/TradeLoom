# TradeLoom — Verified Current Architecture

**Last Updated:** 2026-12-15  
**Alembic Schema Head:** `c9f6a3b31d07`

TradeLoom is an enterprise **Agentic Trade Compliance & Intelligence Platform** built on FastAPI, SQLAlchemy/Alembic, Pydantic AI, Temporal, MCP, n8n, and Next.js 14. Every component documented below reflects implemented code verified in the repository.

---

## 1. End-to-End System Architecture

```mermaid
flowchart LR
    UI["Next.js 14 App Router UI<br/>(/audits, /dashboard, /notifications, /eval-lab, /settings)"] -->|"JWT + X-Organization-Id"| API["FastAPI API Gateway<br/>(correlation ID + RBAC + tenant deps)"]
    MCPClient["External AI Clients<br/>(Claude Desktop / Cursor)"] -->|"MCP Streamable HTTP / SSE / stdio"| MCP["TradeLoom MCP Server<br/>(RBAC Policy + Approvals + Idempotency)"]
    API -->|"Core Audit Orchestration"| Comp["22 Deterministic Compliance Rules<br/>(UCP 600 / ISBP 821, Decimal/RapidFuzz)"]
    API -->|"Durable 10-Stage Pipeline (optional)"| Temp["Temporal Worker & Workflows<br/>(Heartbeats + WAITING_FOR_APPROVAL signal)"]
    API -->|"Unified LLM Inference"| GW["Model Gateway (5 Providers)<br/>(OpenAI, Gemini, Anthropic, DeepSeek, Llama)<br/>Circuit Breaker + Usage Logs"]
    API -->|"Verification Layers 3A-5"| Ver["Independent Verification Pipeline<br/>(Evidence + Regulatory + Critic + Aggregator)"]
    API -->|"Traceability Projection"| Graph["Evidence Traceability Graph<br/>(12 Nodes / 11 Edges, Integrity Check)"]
    API -->|"Edition-Filtered RAG"| RAG["Regulatory Knowledge Service<br/>(Hybrid Search + Rerank + Citation Verify)"]
    API -->|"Signed Webhooks & Email"| Notif["Notification Dispatcher<br/>(n8n HMAC-SHA256 + SMTP Provider)"]
    Comp --> DB[("PostgreSQL / SQLite<br/>(SQLAlchemy + Alembic c9f6a3b31d07)")]
    Ver --> DB
    Graph --> DB
    RAG --> DB
    GW --> DB
    Notif --> DB
```

---

## 2. Independent Verification & Model Gateway Flow

```mermaid
flowchart TD
    F["Deterministic Finding<br/>(Status & Severity Immutable)"] --> Inv["Layer 2: Pydantic AI Investigation Agent<br/>(4 Read-Only DB/RAG Tools)"]
    Inv --> L3A["Layer 3A: Evidence Verifier<br/>(Document / Page / ExtractedField Check)"]
    F --> L3A
    F --> L3B["Layer 3B: Regulatory Verifier<br/>(UCP 600 / ISBP 821 Citation Check)"]
    L3A --> L4["Layer 4: Independent Critic<br/>(Gap Detection + Optional ModelGateway Critic)"]
    L3B --> L4
    L4 --> L5["Layer 5: Decision Aggregator<br/>(VERIFIED | NEEDS_REVIEW | CONFLICTING_EVIDENCE |<br/>INSUFFICIENT_EVIDENCE | REGULATORY_REFERENCE_UNVERIFIED)"]
    L5 --> VE[("verifier_executions Table")]
    L4 -.->|"CriticLLMSchema via ModelRouter"| GW["ModelGateway -> CircuitBreaker -> 5 Adapters"]
```

---

## 3. Data Ownership & Key Modules

- **Core Transactional & Tenant Models:** `backend/app/models.py` (`Organization`, `User`, `OrganizationMember`, `Audit`, `Document`, `ExtractedField`, `ComparisonResult`, `RuleEvaluation`, `Finding`, `FindingComment`, `CorrectionDraft`, `ApprovalRecord`, `GeneratedReport`, `WorkflowExecution`, `NotificationLog`, `NotificationPreference`, `MCPOperationRecord`, `MCPToolAuditLog`, `ExternalMCPServer`, `AiConfiguration`, `AiProviderConfig`, `LLMUsageLog`, `VerifierExecution`, `EvidenceGraphEdge`, `RegulatoryChunkRecord`, `AuditReplayRun`, `EvalDataset`, `EvalCase`, `EvalRun`, `ReviewerFeedback`, `SFTCuratedDataset`).
- **Migrations:** `backend/alembic/versions/` (`c3e8b9d12f04` through `c9f6a3b31d07`).
- **Engineering Reports:** Full evidence and test matrices under `docs/engineering/`.
