# TradeLoom — Core Workflow Automations Implementation Report

**Author:** Principal Backend Architect & Workflow Automation Engineer  
**Project:** TradeLoom  
**Date:** November 20, 2026  
**Status:** Implemented, Verified, and Ready for Review  

---

## 1. Executive Summary

In accordance with architectural requirements, **only two** high-value workflow automations were introduced into TradeLoom without extraneous dependencies, microservices, or external orchestrators (avoiding Airflow, Dagster, Prefect, LangGraph, Zapier, Make, Windmill, or Activepieces):

1. **Temporal — Core Document Processing Orchestration**:
   - Replaced fragile uncoordinated background execution with durable, stateful workflow execution coordinating all 7 stages of trade finance document processing.
   - Built-in automatic retries with exponential backoff for transient failures.
   - Intelligent stage resumption and memoization (skips already-processed OCR extractions and idempotent report compilations).
   - Strict workflow idempotency via deterministic workflow IDs (`tradeloom-audit-{audit_id}`) preventing duplicate processing.
   - Complete preservation of deterministic UCP 600 / ISBP 821 rule evaluation (zero compliance logic delegated to LLMs).
   - Explicit support for `review_required` states on high-risk discrepancies.
   - Zero breaking changes to existing FastAPI contracts; includes automatic graceful fallback to background execution if Temporal is disabled or unreachable.

2. **n8n — Business Notification Automation**:
   - Secure external integration triggered via HMAC-SHA256 authenticated webhooks.
   - 4 discrete business events:
     - `audit.verification_completed`
     - `audit.critical_discrepancy`
     - `audit.review_required`
     - `audit.processing_failed`
   - Strict payload sanitization guaranteeing zero exposure of raw document text, invoice lines, bank account numbers, or API keys.
   - Downtime resilience: n8n timeouts, HTTP 500 errors, or network outages are caught safely, logged as `failed`, and never block or abort the core verification pipeline.
   - Full delivery traceability and auditing stored in a dedicated `NotificationLog` database entity with strict multi-tenant isolation (`organization_id`).
   - Event idempotency ensuring external communication channels (Slack, Email, ERP webhooks) never experience duplicate notification floods.

---

## 2. Architecture Overview

### 2.1 System Architecture Diagram

```
                 +-------------------------------------------------+
                 |              FastAPI Application                |
                 |  POST /api/v1/audits/{id}/run                   |
                 +------------------------+------------------------+
                                          |
                +-------------------------+-------------------------+
                | TEMPORAL_ENABLED=True?                            |
               YES                                                 NO (Fallback)
                |                                                   |
                v                                                   v
  +---------------------------+                           +--------------------+
  |  Temporal Client Dispatch |                           | BackgroundTasks    |
  |  WorkflowID: tradeloom-   |                           | Legacy runner      |
  |              audit-{id}   |                           +--------------------+
  +-------------+-------------+
                |
                v
  +-------------------------------------------------------------------------------+
  |                        Temporal Cluster / Dev Server                          |
  |                            Task Queue: tradeloom-core                         |
  +-------------------------------------+-----------------------------------------+
                                        |
                                        v
  +-------------------------------------------------------------------------------+
  |                        TradeLoom Temporal Worker                              |
  |               (app.services.temporal.workflows.DocumentProcessingWorkflow)    |
  +-------------------------------------------------------------------------------+
  |                                                                               |
  |  Stage 1: Document Upload & Presentation Validation Activity                  |
  |           - Validates required docs, files on disk, mime types, hashes        |
  |                                                                               |
  |  Stage 2: PDF Processing & RapidOCR Extraction Activity                       |
  |           - Per-document OCR extraction; skips already-processed documents    |
  |                                                                               |
  |  Stage 3: Classification & Field Extraction Activity                          |
  |           - Classifies LC, Invoice, BL, COO, Insurance, Inspection, etc.      |
  |                                                                               |
  |  Stage 4: Normalization & LC Upsert Activity                                  |
  |           - Canonicalizes amounts, currencies, dates, ports, tolerances       |
  |                                                                               |
  |  Stage 5: Deterministic UCP 600 / ISBP 821 Verification Activity               |
  |           - Zero LLM compliance drift; 100% deterministic rule engine        |
  |                                                                               |
  |  Stage 6: Report Generation Activity                                          |
  |           - Idempotent report generation (skips duplicate PDF builds)         |
  |                                                                               |
  |  Stage 7: Final Status Updates & Notification Dispatch Activity               |
  |           - Sets final audit state ('completed' or 'review_required')         |
  |           - Dispatches sanitized n8n webhook notifications                    |
  +-------------------------------------------------------------------------------+
                                        |
                       +----------------+----------------+
                       |                                 |
                       v                                 v
        +-----------------------------+   +------------------------------------+
        |   SQLite / PostgreSQL DB    |   |     External n8n Webhook Engine    |
        |   - Audit, Documents        |   |     (HMAC-SHA256 Authenticated)    |
        |   - Findings, Reports       |   |     - Slack alerts                 |
        |   - NotificationLog (Audit) |   |     - Email dispatch               |
        +-----------------------------+   |     - Downstream ERP webhooks      |
                                          +------------------------------------+
```

