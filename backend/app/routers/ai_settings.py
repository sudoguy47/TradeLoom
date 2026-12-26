"""Organization 5-provider AI settings, policy/routing, connection testing, and LLM usage dashboard."""
import os
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership, rate_limit
from ..models import AiConfiguration, AiProviderConfig, LLMUsageLog, OrganizationMember, User
from ..services.ai_config import (
    SUPPORTED_PROVIDERS,
    decrypt_key,
    describe_ai_config,
    encrypt_key,
    key_hint,
    test_connection,
)
from ..services.model_gateway import CANONICAL_PROVIDERS, canonical_provider, global_circuit_breaker

router = APIRouter(prefix="/api/v1", tags=["ai-settings"])

_PROVIDER_KEY_COLUMN = {"openai": "openai_api_key_enc", "gemini": "gemini_api_key_enc"}
_PROVIDER_MODEL_COLUMN = {"openai": "openai_model", "gemini": "gemini_model"}
_PROVIDER_ENV_VAR = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}
_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-1.5-flash",
    "anthropic": "claude-3-5-sonnet-20241022",
    "deepseek": "deepseek-chat",
    "llama": "llama3.1",
}


def _membership(db: Session, user: User, org_id: Optional[str] = None, min_rank: int = 4) -> OrganizationMember:
    m = get_user_org_membership(user, db, org_id)
    if ROLE_RANK.get(m.role, 0) < min_rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required for AI settings.")
    return m


def _get_or_create(db: Session, org_id: str) -> AiConfiguration:
    rec = db.query(AiConfiguration).filter(AiConfiguration.organization_id == org_id).first()
    if not rec:
        rec = AiConfiguration(organization_id=org_id)
        db.add(rec)
        db.flush()
    return rec


def _get_or_create_provider(db: Session, org_id: str, provider: str) -> AiProviderConfig:
    rec = (
        db.query(AiProviderConfig)
        .filter(AiProviderConfig.organization_id == org_id, AiProviderConfig.provider == provider)
        .first()
    )
    if not rec:
        rec = AiProviderConfig(
            organization_id=org_id,
            provider=provider,
            model_name=_DEFAULT_MODELS.get(provider, ""),
            is_local=(provider == "llama"),
        )
        db.add(rec)
        db.flush()
    return rec


@router.get("/org/ai-settings")
def get_ai_settings(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, min_rank=4)
    desc = describe_ai_config(db, m.organization_id)
    desc["circuit_breakers"] = {
        p: global_circuit_breaker.get_status(m.organization_id, p)
        for p in CANONICAL_PROVIDERS
    }
    return desc


class ProviderEntryUpdate(BaseModel):
    provider: str = Field(max_length=30)
    enabled: Optional[bool] = None
    model_name: Optional[str] = Field(default=None, max_length=120)
    api_key: Optional[str] = None
    base_url: Optional[str] = Field(default=None, max_length=300)
    priority: Optional[int] = Field(default=None, ge=1, le=100)


class AiSettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    provider: Optional[str] = Field(default=None, max_length=30)
    openai_model: Optional[str] = Field(default=None, max_length=120)
    gemini_model: Optional[str] = Field(default=None, max_length=120)
    openai_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    local_only_policy: Optional[bool] = None
    allowed_providers: Optional[List[str]] = None
    task_routing: Optional[Dict[str, Dict[str, str]]] = None
    providers_update: Optional[List[ProviderEntryUpdate]] = None


