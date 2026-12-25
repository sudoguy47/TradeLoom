"""Authentication: register, login (+MFA challenge), refresh rotation, logout,
forgot/reset password, email verification, MFA enrollment, me."""
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership, rate_limit
from ..models import (
    AuditEvent,
    AuthToken,
    LoginAttempt,
    Organization,
    OrganizationMember,
    PasswordResetToken,
    SecurityEvent,
    User,
)
from ..security import (
    create_access_token,
    create_refresh_token,
    create_token,
    decode_token,
    hash_password,
    hash_token,
    needs_rehash,
    validate_password_strength,
    verify_password,
)

logger = logging.getLogger("tradeloom.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_IP_EMAIL_LIMIT = 10       # failures per (email, IP) per window
LOGIN_ACCOUNT_LIMIT = 30        # failures per email (any IP) per window
VERIFY_TOKEN_TTL = timedelta(hours=24)
MFA_CHALLENGE_TTL = timedelta(minutes=5)


def _hash_reset_token(raw_token: str) -> str:
    return hash_token(raw_token)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _client_ip(request: Optional[Request]) -> str:
    """Best-effort client IP. X-Forwarded-For is honored only when the
    deployment sets TRUST_PROXY_HEADERS (a known proxy must strip it)."""
    if request is None:
        return ""
    if get_settings().TRUST_PROXY_HEADERS:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "") or ""


def _user_agent(request: Optional[Request]) -> str:
    return (request.headers.get("user-agent", "") if request else "")[:300]


def _primary_org_id(db: Session, user_id: str) -> Optional[str]:
    m = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == user_id)
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    return m.organization_id if m else None


def _record_event(
    db: Session,
    user_id: Optional[str],
    organization_id: Optional[str],
    event_type: str,
    outcome: str = "success",
    request: Optional[Request] = None,
    metadata: Optional[dict] = None,
) -> None:
    """Append a security event (caller owns the commit)."""
    db.add(
        SecurityEvent(
            user_id=user_id,
            organization_id=organization_id,
            event_type=event_type,
            outcome=outcome,
            ip_address=_client_ip(request),
            user_agent=_user_agent(request),
            event_metadata=metadata or {},
        )
    )


def _issue_token_pair(db: Session, user: User, family_id: Optional[str] = None) -> dict:
    """Mint an access+refresh pair and persist the refresh token (hashed).

    Refresh tokens are single-use and family-linked: rotation marks the
    presented row used and issues a successor in the same family.
    """
    family_id = family_id or uuid.uuid4().hex
    jti = uuid.uuid4().hex
    access = create_access_token(user.id, token_version=user.token_version or 0, family_id=family_id)
    refresh = create_refresh_token(
        user.id, token_version=user.token_version or 0, family_id=family_id, jti=jti
    )
    db.add(
        AuthToken(
            user_id=user.id,
            token_type="refresh",  # nosec B106
            token_hash=hash_token(refresh),
            family_id=family_id,
            expires_at=_now() + timedelta(days=get_settings().REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}  # nosec B105


def _revoke_refresh_tokens(db: Session, user_id: str, family_id: Optional[str] = None) -> None:
    q = db.query(AuthToken).filter(
        AuthToken.user_id == user_id,
        AuthToken.token_type == "refresh",  # nosec B105
        AuthToken.used_at.is_(None),
    )
    if family_id:
        q = q.filter(AuthToken.family_id == family_id)
    q.update({"used_at": _now()}, synchronize_session=False)


def _send_email_best_effort(to: str, subject: str, body: str) -> None:
    """Transactional email via the configured provider; failures are logged
    and never break the calling auth flow."""
    try:
        from ..services.notifications.email_provider import OutboundEmail, get_email_provider

        provider = get_email_provider()
        if not provider.is_configured():
            return
        provider.send(
            OutboundEmail(
                to_addresses=[to],
                subject=subject,
                text_body=body,
                html_body="",
                event_id=f"auth-{uuid.uuid4()}",
            )
        )
    except Exception:  # noqa: BLE001 - email must never break auth
        logger.warning("Security email delivery failed for %s", to, exc_info=True)


def _create_verify_token(db: Session, user: User) -> str:
    now = _now()
    db.query(AuthToken).filter(
        AuthToken.user_id == user.id,
        AuthToken.token_type == "verify_email",  # nosec B105
        AuthToken.used_at.is_(None),
    ).update({"used_at": now}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            user_id=user.id,
            token_type="verify_email",  # nosec B106
            token_hash=hash_token(raw),
            expires_at=now + VERIFY_TOKEN_TTL,
        )
    )
    return raw


def _send_verification_email(user: User, raw_token: str) -> None:
    link = f"{get_settings().APP_PUBLIC_URL}/verify-email?token={raw_token}"
    _send_email_best_effort(
        user.email,
        "Verify your TradeLoom email",
        f"Welcome to TradeLoom. Confirm your email address (valid 24 hours):\n{link}\n"
        "If you did not create this account, ignore this message.",
    )


def _check_password_policy(password: str) -> None:
    msg = validate_password_strength(password)
    if msg:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, msg)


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


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


