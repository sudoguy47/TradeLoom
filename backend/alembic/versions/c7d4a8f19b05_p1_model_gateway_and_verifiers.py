"""P1-B & P1-C Model Gateway (5-provider config, usage logs) & Independent Verifier executions.

Revision ID: c7d4a8f19b05
Revises: c6b3f4e21a03
Create Date: 2026-12-15 23:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c7d4a8f19b05"
down_revision: Union[str, Sequence[str], None] = "c6b3f4e21a03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "ai_configurations" in tables:
        cols = {c["name"] for c in inspector.get_columns("ai_configurations")}
        with op.batch_alter_table("ai_configurations") as batch_op:
            if "local_only_policy" not in cols:
                batch_op.add_column(
                    sa.Column("local_only_policy", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "allowed_providers" not in cols:
                batch_op.add_column(sa.Column("allowed_providers", sa.JSON(), nullable=True))
            if "task_routing" not in cols:
                batch_op.add_column(sa.Column("task_routing", sa.JSON(), nullable=True))

    if "ai_provider_configs" not in tables:
        op.create_table(
            "ai_provider_configs",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("provider", sa.String(length=30), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("model_name", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("api_key_enc", sa.Text(), nullable=False, server_default=""),
            sa.Column("key_hint", sa.String(length=16), nullable=False, server_default=""),
            sa.Column("base_url", sa.String(length=300), nullable=False, server_default=""),
            sa.Column("is_local", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("updated_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "provider", name="uq_org_ai_provider"),
        )
        op.create_index("ix_ai_provider_configs_organization_id", "ai_provider_configs", ["organization_id"], unique=False)
        op.create_index("ix_ai_provider_configs_provider", "ai_provider_configs", ["provider"], unique=False)

    if "llm_usage_logs" not in tables:
        op.create_table(
            "llm_usage_logs",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=True),
            sa.Column("correlation_id", sa.String(length=100), nullable=True),
            sa.Column("task_type", sa.String(length=60), nullable=True),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("model_name", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("validation_status", sa.String(length=30), nullable=False, server_default="valid"),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_llm_usage_logs_organization_id", "llm_usage_logs", ["organization_id"], unique=False)
        op.create_index("ix_llm_usage_logs_audit_id", "llm_usage_logs", ["audit_id"], unique=False)
        op.create_index("ix_llm_usage_logs_task_type", "llm_usage_logs", ["task_type"], unique=False)
        op.create_index("ix_llm_usage_logs_provider", "llm_usage_logs", ["provider"], unique=False)

    if "verifier_executions" not in tables:
        op.create_table(
            "verifier_executions",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=False),
            sa.Column("finding_id", sa.String(), nullable=False),
            sa.Column("investigation_id", sa.String(), nullable=True),
            sa.Column("verifier_role", sa.String(length=50), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=False, server_default="deterministic"),
            sa.Column("model_name", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("prompt_version", sa.String(length=30), nullable=False, server_default="v1"),
            sa.Column("status", sa.String(length=40), nullable=False),
            sa.Column("evidence_references", sa.JSON(), nullable=True),
            sa.Column("result_payload", sa.JSON(), nullable=True),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["finding_id"], ["findings.id"]),
            sa.ForeignKeyConstraint(["investigation_id"], ["finding_investigations.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_verifier_executions_organization_id", "verifier_executions", ["organization_id"], unique=False)
        op.create_index("ix_verifier_executions_audit_id", "verifier_executions", ["audit_id"], unique=False)
        op.create_index("ix_verifier_executions_finding_id", "verifier_executions", ["finding_id"], unique=False)
        op.create_index("ix_verifier_executions_verifier_role", "verifier_executions", ["verifier_role"], unique=False)
        op.create_index("ix_verifier_executions_status", "verifier_executions", ["status"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for tbl in ("verifier_executions", "llm_usage_logs", "ai_provider_configs"):
        if tbl in tables:
            op.drop_table(tbl)
    if "ai_configurations" in tables:
        cols = {c["name"] for c in inspector.get_columns("ai_configurations")}
        drop_cols = [c for c in ("task_routing", "allowed_providers", "local_only_policy") if c in cols]
        if drop_cols:
            with op.batch_alter_table("ai_configurations") as batch_op:
                for c in drop_cols:
                    batch_op.drop_column(c)
