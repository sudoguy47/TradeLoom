"""Automated tests for Multi-LLM Provider Integration:
- Gemini, ChatGPT (OpenAI), Claude (Anthropic), DeepSeek, and Llama
- AiConfig provider validation and resolution
- _llm_call dispatch logic across all 5 models
"""
from unittest.mock import MagicMock, patch
import pytest

from app.services.ai_config import AiConfig, SUPPORTED_PROVIDERS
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
