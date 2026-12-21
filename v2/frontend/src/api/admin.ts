import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { ResearchBasketReturn, ResearchBasketStock, ResearchEventReviewSummary, ResearchEventSummary, ResearchObservationPoint, ResearchReviewRule } from './research';

export type AuditMode = 'fast' | 'full';

export interface HealthResponse {
  ok: boolean;
  service: string;
  version: string;
  timestamp: string;
}

export interface PersonalDelivery {
  id: string; version: string; status: 'delivered' | 'delivery_failed'; collected: boolean;
  error?: string; receipt?: {path:string; sha256:string; duplicate:boolean};
}

export interface AuditItem {
  category: string;
  provider: string;
  endpoint: string | null;
  status: string;
  latest_date: string | null;
  row_count: number | null;
  latency_ms: number | null;
  source_score: number;
  recommendation: string;
  error_type: string | null;
  error_message: string | null;
}

export interface AuditJob {
  job_id: string;
  mode: AuditMode;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  requested_at: string;
  started_at: string | null;
  finished_at: string | null;
  run_id: string | null;
  output_dir: string | null;
  summary: {
    item_count?: number;
    mode?: string;
    by_status?: Record<string, number>;
    by_category?: Record<string, number>;
  };
  error_message: string | null;
}

export interface SystemSectorDailyQuality {
  trade_date: string | null;
  sector_source_id?: string | null;
  expected_sector_count: number;
  raw_sector_count: number;
  canonical_sector_count: number;
  metric_sector_count?: number;
  confirmed_empty_count?: number;
  resolved_sector_count: number;
  missing_sector_count: number;
  coverage_pct: number;
  status: string;
  missing_sectors?: Array<{
    sector_type: string;
    sector_code: string;
    sector_name: string;
  }>;
  missing_sectors_truncated?: boolean;
  policy?: Record<string, unknown>;
  sources?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface HistoricalTableQuality {
  table_key?: string;
  row_count: number;
  stock_count?: number;
  entity_count?: number | null;
  coverage_dimension?: string;
  covered_date_count?: number | null;
  expected_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates?: string[];
  missing_dates_truncated?: boolean;
  calendar_expected_date_count?: number | null;
  applicable_date_count?: number | null;
  not_applicable_date_count?: number | null;
  not_applicable_dates?: string[];
  not_applicable_dates_truncated?: boolean;
  date_scope_note?: string | null;
  observed_date_count?: number;
  start_date?: string | null;
  end_date?: string | null;
  scope_key?: string;
  calendar_available?: boolean;
  calendar_status?: string;
  calendar_source_count?: number;
  coverage_pct?: number | null;
  coverage_status?: string;
  min_business_date?: string | null;
  max_business_date?: string | null;
  latest_business_date?: string | null;
  latest_ingested_at?: string | null;
  latest_update_at?: string | null;
  min_trade_date?: string | null;
  min_list_date?: string | null;
  max_list_date?: string | null;
  min_report_period?: string | null;
  max_report_period?: string | null;
  min_event_date?: string | null;
  min_snapshot_date?: string | null;
  max_snapshot_date?: string | null;
  max_event_date?: string | null;
  max_trade_date?: string | null;
  latest_fetched_at?: string | null;
  latest_created_at?: string | null;
  latest_updated_at?: string | null;
  score_json_valid_count?: number;
  score_json_invalid_count?: number;
  mapping_present_count?: number;
  mapping_missing_count?: number;
  mapping_coverage_pct?: number | null;
  latest_mapping_present_count?: number;
  latest_mapping_missing_count?: number;
  latest_mapping_row_count?: number;
  latest_mapping_coverage_pct?: number | null;
  mapping_quality_status?: string;
  latest_mapping_quality_status?: string;
  source_count?: number;
  date_count?: number;
  report_count?: number;
  snapshot_type_count?: number;
  theme_count?: number;
  sector_count?: number;
  missing_amount_count?: number;
  missing_amount_rate?: number;
  missing_volume_count?: number;
  missing_volume_rate?: number;
  amount_status?: 'available' | 'missing' | 'not_provided_by_source' | string;
  amount_note?: string | null;
  quality_counts?: Record<string, number>;
  quality_review_rows?: Array<Record<string, unknown>>;
  quality_review_row_count?: number;
  quality_review_truncated?: boolean;
  sources?: Array<Record<string, unknown>>;
}

export interface TradeCalendarQuality {
  market: string;
  row_count: number;
  date_count: number;
  source_count: number;
  open_row_count: number;
  open_date_count: number;
  min_trade_date?: string | null;
  max_trade_date?: string | null;
  latest_fetched_at?: string | null;
  calendar_status?: string;
  sources?: Array<Record<string, unknown>>;
  quality_counts?: Array<Record<string, unknown>>;
}

export interface SourceFactCoverage {
  table_key: string;
  label: string;
  data_layer: 'source_fact' | string;
  required_for_daily: boolean;
  source_policy: string;
  coverage_dimension: string;
  coverage_status: string;
  coverage_pct?: number | null;
  start_date?: string | null;
  end_date?: string | null;
  latest_business_date?: string | null;
  latest_ingested_at?: string | null;
  expected_date_count?: number | null;
  covered_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates?: string[];
  expected_observation_count?: number | null;
  covered_observation_count?: number | null;
  missing_observation_count?: number | null;
  observed_count?: number | null;
  row_count?: number | null;
  source_count?: number | null;
  quality_note?: string | null;
}

export interface SourceFactCoverageSummary {
  status: string;
  count: number;
  required_count: number;
  required_passed_count: number;
  required_incomplete_count: number;
  optional_incomplete_count: number;
}

export interface HistoryQualityCoverage {
  market: string;
  start_date?: string | null;
  end_date?: string | null;
  tables: HistoricalTableQuality[];
  calendar: TradeCalendarQuality;
  source_facts?: SourceFactCoverage[];
  source_fact_summary?: SourceFactCoverageSummary;
  official_scope?: {
    market: string;
    configured_start_date: string;
    start_date?: string | null;
    end_date?: string | null;
    calendar_status?: string;
    calendar_available: boolean;
    expected_date_count: number;
  };
}

export interface UniverseCoverageRule {
  rule_id: string;
  rule_version: string;
  snapshot_count: number;
  covered_date_count: number;
  missing_date_count: number;
  missing_dates: string[];
  latest_as_of_date?: string | null;
  latest_built_at?: string | null;
  latest_quality_status?: string | null;
}

export interface UniverseCoverage {
  market: string;
  rule_id?: string | null;
  rule_version?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  calendar: TradeCalendarQuality;
  master: {
    row_count: number;
    stock_count: number;
    source_count: number;
    min_list_date?: string | null;
    max_list_date?: string | null;
    latest_fetched_at?: string | null;
    latest_updated_at?: string | null;
    missing_name_count: number;
    st_count: number;
    missing_name_rate: number;
    quality_counts: Array<Record<string, unknown>>;
  };
  snapshot_count: number;
  covered_date_count: number;
  expected_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates: string[];
  latest_as_of_date?: string | null;
  latest_built_at?: string | null;
  snapshots: Array<Record<string, unknown>>;
  backtest_snapshots?: Array<Record<string, unknown>>;
  by_rule: UniverseCoverageRule[];
  coverage_status: string;
}

export interface UniverseScope {
  status: string;
  universe_snapshot_id: string | null;
  snapshot: Record<string, unknown> | null;
  is_strict: boolean;
}

export interface HistoricalJob {
  job_id: string;
  job_type: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  per_stock_limit: number;
  batch_size: number;
  max_retries: number;
  total_count: number;
  processed_count: number;
  success_count: number;
  failed_count: number;
  rows_written: number;
  universe_snapshot_id?: string | null;
  job_context?: Record<string, unknown>;
  symbols_count?: number;
  failed_symbols_count?: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface CoverageGapJob {
  job_id: string;
  job_type: string;
  table_key: string;
  market: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  scope: Record<string, unknown>;
  missing_dates: string[];
  total_count: number;
  processed_count: number;
  success_count: number;
  failed_count: number;
  rows_written: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface PipelineRun {
  owner_observation?: 'alive' | 'dead' | 'unknown';
  observation_notice?: string | null;
  run_id: string;
  run_type: string;
  status: string;
  repair_reused?: boolean;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  task_names: string[];
  config: Record<string, unknown>;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface SchedulerRuntime {
  runtime_id: string;
  enabled: boolean;
  active: boolean;
  mode: string;
  timezone: string;
  recommended_time: string;
  poll_seconds: number;
  started_at?: string | null;
  stopped_at?: string | null;
  last_tick_at?: string | null;
  last_run_id?: string | null;
  next_run_at?: string | null;
  last_error?: string | null;
}

export interface SchedulerStatusData {
  mode: string;
  rules: Array<Record<string, unknown>>;
  active_run: PipelineRun | null;
  latest_run: PipelineRun | null;
  runtime?: SchedulerRuntime;
}

export interface FinancialCoverageDetail {
  stock_code: string;
  stock_name?: string | null;
  report_period: string;
  period_type?: string | null;
  expected_due_date?: string | null;
  announce_date?: string | null;
  source_id?: string | null;
  status: string;
  missing_fields: string[];
  reason?: string | null;
  quality_status?: string | null;
}

export interface FinancialCoverageSummary {
  as_of: string;
  rule_version: string;
  required_fields: string[];
  universe_source: string;
  universe_ready: boolean;
  universe_status: string;
  eligible_stock_count: number;
  applicable_stock_count?: number;
  due_report_period_count: number;
  expected_cell_count: number;
  not_applicable_cell_count?: number;
  fully_excluded_stock_count?: number;
  fully_excluded_stock_codes?: string[];
  usable_cell_count: number;
  raw_expected_cell_count?: number;
  raw_usable_cell_count?: number;
  reported_incomplete_count: number;
  missing_overdue_count: number;
  source_failed_count: number;
  coverage_pct?: number | null;
  effective_coverage_pct: number | null;
  raw_coverage_pct: number | null;
  field_completeness_pct?: number | null;
  raw_field_completeness_pct?: number | null;
  confirmed_exception_field_count?: number;
  confirmed_exception_cell_count: number;
  confirmed_exception_stock_codes: string[];
  unresolved_gap_count: number;
  raw_unresolved_gap_count?: number;
  gap_stock_count?: number;
  latest_announce_date?: string | null;
  latest_fetched_at?: string | null;
  detail_count: number;
  details: FinancialCoverageDetail[];
  details_truncated: boolean;
  coverage_status: string;
  quality_note?: string;
  report_periods: Array<Record<string, unknown>>;
}

export interface DataExceptionCase {
  case_id: string;
  fingerprint: string;
  object_type: string;
  object_key: string;
  exception_type: string;
  availability_state: string;
  resolution_state: string;
  impact_scope: string;
  blocking: boolean;
  retryable: boolean;
  scope: Record<string, unknown>;
  evidence_ids: string[];
  source_run_id?: string | null;
  llm_run_id?: string | null;
  detected_at: string;
  last_checked_at: string;
  next_review_at?: string | null;
  resolution_note?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DataExceptionSummary {
  total_count: number;
  blocking_count: number;
  pending_count: number;
  confirmed_count: number;
  resolved_count: number;
  manual_review_count: number;
  system_blocking_count: number;
  non_blocking_count: number;
  active_count?: number;
}

export interface HistoryQualityOverview {
  generated_at: string;
  summary?: {
    table_count: number;
    tables_with_data: number;
    latest_business_date?: string | null;
    latest_update_at?: string | null;
    calendar_status?: string;
    coverage_ready?: boolean;
    missing_date_count?: number | null;
    calendar_latest_date?: string | null;
    calendar_observed_latest_date?: string | null;
    calendar_source_count?: number;
    quality_domain_count?: number;
    quality_domain_passed_count?: number;
    quality_domain_attention_count?: number;
    quality_domain_blocked_count?: number;
    quality_domain_known_exception_count?: number;
    quality_domain_status_counts?: Record<string, number>;
    quality_domain_action_priority_counts?: Record<string, number>;
    quality_domain_data_layer_counts?: Record<string, number>;
    quality_domain_recommended_action_counts?: Record<string, number>;
    quality_domain_repairable_count?: number;
    quality_domain_manual_review_count?: number;
    core_universe_status?: string;
    core_universe_strict_ready?: boolean;
    all_quality_domains_complete?: boolean;
    all_quality_domains_status?: string;
    system_health_status?: string;
    system_blocking_domain_count?: number;
    operational_blocking_domain_count?: number;
    historical_blocking_domain_count?: number;
    known_exception_count?: number;
    exception_case_total_count?: number;
    pending_exception_count?: number;
  };
  tables: {
    stock_basic_v2: HistoricalTableQuality;
    stock_daily_v2: HistoricalTableQuality;
    stock_financial_v2: HistoricalTableQuality;
    sector_daily_v2: HistoricalTableQuality;
    market_breadth_daily_v2: HistoricalTableQuality;
    market_moneyflow_daily_v2: HistoricalTableQuality;
    news_policy_raw_v2: HistoricalTableQuality;
    market_snapshot_daily_v2: HistoricalTableQuality;
    theme_score_snapshot_v2: HistoricalTableQuality;
    theme_stage_snapshot_v2: HistoricalTableQuality;
    chain_opportunity_snapshot_v2: HistoricalTableQuality;
  };
  quality_domains?: QualityDomainStatus[];
  coverage_matrix: HistoryQualityCoverage | null;
  exceptions?: {
    summary: DataExceptionSummary;
    cases: DataExceptionCase[];
  };
  jobs: {
    stock_daily_update: {
      latest: HistoricalJob | null;
      recent: HistoricalJob[];
    };
  };
  financial_coverage?: FinancialCoverageSummary;
  data_source_audit: null | {
    run_id: string;
    started_at: string;
    finished_at?: string | null;
    status: string;
    summary: Record<string, unknown>;
  };
}

export interface DataBrowserColumn {
  name: string;
  type: string;
  required: boolean;
}

export type DataBrowserDbTarget = 'app' | 'market';

export interface DataBrowserDataset {
  dataset: string;
  label: string;
  description: string;
  table: string;
  date_field: string | null;
  entity_field: string;
  category: string;
  db_target?: DataBrowserDbTarget;
  available: boolean;
  columns: DataBrowserColumn[];
  row_count: number;
  min_date: string | null;
  max_date: string | null;
  latest_updated_at: string | null;
}

export interface DataBrowserCatalog {
  db_target?: DataBrowserDbTarget;
  db_label?: string;
  db_exists?: boolean;
  datasets: DataBrowserDataset[];
  dataset_count: number;
  available_count: number;
  read_only: boolean;
  writes_performed?: boolean;
  policy: string;
}

export interface DataBrowserRecords {
  db_target?: DataBrowserDbTarget;
  dataset: string;
  label: string;
  table: string;
  date_field: string | null;
  entity_field: string;
  records: Array<Record<string, unknown>>;
  record_count: number;
  total_count: number;
  offset: number;
  limit: number;
  has_more: boolean;
  filters: {
    db_target?: DataBrowserDbTarget;
    start_date: string | null;
    end_date: string | null;
    domain_id: string | null;
    entity: string | null;
  };
  read_only: boolean;
  writes_performed?: boolean;
}

export interface QualityDomainStatus {
  domain_id: string;
  label: string;
  category: string;
  data_layer?: 'source_fact' | 'board_capability' | 'derived_materialization' | 'low_frequency_extension' | string;
  data_layer_label?: string;
  data_layer_description?: string;
  table_key: string;
  status: string;
  status_reason: string;
  retryable: boolean;
  action_priority?: string | null;
  impact_scope?: string[];
  recommended_action?: string;
  repairable?: boolean;
  blocking_scope?: 'operational' | 'historical_replay' | null;
  blocking_reasons: string[];
  quality_flags: string[];
  row_count: number;
  entity_count?: number | null;
  source_count: number;
  source_ids: string[];
  business_date_label: string;
  rule_note: string;
  source_details: Array<Record<string, unknown>>;
  observed_range: { start?: string | null; end?: string | null };
  expected_range: { start?: string | null; end?: string | null };
  snapshot_id?: string | null;
  latest_business_date?: string | null;
  min_business_date?: string | null;
  max_business_date?: string | null;
  latest_ingested_at?: string | null;
  coverage_pct?: number | null;
  expected_date_count?: number | null;
  covered_date_count?: number | null;
  missing_date_count?: number | null;
  missing_items: string[];
  exception_count?: number;
  exception_cases?: DataExceptionCase[];
}

export interface FactCoverageLayer {
  key: string;
  label: string;
  status: string;
  required_fields: string[];
  stock_count: number;
  observed_stock_count: number;
  covered_stock_count: number;
  coverage_pct: number;
  missing_stock_codes: string[];
  partial_stock_codes: string[];
  source_ids: string[];
}

export interface FactCoverageSummary {
  trade_date: string;
  status: string;
  stock_count: number;
  total_mapped_count: number;
  complete_stock_count: number;
  coverage_pct: number;
  truncated: boolean;
  layers: FactCoverageLayer[];
  incomplete_layers: string[];
  source_policy: string;
}

export interface FactScoreStockRow {
  stock_code: string;
  stock_name?: string | null;
  ok: boolean;
  total_score?: number | null;
  rating?: string | null;
  quality_status?: string | null;
  fact_coverage?: FactCoverageSummary | null;
  missing_items?: string[];
  error?: string | null;
}

export interface FactScoreSummary {
  score_version: string;
  trade_date?: string | null;
  status: string;
  mapped_count: number;
  sample_count: number;
  sample_limit: number;
  scored_count: number;
  complete_coverage_count: number;
  average_score?: number | null;
  median_score?: number | null;
  min_score?: number | null;
  max_score?: number | null;
  scores: FactScoreStockRow[];
  reason: string;
}

export interface TradeConstraintCheck {
  check_id: string;
  label: string;
  status: 'passed' | 'warning' | 'blocked' | 'not_checked';
  observed: unknown;
  expected: unknown;
  rule: string;
  source_field?: string | null;
}

export interface TradeConstraintsData {
  constraint_version: string;
  status: 'passed' | 'partial' | 'blocked';
  is_executable: boolean | null;
  blocking_reasons: string[];
  warning_reasons: string[];
  missing_items: string[];
  not_checked_items: string[];
  checks: TradeConstraintCheck[];
  policy: Record<string, unknown>;
  price_reference: Record<string, unknown>;
  disclaimer: string;
}

export interface EvidenceExplanation {
  score_table_label: string;
  score_record_key: string;
  formula: string;
  evidence_count: number;
  source_count: number;
  source_providers: string[];
  contribution_total: number | null;
  latest_published_at: string | null;
  factor_breakdown: Array<Record<string, unknown>>;
}

export interface ResearchCostSensitivityScenario {
  scenario_id: string;
  slippage_bps_per_side: number;
  total_cost_bps: number;
  total_cost_pct: number;
  net_return_pct?: number | null;
  net_excess_return_pct?: number | null;
  delta_from_gross_pct?: number | null;
  average_net_return_pct?: number | null;
  median_net_return_pct?: number | null;
  average_net_excess_return_pct?: number | null;
  median_net_excess_return_pct?: number | null;
  outperformed_event_count?: number;
  benchmark_win_rate_pct?: number | null;
}

export interface ResearchCostSensitivity {
  version: string;
  read_only?: boolean;
  status: string;
  reason: string;
  gross_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  event_count?: number;
  settled_event_count?: number;
  benchmark_compared_event_count?: number;
  benchmark_coverage_pct?: number;
  policy: {
    commission_bps_per_side: number;
    stamp_duty_bps_sell: number;
    transfer_fee_bps_per_side: number;
    slippage_scenarios_bps_per_side: number[];
    turnover_model: string;
    pricing_mode: string;
  };
  formula: {
    text: string;
    round_trip: boolean;
    benchmark_unchanged: boolean;
    source: string;
  };
  scenarios: ResearchCostSensitivityScenario[];
}

export interface ResearchAttributionStock {
  stock_code?: string;
  stock_name?: string | null;
  weight?: number | null;
  return_pct?: number | null;
  contribution_pct?: number | null;
  max_drawdown_pct?: number | null;
  entry_trade_date?: string | null;
  exit_trade_date?: string | null;
  entry_price?: number | null;
  exit_price?: number | null;
}

export interface ResearchAttribution {
  stocks?: ResearchAttributionStock[];
  top_contributors?: ResearchAttributionStock[];
  top_drags?: ResearchAttributionStock[];
  top1_abs_concentration_pct?: number | null;
}

export interface ResearchReturnCurvePoint {
  day_index: number;
  trade_date: string;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  settled_count?: number;
  stock_count?: number;
}

export interface ResearchExplanationBlock {
  title?: string;
  value?: string;
  detail?: string;
  code?: string;
  severity?: 'positive' | 'negative' | 'warning' | 'neutral' | string;
}

export interface ResearchReturnReview {
  verdict?: string;
  summary?: string;
  coverage_pct?: number;
  method?: string;
  structured?: Record<string, ResearchExplanationBlock>;
  rules?: ResearchReviewRule[];
}

export interface ResearchStatisticalInferenceHorizon {
  version: string;
  read_only?: boolean;
  future_data_used?: boolean;
  horizon_days: number;
  hypothesis: string;
  alternative: string;
  metric: string;
  sample_count: number;
  sample_event_ids: string[];
  sample_origin: string;
  sample_origin_counts: Record<string, number>;
  mean_excess_return_pct?: number | null;
  stddev_excess_return_pct?: number | null;
  standard_error_pct?: number | null;
  t_statistic?: number | null;
  p_value_two_sided?: number | null;
  p_value_holm?: number | null;
  wilcoxon_p_value_two_sided?: number | null;
  alpha: number;
  confidence_interval_lower_pct?: number | null;
  confidence_interval_upper_pct?: number | null;
  confidence_interval_crosses_zero?: boolean | null;
  status: string;
  label: string;
  significance_status: string;
  significance_label: string;
  minimum_test_events: number;
  minimum_reference_events: number;
  reason: string;
  quality_policy?: string | null;
}

export interface ResearchStatisticalInference {
  version: string;
  read_only?: boolean;
  future_data_used?: boolean;
  as_of_date?: string | null;
  method: string;
  robustness_method: string;
  multiple_testing_correction: {
    method: string;
    alpha: number;
    family: string[];
  };
  horizons: Record<string, ResearchStatisticalInferenceHorizon>;
  quality_policy?: string | null;
}

export interface DailyBriefMarketEnvironment {
  snapshot_id: string;
  trade_date: string;
  total_score: number;
  regime_label: string;
  quality_status: string;
  confidence?: number | null;
}

export interface DailyBriefMarketBreadth {
  trade_date: string;
  amount?: number | null;
  amount_unit?: string | null;
  up_count?: number | null;
  down_count?: number | null;
  limit_up_count?: number | null;
  limit_down_count?: number | null;
  broken_board_count?: number | null;
  total_stock_count?: number | null;
  source_id: string;
  quality_status: string;
}

export interface DailyBriefThemeResearchFeedbackHorizon {
  status: string;
  event_count: number;
  settled_event_count: number;
  coverage_pct?: number | null;
  average_excess_return_pct?: number | null;
  benchmark_win_rate_pct?: number | null;
  robustness_status?: string | null;
  robustness_label?: string | null;
}

export interface DailyBriefThemeResearchFeedback {
  version: string;
  status: string;
  label: string;
  reason: string;
  event_count: number;
  before_trade_date?: string | null;
  source_date_range: {
    min_event_date?: string | null;
    max_event_date?: string | null;
  };
  horizons: Record<string, DailyBriefThemeResearchFeedbackHorizon>;
  policy: {
    read_only?: boolean;
    future_data_used?: boolean;
    source_version?: string;
    disclaimer?: string;
  };
}

export interface DailyBriefTheme {
  domain_id: string;
  theme_id: string;
  theme_name: string;
  snapshot_date: string;
  total_score: number;
  rating?: string | null;
  scope_status: string;
  stage_label?: string | null;
  stage_score?: number | null;
  stage_date?: string | null;
  stage_changed: boolean;
  research_feedback?: DailyBriefThemeResearchFeedback;
}

export interface DailyBriefOpportunity {
  domain_id: string;
  node_id: string;
  node_name: string;
  layer?: number | null;
  layer_name?: string | null;
  snapshot_date: string;
  total_score: number;
  rating?: string | null;
  quality_status: string;
  scope_status: string;
}

export interface DailyBriefSignal {
  snapshot_id: string;
  stock_code: string;
  stock_name?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  snapshot_date: string;
  total_score: number;
  action_label: string;
  action_reason?: string | null;
  quality_status?: string | null;
  scope_status: string;
}

export interface DailyBriefThemeChange {
  domain_id?: string | null;
  theme_id: string;
  theme_name: string;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
  stage_label?: string | null;
  previous_stage_label?: string | null;
}

export interface DailyBriefOpportunityChange {
  domain_id?: string | null;
  node_id: string;
  node_name: string;
  layer_name?: string | null;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
}

export interface DailyBriefSignalChange {
  snapshot_id?: string | null;
  stock_code: string;
  stock_name?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
  action_label: string;
  previous_action_label?: string | null;
  action_reason?: string | null;
}

export interface DailyBriefCatalyst {
  event_id: string;
  news_id: string;
  event_date: string;
  event_time?: string | null;
  event_type: string;
  direction: string;
  impact_scope: string;
  impact_score: number;
  freshness_score?: number | null;
  confidence?: number | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  stock_code?: string | null;
  stock_name?: string | null;
  title: string;
  summary?: string | null;
  source?: string | null;
  source_id: string;
  quality_status: string;
}

export interface DailyBriefComparison {
  status: 'comparable' | 'unavailable' | 'partial' | string;
  previous_trade_date?: string | null;
  unavailable_reason?: string | null;
  theme_changes: {
    new: DailyBriefThemeChange[];
    removed: DailyBriefThemeChange[];
    score_up: DailyBriefThemeChange[];
    score_down: DailyBriefThemeChange[];
    stage_changed: DailyBriefThemeChange[];
  };
  opportunity_changes: {
    new: DailyBriefOpportunityChange[];
    removed: DailyBriefOpportunityChange[];
    score_up: DailyBriefOpportunityChange[];
    score_down: DailyBriefOpportunityChange[];
  };
  signal_changes: {
    new: DailyBriefSignalChange[];
    exited: DailyBriefSignalChange[];
    upgraded: DailyBriefSignalChange[];
    downgraded: DailyBriefSignalChange[];
  };
  catalysts: DailyBriefCatalyst[];
}

export interface DailyBriefReviewHintMetric {
  horizon_days: number;
  review_count: number;
  settled_count: number;
  coverage_pct?: number | null;
  average_forward_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_compared_count: number;
  benchmark_win_rate_pct?: number | null;
}

export interface DailyBriefReviewHint {
  status: 'observed' | 'insufficient' | 'no_current_signal' | string;
  scope: {
    domain_id?: string | null;
    theme_ids: string[];
    action_labels: string[];
    before_trade_date: string;
  };
  primary_context: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
  };
  review_row_count: number;
  settled_count: number;
  source_date_range: {
    min_snapshot_date?: string | null;
    max_snapshot_date?: string | null;
  };
  horizon_metrics: DailyBriefReviewHintMetric[];
}

export interface DailyBriefExplanationDriver {
  driver_id: string;
  label: string;
  direction: 'positive' | 'neutral' | 'negative' | 'risk' | string;
  value?: number | null;
  value_label?: string | null;
  source_table: string;
  source_date?: string | null;
  evidence_refs?: Array<{
    source_table?: string | null;
    source_id?: string | null;
    source_date?: string | null;
    fields?: Record<string, unknown>;
  }>;
  fact_score_summary?: FactScoreSummary | null;
  target?: {
    type: string;
    id?: string | null;
    domain_id?: string | null;
  };
  rationale: string;
}

export interface DailyBriefExplanationAction {
  action_id: string;
  label: string;
  target_type: string;
  target_id?: string | null;
  rationale: string;
}

export interface DailyBriefExplanation {
  explanation_version: string;
  trade_date: string;
  status: string;
  verdict: {
    code: 'watch' | 'selective' | 'quiet' | 'blocked' | string;
    label: string;
    severity: 'positive' | 'neutral' | 'negative' | 'blocking' | string;
  };
  summary: string;
  drivers: DailyBriefExplanationDriver[];
  actions: DailyBriefExplanationAction[];
  risk_notes: DailyBriefRiskFlag[];
  source_tables: string[];
}

export interface DailyBriefRiskFlag {
  code: string;
  label: string;
  severity: 'blocking' | 'warning' | string;
}

export interface DailyBriefResearchEvent {
  research_event_id: string;
  event_time: string;
  event_type: string;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  status: string;
  scope_status: string;
  metadata: Record<string, unknown>;
  observation_status?: string;
  observation_points?: ResearchObservationPoint[];
  observation_policy?: Record<string, unknown>;
  review_summary?: ResearchEventReviewSummary;
}

export interface DailyBriefFollowUpObservation {
  research_event_id: string;
  event_date: string;
  domain_id?: string | null;
  theme_id?: string | null;
  theme_name: string;
  horizon_days: number;
  status: 'positive' | 'negative' | 'neutral' | 'insufficient' | string;
  quality_status?: string | null;
  label: string;
  reason: string;
  observed: {
    settled_case_count: number;
    average_excess_return_pct?: number | null;
    win_rate_pct?: number | null;
    source_event_ids: string[];
  };
}

export interface DailyBriefFollowUpObservations {
  version: string;
  status: string;
  as_of_date: string;
  event_count: number;
  point_count: number;
  available_point_count: number;
  rows: DailyBriefFollowUpObservation[];
  policy: {
    read_only?: boolean;
    future_data_used?: boolean;
    settlement_cutoff?: string;
    disclaimer?: string;
  };
}

export interface DailyBriefComment {
  comment_version: string;
  status: 'success' | 'error' | string;
  trade_date: string;
  domain_id?: string | null;
  content?: string;
  sections?: {
    结论?: string;
    主要驱动?: string;
    风险与数据缺口?: string;
    后续观察?: string;
  };
  caption?: string;
  model?: string;
  key_slot?: string;
  selection_reason?: string;
  fallback_used?: boolean;
  input_quality_status: string;
  source_tables: string[];
  source_dates: Record<string, string | null>;
  persisted_at?: string;
  cache_source?: 'database' | string;
}

export interface CreateThemeResearchPayload {
  stock_limit?: number;
  weight_mode?: 'equal';
  event_time?: string | null;
  user_note?: string | null;
  benchmark_symbol?: string | null;
  benchmark_name?: string | null;
  universe_snapshot_id?: string | null;
  horizons?: number[];
  source_context?: Record<string, unknown>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>('/api/v2/health');
}

export function fetchUniverseScope(snapshotId?: string): Promise<ApiResponse<UniverseScope>> {
  const suffix = snapshotId ? '?snapshot_id=' + encodeURIComponent(snapshotId) : '';
  return getJson<ApiResponse<UniverseScope>>('/api/v2/universe/scope' + suffix);
}

export function fetchCoverageGapJobs(limit = 20): Promise<ApiResponse<{ jobs: CoverageGapJob[] }>> {
  return getJson<ApiResponse<{ jobs: CoverageGapJob[] }>>('/api/v2/history/quality/gap-jobs?limit=' + limit);
}

export function createStockDailyJob(payload: {
  symbols: string[];
  startDate?: string;
  endDate?: string;
  perStockLimit?: number;
  batchSize?: number;
  maxRetries?: number;
}): Promise<ApiResponse<HistoricalJob>> {
  return postJson<ApiResponse<HistoricalJob>>('/api/v2/history/jobs/stock-daily', {
    symbols: payload.symbols,
    full_market: false,
    start_date: payload.startDate ?? null,
    end_date: payload.endDate ?? null,
    per_stock_limit: payload.perStockLimit ?? 500,
    batch_size: payload.batchSize ?? 20,
    max_retries: payload.maxRetries ?? 1,
  });
}

export function createFinancialCoverageGapJob(payload: {
  asOf?: string;
  startPeriod?: string;
  endPeriod?: string;
  stockCode?: string;
  stockCodes?: string[];
  maxSymbols?: number;
  maxRetries?: number;
} = {}): Promise<ApiResponse<CoverageGapJob>> {
  return postJson<ApiResponse<CoverageGapJob>>('/api/v2/history/quality/financial-gap-jobs', {
    as_of: payload.asOf ?? null,
    start_period: payload.startPeriod ?? null,
    end_period: payload.endPeriod ?? null,
    stock_code: payload.stockCode ?? null,
    stock_codes: payload.stockCodes ?? [],
    max_symbols: payload.maxSymbols ?? 5000,
    max_retries: payload.maxRetries ?? 1,
  });
}

export function runCoverageGapJob(jobId: string): Promise<ApiResponse<CoverageGapJob>> {
  return postJson<ApiResponse<CoverageGapJob>>('/api/v2/history/quality/gap-jobs/' + jobId + '/run');
}

export function fetchSchedulerStatus(): Promise<ApiResponse<SchedulerStatusData>> {
  return getJson<ApiResponse<SchedulerStatusData>>('/api/v2/scheduler/status');
}

export function fetchStockDailyJob(jobId: string): Promise<ApiResponse<HistoricalJob>> {
  return getJson<ApiResponse<HistoricalJob>>(`/api/v2/history/jobs/stock-daily/${encodeURIComponent(jobId)}`);
}

export function fetchSchedulerRuns(limit = 20): Promise<ApiResponse<{ runs: PipelineRun[]; count: number }>> {
  return getJson<ApiResponse<{ runs: PipelineRun[]; count: number }>>(
    `/api/v2/scheduler/runs?limit=${Math.max(1, Math.min(limit, 100))}`,
  );
}

export interface OverseasFactSeries {
  series_id: string;
  series_name: string;
  category: 'commodity' | 'macro' | string;
  frequency: string;
  value_unit: string;
  source_id: string;
  fields: string[];
  coverage_rule?: string;
}

export interface OverseasFactCatalog {
  series: OverseasFactSeries[];
}

export interface OverseasFactCoverageRow {
  series_id: string;
  series_name?: string;
  source_id?: string;
  coverage_rule?: string;
  expected_date_count: number;
  checked_date_count?: number;
  covered_date_count: number;
  observed_date_count?: number;
  normal_empty_date_count?: number;
  resolved_date_count?: number;
  coverage_pct: number;
  resolution_pct?: number;
  missing_dates: string[];
  normal_empty_dates?: string[];
  partial_dates: string[];
  failed_dates: string[];
  status: string;
}

export interface OverseasFactCoverage {
  start_date: string;
  end_date: string;
  expected_date_count: number;
  coverage_rule?: string;
  status: string;
  by_series: Record<string, OverseasFactCoverageRow>;
}

export interface OverseasFactMetric {
  trade_date: string;
  series_id: string;
  series_name: string;
  source_id: string;
  derived_source_id: string;
  base_value: number;
  change_1d_pct: number | null;
  change_5d_pct: number | null;
  moving_avg_5: number | null;
  moving_avg_20: number | null;
  percentile_60: number | null;
  trend_label: 'uptrend' | 'downtrend' | 'range' | 'insufficient_history' | string;
  lookback_observation_count: number;
  metric_version: string;
  quality_status: string;
  calculation?: Record<string, unknown>;
}

export interface OverseasFactMetrics {
  start_date: string;
  end_date: string;
  metric_version: string;
  status: string;
  row_count: number;
  by_series: Record<string, OverseasFactMetric[]>;
}

export interface OverseasFactContextLink {
  link_id: string;
  trade_date: string;
  series_id: string;
  series_name: string;
  source_id: string;
  target_type: 'domain' | 'theme' | 'chain_node' | string;
  target_id: string;
  relation_type: string;
  mapping_rule_id: string;
  confidence: number;
  metric_version: string;
  quality_status: string;
  linked_at: string;
  evidence?: Record<string, unknown>;
}

export interface OverseasFactContextLinks {
  start_date: string;
  end_date: string;
  linkage_version: string;
  status: string;
  row_count: number;
  links: OverseasFactContextLink[];
}

export interface OverseasFactReplayReadiness {
  readiness_version: string;
  metric_version: string;
  linkage_version: string;
  start_date: string;
  end_date: string;
  as_of_date: string;
  status: string;
  quality_state: string;
  cutoff_applied: boolean;
  future_rows_returned: number;
  metric_rows_in_window: number;
  metric_rows_visible: number;
  metric_rows_excluded_future: number;
  link_rows_in_window: number;
  link_rows_visible: number;
  link_rows_excluded_future: number;
  latest_visible_metric_date: string | null;
  latest_visible_link_date: string | null;
  visible_series: string[];
  visible_targets: string[];
  blocking_reasons: string[];
  consumption_policy: string;
}

export interface PublishedBoardMemberObservation {
  symbol: string;
  name?: string | null;
  trade_date: string;
  status: 'observed' | 'unmatched' | 'not_checked' | string;
  missing_fields: string[];
  daily: {
    open: number | null;
    high: number | null;
    low: number | null;
    close: number | null;
    volume: number | null;
    amount: number | null;
    pct_chg?: number | null;
  } | null;
  mainflow?: {
    main_net_amount: number | null;
    main_net_ratio: number | null;
    mega_net_amount: number | null;
    large_net_amount: number | null;
  } | null;
}

export interface HistoricalScoringLinkageReplayPoint {
  trade_date: string;
  status?: string | null;
  theme_score?: number | null;
  theme_rating?: string | null;
  theme_quality_status?: string | null;
  stage_label?: string | null;
  stage_score?: number | null;
  stage_quality_status?: string | null;
  chain_score?: number | null;
  chain_rating?: string | null;
  chain_quality_status?: string | null;
  version_contract?: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  signal_count?: number;
  action_counts?: Record<string, number>;
  signals?: Array<{
    stock_code?: string | null;
    stock_name?: string | null;
    action_label?: string | null;
    total_score?: number | null;
    quality_status?: string | null;
    status?: string | null;
    missing_components?: string[];
    proxy_factor_ids?: string[];
    theme_score_version?: string | null;
    theme_stage_version?: string | null;
    theme_linkage_status?: string | null;
    trade_signal_version?: string | null;
  }>;
  missing_components?: string[];
  proxy_factor_ids?: string[];
  evidence_count?: number;
}

export interface HistoricalScoringLinkageReplay {
  replay_version: string;
  mode: string;
  start_date: string;
  end_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  version_contract: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  rules: Record<string, unknown>;
  expected_trade_dates: string[];
  expected_date_count: number;
  observed_date_count: number;
  strict_ready_date_count: number;
  blocked_date_count: number;
  partial_date_count: number;
  succeeded_date_count: number;
  strict_ready: boolean;
  status: string;
  blocking_reasons: string[];
  blocked_dates?: string[];
  partial_dates?: string[];
  replay_errors?: Array<Record<string, string>>;
  signal_count: number;
  theme_count: number;
  transition_count: number;
  signal_transition_count: number;
  acceptance: {
    acceptance_version: string;
    status: string;
    checks: Record<string, boolean>;
    blocking_reasons: string[];
    can_materialize_formal: boolean;
    rule: string;
  };
  daily_signal_activity: Array<{
    trade_date: string;
    status?: string | null;
    new_signal_count: number;
    retained_signal_count: number;
    exited_signal_count: number;
    reactivated_signal_count: number;
    action_upgrade_count: number;
    action_downgrade_count: number;
    active_signal_count: number;
    active_theme_count: number;
  }>;
  daily: Array<{
    trade_date: string;
    status?: string | null;
    strict_ready?: boolean;
    blocking_reasons?: string[];
    theme_count?: number;
    signal_count?: number;
    partial_count?: number;
    blocked_count?: number;
    signal_activity?: {
      new_signal_count: number;
      retained_signal_count: number;
      exited_signal_count: number;
      reactivated_signal_count: number;
      action_upgrade_count: number;
      action_downgrade_count: number;
      active_signal_count: number;
      active_theme_count: number;
    };
    layers?: Record<string, Record<string, unknown>>;
    quality_summary?: Record<string, unknown>;
  }>;
  theme_series: Array<{
    theme_id: string;
    theme_name?: string | null;
    point_count: number;
    signal_days: number;
    first_signal_date?: string | null;
    stage_transition_count: number;
    stage_transitions: Array<Record<string, unknown>>;
    score_min?: number | null;
    score_max?: number | null;
    active_signal_count: number;
    new_signal_count: number;
    retained_signal_count: number;
    exited_signal_count: number;
    reactivated_signal_count: number;
    action_upgrade_count: number;
    action_downgrade_count: number;
    signal_transition_count: number;
    signal_lifecycle: Array<{
      stock_code: string;
      stock_name?: string | null;
      first_signal_date?: string | null;
      last_signal_date?: string | null;
      active_days: number;
      current_streak: number;
      reentry_count: number;
      current_action_label?: string | null;
      peak_action_label?: string | null;
      peak_action_rank: number;
      status: string;
    }>;
    points: HistoricalScoringLinkageReplayPoint[];
  }>;
}

export interface HistoricalResearchEventPreview {
  preview_id: string;
  event_type: string;
  domain_id: string;
  universe_snapshot_id: string;
  theme_id: string;
  theme_name?: string | null;
  stock_code: string;
  stock_name?: string | null;
  event_date: string;
  status: 'active' | 'exited' | 'reentered' | string;
  lifecycle: {
    first_signal_date?: string | null;
    last_signal_date?: string | null;
    active_days: number;
    current_streak: number;
    reentry_count: number;
    current_action_label?: string | null;
    peak_action_label?: string | null;
    status: string;
  };
  score_range: {
    theme_score_min?: number | null;
    theme_score_max?: number | null;
  };
  timeline: Array<{
    trade_date: string;
    status?: string | null;
    theme_score?: number | null;
    stage_label?: string | null;
    stage_score?: number | null;
    chain_score?: number | null;
    action_label?: string | null;
    action_score?: number | null;
    quality_status?: string | null;
    missing_components?: string[];
    proxy_factor_ids?: string[];
  }>;
  evidence: {
    source_ids: string[];
    source_mode?: string;
    formal_materialization_confirmed?: boolean;
    materialization_version?: string | null;
    quality_statuses: string[];
    blocking_reasons: string[];
    future_data_used: boolean;
    version_contract?: {
      theme_score_version: string;
      theme_stage_version: string;
      trade_signal_version: string;
      linkage_status: string;
    };
  };
}

export interface HistoricalResearchEventLinkage {
  linkage_version: string;
  status: string;
  mode: string;
  start_date: string;
  end_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  source_mode?: string;
  formal_materialization_confirmed?: boolean;
  materialization_readiness?: Record<string, unknown> | null;
  strict_ready: boolean;
  blocking_reasons: string[];
  writes_performed: boolean;
  future_data_used: boolean;
  version_contract?: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  event_count: number;
  events: HistoricalResearchEventPreview[];
}

export interface HistoricalResearchEventConfirmation {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  preview_id: string;
  recognition_mode?: 'first_signal' | 'lagged' | string;
  recognition_date?: string | null;
  created: boolean;
  already_exists: boolean;
}

export interface HistoricalResearchEventSettlement {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  settled: boolean;
  already_settled: boolean;
  horizons: number[];
}

export interface HistoricalSeedSettlementReadiness {
  future_trade_date_count: number;
  horizons: Record<string, {
    target_date?: string | null;
    ready: boolean;
    covered_stock_count: number;
    stock_count: number;
    benchmark_covered_date_count: number;
    benchmark_ready: boolean;
  }>;
  benchmark_000300_rows: number;
  ready_for_all_standard_horizons: boolean;
}

export interface HistoricalSeedPoint {
  theme_id: string;
  theme_name?: string | null;
  trade_date: string;
  universe_snapshot_id: string;
  universe_snapshot_as_of_date?: string | null;
  universe_scope_date_relation?: 'same_date' | 'fixed_scope' | string;
  scope_status: string;
  theme_score?: number | null;
  theme_rating?: string | null;
  stage_label?: string | null;
  stage_score?: number | null;
  chain_node_id?: string | null;
  chain_node_name?: string | null;
  chain_score?: number | null;
  signal_count: number;
  selected_signals: Array<{
    stock_code: string;
    stock_name?: string | null;
    action_label?: string | null;
    total_score?: number | null;
    snapshot_id?: string | null;
    chain_node_id?: string | null;
    quality_status?: string | null;
  }>;
  settlement?: HistoricalSeedSettlementReadiness;
  source_snapshot_ids: {
    theme_score?: string | null;
    theme_stage?: string | null;
    chain_opportunity?: string | null;
    trade_signal?: Array<string | null>;
  };
}

export interface HistoricalSeedOption {
  seed_type: 'first_valid' | 'confirmation' | 'lagged' | string;
  trigger_date: string;
  label: string;
  settlement: HistoricalSeedSettlementReadiness;
}

export interface HistoricalSeedCandidate {
  candidate_id: string;
  domain_id: string;
  theme_id: string;
  theme_name?: string | null;
  primary_date: string;
  confirmation_date?: string | null;
  lagged_date?: string | null;
  valid_date_count: number;
  valid_dates: HistoricalSeedPoint[];
  seed_options: HistoricalSeedOption[];
  source_mode: string;
  future_data_used: boolean;
}

export interface HistoricalSeedCandidates {
  candidate_version: string;
  domain_id: string;
  start_date: string;
  end_date: string;
  universe_snapshot_id?: string | null;
  scope_policy: string;
  source_mode: string;
  future_data_used: boolean;
  writes_performed: boolean;
  expected_trade_date_count: number;
  scanned_trade_date_count: number;
  eligible_date_count: number;
  candidate_count: number;
  themes_with_candidates: number;
  themes_without_candidates: number;
  scope_by_date: Record<string, string>;
  excluded_dates: Array<{
    trade_date: string;
    reasons: string[];
    universe_snapshot_id?: string | null;
  }>;
  candidates: HistoricalSeedCandidate[];
}

export interface HistoricalSeedCreation {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  seed_type: string;
  trigger_date: string;
  created: boolean;
  already_exists: boolean;
  future_data_used: boolean;
}

export function fetchSchedulerRun(runId: string): Promise<ApiResponse<PipelineRun>> {
  return getJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs/' + runId);
}

export function fetchOverseasFactCatalog(): Promise<ApiResponse<OverseasFactCatalog>> {
  return getJson<ApiResponse<OverseasFactCatalog>>('/api/v2/overseas-facts/catalog');
}

export function fetchOverseasFactCoverage(params: {
  startDate: string;
  endDate: string;
  seriesId?: string;
}): Promise<ApiResponse<OverseasFactCoverage>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.seriesId) query.set('series_id', params.seriesId);
  return getJson<ApiResponse<OverseasFactCoverage>>(`/api/v2/overseas-facts/coverage?${query.toString()}`);
}

export function fetchOverseasFactMetrics(params: {
  startDate: string;
  endDate: string;
  seriesId?: string;
}): Promise<ApiResponse<OverseasFactMetrics>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.seriesId) query.set('series_id', params.seriesId);
  return getJson<ApiResponse<OverseasFactMetrics>>(`/api/v2/overseas-facts/metrics?${query.toString()}`);
}

