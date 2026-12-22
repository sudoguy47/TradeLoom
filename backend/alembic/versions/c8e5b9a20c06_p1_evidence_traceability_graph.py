"""P1-D Evidence Traceability Graph relational edge table.

Revision ID: c8e5b9a20c06
Revises: c7d4a8f19b05
Create Date: 2026-12-15 23:45:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c8e5b9a20c06"
down_revision: Union[str, Sequence[str], None] = "c7d4a8f19b05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "evidence_graph_edges" not in tables:
        op.create_table(
            "evidence_graph_edges",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=False),
            sa.Column("edge_type", sa.String(length=60), nullable=False),
            sa.Column("source_node_id", sa.String(length=160), nullable=False),
            sa.Column("source_type", sa.String(length=50), nullable=False),
            sa.Column("target_node_id", sa.String(length=160), nullable=False),
            sa.Column("target_type", sa.String(length=50), nullable=False),
            sa.Column("evidence_status", sa.String(length=30), nullable=False, server_default="verified"),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_evidence_graph_edges_org_id", "evidence_graph_edges", ["organization_id"])
        op.create_index("ix_evidence_graph_edges_audit_id", "evidence_graph_edges", ["audit_id"])
        op.create_index("ix_evidence_graph_edges_edge_type", "evidence_graph_edges", ["edge_type"])
        op.create_index("ix_evidence_graph_edges_source", "evidence_graph_edges", ["source_node_id"])
        op.create_index("ix_evidence_graph_edges_target", "evidence_graph_edges", ["target_node_id"])


def downgrade() -> None:
    op.drop_table("evidence_graph_edges")
