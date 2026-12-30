import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { UniverseScope } from './admin';

export interface BacktestReadinessCheck {
  check_id: string;
  label: string;
  status: 'passed' | 'blocked' | string;
  observed?: unknown;
  expected?: unknown;
  detail: string;
  blocking_reason?: string | null;
}

export interface BacktestReadiness {
  status: 'ready' | 'blocked' | string;
  strict_ready: boolean;
  universe_scope: UniverseScope;
  entry_date?: string;
  end_date?: string;
  calendar_market?: string;
  checks: BacktestReadinessCheck[];
  blocking_reasons: string[];
  execution_policy: string;
}

export interface BacktestBenchmarkCoverage {
  benchmark_code: string;
  benchmark_name: string;
  calendar_market: string;
  start_date: string;
  end_date: string;
  expected_date_count: number;
  observed_date_count: number;
  raw_observation_count: number;
  missing_date_count: number;
  missing_dates: string[];
  coverage_pct: number | null;
  strict_quality_statuses: string[];
  source_ids: string[];
  first_observed_date?: string | null;
  last_observed_date?: string | null;
  status: 'ready' | 'blocked' | string;
  strict_ready: boolean;
  reason?: string | null;
}

export interface BacktestLimitFactCoverageRow {
  trade_date: string;
  source_id: string;
  fetch_status: string;
  row_count: number;
  fetched_at: string;
  quality_status: string;
  error_message?: string | null;
}

export interface BacktestLimitFactCoverage {
  source_id: string;
  start_date: string;
  end_date: string;
  expected_date_count: number;
  covered_date_count: number;
  coverage_pct: number;
  missing_dates: string[];
  failed_dates: string[];
  event_count: number;
  status: 'passed' | 'partial' | 'blocked' | string;
  rows: BacktestLimitFactCoverageRow[];
}

export interface BacktestLimitFactRefreshResult {
  source_id: string;
  start_date: string;
  end_date: string;
  expected_dates: string[];
  successful_dates: string[];
  failed_dates: string[];
  date_results: Array<BacktestLimitFactCoverageRow & { skipped_count?: number }>;
  row_count: number;
  status: string;
  write: {
    written_event_count: number;
    coverage_row_count: number;
    status: string;
  };
}

export interface BacktestOrderFact {
  run_id: string;
  order_id: string;
  stock_code: string;
  order_side: 'entry' | 'exit' | string;
  trade_date: string;
  order_timestamp?: string | null;
  order_status: 'filled' | 'partial' | 'rejected' | 'unknown' | string;
  order_quantity?: number | null;
  filled_quantity?: number | null;
  average_fill_price?: number | null;
  queue_position?: number | null;
  matched_volume?: number | null;
  partial_fill_rule?: string | null;
  source_id: string;
  fetched_at: string;
  data_version: string;
  quality_status: string;
}

export interface BacktestOrderFactCoverage {
  run_id: string;
  source_id: string;
  fetch_status: string;
  row_count: number;
  fetched_at: string;
  quality_status: string;
  missing_fields_json: string;
  error_message?: string | null;
}

export interface BacktestOrderFactCollection {
  run_id: string;
  facts: BacktestOrderFact[];
  coverage: BacktestOrderFactCoverage[];
  fact_count: number;
  coverage_count: number;
}

export interface BacktestOrderSourceProbeResult {
  source_id: string;
  label: string;
  kind: string;
  status: string;
  usable_for_order_replay: boolean;
  supported_fields: string[];
  missing_required_fields: string[];
  notes: string;
}

export interface BacktestOrderSourceProbe {
  version: string;
  checked_at: string;
  required_fields: string[];
  status: string;
  strict_ready: boolean;
  candidate_count: number;
  usable_candidate_count: number;
  results: BacktestOrderSourceProbeResult[];
  network_requests_performed: boolean;
  writes_performed: boolean;
  future_data_used: boolean;
  blocking_reasons: string[];
  next_step: string;
}

export interface BacktestEquityCurvePoint {
  trade_date: string;
  portfolio_value: number;
  cash_value: number;
  invested_value: number;
  daily_return_pct: number;
  actual_price_count: number;
  stale_mark_count: number;
  delayed_entry_count: number;
  unrealized_position_count: number;
  quality_status: string;
}

