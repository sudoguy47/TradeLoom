# TradeLoom — Model Context Protocol (MCP) Server

> **Remote/production MCP:** see [`MCP_INTEGRATION.md`](MCP_INTEGRATION.md) for
> the current authentication model (MCP personal access tokens), the full tool
> inventory with READ/WRITE/DESTRUCTIVE classifications, HTTP-edge auth,
> prompts, deployment, and limitations. Sections below describe the original
> tool set and remain valid for those tools; where they conflict (e.g. token
> passing, tool counts), `MCP_INTEGRATION.md` wins. Production endpoint:
> `https://tradeloom-ykeh.onrender.com/mcp/`.

The **TradeLoom MCP Server** exposes TradeLoom's deterministic trade finance document intelligence, discrepancy investigation, and regulatory knowledge base to external AI assistants and agentic clients (such as Claude Desktop, Cursor IDE, Windsurf, and custom autonomous agents).

Implemented using the official Python MCP SDK (`mcp` v2.3.0) and supporting the **MCP 2024-11-05 specification**, it provides high-performance Streamable HTTP, Server-Sent Events (SSE), and stdio transports mounted directly on the TradeLoom FastAPI backend.

---

## Key Capabilities

1. **Deterministic UCP 600 / ISBP 821 Rule Engine:** Pure algorithmic compliance validation across Letters of Credit (LC), Commercial Invoices, Packing Lists, Bills of Lading, Certificates of Origin, and Inspection/Insurance certificates.
2. **Pydantic AI Discrepancy Investigation:** Diagnostic root-cause analysis and evidence cross-referencing without compromising deterministic compliance authority.
3. **Multi-Tenant Isolation & RBAC:** Organization boundary validation, cryptographic JWT bearer token resolution, and role-based permissions (`viewer` vs. `auditor`).
4. **Rich Regulatory & Schema Knowledge Resources:** Read-only access to full UCP 600 articles, ISBP 821 paragraphs, document type schemas, and deterministic rule definitions.

---

## Architecture & Transports

```
+-------------------------------------------------------------+
|                External MCP Clients                         |
|   (Claude Desktop, Cursor IDE, Autonomous AI Agents)        |
+-------------------------------------------------------------+
                     |                     |
     Streamable HTTP |                     | SSE Transport
       POST /mcp/    |                     | GET /mcp-sse/sse
                     v                     v
+-------------------------------------------------------------+
|               TradeLoom Backend (FastAPI)                   |
|                                                             |
|   +-----------------------------------------------------+   |
|   |         Authentication & Multi-Tenant Guard         |   |
|   |    - JWT Bearer / X-Tradeloom-Key validation        |   |
|   |    - Tenant scope & role rank enforcement           |   |
|   |    - Audit trail logging (`log_mcp_tool_call`)      |   |
|   +-----------------------------------------------------+   |
|               |                             |               |
|               v                             v               |
|   +-----------------------+     +-----------------------+   |
|   |   23 MCP Tools        |     |     MCP Resources     |   |
|   | - 8 Read Tools        |     | - tradeloom://...     |   |
|   | - 9 Action Tools      |     |   * ucp600 articles   |   |
|   | - 6 Workflow Tools    |     |   * isbp821 paragraphs|   |
|   | (+ Policy & Approval) |     |   * doc schemas/rules |   |
|   +-----------------------+     +-----------------------+   |
+-------------------------------------------------------------+
```

### Available Endpoints
- **Streamable HTTP (Mounted on FastAPI):** `POST http://localhost:8000/mcp/`
- **Server-Sent Events (Mounted on FastAPI):** `GET http://localhost:8000/mcp-sse/sse`
- **Standalone HTTP Runner:** `python -m app.mcp.transport --transport streamable_http --port 8020`
- **Standard Input/Output (stdio):** `python -m app.mcp.transport --transport stdio`

---

## MCP Tools Reference

### 1. `get_audit_status`
Retrieves audit processing state, current stage, document counts, and overall verification verdict.
- **Parameters:**
  - `audit_id` *(string, required)*: UUID of the audit.
  - `auth_token` *(string, optional)*: JWT bearer token (if not provided via HTTP headers).
- **Access Level:** `viewer` or higher.

### 2. `get_audit_findings`
Lists all discrepancy findings for an audit, complete with severity badges, category, and UCP 600 / ISBP 821 rule references.
- **Parameters:**
  - `audit_id` *(string, required)*: UUID of the audit.
  - `severity` *(string, optional)*: Filter by severity (`critical`, `high`, `medium`, `low`, `informational`).
  - `status` *(string, optional)*: Filter by status (`open`, `under_review`, `confirmed`, `resolved`, `waived`, `closed`).
  - `category` *(string, optional)*: Filter by category (`financial`, `goods`, `party`, `reference`, `date`, `shipment`, `insurance`, `document`, etc.).
  - `auth_token` *(string, optional)*: JWT bearer token.
- **Access Level:** `viewer` or higher.

### 3. `get_finding_details`
Retrieves granular details of a specific finding, including verbatim document citations, exact page numbers, field values, and difference explanations.
- **Parameters:**
  - `finding_id` *(string, required)*: UUID of the finding.
  - `auth_token` *(string, optional)*: JWT bearer token.
- **Access Level:** `viewer` or higher.

### 4. `investigate_finding`
Runs the **Pydantic AI Discrepancy Investigation Agent** against a specific finding to provide explanatory diagnostic reasoning, cross-document evidence analysis, and recommended examiner actions.
- **Parameters:**
  - `finding_id` *(string, required)*: UUID of the finding.
  - `auth_token` *(string, optional)*: JWT bearer token.
