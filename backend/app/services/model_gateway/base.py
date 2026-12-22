"""Common interfaces, capability descriptors, and typed request/response contracts for LLM Gateway."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional, Type

from pydantic import BaseModel


@dataclass(frozen=True)
class ModelCapabilities:
    provider: str
    supports_structured_output: bool = True
    supports_tool_calling: bool = True
    is_local: bool = False
    max_context_tokens: int = 128000


@dataclass
class ProviderCredential:
    """Tenant-resolved credential & endpoint descriptor (never serialized in API responses)."""

    provider: str
    model: str
    api_key: str = ""
    base_url: str = ""
    source: str = "offline"  # database | environment | offline
    is_local: bool = False

    @property
    def configured(self) -> bool:
        if self.provider in ("llama", "ollama") or self.is_local:
            return bool(self.base_url or self.model)
        return bool(self.provider and self.api_key)


@dataclass
class GatewayRequest:
    organization_id: str
    task_type: str  # classification | extraction | investigation | verification | critic | general
    prompt: str
    system_prompt: str = ""
    risk_level: str = "medium"  # low | medium | high | critical
    output_schema: Optional[Type[BaseModel]] = None
    audit_id: Optional[str] = None
    correlation_id: str = ""
    temperature: float = 0.0
    max_tokens: int = 4096
    timeout_seconds: float = 30.0
    require_local: bool = False


@dataclass
class GatewayResponse:
    ok: bool
    provider: str
    model_name: str
    text: str = ""
    parsed: Optional[Dict[str, Any]] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0
    validation_status: str = "valid"  # valid | invalid | skipped
    error: str = ""
    attempts: int = 1
    fallback_used: bool = False


class LLMProviderAdapter(ABC):
    provider_name: str = "base"

    @abstractmethod
    def get_capabilities(self) -> ModelCapabilities: ...

    @abstractmethod
    def estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float: ...

    @abstractmethod
    def generate_text(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse: ...

    def generate_structured(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        return self.generate_text(request, cred)

    def classify(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        return self.generate_structured(request, cred)

    def extract(self, request: GatewayRequest, cred: ProviderCredential) -> GatewayResponse:
        return self.generate_structured(request, cred)

    def health_check(self, cred: ProviderCredential) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "configured": cred.configured,
            "is_local": self.get_capabilities().is_local,
        }