export function fetchOverseasFactContextLinks(params: {
  startDate: string;
  endDate: string;
}): Promise<ApiResponse<OverseasFactContextLinks>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  return getJson<ApiResponse<OverseasFactContextLinks>>(`/api/v2/overseas-facts/context-links?${query.toString()}`);
}

export function fetchOverseasFactReplayReadiness(params: {
  startDate: string;
  endDate: string;
  asOfDate: string;
}): Promise<ApiResponse<OverseasFactReplayReadiness>> {
  const query = new URLSearchParams({
    start_date: params.startDate,
    end_date: params.endDate,
    as_of_date: params.asOfDate,
  });
  return getJson<ApiResponse<OverseasFactReplayReadiness>>(`/api/v2/overseas-facts/replay-readiness?${query.toString()}`);
}

export function createSchedulerRun(options: {
  fullMarket?: boolean;
  profile?: 'legacy' | 'core_daily' | 'analysis_snapshot' | 'daily_closeout' | 'historical_replay';
  enforceSourceBaseline?: boolean;
  formalMarketBreadthWrite?: boolean;
  tasks?: string[];
  themeDomainIds?: string[];
  themeLimit?: number;
  themeWorkers?: number;
  chainNodeLimit?: number;
  startDate?: string;
  endDate?: string;
  batchSize?: number;
  maxRetries?: number;
  financialAsOf?: string;
  financialStartPeriod?: string;
  financialEndPeriod?: string;
  financialMaxSymbols?: number;
  financialMode?: 'daily_incremental' | 'full_gap_refill';
  universeMarket?: string;
  universeAsOfDate?: string;
  universeDailyDryRun?: boolean;
  choiceSectorAsOfDate?: string;
  choiceSectorDryRun?: boolean;
  choiceSectorMaxRetries?: number;
  universeScanStartDate?: string;
  universeScanEndDate?: string;
  universeScanMaxDates?: number;
  universeScanScope?: 'target_day' | 'rolling_window';
  universeAutoRetry?: boolean;
  universeRetryDryRun?: boolean;
  analysisStockLimit?: number;
  analysisUniverseSnapshotId?: string;
  replayMode?: 'strict' | 'partial';
  replayHorizons?: number[];
} = {}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs', {
    symbols: [],
    full_market: options.fullMarket ?? false,
    start_date: options.startDate ?? null,
    end_date: options.endDate ?? null,
    batch_size: options.batchSize ?? 20,
    max_retries: options.maxRetries ?? 1,
    profile: options.profile ?? 'legacy',
    enforce_source_baseline: options.enforceSourceBaseline ?? false,
    formal_market_breadth_write: options.formalMarketBreadthWrite ?? null,
    theme_domain_ids: options.themeDomainIds ?? [],
    theme_limit: options.themeLimit ?? 100,
    theme_workers: options.themeWorkers ?? 2,
    chain_node_limit: options.chainNodeLimit ?? 200,
    financial_as_of: options.financialAsOf ?? null,
    financial_start_period: options.financialStartPeriod ?? null,
    financial_end_period: options.financialEndPeriod ?? null,
    financial_max_symbols: options.financialMaxSymbols ?? 5000,
    financial_mode: options.financialMode ?? null,
    universe_market: options.universeMarket ?? 'A_SHARE',
    universe_as_of_date: options.universeAsOfDate ?? null,
    universe_daily_dry_run: options.universeDailyDryRun ?? true,
    choice_sector_as_of_date: options.choiceSectorAsOfDate ?? null,
    choice_sector_dry_run: options.choiceSectorDryRun ?? null,
    choice_sector_max_retries: options.choiceSectorMaxRetries ?? 2,
    universe_scan_start_date: options.universeScanStartDate ?? null,
    universe_scan_end_date: options.universeScanEndDate ?? null,
    universe_scan_max_dates: options.universeScanMaxDates ?? 31,
    universe_scan_scope: options.universeScanScope ?? null,
    universe_auto_retry: options.universeAutoRetry ?? false,
    universe_retry_dry_run: options.universeRetryDryRun ?? true,
    analysis_stock_limit: options.analysisStockLimit ?? 20,
    analysis_universe_snapshot_id: options.analysisUniverseSnapshotId ?? null,
    replay_mode: options.replayMode ?? 'strict',
    replay_horizons: options.replayHorizons ?? [5, 10, 20],
    tasks: options.tasks ?? ['source_audit_fast', 'stock_basic_update', 'market_breadth_update', 'news_policy_update', 'stock_daily_update', 'stock_fact_update', 'financial_update', 'market_snapshot_update', 'theme_score_snapshot_update', 'quality_summary'],
  });
}

