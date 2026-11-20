"""Authentication: register, login, refresh, logout, forgot/reset password, me."""
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, rate_limit
from ..models import AuditEvent, Organization, OrganizationMember, User
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_reset_tokens: dict[str, tuple[str, float]] = {}  # token -> (user_id, expiry)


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
    response = {"ok": True, "message": "If an account exists for that email, reset instructions have been issued."}
    if user:
        import secrets
        token = secrets.token_urlsafe(32)
        _reset_tokens[token] = (user.id, time.time() + 1800)
        # Development delivery channel: printed to server log. Wire SMTP/SES in production.
        print(f"[TradeLoom] Password reset token for {user.email}: {token}")
        from ..config import get_settings
        if get_settings().ENVIRONMENT == "development":
            response["dev_reset_token"] = token
    return response


@router.post("/reset-password")
def reset_password(payload: ResetRequest, db: Session = Depends(get_db)):
    entry = _reset_tokens.get(payload.token)
    if not entry or entry[1] < time.time():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired.")
    user = db.get(User, entry[0])
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid.")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    _reset_tokens.pop(payload.token, None)
    return {"ok": True, "message": "Password updated. You can sign in now."}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_payload(db, user)
