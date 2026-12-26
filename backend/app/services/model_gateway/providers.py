"""Concrete adapters for OpenAI, Gemini, Anthropic, DeepSeek, and Ollama/Local OpenAI-compatible APIs."""
import re
import time
from typing import Dict

import httpx

from ..ai_config import normalize_openai_base_url
from .base import (
    GatewayRequest,
    GatewayResponse,
    LLMProviderAdapter,
    ModelCapabilities,
    ProviderCredential,
)

# Approximate USD per 1K tokens (input, output) for observability budgeting
_COST_TABLE_PER_1K: Dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.00015, 0.00060),
    "gpt-4o": (0.00250, 0.01000),
    "gemini-1.5-flash": (0.000075, 0.00030),
    "gemini-1.5-pro": (0.00125, 0.00500),
    "claude-3-5-sonnet-20241022": (0.00300, 0.01500),
    "claude-3-5-haiku-20241022": (0.00080, 0.00400),
    "deepseek-chat": (0.00014, 0.00028),
    "llama3.1": (0.0, 0.0),
    "tradeloom-qwen": (0.0, 0.0),
}


def redact_secrets(text: str, secret: str = "") -> str:  # nosec B107
    cleaned = text or ""
    if secret and len(secret) >= 4:
        cleaned = cleaned.replace(secret, "***REDACTED***")
    return re.sub(r"(sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{8,})", "***REDACTED***", cleaned)


def _compute_cost(model: str, in_tok: int, out_tok: int) -> float:
    rates = _COST_TABLE_PER_1K.get((model or "").strip().lower(), (0.0005, 0.0015))
    return round(((in_tok / 1000.0) * rates[0]) + ((out_tok / 1000.0) * rates[1]), 6)


