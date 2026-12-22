"""P0-B MCP action tools, approvals, operations, audit logs, and external server registry.

Revision ID: c4f1d8e9a201
Revises: c3e8b9d12f04
Create Date: 2026-12-15 21:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c4f1d8e9a201"
down_revision: Union[str, Sequence[str], None] = "c3e8b9d12f04"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "approval_records" not in tables:
        op.create_table(
            "approval_records",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=False),
            sa.Column("finding_id", sa.String(), nullable=True),
            sa.Column("correction_id", sa.String(), nullable=True),
            sa.Column("approval_type", sa.String(length=60), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
            sa.Column("revision_signature", sa.String(length=128), nullable=False, server_default=""),
            sa.Column("requested_by", sa.String(), nullable=False),
            sa.Column("decided_by", sa.String(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("decision_notes", sa.Text(), nullable=True),
            sa.Column("metadata", sa.JSON(), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["correction_id"], ["correction_drafts.id"]),
            sa.ForeignKeyConstraint(["decided_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["finding_id"], ["findings.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_approval_records_organization_id", "approval_records", ["organization_id"], unique=False)
        op.create_index("ix_approval_records_audit_id", "approval_records", ["audit_id"], unique=False)
        op.create_index("ix_approval_records_finding_id", "approval_records", ["finding_id"], unique=False)
        op.create_index("ix_approval_records_correction_id", "approval_records", ["correction_id"], unique=False)
        op.create_index("ix_approval_records_approval_type", "approval_records", ["approval_type"], unique=False)
        op.create_index("ix_approval_records_status", "approval_records", ["status"], unique=False)

    if "mcp_operations" not in tables:
        op.create_table(
            "mcp_operations",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=True),
            sa.Column("actor_id", sa.String(), nullable=False),
            sa.Column("tool_name", sa.String(length=80), nullable=False),
            sa.Column("action_name", sa.String(length=80), nullable=False),
            sa.Column("idempotency_key", sa.String(length=160), nullable=True),
            sa.Column("correlation_id", sa.String(length=100), nullable=False, server_default=""),
            sa.Column("workflow_id", sa.String(length=160), nullable=True),
            sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
            sa.Column("request_payload", sa.JSON(), nullable=True),
            sa.Column("result_payload", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "tool_name", "idempotency_key", name="uq_mcp_op_idempotency"),
        )
        op.create_index("ix_mcp_operations_organization_id", "mcp_operations", ["organization_id"], unique=False)
        op.create_index("ix_mcp_operations_audit_id", "mcp_operations", ["audit_id"], unique=False)
        op.create_index("ix_mcp_operations_tool_name", "mcp_operations", ["tool_name"], unique=False)
        op.create_index("ix_mcp_operations_idempotency_key", "mcp_operations", ["idempotency_key"], unique=False)
        op.create_index("ix_mcp_operations_correlation_id", "mcp_operations", ["correlation_id"], unique=False)
        op.create_index("ix_mcp_operations_workflow_id", "mcp_operations", ["workflow_id"], unique=False)
        op.create_index("ix_mcp_operations_status", "mcp_operations", ["status"], unique=False)

    if "mcp_tool_audit_logs" not in tables:
        op.create_table(
            "mcp_tool_audit_logs",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("correlation_id", sa.String(length=100), nullable=True),
            sa.Column("organization_id", sa.String(length=100), nullable=True),
            sa.Column("user_id", sa.String(length=100), nullable=True),
            sa.Column("tool_name", sa.String(length=80), nullable=False),
            sa.Column("target_id", sa.String(length=120), nullable=True),
            sa.Column("action_category", sa.String(length=30), nullable=True),
            sa.Column("decision", sa.String(length=30), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=True),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_mcp_tool_audit_logs_correlation_id", "mcp_tool_audit_logs", ["correlation_id"], unique=False)
        op.create_index("ix_mcp_tool_audit_logs_organization_id", "mcp_tool_audit_logs", ["organization_id"], unique=False)
        op.create_index("ix_mcp_tool_audit_logs_user_id", "mcp_tool_audit_logs", ["user_id"], unique=False)
        op.create_index("ix_mcp_tool_audit_logs_tool_name", "mcp_tool_audit_logs", ["tool_name"], unique=False)

    if "external_mcp_servers" not in tables:
        op.create_table(
            "external_mcp_servers",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("transport", sa.String(length=30), nullable=False, server_default="streamable_http"),
            sa.Column("endpoint_url", sa.String(length=500), nullable=False, server_default=""),
            sa.Column("allowed_tools", sa.JSON(), nullable=True),
            sa.Column("allowed_resources", sa.JSON(), nullable=True),
            sa.Column("auth_type", sa.String(length=30), nullable=True),
            sa.Column("auth_header_name", sa.String(length=80), nullable=True),
            sa.Column("credentials_enc", sa.Text(), nullable=True),
            sa.Column("credentials_hint", sa.String(length=16), nullable=True),
            sa.Column("timeout_seconds", sa.Float(), nullable=True),
            sa.Column("allow_data_forwarding", sa.Boolean(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=True),
            sa.Column("last_status", sa.String(length=40), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", sa.String(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "name", name="uq_org_ext_mcp_name"),
        )
        op.create_index("ix_external_mcp_servers_organization_id", "external_mcp_servers", ["organization_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for tbl in ("external_mcp_servers", "mcp_tool_audit_logs", "mcp_operations", "approval_records"):
        if tbl in tables:
            op.drop_table(tbl)
