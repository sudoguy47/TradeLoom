"""Database engine & session management (SQLite locally, PostgreSQL-ready with connection pooling)."""
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import QueuePool

from .config import get_settings

settings = get_settings()

connect_args = {}
engine_kwargs = {"pool_pre_ping": True}

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
    # For in-memory or single file SQLite
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        **engine_kwargs
    )
else:
    # Production PostgreSQL connection pooling
    engine_kwargs.update({
        "poolclass": QueuePool,
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 3600,
        "pool_timeout": 30,
    })
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        **engine_kwargs
    )

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_legacy_columns():
    """Idempotently add non-breaking P0/provenance columns on pre-existing DBs without Alembic."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    is_sqlite = engine.dialect.name == "sqlite"
    json_type = "JSON" if not is_sqlite else "TEXT"
    bool_type = "BOOLEAN"
    dt_type = "TIMESTAMP WITH TIME ZONE" if not is_sqlite else "DATETIME"

    per_table_additions = {
        "extracted_fields": [
            ("bounding_box", json_type),
            ("extraction_method", "VARCHAR(60)"),
            ("is_valid", bool_type),
            ("validation_status", "VARCHAR(30)"),
            ("disagreement_notes", "TEXT"),
            ("created_at", dt_type),
        ],
        "finding_comments": [
            ("comment_type", "VARCHAR(40) NOT NULL DEFAULT 'general'"),
        ],
        "correction_drafts": [
            ("document_type", "VARCHAR(60) NOT NULL DEFAULT ''"),
            ("target_field", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ],
        "notification_logs": [
            ("schema_version", "VARCHAR(16) NOT NULL DEFAULT '1.0'"),
            ("channel", "VARCHAR(30) NOT NULL DEFAULT 'n8n_webhook'"),
            ("correlation_id", "VARCHAR(100) NOT NULL DEFAULT ''"),
            ("recipient", "VARCHAR(320) NOT NULL DEFAULT ''"),
            ("acknowledged_at", dt_type),
        ],
        "ai_configurations": [
            ("local_only_policy", f"{bool_type} NOT NULL DEFAULT 0" if is_sqlite else f"{bool_type} NOT NULL DEFAULT FALSE"),
            ("allowed_providers", json_type),
            ("task_routing", json_type),
        ],
        # Security-hardening columns (alembic e8f9a0b1c2d3 / b7c8d9e0f1a2).
        # create_all() above creates missing *tables* but never adds columns to
        # existing ones — without these, every login 500s on a pre-hardening DB
        # (e.g. Render services whose start command skips `alembic upgrade head`).
        "users": [
            ("token_version", "INTEGER NOT NULL DEFAULT 0"),
            ("email_verified_at", dt_type),
            ("mfa_secret_enc", "TEXT NOT NULL DEFAULT ''"),
            ("mfa_enabled", f"{bool_type} NOT NULL DEFAULT 0" if is_sqlite else f"{bool_type} NOT NULL DEFAULT FALSE"),
            ("mfa_recovery_hashes", json_type),
        ],
        "organizations": [
            ("email_provider", "VARCHAR(20) NOT NULL DEFAULT ''"),
        ],
    }

    statements = []
    for table_name, additions in per_table_additions.items():
        if table_name not in table_names:
            continue
        existing = {col["name"] for col in inspector.get_columns(table_name)}
        for col, col_type in additions:
            if col not in existing:
                statements.append(f"ALTER TABLE {table_name} ADD COLUMN {col} {col_type}")

    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def init_db():
    from . import models  # noqa: F401  (register models)
    Base.metadata.create_all(bind=engine)
    _ensure_legacy_columns()