class ForgotRequest(BaseModel):
    email: EmailStr


class ResetRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str


class MfaVerifyRequest(BaseModel):
    mfa_token: str
    code: str


class MfaCodeRequest(BaseModel):
    code: str


class MfaDisableRequest(BaseModel):
    code: str
    password: str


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
        "email_verified": bool(user.email_verified_at),
        "mfa_enabled": bool(user.mfa_enabled),
        "organizations": orgs,
        "organization": orgs[0] if orgs else None,
    }


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    _check_password_policy(payload.password)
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
    pair = _issue_token_pair(db, user)
    raw_verify = _create_verify_token(db, user)
    _record_event(db, user.id, org.id, "register")
    db.commit()
    db.refresh(user)
    _send_verification_email(user, raw_verify)
    response = {**pair, "user": _user_payload(db, user)}
    if (get_settings().ENVIRONMENT or "").strip().lower() == "development":
        response["dev_verification_token"] = raw_verify
    return response


def _login_failures(db: Session, email: str, ip: str) -> tuple[int, int]:
    cutoff = _now() - LOGIN_WINDOW
    base = db.query(LoginAttempt).filter(
        LoginAttempt.email == email,
        LoginAttempt.success.is_(False),
        LoginAttempt.created_at >= cutoff,
    )
    by_ip = base.filter(LoginAttempt.ip_address == ip).count() if ip else 0
    return by_ip, base.count()


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower()
    ip = _client_ip(request)
    fail_ip, fail_account = _login_failures(db, email, ip)
    if fail_ip >= LOGIN_IP_EMAIL_LIMIT or fail_account >= LOGIN_ACCOUNT_LIMIT:
        _record_event(db, None, None, "login_throttled", outcome="failure", request=request,
                      metadata={"email": email})
        db.commit()
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed sign-in attempts. Please try again shortly.",
        )
    user = db.query(User).filter(User.email == email).first()
    password_ok = bool(user) and verify_password(payload.password, user.password_hash)
    db.add(LoginAttempt(email=email, ip_address=ip, success=bool(password_ok and user and user.is_active)))
    org_id = _primary_org_id(db, user.id) if user else None
    if not password_ok:
        _record_event(db, user.id if user else None, org_id, "login_failure", outcome="failure", request=request)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    if not user.is_active:
        _record_event(db, user.id, org_id, "login_failure", outcome="failure", request=request,
                      metadata={"reason": "account_disabled"})
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled.")
    # Transparent hash upgrade (legacy PBKDF2 -> Argon2id) on successful login.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    if user.mfa_enabled:
        _record_event(db, user.id, org_id, "mfa_challenge_issued", request=request)
        db.commit()
        mfa_token = create_token(
            user.id, "mfa_challenge", MFA_CHALLENGE_TTL, {"tv": user.token_version or 0}
        )
        return {"mfa_required": True, "mfa_token": mfa_token}
    pair = _issue_token_pair(db, user)
    _record_event(db, user.id, org_id, "login_success", request=request)
    db.commit()
    return {**pair, "user": _user_payload(db, user)}


def _verify_totp(user: User, code: str) -> bool:
    if not user.mfa_secret_enc:
        return False
    from ..services.ai_config import decrypt_key

    try:
        secret = decrypt_key(user.mfa_secret_enc)
    except Exception:
        return False
    return pyotp.TOTP(secret).verify((code or "").replace(" ", ""), valid_window=1)


