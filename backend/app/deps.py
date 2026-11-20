"""Auth dependencies: current user, multi-tenant org membership, role checks, resource authorization."""
import time
from collections import defaultdict, deque
from typing import Optional, Tuple

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .database import get_db
from .models import Audit, Document, Finding, OrganizationMember, User
from .security import decode_token

ROLE_RANK = {
    "viewer": 1,
    "auditor": 2,
    "commercial_manager": 3,
    "admin": 4,
    "owner": 5,
}


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, "access")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, payload.get("sub", ""))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or disabled")
    return user


def get_optional_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Resolve current authenticated user if token present; returns None for anonymous requests."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, "access")
        user = db.get(User, payload.get("sub", ""))
        return user if (user and user.is_active) else None
    except Exception:
        return None



def get_user_org_membership(
    user: User,
    db: Session,
    org_id: Optional[str] = None,
) -> OrganizationMember:
    """Resolve the user's membership for a specific tenant org, or fallback to their primary org."""
    q = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id)
    if org_id:
        q = q.filter(OrganizationMember.organization_id == org_id)
    membership = q.order_by(OrganizationMember.created_at.asc()).first()
    if not membership:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "User does not have an active membership in the target organization",
        )
    return membership


def get_membership(
    user: User = Depends(get_current_user),
    org_id: Optional[str] = None,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
) -> OrganizationMember:
    """Resolve the user's membership for a target org (explicit or header), or their primary org."""
    target_org = org_id or x_organization_id
    return get_user_org_membership(user, db, target_org)


def require_roles(*roles: str, org_id: Optional[str] = None):
    allowed = {r: ROLE_RANK[r] for r in roles}
    min_rank = min(allowed.values()) if allowed else 5

    def _dep(
        user: User = Depends(get_current_user),
        x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
        db: Session = Depends(get_db),
    ) -> OrganizationMember:
        target_org = org_id or x_organization_id
        membership = get_user_org_membership(user, db, target_org)
        if ROLE_RANK.get(membership.role, 0) < min_rank:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Insufficient permissions in organization. Required: {', '.join(roles)}",
            )
        return membership

    return _dep


# ============================================================================
# Multi-Tenant Resource Authorization Helpers (Prevent Cross-Tenant Leakage)
# ============================================================================

def verify_audit_access(
    db: Session,
    user: User,
    audit_id: str,
    min_role: Optional[str] = None,
) -> Tuple[Audit, OrganizationMember]:
    """
    Ensure the audit exists and that the user belongs to the exact organization
    owning that audit with at least min_role.
    Returns (Audit, OrganizationMember).
    """
    audit = db.get(Audit, audit_id)
    if not audit:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit not found.")

    # Multi-tenant isolation: verify user is a member of the audit's owning organization
    membership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == audit.organization_id,
        )
        .first()
    )
    if not membership:
        # Cross-tenant access denied: return 404 to avoid leaking audit existence
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit not found.")

    if min_role:
        min_rank = ROLE_RANK.get(min_role, 5)
        if ROLE_RANK.get(membership.role, 0) < min_rank:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Insufficient role for this operation. Required: {min_role}.",
            )

    return audit, membership


def verify_document_access(
    db: Session,
    user: User,
    document_id: str,
    min_role: Optional[str] = None,
) -> Tuple[Document, Audit, OrganizationMember]:
    """
    Ensure document exists, resolve parent audit, and verify user belongs to
    the owning organization with required role rank.
    """
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")

    audit, membership = verify_audit_access(db, user, doc.audit_id, min_role=min_role)
    return doc, audit, membership


def verify_finding_access(
    db: Session,
    user: User,
    finding_id: str,
    min_role: Optional[str] = None,
) -> Tuple[Finding, Audit, OrganizationMember]:
    """
    Ensure finding exists, resolve parent audit, and verify user belongs to
    the owning organization with required role rank.
    """
    finding = db.get(Finding, finding_id)
    if not finding:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found.")

    audit, membership = verify_audit_access(db, user, finding.audit_id, min_role=min_role)
    return finding, audit, membership


# ---- simple in-memory sliding-window rate limiter for sensitive endpoints ----
_buckets: dict[str, deque] = defaultdict(deque)


def rate_limit(key: str, max_calls: int, window_seconds: int):
    now = time.time()
    dq = _buckets[key]
    while dq and now - dq[0] > window_seconds:
        dq.popleft()
    if len(dq) >= max_calls:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please try again shortly.")
    dq.append(now)
