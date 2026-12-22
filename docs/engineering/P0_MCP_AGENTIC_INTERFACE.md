# TradeLoom — Phase 2 (Track P0-B) MCP Agentic Interface Engineering Report

**Document:** `docs/engineering/P0_MCP_AGENTIC_INTERFACE.md`  
**Phase:** Phase 2 — Track P0-B (MCP Action Tools, Approval Permissions & Outbound MCP Client)  
**Date:** 2026-12-15  

---

## 1. Status Summary

| Capability | Status | Verification Summary |
|---|---|---|
| Centralized MCP permission policy & RBAC matrix | **IMPLEMENTED & VERIFIED** | Enforced via `MCP_PERMISSION_POLICY` & `enforce_mcp_policy()` across all 23 tools; verified in `tests/mcp/test_mcp_agentic_p0b.py` and `test_mcp_security.py`. |
| 8 Read-only MCP tools | **IMPLEMENTED & VERIFIED** | `get_audit_status`, `get_audit_findings`, `get_finding_details`, `get_document_metadata`, `get_verification_report`, `get_risk_summary`, `compare_audits`, `get_investigation_history`. |
| 9 Action MCP tools with async job tracking & idempotency | **IMPLEMENTED & VERIFIED** | `start_document_audit`, `investigate_finding`, `investigate_multiple_findings`, `generate_audit_report`, `draft_correction`, `validate_correction`, `request_human_approval`, `create_audit_revision`, `trigger_approved_notification`. |
| 6 Workflow MCP tools | **IMPLEMENTED & VERIFIED** | `start_audit_workflow`, `get_workflow_status`, `get_workflow_history`, `retry_failed_stage`, `cancel_eligible_workflow`, `get_pending_approvals`. |
| Persisted revision-bound `ApprovalRecord` + HTTP decision API | **IMPLEMENTED & VERIFIED** | `ApprovalRecord` + `POST /api/v1/approvals/{id}/decision`; enforces user identity, role rank (`commercial_manager`+), expiry, and `revision_signature` matching. |
| Persistent `MCPToolAuditLog` & `MCPOperationRecord` | **IMPLEMENTED & VERIFIED** | Every allowed/denied call logged to structured logger + `mcp_tool_audit_logs`; admin query via `GET /api/v1/mcp/audit-logs`. |
| Outbound MCP Client & Registry (`app/mcp_client/`) | **IMPLEMENTED & VERIFIED (Unit/Policy)** | Encrypted credential storage, explicit allowlists, `allow_data_forwarding` gate, `/api/v1/mcp/servers` CRUD tested. Live remote MCP server discovery not executed (no external MCP server running locally). |
| Hermetic MCP test suite isolation (`tests/mcp/conftest.py`) | **IMPLEMENTED & VERIFIED** | Fixed `tests/mcp/test_mcp_security.py` live-DB assumption via in-memory `SessionLocal.configure(bind=engine)`. |

---

## 2. Architecture & Security Controls

### A. Tool Surface (23 Tools + 8 Read-Only Resources)
1. **Read-Only (`viewer`+):** `get_audit_status`, `get_audit_findings`, `get_finding_details`, `get_document_metadata`, `get_verification_report`, `get_risk_summary`, `compare_audits`, `get_investigation_history`.
2. **Action Tools (`auditor`+ / `commercial_manager`+):**
   - `start_document_audit`: Dispatches non-blocking background execution and returns `{operation_id, audit_id, workflow_id, status, created_at, next_action, resource_refs, correlation_id}`.
   - `draft_correction` creates a `CorrectionDraft` strictly in `status="draft"` (`approved_by=None`); drafting never approves.
   - `validate_correction` checks draft validity against finding state and deterministic `expected_value`.
   - `request_human_approval` persists `ApprovalRecord(status="pending")` bound to `compute_audit_revision_signature(db, audit)` and `expires_at`, superseding prior pending approvals for the same target.
   - `create_audit_revision` records a revision event and supersedes open/approved `ApprovalRecord`s from earlier revisions.
   - `trigger_approved_notification` requires `commercial_manager`+ AND validates an active, non-expired, non-superseded `ApprovalRecord` matching the current `revision_signature`.
3. **Workflow Tools:** `start_audit_workflow`, `get_workflow_status`, `get_workflow_history`, `retry_failed_stage`, `cancel_eligible_workflow` (`commercial_manager`+), `get_pending_approvals`.

