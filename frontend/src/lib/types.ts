export type AuditStatus =
  | "draft"
  | "uploading"
  | "processing"
  | "extraction_review"
  | "ready_for_audit"
  | "auditing"
  | "review_required"
  | "completed"
  | "failed";

export interface OrganizationRef {
  id: string;
  name: string;
  slug: string;
  role: string;
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  email_verified?: boolean;
  mfa_enabled?: boolean;
  organizations: OrganizationRef[];
  organization: OrganizationRef | null;
}

export interface AuditSummary {
  id: string;
  reference: string;
  lc_number: string;
  applicant: string;
  beneficiary: string;
  transaction_type: string;
  currency: string;
  description: string;
  status: AuditStatus;
  error_message: string;
  owner_id: string;
  created_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
}

export interface AuditDocument {
  id: string;
  audit_id: string;
  document_type: string;
  document_type_label?: string;
  classification_confidence: number;
  classification_status: string;
  page_count: number;
  original_filename: string;
  file_size: number;
  mime_type: string;
  status: string;
  sha256?: string;
  version: number;
  created_at: string | null;
}

export interface AuditEvent {
  id: string;
  event_type: string;
  message: string;
  actor_name: string;
  created_at: string | null;
}

export interface AuditDetail extends AuditSummary {
  documents: AuditDocument[];
  letter_of_credit: Record<string, string> | null;
  findings_summary: {
    total: number;
    open: number;
    unresolved: number;
    by_severity: Record<string, number>;
    by_status: Record<string, number>;
    health_score?: number;
    compliance_grade?: string;
    compliance_label?: string;
    open_critical?: number;
    open_high?: number;
    unconfirmed_docs?: number;
  };
  events: AuditEvent[];
  reports_count: number;
}

export interface ExtractedField {
  id: string;
  field: string;
  raw_value: string;
  normalized_value: string;
  confidence: number;
  page: number;
  evidence_text: string;
  verification_status: string;
}

export type FindingSeverity = "critical" | "high" | "medium" | "low" | "informational";
export type FindingStatus =
  | "open"
  | "under_review"
  | "confirmed"
  | "false_positive"
  | "resolved"
  | "waived"
  | "closed";

export interface EvidenceRef {
  document_id: string;
  filename: string;
  page: number;
  evidence_text: string;
  field: string;
}

