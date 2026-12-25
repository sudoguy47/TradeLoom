"""Team management: members, invites, role changes; organization settings; profile."""
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership
from ..models import AuthToken, Organization, OrganizationMember, SecurityEvent, User, utcnow
from ..security import hash_password, validate_password_strength
from ..services.audit_service import log_event

router = APIRouter(prefix="/api/v1", tags=["org"])

ROLES = {"owner", "admin", "commercial_manager", "auditor", "viewer"}


def _org(db: Session, user: User, org_id: Optional[str] = None) -> OrganizationMember:
    return get_user_org_membership(user, db, org_id)


def _serialize_member(db, m: OrganizationMember, user: Optional[User] = None) -> dict:
    if user is None:
        user = db.get(User, m.user_id)
    return {
        "id": m.id, "user_id": m.user_id, "role": m.role,
        "email": user.email if user else "", "full_name": user.full_name if user else "",
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/org")
def get_org(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    org = db.get(Organization, m.organization_id)
    return {"id": org.id, "name": org.name, "slug": org.slug, "retention_days": org.retention_days, "role": m.role}


@router.patch("/org")
def update_org(
    payload: dict,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    if ROLE_RANK.get(m.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required.")
    org = db.get(Organization, m.organization_id)
    if "name" in payload and isinstance(payload["name"], str) and payload["name"].strip():
        org.name = payload["name"].strip()
    if "retention_days" in payload and isinstance(payload["retention_days"], int):
        org.retention_days = max(7, min(3650, payload["retention_days"]))
    log_event(db, org.id, None, "org_updated", f"Organization settings updated by {user.full_name}.", user)
    db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug, "retention_days": org.retention_days}


@router.get("/team")
def list_team(
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    members = db.query(OrganizationMember).filter(OrganizationMember.organization_id == m.organization_id).order_by(OrganizationMember.created_at).all()
    # Prefetch users in one query instead of db.get() per member (N+1).
    users = {
        u.id: u
        for u in db.query(User).filter(User.id.in_([x.user_id for x in members])).all()
    } if members else {}
    return {"items": [_serialize_member(db, x, users.get(x.user_id)) for x in members]}


class InviteRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(default="", max_length=200)
    role: str = Field(default="auditor")


@router.post("/team/invite", status_code=status.HTTP_201_CREATED)
def invite_member(
    payload: InviteRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    if ROLE_RANK.get(m.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required to invite members.")
    if payload.role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid role.")
    if payload.role == "owner" and m.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can grant the owner role.")
    org_id = m.organization_id
    email = payload.email.lower()
    target = db.query(User).filter(User.email == email).first()
    temporary_password = None
    if target:
        if db.query(OrganizationMember).filter(OrganizationMember.organization_id == org_id, OrganizationMember.user_id == target.id).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "That user is already a member of this organization.")
    else:
        temporary_password = secrets.token_urlsafe(9)
        target = User(email=email, full_name=payload.full_name.strip() or email.split("@")[0],
                      password_hash=hash_password(temporary_password))
        db.add(target)
        db.flush()
    db.add(OrganizationMember(organization_id=org_id, user_id=target.id, role=payload.role))
    log_event(db, org_id, None, "member_invited", f"{target.email} invited as {payload.role.replace('_', ' ')}.", user)
    db.commit()
    response = {"ok": True, "user_id": target.id, "email": target.email, "role": payload.role}
    if temporary_password:
        response["temporary_password"] = temporary_password
        response["note"] = "Share this temporary password with the member securely; it will not be shown again."
    return response


class RolePatch(BaseModel):
    role: str


@router.patch("/team/{member_id}")
def update_member_role(
    member_id: str,
    payload: RolePatch,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    if m.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the organization owner can change roles.")
    if payload.role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid role.")
    target = db.get(OrganizationMember, member_id)
    if not target or target.organization_id != m.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    owners = db.query(OrganizationMember).filter(OrganizationMember.organization_id == m.organization_id, OrganizationMember.role == "owner").all()
    if target.role == "owner" and payload.role != "owner" and len(owners) == 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot demote the last owner of the organization.")
    target.role = payload.role
    target_user = db.get(User, target.user_id)
    log_event(db, m.organization_id, None, "role_changed", f"{target_user.email if target_user else target.user_id} is now {payload.role}.", user)
    db.commit()
    return _serialize_member(db, target)


@router.delete("/team/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    member_id: str,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = _org(db, user, x_organization_id)
    if ROLE_RANK.get(m.role, 0) < 4:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin or owner required.")
    target = db.get(OrganizationMember, member_id)
    if not target or target.organization_id != m.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    owners = db.query(OrganizationMember).filter(OrganizationMember.organization_id == m.organization_id, OrganizationMember.role == "owner").all()
    if target.role == "owner" and len(owners) == 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot remove the last owner of the organization.")
    if target.user_id == user.id and target.role == "owner":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot remove yourself as owner.")
    target_user = db.get(User, target.user_id)
    db.delete(target)
    log_event(db, m.organization_id, None, "member_removed", f"{target_user.email if target_user else target.user_id} removed from the organization.", user)
    db.commit()
    return None


@router.get("/org/rules")
def list_rules(user: User = Depends(get_current_user)):
    """Ruleset metadata for the audit workspace (transparent rule references, PRD §10.7)."""
    from ..config import get_settings
    from ..services.comparison import CHECKS
    settings = get_settings()
    return {
        "ruleset": {"name": settings.RULESET_NAME, "version": settings.RULESET_VERSION,
                    "disclaimer": "This is the MVP rule subset. It has NOT been validated by qualified trade finance professionals and must not be relied on as legal advice or as a complete UCP 600 / ISBP examination."},
        "rules": [
            {"id": c["id"], "category": c["category"], "field": c["field"],
             "title": c["title"], "rule_reference": c["rule"]}
            for c in CHECKS
        ],
    }


class ProfilePatch(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)


@router.patch("/me/profile")
def update_profile(payload: ProfilePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.full_name:
        user.full_name = payload.full_name.strip()
        db.commit()
    return {"id": user.id, "email": user.email, "full_name": user.full_name}


class PasswordPatch(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/me/password")
def change_password(payload: PasswordPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..security import verify_password

    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    msg = validate_password_strength(payload.new_password)
    if msg:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, msg)
    user.password_hash = hash_password(payload.new_password)
    # Invalidate every outstanding token (access via token_version,
    # refresh via row revocation) — the caller must sign in again.
    user.token_version = (user.token_version or 0) + 1
    db.query(AuthToken).filter(
        AuthToken.user_id == user.id,
        AuthToken.token_type == "refresh",  # nosec B105
        AuthToken.used_at.is_(None),
    ).update({"used_at": utcnow()}, synchronize_session=False)
    membership = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == user.id)
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    db.add(
        SecurityEvent(
            user_id=user.id,
            organization_id=membership.organization_id if membership else None,
            event_type="password_changed",
            outcome="success",
            event_metadata={},
        )
    )
    db.commit()
    return {"ok": True}
