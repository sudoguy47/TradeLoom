"""MCP personal access token (PAT) management.

Minting requires a dashboard JWT (`get_current_user`), so a PAT can never
mint another PAT. Tokens are org-bound and scoped (`read` / `write`); only
the SHA-256 hash is stored and the raw secret is returned exactly once.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLE_RANK, get_current_user, get_user_org_membership
from ..models import MCPAccessToken, User
from ..security import generate_mcp_token

router = APIRouter(prefix="/api/v1/mcp", tags=["mcp-tokens"])


class CreateTokenRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read"], max_length=2)
    expires_in_days: Optional[int] = Field(default=90, ge=1, le=365)
    organization_id: Optional[str] = Field(default=None, max_length=36)


def _serialize(t: MCPAccessToken) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "token_prefix": t.token_prefix,
        "scopes": t.scopes or [],
        "expires_at": t.expires_at.isoformat() if t.expires_at else None,
        "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
        "revoked_at": t.revoked_at.isoformat() if t.revoked_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@router.post("/tokens", status_code=status.HTTP_201_CREATED)
def create_mcp_token(
    payload: CreateTokenRequest,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scopes = sorted({s for s in payload.scopes if s in {"read", "write"}})
    if not scopes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At least one scope ('read' and/or 'write') is required.")
    membership = get_user_org_membership(user, db, org_id=payload.organization_id or x_organization_id)
    if "write" in scopes and ROLE_RANK.get(membership.role, 0) < ROLE_RANK["auditor"]:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "The 'write' MCP scope requires auditor role or higher in the organization.",
        )

    raw_token, prefix, token_hash = generate_mcp_token()
    expires_at = None
    if payload.expires_in_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    token = MCPAccessToken(
        user_id=user.id,
        organization_id=membership.organization_id,
        name=(payload.name or "").strip() or "MCP client",
        token_hash=token_hash,
        token_prefix=prefix,
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(token)
    db.commit()
    db.refresh(token)
    # Raw secret is returned ONCE here; it is never stored or logged.
    return {**_serialize(token), "token": raw_token}


@router.get("/tokens")
def list_mcp_tokens(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(MCPAccessToken)
        .filter(MCPAccessToken.user_id == user.id)
        .order_by(MCPAccessToken.created_at.desc())
        .all()
    )
    return {"items": [_serialize(t) for t in rows]}


@router.delete("/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_mcp_token(
    token_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token = db.get(MCPAccessToken, token_id)
    if not token:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Token not found.")
    if token.user_id != user.id:
        membership = get_user_org_membership(user, db, org_id=token.organization_id)
        if ROLE_RANK.get(membership.role, 0) < ROLE_RANK["admin"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the token owner or an org admin may revoke this token.")
    if token.revoked_at is None:
        token.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return None