@router.put("/org/ai-settings")
def update_ai_settings(
    payload: AiSettingsUpdate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, min_rank=4)
    org_id = m.organization_id
    rec = _get_or_create(db, org_id)

    if payload.provider is not None:
        raw_p = payload.provider.strip().lower()
        provider = canonical_provider(raw_p) if raw_p else ""
        if provider and provider not in CANONICAL_PROVIDERS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Provider must be one of {', '.join(CANONICAL_PROVIDERS)}, or '' (offline).",
            )
        rec.provider = provider
    if payload.openai_model is not None and payload.openai_model.strip():
        rec.openai_model = payload.openai_model.strip()
    if payload.gemini_model is not None and payload.gemini_model.strip():
        rec.gemini_model = payload.gemini_model.strip()

    if payload.local_only_policy is not None:
        rec.local_only_policy = payload.local_only_policy
    if payload.allowed_providers is not None:
        cleaned = [canonical_provider(p) for p in payload.allowed_providers if canonical_provider(p) in CANONICAL_PROVIDERS]
        rec.allowed_providers = list(dict.fromkeys(cleaned))
    if payload.task_routing is not None:
        sanitized_routes: Dict[str, Dict[str, str]] = {}
        for task, cfg_dict in payload.task_routing.items():
            if not isinstance(cfg_dict, dict):
                continue
            rp = canonical_provider(cfg_dict.get("provider", ""))
            if rp and rp not in CANONICAL_PROVIDERS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Invalid routed provider '{rp}'.")
            sanitized_routes[task.strip().lower()] = {
                "provider": rp,
                "model": str(cfg_dict.get("model", "")).strip()[:120],
            }
        rec.task_routing = sanitized_routes

    # Sync legacy OpenAI / Gemini keys into both AiConfiguration and AiProviderConfig
    for field, prov_name, enc_attr, hint_attr, model_attr in (
        ("openai_api_key", "openai", "openai_api_key_enc", "openai_key_hint", "openai_model"),
        ("gemini_api_key", "gemini", "gemini_api_key_enc", "gemini_key_hint", "gemini_model"),
    ):
        value = getattr(payload, field)
        if value is not None:
            value = value.strip()
            if value == "__clear__":
                setattr(rec, enc_attr, "")
                setattr(rec, hint_attr, "")
                prow = _get_or_create_provider(db, org_id, prov_name)
                prow.api_key_enc = ""
                prow.key_hint = ""
            elif value != "":
                enc = encrypt_key(value)
                hint = key_hint(value)
                setattr(rec, enc_attr, enc)
                setattr(rec, hint_attr, hint)
                prow = _get_or_create_provider(db, org_id, prov_name)
                prow.api_key_enc = enc
                prow.key_hint = hint
                prow.model_name = getattr(rec, model_attr) or _DEFAULT_MODELS[prov_name]
                prow.updated_by = user.id

    if payload.providers_update:
        for entry in payload.providers_update:
            cp = canonical_provider(entry.provider)
            if cp not in CANONICAL_PROVIDERS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unsupported provider '{entry.provider}'.")
            prow = _get_or_create_provider(db, org_id, cp)
            if entry.enabled is not None:
                prow.enabled = entry.enabled
            if entry.model_name is not None and entry.model_name.strip():
                prow.model_name = entry.model_name.strip()
            if entry.base_url is not None:
                prow.base_url = entry.base_url.strip()
            if entry.priority is not None:
                prow.priority = entry.priority
            if entry.api_key is not None:
                val = entry.api_key.strip()
                if val == "__clear__":
                    prow.api_key_enc = ""
                    prow.key_hint = ""
                elif val != "":
                    prow.api_key_enc = encrypt_key(val)
                    prow.key_hint = key_hint(val)
            if cp in ("openai", "gemini"):
                setattr(rec, _PROVIDER_MODEL_COLUMN[cp], prow.model_name)
                setattr(rec, _PROVIDER_KEY_COLUMN[cp], prow.api_key_enc)
                setattr(rec, f"{cp}_key_hint", prow.key_hint)
            prow.updated_by = user.id

    if payload.enabled is not None:
        if payload.enabled:
            provider = canonical_provider((rec.provider or "").strip().lower())
            if provider not in CANONICAL_PROVIDERS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a supported provider before enabling AI refinement.")
            prow = (
                db.query(AiProviderConfig)
                .filter(AiProviderConfig.organization_id == org_id, AiProviderConfig.provider == provider)
                .first()
            )
            legacy_col = _PROVIDER_KEY_COLUMN.get(provider)
            has_legacy_key = bool(legacy_col and getattr(rec, legacy_col, ""))
            has_prow_key = bool(prow and (prow.api_key_enc or prow.is_local or prow.base_url))
            env_name = _PROVIDER_ENV_VAR.get(provider, "")
            env_ok = bool(env_name and os.environ.get(env_name, "").strip()) or provider == "llama"
            if not has_legacy_key and not has_prow_key and not env_ok:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    f"No API key stored for {provider}. Enter an API key or stay offline.",
                )
        rec.enabled = payload.enabled

    rec.updated_by = user.id
    db.commit()
    return get_ai_settings(x_organization_id=x_organization_id, user=user, db=db)