export interface BacktestPosition {
  stock_code: string;
  canonical_name?: string | null;
  weight: number;
  entry_price?: number | null;
  exit_price?: number | null;
  entry_close?: number | null;
  exit_close?: number | null;
  return_pct: number;
  contribution_pct?: number | null;
  stock_max_drawdown_pct?: number | null;
  excess_vs_benchmark_pct?: number | null;
  actual_entry_date?: string | null;
  actual_exit_date?: string | null;
  entry_valuation_method: string;
  exit_valuation_method: string;
  is_stale_mark: number;
  is_realizable: number;
  source_ids?: string[];
}

export type BacktestWeightMode = 'equal' | 'custom' | 'market_cap';

export interface StockContributionItem {
  stock_code: string;
  canonical_name?: string | null;
  weight: number;
  return_pct: number;
  contribution_pct: number;
  stock_max_drawdown_pct?: number | null;
  excess_vs_benchmark_pct?: number | null;
  actual_entry_date?: string | null;
  actual_exit_date?: string | null;
  is_stale_mark?: number;
}

export interface BacktestRun {
  run_id: string;
  universe_snapshot_id: string;
  strategy_id: string;
  entry_date: string;
  requested_end_date: string;
  exit_date: string;
  status: string;
  position_count: number;
  valuation_policy?: string;
  entry_policy?: string;
  weight_policy?: string;
  pricing_mode?: string;
  cost_model?: string;
  execution_constraint_model?: string;
  summary: Record<string, unknown>;
  provenance: Record<string, unknown>;
  positions: BacktestPosition[];
  equity_curve: BacktestEquityCurvePoint[];
}

export interface BacktestRunSummary {
  run_id: string;
  universe_snapshot_id: string;
  strategy_id: string;
  entry_date: string;
  requested_end_date: string;
  exit_date: string;
  status: string;
  position_count: number;
  summary?: Record<string, unknown>;
  created_at?: string | null;
  finished_at?: string | null;
  error_message?: string | null;
}

export interface BacktestBulkDailyBackfillJob {
  job_id: string;
  job_type: string;
  universe_snapshot_id: string;
  start_date: string;
  end_date: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  trade_dates: string[];
  total_count: number;
  processed_count: number;
  success_count: number;
  partial_count: number;
  failed_count: number;
  rows_written: number;
  summary?: Record<string, unknown>;
  error_message?: string | null;
}

export interface BacktestMetric {
  value: number | null;
  status: string;
  unit: string;
  formula: string;
  sample_size: number;
  reason?: string;
}

export interface BacktestAnalytics {
  analytics_version: string;
  analytics_id?: string;
  run_id?: string;
  input_equity_hash?: string;
  metrics: {
    returns: Record<string, BacktestMetric>;
    risk: Record<string, BacktestMetric | string | null>;
    exposure: Record<string, BacktestMetric>;
    positions: Record<string, BacktestMetric>;
    benchmark: Record<string, BacktestMetric>;
  };
  series: {
    nav: Array<{ trade_date: string; portfolio_value: number; daily_return_pct: number }>;
    drawdown: Array<{ trade_date: string; portfolio_value: number; running_peak: number; drawdown_pct: number }>;
    monthly_returns: Array<{ month: string; start_nav: number; end_nav: number; return_pct: number | null; trading_days: number }>;
    rolling_risk: Array<{ trade_date: string; volatility_20_pct: number | null; sharpe_20: number | null; sample_20: number; volatility_60_pct: number | null; sharpe_60: number | null; sample_60: number }>;
    daily_return_distribution: {
      histogram: Array<{ lower_pct: number; upper_pct: number; count: number }>;
      p5_pct: number | null;
      median_pct: number | null;
      p95_pct: number | null;
      positive_count: number;
      negative_count: number;
    };
    exposure: Array<{ trade_date: string; cash_pct: number; invested_pct: number; stale_mark_pct: number; delayed_entry_count: number }>;
    contributions: Array<{ stock_code: string; canonical_name?: string | null; weight: number; return_pct: number; contribution_pct: number; is_stale_mark: number }>;
    benchmark: Array<{ trade_date: string; portfolio_value: number; benchmark_value: number | null; portfolio_return_pct: number | null; benchmark_return_pct: number | null; excess_return_pct: number | null }>;
  };
  provenance: Record<string, unknown>;
  quality: {
    status: string;
    trading_days: number;
    curve_start_date?: string | null;
    curve_end_date?: string | null;
    stale_mark_count: number;
    actual_price_count: number;
    partial_date_count: number;
    daily_return_consistency_error_count: number;
    contribution_reconciliation_error_pct?: number | null;
    benchmark_status?: string;
    benchmark_quality?: Record<string, unknown>;
    warnings: string[];
  };
}