### 2.2 Boundary of Responsibilities

- **Core Verification Pipeline (Temporal + TradeLoom Worker)**: Remains the single source of truth for all data extraction, document classification, database normalization, deterministic rule validation, and finding generation.
- **External Notifications (n8n)**: Exclusively an external consumer. It receives sanitized event metadata to alert team members. n8n has no control over verification logic, database transactions, or business rule outcomes.

---

## 3. Files Created and Modified

| File | Status | Description |
|---|---|---|
| `backend/app/config.py` | Modified | Added Temporal (`TEMPORAL_ENABLED`, `TEMPORAL_HOST`, `TEMPORAL_NAMESPACE`, `TEMPORAL_TASK_QUEUE`) and n8n (`N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET`, `N8N_WEBHOOK_TIMEOUT`) configuration keys. |
| `backend/.env.example` | Modified | Documented all Temporal and n8n environment variables with default values. |
| `backend/requirements.txt` | Modified | Added `temporalio>=1.5.0` dependency. |
| `backend/app/models.py` | Modified | Added `NotificationLog` model with tenant isolation (`organization_id`), `audit_id`, `event_id`, `event_type`, `status`, `payload`, `response_code`, and timing metadata. |
| `backend/app/services/notifications/n8n_client.py` | Created | Resilient n8n webhook client: HMAC-SHA256 signature generation/verification, payload sanitization, downtime handling, event idempotency, and audit logging. |
| `backend/app/services/notifications/__init__.py` | Created | Exported core notification helpers and event type constants. |
| `backend/app/routers/notifications.py` | Created | Multi-tenant REST endpoints for querying notification history, testing webhooks, and receiving external delivery ACKs. |
| `backend/app/main.py` | Modified | Registered `notifications.router` under `/api/v1`. |
| `backend/app/services/audit_service.py` | Modified | Added `trigger_appropriate_n8n_notifications` hooks for success, review-required, and failure paths. |
| `backend/app/services/temporal/__init__.py` | Created | Exported Temporal workflow and activity interfaces. |
| `backend/app/services/temporal/activities.py` | Created | 7 discrete activities matching the 7 pipeline stages with status recovery, skipping, and idempotency checks. |
| `backend/app/services/temporal/workflows.py` | Created | `DocumentProcessingWorkflow` with activity timeouts, retry policies, and progress queries (`get_current_stage`, `get_progress`). |
| `backend/app/services/temporal/client.py` | Created | Temporal client wrapper with idempotent workflow triggering (`tradeloom-audit-{audit_id}`) and status queries. |
| `backend/app/services/temporal/worker.py` | Created | Standalone worker executable running workflows with `ThreadPoolExecutor` for synchronous document processing activities. |
| `backend/app/routers/audits.py` | Modified | Updated `run_audit` endpoint to dispatch via Temporal when enabled, with automatic fallback to background tasks. |
| `backend/tests/automation/test_n8n_notifications.py` | Created | 7 test suites validating HMAC signing, payload sanitization, downtime resilience, event idempotency, and tenant isolation. |
| `backend/tests/automation/test_temporal_workflow.py` | Created | 5 test suites validating 7-stage activity execution, stage resumption, workflow idempotency, invalid document failures, and API graceful fallback. |

---

## 4. Environment Variables and Setup Instructions

### 4.1 Environment Variables (`backend/.env`)

```ini
# ==============================================================================
# Temporal Configuration (Durable Document Processing Orchestration)
# ==============================================================================
TEMPORAL_ENABLED=False
TEMPORAL_HOST=127.0.0.1:7233
TEMPORAL_NAMESPACE=default
TEMPORAL_TASK_QUEUE=tradeloom-core

# ==============================================================================
# n8n Webhook Configuration (Business Notification Automation)
# ==============================================================================
N8N_WEBHOOK_URL=http://localhost:5678/webhook/tradeloom-events
N8N_WEBHOOK_SECRET=tradeloom-n8n-webhook-secret-key-change-in-prod
N8N_WEBHOOK_TIMEOUT=5.0
```

### 4.2 Running the Temporal Environment Locally

1. **Start the local Temporal development server**:
   ```bash
   # Using the Temporal CLI
   temporal server start-dev --ip 127.0.0.1 --port 7233
   ```
   *Web UI will be accessible at `http://localhost:8233`.*

2. **Start the TradeLoom Temporal Worker**:
   ```bash
   cd backend
   .venv-linux/bin/python -m app.services.temporal.worker
   ```

3. **Enable Temporal in TradeLoom**:
   Set `TEMPORAL_ENABLED=True` in `backend/.env`.

### 4.3 Configuring n8n Webhook Integration

1. In n8n, create a new workflow with a **Webhook** node:
   - Method: `POST`
   - Path: `tradeloom-events`
   - Response Mode: `On Received`
