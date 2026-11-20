# TradeLoom — Model Context Protocol (MCP) Server

[![MCP Specification](https://img.shields.io/badge/MCP-2024--11--05-blue.svg)](https://modelcontextprotocol.io/)
[![Python MCP SDK](https://img.shields.io/badge/MCP_SDK-v2.3.0-green.svg)](https://github.com/modelcontextprotocol/python-sdk)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)
[![Tests](https://img.shields.io/badge/Tests-26%2F26%20MCP%20Passing-success.svg)](backend/tests/mcp/)
[![License](https://img.shields.io/badge/License-Proprietary-darkgrey.svg)]()

The **TradeLoom MCP Server** exposes TradeLoom's production-grade trade finance document verification, discrepancy investigation, and regulatory knowledge capabilities directly to external MCP-compatible AI clients (including Claude Desktop, Cursor IDE, Windsurf, LangChain/LlamaIndex, and custom autonomous compliance agents).

Built with the official Python MCP SDK (`mcp` v2.3.0) and adhering to the **MCP 2024-11-05 specification**, it delivers high-throughput **Streamable HTTP**, **Server-Sent Events (SSE)**, and **Standard I/O (stdio)** transports mounted natively inside TradeLoom's FastAPI application.

---

## 1. Core Architectural Invariants

### 1. Zero Compliance Drift & Deterministic Authority
All document compliance decisions are made deterministically by pure Python algorithms enforcing ICC UCP 600 and ISBP 821 rules. When an AI client invokes the `investigate_finding` tool, Pydantic AI diagnostic agents perform root-cause analysis and evidence cross-referencing; **AI outputs are strictly advisory and cannot alter, waive, or reverse compliance verdicts.**

### 2. Multi-Tenant Cryptographic Isolation
Every tool call verifies caller identity via cryptographic JWT bearer tokens (`Authorization: Bearer <token>` or `X-Tradeloom-Key`). Queries are scoped strictly to the caller's authorized tenant organization. Probing or querying cross-tenant resources returns `Resource not found` to prevent identifier leakage.

### 3. Comprehensive Regulatory Grounding
All regulatory articles (UCP 600) and standard banking practice paragraphs (ISBP 821) exposed via MCP resources (`tradeloom://...`) are retrieved directly from TradeLoom's verified regulatory corpus, guaranteeing zero hallucination in rule definitions.

---

## 2. Server Architecture

```
                  +-------------------------------------------------------------+
                  |                 External MCP AI Clients                     |
                  |     (Claude Desktop, Cursor IDE, Autonomous Agents)         |
                  +-------------------------------------------------------------+
                                       |                  |
                       Streamable HTTP |                  | SSE Transport
                         POST /mcp/    |                  | GET /mcp-sse/sse
                                       v                  v
+-----------------------------------------------------------------------------------------------+
|                                    TradeLoom FastAPI Core                                     |
|                                                                                               |
|   +---------------------------------------------------------------------------------------+   |
|   |                              MCP Server (`backend/app/mcp/`)                          |   |
|   |                                                                                       |   |
|   |   +-------------------------------------------------------------------------------+   |   |
|   |   |                       Authentication & Tenant Isolation                       |   |   |
|   |   |   - Bearer JWT / X-Tradeloom-Key header resolution                            |   |   |
|   |   |   - 5-Tier RBAC (Viewer, Auditor, Commercial Manager, Admin, Owner)           |   |   |
|   |   |   - Organization-scoped audit & finding boundary validation                   |   |   |
|   |   |   - Structured audit logging (`log_mcp_tool_call`)                            |   |   |
|   |   +-------------------------------------------------------------------------------+   |   |
|   |                                       |                                               |   |
|   |          +----------------------------+----------------------------+                  |   |
|   |          |                                                         |                  |   |
|   |          v                                                         v                  |   |
|   |   +-------------------------------+                         +---------------------+   |   |
|   |   |           MCP Tools           |                         |    MCP Resources    |   |   |
|   |   |-------------------------------|                         |---------------------|   |   |
|   |   | 1. get_audit_status           |                         | UCP 600 Articles    |   |   |
|   |   | 2. get_audit_findings         |                         | ISBP 821 Paragraphs |   |   |
|   |   | 3. get_finding_details        |                         | Document Schemas    |   |   |
|   |   | 4. investigate_finding (AI)   |                         | Verification Rules  |   |   |
|   |   | 5. get_verification_report    |                         +---------------------+   |   |
|   |   +-------------------------------+                                                   |   |
|   +---------------------------------------------------------------------------------------+   |
+-----------------------------------------------------------------------------------------------+
```

---

## 3. Quickstart & Server Execution

### Prerequisites
- Python 3.12+
- Virtual environment with dependencies installed:
  ```bash
  cd backend
  python -m venv .venv-linux
  source .venv-linux/bin/activate
  pip install -r requirements.txt
  ```

### Option A: Run via FastAPI (Streamable HTTP & SSE)
Start the TradeLoom API server. The MCP server will automatically mount on `/mcp` and `/mcp-sse`:
```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --reload
```
- **Streamable HTTP Endpoint:** `http://127.0.0.1:8010/mcp/`
- **Server-Sent Events (SSE) Endpoint:** `http://127.0.0.1:8010/mcp-sse/sse`

### Option B: Standalone Stdio Mode (for Claude Desktop / Local CLI)
```bash
cd backend
python -m app.mcp.transport --transport stdio
```

---

## 4. MCP Tools Catalog

| Tool Name | Scope | Role Required | Description |
|---|---|---|---|
| `get_audit_status` | Tenant | `viewer`+ | Retrieve audit processing state, current stage, document counts, and overall verification verdict. |
| `get_audit_findings` | Tenant | `viewer`+ | Retrieve list of discrepancy findings for an audit with rule citations and severity badges. Supports optional `severity_filter`. |
| `get_finding_details` | Tenant | `viewer`+ | Retrieve granular details of a specific finding with verbatim document quotations, page numbers, and difference calculations. |
| `investigate_finding` | Tenant | `auditor`+ | Execute Pydantic AI diagnostic agent on a finding to produce root-cause analysis, cross-document comparison, and examiner action items. |
| `get_verification_report` | Tenant | `viewer`+ | Retrieve finalized verification report and discrepancy statistics for an authorized audit. |

### Tool Parameters

#### `get_audit_status`
```json
{
  "audit_id": "TG-DEMO-001",
  "auth_token": "optional_jwt_if_not_in_headers"
}
```

#### `get_audit_findings`
```json
{
  "audit_id": "TG-DEMO-001",
  "severity_filter": "CRITICAL",
  "auth_token": "optional_jwt_if_not_in_headers"
}
```

#### `get_finding_details`
```json
{
  "finding_id": "c1f77430-8eb7-40b9-a035-711e5a5c3fc8",
  "auth_token": "optional_jwt_if_not_in_headers"
}
```

#### `investigate_finding`
```json
{
  "finding_id": "c1f77430-8eb7-40b9-a035-711e5a5c3fc8",
  "auth_token": "optional_jwt_if_not_in_headers"
}
```
*Response includes an explicit `compliance_authority_notice` reminding client models that AI diagnosis cannot override deterministic verification.*

#### `get_verification_report`
```json
{
  "audit_id": "TG-DEMO-001",
  "auth_token": "optional_jwt_if_not_in_headers"
}
```

---

## 5. Read-Only MCP Resources (`tradeloom://...`)

TradeLoom exposes read-only regulatory standards, banking conventions, and document schemas:

| Resource URI Pattern | Description |
|---|---|
| `tradeloom://regulatory/ucp600` | Full directory of ICC UCP 600 rules in the regulatory corpus |
| `tradeloom://regulatory/ucp600/{article_number}` | Verbatim text and official interpretation of a specific UCP 600 article (e.g. `article-18`, `18`, `14`) |
| `tradeloom://regulatory/isbp821` | Full index of ISBP 821 international standard banking practice paragraphs |
| `tradeloom://regulatory/isbp821/{paragraph_ref}` | Text of a specific ISBP 821 paragraph (e.g. `c1`, `paragraph-a1-a5`) |
| `tradeloom://schemas` | Registry of all supported trade finance document schemas |
| `tradeloom://schemas/{document_type}` | JSON Schema definition for a document type (`lc`, `invoice`, `packing_list`, `bill_of_lading`, `certificate_of_origin`, `insurance_certificate`, `inspection_certificate`) |
| `tradeloom://rules` | Complete catalog of all 22 deterministic verification rules |
| `tradeloom://rules/{rule_id}` | Detailed logic description, parameters, and regulatory mapping for a rule (e.g. `RULE-FIN-001`) |

---

## 6. Client Integration Guides

### Claude Desktop
Add the following configuration to your `claude_desktop_config.json`:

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

### Cursor IDE
Configure `.cursor/mcp.json` in your project root:

```json
{
  "mcpServers": {
    "tradeloom": {
      "url": "http://127.0.0.1:8010/mcp/",
      "headers": {
        "Authorization": "Bearer YOUR_JWT_TOKEN"
      }
    }
  }
}
```

### Python SDK Integration
```python
import asyncio
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def query_tradeloom():
    headers = {"Authorization": "Bearer YOUR_JWT_TOKEN"}
    async with streamable_http_client("http://localhost:8010/mcp/", headers=headers) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            
            # List tools
            tools = await session.list_tools()
            print("Tools available:", [t.name for t in tools.tools])
            
            # Query audit findings
            res = await session.call_tool("get_audit_findings", {"audit_id": "TG-DEMO-001"})
            print("Findings result:", res.content[0].text)

if __name__ == "__main__":
    asyncio.run(query_tradeloom())
```

---

## 7. Automated Test Suite

The MCP implementation includes 26 dedicated automated tests across 4 suites:

```bash
cd backend
source .venv-linux/bin/activate

# Run MCP test suite
pytest tests/mcp/ -v
```

### Test Coverage Breakdown
- `tests/mcp/test_mcp_tools.py` (7 tests): Discovery, required arguments, audit status, findings list, severity filter, finding details, investigation execution.
- `tests/mcp/test_mcp_resources.py` (9 tests): Discovery, UCP 600 listing/reading, ISBP 821 listing/reading, document schemas, rule registry.
- `tests/mcp/test_mcp_security.py` (6 tests): Unauthenticated call rejection, invalid token rejection, cross-tenant audit/finding rejection, RBAC enforcement (`viewer` prohibited from `investigate_finding`), structured audit trail logging.
- `tests/mcp/test_mcp_transport.py` (4 tests): Streamable HTTP initialization, tool discovery over HTTP, authenticated tool execution, SSE connection stream.

---

## 8. Directory Structure

```
TradeLoom/
  README.md                          # MCP Server documentation & quickstart
  docs/
    MCP_SERVER.md                    # In-depth architectural specification
  TRADELOOM_MCP_IMPLEMENTATION_REPORT.md # Technical implementation report
  backend/
    app/
      mcp/
        __init__.py                  # Package exports
        server.py                    # MCPServer instance & tool/resource registration
        auth.py                      # Multi-tenant isolation & JWT resolution
        transport.py                 # Streamable HTTP, SSE, and stdio transports
        tools/
          __init__.py
          audit_tools.py             # get_audit_status, get_verification_report
          finding_tools.py           # get_audit_findings, details, investigate
        resources/
          __init__.py
          regulatory.py              # UCP 600 & ISBP 821 corpus readers
          schemas.py                 # Document JSON schemas
          rules.py                   # Deterministic rule descriptions
      main.py                        # FastAPI app mounting /mcp & /mcp-sse
    tests/
      mcp/                           # 26 automated unit and transport tests
```