export interface BacktestIndustryAttributionRow {
  sector_code: string;
  sector_name: string;
  level: string;
  position_count: number;
  weight: number;
  weight_pct: number;
  industry_return_pct: number | null;
  contribution_pct: number;
  winner_count: number;
  loser_count: number;
  flat_count: number;
  win_rate_pct: number | null;
  average_stock_return_pct: number | null;
  source_ids: string[];
  stock_codes: string[];
}

export interface BacktestIndustryAttribution {
  run_id?: string;
  universe_snapshot_id?: string;
  entry_date?: string;
  exit_date?: string;
  status: string;
  strict_ready: boolean;
  attribution_version?: string;
  level?: string;
  scope?: string;
  reason?: string | null;
  rows: BacktestIndustryAttributionRow[];
  quality_gate: {
    status?: string;
    strict_ready?: boolean;
    expected_date_count?: number;
    expected_pair_count?: number;
    observed_pair_count?: number;
    missing_pair_count?: number;
    ambiguous_pair_count?: number;
    coverage_pct?: number | null;
    attributed_position_count?: number;
    industry_count?: number;
    missing_position_count?: number;
    missing_pairs_sample?: Array<{ stock_code: string; trade_date: string }>;
    ambiguous_pairs_sample?: Array<{ stock_code: string; trade_date: string }>;
    missing_stock_summary?: Array<{
      stock_code: string;
      missing_pair_count: number;
      first_missing_date: string;
      last_missing_date: string;
    }>;
    ambiguous_stock_summary?: Array<{
      stock_code: string;
      ambiguous_pair_count: number;
      first_ambiguous_date: string;
      last_ambiguous_date: string;
    }>;
    missing_positions_sample?: Array<{ stock_code: string; trade_date: string }>;
    source_ids?: string[];
  };
  full_range_evidence?: {
    expected_date_count?: number;
    expected_pair_count?: number;
    observed_pair_count?: number;
    coverage_pct?: number | null;
    source_ids?: string[];
  };
  provenance?: {
    membership_table?: string;
    membership_policy?: string;
    entry_date_policy?: string;
    current_label_fallback?: boolean;
    formula?: Record<string, string>;
    [key: string]: unknown;
  };
}

export interface BacktestIndustryCurveRow {
  trade_date: string;
  sector_code: string;
  sector_name: string;
  level: string;
  classification_status: string;
  position_count: number;
  weight_pct: number;
  industry_return_pct: number;
  contribution_pct: number;
  industry_nav: number;
  winner_count: number;
  loser_count: number;
  flat_count: number;
  stale_mark_count: number;
  unresolved_membership_count: number;
  source_ids: string[];
  stock_codes: string[];
}

export interface BacktestIndustryCurveDailySummary {
  trade_date: string;
  industry_count: number;
  entered_weight_pct: number;
  cash_weight_pct: number;
  stale_mark_count: number;
  unresolved_membership_count: number;
  quality_status: string;
}

export interface BacktestIndustryCurve {
  run_id?: string;
  status: string;
  strict_ready: boolean;
  mode?: string;
  curve_version?: string;
  level?: string;
  entry_date?: string;
  exit_date?: string;
  reason?: string | null;
  rows: BacktestIndustryCurveRow[];
  daily_summary: BacktestIndustryCurveDailySummary[];
  price_gap_sample?: Array<{ stock_code: string; trade_date: string }>;
  membership_gap_sample?: Array<{ stock_code: string; trade_date: string }>;
  unresolved_membership_pair_count?: number;
  quality_gate?: BacktestIndustryAttribution['quality_gate'] & {
    [key: string]: unknown;
  };
  provenance?: {
    curve_version?: string;
    weight_policy?: string;
    membership_policy?: string;
    daily_return_policy?: string;
    current_label_fallback?: boolean;
    [key: string]: unknown;
  };
  source_ids?: string[];
}

export function fetchBacktestReadiness(
  snapshotId?: string,
  endDate?: string,
  valuationPolicy?: string,
  entryDate?: string,
  symbols?: string[],
): Promise<ApiResponse<BacktestReadiness>> {
  const params = new URLSearchParams();
  if (snapshotId) params.set('universe_snapshot_id', snapshotId);
  if (entryDate) params.set('entry_date', entryDate);
  if (endDate) params.set('end_date', endDate);
  if (valuationPolicy) params.set('valuation_policy', valuationPolicy);
  if (symbols && symbols.length > 0) {
    symbols.forEach((sym) => params.append('symbols', sym));
  }
  const suffix = params.toString() ? '?' + params.toString() : '';
  return getJson<ApiResponse<BacktestReadiness>>('/api/v2/backtests/readiness' + suffix);
}

