"""Per-organization SMTP/Resend email-provider switch (Notifications panel).

The panel switch only selects the *method* per organization; credentials stay
in server env. These tests prove: env default when unset, admin-only switching,
invalid values rejected, resolver precedence, and that test-email resolves
through the organization's selected provider.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as app_db
from app.config import get_settings
from app.database import Base
from app.models import Organization, OrganizationMember, User
from app.security import create_access_token, hash_password
from app.services.notifications.email_provider import resolve_email_provider_name


@pytest.fixture(scope="module")
def db_session_factory():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    SessionCls = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionCls()
    pwd = hash_password("Demo@1234")
    org = Organization(id=str(uuid.uuid4()), name="Mail Org", slug="mail-org-switch")
    db.add(org)
    db.flush()
    users = {}
    for key, email, role in [
        ("owner", "owner@tradeloom.app", "owner"),
        ("admin", "admin@tradeloom.app", "admin"),
        ("auditor", "auditor@tradeloom.app", "auditor"),
        ("viewer", "viewer@tradeloom.app", "viewer"),
    ]:
        u = User(email=email, full_name=key, password_hash=pwd, is_active=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=u.id, role=role))
        users[key] = u.id  # plain id string: ORM instances detach after close
    org_id = org.id
    db.commit()
    db.close()

    orig_engine = app_db.engine
    app_db.engine = engine
    app_db.SessionLocal.configure(bind=engine)
    from app.database import get_db
    from app.main import app

    def _override():
        s = app_db.SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    yield SessionCls, org_id, users
    app.dependency_overrides.clear()
    app_db.engine = orig_engine
    app_db.SessionLocal.configure(bind=orig_engine)
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="module")
def client(db_session_factory):
    from app.main import app

    with TestClient(app) as c:
        yield c


def _hdr(db_session_factory, key):
    _, _, users = db_session_factory
    return {"Authorization": f"Bearer {create_access_token(users[key], token_version=0)}"}


def _org_env(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(s, "EMAIL_ENABLED", True)
    monkeypatch.setattr(s, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(s, "RESEND_API_KEY", "")


def test_status_defaults_to_env_provider(client, db_session_factory, monkeypatch):
    _org_env(monkeypatch)
    res = client.get("/api/v1/notifications/status", headers=_hdr(db_session_factory, "owner"))
    assert res.status_code == 200, res.text
    email = res.json()["email"]
    assert email["provider"] == "smtp"
    assert email["org_provider"] == ""
    assert email["env_provider"] == "smtp"
    assert email["available_providers"] == ["smtp", "resend"]
    assert email["smtp_configured"] is True
    assert email["resend_configured"] is False


def test_switch_permissions_and_validation(client, db_session_factory, monkeypatch):
    _org_env(monkeypatch)
    # viewer + auditor cannot switch (admin/owner only)
    for key in ("viewer", "auditor"):
        res = client.put("/api/v1/notifications/email-provider", headers=_hdr(db_session_factory, key), json={"provider": "resend"})
        assert res.status_code == 403, (key, res.text)
    # invalid method rejected by schema
    res = client.put("/api/v1/notifications/email-provider", headers=_hdr(db_session_factory, "owner"), json={"provider": "carrier-pigeon"})
    assert res.status_code == 422
    # owner switches to resend
    res = client.put("/api/v1/notifications/email-provider", headers=_hdr(db_session_factory, "owner"), json={"provider": "resend"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["org_provider"] == "resend" and body["provider"] == "resend"
    # status now resolves through the org selection
    status = client.get("/api/v1/notifications/status", headers=_hdr(db_session_factory, "auditor")).json()
    assert status["email"]["provider"] == "resend"
    assert status["email"]["org_provider"] == "resend"


def test_resolver_precedence_and_test_email_plumbing(client, db_session_factory, monkeypatch):
    _org_env(monkeypatch)
    SessionCls, org_id, _ = db_session_factory
    db = SessionCls()
    try:
        org = db.get(Organization, org_id)
        org.email_provider = "resend"
        db.commit()
        assert resolve_email_provider_name(db=db, organization_id=org_id) == "resend"
        assert resolve_email_provider_name(db=db, organization_id="missing-org") == "smtp"
        assert resolve_email_provider_name() == "smtp"
    finally:
        db.close()

    # SMTP is env-configured but the org selected Resend (no API key set):
    # test-email must resolve to resend and skip instead of sending via SMTP.
    res = client.post("/api/v1/notifications/test-email", headers=_hdr(db_session_factory, "owner"), json={})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is False and body["status"] == "skipped"
    assert "resend" in body["message"]

    # Clearing the selection falls back to the env default (smtp).
    res = client.put("/api/v1/notifications/email-provider", headers=_hdr(db_session_factory, "admin"), json={"provider": ""})
    assert res.status_code == 200 and res.json()["provider"] == "smtp"
    status = client.get("/api/v1/notifications/status", headers=_hdr(db_session_factory, "owner")).json()
    assert status["email"]["org_provider"] == "" and status["email"]["provider"] == "smtp"
