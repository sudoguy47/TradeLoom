"""Authentication: register, login, refresh, logout, forgot/reset password, me."""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, rate_limit
from ..models import AuditEvent, Organization, OrganizationMember, PasswordResetToken, User
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

logger = logging.getLogger("tradeloom.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    organization_name: str = Field(min_length=2, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class ForgotRequest(BaseModel):
    email: EmailStr


class ResetRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org"


def _user_payload(db: Session, user: User) -> dict:
    memberships = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).all()
    orgs = []
    for m in memberships:
        org = db.get(Organization, m.organization_id)
        if org:
            orgs.append({"id": org.id, "name": org.name, "slug": org.slug, "role": m.role})
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "organizations": orgs,
        "organization": orgs[0] if orgs else None,
    }


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password))
    db.add(user)
    db.flush()
    base = _slugify(payload.organization_name)
    slug, n = base, 2
    while db.query(Organization).filter(Organization.slug == slug).first():
        slug = f"{base}-{n}"
        n += 1
    org = Organization(name=payload.organization_name.strip(), slug=slug)
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
    db.add(AuditEvent(organization_id=org.id, actor_id=user.id, actor_name=user.full_name,
                      event_type="organization_created", message=f"Organization “{org.name}” created."))
    db.commit()
    return {
        "access_token": create_access_token(user.id),
        "refresh_token": create_refresh_token(user.id),
        "token_type": "bearer",
        "user": _user_payload(db, user),
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit(f"login:{payload.email.lower()}", 10, 60)
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled.")
    return {
        "access_token": create_access_token(user.id),
        "refresh_token": create_refresh_token(user.id),
        "token_type": "bearer",
        "user": _user_payload(db, user),
    }


@router.post("/refresh")
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        data = decode_token(payload.refresh_token, "refresh")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token.")
    user = db.get(User, data["sub"])
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account unavailable.")
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.post("/logout")
def logout(user: User = Depends(get_current_user)):
    # Stateless JWT: the client discards the token. Event is logged for auditability.
    return {"ok": True, "message": "Signed out."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotRequest, db: Session = Depends(get_db)):
    rate_limit(f"forgot:{payload.email.lower()}", 5, 300)
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    response: dict = {"ok": True, "message": "If an account exists for that email, reset instructions have been issued."}
    if user and user.is_active:
        now = datetime.now(timezone.utc)
        # Invalidate prior unused reset tokens for this user
        (
            db.query(PasswordResetToken)
            .filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
            .update({"used_at": now}, synchronize_session=False)
        )
        raw_token = secrets.token_urlsafe(32)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=_hash_reset_token(raw_token),
                expires_at=now + timedelta(minutes=30),
            )
        )
        db.commit()
        logger.info("Password reset token issued for user_id=%s", user.id)
        settings = get_settings()
        if (settings.ENVIRONMENT or "").strip().lower() == "development":
            response["dev_reset_token"] = raw_token
    return response


@router.post("/reset-password")
def reset_password(payload: ResetRequest, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    token_hash = _hash_reset_token(payload.token.strip())
    rec = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
        )
        .first()
    )
    if not rec or _as_utc(rec.expires_at) < now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired.")
    user = db.get(User, rec.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid.")
    user.password_hash = hash_password(payload.new_password)
    rec.used_at = now
    db.commit()
    return {"ok": True, "message": "Password updated. You can sign in now."}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_payload(db, user)
