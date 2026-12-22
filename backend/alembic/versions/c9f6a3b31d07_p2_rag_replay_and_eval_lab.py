"""P2 Regulatory RAG chunks, Audit Replay runs, Eval Lab & Reviewer Feedback tables.

Revision ID: c9f6a3b31d07
Revises: c8e5b9a20c06
Create Date: 2026-12-15 23:55:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c9f6a3b31d07"
down_revision: Union[str, Sequence[str], None] = "c8e5b9a20c06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "regulatory_chunks" not in tables:
        op.create_table(
            "regulatory_chunks",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=True),
            sa.Column("source_id", sa.String(length=120), nullable=False),
            sa.Column("source_title", sa.String(length=300), nullable=False),
            sa.Column("source_type", sa.String(length=40), nullable=False, server_default="licensed_reference"),
            sa.Column("regulation", sa.String(length=80), nullable=False),
            sa.Column("article_or_paragraph", sa.String(length=120), nullable=False),
            sa.Column("edition_version", sa.String(length=60), nullable=False, server_default="2007"),
            sa.Column("publication_date", sa.String(length=40), nullable=True, server_default=""),
            sa.Column("effective_date", sa.String(length=40), nullable=True, server_default=""),
            sa.Column("jurisdiction", sa.String(length=80), nullable=False, server_default="ICC Global"),
            sa.Column("page_reference", sa.String(length=40), nullable=True, server_default=""),
            sa.Column("source_reference", sa.String(length=300), nullable=True, server_default=""),
            sa.Column("category", sa.String(length=80), nullable=False, server_default="general"),
            sa.Column("title", sa.String(length=300), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("contextual_header", sa.Text(), nullable=False, server_default=""),
            sa.Column("content_hash", sa.String(length=80), nullable=False),
            sa.Column("embedding_json", sa.JSON(), nullable=True),
            sa.Column("ingestion_timestamp", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("organization_id", "source_id", "content_hash", name="uq_reg_chunk_org_src_hash"),
        )
        op.create_index("ix_regulatory_chunks_org", "regulatory_chunks", ["organization_id"])
        op.create_index("ix_regulatory_chunks_reg_ver", "regulatory_chunks", ["regulation", "edition_version"])

    if "audit_replay_runs" not in tables:
        op.create_table(
            "audit_replay_runs",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=False),
            sa.Column("replay_mode", sa.String(length=40), nullable=False, server_default="original_config"),
            sa.Column("ruleset_version", sa.String(length=60), nullable=False, server_default="1.0.0"),
            sa.Column("regulatory_edition", sa.String(length=60), nullable=False, server_default="UCP600-2007/ISBP821-2023"),
            sa.Column("model_provider", sa.String(length=40), nullable=False, server_default="deterministic"),
            sa.Column("model_name", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("prompt_version", sa.String(length=40), nullable=False, server_default="v1"),
            sa.Column("document_version_snapshot", sa.JSON(), nullable=True),
            sa.Column("historical_summary", sa.JSON(), nullable=True),
            sa.Column("replay_summary", sa.JSON(), nullable=True),
            sa.Column("diff_summary", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="completed"),
            sa.Column("triggered_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.ForeignKeyConstraint(["triggered_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_audit_replay_runs_audit", "audit_replay_runs", ["audit_id"])

    if "eval_datasets" not in tables:
        op.create_table(
            "eval_datasets",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("description", sa.Text(), nullable=True, server_default=""),
            sa.Column("dataset_type", sa.String(length=40), nullable=False, server_default="synthetic"),
            sa.Column("task_type", sa.String(length=40), nullable=False, server_default="investigation"),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "eval_cases" not in tables:
        op.create_table(
            "eval_cases",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("dataset_id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("case_key", sa.String(length=120), nullable=False),
            sa.Column("task_type", sa.String(length=40), nullable=False, server_default="investigation"),
            sa.Column("input_payload", sa.JSON(), nullable=True),
            sa.Column("expected_output", sa.JSON(), nullable=True),
            sa.Column("is_adversarial", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("anonymized", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["dataset_id"], ["eval_datasets.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "eval_runs" not in tables:
        op.create_table(
            "eval_runs",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("dataset_id", sa.String(), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=False, server_default="deterministic-eval"),
            sa.Column("model_name", sa.String(length=120), nullable=False, server_default="baseline-v1"),
            sa.Column("prompt_version", sa.String(length=40), nullable=False, server_default="v1"),
            sa.Column("task_type", sa.String(length=40), nullable=False, server_default="investigation"),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="completed"),
            sa.Column("metrics_json", sa.JSON(), nullable=True),
            sa.Column("case_results_json", sa.JSON(), nullable=True),
            sa.Column("avg_latency_ms", sa.Float(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["dataset_id"], ["eval_datasets.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "reviewer_feedback" not in tables:
        op.create_table(
            "reviewer_feedback",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("audit_id", sa.String(), nullable=True),
            sa.Column("finding_id", sa.String(), nullable=True),
            sa.Column("investigation_id", sa.String(), nullable=True),
            sa.Column("correction_id", sa.String(), nullable=True),
            sa.Column("feedback_type", sa.String(length=50), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True, server_default=""),
            sa.Column("validation_status", sa.String(length=30), nullable=False, server_default="pending_validation"),
            sa.Column("submitted_by", sa.String(), nullable=False),
            sa.Column("validated_by", sa.String(), nullable=True),
            sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["audit_id"], ["audits.id"]),
            sa.ForeignKeyConstraint(["correction_id"], ["correction_drafts.id"]),
            sa.ForeignKeyConstraint(["finding_id"], ["findings.id"]),
            sa.ForeignKeyConstraint(["investigation_id"], ["finding_investigations.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.ForeignKeyConstraint(["submitted_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["validated_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )

    if "sft_curated_datasets" not in tables:
        op.create_table(
            "sft_curated_datasets",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("organization_id", sa.String(), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("total_samples", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("train_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("val_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("test_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duplicates_removed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("pii_redacted_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("manifest_json", sa.JSON(), nullable=True),
            sa.Column("created_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    op.drop_table("sft_curated_datasets")
    op.drop_table("reviewer_feedback")
    op.drop_table("eval_runs")
    op.drop_table("eval_cases")
    op.drop_table("eval_datasets")
    op.drop_table("audit_replay_runs")
    op.drop_table("regulatory_chunks")
