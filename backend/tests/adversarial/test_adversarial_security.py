"""Adversarial tests for multi-tenant isolation, role scoping, and security boundaries."""
import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Organization, OrganizationMember, User
from app.routers.org import _org
from app.routers.ai_settings import _membership


def test_multi_org_header_scoping(db_session: Session):
    """
    Adversarial scenario: A user is a 'viewer' in Org A, but an 'owner' in Org B.
    When X-Organization-Id specifies Org B, the user MUST be recognized as owner of Org B,
    and NOT fall back blindly to Org A's viewer role.
    """
    user = User(email="adversary@example.com", full_name="Adversarial User", password_hash="dummy")
    org_a = Organization(name="Org Alpha", slug="org-alpha-sec")
    org_b = Organization(name="Org Beta", slug="org-beta-sec")
    db_session.add_all([user, org_a, org_b])
    db_session.flush()

    # User joined Org A first (viewer) and Org B second (owner)
    mem_a = OrganizationMember(organization_id=org_a.id, user_id=user.id, role="viewer")
    mem_b = OrganizationMember(organization_id=org_b.id, user_id=user.id, role="owner")
    db_session.add_all([mem_a, mem_b])
    db_session.commit()

    # 1. Without header: resolves to primary (Org A, viewer)
    default_mem = _org(db_session, user, None)
    assert default_mem.organization_id == org_a.id
    assert default_mem.role == "viewer"

    # 2. With X-Organization-Id for Org B: MUST resolve to Org B (owner)
    scoped_mem = _org(db_session, user, org_b.id)
    assert scoped_mem.organization_id == org_b.id
    assert scoped_mem.role == "owner"

    # 3. AI settings access in Org B (requires admin/owner rank >= 4) MUST SUCCEED
    ai_mem = _membership(db_session, user, org_b.id, min_rank=4)
    assert ai_mem.organization_id == org_b.id
    assert ai_mem.role == "owner"

    # 4. AI settings access in Org A MUST BE REJECTED with 403 Forbidden (viewer rank < 4)
    with pytest.raises(HTTPException) as exc_info:
        _membership(db_session, user, org_a.id, min_rank=4)
    assert exc_info.value.status_code == 403


def test_unaffiliated_org_access_rejected(db_session: Session):
    """A user attempting to specify an organization they do not belong to must be denied (403)."""
    user = User(email="outsider@example.com", full_name="Outsider", password_hash="dummy")
    foreign_org = Organization(name="Foreign Org", slug="foreign-org-sec")
    db_session.add_all([user, foreign_org])
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        _org(db_session, user, foreign_org.id)
    assert exc_info.value.status_code == 403
