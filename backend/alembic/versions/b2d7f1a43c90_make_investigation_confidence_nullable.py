"""Make finding_investigations.confidence_score nullable without destructive changes.

Revision ID: b2d7f1a43c90
Revises: 9c2e4a71b803
Create Date: 2026-12-14 02:05:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b2d7f1a43c90"
down_revision: Union[str, Sequence[str], None] = "9c2e4a71b803"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "finding_investigations" not in inspector.get_table_names():
        return
    with op.batch_alter_table("finding_investigations") as batch_op:
        batch_op.alter_column(
            "confidence_score",
            existing_type=sa.Float(),
            nullable=True,
            existing_nullable=True,
            server_default=None,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "finding_investigations" not in inspector.get_table_names():
        return
    with op.batch_alter_table("finding_investigations") as batch_op:
        batch_op.alter_column(
            "confidence_score",
            existing_type=sa.Float(),
            nullable=True,
            existing_nullable=True,
        )
