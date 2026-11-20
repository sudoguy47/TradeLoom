"""Automated tests for Live /docs Module (YC Pitch Deck, Technical Specs, Access Control & Scheduling)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.database import Base
from app.models import DocsConfiguration, OrganizationMember, User
from app.services.docs_service import (
    DEFAULT_DOCS_CONTENT,
    DEFAULT_SCHEDULED_END,
    DEFAULT_SCHEDULED_START,
    get_or_create_docs_config,
)


@pytest.fixture(autouse=True)
def clean_db(test_engine):
    yield
    with test_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.commit()


def test_docs_public_status_default(client, db_session: Session):
    """Verify /docs/status returns active status under default schedule."""
    # Ensure config created
    get_or_create_docs_config(db_session)

    resp = client.get("/api/v1/docs/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "available" in data
    assert "current_time" in data
    assert data["is_public"] is True


def test_docs_content_access_control_and_team(client, test_setup, db_session: Session):
    """Verify /docs/content delivers YC pitch deck, team members, and live telemetry."""
    cfg = get_or_create_docs_config(db_session)
    # Ensure dates encompass now
    cfg.scheduled_start = datetime.now(timezone.utc) - timedelta(days=1)
    cfg.scheduled_end = datetime.now(timezone.utc) + timedelta(days=10)
    cfg.is_public = True
    db_session.commit()

    resp = client.get("/api/v1/docs/content")
    assert resp.status_code == 200
    data = resp.json()

    assert data["available"] is True
    assert "pitch_deck" in data
    assert "team" in data
    assert "live_telemetry" in data

    # Verify Mandatory Team Section requirements
    team = data["team"]
    assert "members" in team
    assert len(team["members"]) >= 4
    for member in team["members"]:
        assert "name" in member
        assert "role" in member
        assert "email" in member
        assert "avatar_url" in member
        assert member["email"].endswith("@tradeloom.app")


def test_docs_visibility_toggle_off_blocks_public(client, test_setup, db_session: Session):
    """Verify turning is_public=False blocks anonymous users with 403 Forbidden."""
    cfg = get_or_create_docs_config(db_session)
    cfg.is_public = False
    db_session.commit()

    # Anonymous request -> 403
    resp = client.get("/api/v1/docs/content")
    assert resp.status_code == 403
    detail = resp.json()["detail"]
    assert detail["available"] is False
    assert "private" in detail["message"].lower()

    # Admin user preview override -> 200 with can_preview=True
    # user_dual is owner in org_alpha
    admin_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    admin_resp = client.get("/api/v1/docs/content", headers=admin_headers)
    assert admin_resp.status_code == 200
    admin_data = admin_resp.json()
    assert admin_data["can_preview"] is True


def test_docs_scheduling_window_enforcement(client, test_setup, db_session: Session):
    """Verify that scheduling in the future blocks public access until window opens."""
    cfg = get_or_create_docs_config(db_session)
    cfg.is_public = True
    cfg.scheduled_start = datetime.now(timezone.utc) + timedelta(days=5)  # 5 days in future
    cfg.scheduled_end = datetime.now(timezone.utc) + timedelta(days=10)
    db_session.commit()

    # Anonymous access blocked
    resp = client.get("/api/v1/docs/content")
    assert resp.status_code == 403
    assert resp.json()["detail"]["available"] is False
    assert "scheduled" in resp.json()["detail"]["message"].lower()

    # Admin access still allowed via preview override
    admin_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    admin_resp = client.get("/api/v1/docs/content", headers=admin_headers)
    assert admin_resp.status_code == 200
    assert admin_resp.json()["can_preview"] is True


def test_docs_admin_config_update_rbac(client, test_setup, db_session: Session):
    """Verify that only admin/owner can update docs configuration."""
    cfg = get_or_create_docs_config(db_session)

    # Outsider user (not admin) -> 403
    outsider_headers = {"Authorization": f"Bearer {test_setup['token_outsider']}"}
    res_outsider = client.put(
        "/api/v1/docs/config",
        headers=outsider_headers,
        json={"is_public": False},
    )
    assert res_outsider.status_code == 403

    # Admin user (owner in org_alpha) -> 200
    admin_headers = {"Authorization": f"Bearer {test_setup['token_dual']}"}
    new_start = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    new_end = (datetime.now(timezone.utc) + timedelta(days=6)).isoformat()

    res_admin = client.put(
        "/api/v1/docs/config",
        headers=admin_headers,
        json={
            "is_public": True,
            "scheduled_start": new_start,
            "scheduled_end": new_end,
        },
    )
    assert res_admin.status_code == 200
    updated_cfg = res_admin.json()["config"]
    assert updated_cfg["is_public"] is True
    assert updated_cfg["scheduled_start"] is not None


def test_docs_live_telemetry_metrics(client, db_session: Session):
    """Verify live telemetry metrics endpoint returns real-time stats."""
    resp = client.get("/api/v1/docs/live-stats")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_audits" in data
    assert "total_documents" in data
    assert "system_status" in data
    assert data["system_status"] == "operational"


def test_docs_markdown_export(client, db_session: Session):
    """Verify /docs/export/markdown generates clean downloadable whitepaper."""
    cfg = get_or_create_docs_config(db_session)
    cfg.is_public = True
    cfg.scheduled_start = datetime.now(timezone.utc) - timedelta(days=1)
    cfg.scheduled_end = datetime.now(timezone.utc) + timedelta(days=1)
    db_session.commit()

    resp = client.get("/api/v1/docs/export/markdown")
    assert resp.status_code == 200
    assert "text/markdown" in resp.headers["content-type"]
    assert "TradeLoom" in resp.text
    assert "YC-Style Pitch Deck" in resp.text
    assert "Team & Leadership" in resp.text
    assert "Real-Time Live System Telemetry" in resp.text