export function fetchDataBrowserCatalog(
  dbTarget: DataBrowserDbTarget = 'app',
): Promise<ApiResponse<DataBrowserCatalog>> {
  const query = new URLSearchParams({ db_target: dbTarget });
  return getJson<ApiResponse<DataBrowserCatalog>>(`/api/v2/data-browser/catalog?${query.toString()}`);
}

export function fetchDataBrowserRecords(params: {
  dataset: string;
  dbTarget?: DataBrowserDbTarget;
  startDate?: string;
  endDate?: string;
  domainId?: string;
  entity?: string;
  limit?: number;
  offset?: number;
}): Promise<ApiResponse<DataBrowserRecords>> {
  const query = new URLSearchParams({
    dataset: params.dataset,
    db_target: params.dbTarget ?? 'app',
    limit: String(params.limit ?? 100),
    offset: String(params.offset ?? 0),
  });
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.domainId) query.set('domain_id', params.domainId);
  if (params.entity) query.set('entity', params.entity);
  return getJson<ApiResponse<DataBrowserRecords>>(`/api/v2/data-browser/records?${query.toString()}`);
}

export interface FactEvidenceLayer {
  key: string;
  label: string;
  status: string;
  row_count: number;
  source_ids: string[];
  latest_date: string | null;
  missing_fields: string[];
  truncated?: boolean;
  rows: Array<Record<string, unknown>>;
  note?: string | null;
}

