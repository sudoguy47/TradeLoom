"""add_extracted_field_provenance

Revision ID: 9c2e4a71b803
Revises: 874d1b64ae40
Create Date: 2026-12-14 01:35:00.000000

Non-destructive migration adding nullable extraction provenance columns to
`extracted_fields` while preserving all existing records.
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "9c2e4a71b803"
down_revision: Union[str, Sequence[str], None] = "874d1b64ae40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_COLUMNS = [
    ("bounding_box", sa.JSON()),
    ("extraction_method", sa.String(length=60)),
    ("is_valid", sa.Boolean()),
    ("validation_status", sa.String(length=30)),
    ("disagreement_notes", sa.Text()),
    ("created_at", sa.DateTime(timezone=True)),
]


def upgrade() -> None:
    """Add nullable provenance columns to extracted_fields if missing."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "extracted_fields" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("extracted_fields")}
    missing = [(name, col_type) for name, col_type in _NEW_COLUMNS if name not in existing]
    if not missing:
        return
    with op.batch_alter_table("extracted_fields") as batch_op:
        for name, col_type in missing:
            batch_op.add_column(sa.Column(name, col_type, nullable=True))


def downgrade() -> None:
    """Drop added provenance columns from extracted_fields."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "extracted_fields" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("extracted_fields")}
    present = [name for name, _ in _NEW_COLUMNS if name in existing]
    if not present:
        return
    with op.batch_alter_table("extracted_fields") as batch_op:
        for name in present:
            batch_op.drop_column(name)
