"""SQLAlchemy models for TradeLoom. UUID primary keys, tenant isolation via organization_id."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import synonym

from .database import Base


def uuid_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String(200), nullable=False)
    slug = Column(String(120), unique=True, nullable=False, index=True)
    retention_days = Column(Integer, default=365)
    # Per-org email delivery method selected in the Notifications panel:
    # "" = server env default (EMAIL_PROVIDER), otherwise "smtp" | "resend".
    # Server credentials themselves stay in deployment env, never in the DB/UI.
    email_provider = Column(String(20), default="", server_default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uuid_str)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    # Bumped to invalidate every outstanding access/refresh JWT at once
    # (password change/reset, reuse detection, global logout).
    token_version = Column(Integer, default=0, server_default="0", nullable=False)
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    # MFA (TOTP): Fernet-encrypted pending/active secret + hashed recovery codes.
    mfa_secret_enc = Column(Text, default="")
    mfa_enabled = Column(Boolean, default=False, server_default="0", nullable=False)
    mfa_recovery_hashes = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AiConfiguration(Base):
    """Organization-level AI provider configuration. Keys are Fernet-encrypted at rest."""
    __tablename__ = "ai_configurations"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), unique=True, nullable=False, index=True)
    enabled = Column(Boolean, default=False)
    provider = Column(String(20), default="")  # "openai" | "gemini" | "anthropic" | "deepseek" | "llama" | ""
    openai_model = Column(String(120), default="gpt-4o-mini")
    gemini_model = Column(String(120), default="gemini-1.5-flash")
    openai_api_key_enc = Column(Text, default="")   # Fernet ciphertext, never leaves the server
    gemini_api_key_enc = Column(Text, default="")
    openai_key_hint = Column(String(12), default="")  # last 4 chars for display
    gemini_key_hint = Column(String(12), default="")
    local_only_policy = Column(Boolean, default=False, server_default="0", nullable=False)
    allowed_providers = Column(JSON, default=lambda: ["openai", "gemini", "anthropic", "deepseek", "llama"])
    task_routing = Column(JSON, default=dict)  # {task_type: {provider, model}}
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AiProviderConfig(Base):
    """Multi-provider encrypted AI credentials and routing config per organization (5-provider P1-B)."""

    __tablename__ = "ai_provider_configs"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    provider = Column(String(30), nullable=False, index=True)  # openai|gemini|anthropic|deepseek|llama
    enabled = Column(Boolean, default=False, nullable=False)
    model_name = Column(String(120), default="", nullable=False)
    api_key_enc = Column(Text, default="", nullable=False)
    key_hint = Column(String(16), default="", nullable=False)
    base_url = Column(String(300), default="", nullable=False)
    is_local = Column(Boolean, default=False, nullable=False)
    priority = Column(Integer, default=10, nullable=False)
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint("organization_id", "provider", name="uq_org_ai_provider"),)


class LLMUsageLog(Base):
    """Observability log tracking token consumption, latency, estimated cost, and validation per call."""

    __tablename__ = "llm_usage_logs"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=True, index=True)
    correlation_id = Column(String(100), default="", index=True)
    task_type = Column(String(60), default="general", index=True)
    provider = Column(String(40), nullable=False, index=True)
    model_name = Column(String(120), default="", nullable=False)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    latency_ms = Column(Integer, default=0, nullable=False)
    success = Column(Boolean, default=True, nullable=False)
    validation_status = Column(String(30), default="valid", nullable=False)
    error_message = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class VerifierExecution(Base):
    """Audit trail of every independent verifier layer (Evidence, Regulatory, Critic, Aggregator)."""

    __tablename__ = "verifier_executions"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    investigation_id = Column(String, ForeignKey("finding_investigations.id"), nullable=True, index=True)
    verifier_role = Column(String(50), nullable=False, index=True)  # evidence_verifier|regulatory_verifier|independent_critic|decision_aggregator
    provider = Column(String(40), default="deterministic", nullable=False)
    model_name = Column(String(120), default="", nullable=False)
    prompt_version = Column(String(30), default="v1", nullable=False)
    status = Column(String(40), nullable=False, index=True)  # VERIFIED|NEEDS_REVIEW|INSUFFICIENT_EVIDENCE|CONFLICTING_EVIDENCE|REGULATORY_REFERENCE_UNVERIFIED|UNAVAILABLE|ERROR
    evidence_references = Column(JSON, default=list)
    result_payload = Column(JSON, default=dict)
    latency_ms = Column(Integer, default=0, nullable=False)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(40), default="auditor")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)


class Audit(Base):
    __tablename__ = "audits"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    reference = Column(String(60), nullable=False, index=True)
    lc_number = Column(String(120), default="", index=True)
    applicant = Column(String(300), default="")
    beneficiary = Column(String(300), default="")
    transaction_type = Column(String(60), default="export")  # export | import
    currency = Column(String(10), default="USD")
    description = Column(Text, default="")
    status = Column(String(40), default="draft", index=True)
    owner_id = Column(String, ForeignKey("users.id"), nullable=False)
    error_message = Column(Text, default="")
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("organization_id", "reference", name="uq_org_ref"),
        # List endpoints filter by org+status and sort by created_at (audits router).
        Index("ix_audits_org_status_created", "organization_id", "status", "created_at"),
    )


class LetterOfCredit(Base):
    __tablename__ = "letters_of_credit"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), unique=True, nullable=False, index=True)
    lc_number = Column(String(120), default="")
    issuing_bank = Column(String(300), default="")
    advising_bank = Column(String(300), default="")
    applicant = Column(String(300), default="")
    beneficiary = Column(String(300), default="")
    amount = Column(String(60), default="")
    currency = Column(String(10), default="")
    issue_date = Column(String(60), default="")
    expiry_date = Column(String(60), default="")
    latest_shipment_date = Column(String(60), default="")
    port_of_loading = Column(String(200), default="")
    port_of_discharge = Column(String(200), default="")
    goods_description = Column(Text, default="")
    raw = Column(JSON, default=dict)


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    document_type = Column(String(60), default="other")  # lc|commercial_invoice|packing_list|bill_of_lading|certificate_of_origin|insurance_certificate|inspection_certificate|other
    classification_confidence = Column(Float, default=0.0)
    classification_status = Column(String(30), default="confirmed")  # needs_review|confirmed
    page_count = Column(Integer, default=1)
    original_filename = Column(String(500), nullable=False)
    stored_path = Column(String(1000), nullable=False)
    sha256 = Column(String(80), index=True, default="")
    mime_type = Column(String(120), default="application/pdf")
    file_size = Column(Integer, default=0)
    status = Column(String(40), default="uploaded")  # uploaded|processing|processed|failed
    version = Column(Integer, default=1)
    parent_document_id = Column(String, ForeignKey("documents.id"), nullable=True)
    uploaded_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    status = Column(String(30), default="running")  # running|completed|failed
    log = Column(JSON, default=list)
    error = Column(Text, default="")
    started_at = Column(DateTime(timezone=True), default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    id = Column(String, primary_key=True, default=uuid_str)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    extraction_run_id = Column(String, ForeignKey("extraction_runs.id"), nullable=True, index=True)
    field = Column(String(120), nullable=False, index=True)
    raw_value = Column(Text, default="")
    normalized_value = Column(Text, default="")
    confidence = Column(Float, nullable=True)
    page = Column(Integer, nullable=True)
    evidence_text = Column(Text, default="")
    bounding_box = Column(JSON, nullable=True)
    extraction_method = Column(String(60), nullable=True)
    is_valid = Column(Boolean, nullable=True)
    validation_status = Column(String(30), nullable=True)  # valid | invalid | unverified | needs_review | None
    verification_status = Column(String(20), default="pending")  # pending|verified|corrected|needs_review
    disagreement_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # Canonical ORM property synonyms for backward-compatible querying and construction
    field_name = synonym("field")
    original_value = synonym("raw_value")
    page_number = synonym("page")

    __table_args__ = (UniqueConstraint("document_id", "field", name="uq_doc_field"),)


class RulesetVersion(Base):
    __tablename__ = "ruleset_versions"
    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String(200), nullable=False)
    version = Column(String(30), nullable=False)
    source = Column(String(200), default="")
    description = Column(Text, default="")
    active = Column(Boolean, default=True)


class RuleEvaluation(Base):
    __tablename__ = "rule_evaluations"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    rule_id = Column(String(60), index=True)
    result = Column(String(40), default="pass")
    details = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ComparisonResult(Base):
    __tablename__ = "comparison_results"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    comparison_id = Column(String(80), nullable=False, index=True)
    category = Column(String(60), default="general")
    source_documents = Column(JSON, default=list)
    field = Column(String(120), default="")
    expected = Column(Text, default="")
    actual = Column(Text, default="")
    difference = Column(Text, default="")
    rule_reference = Column(String(300), default="")
    result = Column(String(40), default="pass")  # pass|potential_discrepancy|review_required|not_applicable|insufficient_evidence
    evidence = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Finding(Base):
    __tablename__ = "findings"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    category = Column(String(80), default="general")
    title = Column(String(300), nullable=False)
    description = Column(Text, default="")
    severity = Column(String(20), default="medium", index=True)
    status = Column(String(30), default="open", index=True)
    rule_reference = Column(String(300), default="")
    related_documents = Column(JSON, default=list)
    related_fields = Column(JSON, default=list)
    expected_value = Column(Text, default="")
    actual_value = Column(Text, default="")
    difference = Column(Text, default="")
    evidence = Column(JSON, default=list)
    suggested_action = Column(Text, default="")
    reviewer_notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        # Findings list filters by audit + category/severity, newest first.
        Index("ix_findings_audit_category_created", "audit_id", "category", "created_at"),
        Index("ix_findings_audit_severity_created", "audit_id", "severity", "created_at"),
    )


class FindingComment(Base):
    __tablename__ = "finding_comments"
    id = Column(String, primary_key=True, default=uuid_str)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    author_name = Column(String(200), default="")
    comment_type = Column(String(40), default="general", server_default="general", nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class CorrectionDraft(Base):
    __tablename__ = "correction_drafts"
    id = Column(String, primary_key=True, default=uuid_str)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    document_type = Column(String(60), default="", server_default="", nullable=False)
    target_field = Column(String(120), default="", server_default="", nullable=False)
    correction_type = Column(String(60), default="text")  # text|numeric|date|missing_information|document_reissuance|clarification_request|manual_review
    original_value = Column(Text, default="")
    proposed_value = Column(Text, default="")
    explanation = Column(Text, default="")
    status = Column(String(20), default="draft")  # draft|approved|rejected|applied
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    approved_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=True)
    actor_name = Column(String(200), default="System")
    event_type = Column(String(60), default="info")
    message = Column(Text, default="")
    metadata_json = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class GeneratedReport(Base):
    __tablename__ = "generated_reports"
    id = Column(String, primary_key=True, default=uuid_str)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    report_type = Column(String(60), default="full_discrepancy")
    format = Column(String(10), default="pdf")
    path = Column(String(1000), default="")
    version = Column(Integer, default=1)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class NotificationLog(Base):
    """Traceable notification audit trail across n8n webhooks and email channels."""
    __tablename__ = "notification_logs"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=True, index=True)
    event_id = Column(String(120), unique=True, nullable=False, index=True)
    event_type = Column(String(80), nullable=False, index=True)
    schema_version = Column(String(16), default="1.0", server_default="1.0", nullable=False)
    channel = Column(String(30), default="n8n_webhook", server_default="n8n_webhook", nullable=False, index=True)
    correlation_id = Column(String(100), default="", server_default="", nullable=False)
    recipient = Column(String(320), default="", server_default="", nullable=False)
    status = Column(String(30), default="pending", index=True)  # pending | delivered | acknowledged | failed | skipped
    endpoint_url = Column(String(1000), default="")
    payload = Column(JSON, default=dict)
    response_code = Column(Integer, nullable=True)
    error_message = Column(Text, default="")
    attempts = Column(Integer, default=0)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class NotificationPreference(Base):
    """Organization-default (user_id=None) or per-user notification routing & quiet-hour settings."""

    __tablename__ = "notification_preferences"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    email_enabled = Column(Boolean, default=True, nullable=False)
    webhook_enabled = Column(Boolean, default=True, nullable=False)
    event_subscriptions = Column(JSON, default=list)
    severity_threshold = Column(String(20), default="low", nullable=False)  # critical|high|medium|low
    delivery_mode = Column(String(20), default="immediate", nullable=False)  # immediate|digest
    recipient_emails = Column(JSON, default=list)
    quiet_hours_start = Column(Integer, nullable=True)  # UTC hour 0..23
    quiet_hours_end = Column(Integer, nullable=True)    # UTC hour 0..23
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_notif_pref_org_user"),
    )


class WorkflowExecution(Base):
    """Durable workflow observability state synced across Temporal stages & background runs."""

    __tablename__ = "workflow_executions"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    workflow_id = Column(String(160), nullable=False, index=True)
    run_id = Column(String(160), default="", nullable=False)
    workflow_version = Column(String(20), default="2.0", nullable=False)
    orchestrator = Column(String(30), default="temporal", nullable=False)  # temporal | background
    status = Column(String(40), default="running", nullable=False, index=True)  # running|waiting_for_approval|completed|failed|cancelled
    current_stage = Column(String(80), default="initialized", nullable=False)
    stage_index = Column(Integer, default=0, nullable=False)
    total_stages = Column(Integer, default=10, nullable=False)
    retry_count = Column(Integer, default=0, nullable=False)
    last_error = Column(Text, default="", nullable=False)
    stage_timings = Column(JSON, default=list)  # [{stage, stage_index, status, started_at, ended_at, attempts, error}]
    started_at = Column(DateTime(timezone=True), default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FindingInvestigation(Base):
    """Pydantic AI Discrepancy Investigation audit record.

    Stores structured analysis, cross-document evidence provenance, regulatory
    citations (UCP 600 / ISBP 821), latency, token consumption, and uncertainty notes.
    Deterministic verification engine remains the sole authority on compliance status/severity.
    """
    __tablename__ = "finding_investigations"

    id = Column(String, primary_key=True, default=uuid_str)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    status = Column(String(30), default="inconclusive", index=True)  # completed | completed_with_warnings | inconclusive | failed | unavailable
    is_conclusive = Column(Boolean, default=False)
    provider = Column(String(50), default="")
    model_name = Column(String(100), default="")
    explanation = Column(Text, default="")
    suggested_review_action = Column(Text, default="")
    uncertainty_notes = Column(Text, default="")
    confidence_score = Column(Float, nullable=True, default=None)
    structured_result = Column(JSON, default=dict)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    error_message = Column(Text, default="")
    triggered_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DocsConfiguration(Base):
    """Configuration and access control for the live /docs pitch deck and documentation module.

    Manages visibility toggling, scheduled judging/preview windows, admin overrides,
    and customizable content sections (including team members and pitch copy).
    """
    __tablename__ = "docs_configurations"

    id = Column(String, primary_key=True, default=uuid_str)
    is_public = Column(Boolean, default=True)
    scheduled_start = Column(DateTime(timezone=True), nullable=True)
    scheduled_end = Column(DateTime(timezone=True), nullable=True)
    allow_admin_preview = Column(Boolean, default=True)
    custom_content = Column(JSON, default=dict)
    updated_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PasswordResetToken(Base):
    """Persisted single-use password reset token stored strictly as a SHA-256 hash."""

    __tablename__ = "password_reset_tokens"

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AuthToken(Base):
    """Server-side records for refresh-token rotation and email verification.

    Only SHA-256 hashes of tokens are stored. Refresh rows are single-use:
    rotation marks the presented row used and issues a successor in the same
    family; presenting an already-used row is treated as token theft and
    revokes the user's whole token set.
    """

    __tablename__ = "auth_tokens"

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    token_type = Column(String(20), nullable=False, index=True)  # refresh | verify_email
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    family_id = Column(String(64), default="", index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class LoginAttempt(Base):
    """DB-backed login throttling record (shared across app instances)."""

    __tablename__ = "login_attempts"

    id = Column(String, primary_key=True, default=uuid_str)
    email = Column(String(255), nullable=False, index=True)
    ip_address = Column(String(64), default="", index=True)
    success = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class SecurityEvent(Base):
    """Append-only security audit trail (identity/session/credential events)."""

    __tablename__ = "security_events"

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=True, index=True)
    event_type = Column(String(60), nullable=False, index=True)
    outcome = Column(String(20), default="success", nullable=False)  # success | failure
    ip_address = Column(String(64), default="")
    user_agent = Column(String(300), default="")
    event_metadata = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class ApprovalRecord(Base):
    """Persisted human approval tied to an exact user, audit, and document revision."""

    __tablename__ = "approval_records"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=True, index=True)
    correction_id = Column(String, ForeignKey("correction_drafts.id"), nullable=True, index=True)
    approval_type = Column(String(60), nullable=False, index=True)  # correction_approval|audit_revision|notification_dispatch|workflow_action
    status = Column(String(30), default="pending", nullable=False, index=True)  # pending|approved|rejected|expired|superseded
    revision_signature = Column(String(128), default="", nullable=False)
    requested_by = Column(String, ForeignKey("users.id"), nullable=False)
    decided_by = Column(String, ForeignKey("users.id"), nullable=True)
    reason = Column(Text, default="")
    decision_notes = Column(Text, default="")
    metadata_json = Column("metadata", JSON, default=dict)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MCPOperationRecord(Base):
    """Durable async operation and idempotency record for MCP action & workflow tools."""

    __tablename__ = "mcp_operations"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=True, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False)
    tool_name = Column(String(80), nullable=False, index=True)
    action_name = Column(String(80), nullable=False)
    idempotency_key = Column(String(160), nullable=True, index=True)
    correlation_id = Column(String(100), default="", nullable=False, index=True)
    workflow_id = Column(String(160), nullable=True, index=True)
    status = Column(String(40), default="pending", nullable=False, index=True)  # pending|running|waiting_for_approval|completed|failed|cancelled
    request_payload = Column(JSON, default=dict)
    result_payload = Column(JSON, default=dict)
    error_message = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "tool_name", "idempotency_key", name="uq_mcp_op_idempotency"),
    )


class MCPToolAuditLog(Base):
    """Persistent security & governance audit trail for MCP tool invocations."""

    __tablename__ = "mcp_tool_audit_logs"

    id = Column(String, primary_key=True, default=uuid_str)
    correlation_id = Column(String(100), default="", index=True)
    organization_id = Column(String(100), nullable=True, index=True)
    user_id = Column(String(100), nullable=True, index=True)
    tool_name = Column(String(80), nullable=False, index=True)
    target_id = Column(String(120), nullable=True)
    action_category = Column(String(30), default="read")  # read|action|workflow|external
    decision = Column(String(30), default="allowed")  # allowed|denied|error
    status = Column(String(30), default="success")
    details = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class MCPAccessToken(Base):
    """MCP-scoped personal access token (PAT), bound to one user + one organization.

    Only the SHA-256 hash of the opaque `tlmcp_…` secret is stored. Scopes are
    a least-privilege subset of the owner's role: `read` (always) and `write`
    (state-changing tools). Revocation/expiry are checked on every MCP call.
    This is a documented bearer-token alternative to OAuth for remote MCP
    clients — it is NOT an OAuth authorization server.
    """

    __tablename__ = "mcp_access_tokens"

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(120), default="", nullable=False)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    token_prefix = Column(String(20), default="", nullable=False)  # display-only hint
    scopes = Column(JSON, default=list, nullable=False)  # ["read"] | ["read", "write"]
    expires_at = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ExternalMCPServer(Base):
    """Tenant-scoped outbound MCP server configuration with encrypted credentials & allowlists."""

    __tablename__ = "external_mcp_servers"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    transport = Column(String(30), default="streamable_http", nullable=False)  # streamable_http|sse|stdio
    endpoint_url = Column(String(500), default="", nullable=False)
    allowed_tools = Column(JSON, default=list)
    allowed_resources = Column(JSON, default=list)
    auth_type = Column(String(30), default="none")  # none|bearer|header
    auth_header_name = Column(String(80), default="Authorization")
    credentials_enc = Column(Text, default="")
    credentials_hint = Column(String(16), default="")
    timeout_seconds = Column(Float, default=15.0)
    allow_data_forwarding = Column(Boolean, default=False)
    enabled = Column(Boolean, default=False)
    last_status = Column(String(40), default="unverified")
    last_error = Column(Text, default="")
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_org_ext_mcp_name"),)


class EvidenceGraphEdge(Base):
    """Materialized relational traceability edge connecting audit decisions to resolvable evidence."""

    __tablename__ = "evidence_graph_edges"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    edge_type = Column(String(60), nullable=False, index=True)
    source_node_id = Column(String(160), nullable=False, index=True)
    source_type = Column(String(50), nullable=False)
    target_node_id = Column(String(160), nullable=False, index=True)
    target_type = Column(String(50), nullable=False)
    evidence_status = Column(String(30), default="verified", nullable=False)
    metadata_json = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class RegulatoryChunkRecord(Base):
    """Versioned, tenant-aware regulatory knowledge chunk with metadata & embedding vector (P2-A)."""

    __tablename__ = "regulatory_chunks"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=True, index=True)  # NULL = public/licensed baseline
    source_id = Column(String(120), nullable=False, index=True)
    source_title = Column(String(300), nullable=False)
    source_type = Column(String(40), default="licensed_reference", nullable=False, index=True)  # ucp600|isbp821|licensed_reference|internal_policy
    regulation = Column(String(80), nullable=False, index=True)
    article_or_paragraph = Column(String(120), nullable=False, index=True)
    edition_version = Column(String(60), default="2007", nullable=False, index=True)
    publication_date = Column(String(40), default="")
    effective_date = Column(String(40), default="")
    jurisdiction = Column(String(80), default="ICC Global", nullable=False)
    page_reference = Column(String(40), default="")
    source_reference = Column(String(300), default="")
    category = Column(String(80), default="general", nullable=False)
    title = Column(String(300), nullable=False)
    content = Column(Text, nullable=False)
    contextual_header = Column(Text, default="", nullable=False)
    content_hash = Column(String(80), nullable=False, index=True)
    embedding_json = Column(JSON, default=list)  # Dense vector compatible with PostgreSQL pgvector migration
    ingestion_timestamp = Column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("organization_id", "source_id", "content_hash", name="uq_reg_chunk_org_src_hash"),
    )


class AuditReplayRun(Base):
    """Immutable audit replay execution & historical vs replayed comparison snapshot (P2-B)."""

    __tablename__ = "audit_replay_runs"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    replay_mode = Column(String(40), default="original_config", nullable=False)  # original_config|updated_ruleset|model_override
    ruleset_version = Column(String(60), default="1.0.0", nullable=False)
    regulatory_edition = Column(String(60), default="UCP600-2007/ISBP821-2023", nullable=False)
    model_provider = Column(String(40), default="deterministic", nullable=False)
    model_name = Column(String(120), default="", nullable=False)
    prompt_version = Column(String(40), default="v1", nullable=False)
    document_version_snapshot = Column(JSON, default=dict)
    historical_summary = Column(JSON, default=dict)
    replay_summary = Column(JSON, default=dict)
    diff_summary = Column(JSON, default=dict)
    status = Column(String(30), default="completed", nullable=False)
    triggered_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class EvalDataset(Base):
    """Evaluation benchmark dataset containing anonymized or synthetic compliance test cases (P2-C)."""

    __tablename__ = "eval_datasets"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    description = Column(Text, default="")
    dataset_type = Column(String(40), default="synthetic", nullable=False)  # synthetic|human_reviewed|historical|adversarial|ocr_failure|contradiction
    task_type = Column(String(40), default="investigation", nullable=False)  # extraction|investigation|verification
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class EvalCase(Base):
    """Individual benchmark test case inside an EvalDataset (P2-C)."""

    __tablename__ = "eval_cases"

    id = Column(String, primary_key=True, default=uuid_str)
    dataset_id = Column(String, ForeignKey("eval_datasets.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    case_key = Column(String(120), nullable=False)
    task_type = Column(String(40), default="investigation", nullable=False)
    input_payload = Column(JSON, default=dict)
    expected_output = Column(JSON, default=dict)
    is_adversarial = Column(Boolean, default=False, nullable=False)
    anonymized = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class EvalRun(Base):
    """Reproducible evaluation run measuring accuracy, grounding, cost, and latency per model (P2-C)."""

    __tablename__ = "eval_runs"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id = Column(String, ForeignKey("eval_datasets.id"), nullable=False, index=True)
    provider = Column(String(40), default="deterministic-eval", nullable=False)
    model_name = Column(String(120), default="baseline-v1", nullable=False)
    prompt_version = Column(String(40), default="v1", nullable=False)
    task_type = Column(String(40), default="investigation", nullable=False)
    status = Column(String(30), default="completed", nullable=False)
    metrics_json = Column(JSON, default=dict)
    case_results_json = Column(JSON, default=list)
    avg_latency_ms = Column(Float, default=0.0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ReviewerFeedback(Base):
    """Human reviewer feedback requiring explicit validation before entering training sets (P2-C)."""

    __tablename__ = "reviewer_feedback"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=True, index=True)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=True, index=True)
    investigation_id = Column(String, ForeignKey("finding_investigations.id"), nullable=True)
    correction_id = Column(String, ForeignKey("correction_drafts.id"), nullable=True)
    feedback_type = Column(String(50), nullable=False)  # investigation_accepted|investigation_rejected|evidence_incorrect|regulatory_ref_incorrect|correction_accepted|correction_rejected
    notes = Column(Text, default="")
    validation_status = Column(String(30), default="pending_validation", nullable=False, index=True)  # pending_validation|validated|rejected
    submitted_by = Column(String, ForeignKey("users.id"), nullable=False)
    validated_by = Column(String, ForeignKey("users.id"), nullable=True)
    validated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class SFTCuratedDataset(Base):
    """Offline validated SFT curation manifest with dedup, PII scrubbing & split counts (P2-C)."""

    __tablename__ = "sft_curated_datasets"

    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    total_samples = Column(Integer, default=0, nullable=False)
    train_count = Column(Integer, default=0, nullable=False)
    val_count = Column(Integer, default=0, nullable=False)
    test_count = Column(Integer, default=0, nullable=False)
    duplicates_removed = Column(Integer, default=0, nullable=False)
    pii_redacted_count = Column(Integer, default=0, nullable=False)
    manifest_json = Column(JSON, default=dict)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)




