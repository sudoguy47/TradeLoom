"""Model Factory bridging TradeLoom's AiConfig to Pydantic AI Models.

Supports OpenAI, Gemini (Google), Anthropic, DeepSeek, Ollama, and isolated TestModel.
Never exposes API keys or secrets in logs or responses.
"""
import logging
from typing import Optional

from pydantic_ai.models import Model
from pydantic_ai.models.test import TestModel

from ..ai_config import AiConfig, normalize_openai_base_url

logger = logging.getLogger("tradeloom.pydantic_ai.factory")


def build_pydantic_ai_model(cfg: AiConfig) -> Optional[Model]:
    """Instantiate a Pydantic AI Model corresponding to resolved organization AI configuration.

    Returns None if provider is offline or not configured.
    """
    if not cfg or not cfg.configured:
        return None

    provider = (cfg.provider or "").strip().lower()

    try:
        if provider == "test":
            return TestModel(model_name="test-discrepancy-model")

        if provider == "openai":
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider
            model_name = cfg.model or "gpt-4o-mini"
            prov_kwargs = {"api_key": cfg.api_key}
            if cfg.base_url:
                prov_kwargs["base_url"] = cfg.base_url.rstrip("/")
            return OpenAIChatModel(
                model_name=model_name,
                provider=OpenAIProvider(**prov_kwargs),
            )

        if provider == "gemini":
            from pydantic_ai.models.google import GoogleModel
            from pydantic_ai.providers.google import GoogleProvider
            model_name = cfg.model or "gemini-1.5-flash"
            return GoogleModel(
                model_name=model_name,
                provider=GoogleProvider(api_key=cfg.api_key),
            )

        if provider in ("anthropic", "claude"):
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider
            model_name = cfg.model or "claude-3-5-sonnet-20241022"
            return AnthropicModel(
                model_name=model_name,
                provider=AnthropicProvider(api_key=cfg.api_key),
            )

        if provider == "deepseek":
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider
            model_name = cfg.model or "deepseek-chat"
            base_url = cfg.base_url or "https://api.deepseek.com/v1"
            return OpenAIChatModel(
                model_name=model_name,
                provider=OpenAIProvider(api_key=cfg.api_key, base_url=base_url),
            )

        if provider in ("llama", "ollama"):
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider
            model_name = cfg.model or "llama3.1"
            base_url = normalize_openai_base_url(cfg.base_url or "http://127.0.0.1:11434/v1")
            return OpenAIChatModel(
                model_name=model_name,
                provider=OpenAIProvider(api_key=cfg.api_key or "ollama", base_url=base_url),
            )

        logger.warning("Unsupported AI provider '%s' requested for Pydantic AI", provider)
        return None

    except Exception as exc:
        logger.error("Failed to build Pydantic AI model for provider %s: %s", provider, exc)
        return None