2. Add a **Crypto** or **Code** node in n8n to verify the HMAC-SHA256 signature:
   - Verify `X-TradeLoom-Signature` against `HMAC-SHA256(timestamp + "." + body, N8N_WEBHOOK_SECRET)`.
   - Verify `X-TradeLoom-Timestamp` is within 300 seconds of current system time.
3. Branch according to `event_type`:
   - `audit.verification_completed`: Notify audit owner that presentation passed compliance.
   - `audit.critical_discrepancy`: Post urgent alert to Compliance Slack channel.
   - `audit.review_required`: Assign document specialist for secondary review.
   - `audit.processing_failed`: Notify system administrator.

---

## 5. Verification & Test Execution Results

All 68 automated tests in the test suite passed with 100% success rate.

### 5.1 Automation Test Results Summary

```
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0
rootdir: /media/sudoguy/D85E92735E9249E0/Users/sudog/OneDrive/Documents/Personal_project/AI_Hackathon_2026/TradeLoom/backend
collected 12 items

backend/tests/automation/test_n8n_notifications.py::test_n8n_hmac_signature_generation_and_verification PASSED [  8%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_payload_sanitization_privacy PASSED [ 16%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_successful_delivery_and_traceability PASSED [ 25%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_downtime_resilience PASSED [ 33%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_event_idempotency PASSED [ 41%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_trigger_events_mapping PASSED [ 50%]
backend/tests/automation/test_n8n_notifications.py::test_n8n_tenant_isolation PASSED [ 58%]
backend/tests/automation/test_temporal_workflow.py::test_temporal_activities_execution_and_resumption PASSED [ 66%]
backend/tests/automation/test_temporal_workflow.py::test_temporal_workflow_e2e_with_test_environment PASSED [ 75%]
backend/tests/automation/test_temporal_workflow.py::test_temporal_idempotency_duplicate_workflow_prevention PASSED [ 83%]
backend/tests/automation/test_temporal_workflow.py::test_temporal_validation_activity_catches_missing_docs PASSED [ 91%]
backend/tests/automation/test_temporal_workflow.py::test_temporal_graceful_fallback_in_api PASSED [100%]

======================== 12 passed, 1 warning in 4.70s =========================
```

### 5.2 Full Test Suite Regression Results

```
================================================================================
Test Suite Breakdown:
- Adversarial Extraction & Rules: 11 / 11 PASSED
- Temporal & n8n Automations:    12 / 12 PASSED
- RapidOCR Pipeline & Deskew:     3 /  3 PASSED
- Security & Multi-tenant RBAC:   6 /  6 PASSED
- Multi-LLM Provider Dispatch:    5 /  5 PASSED
- Agentic RAG & Hybrid Search:    5 /  5 PASSED
- Unit Verification & Recovery:  26 / 26 PASSED
================================================================================
Total Passed: 68
Total Failed: 0
Duration: 8.32s
```

---

## 6. Key Design Decisions

1. **No Changes to Deterministic Compliance Rules**: All UCP 600 articles (Article 14, 18, 20, 28) and ISBP 821 rules remain strictly deterministic in Python activities (`verify_ucp_rules_activity`). Neither Temporal nor n8n nor LLMs evaluate or override trade discrepancy findings.
2. **Resumption without Redundant Work**: Stage 2 checks `doc.status == "processed"` and skips re-running OCR on already extracted pages. Stage 6 checks whether a report was already compiled within the idempotency window, avoiding redundant PDF compilation.
3. **Data Privacy by Default**: Outgoing n8n webhooks strictly filter out sensitive data. Fields sent are exclusively high-level operational identifiers (`audit_id`, `reference`, `organization_id`, `status`, `findings_summary`, `timestamp`). Raw extracted OCR text, bank account numbers, invoice line item costs, and API keys are strictly excluded.
4. **Resilient Non-Blocking Delivery**: Webhook dispatch is wrapped in safe exception guards. If n8n times out, returns HTTP 500, or is offline, the error is persisted to `NotificationLog` with status `failed`, and the verification workflow continues to successful completion.
5. **Multi-Tenant Isolation**: Every `NotificationLog` entry stores `organization_id`. The notifications REST API requires tenant authentication and blocks any cross-tenant data leakage.

---

## 7. Remaining Limitations & Production Recommendations

1. **Temporal Production Cluster**:
   - For production deployments, deploy a multi-node Temporal cluster backed by PostgreSQL or Cassandra, and configure mTLS certificates on both the worker and FastAPI client.
2. **Asynchronous Notification Retry Queue**:
   - The current n8n integration records failed deliveries in `NotificationLog`. In high-volume production setups, an asynchronous background task or Temporal activity can be scheduled to retry `NotificationLog` entries marked as `failed` once the n8n endpoint recovers.
3. **Frontend Progress Indicator**:
   - The backend `/api/v1/audits/{id}/status` endpoint now exposes `temporal_progress` (including `current_stage`, `is_completed`, and stage timestamps). The frontend can be enhanced with a stepper component displaying real-time stage progression.