- **Access Level:** `auditor` or higher.
- **Compliance Authority Notice:** AI diagnostics are strictly advisory. AI cannot waive, modify, or reverse deterministic compliance decisions.

### 5. `get_verification_report`
Retrieves the finalized verification report for an audit, including executive summary, discrepancy counts, and complete audit metadata.
- **Parameters:**
  - `audit_id` *(string, required)*: UUID or reference identifier of the audit.
  - `auth_token` *(string, optional)*: JWT bearer token.
- **Access Level:** `viewer` or higher.

### Additional Read, Action & Workflow Tools (P0-B)
- **Read-Only (`viewer`+):** `get_document_metadata`, `get_risk_summary`, `compare_audits`, `get_investigation_history`
- **Action (`auditor`+ / `commercial_manager`+):** `start_document_audit`, `investigate_multiple_findings`, `generate_audit_report`, `draft_correction` (always `status="draft"`), `validate_correction`, `request_human_approval`, `create_audit_revision`, `trigger_approved_notification` (requires `commercial_manager`+ and a valid non-expired `ApprovalRecord`)
- **Workflow (`viewer`+ / `auditor`+ / `commercial_manager`+):** `start_audit_workflow`, `get_workflow_status`, `get_workflow_history`, `retry_failed_stage`, `cancel_eligible_workflow`, `get_pending_approvals`

All long-running or state-changing tools support `idempotency_key` and return `{operation_id, audit_id, workflow_id, status, created_at, next_action, resource_refs}`.

### Outbound MCP Client Registry
Tenant admins (`admin` / `owner`) can register optional external MCP servers via `/api/v1/mcp/servers` with Fernet-encrypted credentials, explicit `allowed_tools`/`allowed_resources` allowlists, timeouts, and an explicit `allow_data_forwarding` gate (`False` by default).

---

## MCP Resources Reference

TradeLoom exposes read-only regulatory reference materials and schemas via custom URIs:

| URI Pattern | Description |
|---|---|
| `tradeloom://regulations/ucp600` | Complete directory of ICC UCP 600 articles in the knowledge base |
| `tradeloom://regulations/ucp600/{article_id}` | Text and summary of a specific UCP 600 article (e.g. `14`, `18`, `20`, `28`) |
| `tradeloom://regulations/isbp821` | Complete index of ISBP 821 paragraphs in the knowledge base |
| `tradeloom://regulations/isbp821/{paragraph_id}` | Text of a specific ISBP 821 entry |
| `tradeloom://schemas/documents` | Registry of all supported trade finance document schemas |
| `tradeloom://schemas/documents/{doc_type}` | Schema definition for a document type (`lc`, `commercial_invoice`, `packing_list`, `bill_of_lading`, `certificate_of_origin`, `insurance_certificate`, `inspection_certificate`) |
| `tradeloom://rules/verification` | Complete registry of the 22 deterministic verification checks |
| `tradeloom://rules/verification/{rule_id}` | Metadata, logic description, and regulatory mapping for a rule (e.g. `CUR-001`, `AMT-001`) |

---

## Client Integration Guide

### 1. Claude Desktop Setup
Add TradeLoom to your `claude_desktop_config.json`:

- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "tradeloom": {
      "command": "/absolute/path/to/TradeLoom/backend/.venv-linux/bin/python",
      "args": ["-m", "app.mcp.transport", "--transport", "stdio"],
      "cwd": "/absolute/path/to/TradeLoom/backend",
      "env": {
        "TRADELOOM_DEFAULT_TOKEN": "YOUR_JWT_OR_API_KEY"
      }
    }
  }
}
```

### 2. Cursor IDE / Remote HTTP Setup
In Cursor, open **Settings → Features → MCP Servers** and click **Add New MCP Server**:
- **Name:** `tradeloom`
- **Type:** `sse` or `http`
- **URL:** `http://127.0.0.1:8000/mcp/` (or `http://127.0.0.1:8000/mcp-sse/sse`)
- **Headers:**
  ```json
  {
    "Authorization": "Bearer YOUR_JWT_OR_API_KEY"
  }
  ```

Alternatively, configure `.cursor/mcp.json` in your workspace:
```json
{
  "mcpServers": {
    "tradeloom": {
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": {
        "Authorization": "Bearer YOUR_JWT_OR_API_KEY"
      }
    }
  }
}
```

### 3. Python SDK Client Integration
```python
import asyncio
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def query_tradeloom():
    headers = {"Authorization": "Bearer YOUR_JWT_TOKEN"}
    async with streamable_http_client("http://localhost:8000/mcp/", headers=headers) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            
            # List available tools
            tools = await session.list_tools()
            print("Tools:", [t.name for t in tools.tools])
            
            # Call get_audit_status
            status = await session.call_tool("get_audit_status", {"audit_id": "<AUDIT_UUID>"})
            print("Audit Status:", status.content[0].text)

asyncio.run(query_tradeloom())
```

---

## Security & Verification

- **Strict Multi-Tenant Isolation:** Users can only access audits and findings belonging to their authorized organization. Cross-tenant access attempts return `Resource not found` to prevent identifier probing.
- **Deterministic Authority:** AI diagnostics can never change finding statuses, severities, or verification verdicts.
- **Audit Logging:** Every MCP invocation is logged with caller identity, IP, tenant ID, and parameters.
- **Test Coverage:** Verified with 26 automated unit and integration tests under `backend/tests/mcp/` covering tools, resources, security boundaries, and HTTP/SSE transports.
