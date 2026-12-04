export type Role = "admin" | "clinician" | "sonographer";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface Patient {
  id: number;
  mrn: string;
  full_name: string | null;
  date_of_birth: string | null;
  blood_group: string | null;
  gravida: number | null;
  para: number | null;
  notes: string | null;
  created_at: string;
  updated_at?: string | null;
  study_count: number;
  last_study_date: string | null;
}

export interface Study {
  id: number;
  patient_id: number;
  study_date: string;
  gestational_age_weeks: number | null;
  lmp_date: string | null;
  indication: string | null;
  referring_clinician: string | null;
  status: string;
  created_at: string;
  scan_count: number;
  patient_mrn: string | null;
  patient_name: string | null;
  report_status: string | null;
  report_id: number | null;
}

export interface Scan {
  id: number;
  study_id: number;
  original_filename: string;
  file_format: string;
  size_bytes: number;
  width: number;
  height: number;
  pixel_spacing_mm: number | null;
  spacing_source: string | null;
  status: string;
  created_at: string;
  plane_label: string | null;
  plane_confidence: number | null;
  subplane_label: string | null;
  latest_job_id: string | null;
  latest_job_status: string | null;
  latest_job_progress: number | null;
}

export interface Job {
  id: string;
  scan_id: number;
  status: string;
  progress: number;
  stage: string | null;
  error: string | null;
  attempts: number;
  max_attempts: number;
  backend: string;
  options: Record<string, unknown>;
  result_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface Uncertainty {
  method: string;
  samples: number;
  mean_probabilities: number[];
  std: number[];
  predicted_class_std: number;
  predictive_entropy: number;
  normalized_entropy: number;
  mutual_information: number;
  vote_agreement: number;
  flagged: boolean;
  std_threshold: number;
}

export interface Prediction {
  model: { name: string; arch: string; version: string };
  label: string;
  display_label: string;
  confidence: number;
  probabilities: Record<string, number>;
  uncertainty: Uncertainty;
  role?: string;
  joint_probability?: number;
  override?: { label: string; model_label: string };
}

export interface MeasurementItem {
  name: string;
  label: string;
  value_px: number | null;
  sd_px?: number | null;
  value_mm: number | null;
  sd_mm: number | null;
  calibrated?: boolean;
  method: string;
  model: { name: string; version: string; arch?: string };
  quality: number | null;
  quality_tier: string | null;
  scan_id?: number;
  z_score?: number;
  centile?: number;
  expected_mm?: number;
  source?: string;
  caliper?: number[][];
}

export interface FindingItem {
  condition: string;
  label: string;
  assessable: boolean;
  probability: number | null;
  risk_tier: string;
  severity: string;
  z_score?: number | null;
  centile?: number | null;
  measurement: string;
  measured_mm?: number;
  measurement_sd_mm?: number;
  expected_mm?: number;
  reference_sd_mm?: number;
  criteria?: string;
  reference?: string;
  reason?: string;
  measurement_quality?: string;
}

export interface Flag {
  code: string;
  severity: "info" | "warning" | "error";
  message: string;
  scan_id?: number;
  filename?: string;
}

export interface Segmentation {
  target: string;
  method: string;
  model: { name: string; version: string; arch?: string };
  quality: number;
  quality_tier: string;
  artifact: string;
  notes: string[];
  ellipse?: { cx: number; cy: number; major_axis: number; minor_axis: number; angle: number };
}

export interface PipelineData {
  pipeline_version: string;
  preprocessing_version: string;
  created_at: string;
  image: { width: number; height: number; format: string; pixel_spacing_mm: number | null; spacing_source: string | null };
  gestational_age_weeks: number | null;
  quality: { score: number; acceptable: boolean; issues: string[]; brightness: number; contrast: number; sharpness: number; content_coverage: number };
  plane: Prediction;
  subplane: Prediction | null;
  routing: { plane: string; plane_display?: string; subplane: string | null; subplane_display?: string | null; planned_measurements: string[]; decision: string; reason: string; overridden: boolean };
  segmentations: Segmentation[];
  measurements: MeasurementItem[];
  findings: FindingItem[];
  risk_summary: { biometric_ga_label?: string | null; ga_discrepancy_weeks?: number; gestational_age_label?: string | null };
  learned_findings: Record<string, { probability: number; mc_mean: number; mc_std: number }> | null;
  explanations: { model: string; target: string; method: string; artifact: string }[];
  flags: Flag[];
  timings: Record<string, number>;
}

export interface ArtifactRef {
  name: string;
  kind: string;
  label: string;
  url: string;
}

export interface ResultsPayload {
  scan: Scan;
  study_id: number;
  patient_id: number;
  gestational_age_weeks: number | null;
  job: Job | null;
  history: { result_id: number; created_at: string; plane_label: string | null; subplane_label: string | null; is_current: boolean; job_id: string | null }[];
  result: {
    id: number;
    created_at: string;
    is_current: boolean;
    pipeline_version: string;
    preprocessing_version: string;
    requires_review: boolean;
    data: PipelineData;
    artifacts: ArtifactRef[];
  } | null;
}

export interface ClinicianFinding {
  condition: "iugr" | "microcephaly" | "hydrocephalus" | "other";
  status: "confirmed" | "ruled_out" | "uncertain" | "not_assessed";
  note?: string | null;
}

export interface ReportScan {
  scan_id: number;
  result_id: number;
  filename: string;
  plane: string | null;
  plane_display: string | null;
  plane_confidence: number | null;
  plane_uncertainty_std: number | null;
  plane_flagged: boolean | null;
  plane_overridden: boolean;
  subplane: string | null;
  subplane_display: string | null;
  subplane_confidence: number | null;
  quality_score: number | null;
  pixel_spacing_mm: number | null;
  measurements: string[];
  routing_reason: string | null;
  annotated_artifact: string | null;
}

export interface ReportContent {
  generated_at: string;
  pipeline_version: string;
  patient: { id: number; mrn: string; full_name: string | null; date_of_birth: string | null; age_years: number | null; gravida: number | null; para: number | null };
  study: { id: number; study_date: string; gestational_age_weeks: number | null; gestational_age_label: string | null; lmp_date: string | null; indication: string | null; referring_clinician: string | null };
  scans: ReportScan[];
  measurements: MeasurementItem[];
  findings: FindingItem[];
  risk_summary: { biometric_ga_label?: string | null; ga_discrepancy_weeks?: number; any_high_risk?: boolean };
  learned_findings: Record<string, { probability: number; mc_std: number }> | null;
  flags: Flag[];
  models: { name: string; version: string }[];
  pending_scans: number;
  disclaimer: string;
  adjusted_findings?: FindingItem[];
}

export interface Report {
  id: number;
  study_id: number;
  version: number;
  status: string;
  content: ReportContent;
  generated_at: string;
  reviewed_at: string | null;
  reviewed_by: { id: number; full_name: string; email: string } | null;
  review_decision: string | null;
  clinician_impression: string | null;
  clinician_notes: string | null;
  clinician_findings: ClinicianFinding[];
  measurement_overrides: Record<string, number>;
  approved_findings: ClinicianFinding[];
  versions: { id: number; version: number; status: string; generated_at: string }[];
}

export interface ModelInfo {
  name: string;
  title: string;
  task: string;
  arch: string;
  version: string;
  weights: string;
  available: boolean;
  loaded: boolean;
  mode: string;
  fallback?: string;
  classes?: string[];
  slot: string;
  path: string;
}

export interface DashboardSummary {
  counts: { patients: number; studies: number; scans: number; analyses: number; scans_last_7_days: number };
  jobs: Record<string, number>;
  planes: Record<string, number>;
  subplanes: Record<string, number>;
  reports: Record<string, number>;
  average_analysis_seconds: number | null;
  alerts: { study_id: number; patient_id: number; patient_mrn: string; patient_name: string | null; condition: string; label: string; probability: number; risk_tier: string; severity: string }[];
  recent_scans: { scan_id: number; filename: string; status: string; created_at: string; study_id: number; patient_mrn: string; patient_name: string | null; plane_label: string | null; subplane_label: string | null; plane_confidence: number | null }[];
}

export interface AuditEntry {
  id: number;
  created_at: string;
  user_id: number | null;
  user_email: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
}