class OpenAIAdapter(LLMProviderAdapter):
    provider_name = "openai"

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(provider="openai", supports_structured_output=True, supports_tool_calling=True, is_local=False)

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        return _compute_cost(model, prompt_tokens, completion_tokens)

    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        model = cred.model or "gpt-4o-mini"
        started = time.perf_counter()
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        payload: dict = {
            "model": model,
            "temperature": request.temperature,
            "messages": messages,
        }
        if request.output_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens

        try:
            resp = httpx.post(
                f"{(cred.base_url or 'https://api.openai.com/v1').rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {cred.api_key}"},
                json=payload,
                timeout=request.timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or 0)
            return GatewayResponse(
                ok=True,
                provider="openai",
                model_name=model,
                text=text,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return GatewayResponse(
                ok=False,
                provider="openai",
                model_name=model,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status="skipped",
                error=redact_secrets(str(exc), cred.api_key)[:300],
            )


class GeminiAdapter(LLMProviderAdapter):
    provider_name = "gemini"

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(provider="gemini", supports_structured_output=True, supports_tool_calling=True, is_local=False)

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        return _compute_cost(model, prompt_tokens, completion_tokens)

    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        model = cred.model or "gemini-1.5-flash"
        started = time.perf_counter()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        prompt = f"{request.system_prompt}\n\n{request.prompt}".strip() if request.system_prompt else request.prompt
        gen_cfg: dict = {"temperature": request.temperature}
        if request.output_schema is not None:
            gen_cfg["responseMimeType"] = "application/json"
        if request.max_tokens:
            gen_cfg["maxOutputTokens"] = request.max_tokens
        try:
            resp = httpx.post(
                url,
                headers={"x-goog-api-key": cred.api_key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg},
                timeout=request.timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            meta = data.get("usageMetadata") or {}
            in_tok = int(meta.get("promptTokenCount") or 0)
            out_tok = int(meta.get("candidatesTokenCount") or 0)
            return GatewayResponse(
                ok=True,
                provider="gemini",
                model_name=model,
                text=text,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return GatewayResponse(
                ok=False,
                provider="gemini",
                model_name=model,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status="skipped",
                error=redact_secrets(str(exc), cred.api_key)[:300],
            )


class AnthropicAdapter(LLMProviderAdapter):
    provider_name = "anthropic"

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(provider="anthropic", supports_structured_output=True, supports_tool_calling=True, is_local=False)

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        return _compute_cost(model, prompt_tokens, completion_tokens)

    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        model = cred.model or "claude-3-5-sonnet-20241022"
        started = time.perf_counter()
        system_msg = request.system_prompt or (
            "You are a trade finance document extraction engine. Return ONLY valid JSON."
            if request.output_schema is not None
            else ""
        )
        body: dict = {
            "model": model,
            "max_tokens": request.max_tokens or 4096,
            "temperature": request.temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if system_msg:
            body["system"] = system_msg
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": cred.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
                timeout=request.timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            parts = data.get("content", [])
            text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
            usage = data.get("usage") or {}
            in_tok = int(usage.get("input_tokens") or 0)
            out_tok = int(usage.get("output_tokens") or 0)
            return GatewayResponse(
                ok=True,
                provider="anthropic",
                model_name=model,
                text=text,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return GatewayResponse(
                ok=False,
                provider="anthropic",
                model_name=model,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status="skipped",
                error=redact_secrets(str(exc), cred.api_key)[:300],
            )


class DeepSeekAdapter(LLMProviderAdapter):
    provider_name = "deepseek"

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(provider="deepseek", supports_structured_output=True, supports_tool_calling=True, is_local=False)

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        return _compute_cost(model, prompt_tokens, completion_tokens)

    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        model = cred.model or "deepseek-chat"
        base = (cred.base_url or "https://api.deepseek.com/v1").rstrip("/")
        started = time.perf_counter()
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        body: dict = {"model": model, "temperature": request.temperature, "messages": messages}
        if request.output_schema is not None:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {cred.api_key}"},
                json=body,
                timeout=request.timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or 0)
            return GatewayResponse(
                ok=True,
                provider="deepseek",
                model_name=model,
                text=text,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=self.estimate_cost(model, in_tok, out_tok),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return GatewayResponse(
                ok=False,
                provider="deepseek",
                model_name=model,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status="skipped",
                error=redact_secrets(str(exc), cred.api_key)[:300],
            )


class LocalOpenAICompatibleAdapter(LLMProviderAdapter):
    provider_name = "llama"

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(provider="llama", supports_structured_output=True, supports_tool_calling=False, is_local=True)

    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        return 0.0

    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        model = cred.model or "llama3.1"
        base = normalize_openai_base_url(cred.base_url or "http://localhost:11434/v1")
        started = time.perf_counter()
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        body: dict = {"model": model, "temperature": request.temperature, "messages": messages}
        if request.output_schema is not None:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {cred.api_key}"} if cred.api_key else {}
        try:
            resp = httpx.post(
                f"{base}/chat/completions",
                headers=headers if headers else None,
                json=body,
                timeout=request.timeout_seconds,
            )
            if resp.status_code == 400 and "response_format" in body:
                fallback_body = {k: v for k, v in body.items() if k != "response_format"}
                resp = httpx.post(
                    f"{base}/chat/completions",
                    headers=headers if headers else None,
                    json=fallback_body,
                    timeout=request.timeout_seconds,
                )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or 0)
            return GatewayResponse(
                ok=True,
                provider="llama",
                model_name=model,
                text=text,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=0.0,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return GatewayResponse(
                ok=False,
                provider="llama",
                model_name=model,
                latency_ms=int((time.perf_counter() - started) * 1000),
                validation_status="skipped",
                error=redact_secrets(str(exc), cred.api_key)[:300],
            )


ADAPTER_REGISTRY: Dict[str, LLMProviderAdapter] = {
    "openai": OpenAIAdapter(),
    "gemini": GeminiAdapter(),
    "anthropic": AnthropicAdapter(),
    "claude": AnthropicAdapter(),
    "deepseek": DeepSeekAdapter(),
    "llama": LocalOpenAICompatibleAdapter(),
    "ollama": LocalOpenAICompatibleAdapter(),
}


def get_adapter(provider: str) -> LLMProviderAdapter:
    prov = (provider or "").strip().lower()
    if prov not in ADAPTER_REGISTRY:
        raise ValueError(f"Unsupported LLM provider '{provider}'")
    return ADAPTER_REGISTRY[prov]
