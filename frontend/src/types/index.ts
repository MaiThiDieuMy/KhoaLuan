export type CropId = "cai_xanh" | "ngo" | "cai_cuc" | "rau_muong" | "xa_lach";

export interface WeatherValue {
  target: string; raw_value: number; corrected_value: number; unit: string;
  valid_time: string; interval_start: string; interval_end: string; lead_time_hours: number;
  quality_flags: Record<string, unknown>;
}
export interface WeatherContext {
  status: "available" | "partial" | "missing" | "outside_service_area" | "stale";
  coverage: "complete" | "partial" | "none";
  limitations: string[]; requested_start?: string; requested_end?: string; requested_timezone?: string;
  grid_id?: string; grid_latitude?: number; grid_longitude?: number;
  distance_km?: number; forecast_run_id?: string; run_time?: string; model_version?: string;
  source?: string; values: WeatherValue[];
}
export interface HourlyWeatherPoint {
  valid_time: string;
  precipitation_interval_start: string; precipitation_interval_end: string;
  et0_interval_start: string; et0_interval_end: string;
  radiation_interval_start: string; radiation_interval_end: string;
  temperature_c?: number | null; relative_humidity_percent?: number | null;
  precipitation_mm?: number | null; precipitation_probability_percent?: number | null;
  rain_mm?: number | null; showers_mm?: number | null;
  wind_speed_m_s?: number | null; wind_gust_m_s?: number | null;
  shortwave_radiation_w_m2?: number | null; et0_mm?: number | null;
  vapour_pressure_deficit_kpa?: number | null; cloud_cover_percent?: number | null; weather_code?: number | null;
}
export interface HourlyWeatherInsight {
  kind: "rain_event" | "temperature_extrema" | "wind_peak" | "humidity_vpd" | "radiation_peak" | "et0_daily_total";
  title: string; summary: string; interval_start?: string; interval_end?: string;
  values: Record<string, string | number | null>;
}
export interface HourlyWeatherContext {
  status: "available" | "partial" | "missing" | "stale" | "unavailable";
  provider: "open_meteo"; provider_url: string; attribution: string;
  requested_latitude: number; requested_longitude: number; provider_latitude?: number; provider_longitude?: number;
  timezone: string; fetched_at?: string; expires_at?: string; hours_requested: number;
  cache_status: "fresh" | "cached" | "stale" | "miss" | "unavailable";
  points: HourlyWeatherPoint[]; insights: HourlyWeatherInsight[]; missing_variables: string[]; limitations: string[];
}
export interface WeatherResolutionSegment {
  start: string; end: string; primary_source: "open_meteo_hourly" | "ecmwf_open_data_mos";
  resolution_hours: number; allowed_use: string; prohibited_use: string;
}
export interface WeatherOverlapComparison {
  interval_start: string; interval_end: string; expected_hourly_points: number; available_hourly_points: number;
  status: "complete" | "incomplete"; hourly_precipitation_mm?: number | null; mos_precipitation_mm?: number | null;
  precipitation_delta_mm?: number | null; hourly_ssr_j_m2?: number | null; mos_ssr_j_m2?: number | null;
  ssr_delta_j_m2?: number | null; hourly_temperature_c?: number | null; mos_temperature_c?: number | null;
  temperature_delta_c?: number | null; hourly_wind_speed_m_s?: number | null; mos_wind_speed_m_s?: number | null;
  wind_speed_delta_m_s?: number | null; not_comparable_targets: string[];
}
export interface WeatherResolutionContext {
  status: "available" | "partial" | "unavailable"; strategy: "hourly_near_term_mos_medium_term";
  hourly_until?: string | null; mos_until?: string | null; segments: WeatherResolutionSegment[];
  overlap_comparisons: WeatherOverlapComparison[]; limitations: string[];
}
export interface WeatherOverview { mos: WeatherContext; hourly: HourlyWeatherContext; resolution: WeatherResolutionContext; limitations: string[]; }
export interface LocationCandidate {
  display_name: string;
  latitude: number;
  longitude: number;
}
export interface LocationSearchResponse { items: LocationCandidate[]; attribution: string; }
export interface SavedGardenLocation {
  label: string;
  latitude: number;
  longitude: number;
}
export interface UserProfile {
  user_id: string;
  full_name: string;
  email: string;
  location: SavedGardenLocation | null;
  created_at: string;
  session_expires_at?: string | null;
}
export interface UserRegistration {
  full_name: string;
  email: string;
  password: string;
  location?: SavedGardenLocation;
}
export interface UserProfileUpdate {
  location?: SavedGardenLocation | null;
  clear_location?: boolean;
}
export interface AdminUser {
  user_id: string;
  full_name: string;
  email: string;
  location_label: string | null;
  latitude: number | null;
  longitude: number | null;
  created_at: string;
  disabled_at: string | null;
}
export interface AdminUserList {
  items: AdminUser[];
  total: number;
  limit: number;
  offset: number;
}
export interface SourceCitation {
  source_id: string; document_id: string; chunk_id: string; title: string;
  source_ids?: string[]; chunk_ids?: string[];
  source_org?: string; source_url?: string; document_url?: string; published_date?: string; page_or_section?: string; locator?: Record<string, unknown>; score?: number | null;
  verification_status?: string; review_status?: string;
}
export type AdvisoryUsageMode = "reference" | "published";
export interface AdvisorySource {
  quote?: string; conditions?: string[]; restrictions?: string[];
  title?: string; source_title?: string; source_org?: string | null; organization?: string | null;
  source_url?: string | null; source_id?: string; evidence_id?: string; source_version_id?: string;
  locator?: Record<string, unknown> | null; page_or_section?: string | null;
  verification_status?: string | null; review_status?: string | null;
}
export interface AdvisorySections {
  concise?: boolean;
  presentation?: "source_bound_analysis" | "weather_values";
  main_answer: string; reasons: string[]; steps: string[]; notes: string[]; sources: AdvisorySource[];
  conditional_references?: string[]; reference_label?: string | null;
}
export interface ChatLocationContext {
  label?: string; latitude: number; longitude: number; grid_latitude?: number; grid_longitude?: number; distance_km?: number;
}
export interface RequestedPeriod {
  label?: string; start?: string; end?: string; timezone?: string;
}
export interface WeatherEvidence {
  kind: "temperature" | "humidity" | "precipitation" | "wind" | "radiation";
  evidence_id: string; target?: string; label: string; availability: "available" | "missing"; value?: number; unit?: string; display_value?: string;
  raw_value?: number; corrected_value?: number; origin?: "corrected_model" | "derived_from_corrected_model"; calculation?: string;
  valid_time?: string; interval_start?: string; interval_end?: string; overlap_start?: string; overlap_end?: string; overlap_fraction?: number;
  coverage: "instant" | "full_interval" | "partial_interval" | "missing"; interpretation?: string;
}
export interface ForecastProvenance { source: string; issued_at?: string; correction_model_version?: string; }
export interface ConditionalAction {
  condition: string; action: string; reason: string; practical_check: string; source_ids: string[];
}
export interface CropImplication { text: string; source_ids: string[]; }
export interface ReferenceComparisonResult {
  fact_id: string; evidence_id: string; weather_kind: string; observed_value: number;
  reference_min: number; reference_max: number; unit: string;
  relation: "below_reference" | "within_reference" | "above_reference";
  source_ids: string[]; disclaimer: string;
}
export interface EvidenceBackedRiskResult {
  fact_id: string; evidence_id: string; weather_kind: string; observed_value: number;
  operator: string; comparison_value: number; source_ids: string[];
}
export interface DecisionAssessment {
  basis: "evidence_backed_risk" | "source_supported_action" | "reference_comparison" | "general_reference" | "weather_only" | "knowledge_unavailable";
  summary: string; reference_comparisons: ReferenceComparisonResult[];
  evidence_backed_risks: EvidenceBackedRiskResult[];
}
export interface DashboardTimeWindow {
  start: string;
  end: string;
  label?: string;
  timezone?: string;
}
export interface ChatRequest {
  question: string; crop?: CropId; crop_age_days?: number;
  crop_start_date?: string;
  planting_method?: "direct_sowing" | "transplant" | "cutting";
  variety?: string;
  production_goal?: "leaf" | "seed";
  observed_true_leaves?: number;
  observed_height_cm?: number;
  rag_version?: "v1" | "v2"; production_system?: string; age_basis?: string;
  growth_stage?: string;
  location_label?: string; latitude?: number; longitude?: number; conversation_id?: string;
  dashboard_window?: DashboardTimeWindow;
  weather_mode?: "current" | "open_meteo" | "ai_retrospective" | "ai_experimental" | "ai_era5";
  weather_snapshot_at?: string;
  weather_run_id?: string;
  advisory_usage_mode?: AdvisoryUsageMode;
}
export interface ChatResponse {
  research_weather?: { mode: string; agronomic_use_allowed: boolean; error?: string; [key: string]: unknown } | null;
  advisory_analysis?: {
    crop: CropId; age: { days?: number; basis: string };
    weather_window: { start: string; end: string; label: string; timezone: string; end_exclusive: boolean };
    hourly_intervals: AdvisoryHourlyInterval[]; expected_intervals: number; complete_rain_intervals: number;
    comparisons: Record<string, unknown>[];
  } | null;
  conversation_id: string; trace_id?: string; status: "answered" | "needs_clarification" | "unavailable"; answer: string;
  knowledge_version?: "v1" | "v2"; knowledge_release_id?: string;
  advisory_mode?: AdvisoryUsageMode | "preview"; reference_label?: string | null; advisory_sections?: AdvisorySections | null;
  crop?: CropId;
  summary: string; weather_narrative?: string; crop_implication?: CropImplication; decision?: DecisionAssessment; requested_period?: RequestedPeriod; weather_evidence: WeatherEvidence[]; weather_source?: ForecastProvenance; conditional_actions: ConditionalAction[];
  limitations: string[]; follow_up_question?: string; missing_information: string[];
  time_start?: string; time_end?: string; time_label?: string; location?: ChatLocationContext; weather: WeatherContext; hourly_weather?: HourlyWeatherContext; weather_resolution?: WeatherResolutionContext; sources: SourceCitation[];
  agronomic_advisory?: {
    status: string;
    crop_profile?: { crop_id: string; name_vi?: string; scientific_name?: string };
    growth_stage?: { status: string; stage_code?: string | null; stage_name_vi?: string; age_interval?: { min: number; max: number; basis: string } | null; morphological_indicators?: string[]; note?: string };
    environment_requirements?: { requirement_id: string; metric: string; value_min?: number | null; value_max?: number | null; unit: string; scope: string; evidence_id: string }[];
    weather_comparisons?: { requirement_id: string; status: string; metric: string; observed_value: number; reference_min?: number | null; reference_max?: number | null; unit: string; scope: string }[];
    water_assessment?: { status: string; irrigation_required?: boolean | null; complete_hourly_rain_mm?: number | null; note: string };
    care_recommendations?: { action_code: string; title_vi: string; reason: string; decision_status: string; evidence_ids: string[] }[];
    evidence?: { evidence_id: string; title: string; source_url: string; locator: Record<string, unknown> }[];
    limitations?: string[];
  };
}
export interface AdvisoryHourlyInterval {
  start_time: string; end_time: string; local_date: string; label: string; instant_at: string;
  temperature: number | null; relative_humidity: number | null; precipitation_mm: number | null;
  precipitation_probability: number | null; wind_speed: number | null; radiation: number | null;
  et0_mm: number | null; source: string; missing_fields: string[]; quality: string;
}
export interface DocumentRecord {
  document_id: string; title: string; source_org?: string; source_url?: string; published_date?: string;
  downloaded_at: string; status: string; version: number; crop_tags: string[]; knowledge_group?: string;
  geography?: string; ingestion_error?: string;
}
export interface ConversationSummary { conversation_id: string; title?: string; created_at: string; updated_at: string; }
export interface ConversationDetail extends ConversationSummary { messages: { message_id: string; role: string; content: string; created_at: string; metadata: Record<string, unknown> }[]; }