def _consume_recovery_code(db: Session, user: User, code: str) -> bool:
    normalized = (code or "").strip().upper()
    if not normalized:
        return False
    digest = hash_token(normalized)
    hashes = list(user.mfa_recovery_hashes or [])
    if digest in hashes:
        hashes.remove(digest)
        user.mfa_recovery_hashes = hashes
        return True
    return False


def _mfa_code_valid(db: Session, user: User, code: str) -> bool:
    return _verify_totp(user, code) or _consume_recovery_code(db, user, code)


@router.post("/mfa/verify")
def mfa_verify(payload: MfaVerifyRequest, request: Request, db: Session = Depends(get_db)):
    """Second factor: exchange an MFA challenge token + TOTP/recovery code
    for a full token pair. This is the ONLY way an MFA-enabled account can
    obtain tokens — no alternate flow bypasses it."""
    try:
        data = decode_token(payload.mfa_token, "mfa_challenge")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired verification session. Please sign in again.")
    user = db.get(User, data["sub"])
    if not user or not user.is_active or not user.mfa_enabled:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired verification session. Please sign in again.")
    if data.get("tv", 0) != (user.token_version or 0):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session has been revoked. Please sign in again.")
    rate_limit(f"mfa:{user.id}", 5, 300)
    org_id = _primary_org_id(db, user.id)
    if not _mfa_code_valid(db, user, payload.code):
        _record_event(db, user.id, org_id, "mfa_verification_failure", outcome="failure", request=request)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid verification code.")
    pair = _issue_token_pair(db, user)
    _record_event(db, user.id, org_id, "mfa_verified", request=request)
    _record_event(db, user.id, org_id, "login_success", request=request)
    db.commit()
    return {**pair, "user": _user_payload(db, user)}


@router.post("/mfa/enroll")
def mfa_enroll(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Start MFA enrollment: issue a pending TOTP secret (enabled only after
    confirm). Returns the base32 secret + otpauth URI for authenticator apps."""
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "MFA is already enabled. Disable it before re-enrolling.")
    from ..services.ai_config import encrypt_key

    secret = pyotp.random_base32()
    user.mfa_secret_enc = encrypt_key(secret)
    _record_event(db, user.id, _primary_org_id(db, user.id), "mfa_enrollment_started", request=request)
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="TradeLoom")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/mfa/confirm")
def mfa_confirm(payload: MfaCodeRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "MFA is already enabled.")
    if not user.mfa_secret_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Start MFA enrollment first.")
    if not _verify_totp(user, payload.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid verification code.")
    codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
    user.mfa_enabled = True
    user.mfa_recovery_hashes = [hash_token(c) for c in codes]
    _record_event(db, user.id, _primary_org_id(db, user.id), "mfa_enabled", request=request)
    db.commit()
    return {"ok": True, "recovery_codes": codes}


@router.post("/mfa/disable")
def mfa_disable(payload: MfaDisableRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Disabling MFA requires the current password plus a valid TOTP or
    recovery code (re-authentication for sensitive security changes)."""
    if not user.mfa_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "MFA is not enabled.")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect.")
    if not _mfa_code_valid(db, user, payload.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid verification code.")
    user.mfa_enabled = False
    user.mfa_secret_enc = ""  # nosec B105
    user.mfa_recovery_hashes = []
    _record_event(db, user.id, _primary_org_id(db, user.id), "mfa_disabled", request=request)
    db.commit()
    return {"ok": True}


@router.post("/refresh")
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        data = decode_token(payload.refresh_token, "refresh")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token.")
    user = db.get(User, data["sub"])
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account unavailable.")
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == hash_token(payload.refresh_token), AuthToken.token_type == "refresh")  # nosec B105
        .first()
    )
    if row is None:
        # Pre-rotation tokens have no server record: force re-authentication
        # rather than trusting an untracked credential.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token is no longer valid. Please sign in again.")
    if row.used_at is not None:
        # Reuse of a rotated/revoked token signals theft: revoke everything.
        _revoke_refresh_tokens(db, user.id)
        user.token_version = (user.token_version or 0) + 1
        _record_event(db, user.id, _primary_org_id(db, user.id), "refresh_token_reuse_detected",
                      outcome="failure", metadata={"family_id": row.family_id})
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token reuse detected. Please sign in again.")
    if _as_utc(row.expires_at) < _now() or data.get("tv", 0) != (user.token_version or 0):
        row.used_at = _now()
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token.")
    row.used_at = _now()
    pair = _issue_token_pair(db, user, family_id=row.family_id or None)
    db.commit()
    return pair