class AiTestRequest(BaseModel):
    provider: str = Field(max_length=30)
    model: Optional[str] = Field(default=None, max_length=120)
    api_key: Optional[str] = None
    base_url: Optional[str] = Field(default=None, max_length=300)


@router.post("/org/ai-settings/test")
async def test_ai_connection(
    payload: AiTestRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, min_rank=4)
    org_id = m.organization_id
    rate_limit(f"ai-test:{org_id}", 5, 60)

    raw_provider = (payload.provider or "").strip().lower()
    if raw_provider not in SUPPORTED_PROVIDERS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Unsupported provider '{raw_provider}'. Supported: {', '.join(sorted(SUPPORTED_PROVIDERS))}.",
        )
    provider = canonical_provider(raw_provider)

    rec = db.query(AiConfiguration).filter(AiConfiguration.organization_id == org_id).first()
    prow = (
        db.query(AiProviderConfig)
        .filter(AiProviderConfig.organization_id == org_id, AiProviderConfig.provider == provider)
        .first()
    )
    model_col = _PROVIDER_MODEL_COLUMN.get(provider)
    model = (payload.model or "").strip()
    if not model:
        model = (
            (prow.model_name if prow else "")
            or (getattr(rec, model_col, "") if (rec and model_col) else "")
            or _DEFAULT_MODELS.get(provider, "")
        )

    resolved_base_url = (payload.base_url or "").strip()
    if not resolved_base_url and prow and prow.base_url:
        resolved_base_url = prow.base_url.strip()

    api_key = (payload.api_key or "").strip()
    if not api_key:
        if prow and prow.api_key_enc:
            api_key = decrypt_key(prow.api_key_enc)
        elif rec and _PROVIDER_KEY_COLUMN.get(provider):
            api_key = decrypt_key(getattr(rec, _PROVIDER_KEY_COLUMN[provider], ""))
        if not api_key:
            env_name = _PROVIDER_ENV_VAR.get(provider, "")
            if env_name:
                api_key = os.environ.get(env_name, "").strip()
            elif provider == "llama":
                api_key = os.environ.get("LLAMA_API_KEY", "").strip()
    if not api_key and provider != "llama":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"No API key available for {provider}. Enter one to test, or save it first.",
        )

    return await test_connection(provider, api_key, model, base_url=resolved_base_url)


@router.get("/org/ai-settings/usage")
def get_ai_usage_metrics(
    limit: int = Query(default=50, ge=1, le=200),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve tenant-scoped LLM token consumption, latency, and estimated cost observability."""
    m = _membership(db, user, x_organization_id, min_rank=4)
    rows = (
        db.query(LLMUsageLog)
        .filter(LLMUsageLog.organization_id == m.organization_id)
        .order_by(LLMUsageLog.created_at.desc())
        .limit(limit)
        .all()
    )
    total_tokens = sum(r.total_tokens for r in rows)
    total_cost = round(sum(r.estimated_cost_usd for r in rows), 6)
    avg_latency = round(sum(r.latency_ms for r in rows) / len(rows), 1) if rows else 0.0
    success_rate = round(sum(1 for r in rows if r.success) / len(rows), 3) if rows else 1.0
    return {
        "organization_id": m.organization_id,
        "summary": {
            "total_calls": len(rows),
            "total_tokens": total_tokens,
            "total_estimated_cost_usd": total_cost,
            "avg_latency_ms": avg_latency,
            "success_rate": success_rate,
        },
        "items": [
            {
                "id": r.id,
                "audit_id": r.audit_id,
                "task_type": r.task_type,
                "provider": r.provider,
                "model_name": r.model_name,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "estimated_cost_usd": r.estimated_cost_usd,
                "latency_ms": r.latency_ms,
                "success": r.success,
                "validation_status": r.validation_status,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }
