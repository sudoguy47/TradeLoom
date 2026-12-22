"""P0-C notification preferences, multi-channel logs, and webhook acknowledgement tracking.

Revision ID: c5a2e7b10d02
Revises: c4f1d8e9a201
Create Date: 2026-12-15 22:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c5a2e7b10d02"
down_revision: Union[str, Sequence[str], None] = "c4f1d8e9a201"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "notification_logs" in tables:
        cols = {c["name"] for c in inspector.get_columns("notification_logs")}
        with op.batch_alter_table("notification_logs") as batch_op:
            batch_op.alter_column("audit_id", existing_type=sa.String(), nullable=True)
            if "schema_version" not in cols:
                batch_op.add_column(sa.Column("schema_version", sa.String(length=16), nullable=False, server_default="1.0"))
            if "channel" not in cols:
                batch_op.add_column(sa.Column("channel", sa.String(length=30), nullable=False, server_default="n8n_webhook"))
            if "correlation_id" not in cols:
                batch_op.add_column(sa.Column("correlation_id", sa.String(length=100), nullable=False, server_default=""))
            if "recipient" not in cols:
                batch_op.add_column(sa.Column("recipient", sa.String(length=320), nullable=False, server_default=""))
            if "acknowledged_at" not in cols:
                batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))

    if "notification_preferences" not in tables:
        op.create_table(
            "notification_preferences",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("user_id", sa.String(), nullable=True),
            sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("webhook_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("event_subscriptions", sa.JSON(), nullable=True),
            sa.Column("severity_threshold", sa.String(length=20), nullable=False, server_default="low"),
            sa.Column("delivery_mode", sa.String(length=20), nullable=False, server_default="immediate"),
            sa.Column("recipient_emails", sa.JSON(), nullable=True),
            sa.Column("quiet_hours_start", sa.Integer(), nullable=True),
            sa.Column("quiet_hours_end", sa.Integer(), nullable=True),
            sa.Column("updated_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "user_id", name="uq_notif_pref_org_user"),
        )
        op.create_index("ix_notification_preferences_organization_id", "notification_preferences", ["organization_id"], unique=False)
        op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "notification_preferences" in tables:
        op.drop_table("notification_preferences")
    if "notification_logs" in tables:
        cols = {c["name"] for c in inspector.get_columns("notification_logs")}
        drop_cols = [c for c in ("acknowledged_at", "recipient", "correlation_id", "channel", "schema_version") if c in cols]
        if drop_cols:
            with op.batch_alter_table("notification_logs") as batch_op:
                for col in drop_cols:
                    batch_op.drop_column(col)