export interface FactEvidenceData {
  trade_date: string;
  stock_code: string | null;
  status: string;
  available_layer_count: number;
  layer_count: number;
  incomplete_layers: string[];
  facts: Record<string, FactEvidenceLayer>;
  source_policy: string;
}

export function fetchFactEvidence(tradeDate?: string, stockCode?: string, stockLimit = 20): Promise<ApiResponse<FactEvidenceData>> {
  const params = new URLSearchParams();
  if (tradeDate) params.set('trade_date', tradeDate);
  if (stockCode) params.set('stock_code', stockCode);
  params.set('stock_limit', String(stockLimit));
  const query = params.toString();
  return getJson<ApiResponse<FactEvidenceData>>(`/api/v2/evidence/facts${query ? `?${query}` : ''}`);
}

// ---------------------------------------------------------------------------
// SOP 23 Package O0: Personal Digital Asset Online Cold Backup (0 LLM)
// ---------------------------------------------------------------------------

export interface PersonalBackupSummaryItem {
  archive_name: string;
  archive_path: string;
  size_bytes: number;
  archive_sha256: string;
  created_at: string | null;
  sqlite_quick_check: string | null;
  table_row_counts: Record<string, number | null>;
  file_count: number;
  total_uncompressed_bytes: number;
  contains_env: boolean;
  valid_zip: boolean;
}

