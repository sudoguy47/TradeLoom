"""Tenant-scoped ModelRouter selecting optimal healthy provider candidates by task, risk, and org policy."""
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import AiConfiguration, AiProviderConfig
from ..ai_config import decrypt_key, normalize_openai_base_url
from .base import GatewayRequest, ProviderCredential
from .circuit_breaker import global_circuit_breaker

CANONICAL_PROVIDERS = ("openai", "gemini", "anthropic", "deepseek", "llama")


def canonical_provider(name: str) -> str:
    p = (name or "").strip().lower()
    if p == "claude":
        return "anthropic"
    if p == "ollama":
        return "llama"
    return p


class ModelRouter:
    """Resolves ordered candidate providers strictly within the caller organization's policy."""

    def resolve_candidates(
        self,
        db: Optional[Session],
        request: GatewayRequest,
        preferred_provider: Optional[str] = None,
    ) -> List[ProviderCredential]:
        settings = get_settings()
        candidates: List[ProviderCredential] = []

        org_cfg = None
        provider_rows: Dict[str, AiProviderConfig] = {}
        if db is not None and request.organization_id:
            org_cfg = (
                db.query(AiConfiguration)
                .filter(AiConfiguration.organization_id == request.organization_id)
                .first()
            )
            for row in (
                db.query(AiProviderConfig)
                .filter(AiProviderConfig.organization_id == request.organization_id, AiProviderConfig.enabled.is_(True))
                .order_by(AiProviderConfig.priority.asc())
                .all()
            ):
                provider_rows[canonical_provider(row.provider)] = row

        local_only = bool(request.require_local or (org_cfg and getattr(org_cfg, "local_only_policy", False)))
        allowed_set = set(org_cfg.allowed_providers) if (org_cfg and getattr(org_cfg, "allowed_providers", None)) else set(CANONICAL_PROVIDERS)
        task_routing = (org_cfg.task_routing or {}) if (org_cfg and getattr(org_cfg, "task_routing", None)) else {}

        # Determine preferred order
        ordered_names: List[str] = []
        if preferred_provider:
            ordered_names.append(canonical_provider(preferred_provider))
        if request.task_type in task_routing and isinstance(task_routing[request.task_type], dict):
            routed_prov = canonical_provider(task_routing[request.task_type].get("provider", ""))
            if routed_prov:
                ordered_names.append(routed_prov)
        if org_cfg and org_cfg.enabled and org_cfg.provider:
            ordered_names.append(canonical_provider(org_cfg.provider))
        for p_name in provider_rows:
            ordered_names.append(p_name)
        env_prov = canonical_provider(settings.LLM_PROVIDER or "")
        if env_prov:
            ordered_names.append(env_prov)
        for p_name in CANONICAL_PROVIDERS:
            ordered_names.append(p_name)

        seen = set()
        for pname in ordered_names:
            if not pname or pname in seen or pname not in CANONICAL_PROVIDERS:
                continue
            seen.add(pname)
            if pname not in allowed_set:
                continue
            if local_only and pname != "llama":
                continue
            if not global_circuit_breaker.allow_request(request.organization_id, pname):
                continue

            cred = self._build_credential(pname, org_cfg, provider_rows.get(pname), task_routing.get(request.task_type), settings)
            if cred and cred.configured:
                candidates.append(cred)

        return candidates

    def _build_credential(
        self,
        provider: str,
        org_cfg: Optional[AiConfiguration],
        prov_row: Optional[AiProviderConfig],
        task_route: Optional[dict],
        settings,
    ) -> Optional[ProviderCredential]:
        routed_model = (task_route or {}).get("model", "") if isinstance(task_route, dict) else ""

        if prov_row and prov_row.enabled:
            key = decrypt_key(prov_row.api_key_enc) if prov_row.api_key_enc else ""
            if prov_row.is_local or provider == "llama":
                return ProviderCredential(
                    provider="llama",
                    model=routed_model or prov_row.model_name or settings.LLAMA_MODEL,
                    api_key=key or settings.LLAMA_API_KEY,
                    base_url=normalize_openai_base_url(prov_row.base_url or settings.LLAMA_BASE_URL),
                    source="database",
                    is_local=True,
                )
            if key:
                return ProviderCredential(
                    provider=provider,
                    model=routed_model or prov_row.model_name,
                    api_key=key,
                    base_url=prov_row.base_url,
                    source="database",
                    is_local=False,
                )

        # Legacy 2-provider AiConfiguration compatibility
        if org_cfg and org_cfg.enabled:
            if provider == "openai" and org_cfg.openai_api_key_enc:
                key = decrypt_key(org_cfg.openai_api_key_enc)
                if key:
                    return ProviderCredential(
                        provider="openai",
                        model=routed_model or org_cfg.openai_model or "gpt-4o-mini",
                        api_key=key,
                        source="database",
                    )
            if provider == "gemini" and org_cfg.gemini_api_key_enc:
                key = decrypt_key(org_cfg.gemini_api_key_enc)
                if key:
                    return ProviderCredential(
                        provider="gemini",
                        model=routed_model or org_cfg.gemini_model or "gemini-1.5-flash",
                        api_key=key,
                        source="database",
                    )

        # Environment fallback (only when matching configured env provider or explicit key)
        if canonical_provider(settings.LLM_PROVIDER or "") == provider:
            if provider == "openai" and settings.OPENAI_API_KEY:
                return ProviderCredential("openai", routed_model or settings.OPENAI_MODEL, settings.OPENAI_API_KEY, source="environment")
            if provider == "gemini" and settings.GEMINI_API_KEY:
                return ProviderCredential("gemini", routed_model or settings.GEMINI_MODEL, settings.GEMINI_API_KEY, source="environment")
            if provider == "anthropic" and settings.ANTHROPIC_API_KEY:
                return ProviderCredential("anthropic", routed_model or settings.CLAUDE_MODEL, settings.ANTHROPIC_API_KEY, source="environment")
            if provider == "deepseek" and settings.DEEPSEEK_API_KEY:
                return ProviderCredential(
                    "deepseek", routed_model or settings.DEEPSEEK_MODEL, settings.DEEPSEEK_API_KEY,
                    base_url="https://api.deepseek.com/v1", source="environment",
                )
            if provider == "llama":
                return ProviderCredential(
                    "llama",
                    routed_model or settings.LLAMA_MODEL,
                    settings.LLAMA_API_KEY,
                    base_url=normalize_openai_base_url(settings.LLAMA_BASE_URL),
                    source="environment",
                    is_local=True,
                )

        return None