export function fetchBacktestBenchmarkCoverage(params: {
  benchmarkCode?: string;
  startDate: string;
  endDate: string;
  calendarMarket?: string;
}): Promise<ApiResponse<BacktestBenchmarkCoverage>> {
  const query = new URLSearchParams();
  query.set('benchmark_code', params.benchmarkCode || '000300.XSHG');
  query.set('start_date', params.startDate);
  query.set('end_date', params.endDate);
  query.set('calendar_market', params.calendarMarket || 'CN_A_SHARE');
  return getJson<ApiResponse<BacktestBenchmarkCoverage>>('/api/v2/backtests/benchmarks/coverage?' + query.toString());
}

export function fetchBacktestLimitFactCoverage(params: {
  startDate: string;
  endDate: string;
}): Promise<ApiResponse<BacktestLimitFactCoverage>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  return getJson<ApiResponse<BacktestLimitFactCoverage>>('/api/v2/backtests/execution-facts/limits/coverage?' + query.toString());
}

export function fetchBacktestOrderFacts(runId: string): Promise<ApiResponse<BacktestOrderFactCollection>> {
  return getJson<ApiResponse<BacktestOrderFactCollection>>(
    '/api/v2/backtests/static/' + encodeURIComponent(runId) + '/execution-facts/orders',
  );
}

export function evaluateBacktestOrderFacts(runId: string): Promise<ApiResponse<BacktestRun>> {
  return postJson<ApiResponse<BacktestRun>>(
    '/api/v2/backtests/static/' + encodeURIComponent(runId) + '/execution-facts/orders/evaluate',
    {},
  );
}

export function fetchBacktestOrderSourceProbe(): Promise<ApiResponse<BacktestOrderSourceProbe>> {
  return getJson<ApiResponse<BacktestOrderSourceProbe>>('/api/v2/backtests/execution-facts/orders/source-probe');
}

export type BacktestRebalanceFrequency = 'buy_and_hold' | 'weekly' | 'monthly';
export type ResolveBasketSourceType =
  | 'eastmoney_board'
  | 'domain_theme'
  | 'watchlist_group'
  | 'research_event';

export interface ResolvedBasketItem {
  stock_code: string;
  stock_name?: string | null;
  instrument_id?: string;
  name: string;
  is_st?: boolean;
  trade_day?: string | null;
  close?: number | null;
  amount_yuan?: number | null;
  pe_ttm?: number | null;
  weighted_roe_pct?: number | null;
  main_net_ratio?: number | null;
  exposure_weight?: number | null;
  exposure_tier?: 'core' | 'partial' | 'concept' | string | null;
  group_name?: string | null;
  note?: string | null;
  weight?: number | null;
  reasons?: string[];
}

export interface ResolveBasketResult {
  source_type: ResolveBasketSourceType;
  entry_date: string;
  suggested_entry_date?: string | null;
  source_meta: Record<string, unknown>;
  symbols: string[];
  weights?: Record<string, number> | null;
  title?: string | null;
  user_note?: string | null;
  items?: ResolvedBasketItem[];
  selected_count: number;
  candidate_count: number;
  excluded_count: number;
  selected_items: ResolvedBasketItem[];
  excluded_items: ResolvedBasketItem[];
  revision_boundary: string;
}

export function resolveBacktestBasket(payload: {
  source_type: ResolveBasketSourceType;
  entry_date?: string | null;
  board_code?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  watchlist_group?: string | null;
  research_event_id?: string | null;
  exclude_st?: boolean;
  pe_ttm_max?: number | null;
  roe_min?: number | null;
  main_net_ratio_min?: number | null;
  min_exposure_weight?: number | null;
  max_symbols?: number;
}): Promise<ApiResponse<ResolveBasketResult>> {
  return postJson<ApiResponse<ResolveBasketResult>>('/api/v2/backtests/resolve-basket', payload);
}

