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
  comments: { id: string; author_name: string; body: string; created_at: string | null }[];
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
  status: "completed" | "inconclusive" | "failed";
  is_conclusive: boolean;
  provider: string;
  model_name: string;
  explanation: string;
  suggested_review_action: string;
  uncertainty_notes: string | null;
  confidence_score: number;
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
    confidence_score: number;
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
  inconclusive_count: number;
  failed_count: number;
  total_tokens_consumed: number;
  total_latency_ms: number;
  results: FindingInvestigation[];
}

export interface CorrectionDraft {
  id: string;
  finding_id: string;
  audit_id: string;
  correction_type: string;
  original_value: string;
  proposed_value: string;
  explanation: string;
  status: string;
  created_by: string;
  approved_by: string | null;
  created_at: string | null;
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
