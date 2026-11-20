"""Automated tests for TradeLoom MCP resources."""
import json
import pytest

from app.mcp.server import mcp_server


@pytest.mark.asyncio
async def test_mcp_resource_discovery():
    resources = await mcp_server.list_resources()
    uris = [r.uri for r in resources]
    assert "tradeloom://regulations/ucp600" in uris
    assert "tradeloom://regulations/isbp821" in uris
    assert "tradeloom://schemas/documents" in uris
    assert "tradeloom://rules/verification" in uris


@pytest.mark.asyncio
async def test_read_ucp600_all():
    contents = await mcp_server.read_resource("tradeloom://regulations/ucp600")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["regulation"].startswith("ICC Uniform Customs")
    assert data["articles_count"] > 0
    assert any(a["article"] == "Article 14" for a in data["articles"])


@pytest.mark.asyncio
async def test_read_ucp600_single_article():
    contents = await mcp_server.read_resource("tradeloom://regulations/ucp600/Article-14")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["article"] == "Article 14"
    assert "Standard for Examination of Documents" in data["title"]


@pytest.mark.asyncio
async def test_read_isbp821_all():
    contents = await mcp_server.read_resource("tradeloom://regulations/isbp821")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["regulation"].startswith("International Standard Banking Practice")
    assert data["paragraphs_count"] > 0


@pytest.mark.asyncio
async def test_read_isbp821_single_paragraph():
    contents = await mcp_server.read_resource("tradeloom://regulations/isbp821/Paragraph-A1-A5")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert "Paragraph A1-A5" in data["article"]


@pytest.mark.asyncio
async def test_read_document_schemas_all():
    contents = await mcp_server.read_resource("tradeloom://schemas/documents")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert "commercial_invoice" in data["supported_document_types"]
    assert "bill_of_lading" in data["supported_document_types"]
    assert "lc" in data["supported_document_types"]


@pytest.mark.asyncio
async def test_read_document_schema_single():
    contents = await mcp_server.read_resource("tradeloom://schemas/documents/commercial_invoice")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["document_type"] == "commercial_invoice"
    assert "json_schema" in data


@pytest.mark.asyncio
async def test_read_verification_rules_all():
    contents = await mcp_server.read_resource("tradeloom://rules/verification")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["total_rules"] >= 20
    rule_ids = [r["rule_id"] for r in data["rules"]]
    assert "CUR-001" in rule_ids
    assert "AMT-001" in rule_ids


@pytest.mark.asyncio
async def test_read_verification_rule_single():
    contents = await mcp_server.read_resource("tradeloom://rules/verification/CUR-001")
    assert len(contents) == 1
    data = json.loads(contents[0].content)
    assert data["rule_id"] == "CUR-001"
    assert "currency" in data["name"].lower()
