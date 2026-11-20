"""Organization AI provider settings — view (masked), configure, test connection.

Security model:
  - Only Admin/Owner may read or change these settings.
  - API keys are stored Fernet-encrypted in the database and are NEVER returned by any endpoint.
  - The frontend receives at most a 4-character hint per key.
  - Changing keys requires re-entering them; blank field = keep existing.
  - Resolution for pipeline runs: DB (if enabled) → environment .env → offline extractor.
"""
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership, rate_limit
from ..models import AiConfiguration, OrganizationMember, User
from ..services.ai_config import (
    decrypt_key,
    describe_ai_config,
    encrypt_key,
    key_hint,
    test_connection,
)

router = APIRouter(prefix="/api/v1", tags=["ai-settings"])

PROVIDERS = {"openai", "gemini", "anthropic", "claude", "deepseek", "llama", "ollama"}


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


@router.get("/org/ai-settings")
def get_ai_settings(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, 1)  # any member may view the masked status; changes restricted below
    return describe_ai_config(db, m.organization_id)


class AiSettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    provider: Optional[str] = Field(default=None, max_length=20)
    openai_model: Optional[str] = Field(default=None, max_length=120)
    gemini_model: Optional[str] = Field(default=None, max_length=120)
    openai_api_key: Optional[str] = None   # blank/None = keep; "__clear__" = remove
    gemini_api_key: Optional[str] = None


@router.put("/org/ai-settings")
def update_ai_settings(
    payload: AiSettingsUpdate,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, 4)
    org_id = m.organization_id
    rec = _get_or_create(db, org_id)

    if payload.provider is not None:
        provider = payload.provider.strip().lower()
        if provider and provider not in PROVIDERS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Provider must be 'openai', 'gemini' or '' (offline).")
        rec.provider = provider
    if payload.openai_model is not None and payload.openai_model.strip():
        rec.openai_model = payload.openai_model.strip()
    if payload.gemini_model is not None and payload.gemini_model.strip():
        rec.gemini_model = payload.gemini_model.strip()

    for field, enc_attr, hint_attr in (
        ("openai_api_key", "openai_api_key_enc", "openai_key_hint"),
        ("gemini_api_key", "gemini_api_key_enc", "gemini_key_hint"),
    ):
        value = getattr(payload, field)
        if value is None:
            continue
        value = value.strip()
        if value == "":
            continue                      # blank keeps existing key
        if value == "__clear__":
            setattr(rec, enc_attr, "")
            setattr(rec, hint_attr, "")
            continue
        setattr(rec, enc_attr, encrypt_key(value))
        setattr(rec, hint_attr, key_hint(value))

    if payload.enabled is not None:
        if payload.enabled:
            provider = rec.provider
            if provider not in PROVIDERS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a provider before enabling AI refinement.")
            has_key = bool(getattr(rec, f"{provider}_api_key_enc"))
            import os
            env_ok = (provider == "openai" and bool(os.environ.get("OPENAI_API_KEY", "").strip())) or (
                      provider == "gemini" and bool(os.environ.get("GEMINI_API_KEY", "").strip()))
            if not has_key and not env_ok:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    f"No API key stored for {provider} and no {provider.upper()}_API_KEY in the server environment. "
                    f"Enter a key or stay offline.",
                )
        rec.enabled = payload.enabled

    rec.updated_by = user.id
    db.commit()
    return describe_ai_config(db, org_id)


class AiTestRequest(BaseModel):
    provider: str = Field(max_length=20)
    model: Optional[str] = Field(default=None, max_length=120)
    api_key: Optional[str] = None   # when omitted, uses the stored/env key for the provider


@router.post("/org/ai-settings/test")
async def test_ai_connection(
    payload: AiTestRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _membership(db, user, x_organization_id, 4)
    org_id = m.organization_id
    rate_limit(f"ai-test:{org_id}", 5, 60)

    provider = (payload.provider or "").strip().lower()
    if provider not in PROVIDERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Provider must be 'openai' or 'gemini'.")

    rec = db.query(AiConfiguration).filter(AiConfiguration.organization_id == org_id).first()
    model = (payload.model or "").strip()
    if not model:
        model = ((getattr(rec, f"{provider}_model", "") if rec else "") or
                 ("gpt-4o-mini" if provider == "openai" else "gemini-1.5-flash"))

    api_key = (payload.api_key or "").strip()
    if not api_key:
        if rec:
            api_key = decrypt_key(getattr(rec, f"{provider}_api_key_enc"))
        if not api_key:
            import os
            env_key = os.environ.get("OPENAI_API_KEY" if provider == "openai" else "GEMINI_API_KEY", "").strip()
            api_key = env_key
    if not api_key:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"No API key available for {provider}. Enter one to test, or save it first.")

    return await test_connection(provider, api_key, model)