### B. Permission Matrix (`backend/app/mcp/policy.py`)
| Capability / Tool Group | Viewer | Auditor | Commercial Manager | Admin | Owner |
|---|---|---|---|---|---|
| Read audits, findings, metadata, risk, workflow status/history | Yes | Yes | Yes | Yes | Yes |
| Start audit / workflow, investigate, generate report, draft/validate correction, request approval, revision, retry | No | Yes | Yes | Yes | Yes |
| Approve human requests (`POST /approvals/{id}/decision`), trigger approved notification, cancel eligible workflow | No | No | Yes | Yes | Yes |
| Configure external MCP servers & view MCP security audit logs | No | No | No | Yes | Yes |

### C. Outbound MCP Client Safeguards (`backend/app/mcp_client/`)
- **Optional & Non-Blocking:** Core TradeLoom compliance runs cleanly with zero external MCP servers configured.
- **Deny-by-Default Allowlists:** `invoke_external_tool()` rejects disabled servers and any tool absent from `server.allowed_tools`.
- **Confidential Data Gate:** Forwarding confidential audit/document payloads fails closed unless `server.allow_data_forwarding` is explicitly enabled by an organization Admin/Owner.
- **Credential Hygiene:** Credentials are encrypted with Fernet at rest (`credentials_enc`) and only a 4-character `credentials_hint` is returned by API responses.

---

## 3. Files Created & Modified

### Created
- [backend/alembic/versions/c4f1d8e9a201_p0_mcp_approvals_operations_and_client.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/alembic/versions/c4f1d8e9a201_p0_mcp_approvals_operations_and_client.py)
- [backend/app/mcp/policy.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/policy.py)
- [backend/app/mcp/tools/workflow_tools.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/workflow_tools.py)
- [backend/app/mcp_client/__init__.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp_client/__init__.py), [registry.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp_client/registry.py), [client.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp_client/client.py)
- [backend/app/routers/mcp_integrations.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/mcp_integrations.py)
- [backend/tests/mcp/conftest.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/tests/mcp/conftest.py)
- [backend/tests/mcp/test_mcp_agentic_p0b.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/tests/mcp/test_mcp_agentic_p0b.py)
- [docs/engineering/P0_MCP_AGENTIC_INTERFACE.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docs/engineering/P0_MCP_AGENTIC_INTERFACE.md)

### Modified
- [backend/app/models.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/models.py) (`ApprovalRecord`, `MCPOperationRecord`, `MCPToolAuditLog`, `ExternalMCPServer`)
- [backend/app/main.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/main.py) (mount `mcp_integrations.router`)
- [backend/app/routers/audits.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/routers/audits.py) (`delete_audit` cascade includes `ApprovalRecord` & `MCPOperationRecord`)
- [backend/app/mcp/server.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/server.py), [tools/__init__.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/__init__.py), [tools/audit_tools.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/audit_tools.py), [tools/finding_tools.py](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/backend/app/mcp/tools/finding_tools.py)
- [docs/MCP_SERVER.md](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/docs/MCP_SERVER.md), [.github/workflows/ci.yml](file:///d:/Linux/Projects/TradeLoom-main/TradeLoom-main/.github/workflows/ci.yml)

---

## 4. Verification Evidence (Observed After Final Code Edits)
- **`ruff check app`:** `All checks passed!` (`0` errors, exit code `0`).
- **Full Backend Regression (`tests/unit`, `tests/security`, `tests/ai`, `tests/ocr`, `tests/mcp`, `tests/test_docs.py`, `tests/test_multi_llm.py`, `tests/test_rag.py`, `tests/automation/test_n8n_notifications.py`, `tests/adversarial`, `tests/test_p0_foundation.py`):** **`163 passed, 5 warnings in 40.21s`** (including `alembic upgrade head` across `c4f1d8e9a201`).

---

## 5. Known Limitations & Next Phase
- **External MCP Live Probe:** Outbound MCP client policy gates, encrypted registry, and unreachable-server degradation are tested; live third-party external MCP servers were not connected in this offline environment (`NOT LIVE-VERIFIED`).
- **Next Phase (Phase 3 — Track P0-C: Notifications & Email Automation):** Build versioned domain events, SMTP email provider + adapter abstraction, n8n exponential retry/backoff, `NotificationPreference` settings, and frontend notification UI.