export interface PersonalBackupListData {
  backup_dir: string;
  directory_exists: boolean;
  max_backups: number;
  count: number;
  latest_archive: PersonalBackupSummaryItem | null;
  items: PersonalBackupSummaryItem[];
  writes_performed: boolean;
  llm_calls: number;
  as_of: string;
}

export interface PersonalBackupManifestFile {
  arcname: string;
  size_bytes: number;
  sha256: string;
}

export interface PersonalBackupCreateData {
  archive_name: string;
  archive_path: string;
  backup_dir: string;
  size_bytes: number;
  archive_sha256: string;
  sqlite_quick_check: string;
  contains_env: boolean;
  manifest: {
    schema_version: string;
    archive_name: string;
    created_at: string;
    sqlite_quick_check: string;
    table_row_counts: Record<string, number | null>;
    table_labels: Record<string, string>;
    excluded_patterns: string[];
    total_files: number;
    total_uncompressed_bytes: number;
    files: PersonalBackupManifestFile[];
  };
  pruned_archives: string[];
  retained_count: number;
  max_backups: number;
  llm_calls: number;
}

export function fetchPersonalBackups(): Promise<ApiResponse<PersonalBackupListData>> {
  return getJson<ApiResponse<PersonalBackupListData>>('/api/v2/scheduler/personal-backups');
}

export function createPersonalBackup(): Promise<ApiResponse<PersonalBackupCreateData>> {
  return postJson<ApiResponse<PersonalBackupCreateData>>('/api/v2/scheduler/personal-backups/create', {});
}
