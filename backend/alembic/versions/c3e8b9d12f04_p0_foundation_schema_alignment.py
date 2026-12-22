"""P0-A foundation schema alignment: comment_type, correction target fields, password_reset_tokens.

Revision ID: c3e8b9d12f04
Revises: b2d7f1a43c90
Create Date: 2026-12-15 21:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c3e8b9d12f04"
down_revision: Union[str, Sequence[str], None] = "b2d7f1a43c90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "finding_comments" in tables:
        cols = {c["name"] for c in inspector.get_columns("finding_comments")}
        if "comment_type" not in cols:
            with op.batch_alter_table("finding_comments") as batch_op:
                batch_op.add_column(
                    sa.Column("comment_type", sa.String(length=40), nullable=False, server_default="general")
                )

    if "correction_drafts" in tables:
        cols = {c["name"] for c in inspector.get_columns("correction_drafts")}
        missing = []
        if "document_type" not in cols:
            missing.append(sa.Column("document_type", sa.String(length=60), nullable=False, server_default=""))
        if "target_field" not in cols:
            missing.append(sa.Column("target_field", sa.String(length=120), nullable=False, server_default=""))
        if missing:
            with op.batch_alter_table("correction_drafts") as batch_op:
                for col in missing:
                    batch_op.add_column(col)

    if "password_reset_tokens" not in tables:
        op.create_table(
            "password_reset_tokens",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("user_id", sa.String(), nullable=False),
            sa.Column("token_hash", sa.String(length=128), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"], unique=False)
        op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "password_reset_tokens" in tables:
        op.drop_index("ix_password_reset_tokens_token_hash", table_name="password_reset_tokens")
        op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
        op.drop_table("password_reset_tokens")

    if "correction_drafts" in tables:
        cols = {c["name"] for c in inspector.get_columns("correction_drafts")}
        to_drop = [name for name in ("target_field", "document_type") if name in cols]
        if to_drop:
            with op.batch_alter_table("correction_drafts") as batch_op:
                for name in to_drop:
                    batch_op.drop_column(name)

    if "finding_comments" in tables:
        cols = {c["name"] for c in inspector.get_columns("finding_comments")}
        if "comment_type" in cols:
            with op.batch_alter_table("finding_comments") as batch_op:
                batch_op.drop_column("comment_type")
