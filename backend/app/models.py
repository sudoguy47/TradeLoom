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
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from .database import Base


def uuid_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Audit lifecycle statuses (PRD §5.2)
AUDIT_STATUSES = [
    "draft", "uploading", "processing", "extraction_review", "ready_for_audit",
    "auditing", "review_required", "completed", "failed",
]

SEVERITIES = ["critical", "high", "medium", "low", "informational"]
FINDING_STATUSES = ["open", "under_review", "confirmed", "false_positive", "resolved", "waived", "closed"]
ROLES = ["owner", "admin", "commercial_manager", "auditor", "viewer"]


class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String(200), nullable=False)
    slug = Column(String(120), unique=True, nullable=False, index=True)
    retention_days = Column(Integer, default=365)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uuid_str)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AiConfiguration(Base):
    """Organization-level AI provider configuration. Keys are Fernet-encrypted at rest."""
    __tablename__ = "ai_configurations"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), unique=True, nullable=False, index=True)
    enabled = Column(Boolean, default=False)
    provider = Column(String(20), default="")  # "openai" | "gemini" | ""
    openai_model = Column(String(120), default="gpt-4o-mini")
    gemini_model = Column(String(120), default="gemini-1.5-flash")
    openai_api_key_enc = Column(Text, default="")   # Fernet ciphertext, never leaves the server
    gemini_api_key_enc = Column(Text, default="")
    openai_key_hint = Column(String(12), default="")  # last 4 chars for display
    gemini_key_hint = Column(String(12), default="")
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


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
    __table_args__ = (UniqueConstraint("organization_id", "reference", name="uq_org_ref"),)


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
    confidence = Column(Float, default=0.0)
    page = Column(Integer, default=1)
    evidence_text = Column(Text, default="")
    verification_status = Column(String(20), default="pending")  # pending|verified|corrected
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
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


class FindingComment(Base):
    __tablename__ = "finding_comments"
    id = Column(String, primary_key=True, default=uuid_str)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    author_name = Column(String(200), default="")
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class CorrectionDraft(Base):
    __tablename__ = "correction_drafts"
    id = Column(String, primary_key=True, default=uuid_str)
    finding_id = Column(String, ForeignKey("findings.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    correction_type = Column(String(60), default="text")  # text|numeric|date|document_reissuance|clarification_request|manual_review
    original_value = Column(Text, default="")
    proposed_value = Column(Text, default="")
    explanation = Column(Text, default="")
    status = Column(String(20), default="draft")  # draft|approved|rejected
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
    """Traceable notification audit trail for external systems (e.g. n8n webhooks).

    Guarantees event idempotency, safe delivery tracking, and tenant isolation.
    """
    __tablename__ = "notification_logs"
    id = Column(String, primary_key=True, default=uuid_str)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    audit_id = Column(String, ForeignKey("audits.id"), nullable=False, index=True)
    event_id = Column(String(100), unique=True, nullable=False, index=True)
    event_type = Column(String(80), nullable=False, index=True)
    status = Column(String(30), default="pending", index=True)  # pending | delivered | failed | skipped
    endpoint_url = Column(String(1000), default="")
    payload = Column(JSON, default=dict)
    response_code = Column(Integer, nullable=True)
    error_message = Column(Text, default="")
    attempts = Column(Integer, default=0)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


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
    status = Column(String(30), default="completed", index=True)  # completed | inconclusive | failed
    is_conclusive = Column(Boolean, default=True)
    provider = Column(String(50), default="")
    model_name = Column(String(100), default="")
    explanation = Column(Text, default="")
    suggested_review_action = Column(Text, default="")
    uncertainty_notes = Column(Text, default="")
    confidence_score = Column(Float, default=1.0)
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



