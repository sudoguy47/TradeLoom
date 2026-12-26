"""Organization AI provider configuration: encryption at rest, resolution and connection testing.

Resolution order for every pipeline run / document re-extract:
  1. organization's AiConfiguration (if enabled and a usable key exists for the chosen provider)
  2. environment variables (LLM_PROVIDER + OPENAI_API_KEY / GEMINI_API_KEY)
  3. offline deterministic extractor (always available)

Keys are stored Fernet-encrypted; API responses only ever expose a 4-char hint.
"""
import hashlib
import logging
from dataclasses import dataclass

import httpx
from cryptography.fernet import Fernet
from starlette.concurrency import run_in_threadpool

from ..config import get_settings
from ..models import AiConfiguration, AiProviderConfig

logger = logging.getLogger("tradeloom.ai")
settings = get_settings()


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    import base64
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_key(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_key(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except Exception:
        logger.error("Could not decrypt stored AI API key — treat as missing.")
        return ""


def key_hint(plaintext: str) -> str:
    return plaintext[-4:] if plaintext else ""


SUPPORTED_PROVIDERS = {"openai", "gemini", "anthropic", "claude", "deepseek", "llama", "ollama"}


def normalize_openai_base_url(url: str, default: str = "http://localhost:11434/v1") -> str:
    """Normalize an OpenAI-compatible base URL (Ollama, Groq, OpenRouter, vLLM, Cloudflare tunnel)."""
    raw = (url or default).strip().rstrip("/")
    if raw.endswith("/chat/completions"):
        raw = raw[: -len("/chat/completions")].rstrip("/")
    if not raw.endswith("/v1") and "/v1/" not in raw and not raw.endswith("/inference"):
        raw = f"{raw}/v1"
    return raw


@dataclass
class AiConfig:
    provider: str          # "openai" | "gemini" | "anthropic" | "deepseek" | "llama" | "" (offline)
    api_key: str
    model: str
    source: str            # "database" | "environment" | "offline"
    base_url: str = ""

    @property
    def configured(self) -> bool:
        if self.provider in ("llama", "ollama"):
            return bool(self.base_url or self.api_key or self.model)
        return self.provider in SUPPORTED_PROVIDERS and bool(self.api_key)


def resolve_ai_config(db, organization_id: str) -> AiConfig:
    rec = db.query(AiConfiguration).filter(AiConfiguration.organization_id == organization_id).first()
    local_only = bool(rec and getattr(rec, "local_only_policy", False))
    provider_rows = {
        r.provider.lower(): r
        for r in db.query(AiProviderConfig).filter(AiProviderConfig.organization_id == organization_id).all()
    }

    if rec and rec.enabled and rec.provider:
        prov = rec.provider.lower()
        if prov in ("claude",):
            prov = "anthropic"
        elif prov in ("ollama",):
            prov = "llama"
        if not (local_only and prov != "llama"):
            row = provider_rows.get(prov)
            if row and row.enabled:
                key = decrypt_key(row.api_key_enc) if row.api_key_enc else (settings.LLAMA_API_KEY if prov == "llama" else "")
                if prov == "llama" or key:
                    resolved_url = (
                        normalize_openai_base_url(row.base_url or settings.LLAMA_BASE_URL)
                        if prov == "llama"
                        else (row.base_url or "")
                    )
                    return AiConfig(
                        prov,
                        key,
                        row.model_name or _default_model_for(prov),
                        "database",
                        base_url=resolved_url,
                    )
            if prov == "openai":
                key = decrypt_key(rec.openai_api_key_enc)
                if key:
                    return AiConfig("openai", key, rec.openai_model or "gpt-4o-mini", "database")
            elif prov == "gemini":
                key = decrypt_key(rec.gemini_api_key_enc)
                if key:
                    return AiConfig("gemini", key, rec.gemini_model or "gemini-1.5-flash", "database")
            logger.info("AI configuration present but unusable (provider=%s) — falling back.", rec.provider)

    # Check any enabled 5-provider DB row (priority order)
    for row in sorted(provider_rows.values(), key=lambda x: x.priority):
        if not row.enabled:
            continue
        p = row.provider.lower()
        if local_only and p != "llama":
            continue
        key = decrypt_key(row.api_key_enc) if row.api_key_enc else (settings.LLAMA_API_KEY if p == "llama" else "")
        if p == "llama" or key:
            resolved_url = (
                normalize_openai_base_url(row.base_url or settings.LLAMA_BASE_URL)
                if p == "llama"
                else (row.base_url or "")
            )
            return AiConfig(p, key, row.model_name or _default_model_for(p), "database", base_url=resolved_url)

    # Environment fallback
    provider = (settings.LLM_PROVIDER or "").strip().lower()
    if local_only and provider not in ("llama", "ollama"):
        return AiConfig("", "", "", "offline")
    if provider == "openai" and settings.OPENAI_API_KEY:
        return AiConfig("openai", settings.OPENAI_API_KEY, settings.OPENAI_MODEL, "environment")
    if provider == "gemini" and settings.GEMINI_API_KEY:
        return AiConfig("gemini", settings.GEMINI_API_KEY, settings.GEMINI_MODEL, "environment")
    if provider in ("anthropic", "claude") and settings.ANTHROPIC_API_KEY:
        return AiConfig("anthropic", settings.ANTHROPIC_API_KEY, settings.CLAUDE_MODEL, "environment")
    if provider == "deepseek" and settings.DEEPSEEK_API_KEY:
        return AiConfig("deepseek", settings.DEEPSEEK_API_KEY, settings.DEEPSEEK_MODEL, "environment", base_url="https://api.deepseek.com/v1")
    if provider in ("llama", "ollama"):
        return AiConfig(
            "llama",
            settings.LLAMA_API_KEY,
            settings.LLAMA_MODEL,
            "environment",
            base_url=normalize_openai_base_url(settings.LLAMA_BASE_URL),
        )

    return AiConfig("", "", "", "offline")


def _default_model_for(provider: str) -> str:
    return {
        "openai": "gpt-4o-mini",
        "gemini": "gemini-1.5-flash",
        "anthropic": "claude-3-5-sonnet-20241022",
        "deepseek": "deepseek-chat",
        "llama": "llama3.1",
    }.get(provider, "")


def describe_ai_config(db, organization_id: str) -> dict:
    rec = db.query(AiConfiguration).filter(AiConfiguration.organization_id == organization_id).first()
    effective = resolve_ai_config(db, organization_id)
    if effective.source in ("database", "environment"):
        mode = effective.provider
    else:
        mode = "offline"

    rows = {
        r.provider.lower(): r
        for r in db.query(AiProviderConfig).filter(AiProviderConfig.organization_id == organization_id).all()
    }
    providers_list = []
    for p in ("openai", "gemini", "anthropic", "deepseek", "llama"):
        r = rows.get(p)
        legacy_key_set = (
            bool(rec.openai_api_key_enc) if (rec and p == "openai")
            else bool(rec.gemini_api_key_enc) if (rec and p == "gemini")
            else False
        )
        legacy_hint = (
            rec.openai_key_hint if (rec and p == "openai")
            else rec.gemini_key_hint if (rec and p == "gemini")
            else ""
        )
        legacy_model = (
            rec.openai_model if (rec and p == "openai")
            else rec.gemini_model if (rec and p == "gemini")
            else ""
        )
        providers_list.append(
            {
                "provider": p,
                "enabled": bool(r.enabled) if r else (bool(rec and rec.enabled and rec.provider == p)),
                "model_name": (r.model_name if r else legacy_model) or _default_model_for(p),
                "key_set": bool(r.api_key_enc) if r else legacy_key_set,
                "key_hint": (r.key_hint if r else legacy_hint) or "",
                "base_url": (r.base_url if r else (settings.LLAMA_BASE_URL if p == "llama" else "")) or "",
                "is_local": p == "llama",
                "priority": r.priority if r else 10,
            }
        )

    return {
        "enabled": bool(rec.enabled) if rec else False,
        "provider": rec.provider if rec else "",
        "openai_model": (rec.openai_model if rec else "") or "gpt-4o-mini",
        "gemini_model": (rec.gemini_model if rec else "") or "gemini-1.5-flash",
        "openai_key_set": bool(rec.openai_api_key_enc) if rec else False,
        "gemini_key_set": bool(rec.gemini_api_key_enc) if rec else False,
        "openai_key_hint": rec.openai_key_hint if rec else "",
        "gemini_key_hint": rec.gemini_key_hint if rec else "",
        "local_only_policy": bool(getattr(rec, "local_only_policy", False)) if rec else False,
        "allowed_providers": (getattr(rec, "allowed_providers", None) if rec else None) or ["openai", "gemini", "anthropic", "deepseek", "llama"],
        "task_routing": (getattr(rec, "task_routing", None) if rec else None) or {},
        "providers": providers_list,
        "active_mode": mode,
        "active_model": effective.model if effective.configured else "",
        "active_source": effective.source,
        "environment_fallback_available": bool(
            (settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY)
            or (settings.LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY)
            or (settings.LLM_PROVIDER in ("anthropic", "claude") and settings.ANTHROPIC_API_KEY)
            or (settings.LLM_PROVIDER == "deepseek" and settings.DEEPSEEK_API_KEY)
            or (settings.LLM_PROVIDER in ("llama", "ollama"))
        ),
    }


def _test_connection_sync(provider: str, api_key: str, model: str, base_url: str = "") -> dict:
    """Synchronous provider probe (blocking httpx). Run via threadpool — see test_connection."""
    import time

    started = time.perf_counter()
    provider = (provider or "").strip().lower()
    try:
        if provider == "openai":
            openai_base = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
            resp = httpx.post(
                f"{openai_base}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model or "gpt-4o-mini", "max_tokens": 1, "temperature": 0,
                      "messages": [{"role": "user", "content": "ping"}]},
                timeout=20,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "openai", "model": model or "gpt-4o-mini",
                        "latency_ms": round((time.perf_counter() - started) * 1000)}
            if resp.status_code in (401, 403):
                return {"ok": False, "error": f"Provider rejected the API key (HTTP {resp.status_code}). Check the key and account access."}
            detail = ""
            try:
                detail = str(resp.json().get("error", {}).get("message", ""))[:200]
            except Exception:
                detail = resp.text[:200]
            return {"ok": False, "error": f"OpenAI error HTTP {resp.status_code}: {detail or 'unknown error'}"}

        if provider == "gemini":
            model_name = model or "gemini-1.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            resp = httpx.post(
                url,
                headers={"x-goog-api-key": api_key},
                json={"contents": [{"parts": [{"text": "ping"}]}],
                      "generationConfig": {"maxOutputTokens": 1, "temperature": 0}},
                timeout=20,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "gemini", "model": model_name,
                        "latency_ms": round((time.perf_counter() - started) * 1000)}
            if resp.status_code in (401, 403):
                return {"ok": False, "error": f"Provider rejected the API key (HTTP {resp.status_code}). Check the key and that the Gemini API is enabled."}
            detail = ""
            try:
                detail = str(resp.json().get("error", {}).get("message", ""))[:200]
            except Exception:
                detail = resp.text[:200]
            return {"ok": False, "error": f"Gemini error HTTP {resp.status_code}: {detail or 'unknown error'}"}

        if provider in ("anthropic", "claude"):
            model_name = model or "claude-3-5-sonnet-20241022"
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model_name,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}],
                },
                timeout=20,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "anthropic", "model": model_name,
                        "latency_ms": round((time.perf_counter() - started) * 1000)}
            if resp.status_code in (401, 403):
                return {"ok": False, "error": f"Anthropic rejected the API key (HTTP {resp.status_code})."}
            return {"ok": False, "error": f"Anthropic error HTTP {resp.status_code}: {resp.text[:200]}"}

        if provider == "deepseek":
            model_name = model or "deepseek-chat"
            resp = httpx.post(
                "https://api.deepseek.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model_name, "max_tokens": 1, "temperature": 0,
                      "messages": [{"role": "user", "content": "ping"}]},
                timeout=20,
            )
            if resp.status_code == 200:
                return {"ok": True, "provider": "deepseek", "model": model_name,
                        "latency_ms": round((time.perf_counter() - started) * 1000)}
            if resp.status_code in (401, 403):
                return {"ok": False, "error": f"DeepSeek rejected the API key (HTTP {resp.status_code})."}
            return {"ok": False, "error": f"DeepSeek error HTTP {resp.status_code}: {resp.text[:200]}"}

        if provider in ("llama", "ollama"):
            model_name = (model or settings.LLAMA_MODEL or "llama3.1").strip()
            v1_base = normalize_openai_base_url(base_url or settings.LLAMA_BASE_URL)
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

            resp = httpx.post(
                f"{v1_base}/chat/completions",
                headers=headers or None,
                json={
                    "model": model_name,
                    "max_tokens": 4,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": "ping"}],
                },
                timeout=25,
            )
            if resp.status_code == 200:
                return {
                    "ok": True,
                    "provider": "llama",
                    "model": model_name,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                    "endpoint": v1_base,
                }
            if resp.status_code in (401, 403):
                return {
                    "ok": False,
                    "error": f"Endpoint rejected the API key (HTTP {resp.status_code}). Provide a valid API key for {v1_base}.",
                }

            detail = ""
            try:
                err_obj = resp.json().get("error", {})
                detail = str(err_obj.get("message") if isinstance(err_obj, dict) else err_obj)[:200]
            except Exception:
                detail = resp.text[:200]

            # Check /models or Ollama /api/tags to offer available model names if model_name wasn't found
            available_models: list[str] = []
            try:
                m_resp = httpx.get(f"{v1_base}/models", headers=headers or None, timeout=8)
                if m_resp.status_code == 200:
                    available_models = [str(m.get("id", "")) for m in (m_resp.json().get("data") or []) if m.get("id")]
            except Exception:
                pass
            if not available_models and v1_base.endswith("/v1"):
                root_base = v1_base[: -len("/v1")]
                try:
                    t_resp = httpx.get(f"{root_base}/api/tags", headers=headers or None, timeout=8)
                    if t_resp.status_code == 200:
                        available_models = [str(m.get("name", "")) for m in (t_resp.json().get("models") or []) if m.get("name")]
                except Exception:
                    pass

            if available_models:
                sample = ", ".join(available_models[:6])
                return {
                    "ok": False,
                    "error": f"Endpoint {v1_base} is reachable, but model '{model_name}' failed (HTTP {resp.status_code}: {detail or 'not found'}). Available models: {sample}",
                }
            return {
                "ok": False,
                "error": f"Endpoint {v1_base} responded with HTTP {resp.status_code}: {detail or 'check URL and model name'}.",
            }

        return {"ok": False, "error": f"Unsupported provider '{provider}'."}
    except httpx.TimeoutException:
        return {"ok": False, "error": "Connection timed out (25s). Check that the model server or tunnel URL is running and reachable."}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Connection failed: {e}"}


async def test_connection(provider: str, api_key: str, model: str, base_url: str = "") -> dict:
    """Make a real, minimal call to the provider. Never raises — returns a result dict.

    The probe uses blocking httpx with a 20-25s timeout; running it inline in an
    async handler would freeze the event loop (and every other request) for
    the duration, so it executes in a threadpool instead.
    """
    return await run_in_threadpool(_test_connection_sync, provider, api_key, model, base_url)