export type AdminOperationType = "weather_update" | "weather_reprocess" | "rag_sync" | "rag_verify" | "model_verify" | "model_register" | "model_prepare" | "model_promote" | "model_rollback";
export interface AdminOperation {
  operation_id: string; operation_type: string; status: string; payload: Record<string, unknown>;
  progress: Record<string, unknown>; result?: Record<string, unknown>; error_message?: string;
  actor: string; created_at: string; started_at?: string; completed_at?: string;
}
export interface AdminOverview {
  api: Record<string, unknown>; weather: Record<string, unknown>; rag: Record<string, unknown>;
  model: Record<string, unknown>; monitoring: Record<string, unknown>; recent_operations: AdminOperation[];
}
export interface AdminSession { username: string; expires_at: string; }
export interface ObjectReference { kind: string; count: number; latest_path?: string | null; }
export interface StorageSummary {
  status: string; bucket: string; checked_at: string; detail?: string;
  inventory_scope: string; console_url?: string; references: ObjectReference[];
}
export interface MlopsSummary {
  status: string; checked_at: string; detail?: string; configured_release?: string;
  manifest_version?: string; artifact_status?: string; runtime_source?: string;
  registry_mode?: string; mlflow_url?: string; last_release_operation?: AdminOperation | null;
}
export interface AdminMonitoring {
  status: string; checked_at: string; backend: Record<string, unknown>;
  prometheus: Record<string, unknown>; metrics: Record<string, unknown>;
  weather: Record<string, unknown>; rag: Record<string, unknown>; storage?: StorageSummary; mlops?: MlopsSummary;
  jobs: Record<string, unknown>; links: Record<string, string>;
}
export type DashboardWindow = "15m" | "1h" | "6h" | "24h";
export interface DashboardPoint { at: string; value: number | null; }
export interface DashboardSeries { name: string; labels: Record<string, string>; points: DashboardPoint[]; }
export interface DashboardChart { key: "throughput" | "http_status" | "latency" | "stage" | "cpu" | "memory" | "host_cpu" | "host_memory" | "host_network" | "host_disk" | "container_cpu" | "container_memory" | "rag_candidates" | "provider_errors" | "provider_latency"; series: DashboardSeries[]; }
export interface MonitoringContainer {
  name: string; service: string; state: string; health: string; started_at?: string; exit_code?: number; restarts?: number;
  cpu_percent?: number | null; memory_bytes?: number | null; memory_limit_bytes?: number | null; pids?: number | null;
  network_rx_bytes?: number | null; network_tx_bytes?: number | null; block_read_bytes?: number | null; block_write_bytes?: number | null;
}
export interface MonitoringInfrastructure {
  status: string; checked_at?: string; age_seconds?: number;
  host?: { status?: string; checked_at?: string; platform?: string; cpu_percent?: number; cpu_count?: number; memory_total_bytes?: number; memory_available_bytes?: number; memory_used_percent?: number; uptime_seconds?: number;
    volumes?: { volume: string; total_bytes: number; free_bytes: number; used_percent: number }[] };
  docker?: { status?: string; checked_at?: string; containers?: MonitoringContainer[] };
  workers?: { worker: string; state: string; heartbeat_at?: string | null; age_seconds?: number | null; phase?: string | null; operation?: string | null }[];
  training_jobs?: { job_id: string; status: string; phase?: string; created_at?: string; started_at?: string }[];
}
export interface DashboardService { id: string; status: string; detail: string; checked_at: string; }
export interface DashboardLogEntry { timestamp_ns: string; at: string; service: string; stream?: string; message: string; }
export interface AdminDashboard {
  generated_at: string;
  window: { key: DashboardWindow; start: string; end: string; step_seconds: number };
  prometheus: { status: string; checked_at?: string; detail?: string; query_errors?: string[] };
  summary: {
    requests?: number | null; request_rate_per_second?: number | null; errors_5xx?: number | null;
    error_rate_5xx?: number | null; p50_seconds?: number | null; p95_seconds?: number | null;
    jobs_active: number; jobs_failed: number;
    all_requests?: number | null; active_requests?: number | null;
    api_cpu_cores?: number | null; api_memory_mib?: number | null; api_uptime_seconds?: number | null;
    chat_requests?: number | null; weather_requests?: number | null; rag_queries?: number | null; rag_empty?: number | null;
    provider_attempts?: number | null; provider_errors?: number | null; provider_cancelled?: number | null; rag_candidate_mean?: number | null; rag_selected_mean?: number | null;
  };
  charts: DashboardChart[]; services: DashboardService[];
  traffic_scope?: string; resource_scope?: string;
  infrastructure?: MonitoringInfrastructure;
  operations_queue?: { queued: number; running: number; completed: number; failed: number;
    active: MonitoringOperation[]; recent: MonitoringOperation[] };
  breakdowns?: Record<string, { labels: Record<string,string>; value: number | null }[]>;
  endpoints?: { method: string; route: string; count?: number | null; errors?: number | null; mean_seconds?: number | null; p95_seconds?: number | null }[];
  surface?: { status: string; forecast?: { status?: string; issue_time?: string; age_hours?: number; run_id?: string }; era5_days?: number; era5_latest_day?: string;
    watcher?: { status?: string; heartbeat_at?: string };
    jobs?: { job: string; status?: string; work_state?: string; started_at?: string; finished_at?: string; seconds?: number; reason?: string; error_type?: string; result_status?: string }[] };
  weather: { latest_run?: Record<string, unknown>; freshness_hours?: number | null; jobs: Record<string, number> };
  rag: { documents_by_status: Record<string, number>; documents_by_scope: Record<string, number>; consistency: Record<string, unknown> };
  storage?: StorageSummary; mlops?: MlopsSummary;
  recent_operations: AdminOperation[];
  alerts: { name: string; severity: string; labels: Record<string, string> }[];
  links: Record<string, string>;
}
export interface MonitoringOperation { operation_id: string; operation_type: string; status: string; created_at: string; started_at?: string | null; completed_at?: string | null; elapsed_seconds?: number | null; phase?: string; }
export interface AdminLogs { status: string; checked_at: string; detail?: string; items: DashboardLogEntry[]; next_before_ns?: string | null; }
export interface AdminWeather { latest_run?: Record<string, unknown>; freshness_hours?: number; jobs: Record<string, unknown>[]; }
export interface WeatherTrainingJob {
  job_id: string; mode: "fine_tune" | "retrain"; status: string; phase: string;
  created_at: string; started_at?: string; finished_at?: string; error?: string;
  progress?: { epoch: number; train_loss: number; validation_scaled_mae: number };
  selection?: WeatherTrainingPlan;
  result?: { best_epoch: number; baseline_scaled_mae: number; candidate_scaled_mae: number; automatic_promotion: false;
    evaluation_cohort_id?: string | null; assessment?: WeatherTrainingAssessment | null };
}
export interface WeatherTrainingPlan {
  selection_id: string; start_day: string | null; end_day: string | null; days: number; states: number; values: number;
  mature_origins: number; missing_days_between: number; ready: boolean; reasons: string[];
  minimum_contiguous_days: number; replay_limit: number;
  training_parameters: { epochs: number; threads: number; timeout_seconds: number; device: "cpu" };
  splits: Record<"train" | "validation" | "test", { count: number; first_day: string | null; last_day: string | null }>;
  evaluation: { cohort_id: string; frozen_on_submit: true; purge_hours: number; selection_metric: string;
    comparison_metric: string; baseline: string; scope: string; different_window_is_different_cohort: true };
}
export interface WeatherTrainingAssessment {
  cohort_id?: string | null; comparison_status: "BETTER" | "NOT_BETTER";
  relative_mae_change: number | null; baseline_scaled_mae: number; candidate_scaled_mae: number;
  checks: { id: string; label: string; status: "PASS" | "FAIL" | "NOT_EVALUATED" }[];
  metrics: { target: string; unit: string; mae: { baseline: number; candidate: number };
    rmse: { baseline: number; candidate: number }; bias: { baseline: number; candidate: number } }[];
  promotion_allowed: false; promotion_reason: string;
}
export interface WeatherLearning {
  at_utc: string;
  inventory: { total_states: number; overlap_states: number };
  historical: { first_day: string | null; last_day: string | null; states: number };
  daily: {
    first_day: string | null; last_day: string | null; complete_days: number;
    missing_days_between: number; editions: Record<string, number>; last_download_at: string | null;
    collection_start_day: string | null; latest_advertised_day: string | null;
    job_status: string; work_state?: string; pending_since?: string; last_checked_at?: string;
    watcher_heartbeat_at?: string;
  };
  training: { ready: boolean; reasons: string[]; mature_origins: number;
    split_counts: Record<"train" | "validation" | "test", number>; worker_online: boolean;
    worker_heartbeat_at?: string; automatic_promotion: false; evaluation_scope: string };
  jobs: WeatherTrainingJob[];
  plan: WeatherTrainingPlan;
  release_policy: { automatic_training: false; automatic_promotion: false; approval: "manual"; baseline: string;
    criteria: { id: string; label: string }[]; replacement: string; current_capability: "local_candidate_only" };
}
export interface AdminRag {
  documents_by_status: Record<string, number>; documents_by_scope: Record<string, number>;
  active_vectors?: number; latest_sync?: AdminOperation; consistency: Record<string, unknown>;
}
export interface AdminRagV2Evidence {
  evidence_id: string; source_id: string; title: string; source_url: string; crop_id: string; production_system: string;
  age_basis?: string; age_min_days?: number; age_max_days?: number; stage_code?: string; statement: string; locator: Record<string, unknown>;
}
export interface AdminRagV2Fact {
  fact_id: string; crop_id: string; production_system: string; fact_type: string;
  age_basis?: string; age_min_days?: number; age_max_days?: number; fact_scope: "AGE_SPECIFIC" | "STAGE_SPECIFIC" | "CROP_GENERAL"; stage_code?: string;
}
export interface AdminRagV2FactReview extends AdminRagV2Fact {
  source_id: string; title: string; source_url: string; statement: string; locator: Record<string, unknown>;
  fact_payload: Record<string, unknown>; evidence_review_status: string;
  review_recommendation?: { proposed_decision: "APPROVE" | "REJECT" | "NEEDS_MORE_EVIDENCE"; reason: string; weather_usefulness: string } | null;
}
export interface AdminRagV2 {
  enabled: boolean; write_enabled: boolean; collection: string; storage_prefix: string; release_id: string;
  allowed_crops: string[]; sources_by_status: Record<string, number>; evidence_by_status: Record<string, number>; facts_by_status: Record<string, number>;
  review_queue: Record<string, unknown>[]; evidence_queue: AdminRagV2Evidence[]; fact_draft_queue: AdminRagV2Evidence[];
  fact_review_queue: AdminRagV2FactReview[]; publish_queue: AdminRagV2Fact[];
  latest_run?: Record<string, unknown> | null;
}
export interface CuratedReviewDecision { decision: string; reviewer: string; timestamp: string; reason: string; applicability?: string; proof_reference?: string }
export interface CuratedSourceReview {
  source_id: string; title: string; url: string; organization?: string | null; crop_id: string;
  license_notes?: string | null; rights_review: CuratedReviewDecision | null;
  rights_inspection?: { observation: string; proof_url: string; checked_at: string; status: string } | null;
  rights_verified: boolean; fact_count: number;
}
export interface CuratedFactReview {
  fact_id: string; evidence_id: string; source_id: string; source_title: string; source_url: string;
  crop_id: string; crop_name: string; production_system: string; fact_type: string;
  statement: string; main_content: string; applicability: string; limitations: string;
  selection_reason: string; locator: Record<string, unknown>; fact_payload: Record<string, unknown>;
  age_basis?: string | null; age_min_days?: number | null; age_max_days?: number | null;
  source_reuse_rights_verified: boolean; source_rights_review: CuratedReviewDecision | null;
  project_review: CuratedReviewDecision | null;
  release_eligible: boolean;
}
export interface CuratedReviewInventory {
  release_id: string; active_release_id: string; sources: CuratedSourceReview[];
  facts: CuratedFactReview[]; ready_fact_count: number;
}
export interface AdminAgronomyInventory {
  release_id: string;
  evidence: { evidence_id: string; crop_id: string; production_system: string; statement: string;
    locator: Record<string, unknown>; review_status: string; source_version_id: string;
    source_title: string; source_url: string;
    facts: { fact_id: string; fact_type: string; review_status: string; fact_payload: Record<string, unknown> }[] }[];
  crops: {
    crop_id: string; name_vi: string; scientific_name: string; cultivation_systems: string[]; varieties: string[];
    stages: { stage_id: string; stage_code: string; stage_name_vi: string; record_kind?: "HARVEST_WINDOW" | "STAGE_INTERVAL"; uncertainty?: string | null; age_basis?: string; age_min_day?: number; age_max_day?: number; review_status: string; evidence_id?: string }[];
    requirements: { requirement_id: string; stage_id?: string; metric: string; value_min?: number; value_max?: number; unit: string; statistic: string; temporal_basis: string; review_status: string; evidence_id?: string }[];
    practices: { practice_id: string; stage_id?: string; practice_type: string; recommended_action: string; review_status: string; evidence_id?: string }[];
  }[];
}
export interface AdminTrace {
  trace_id: string; forecast_run_id?: string; model_version?: string; llm_model?: string; prompt_version: string;
  document_chunk_count: number; document_chunk_ids?: string[]; error?: string; created_at: string;
  request_normalized?: Record<string, unknown>; weather_context?: Record<string, unknown>;
  execution?: Record<string, unknown>;
}
export interface CustomerExperience {
  checked_at: string;
  user: { user_id: string; full_name: string; email: string; disabled_at?: string | null } | null;
  chat_24h: { total: number; failed: number };
  api_errors: { status: string; window: "1h"; flows: { account: number; weather: number; chat: number } | null; detail?: string };
  recent_traces: { trace_id: string; user_id: string; user_email: string; created_at: string; status: "completed" | "failed"; error?: string | null }[];
}