export interface Finding {
  id: string;
  audit_id: string;
  category: string;
  title: string;
  description: string;
  severity: FindingSeverity;
  status: FindingStatus;
  rule_reference: string;
  related_documents: { document_id: string; filename: string }[];
  related_fields: string[];
  expected_value: string;
  actual_value: string;
  difference: string;
  evidence: EvidenceRef[];
  suggested_action: string;
  reviewer_notes: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface FindingDetail extends Finding {
  comments: { id: string; user_id?: string; author_name: string; body: string; comment_type?: string; created_at: string | null }[];
  corrections: CorrectionDraft[];
  latest_investigation?: FindingInvestigation | null;
}

export interface InvestigationEvidence {
  document_id: string;
  filename: string;
  page: number;
  field: string;
  value: string;
  evidence_text: string;
  is_verified: boolean;
}

export interface RegulatoryReference {
  regulation: string;
  article: string;
  title: string;
  citation_text: string;
  chunk_id: string | null;
  relevance_score: number;
  is_verified: boolean;
}

export interface FindingInvestigation {
  investigation_id: string;
  finding_id: string;
  audit_id: string;
  organization_id: string;
  status: "completed" | "completed_with_warnings" | "inconclusive" | "failed" | "unavailable";
  is_conclusive: boolean;
  provider: string;
  model_name: string;
  explanation: string;
  suggested_review_action: string;
  uncertainty_notes: string | null;
  confidence_score: number | null;
  confidence_explanation?: Record<string, unknown> | null;
  structured_result?: {
    discrepancy_id: string;
    discrepancy_type: string;
    severity: string;
    explanation: string;
    affected_documents: string[];
    affected_fields: string[];
    evidence: InvestigationEvidence[];
    relevant_reference: RegulatoryReference | null;
    suggested_review_action: string;
    uncertainty_notes: string | null;
    confidence_score: number | null;
    is_conclusive: boolean;
  } | null;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  error_message: string | null;
  created_at: string;
}

export interface BatchInvestigationResponse {
  audit_id: string;
  total_findings: number;
  investigated_count: number;
  completed_with_warnings_count?: number;
  inconclusive_count: number;
  failed_count: number;
  unavailable_count?: number;
  total_tokens_consumed: number;
  total_latency_ms: number;
  results: FindingInvestigation[];
}

export interface CorrectionDraft {
  id: string;
  finding_id: string;
  audit_id: string;
  document_type?: string;
  target_field?: string;
  correction_type: string;
  original_value: string;
  proposed_value: string;
  explanation: string;
  status: string;
  created_by: string;
  approved_by: string | null;
  created_at: string | null;
  updated_at?: string | null;
}

export interface ComparisonRow {
  comparison_id: string;
  category: string;
  field: string;
  expected: string;
  actual: string;
  difference: string;
  rule_reference: string;
  result: string;
  source_documents: string[];
  evidence: EvidenceRef[];
  created_at: string | null;
}

export interface GeneratedReport {
  id: string;
  audit_id: string;
  audit_reference?: string;
  report_type: string;
  format: string;
  version: number;
  created_by: string;
  created_at: string | null;
}

export interface ActivityPoint {
  date: string;
  label: string;
  audits: number;
}

export interface RulePerformance {
  rule_id: string;
  pass: number;
  potential_discrepancy: number;
  review_required: number;
  insufficient_evidence: number;
  not_applicable: number;
  total: number;
}

export interface DashboardAnalytics {
  activity_series: ActivityPoint[];
  activity_window_end?: string;
  activity_anchored_to_latest?: boolean;
  avg_completion_seconds: number | null;
  findings_by_severity: Record<string, number>;
  findings_by_category: Record<string, number>;
  findings_by_status: Record<string, number>;
  comparison_by_result: Record<string, number>;
  documents_by_status: Record<string, number>;
  documents_by_type: Record<string, number>;
  document_success_rate: number | null;
  rule_performance: RulePerformance[];
}

export interface DashboardData {
  totals: {
    audits: number;
    completed: number;
    processing: number;
    review_required: number;
    failed: number;
    open_findings: number;
    potential_discrepancies: number;
  };
  status_distribution: Record<string, number>;
  recent_audits: Partial<AuditSummary>[];
  recent_documents: {
    id: string;
    audit_id: string;
    filename: string;
    document_type: string;
    audit_reference: string;
    created_at: string | null;
  }[];
  recent_activity: {
    id: string;
    event_type: string;
    message: string;
    actor_name: string;
    audit_id: string | null;
    audit_reference: string;
    created_at: string | null;
  }[];
  analytics?: DashboardAnalytics;
}

export interface ListResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface MatrixColumn {
  document_type: string;
  label: string;
  document_id: string;
  original_filename: string;
  classification_status: string;
  status: string;
}

export interface MatrixCell {
  field_id: string;
  value: string;
  raw_value: string;
  normalized_value: string;
  confidence: number;
  page: number;
  evidence_text: string;
  verification_status: string;
}

export interface MatrixRow {
  field: string;
  field_label: string;
  state: "match" | "mismatch" | "partial" | "missing";
  cells: Record<string, MatrixCell | null>;
}

export interface ComparisonMatrixResponse {
  audit_id: string;
  columns: MatrixColumn[];
  rows: MatrixRow[];
  counts: {
    match: number;
    mismatch: number;
    partial: number;
    missing: number;
  };
  total_fields: number;
}

export interface NotificationDeliveryItem {
  id: string;
  organization_id: string;
  audit_id: string | null;
  event_id: string;
  event_type: string;
  schema_version: string;
  channel: "n8n_webhook" | "email" | string;
  correlation_id: string;
  recipient: string;
  status: string;
  endpoint_url: string;
  response_code: number | null;
  error_message: string;
  attempts: number;
  delivered_at: string | null;
  acknowledged_at: string | null;
  created_at: string | null;
}

export interface NotificationPreferenceData {
  id?: string;
  scope: "org" | "user";
  organization_id: string;
  email_enabled: boolean;
  webhook_enabled: boolean;
  event_subscriptions: string[];
  severity_threshold: "critical" | "high" | "medium" | "low";
  delivery_mode: "immediate" | "digest";
  recipient_emails: string[];
  quiet_hours_start: number | null;
  quiet_hours_end: number | null;
  updated_at: string | null;
}

export interface NotificationIntegrationStatus {
  organization_id: string;
  webhook: {
    configured: boolean;
    enabled: boolean;
    endpoint_configured: boolean;
    hmac_configured: boolean;
    max_retries: number;
  };
  email: {
    provider: string;
    configured: boolean;
    enabled: boolean;
    from_address: string;
    org_provider?: string;
    env_provider?: string;
    available_providers?: string[];
    smtp_configured?: boolean;
    resend_configured?: boolean;
  };
  supported_events: string[];
}

export interface WorkflowStageTiming {
  stage: string;
  stage_index: number;
  status: string;
  attempts: number;
  recorded_at: string;
  error?: string;
}

export interface WorkflowExecutionInfo {
  id: string;
  workflow_id: string;
  orchestrator: string;
  status: string;
  current_stage: string;
  stage_index: number;
  total_stages: number;
  progress_pct: number;
  retry_count: number;
  last_error: string;
  stage_timings: WorkflowStageTiming[];
  pending_approvals: number;
  started_at: string | null;
  completed_at: string | null;
}

export interface AuditWorkflowResponse {
  audit_id: string;
  audit_status: string;
  workflow: WorkflowExecutionInfo | null;
  pending_approvals: {
    id: string;
    approval_type: string;
    reason: string;
    expires_at: string | null;
    created_at: string | null;
  }[];
}

export interface VerifierLayerOutput {
  verifier_role: string;
  status: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  issues: string[];
  details: Record<string, unknown>;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  error_message: string;
}

export interface IndependentVerificationResult {
  finding_id: string;
  audit_id: string;
  investigation_id: string | null;
  risk_level: string;
  summary: string;
  suspected_root_cause: string;
  supporting_evidence: {
    document_id: string;
    document_type: string;
    page_number: number;
    field_name: string;
    extracted_value: string;
    evidence_reference: string;
    verification_status: string;
  }[];
  contradicting_evidence: {
    document_id: string;
    document_type: string;
    page_number: number;
    field_name: string;
    extracted_value: string;
    evidence_reference: string;
    verification_status: string;
  }[];
  regulatory_references: {
    regulation: string;
    article: string;
    title: string;
    chunk_id: string | null;
    citation_excerpt: string;
    verification_status: string;
    applicability_note: string;
  }[];
  verifier_results: VerifierLayerOutput[];
  unresolved_questions: string[];
  confidence_score: number | null;
  confidence_explanation: Record<string, unknown>;
  final_investigation_status: string;
  human_review_required: boolean;
}

export interface EvidenceGraphNode {
  id: string;
  node_type: string;
  label: string;
  subtitle: string;
  status: string;
  resolvable: boolean;
  metadata: Record<string, unknown>;
}

export interface EvidenceGraphEdge {
  id: string;
  edge_type: string;
  source: string;
  target: string;
  label: string;
  evidence_status: string;
  metadata: Record<string, unknown>;
}

export interface UnresolvedEvidenceRef {
  source_entity: string;
  source_id: string;
  finding_id: string | null;
  document_id: string;
  filename: string;
  field_name: string;
  page_number: number | null;
  reason: string;
}

export interface EvidenceTraceabilityGraphResponse {
  audit_id: string;
  organization_id: string;
  finding_filter: string | null;
  integrity_verified: boolean;
  integrity_status: string;
  total_findings: number;
  returned_findings: number;
  limit: number;
  offset: number;
  nodes: EvidenceGraphNode[];
  edges: EvidenceGraphEdge[];
  unresolved_references: UnresolvedEvidenceRef[];
  node_counts: Record<string, number>;
  edge_counts: Record<string, number>;
}
