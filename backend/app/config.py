"""Application configuration via environment variables / .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DEFAULT_SECRET_KEY = "dev-secret-change-me-in-production-0123456789abcdef"  # nosec B105
DEFAULT_N8N_WEBHOOK_SECRET = "tradeloom-n8n-webhook-secret-change-me"  # nosec B105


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
    SECRET_KEY: str = DEFAULT_SECRET_KEY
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
    LLAMA_API_KEY: str = ""

    # Ruleset metadata shown in UI / reports
    RULESET_NAME: str = "UCP 600 (2007) + ISBP 821 (2013) — MVP subset"
    RULESET_VERSION: str = "1.0.0"

    # Temporal Workflow Orchestration
    TEMPORAL_ENABLED: bool = False
    TEMPORAL_HOST: str = "localhost:7233"
    TEMPORAL_NAMESPACE: str = "default"
    TEMPORAL_TASK_QUEUE: str = "tradeloom-audit-queue"

    # n8n Business Notification Automation
    APP_PUBLIC_URL: str = "http://localhost:3000"
    N8N_WEBHOOK_URL: str = ""
    N8N_WEBHOOK_SECRET: str = DEFAULT_N8N_WEBHOOK_SECRET
    N8N_WEBHOOK_TIMEOUT: float = 4.0
    N8N_MAX_RETRIES: int = 3
    N8N_RETRY_BACKOFF_SECONDS: float = 0.2

    # Email Delivery Abstraction (SMTP active; SES/Resend/SendGrid interfaces ready)
    EMAIL_ENABLED: bool = False
    EMAIL_PROVIDER: str = "smtp"  # "smtp" | "ses" | "resend" | "sendgrid"
    EMAIL_FROM: str = "noreply@tradeloom.app"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT: float = 10.0
    # Resend HTTP API provider (EMAIL_PROVIDER=resend): one API key, no SMTP auth.
    RESEND_API_KEY: str = ""
    RESEND_FROM: str = "onboarding@resend.dev"

    # Only trust X-Forwarded-For when a known reverse proxy strips client values.
    TRUST_PROXY_HEADERS: bool = False

    # MCP Transport Security
    MCP_ENABLE_DNS_REBINDING_PROTECTION: bool = False
    MCP_ALLOWED_HOSTS: str = "localhost,127.0.0.1,testserver"
    MCP_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    # Remote MCP: public base URL (for WWW-Authenticate/metadata), HTTP-edge auth,
    # request-body cap, and decoded upload cap for the upload_document tool.
    MCP_PUBLIC_URL: str = ""
    MCP_REQUIRE_HTTP_AUTH: bool = True
    # Dashboard JWTs imply read+write and must NOT be the remote MCP credential:
    # over HTTP only dedicated MCP PATs are accepted unless this is explicitly
    # enabled (local development only). JWTs remain valid for REST + local/stdio.
    MCP_ALLOW_DASHBOARD_JWT_OVER_HTTP: bool = False
    MCP_MAX_REQUEST_BODY_MB: int = 16
    MCP_UPLOAD_MAX_MB: int = 10
    # Operator attestation that STORAGE_DIR/REPORTS_DIR sit on durable storage
    # (e.g. a Render Persistent Disk mounted at /app/storage). Production on
    # Render refuses to boot without it — the default FS is ephemeral.
    STORAGE_IS_PERSISTENT: bool = False
    # MCP rate-limit backend: "memory" (per-process, default) or "db"
    # (shared via mcp_tool_audit_logs; for multi-instance deployments).
    RATE_LIMIT_BACKEND: str = "memory"

    @property
    def is_production(self) -> bool:
        return (self.ENVIRONMENT or "").strip().lower() in {"production", "prod", "staging"}

    def validate_production_security(self) -> None:
        """Enforce non-default cryptographic secrets in staging/production environments."""
        if not self.is_production:
            return
        if not self.SECRET_KEY or self.SECRET_KEY == DEFAULT_SECRET_KEY or len(self.SECRET_KEY.strip()) < 32:
            raise RuntimeError(
                "Insecure SECRET_KEY for production/staging environment. "
                "Set a unique SECRET_KEY with at least 32 characters."
            )
        if self.N8N_WEBHOOK_URL.strip() and (
            not self.N8N_WEBHOOK_SECRET or self.N8N_WEBHOOK_SECRET == DEFAULT_N8N_WEBHOOK_SECRET
        ):
            raise RuntimeError(
                "Insecure N8N_WEBHOOK_SECRET for production/staging environment with N8N_WEBHOOK_URL enabled."
            )
        # Render's filesystem is ephemeral unless a Persistent Disk is mounted:
        # uploaded documents and generated reports would be silently lost on
        # the next deploy/restart. Require an explicit operator attestation.
        import os

        if os.environ.get("RENDER", "").lower() == "true" and not self.STORAGE_IS_PERSISTENT:
            raise RuntimeError(
                "Refusing to start on Render with ephemeral storage: uploaded documents/reports "
                "would be lost on redeploy. Attach a Persistent Disk (mount path /app/storage), "
                "set STORAGE_DIR/REPORTS_DIR under it, and set STORAGE_IS_PERSISTENT=true. "
                "See docs/MCP_INTEGRATION.md §15."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
