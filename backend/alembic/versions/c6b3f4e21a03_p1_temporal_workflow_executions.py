"""P1-A Temporal workflow observability table (`workflow_executions`).

Revision ID: c6b3f4e21a03
Revises: c5a2e7b10d02
Create Date: 2026-12-15 22:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c6b3f4e21a03"
down_revision: Union[str, Sequence[str], None] = "c5a2e7b10d02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workflow_executions" not in set(inspector.get_table_names()):
        op.create_table(
            "workflow_executions",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=False),
            sa.Column("workflow_id", sa.String(length=160), nullable=False),
            sa.Column("run_id", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("workflow_version", sa.String(length=20), nullable=False, server_default="2.0"),
            sa.Column("orchestrator", sa.String(length=30), nullable=False, server_default="temporal"),
            sa.Column("status", sa.String(length=40), nullable=False, server_default="running"),
            sa.Column("current_stage", sa.String(length=80), nullable=False, server_default="initialized"),
            sa.Column("stage_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_stages", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
            sa.Column("stage_timings", sa.JSON(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_workflow_executions_organization_id", "workflow_executions", ["organization_id"], unique=False)
        op.create_index("ix_workflow_executions_audit_id", "workflow_executions", ["audit_id"], unique=False)
        op.create_index("ix_workflow_executions_workflow_id", "workflow_executions", ["workflow_id"], unique=False)
        op.create_index("ix_workflow_executions_status", "workflow_executions", ["status"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workflow_executions" in set(inspector.get_table_names()):
        op.drop_table("workflow_executions")
