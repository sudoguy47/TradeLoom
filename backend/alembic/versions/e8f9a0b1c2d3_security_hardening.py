"""Security hardening: token versioning, MFA, auth tokens, login attempts, security events.

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2
Create Date: 2026-12-25

Adds users.token_version / email_verified_at / MFA columns and three new
tables (auth_tokens for refresh rotation + email verification,
login_attempts for DB-backed throttling, security_events audit trail).
Guarded by inspector checks so fresh databases (where an earlier migration
creates tables via Base.metadata.create_all with the current models) and
partial legacy schemas both upgrade cleanly.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e8f9a0b1c2d3"
down_revision: Union[str, None] = "d7e8f9a0b1c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER_COLUMNS = [
    ("token_version", sa.Integer(), {"server_default": "0", "nullable": False}),
    ("email_verified_at", sa.DateTime(timezone=True), {"nullable": True}),
    ("mfa_secret_enc", sa.Text(), {"server_default": "", "nullable": True}),
    ("mfa_enabled", sa.Boolean(), {"server_default": "0", "nullable": False}),
    ("mfa_recovery_hashes", sa.JSON(), {"server_default": "[]", "nullable": True}),
]


def _table_columns(inspector, table: str) -> set[str]:
    if not inspector.has_table(table):
        return set()
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "users" in tables:
        existing = _table_columns(inspector, "users")
        for name, col_type, kwargs in USER_COLUMNS:
            if name not in existing:
                op.add_column("users", sa.Column(name, col_type, **kwargs))

    if "auth_tokens" not in tables:
        op.create_table(
            "auth_tokens",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("token_type", sa.String(20), nullable=False),
            sa.Column("token_hash", sa.String(128), nullable=False),
            sa.Column("family_id", sa.String(64), default=""),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
        op.create_index("ix_auth_tokens_token_type", "auth_tokens", ["token_type"])
        op.create_index("ix_auth_tokens_token_hash", "auth_tokens", ["token_hash"], unique=True)
        op.create_index("ix_auth_tokens_family_id", "auth_tokens", ["family_id"])

    if "login_attempts" not in tables:
        op.create_table(
            "login_attempts",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("ip_address", sa.String(64), default=""),
            sa.Column("success", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_login_attempts_email", "login_attempts", ["email"])
        op.create_index("ix_login_attempts_ip_address", "login_attempts", ["ip_address"])
        op.create_index("ix_login_attempts_created_at", "login_attempts", ["created_at"])

    if "security_events" not in tables:
        op.create_table(
            "security_events",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("organization_id", sa.String(), sa.ForeignKey("organizations.id"), nullable=True),
            sa.Column("event_type", sa.String(60), nullable=False),
            sa.Column("outcome", sa.String(20), nullable=False),
            sa.Column("ip_address", sa.String(64), default=""),
            sa.Column("user_agent", sa.String(300), default=""),
            sa.Column("metadata", sa.JSON()),
            sa.Column("created_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_security_events_user_id", "security_events", ["user_id"])
        op.create_index("ix_security_events_organization_id", "security_events", ["organization_id"])
        op.create_index("ix_security_events_event_type", "security_events", ["event_type"])
        op.create_index("ix_security_events_created_at", "security_events", ["created_at"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table in ("security_events", "login_attempts", "auth_tokens"):
        if table in tables:
            op.drop_table(table)
    if "users" in tables:
        existing = _table_columns(inspector, "users")
        with op.batch_alter_table("users") as batch_op:
            for name, _type, _kwargs in USER_COLUMNS:
                if name in existing:
                    batch_op.drop_column(name)
