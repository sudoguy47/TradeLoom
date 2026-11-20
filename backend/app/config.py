"""Application configuration via environment variables / .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Core
    APP_NAME: str = "TradeLoom UCP-600"
    ENVIRONMENT: str = "development"
    # SQLite works out of the box locally; set e.g.
    # DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/tradeloom for PostgreSQL
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'tradeloom.db'}"
    STORAGE_DIR: str = str(BASE_DIR / "storage")
    REPORTS_DIR: str = str(BASE_DIR / "storage" / "reports")
    SECRET_KEY: str = "dev-secret-change-me-in-production-0123456789abcdef"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Upload limits
    MAX_UPLOAD_MB: int = 25
    MAX_PAGES: int = 30

    # LLM provider configuration. Leave blank to use the built-in
    # deterministic offline extractor (always available, used for testing/demo).
    LLM_PROVIDER: str = ""            # "openai" | "gemini" | "anthropic" | "deepseek" | "llama" | "" (offline)
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-3-5-sonnet-20241022"
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_MODEL: str = "deepseek-chat"
    LLAMA_BASE_URL: str = "http://localhost:11434/v1"
    LLAMA_MODEL: str = "llama3.1"

    # Ruleset metadata shown in UI / reports
    RULESET_NAME: str = "UCP 600 (2007) + ISBP 821 (2013) — MVP subset"
    RULESET_VERSION: str = "1.0.0"

    # Temporal Workflow Orchestration
    TEMPORAL_ENABLED: bool = False
    TEMPORAL_HOST: str = "localhost:7233"
    TEMPORAL_NAMESPACE: str = "default"
    TEMPORAL_TASK_QUEUE: str = "tradeloom-audit-queue"

    # n8n Business Notification Automation
    N8N_WEBHOOK_URL: str = ""
    N8N_WEBHOOK_SECRET: str = "tradeloom-n8n-webhook-secret-change-me"
    N8N_WEBHOOK_TIMEOUT: float = 4.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
