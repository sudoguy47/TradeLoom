"""Automated tests for Multi-LLM Provider Integration:
- Gemini, ChatGPT (OpenAI), Claude (Anthropic), DeepSeek, and Llama
- AiConfig provider validation and resolution
- _llm_call dispatch logic across all 5 models
"""
from unittest.mock import MagicMock, patch

import pytest

from app.services.ai_config import SUPPORTED_PROVIDERS, AiConfig
from app.services.extraction import _llm_call


def test_supported_llm_providers_list():
    """Verify that all 5 required models/providers are recognized."""
    assert "openai" in SUPPORTED_PROVIDERS      # ChatGPT
    assert "gemini" in SUPPORTED_PROVIDERS      # Gemini
    assert "anthropic" in SUPPORTED_PROVIDERS   # Claude
    assert "claude" in SUPPORTED_PROVIDERS      # Claude alias
    assert "deepseek" in SUPPORTED_PROVIDERS    # DeepSeek
    assert "llama" in SUPPORTED_PROVIDERS       # Llama
    assert "ollama" in SUPPORTED_PROVIDERS      # Llama / Ollama local


def test_ai_config_configured_property():
    # OpenAI / ChatGPT
    cfg_openai = AiConfig(provider="openai", api_key="sk-test", model="gpt-4o", source="environment")
    assert cfg_openai.configured is True

    # Gemini
    cfg_gemini = AiConfig(provider="gemini", api_key="gem-test", model="gemini-1.5-pro", source="environment")
    assert cfg_gemini.configured is True

    # Claude / Anthropic
    cfg_claude = AiConfig(provider="anthropic", api_key="sk-ant-test", model="claude-3-5-sonnet", source="environment")
    assert cfg_claude.configured is True

    # DeepSeek
    cfg_deepseek = AiConfig(provider="deepseek", api_key="sk-ds-test", model="deepseek-chat", source="environment")
    assert cfg_deepseek.configured is True

    # Llama (can run locally with base_url)
    cfg_llama = AiConfig(provider="llama", api_key="", model="llama3.1", source="environment", base_url="http://localhost:11434/v1")
    assert cfg_llama.configured is True


def test_llm_call_claude_dispatch():
    cfg = AiConfig(provider="anthropic", api_key="sk-ant-test", model="claude-3-5-sonnet", source="environment")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "content": [{"type": "text", "text": '{"lc_number": "LC-CLAUDE-100"}'}]
    }

    with patch("httpx.post", return_value=mock_response) as mock_post:
        result = _llm_call("Extract LC", cfg)
        assert result == '{"lc_number": "LC-CLAUDE-100"}'
        assert mock_post.called
        call_args = mock_post.call_args
        assert "api.anthropic.com" in call_args[0][0]
        assert call_args[1]["headers"]["x-api-key"] == "sk-ant-test"


def test_llm_call_deepseek_dispatch():
    cfg = AiConfig(provider="deepseek", api_key="sk-ds-test", model="deepseek-chat", source="environment")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {"content": '{"amount": "USD 500000"}'}}]
    }

    with patch("httpx.post", return_value=mock_response) as mock_post:
        result = _llm_call("Extract Amount", cfg)
        assert result == '{"amount": "USD 500000"}'
        assert mock_post.called
        call_args = mock_post.call_args
        assert "api.deepseek.com" in call_args[0][0]
        assert "Bearer sk-ds-test" in call_args[1]["headers"]["Authorization"]


def test_llm_call_llama_dispatch():
    cfg = AiConfig(provider="llama", api_key="", model="llama3.1", source="environment", base_url="http://localhost:11434/v1")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [{"message": {"content": '{"beneficiary": "GLOBAL TEXTILES"}'}}]
    }

    with patch("httpx.post", return_value=mock_response) as mock_post:
        result = _llm_call("Extract Beneficiary", cfg)
        assert result == '{"beneficiary": "GLOBAL TEXTILES"}'
        assert mock_post.called
        call_args = mock_post.call_args
        assert "http://localhost:11434/v1/chat/completions" in call_args[0][0]


def test_normalize_openai_base_url_and_secret_redaction():
    from app.services.ai_config import normalize_openai_base_url
    from app.services.model_gateway.providers import redact_secrets

    assert normalize_openai_base_url("http://localhost:11434") == "http://localhost:11434/v1"
    assert normalize_openai_base_url("http://localhost:11434/v1/") == "http://localhost:11434/v1"
    assert normalize_openai_base_url("https://demo-tunnel.trycloudflare.com") == "https://demo-tunnel.trycloudflare.com/v1"
    assert normalize_openai_base_url("https://api.groq.com/openai/v1") == "https://api.groq.com/openai/v1"
    assert normalize_openai_base_url("https://openrouter.ai/api/v1/chat/completions") == "https://openrouter.ai/api/v1"

    redacted = redact_secrets("Failed with gsk_1234567890abcdefXYZ")
    assert "gsk_1234567890abcdefXYZ" not in redacted
    assert "***REDACTED***" in redacted


