"""Organization email provider selection (SMTP/Resend switch)

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-12-25

Inspector-guarded like a1b2c3d4e5f6: fresh databases get the column from the
baseline create_all with current models; existing databases get it added here.
"" = server env default (EMAIL_PROVIDER); otherwise "smtp" | "resend".
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {c["name"] for c in inspector.get_columns("organizations")}
    if "email_provider" not in columns:
        op.add_column(
            "organizations",
            sa.Column("email_provider", sa.String(length=20), nullable=False, server_default=""),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {c["name"] for c in inspector.get_columns("organizations")}
    if "email_provider" in columns:
        op.drop_column("organizations", "email_provider")
