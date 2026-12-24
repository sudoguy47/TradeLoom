"""Performance indexes for list/filter/sort by created_at.

Revision ID: d7e8f9a0b1c2
Revises: c9f6a3b31d07
Create Date: 2026-12-24

Audit list filters by (organization_id, status) and sorts by created_at;
findings list filters by (audit_id, category/severity) newest-first.
created_at was unindexed on both tables.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "d7e8f9a0b1c2"
down_revision: Union[str, None] = "c9f6a3b31d07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEXES = [
    ("ix_audits_org_status_created", "audits", ["organization_id", "status", "created_at"]),
    ("ix_findings_audit_category_created", "findings", ["audit_id", "category", "created_at"]),
    ("ix_findings_audit_severity_created", "findings", ["audit_id", "severity", "created_at"]),
]


def _existing() -> tuple[set[str], set[str]]:
    import sqlalchemy as sa

    inspector = sa.inspect(op.get_bind())
    tables: set[str] = set()
    names: set[str] = set()
    for table in ("audits", "findings"):
        if inspector.has_table(table):
            tables.add(table)
            names.update(idx["name"] for idx in inspector.get_indexes(table))
    return tables, names


def upgrade() -> None:
    # Idempotent and partial-schema tolerant: on a fresh database an earlier
    # migration creates tables via Base.metadata.create_all(), which already
    # materializes these indexes from the models; some legacy databases may
    # legitimately lack a table entirely. Skip missing tables/indexes.
    tables, existing = _existing()
    for name, table, columns in INDEXES:
        if table in tables and name not in existing:
            op.create_index(name, table, columns)


def downgrade() -> None:
    tables, existing = _existing()
    for name, table, _columns in reversed(INDEXES):
        if table in tables and name in existing:
            op.drop_index(name, table_name=table)
