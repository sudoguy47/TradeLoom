"""Startup self-heal for pre-hardening databases (production login 500 fix).

A pre-existing DB (e.g. Render Postgres whose start command skips
`alembic upgrade head`) lacks users.token_version/MFA columns and
organizations.email_provider. create_all() only creates missing *tables*;
without _ensure_legacy_columns() adding these columns, every login query
SELECTs nonexistent columns and 500s.
"""
from sqlalchemy import create_engine, inspect, text

import app.database as app_db


def _legacy_engine(tmp_path):
    path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        # Pre-hardening schema: users/organizations WITHOUT the new columns.
        conn.execute(text(
            "CREATE TABLE users (id VARCHAR PRIMARY KEY, email VARCHAR(255) UNIQUE NOT NULL,"
            " full_name VARCHAR(200) NOT NULL, password_hash VARCHAR(255) NOT NULL,"
            " is_active BOOLEAN DEFAULT 1, created_at DATETIME)"
        ))
        conn.execute(text(
            "CREATE TABLE organizations (id VARCHAR PRIMARY KEY, name VARCHAR(200) NOT NULL,"
            " slug VARCHAR(120) UNIQUE NOT NULL, retention_days INTEGER DEFAULT 365, created_at DATETIME)"
        ))
        conn.execute(text("INSERT INTO users (id, email, full_name, password_hash) VALUES ('u1','a@b.c','A','x')"))
        conn.execute(text("INSERT INTO organizations (id, name, slug) VALUES ('o1','Org','org')"))
    return engine


def test_ensure_legacy_columns_adds_security_columns(tmp_path, monkeypatch):
    engine = _legacy_engine(tmp_path)
    monkeypatch.setattr(app_db, "engine", engine)

    app_db._ensure_legacy_columns()
    app_db._ensure_legacy_columns()  # idempotent

    cols = {c["name"] for c in inspect(engine).get_columns("users")}
    assert {"token_version", "email_verified_at", "mfa_secret_enc", "mfa_enabled", "mfa_recovery_hashes"} <= cols
    org_cols = {c["name"] for c in inspect(engine).get_columns("organizations")}
    assert "email_provider" in org_cols

    with engine.begin() as conn:
        row = conn.execute(text("SELECT token_version, mfa_enabled, mfa_secret_enc FROM users WHERE id='u1'")).fetchone()
        assert row[0] == 0 and row[1] in (0, False) and row[2] == ""
        org = conn.execute(text("SELECT email_provider FROM organizations WHERE id='o1'")).fetchone()
        assert org[0] == ""
    engine.dispose()