@router.post("/logout")
def logout(
    request: Request,
    payload: Optional[LogoutRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke the current session's refresh-token family (and the presented
    refresh token when supplied). Access tokens die with the token-version
    bump only on global revocation; per-device logout revokes the family."""
    if payload and payload.refresh_token:
        row = (
            db.query(AuthToken)
            .filter(AuthToken.token_hash == hash_token(payload.refresh_token), AuthToken.token_type == "refresh")  # nosec B105
            .first()
        )
        if row and row.user_id == user.id and row.used_at is None:
            row.used_at = _now()
    auth_hdr = request.headers.get("authorization", "") if request else ""
    if auth_hdr.lower().startswith("bearer "):
        try:
            fam = decode_token(auth_hdr.split(" ", 1)[1].strip(), "access").get("fam")
        except Exception:
            fam = None
        if fam:
            _revoke_refresh_tokens(db, user.id, family_id=fam)
    _record_event(db, user.id, _primary_org_id(db, user.id), "logout", request=request)
    db.commit()
    return {"ok": True, "message": "Signed out."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit(f"forgot:{payload.email.lower()}", 5, 300)
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    response: dict = {"ok": True, "message": "If an account exists for that email, reset instructions have been issued."}
    if user and user.is_active:
        now = _now()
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
        _record_event(db, user.id, _primary_org_id(db, user.id), "password_reset_requested", request=request)
        db.commit()
        _send_email_best_effort(
            user.email,
            "Reset your TradeLoom password",
            "Reset your password (valid 30 minutes):\n"
            f"{get_settings().APP_PUBLIC_URL}/reset-password?token={raw_token}\n"
            "If you did not request this, ignore this message — your password is unchanged.",
        )
        if (get_settings().ENVIRONMENT or "").strip().lower() == "development":
            response["dev_reset_token"] = raw_token
    return response


@router.post("/reset-password")
def reset_password(payload: ResetRequest, request: Request, db: Session = Depends(get_db)):
    _check_password_policy(payload.new_password)
    now = _now()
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
    user.token_version = (user.token_version or 0) + 1
    rec.used_at = now
    _revoke_refresh_tokens(db, user.id)
    _record_event(db, user.id, _primary_org_id(db, user.id), "password_reset", request=request)
    db.commit()
    _send_email_best_effort(
        user.email,
        "Your TradeLoom password was changed",
        "Your TradeLoom password was just changed and all existing sessions were signed out. "
        "If this was not you, contact your organization admin immediately.",
    )
    return {"ok": True, "message": "Password updated. You can sign in now."}


@router.post("/verify-email")
def verify_email(payload: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == hash_token(payload.token.strip()), AuthToken.token_type == "verify_email")  # nosec B105
        .first()
    )
    if not row or row.used_at is not None or _as_utc(row.expires_at) < _now():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verification token is invalid or expired.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verification token is invalid.")
    row.used_at = _now()
    user.email_verified_at = _now()
    _record_event(db, user.id, _primary_org_id(db, user.id), "email_verified", request=request)
    db.commit()
    return {"ok": True}


@router.post("/resend-verification")
def resend_verification(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limit(f"verify:{user.id}", 3, 3600)
    if user.email_verified_at:
        return {"ok": True, "message": "Email already verified."}
    raw = _create_verify_token(db, user)
    db.commit()
    _send_verification_email(user, raw)
    return {"ok": True, "message": "If needed, a new verification link has been sent."}


@router.get("/security/events")
def list_security_events(
    limit: int = Query(100, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Recent security events for the caller's primary organization (admins/owners)."""
    membership = get_user_org_membership(user, db)
    if ROLE_RANK.get(membership.role, 0) < ROLE_RANK["admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required.")
    rows = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.organization_id == membership.organization_id)
        .order_by(SecurityEvent.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "event_type": r.event_type,
                "outcome": r.outcome,
                "ip_address": r.ip_address,
                "user_agent": r.user_agent,
                "metadata": r.event_metadata or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_payload(db, user)