export function executeStaticBacktest(payload: {
  universe_snapshot_id?: string | null;
  entry_date?: string | null;
  end_date?: string | null;
  valuation_policy?: string;
  pricing_mode?: 'hfq' | 'raw';
  benchmark_code?: string;
  symbols?: string[] | null;
  rebalance_frequency?: BacktestRebalanceFrequency;
  weight_mode?: BacktestWeightMode;
  custom_weights?: Record<string, number> | null;
  cost_model?: 'zero' | 'simple_bps_v1';
  buy_cost_bps?: number;
  sell_cost_bps?: number;
  slippage_bps?: number;
  execution_constraint_model?: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
}): Promise<ApiResponse<BacktestRun>> {
  return postJson<ApiResponse<BacktestRun>>('/api/v2/backtests/static', payload);
}

export interface HypothesisReviewHorizon {
  horizon_days: number;
  label: string;
  status: 'settled' | 'pending' | string;
  exit_trade_date: string | null;
  return_pct: number | null;
  benchmark_return_pct: number | null;
  excess_return_pct: number | null;
  max_drawdown_pct: number | null;
  is_mistake: boolean;
  settled_stock_count: number;
  total_stock_count: number;
  reason?: string | null;
}

export interface HypothesisReviewStock {
  stock_code: string;
  stock_name: string;
  weight: number;
}

export interface HypothesisReviewItem {
  research_event_id: string;
  title: string;
  user_note: string;
  event_time: string;
  event_type: string;
  domain_id: string | null;
  theme_id: string | null;
  status: string;
  entry_date: string;
  effective_entry_trade_date: string | null;
  symbols: string[];
  weights: Record<string, number>;
  stocks: HypothesisReviewStock[];
  horizons: Record<string, HypothesisReviewHorizon>;
  primary_horizon_days: number | null;
  max_drawdown_pct: number | null;
  is_mistake: boolean;
  outcome_label: 'beat_benchmark' | 'positive' | 'underperform' | 'mistake' | 'pending' | string;
}

export interface HypothesisHorizonSummary {
  horizon_days: number;
  label: string;
  total_hypotheses: number;
  settled_count: number;
  pending_count: number;
  win_rate_pct: number | null;
  beat_benchmark_rate_pct: number | null;
  avg_return_pct: number | null;
  avg_excess_pct: number | null;
  payoff_ratio: number | null;
  mistake_count: number;
}

export interface HypothesisReviewData {
  generated_at: string;
  latest_trade_day: string | null;
  benchmark_code: string;
  horizons: number[];
  total_hypotheses: number;
  summary_by_horizon: Record<string, HypothesisHorizonSummary>;
  items: HypothesisReviewItem[];
  writes_performed: boolean;
  llm_calls: number;
  provenance?: Record<string, unknown>;
}

export function fetchHypothesisReview(params: {
  benchmarkCode?: string;
  limit?: number;
  domainId?: string;
} = {}): Promise<ApiResponse<HypothesisReviewData>> {
  const query = new URLSearchParams();
  if (params.benchmarkCode) query.set('benchmark_code', params.benchmarkCode);
  if (params.limit != null) query.set('limit', String(params.limit));
  if (params.domainId) query.set('domain_id', params.domainId);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return getJson<ApiResponse<HypothesisReviewData>>(`/api/v2/backtests/hypothesis-review${suffix}`);
}

export function fetchStaticBacktests(params: {
  limit?: number;
  status?: string;
  universeSnapshotId?: string;
} = {}): Promise<ApiResponse<{ runs: BacktestRunSummary[]; count: number }>> {
  const query = new URLSearchParams();
  query.set('limit', String(params.limit ?? 20));
  if (params.status !== undefined) query.set('status', params.status);
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<{ runs: BacktestRunSummary[]; count: number }>>('/api/v2/backtests/static?' + query.toString());
}

export function fetchStaticBacktest(runId: string): Promise<ApiResponse<BacktestRun>> {
  return getJson<ApiResponse<BacktestRun>>('/api/v2/backtests/static/' + encodeURIComponent(runId));
}

export function fetchBacktestAnalytics(runId: string): Promise<ApiResponse<BacktestAnalytics>> {
  return getJson<ApiResponse<BacktestAnalytics>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/analytics');
}

export function fetchBacktestIndustryAttribution(runId: string, level = 'l3'): Promise<ApiResponse<BacktestIndustryAttribution>> {
  const query = new URLSearchParams({ level });
  return getJson<ApiResponse<BacktestIndustryAttribution>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/industry-attribution?' + query.toString());
}

export function fetchBacktestIndustryCurve(runId: string, level = 'l3', mode = 'strict'): Promise<ApiResponse<BacktestIndustryCurve>> {
  const query = new URLSearchParams({ level, mode });
  return getJson<ApiResponse<BacktestIndustryCurve>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/industry-curve?' + query.toString());
}