def test_ai_settings_test_endpoint_supports_custom_base_url_and_key(client, test_setup: dict):
    tok_alpha = test_setup["token_dual"]
    org_alpha = test_setup["org_alpha"]
    headers = {"Authorization": f"Bearer {tok_alpha}", "X-Organization-Id": org_alpha.id}

    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["json"] = json or {}
        m = MagicMock()
        m.status_code = 200
        m.json.return_value = {"choices": [{"message": {"content": "pong"}}]}
        return m

    with patch("app.services.ai_config.httpx.post", side_effect=fake_post):
        res = client.post(
            "/api/v1/org/ai-settings/test",
            headers=headers,
            json={
                "provider": "llama",
                "model": "llama-3.3-70b-versatile",
                "base_url": "https://api.groq.com/openai/v1",
                "api_key": "gsk_test_groq_key_1234",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["model"] == "llama-3.3-70b-versatile"
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"].get("Authorization") == "Bearer gsk_test_groq_key_1234"


@pytest.mark.asyncio
async def test_sft_direct_investigation_for_local_or_custom_openai_provider(db_session, test_setup: dict):
    import json
    import uuid

    from app.models import AiConfiguration, AiProviderConfig, Document, ExtractedField, Finding, LLMUsageLog
    from app.services.ai_config import encrypt_key
    from app.services.discrepancy_ai import investigate_finding_async

    org = test_setup["org_alpha"]
    user = test_setup["user_dual"]
    audit = test_setup["audit_alpha"]

    db_session.add(
        AiConfiguration(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            provider="llama",
            enabled=True,
        )
    )
    db_session.add(
        AiProviderConfig(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            provider="llama",
            model_name="tradeloom-qwen",
            base_url="https://my-tunnel.trycloudflare.com",
            api_key_enc=encrypt_key("tunnel-token-1234"),
            is_local=True,
            enabled=True,
        )
    )
    doc_lc = Document(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        document_type="lc",
        original_filename="LC_Test_SFT.pdf",
        stored_path="/tmp/lc_sft.pdf",
        status="processed",
        uploaded_by=user.id,
    )
    db_session.add(doc_lc)
    db_session.flush()
    db_session.add(
        ExtractedField(
            document_id=doc_lc.id,
            field="amount",
            raw_value="USD 100,000.00",
            normalized_value="100000.00",
            confidence=0.97,
            page=1,
            evidence_text="32B: USD 100000,00",
            validation_status="verified",
        )
    )
    finding = Finding(
        id=str(uuid.uuid4()),
        audit_id=audit.id,
        category="amount",
        title="Invoice amount exceeds credit amount",
        severity="high",
        status="open",
        rule_reference="UCP 600 Article 18",
        expected_value="100000.00",
        actual_value="120000.00",
        evidence=[{"document_id": doc_lc.id, "filename": doc_lc.original_filename, "field": "amount", "page": 1, "evidence_text": "32B: USD 100000,00"}],
    )
    db_session.add(finding)
    db_session.commit()

    seen_calls = []

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
        seen_calls.append({"url": url, "headers": headers, "json": json})
        sft_out = {
            "discrepancy_id": finding.id,
            "discrepancy_type": "amount",
            "severity": "high",
            "explanation": "Invoice exceeds LC 32B amount limit.",
            "affected_documents": [doc_lc.original_filename],
            "affected_fields": ["amount"],
            "evidence": [
                {
                    "document_id": doc_lc.id,
                    "filename": doc_lc.original_filename,
                    "page": 1,
                    "field": "amount",
                    "value": "100000.00",
                    "evidence_text": "32B: USD 100000,00",
                    "is_verified": False,
                }
            ],
            "relevant_reference": None,
            "suggested_review_action": "Request LC amendment.",
            "uncertainty_notes": None,
            "confidence_score": 0.91,
            "is_conclusive": True,
        }
        import json as _json

        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = lambda: None
        resp.json.return_value = {
            "choices": [{"message": {"content": _json.dumps(sft_out)}}],
            "usage": {"prompt_tokens": 410, "completion_tokens": 135},
        }
        return resp

    with patch("app.services.model_gateway.providers.httpx.post", side_effect=fake_post):
        inv = await investigate_finding_async(db_session, finding.id, user, force=True)

    assert inv.status == "completed"
    assert inv.is_conclusive is True
    assert inv.provider == "llama"
    assert inv.model_name == "tradeloom-qwen"
    assert inv.total_tokens == 545
    assert len(seen_calls) == 1
    assert seen_calls[0]["url"] == "https://my-tunnel.trycloudflare.com/v1/chat/completions"
    assert seen_calls[0]["headers"]["Authorization"] == "Bearer tunnel-token-1234"
    sent_user_payload = json.loads(seen_calls[0]["json"]["messages"][1]["content"])
    assert {"finding", "documents", "evidence", "retrieved_regulatory_rules"} == set(sent_user_payload.keys())

    usage_rows = db_session.query(LLMUsageLog).filter(LLMUsageLog.audit_id == audit.id).all()
    assert len(usage_rows) >= 1
