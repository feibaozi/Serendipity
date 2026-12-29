import { getJson, postJson } from './http';

export type QuantComputeMode =
  | 'qdc_native'
  | 'dsl'
  | 'python_code'
  | 'external_parquet'
  | 'serendipity_template';

export type QuantSourceKind =
  | 'paid_vendor'
  | 'academic_paper'
  | 'broker_report'
  | 'qdc_native'
  | 'in_house';

export type QuantFactorStatus =
  | 'draft'
  | 'testing'
  | 'validated'
  | 'production_paper'
  | 'deprecated';

export type FactorUsageRole =
  | 'ranking_alpha'
  | 'screening_filter'
  | 'risk_style'
  | 'thematic_overlay';

export interface QuantFactorIntakeGroupSummary {
  group_key: string;
  label: string;
  universe_id: string;
  neutralized: boolean;
  valid_days: number;
  avg_stocks: number | null;
  rank_ic_mean: number | null;
  rank_icir: number | null;
  rank_ic_nw_t: number | null;
  rank_ic_win_rate: number | null;
  monotonicity_score: number | null;
  is_strictly_monotonic: boolean;
  top_turnover_mean: number | null;
  ew_ls_annualized_return: number | null;
  cost_20bps_ls_annualized_return: number | null;
}

export interface QuantFactorIntakeDossier {
  schema_version: string;
  factor_id: string;
  factor_version: string;
  pit_panel_end_date: string | null;
  computed_at: string;
  start_date: string;
  end_date: string;
  trading_days: number;
  sample_adequacy: string;
  verdict_level: 'usable' | 'caution' | 'reject' | 'insufficient' | string;
  verdict_headline: string;
  best_horizon: number;
  best_universe_key: string | null;
  empirical_direction: 1 | -1;
  neutralization_retention: number | null;
  coverage_ratio: number | null;
  auto_suggested_role: FactorUsageRole;
  auto_role_reason: string;
  is_traditional_baseline: boolean;
  primary_kpis?: {
    rank_ic_mean: number | null;
    rank_icir: number | null;
    rank_ic_nw_t: number | null;
    rank_ic_win_rate: number | null;
    monotonicity_score: number | null;
    is_strictly_monotonic: boolean;
    top_turnover_mean: number | null;
    cost_20bps_ls_annualized_return: number | null;
    quantile_mean_returns: Record<string, number | null> | null;
  };
  groups_summary: QuantFactorIntakeGroupSummary[];
  orthogonality_summary: {
    status: string;
    reason?: string | null;
    mean_ols_r2?: number | null;
    ic_retention_ratio?: number | null;
    raw_rank_ic?: number | null;
    residual_rank_ic?: number | null;
    top_correlated?: Array<{ column: string; abs_corr: number | null; mean_corr: number | null }>;
    is_traditional_baseline: boolean;
  } | null;
}

export interface QuantFactorAiMemo {
  factor_id: string;
  plain_summary: string;
  recommended_usage_role: FactorUsageRole;
  role_rationale: string;
  best_scenarios: string;
  pairing_suggestions: string[];
  pitfalls: string[];
  generated_at: string;
  provider?: string;
  model?: string;
  pit_panel_end_date?: string | null;
  is_mock?: boolean;
}

export interface QuantFactorGateConfig {
  factor_id: string;
  factor_version?: string | null;
  direction: 1 | -1;
  drop_bottom_pct: number;
  nan_policy: 'keep' | 'drop';
}

export interface SampleAdequacyDetail {
  level: 'sufficient' | 'limited_warning' | 'short_sample_prototype';
  trading_days: number;
  badge: string;
  ml_live_allowed: boolean;
  warning: string | null;
}

export interface QuantPitStatus {
  ready: boolean;
  quant_lake_root: string;
  qdc_root: string;
  panel_files: string[];
  years: number[];
  row_count: number;
  instrument_count: number;
  trading_days: number;
  min_trade_day: string | null;
  max_trade_day: string | null;
  index_cons_mode: string;
  sample_adequacy: SampleAdequacyDetail;
}

export interface QuantUniverseItem {
  universe_id: string;
  name: string;
  description?: string;
  source_type: string;
  index_code?: string;
  is_builtin?: boolean;
  index_cons_mode?: string;
  symbols?: string[];
  symbol_count?: number;
  source_ref?: Record<string, unknown>;
  updated_at?: string;
}

export interface QuantFactorListItem {
  factor_id: string;
  name: string;
  category: string;
  compute_mode: QuantComputeMode;
  input_freq: string;
  asset_scope: string;
  output_granularity: string;
  source_kind: QuantSourceKind;
  source_metadata: Record<string, unknown>;
  hypothesis: string;
  direction: number;
  status: QuantFactorStatus;
  active_version: string | null;
  audit_status: string | null;
  lookahead_passed: number | boolean | null;
  code_sha256: string | null;
  parquet_rel_path: string | null;
  deletable?: boolean;
  latest_rank_icir: number | null;
  latest_rank_ic_mean: number | null;
  usage_role?: FactorUsageRole;
  usage_role_source?: 'auto' | 'manual';
  usage_role_reason?: string;
  auto_suggested_role?: FactorUsageRole;
  intake_dossier?: QuantFactorIntakeDossier | null;
  dossier_stale?: boolean;
  pit_watermark?: string | null;
  ai_memo?: QuantFactorAiMemo | null;
  created_at: string;
  updated_at: string;
}

export interface QuantQdcCatalogEntry {
  factor_id: string;
  sku: string;
  column: string;
  dtype: string;
  category: string;
  pit_mode: string;
  name: string;
  description: string;
  compute_mode: string;
  source_kind: string;
}

export interface QuantDslOperator {
  name: string;
  group: string;
  sig: string;
  desc: string;
}

export interface QuantSerendipityTemplate {
  template_id: string;
  name: string;
  category: string;
  description: string;
  default_params: Record<string, unknown>;
  intraday_usable: boolean;
  adr_notes: string;
}

export interface QuantAuditReport {
  audit_status: 'passed' | 'warning' | 'blocked';
  lookahead_passed: boolean;
  lookahead: {
    passed: boolean;
    mode: string;
    tolerance?: number;
    max_abs_diff: number | null;
    finite_mismatch_total: number;
    reason?: string | null;
    warning?: string | null;
    cutoffs: Array<{
      cutoff_day: string;
      compared_instruments: number;
      both_finite_count: number;
      finite_mismatch_count: number;
      max_abs_diff: number;
      passed: boolean;
    }>;
  };
  distribution: {
    total_rows: number;
    valid_rows: number;
    trading_days?: number;
    coverage_rate: number;
    null_rate: number;
    zero_ratio: number;
    constant_day_ratio: number;
    skewness: number | null;
    kurtosis: number | null;
    quantiles: Record<string, number>;
  };
  redundancy: {
    correlations: Record<string, number>;
    max_abs_corr: number;
    most_similar_factor: string | null;
    high_correlation_warning: boolean;
  };
  performance: {
    compute_elapsed_seconds: number;
    audit_elapsed_seconds: number;
    peak_memory_mb: number | null;
    row_count: number;
  };
  warnings: string[];
}

export interface QuantFactorDryRunResponse {
  compute_mode: string;
  code_sha256: string;
  row_count: number;
  valid_rows: number;
  preview: Array<{ trade_day: string; instrument_id: string; raw_value: number | null }>;
  audit: QuantAuditReport | null;
  meta: Record<string, unknown>;
}

export interface QuantFactorRegisterResponse {
  factor_id: string;
  version: string;
  name: string;
  category: string;
  compute_mode: string;
  status: string;
  code_sha256: string;
  parquet_rel_path: string | null;
  audit: QuantAuditReport;
  usage_role?: FactorUsageRole;
  usage_role_source?: 'auto' | 'manual';
  auto_suggested_role?: FactorUsageRole;
  intake_dossier?: QuantFactorIntakeDossier | null;
  dossier_stale?: boolean;
  pit_watermark?: string | null;
  ai_memo?: QuantFactorAiMemo | null;
  dossier_warning?: string;
  created_at: string;
}

export interface QuantPreprocessConfig {
  universe_id: string;
  min_listed_days: number;
  exclude_st: boolean;
  exclude_suspended: boolean;
  exclude_one_word_limit: boolean;
  exclude_limit_up_down: boolean;
  liquidity_bottom_pct: number;
  winsorize_method: 'mad' | 'sigma' | 'quantile' | 'none';
  winsorize_n: number;
  winsorize_lower_q: number;
  winsorize_upper_q: number;
  nan_policy: 'keep' | 'industry_median' | 'market_median';
  neutralize_industry: 'none' | 'sw_l1' | 'sw_l2';
  neutralize_size: boolean;
  neutralize_styles: string[];
  standardize_method: 'zscore' | 'rank' | 'rank_gaussian' | 'none';
}

export interface QuantPreprocessTemplate {
  template_id: string;
  name: string;
  description: string;
  config: QuantPreprocessConfig;
  is_default: boolean;
  updated_at: string;
}

export interface QuantSingleFactorEvalResponse {
  eval_run_id: string;
  factor_id: string;
  factor_version: string;
  universe_id: string;
  template_id: string | null;
  start_date: string;
  end_date: string;
  primary_horizon: number;
  trading_days: number;
  sample_adequacy: string;
  sample_adequacy_detail: SampleAdequacyDetail;
  preprocessing: {
    input_rows: number;
    after_filter_rows: number;
    filtered_out_rows: number;
    valid_output_rows: number;
    nan_filled_count: number;
    nan_fill_rate: number;
    neutralized_industry: string;
    neutralized_size: boolean;
    neutralized_styles: string[];
  };
  ic_summary: {
    valid_days: number;
    ic_mean: number | null;
    ic_std: number | null;
    icir: number | null;
    ic_win_rate: number | null;
    ic_nw_t: number | null;
    ic_nw_p: number | null;
    rank_ic_mean: number | null;
    rank_ic_std: number | null;
    rank_icir: number | null;
    rank_ic_win_rate: number | null;
    rank_ic_nw_t: number | null;
    rank_ic_nw_p: number | null;
  };
  ic_series: Array<{
    trade_day: string;
    ic: number | null;
    rank_ic: number | null;
    cum_ic: number;
    cum_rank_ic: number;
    n_stocks: number;
  }>;
  horizon_decay: Array<{
    horizon_days: number;
    valid_days: number;
    ic_mean: number | null;
    rank_ic_mean: number | null;
    rank_icir: number | null;
    rank_ic_nw_t: number | null;
    rank_ic_nw_p: number | null;
  }>;
  quantiles: {
    n_quantiles: number;
    equal_weight: {
      series: Array<Record<string, number | string>>;
      summary: Record<string, { mean_daily_ret: number | null; total_return: number | null; annualized_return: number | null; sharpe: number | null }>;
    };
    cap_weight: {
      series: Array<Record<string, number | string>>;
      summary: Record<string, { mean_daily_ret: number | null; total_return: number | null; annualized_return: number | null; sharpe: number | null }>;
    };
    monotonicity: {
      score: number | null;
      p_value: number | null;
      is_strictly_monotonic: boolean;
      step_diffs: number[];
      quantile_mean_returns: Record<string, number | null>;
    };
    turnover: {
      top_mean: number | null;
      bottom_mean: number | null;
      series: Array<{ trade_day: string; top_turnover: number; bottom_turnover: number }>;
    };
    cost_decay: Array<{
      cost_bps: number;
      top_total_return: number | null;
      top_annualized_return: number | null;
      top_sharpe: number | null;
      ls_total_return: number | null;
      ls_annualized_return: number | null;
      ls_sharpe: number | null;
    }>;
  };
  autocorrelation: {
    lags: Record<string, number | null>;
    half_life_days: number | null;
  };
  regime_slices: Array<{
    regime_label: string;
    days: number;
    avg_regime_score: number | null;
    rank_ic_mean: number | null;
    rank_icir: number | null;
    rank_ic_win_rate: number | null;
    ls_mean_daily_ret: number | null;
  }>;
  size_ic_heatmap: Array<{
    tier_id: number;
    tier_label: string;
    days: number;
    avg_stocks: number;
    rank_ic_mean: number | null;
    rank_icir: number | null;
  }>;
  industry_ic_heatmap: Array<{
    sw_l1_name: string;
    days: number;
    avg_stocks: number;
    rank_ic_mean: number | null;
    rank_icir: number | null;
  }>;
  extreme_samples?: QuantFactorExtremeSample[];
  elapsed_seconds: number;
  created_at: string;
}

export interface QuantFactorExtremeSample {
  side: 'top' | 'bottom';
  trade_day: string;
  instrument_id: string;
  code6: string;
  name: string;
  sw_l1_name: string;
  factor_value: number | null;
  fwd_ret: number | null;
}

export interface QuantOrthogonalityCorrelatedItem {
  column: string;
  label: string;
  category: string;
  mean_spearman_corr: number;
  abs_spearman_corr: number;
  valid_days: number;
  avg_overlap_stocks: number;
}

export interface QuantOrthogonalityIcStats {
  valid_days: number;
  rank_ic_mean: number | null;
  rank_ic_std: number | null;
  rank_icir: number | null;
  rank_ic_win_rate: number | null;
}

export interface QuantFactorOrthogonalityResponse {
  status: 'ready' | 'empty' | string;
  reason?: string;
  factor_id: string;
  factor_version?: string;
  primary_horizon: number;
  total_qdc_columns: number;
  candidate_dim_count: number;
  sample_days: number;
  sample_start_date?: string;
  sample_end_date?: string;
  top_correlated: QuantOrthogonalityCorrelatedItem[];
  orthogonalized_against: QuantOrthogonalityCorrelatedItem[];
  mean_ols_r2?: number | null;
  ic_comparison: {
    before: QuantOrthogonalityIcStats;
    after: QuantOrthogonalityIcStats;
    ic_retention_ratio: number | null;
    icir_retention_ratio: number | null;
  } | null;
  glassbox: {
    formula: string;
    substitution: string;
    lineage: {
      datasets: string[];
      as_of_date: string;
      availability_note: string;
      limitations: string[];
    };
  } | null;
  elapsed_seconds?: number;
  writes_performed: boolean;
  llm_calls: number;
}

export interface QuantCorrelationMatrixResponse {
  factors: string[];
  sample_days: number;
  matrix: Array<Array<number | null>>;
  pairs: Array<{ factor_a: string; factor_b: string; rank_corr: number | null }>;
}

async function deleteJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { method: 'DELETE' });
  if (!response.ok) {
    const raw = await response.text();
    let msg = raw;
    try {
      const parsed = JSON.parse(raw) as { detail?: string | { message?: string } };
      if (typeof parsed.detail === 'string') {
        msg = parsed.detail;
      } else if (parsed.detail && typeof parsed.detail.message === 'string') {
        msg = parsed.detail.message;
      }
    } catch {
      // keep raw
    }
    throw new Error(msg || `${url} failed: ${response.status}`);
  }
  return response.json();
}

export function fetchQuantPitStatus() {
  return getJson<QuantPitStatus>('/api/v2/quant/pit/status');
}

export function refreshQuantPitPanels(years?: number[], overwrite = true) {
  return postJson<{ status: string; built_years: Array<Record<string, unknown>> }>(
    '/api/v2/quant/pit/refresh',
    { years: years ?? null, overwrite },
  );
}

export function fetchQuantUniverses() {
  return getJson<{ builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] }>('/api/v2/quant/universes');
}

export function createQuantUniverse(payload: {
  universe_id?: string;
  name: string;
  description?: string;
  source_type: 'builtin_index' | 'eastmoney_board' | 'domain' | 'research_event' | 'custom_list';
  symbols?: string[];
  board_code?: string;
  domain_id?: string;
  theme_id?: string;
  min_exposure_weight?: number;
  entry_date?: string;
  source_ref?: Record<string, unknown>;
}) {
  return postJson<QuantUniverseItem>('/api/v2/quant/universes', payload);
}

export function deleteQuantUniverse(universeId: string) {
  return deleteJson<{ deleted: boolean; universe_id: string }>(
    `/api/v2/quant/universes/${encodeURIComponent(universeId)}`,
  );
}

export function fetchQuantFactors(params?: {
  category?: string;
  source_kind?: string;
  status?: string;
  compute_mode?: string;
  usage_role?: FactorUsageRole;
}) {
  const qs = new URLSearchParams();
  if (params?.category) qs.set('category', params.category);
  if (params?.source_kind) qs.set('source_kind', params.source_kind);
  if (params?.status) qs.set('status', params.status);
  if (params?.compute_mode) qs.set('compute_mode', params.compute_mode);
  if (params?.usage_role) qs.set('usage_role', params.usage_role);
  const query = qs.toString();
  return getJson<{ count: number; items: QuantFactorListItem[] }>(
    `/api/v2/quant/factors${query ? `?${query}` : ''}`,
  );
}

export function fetchQuantQdcCatalog(params?: {
  sku?: string;
  category?: string;
  q?: string;
  limit?: number;
  offset?: number;
}) {
  const qs = new URLSearchParams();
  if (params?.sku) qs.set('sku', params.sku);
  if (params?.category) qs.set('category', params.category);
  if (params?.q) qs.set('q', params.q);
  if (params?.limit) qs.set('limit', String(params.limit));
  if (params?.offset) qs.set('offset', String(params.offset));
  const query = qs.toString();
  return getJson<{
    total: number;
    lite_barra_styles: Array<{ factor_id: string; name: string; category: string; hypothesis: string; direction: number }>;
    items: QuantQdcCatalogEntry[];
  }>(`/api/v2/quant/factors/catalog/qdc${query ? `?${query}` : ''}`);
}

export function fetchQuantDslOperators() {
  return getJson<{ count: number; operators: QuantDslOperator[] }>('/api/v2/quant/factors/dsl/operators');
}

export function fetchQuantSerendipityTemplates() {
  return getJson<{ count: number; templates: QuantSerendipityTemplate[] }>(
    '/api/v2/quant/factors/templates/serendipity',
  );
}

export function seedQuantLiteBarra(scope: 'style' | 'classic' | 'all' = 'style') {
  const qs = scope && scope !== 'style' ? `?scope=${encodeURIComponent(scope)}` : '';
  return postJson<Record<string, unknown>>(`/api/v2/quant/factors/seed-lite-barra${qs}`);
}

export function dryRunQuantFactor(payload: {
  compute_mode: QuantComputeMode;
  code_or_expr: string;
  params?: Record<string, unknown>;
  start_date?: string;
  end_date?: string;
  run_audit?: boolean;
  timeout_seconds?: number;
}) {
  return postJson<QuantFactorDryRunResponse>('/api/v2/quant/factors/dry-run', payload);
}

export function registerQuantFactor(payload: {
  factor_id: string;
  name: string;
  compute_mode: QuantComputeMode;
  code_or_expr: string;
  category?: string;
  source_kind?: QuantSourceKind;
  source_metadata?: Record<string, unknown>;
  hypothesis?: string;
  params?: Record<string, unknown>;
  direction?: number;
  auto_promote_if_passed?: boolean;
  auto_build_dossier?: boolean;
}) {
  return postJson<QuantFactorRegisterResponse>('/api/v2/quant/factors/register', payload);
}

export interface QuantFactorRoleUpdateResponse {
  factor_id: string;
  usage_role: FactorUsageRole;
  usage_role_source: 'manual';
  usage_role_reason: string;
  auto_suggested_role: FactorUsageRole | null;
  updated_at: string;
  llm_calls: number;
}

export interface QuantFactorDossierRefreshResponse {
  pit_watermark: string | null;
  total_requested: number;
  refreshed_count: number;
  skipped_count: number;
  error_count: number;
  role_distribution: Record<FactorUsageRole, number>;
  items: Array<{
    factor_id: string;
    version: string;
    skipped: boolean;
    usage_role: FactorUsageRole;
    usage_role_source: 'auto' | 'manual';
    auto_suggested_role: FactorUsageRole;
    intake_dossier: QuantFactorIntakeDossier | null;
    dossier_stale: boolean;
    pit_watermark: string | null;
    ai_memo: QuantFactorAiMemo | null;
  }>;
  errors: Array<{ factor_id: string; error: string }>;
  elapsed_seconds: number;
  llm_calls: number;
}

export function updateQuantFactorRole(
  factorId: string,
  payload: { usage_role: FactorUsageRole; note?: string },
) {
  return postJson<QuantFactorRoleUpdateResponse>(
    `/api/v2/quant/factors/${encodeURIComponent(factorId)}/role`,
    payload,
  );
}

export function refreshQuantFactorDossiers(payload?: {
  factor_ids?: string[];
  include_orthogonality?: boolean;
  force?: boolean;
  ortho_max_sample_days?: number;
}) {
  return postJson<QuantFactorDossierRefreshResponse>(
    '/api/v2/quant/factors/dossiers/refresh',
    payload ?? {},
  );
}

export function promoteQuantFactor(factorId: string, targetStatus: QuantFactorStatus) {
  return postJson<{ factor_id: string; status: string }>(
    `/api/v2/quant/factors/${encodeURIComponent(factorId)}/promote`,
    { target_status: targetStatus },
  );
}

export function fetchQuantPreprocessTemplates() {
  return getJson<{ count: number; items: QuantPreprocessTemplate[] }>('/api/v2/quant/preprocess-templates');
}

export function saveQuantPreprocessTemplate(payload: {
  template_id?: string;
  name: string;
  description?: string;
  config: QuantPreprocessConfig;
  is_default?: boolean;
}) {
  return postJson<QuantPreprocessTemplate>('/api/v2/quant/preprocess-templates', payload);
}

export function runQuantSingleFactorEval(payload: {
  factor_id: string;
  factor_version?: string;
  template_id?: string | null;
  preprocess_config?: QuantPreprocessConfig;
  start_date?: string;
  end_date?: string;
  primary_horizon?: number;
  horizons?: number[];
  n_quantiles?: number;
  cost_bps_list?: number[];
  persist_run?: boolean;
}) {
  return postJson<QuantSingleFactorEvalResponse>('/api/v2/quant/evaluations/single-factor', payload);
}

export function runQuantCorrelationMatrix(payload: {
  factor_ids: string[];
  start_date?: string;
  end_date?: string;
  max_sample_days?: number;
}) {
  return postJson<QuantCorrelationMatrixResponse>('/api/v2/quant/evaluations/correlation-matrix', payload);
}

// ---------------------------------------------------------------------------
// Package Q2A/Q2B/Q2C: Strategies, Lineage, Dual Backtests, DSR, Brinson & Capacity
// ---------------------------------------------------------------------------

export interface QuantFactorWeightSpec {
  factor_id: string;
  factor_version?: string | null;
  direction?: number;
  manual_weight?: number;
}

export interface QuantFactorCombineConfig {
  factors: QuantFactorWeightSpec[];
  method: 'equal' | 'manual' | 'rolling_ic' | 'rolling_icir' | 'half_life_ic' | 'half_life_icir';
  orthogonalize: 'none' | 'symmetric' | 'gram_schmidt';
  ic_window?: number;
  ic_horizon?: number;
  half_life_days?: number;
  drop_invalid_ic_threshold?: number | null;
}

export interface QuantHardFilterConfig {
  enable_guojiutiao_basic?: boolean;
  min_pe_ttm?: number | null;
  max_pe_ttm?: number | null;
  min_market_cap?: number | null;
  max_market_cap?: number | null;
  min_listed_days?: number;
  exclude_star_market?: boolean;
  exclude_bj_market?: boolean;
  exclude_chinext?: boolean;
}

export interface QuantTimingOverlayConfig {
  mode: 'none' | 'thermometer' | 'causal_hmm' | 'vol_rsrs' | 'market_breadth' | 'macro_erp';
  benchmark_code?: string;
  rsrs_window?: number;
  rsrs_zscore_window?: number;
  rsrs_buy_threshold?: number;
  rsrs_sell_threshold?: number;
  breadth_ma_window?: number;
  min_exposure?: number;
  max_exposure?: number;
}

export interface QuantTwoStageIndustryConfig {
  enabled: boolean;
  top_industries: number;
  stocks_per_industry: number;
  industry_metric: 'sharpe_60d' | 'breadth_ma20' | 'composite_trend_crowd';
}

export interface QuantDeclarativeStrategyConfig {
  universe_id: string;
  combine_config: QuantFactorCombineConfig;
  rebalance_freq: 'daily' | 'weekly' | 'biweekly' | 'monthly';
  top_n: number;
  buy_rank_limit: number;
  hold_rank_limit: number;
  weighting_method:
    | 'equal'
    | 'score_linear'
    | 'softmax'
    | 'market_cap'
    | 'inv_volatility'
    | 'mvo_cvxpy'
    | 'hrp'
    | 'risk_parity'
    | 'black_litterman';
  max_single_weight: number;
  max_industry_weight?: number | null;
  max_stocks_per_industry?: number | null;
  hard_filters?: QuantHardFilterConfig;
  factor_gates?: QuantFactorGateConfig[];
  two_stage_industry?: QuantTwoStageIndustryConfig;
  empty_months?: number[];
  timing_overlay?: QuantTimingOverlayConfig | null;
  exclude_st?: boolean;
  exclude_suspended?: boolean;
  exclude_one_word_limit?: boolean;
  use_regime_scaler: boolean;
  order_type?: 'next_open' | 'vwap' | 'close';
  optimizer_config?: Record<string, unknown>;
  bl_views?: Array<Record<string, unknown>>;
}

export type QuantExecutionMode =
  | 'declarative_stock'
  | 'multi_pod'
  | 'multi_asset_etf'
  | 'futures_hedge'
  | 'python_event';

export type QuantSweepAxisProfile = 'stock' | 'multi_pod' | 'none';

export interface QuantStrategyCapabilities {
  execution_mode: QuantExecutionMode;
  mode_label: string;
  is_portfolio_or_multi_asset: boolean;
  can_run_backtest: boolean;
  can_preview_intents: boolean;
  can_param_sweep: boolean;
  sweep_axis_profile: QuantSweepAxisProfile;
  can_walk_forward: boolean;
  can_stock_attribution: boolean;
  can_paper_trade: boolean;
  unsupported_reasons: Record<string, string>;
}

export interface QuantStrategyListItem {
  strategy_id: string;
  name: string;
  strategy_kind: string;
  asset_scope: string;
  source_kind: string;
  source_metadata: Record<string, unknown>;
  description: string;
  status: string;
  active_version: string | null;
  config_sha256?: string | null;
  upstream_factors: Array<{ factor_id: string; version: string }>;
  capabilities?: QuantStrategyCapabilities;
  multipod_summary?: {
    multipod_id: string;
    allocation_method: string;
    rebalance_mode: string;
    run_ids: string[];
    weights: Record<string, number>;
    kpis: {
      annual_return?: number | null;
      sharpe?: number | null;
      max_drawdown?: number | null;
      avg_exposure?: number | null;
      trading_days?: number | null;
      lookahead_free?: boolean | null;
    };
  } | null;
  created_at: string;
  updated_at: string;
}

export interface QuantLineageDag {
  root: { kind: string; id: string; version: string };
  direction: string;
  nodes: Array<{ node_key: string; kind: string; id: string; version: string; role: 'root' | 'upstream' | 'downstream' }>;
  edges: Array<{ edge_id: string; source: string; target: string; relation_type: string; meta: Record<string, unknown> }>;
  upstream_count: number;
  downstream_count: number;
}

export interface QuantStrategyDetail extends QuantStrategyListItem {
  versions: Array<{
    strategy_id: string;
    version: string;
    config: QuantDeclarativeStrategyConfig;
    config_sha256: string;
    upstream_factors: Array<{ factor_id: string; version: string }>;
    created_at: string;
  }>;
  lineage?: QuantLineageDag;
}

export interface QuantTrialAudit {
  trial_id: string;
  strategy_family_id: string;
  run_id?: string | null;
  n_trials: number;
  observed_sharpe_annual: number;
  expected_max_null_sharpe_annual: number;
  dsr_z_score: number;
  dsr_probability: number;
  ledger_immutable: boolean;
  sample_adequacy: SampleAdequacyDetail;
}

export type QuantStrategyProfile = 'auto' | 'index_enhancement' | 'absolute_return' | 'multi_asset';

export interface QuantBacktestSliceMetrics {
  trading_days: number;
  strategy_return: number;
  annual_return: number;
  benchmark_return: number;
  excess_return: number;
  annual_excess_return: number;
  sharpe: number;
  sharpe_raw_rf0: number;
  max_drawdown: number;
  excess_max_drawdown: number;
  information_ratio: number;
}

export interface QuantBacktestYearlyRow {
  year: string;
  trading_days: number;
  strategy_return: number;
  benchmark_return: number;
  excess_return: number;
  sharpe: number;
  max_drawdown: number;
  excess_max_drawdown?: number;
}

export interface QuantBacktestTradeStats {
  closed_trades: number;
  win_trades: number;
  loss_trades: number;
  trade_win_rate: number | null;
  profit_loss_ratio: number | null;
  avg_win_pct: number | null;
  avg_loss_pct: number | null;
  avg_holding_days: number | null;
}

export interface QuantBacktestBlockedBreakdown {
  market_blocked_count: number;
  raw_market_blocked_count?: number;
  deduplicated_retry_rows?: number;
  dedup_applied?: boolean;
  market_blocked_rate: number;
  sizing_blocked_count: number;
  total_blocked_count: number;
  total_blocked_rate: number;
  by_reason: Record<string, number>;
}

export interface QuantBacktestCostDrag {
  total_cost_yuan: number;
  total_cost_pct_of_capital: number;
  commission_pct: number;
  stamp_duty_pct: number;
  slippage_pct: number;
  avg_cash_ratio: number | null;
  cash_parking_yuan?: number;
  cash_parking_return_contrib?: number;
}

export interface QuantBacktestIsOosSplit {
  split_date: string;
  is_days: number;
  oos_days: number;
  is_kpis: QuantBacktestSliceMetrics;
  oos_kpis: QuantBacktestSliceMetrics;
  oos_sharpe_decay_ratio: number | null;
}

export interface QuantBacktestRegimeRow {
  regime_label: string;
  trading_days: number;
  share_pct: number;
  strategy_annual_return: number;
  benchmark_annual_return: number;
  excess_annual_return: number;
  daily_win_rate: number;
  excess_win_rate: number;
}

export interface QuantBacktestDataSanityAudit {
  corrupt_dividends_blocked: number;
  extreme_ret_days_flagged: number;
  universe_exit_bars_backfilled: number;
  delisted_or_long_suspended_positions?: number;
}

export type QuantStrategyRole = 'core' | 'satellite' | 'hedge' | 'observe';

export interface QuantRegimeIndexStat {
  code: string;
  symbol: string;
  name: string;
  trading_days: number;
  return: number | null;
  max_drawdown: number | null;
}

export interface QuantRegimeFingerprint {
  start_date: string;
  end_date: string;
  trading_days: number | null;
  data_source: string;
  indices: Record<string, QuantRegimeIndexStat>;
  ret_300: number | null;
  ret_500: number | null;
  ret_1000: number | null;
  ret_cyb: number | null;
  dd_300: number | null;
  dd_500: number | null;
  dd_1000: number | null;
  dd_cyb: number | null;
  small_minus_large: number | null;
  hs300_volatility_annual: number | null;
  hs300_avg_daily_amount_yuan: number | null;
}

export interface QuantRegimeArchiveItem {
  regime_id: string;
  name: string;
  short_label: string;
  kind: 'main_cycle' | 'stress_window' | 'custom';
  start_date: string;
  end_date: string;
  era_group: string;
  market_tone: 'bull' | 'bear' | 'sideways' | 'stress';
  macro_policy_summary: string;
  style_tags: string[];
  built_in: boolean;
  user_note: string;
  note_updated_at?: string | null;
  fingerprint?: QuantRegimeFingerprint;
}

export interface QuantRegimeArchiveResponse {
  count: number;
  built_in_count: number;
  main_cycle_count: number;
  stress_window_count: number;
  custom_count: number;
  writes_performed: boolean;
  llm_calls: number;
  items: QuantRegimeArchiveItem[];
}

export interface QuantRegimeUpsertRequest {
  regime_id?: string | null;
  name?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  macro_policy_summary?: string | null;
  style_tags?: string[] | null;
  user_note?: string | null;
  market_tone?: 'bull' | 'bear' | 'sideways' | 'stress' | null;
}

export interface QuantRegimeUpsertResponse {
  action: 'note_updated' | 'custom_created' | 'custom_updated';
  regime: QuantRegimeArchiveItem;
  llm_calls: number;
}

export interface QuantRegimeLeaderboardRow {
  rank: number;
  strategy_id: string;
  strategy_name: string;
  strategy_kind: string;
  status: string;
  strategy_role?: QuantStrategyRole | null;
  study_note?: string | null;
  run_id: string;
  strategy_version: string;
  engine_type: string;
  universe_id: string;
  benchmark_code: string;
  trading_days: number;
  strategy_return: number;
  benchmark_return: number | null;
  excess_return: number | null;
  annual_return: number;
  sharpe: number | null;
  max_drawdown: number;
  benchmark_max_drawdown: number | null;
  drawdown_ratio: number | null;
  calmar: number | null;
  grade: 'excel' | 'pass' | 'weak' | 'fail';
}

export interface QuantRegimeLeaderboardResponse {
  regime: QuantRegimeArchiveItem;
  sort_by: string;
  total_matched: number;
  count: number;
  writes_performed: boolean;
  llm_calls: number;
  items: QuantRegimeLeaderboardRow[];
}

export interface QuantBenchmarkComparison {
  benchmark_code: string;
  has_real_benchmark: boolean;
  benchmark_annual_return: number | null;
  benchmark_volatility_annual: number | null;
  benchmark_sharpe: number | null;
  benchmark_max_drawdown: number | null;
  benchmark_calmar: number | null;
  drawdown_ratio: number | null;
  sharpe_delta: number | null;
  calmar_delta: number | null;
  positive_year_ratio: number | null;
}

export interface QuantHistoricalRegimeScore {
  regime_id: string;
  name: string;
  short_label: string;
  kind: 'main_cycle' | 'stress_window' | 'custom';
  era_group: string;
  market_tone: 'bull' | 'bear' | 'sideways' | 'stress';
  built_in: boolean;
  start_date: string;
  end_date: string;
  trading_days: number;
  strategy_return: number;
  benchmark_return: number | null;
  excess_return: number | null;
  annual_return: number;
  sharpe: number | null;
  max_drawdown: number;
  benchmark_max_drawdown: number | null;
  drawdown_ratio: number | null;
  calmar: number | null;
  grade: 'excel' | 'pass' | 'weak' | 'fail';
}

export interface QuantEraSliceMetrics {
  era_key: string;
  label: string;
  start_date: string;
  end_date: string;
  trading_days: number;
  strategy_return: number | null;
  annual_return: number | null;
  benchmark_return: number | null;
  benchmark_annual_return: number | null;
  excess_return: number | null;
  annual_excess_return: number | null;
  sharpe: number | null;
  benchmark_sharpe: number | null;
  sharpe_delta: number | null;
  max_drawdown: number | null;
  benchmark_max_drawdown: number | null;
  drawdown_ratio: number | null;
  calmar: number | null;
  positive_year_ratio: number | null;
}

export interface QuantFullPeriodStress {
  full_max_drawdown: number | null;
  pre_2019_max_drawdown: number | null;
  pre_2019_trading_days: number;
  worst_year: {
    year: string;
    strategy_return: number | null;
    benchmark_return?: number | null;
    max_drawdown: number | null;
  } | null;
  worst_regime: {
    regime_id: string;
    name: string;
    short_label: string;
    strategy_return: number | null;
    excess_return: number | null;
    max_drawdown: number | null;
    grade: string | null;
  } | null;
  has_severe_full_drawdown: boolean;
}

export interface QuantEraSlices {
  modern_era_2019_plus: QuantEraSliceMetrics | null;
  guojiutiao_era_2024_plus: QuantEraSliceMetrics | null;
  full_period_stress: QuantFullPeriodStress;
}

export interface QuantRegimeBadge {
  regime_id: string;
  label: string;
  name: string;
  kind: string;
  grade: string;
  strategy_return: number | null;
  excess_return: number | null;
  drawdown_ratio?: number | null;
  max_drawdown?: number | null;
}

export interface QuantScenarioPortrait {
  suggested_role: QuantStrategyRole;
  suggested_role_label: string;
  proven_regime_badges: QuantRegimeBadge[];
  fail_regime_badges: QuantRegimeBadge[];
  regime_summary: {
    total: number;
    excel: number;
    pass: number;
    weak: number;
    fail: number;
  };
  best_regimes: string[];
  weak_regimes: string[];
  era_divergence_note: string | null;
}

export interface QuantComplementarityPeer {
  strategy_id: string;
  strategy_name: string;
  strategy_kind: string;
  status: string;
  strategy_role?: QuantStrategyRole | null;
  run_id: string;
  overlap_days: number;
  correlation: number | null;
  peer_sharpe: number | null;
  blend_sharpe: number | null;
  marginal_sharpe_delta: number | null;
  peer_max_drawdown: number | null;
  blend_max_drawdown: number | null;
  marginal_dd_delta: number | null;
}

export interface QuantPortfolioComplementarity {
  verdict:
    | 'flagship_self'
    | 'high_diversifier'
    | 'moderate_complement'
    | 'redundant_overlap'
    | 'dilutive'
    | 'no_flagship_reference'
    | 'insufficient_sample';
  verdict_label: string;
  flagship_strategy_id: string | null;
  flagship_strategy_name: string | null;
  blend_weight: number;
  marginal_sharpe_delta: number | null;
  marginal_dd_delta: number | null;
  max_correlation: number | null;
  peers: QuantComplementarityPeer[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface QuantBacktestKpis {
  trading_days: number;
  initial_capital: number;
  final_equity: number;
  sample_adequacy: SampleAdequacyDetail;
  strategy_profile?: QuantStrategyProfile;
  risk_free_rate?: number;
  total_return: number;
  annual_return: number;
  benchmark_return: number;
  excess_return: number;
  annual_excess_return: number;
  volatility_annual: number;
  sharpe_annual: number;
  sharpe_raw_rf0?: number;
  sortino_annual: number;
  calmar_ratio: number;
  max_drawdown: number;
  max_drawdown_days: number;
  max_underwater_days?: number;
  excess_max_drawdown?: number;
  information_ratio: number;
  tracking_error: number;
  win_rate_daily: number;
  mean_daily_turnover: number;
  annual_turnover: number;
  total_trades: number;
  blocked_order_count: number;
  total_commission: number;
  total_stamp_duty: number;
  total_slippage_cost: number;
  returns_skew: number;
  returns_kurtosis: number;
  trial_audit?: QuantTrialAudit;
  yearly_breakdown?: QuantBacktestYearlyRow[];
  yearly_excess_win_rate?: number | null;
  top_year_profit_share?: number | null;
  trade_stats?: QuantBacktestTradeStats;
  period_decay?: {
    recent_1y: QuantBacktestSliceMetrics | null;
    recent_3y: QuantBacktestSliceMetrics | null;
    full: QuantBacktestSliceMetrics | null;
  };
  blocked_breakdown?: QuantBacktestBlockedBreakdown;
  cost_drag?: QuantBacktestCostDrag;
  is_oos_split?: QuantBacktestIsOosSplit | null;
  regime_breakdown?: QuantBacktestRegimeRow[];
  data_sanity_audit?: QuantBacktestDataSanityAudit;
  pod_track_type?: string;
  multipod_id?: string;
  allocation_method?: string;
  rebalance_mode?: string;
  lookahead_free?: boolean;
  avg_exposure?: number;
  dd_scaling_days?: number;
  dd_control_enabled?: boolean;
  dd_step1_threshold?: number;
  dd_step1_scale?: number;
  dd_step2_threshold?: number;
  dd_step2_scale?: number;
  weights?: Record<string, number>;
  pod_run_ids?: string[];
  benchmark_comparison?: QuantBenchmarkComparison;
  historical_regime_scores?: QuantHistoricalRegimeScore[];
  era_slices?: QuantEraSlices;
  scenario_portrait?: QuantScenarioPortrait;
  portfolio_complementarity?: QuantPortfolioComplementarity;
  degraded_warnings?: string[];
}

export interface QuantEquityPoint {
  trade_day: string;
  equity: number;
  cash: number;
  nav: number;
  benchmark_nav: number;
  excess_nav: number;
  daily_return: number;
  benchmark_return: number;
  drawdown: number;
  turnover: number;
  gross_exposure: number;
  holding_count: number;
}

export interface QuantBacktestRunItem {
  run_id: string;
  strategy_id: string;
  strategy_version: string;
  engine_type: 'vectorized' | 'event_astock' | 'multi_asset_etf' | 'futures_hedge';
  universe_id: string;
  benchmark_code: string;
  start_date: string;
  end_date: string;
  trading_days: number;
  sample_adequacy: string;
  status: string;
  kpis: QuantBacktestKpis;
  capabilities?: QuantStrategyCapabilities;
  degraded_warnings?: string[];
  created_at: string;
  finished_at?: string | null;
  equity_curve?: QuantEquityPoint[];
}

export interface QuantTradeRecord {
  trade_day: string;
  instrument_id: string;
  side: string;
  filled_qty: number;
  fill_price: number;
  gross_amount: number;
  commission: number;
  stamp_duty: number;
  transfer_fee: number;
  slippage_cost: number;
  reason: string;
}

export interface QuantBlockedOrderRecord {
  trade_day: string;
  instrument_id: string;
  side: string;
  requested_qty: number;
  filled_qty: number;
  block_reason: string;
  detail: string;
}

export interface QuantPositionRecord {
  trade_day: string;
  instrument_id: string;
  shares: number;
  sellable_shares?: number;
  market_value: number;
  weight: number;
}

export interface QuantBrinsonResponse {
  run_id?: string;
  benchmark_code?: string;
  benchmark_weight_col: string;
  index_cons_mode: string;
  trading_days: number;
  portfolio_return: number;
  benchmark_return: number;
  total_excess_return: number;
  allocation_effect: number;
  selection_effect: number;
  interaction_effect: number;
  identity_error: number;
  sectors: Array<{
    sector_code: string;
    sector_name: string;
    avg_portfolio_weight: number;
    avg_benchmark_weight: number;
    avg_active_weight: number;
    allocation_effect: number;
    selection_effect: number;
    interaction_effect: number;
    total_effect: number;
  }>;
}

export interface QuantCapacityResponse {
  run_id?: string;
  gross_annual_return: number;
  gross_annual_excess: number;
  trading_days: number;
  trade_event_count?: number;
  breakeven_capacity_yuan: number | null;
  tiers: Array<{
    label: string;
    capital_yuan: number;
    annual_fixed_cost_bps: number;
    annual_impact_cost_bps: number;
    annual_total_cost_bps: number;
    avg_participation_pct: number;
    clipped_trade_pct: number;
    net_annual_return: number;
    net_annual_excess: number;
  }>;
}

export interface QuantTrialLedgerResponse {
  strategy_family_id: string;
  n_trials: number;
  latest_dsr_probability: number | null;
  latest_sharpe_annual: number | null;
  sample_adequacy: SampleAdequacyDetail;
  ledger_immutable: boolean;
  trials: Array<{
    trial_id: string;
    run_id: string | null;
    sharpe_annual: number;
    dsr_probability: number;
    trading_days: number;
    created_at: string;
  }>;
}

export function fetchQuantStrategies(params?: { status?: string; strategy_kind?: string }) {
  const qs = new URLSearchParams();
  if (params?.status) qs.set('status', params.status);
  if (params?.strategy_kind) qs.set('strategy_kind', params.strategy_kind);
  const query = qs.toString();
  return getJson<{ count: number; items: QuantStrategyListItem[] }>(
    `/api/v2/quant/strategies${query ? `?${query}` : ''}`,
  );
}

export function registerQuantStrategy(payload: {
  strategy_id: string;
  name: string;
  description?: string;
  source_kind?: 'paid_vendor' | 'academic_paper' | 'broker_report' | 'in_house';
  source_metadata?: Record<string, unknown>;
  status?: 'draft' | 'testing' | 'validated' | 'production_paper' | 'deprecated';
  config: QuantDeclarativeStrategyConfig;
}) {
  return postJson<{
    strategy_id: string;
    version: string;
    name: string;
    config_sha256: string;
    universe_id: string;
  }>('/api/v2/quant/strategies', payload);
}

export function fetchQuantStrategyDetail(strategyId: string) {
  return getJson<QuantStrategyDetail>(`/api/v2/quant/strategies/${encodeURIComponent(strategyId)}`);
}

export function fetchQuantLineage(
  kind: string,
  entityId: string,
  params?: { version?: string; direction?: 'upstream' | 'downstream' | 'both' },
) {
  const qs = new URLSearchParams();
  if (params?.version) qs.set('version', params.version);
  if (params?.direction) qs.set('direction', params.direction);
  const query = qs.toString();
  return getJson<QuantLineageDag>(
    `/api/v2/quant/lineage/${encodeURIComponent(kind)}/${encodeURIComponent(entityId)}${query ? `?${query}` : ''}`,
  );
}

export function runQuantBacktest(payload: {
  strategy_id: string;
  strategy_version?: string | null;
  engine_type: 'vectorized' | 'event_astock';
  universe_id?: string | null;
  benchmark_code?: string;
  start_date?: string | null;
  end_date?: string | null;
  initial_capital?: number;
  execution_price_mode?: 'next_open' | 'vwap' | 'close';
  commission_rate?: number;
  min_commission?: number;
  stamp_duty_rate?: number;
  slippage_bps?: number;
  max_participation_rate?: number;
  impact_coeff?: number;
  exclude_unlock_30d_ratio_gt?: number | null;
  risk_free_rate?: number;
  strategy_profile?: QuantStrategyProfile;
  oos_split_date?: string | null;
  stock_stop_loss_pct?: number | null;
  trailing_stop_activate_pct?: number | null;
  trailing_stop_drawdown_pct?: number | null;
  hold_prev_limit_up?: boolean;
  cash_parking_mode?: 'none' | 'rf_rate' | 'etf';
  cash_parking_symbol?: string | null;
  mp_dd_control_enabled?: boolean | null;
  mp_dd_step1_threshold?: number | null;
  mp_dd_step1_scale?: number | null;
  mp_dd_step2_threshold?: number | null;
  mp_dd_step2_scale?: number | null;
  mp_rebalance_mode?: 'causal_monthly' | 'static_full_sample' | null;
  mp_cov_lookback_days?: number | null;
  mp_cash_parking_rate_annual?: number | null;
}) {
  return postJson<QuantBacktestRunItem>('/api/v2/quant/backtests/run', payload);
}

export function fetchQuantBacktests(params?: { strategy_id?: string; engine_type?: string; limit?: number }) {
  const qs = new URLSearchParams();
  if (params?.strategy_id) qs.set('strategy_id', params.strategy_id);
  if (params?.engine_type) qs.set('engine_type', params.engine_type);
  if (params?.limit) qs.set('limit', String(params.limit));
  const query = qs.toString();
  return getJson<{ count: number; items: QuantBacktestRunItem[] }>(
    `/api/v2/quant/backtests${query ? `?${query}` : ''}`,
  );
}

export function fetchQuantBacktestDetail(runId: string) {
  return getJson<QuantBacktestRunItem>(`/api/v2/quant/backtests/${encodeURIComponent(runId)}`);
}

export function fetchQuantBacktestTrades(runId: string, params?: { offset?: number; limit?: number; side?: string }) {
  const qs = new URLSearchParams();
  if (params?.offset) qs.set('offset', String(params.offset));
  if (params?.limit) qs.set('limit', String(params.limit));
  if (params?.side) qs.set('side', params.side);
  const query = qs.toString();
  return getJson<{ run_id: string; total: number; items: QuantTradeRecord[] }>(
    `/api/v2/quant/backtests/${encodeURIComponent(runId)}/trades${query ? `?${query}` : ''}`,
  );
}

export function fetchQuantBacktestBlockedOrders(
  runId: string,
  params?: { offset?: number; limit?: number; reason?: string },
) {
  const qs = new URLSearchParams();
  if (params?.offset) qs.set('offset', String(params.offset));
  if (params?.limit) qs.set('limit', String(params.limit));
  if (params?.reason) qs.set('reason', params.reason);
  const query = qs.toString();
  return getJson<{
    run_id: string;
    total: number;
    reason_counts: Record<string, number>;
    items: QuantBlockedOrderRecord[];
  }>(`/api/v2/quant/backtests/${encodeURIComponent(runId)}/blocked-orders${query ? `?${query}` : ''}`);
}

export function fetchQuantBacktestPositions(runId: string, params?: { trade_day?: string; limit?: number }) {
  const qs = new URLSearchParams();
  if (params?.trade_day) qs.set('trade_day', params.trade_day);
  if (params?.limit) qs.set('limit', String(params.limit));
  const query = qs.toString();
  return getJson<{ run_id: string; trade_day: string | null; total: number; items: QuantPositionRecord[] }>(
    `/api/v2/quant/backtests/${encodeURIComponent(runId)}/positions${query ? `?${query}` : ''}`,
  );
}

export function fetchQuantTrialLedger(strategyFamilyId: string, runId?: string | null) {
  const qs = runId ? `?run_id=${encodeURIComponent(runId)}` : '';
  return getJson<QuantTrialLedgerResponse>(`/api/v2/quant/trials/${encodeURIComponent(strategyFamilyId)}${qs}`);
}

export function fetchQuantBacktestBrinson(runId: string) {
  return getJson<QuantBrinsonResponse>(`/api/v2/quant/backtests/${encodeURIComponent(runId)}/brinson`);
}

export function fetchQuantBacktestCapacity(runId: string) {
  return getJson<QuantCapacityResponse>(`/api/v2/quant/backtests/${encodeURIComponent(runId)}/capacity`);
}

// ---------------------------------------------------------------------------
// Package Q3A–Q3D: Risk Model, Optimizers, Python SDK, Sweep, Barra/CPCV, Paper Trading & Bridge
// ---------------------------------------------------------------------------

export interface QuantBarraAttributionResponse {
  run_id?: string;
  benchmark_code?: string;
  benchmark_weight_col: string;
  trading_days: number;
  portfolio_return: number;
  benchmark_return: number;
  total_excess_return: number;
  market_beta_effect: number;
  industry_effect: number;
  total_style_effect: number;
  specific_alpha_effect: number;
  identity_error: number;
  style_effects: Record<string, number>;
  avg_active_style_exposures: Record<string, number>;
  daily_active_exposures: Array<Record<string, number | string>>;
}

export interface QuantCpcvResponse {
  run_ids?: string[];
  n_groups: number;
  k_test_groups: number;
  purge_days: number;
  embargo_days: number;
  path_count: number;
  variant_count: number;
  trading_days: number;
  sample_adequacy: SampleAdequacyDetail;
  pbo_probability: number;
  mean_oos_sharpe: number;
  median_oos_sharpe: number;
  p05_oos_sharpe: number;
  p95_oos_sharpe: number;
  mean_oos_return: number;
  block_bootstrap: {
    n_boot: number;
    block_size: number;
    sharpe_ci: { p05: number; p50: number; p95: number };
    return_ci: { p05: number; p50: number; p95: number };
    prob_positive_sharpe: number;
  };
  paths: Array<{
    path_id: number;
    test_groups: number[];
    train_days: number;
    test_days: number;
    overlap_days: number;
    is_sharpe: number;
    oos_sharpe: number;
    oos_total_return: number;
    oos_nav_curve: number[];
  }>;
}

export interface QuantStressTestResponse {
  run_id?: string;
  start_date?: string;
  end_date?: string;
  trading_days: number;
  sample_adequacy: SampleAdequacyDetail;
  historical_crises: Array<{
    window_id: string;
    name: string;
    start_date: string;
    end_date: string;
    status: 'covered' | 'data_not_covered';
    covered_days?: number;
    metrics: null | {
      days: number;
      cumulative_return: number;
      benchmark_return: number;
      excess_return: number;
      max_drawdown: number;
      daily_win_rate: number;
      worst_day_return: number;
    };
  }>;
  regime_stress_slices: Array<{
    regime_label: string;
    days: number;
    cumulative_return: number;
    benchmark_return: number;
    excess_return: number;
    max_drawdown: number;
    daily_win_rate: number;
    worst_day_return: number;
  }>;
}

export interface QuantParamSweepResponse {
  strategy_id: string;
  strategy_version: string;
  strategy_kind?: string;
  metric: string;
  param_x_name: string;
  param_x_values: Array<number | string>;
  param_y_name: string;
  param_y_values: Array<number | string>;
  matrix: number[][];
  plateau: {
    plateau_score: number;
    best_value: number | null;
    mean_value: number | null;
    std_value: number | null;
  };
  trials_recorded: number;
}

export interface QuantPaperPodLegSummary {
  run_id: string;
  strategy_id: string;
  kind: string;
  pod_weight: number;
  effective_weight: number;
  instrument_count: number;
}

export interface QuantPaperPortfolioConfig {
  strategy_kind?: string;
  multipod_id?: string;
  allocation_method?: string;
  pod_run_ids?: string[];
  pod_weights?: Record<string, number>;
  last_pod_allocation?: {
    multipod_id?: string;
    trade_day?: string;
    current_drawdown?: number;
    dd_scale?: number;
    dd_control_enabled?: boolean;
    total_target_weight?: number;
    legs?: QuantPaperPodLegSummary[];
    degraded_warnings?: string[];
  };
}

export interface QuantPaperPortfolioItem {
  portfolio_id: string;
  name: string;
  strategy_id: string;
  strategy_version: string;
  universe_id: string;
  benchmark_code: string;
  initial_capital: number;
  cash: number;
  latest_equity: number;
  latest_nav: number;
  latest_trade_day: string | null;
  execution_price_mode: string;
  status: string;
  config?: QuantPaperPortfolioConfig;
  created_at: string;
  updated_at?: string;
}

export interface QuantPaperNavPoint {
  portfolio_id: string;
  trade_day: string;
  equity: number;
  cash: number;
  nav: number;
  daily_return: number;
  benchmark_nav: number;
  theoretical_nav: number;
  implementation_shortfall_bps: number;
  holding_count: number;
}

export interface QuantPaperOrderItem {
  order_id: string;
  portfolio_id: string;
  signal_day: string;
  exec_day: string | null;
  instrument_id: string;
  side: string;
  target_weight: number | null;
  requested_qty: number;
  filled_qty: number;
  fill_price: number;
  gross_amount: number;
  commission: number;
  stamp_duty: number;
  status: string;
  block_reason: string | null;
  detail: string;
  adv_20d_yuan?: number | null;
  order_adv_ratio?: number | null;
  suggested_exec_algo?: string;
  estimated_impact_bps?: number | null;
}

export interface QuantPaperPortfolioDetail extends QuantPaperPortfolioItem {
  nav_curve: QuantPaperNavPoint[];
  positions: Array<{
    instrument_id: string;
    total_shares: number;
    sellable_shares: number;
    avg_cost: number;
    last_price: number;
    market_value: number;
    weight: number;
    peak_price?: number | null;
    stop_loss_price?: number | null;
    trailing_stop_price?: number | null;
    alert_status?: 'normal' | 'near_stop_loss' | 'stop_loss_triggered' | 'trailing_stop_triggered' | string;
  }>;
  pending_orders: QuantPaperOrderItem[];
  recent_orders: QuantPaperOrderItem[];
}

export interface QuantStockReferenceResponse {
  instrument_id: string;
  as_of_day: string | null;
  style_exposures: Array<{
    factor_id: string;
    name: string;
    category: string;
    trade_day: string;
    raw_value: number;
    z_score: number;
    percentile: number;
    cross_section_count: number;
  }>;
  paper_holdings: Array<{
    portfolio_id: string;
    name: string;
    strategy_id: string;
    latest_trade_day: string;
    total_shares: number;
    weight: number;
    market_value: number;
  }>;
  adr_05_read_only: boolean;
  adr_05_notice: string;
}

export function registerQuantPythonSdk(payload: {
  strategy_id: string;
  name: string;
  code: string;
  params?: Record<string, unknown>;
  universe_id?: string;
  description?: string;
}) {
  return postJson<{ strategy_id: string; version: string; code_sha256: string; strategy_kind: string }>(
    '/api/v2/quant/strategies/python-sdk/register',
    payload,
  );
}

export function dryRunQuantPythonSdk(payload: {
  strategy_id?: string;
  code: string;
  params?: Record<string, unknown>;
  universe_id?: string;
  initial_capital?: number;
}) {
  return postJson<{ run_id: string; code_sha256: string; sdk_elapsed_seconds: number; kpis: QuantBacktestKpis }>(
    '/api/v2/quant/strategies/python-sdk/dry-run',
    payload,
  );
}

export function fetchQuantBacktestBarra(runId: string) {
  return getJson<QuantBarraAttributionResponse>(
    `/api/v2/quant/backtests/${encodeURIComponent(runId)}/barra-attribution`,
  );
}

export function runQuantCpcv(payload: {
  run_ids: string[];
  n_groups?: number;
  k_test_groups?: number;
  purge_days?: number;
  embargo_days?: number;
}) {
  return postJson<QuantCpcvResponse>('/api/v2/quant/overfit/cpcv', payload);
}

export function fetchQuantBacktestStressTest(runId: string) {
  return getJson<QuantStressTestResponse>(
    `/api/v2/quant/backtests/${encodeURIComponent(runId)}/stress-test`,
  );
}

export function runQuantParamSweep(payload: {
  strategy_id: string;
  param_x_name: string;
  param_x_values: Array<number | string>;
  param_y_name: string;
  param_y_values: Array<number | string>;
  metric?: string;
  universe_id?: string;
  benchmark_code?: string;
  start_date?: string | null;
  end_date?: string | null;
}) {
  return postJson<QuantParamSweepResponse>('/api/v2/quant/backtests/param-sweep', payload);
}

export function fetchQuantPaperPortfolios() {
  return getJson<{ count: number; items: QuantPaperPortfolioItem[] }>('/api/v2/quant/paper/portfolios');
}

export function deployQuantPaperPortfolio(payload: {
  name: string;
  strategy_id: string;
  strategy_version?: string | null;
  initial_capital?: number;
  benchmark_code?: string;
  execution_price_mode?: 'next_open' | 'vwap' | 'close';
}) {
  return postJson<QuantPaperPortfolioItem>('/api/v2/quant/paper/portfolios', payload);
}

export function fetchQuantPaperPortfolioDetail(portfolioId: string) {
  return getJson<QuantPaperPortfolioDetail>(
    `/api/v2/quant/paper/portfolios/${encodeURIComponent(portfolioId)}`,
  );
}

export function advanceQuantPaperPortfolio(portfolioId: string, tradeDay?: string) {
  return postJson<{
    portfolio_id: string;
    trade_day: string;
    already_processed: boolean;
    orders_executed: number;
    orders_blocked: number;
    nav: number;
    equity: number;
    implementation_shortfall_bps: number;
    degraded_warnings?: string[];
  }>(`/api/v2/quant/paper/portfolios/${encodeURIComponent(portfolioId)}/advance`, {
    trade_day: tradeDay ?? null,
  });
}

export function fetchQuantStockReference(symbol: string) {
  return getJson<QuantStockReferenceResponse>(
    `/api/v2/quant/subjective-bridge/stock/${encodeURIComponent(symbol)}`,
  );
}

// ---------------------------------------------------------------------------
// Package Q4A–Q4C: Anti-Leakage Tabular ML, CUDA DL, GP Miner & Multi-Pod
// ---------------------------------------------------------------------------

export interface QuantGpuStatus {
  torch_installed: boolean;
  torch_version: string | null;
  cuda_available: boolean;
  cuda_version: string | null;
  device_name: string;
  total_vram_mb: number;
  allocated_vram_mb: number;
  reserved_vram_mb: number;
  vram_cap_gb: number;
  recommended_device: 'cuda' | 'cpu';
}

export interface QuantMlModelItem {
  model_id: string;
  name: string;
  model_family: string;
  active_version: string;
  feature_ids: string[];
  target_horizon: number;
  sample_adequacy: string;
  not_for_live_paper: boolean;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface QuantShapDrift {
  overall_importance: Record<string, number>;
  top_features: Array<{ feature: string; mean_abs_shap: number }>;
  drift_series: Array<Record<string, unknown> & { fold_id?: number; val_start?: string; val_end?: string }>;
}

export interface QuantTabularTrainResponse {
  train_run_id: string;
  model_id: string;
  model_version: string;
  model_family: string;
  trading_days: number;
  fold_count: number;
  oos_rank_ic: number;
  oos_rank_icir: number;
  sample_adequacy: { level: string; label: string; warnings?: string[] };
  not_for_live_paper: boolean;
  shap: QuantShapDrift;
  folds: Array<Record<string, unknown>>;
}

export interface QuantDlTrainResponse {
  model_id: string;
  train_run_id: string;
  name: string;
  architecture: string;
  effective_days: number;
  sample_adequacy: { level: string; label: string; warnings?: string[] };
  not_for_live_paper: boolean;
  metrics: {
    oos_rank_ic_mean: number;
    oos_icir: number;
    device_used: string;
    peak_vram_mb: number;
    post_cleanup_vram_mb: number;
    graph_edge_count: number;
  };
  epoch_history: Array<{
    epoch: number;
    train_loss: number;
    val_ic: number;
    vram_allocated_mb: number;
    vram_peak_mb: number;
  }>;
  gat_top_edges: Array<{ upstream: string; downstream: string; attention_weight: number }>;
}

export interface QuantGpCandidate {
  candidate_id: string;
  expression: string;
  depth: number;
  train_rank_ic: number;
  train_rank_icir: number;
  oos_rank_ic: number;
  oos_rank_icir: number;
  max_corr_existing: number;
  most_similar_factor: string | null;
  fitness: number;
  audit_passed: boolean;
  lookahead_max_diff: number;
  review_status: 'candidate' | 'adopted' | 'discarded';
  adopted_factor_id: string | null;
}

export interface QuantGpJobItem {
  job_id: string;
  name: string;
  universe_id: string;
  generations_completed: number;
  total_evaluated: number;
  candidates: QuantGpCandidate[];
  status: string;
  created_at: string;
}

export interface QuantMultiPodItem {
  multipod_id: string;
  strategy_id?: string;
  backtest_run_id?: string | null;
  name: string;
  allocation_method: 'fixed' | 'inv_volatility' | 'risk_parity' | 'max_diversification' | 'bandit_dynamic';
  rebalance_mode?: 'causal_monthly' | 'static_full_sample';
  lookahead_free?: boolean;
  run_ids: string[];
  weights: Record<string, number>;
  weight_history?: Array<{ trade_day: string; weights: Record<string, number> }>;
  correlation: { pod_ids: string[]; matrix: number[][] };
  dd_control: {
    dd_control_enabled?: boolean;
    dd_step1_threshold: number;
    dd_step1_scale: number;
    dd_step2_threshold: number;
    dd_step2_scale: number;
    rebalance_mode?: 'causal_monthly' | 'static_full_sample';
    cov_lookback_days?: number;
    rebalance_cost_bps?: number;
    cash_parking_rate_annual?: number;
    benchmark_code?: string;
    backtest_run_id?: string | null;
    lookahead_free?: boolean;
  };
  kpis: {
    total_return: number;
    annual_return: number;
    annual_volatility: number;
    sharpe: number;
    max_drawdown: number;
    calmar: number;
    trading_days: number;
    dd_scaling_days: number;
    avg_exposure: number;
    lookahead_free?: boolean;
    rebalance_mode?: 'causal_monthly' | 'static_full_sample';
    yearly_breakdown?: Array<{
      year: string;
      trading_days: number;
      strategy_return: number;
      sharpe: number;
      max_drawdown: number;
    }>;
  };
  yearly_breakdown?: Array<{
    year: string;
    trading_days: number;
    strategy_return: number;
    sharpe: number;
    max_drawdown: number;
  }>;
  curve: Array<{
    trade_day: string;
    nav: number;
    unscaled_nav: number;
    drawdown: number;
    exposure: number;
  }>;
  created_at: string;
}

export function fetchQuantMlGpuStatus() {
  return getJson<QuantGpuStatus>('/api/v2/quant/ml/gpu-status');
}

export function fetchQuantMlModels() {
  return getJson<{ count: number; items: QuantMlModelItem[] }>('/api/v2/quant/ml/models');
}

export function trainQuantTabularMl(payload: {
  model_id: string;
  name: string;
  model_family: 'ridge' | 'lasso' | 'elasticnet' | 'lightgbm_reg' | 'lightgbm_binary' | 'lightgbm_lambdarank';
  feature_ids: string[];
  universe_id?: string;
  target_horizon?: number;
  train_days?: number;
  val_days?: number;
  embargo_days?: number;
  mode?: 'rolling' | 'expanding';
}) {
  return postJson<QuantTabularTrainResponse>('/api/v2/quant/ml/train-tabular', payload);
}

export function trainQuantDlModel(payload: {
  model_name: string;
  architecture: 'mlp' | 'gru' | 'transformer' | 'industry_chain_gat';
  feature_factor_ids: string[];
  universe_id?: string;
  horizon_days?: number;
  seq_len?: number;
  hidden_dim?: number;
  epochs?: number;
  loss_type?: 'ic_loss' | 'cosine_rank';
  device?: 'auto' | 'cuda' | 'cpu';
  max_vram_gb?: number;
  train_window_days?: number;
  val_window_days?: number;
  step_days?: number;
  embargo_days?: number;
}) {
  return postJson<QuantDlTrainResponse>('/api/v2/quant/ml/train-dl', payload);
}

export function runQuantGpMining(payload: {
  job_name: string;
  universe_id?: string;
  population_size?: number;
  generations?: number;
  max_depth?: number;
  horizon_days?: number;
  top_k_candidates?: number;
}) {
  return postJson<QuantGpJobItem>('/api/v2/quant/gp/mine', payload);
}

export function fetchQuantGpJobs() {
  return getJson<{ count: number; items: QuantGpJobItem[] }>('/api/v2/quant/gp/jobs');
}

export function reviewQuantGpCandidate(
  jobId: string,
  payload: { candidate_id: string; action: 'adopt' | 'discard'; factor_name?: string },
) {
  return postJson<{
    job_id: string;
    candidate_id: string;
    review_status: string;
    adopted_factor_id: string | null;
  }>(`/api/v2/quant/gp/jobs/${encodeURIComponent(jobId)}/review`, payload);
}

export function composeQuantMultiPod(payload: {
  name: string;
  run_ids: string[];
  allocation_method: 'fixed' | 'inv_volatility' | 'risk_parity' | 'max_diversification' | 'bandit_dynamic';
  bandit_algorithm?: 'exp3_ix' | 'decay_linucb';
  dd_control_enabled?: boolean;
  dd_step1_threshold?: number;
  dd_step1_scale?: number;
  dd_step2_threshold?: number;
  dd_step2_scale?: number;
  rebalance_mode?: 'causal_monthly' | 'static_full_sample';
  cov_lookback_days?: number;
  rebalance_cost_bps?: number;
  cash_parking_rate_annual?: number;
  benchmark_code?: string;
  start_date?: string | null;
  end_date?: string | null;
  oos_split_date?: string | null;
  risk_free_rate?: number;
  persist_backtest_run?: boolean;
}) {
  return postJson<QuantMultiPodItem>('/api/v2/quant/multipod/compose', payload);
}

export function fetchQuantMultiPods() {
  return getJson<{ count: number; items: QuantMultiPodItem[] }>('/api/v2/quant/multipod');
}

// ---------------------------------------------------------------------------
// Package Q5A–Q5C: Intraday Microstructure, Event Study CAR & Multi-Asset Hedge
// ---------------------------------------------------------------------------

export interface QuantIntradayCatalog {
  factor_count: number;
  factors: Array<{
    factor_id: string;
    name: string;
    source_freq: string;
    category: string;
    description: string;
  }>;
  available_partitions: { stocks_5m: string[]; cn_tick: string[] };
  tick_red_lines: string[];
}

export interface QuantEventStudyResponse {
  event_source: string;
  model: 'market_adjusted' | 'capm';
  benchmark_code?: string;
  pre_days?: number;
  post_days?: number;
  matched_events: number;
  final_car?: number;
  final_t_stat?: number;
  final_p_value?: number;
  curve: Array<{
    tau: number;
    n_valid: number;
    aar: number;
    car: number;
    t_stat: number;
    p_value: number;
    ci95_low: number;
    ci95_high: number;
  }>;
  regime_slices: Record<string, { n_events: number; final_car: number; t_stat: number }>;
  sub_type_slices: Record<string, { n_events: number; final_car: number; t_stat: number }>;
}

export interface QuantMultiAssetBacktestResponse {
  asset_class: 'cn_etf' | 'cn_cb';
  pod_run_id?: string | null;
  engine_type?: string;
  stamp_duty_paid: number;
  lot_size: number;
  t_plus_0: boolean;
  kpis: {
    total_return: number;
    annual_return: number;
    sharpe: number;
    max_drawdown: number;
    total_trades: number;
    trading_days: number;
  };
  curve: Array<{ trade_day: string; nav: number; positions: number }>;
}

export interface QuantFuturesHedgeResponse {
  run_id: string;
  pod_run_id?: string | null;
  engine_type?: string;
  variety: 'IF' | 'IH' | 'IC' | 'IM';
  multiplier: number;
  hedge_ratio: number;
  dynamic_beta: boolean;
  summary: {
    unhedged_total_return: number;
    hedged_total_return: number;
    hedged_max_drawdown: number;
    unhedged_beta: number;
    hedged_beta: number;
    roll_count: number;
    total_futures_fees_yuan: number;
    total_basis_roll_drag_yuan: number;
  };
  curve: Array<{
    trade_day: string;
    unhedged_nav: number;
    hedged_nav: number;
    futures_lots: number;
    contract_code?: string;
    margin_ratio_used: number;
  }>;
}

export interface QuantOptionsIvTimingResponse {
  source: string;
  variety: string | null;
  count: number;
  latest: {
    trade_day: string;
    atm_iv: number;
    iv_percentile: number;
    timing_scaler: number;
    iv_regime: string;
  } | null;
  series: Array<{
    trade_day: string;
    atm_iv: number;
    iv_percentile: number;
    timing_scaler: number;
    iv_regime: string;
  }>;
}

export function fetchQuantIntradayCatalog() {
  return getJson<QuantIntradayCatalog>('/api/v2/quant/intraday/catalog');
}

export function runQuantIntradayAggregate(payload: {
  source: '5m' | 'tick' | 'both';
  month?: string | null;
  persist_to_lake?: boolean;
  max_files?: number;
}) {
  return postJson<{
    source: string;
    month: string | null;
    elapsed_seconds: number;
    factors: Array<{ factor_id: string; source_freq: string; files_processed: number; rows: number; non_null_rows: number }>;
  }>('/api/v2/quant/intraday/aggregate', payload);
}

export function runQuantEventStudy(payload: {
  event_source: 'cn_lhb' | 'cn_earnings_preann' | 'cn_equity_holdertrade' | 'imai_revision' | 'serendipity_news';
  model: 'market_adjusted' | 'capm';
  pre_days?: number;
  post_days?: number;
  max_events?: number;
}) {
  return postJson<QuantEventStudyResponse>('/api/v2/quant/event-study/run', payload);
}

export function runQuantMultiAssetBacktest(payload: {
  asset_class: 'cn_etf' | 'cn_cb';
  top_k?: number;
  lookback_days?: number;
  rebalance_interval?: number;
  initial_capital?: number;
  symbols?: string[];
  persist_as_pod?: boolean;
}) {
  return postJson<QuantMultiAssetBacktestResponse>('/api/v2/quant/multi-asset/backtest', payload);
}

export function runQuantFuturesHedge(payload: {
  run_id: string;
  variety: 'IF' | 'IH' | 'IC' | 'IM';
  hedge_ratio: number;
  dynamic_beta?: boolean;
  margin_ratio?: number;
  persist_as_pod?: boolean;
}) {
  return postJson<QuantFuturesHedgeResponse>('/api/v2/quant/multi-asset/futures-hedge', payload);
}

export function fetchQuantOptionsIvTiming(source: 'index' | 'etf' = 'index') {
  return getJson<QuantOptionsIvTimingResponse>(`/api/v2/quant/options/iv-timing?source=${source}`);
}

// ---------------------------------------------------------------------------
// Package Q6A–Q6E: AI Quant Copilot, Local GPU NLP Alpha, Causal HMM, DFL & Bandit
// ---------------------------------------------------------------------------

export interface QuantCopilotSlotItem {
  provider: string;
  slot_index: number;
  label: string;
  env_key_name: string;
  configured: boolean;
  health_status: string;
  last_checked_at: string | null;
  recent_calls_7d: number;
  recent_errors_7d: number;
}

export interface QuantCopilotStatusResponse {
  generated_at: string;
  confirm_paid_llm_required: boolean;
  auto_submit_allowed: boolean;
  mock_transport_active: boolean;
  supported_providers: string[];
  default_provider: string;
  total_copilot_runs: number;
  copilot_slots: QuantCopilotSlotItem[];
  security_note: string;
}

export interface QuantPaperToFactorResponse {
  copilot_run_id: string;
  status: 'succeeded' | 'blocked' | 'failed';
  lifecycle_status: 'draft';
  requires_human_review: boolean;
  can_register_as_validated: boolean;
  lookahead_passed: boolean;
  audit_status: string;
  repair_rounds: number;
  repair_history: Array<{ round: number; code_or_expr: string; error: string }>;
  draft: {
    compute_mode: 'dsl' | 'python_panel';
    registry_compute_mode: 'dsl' | 'python_code';
    code_or_expr: string;
    name: string;
    category: string;
    hypothesis: string;
    direction: number;
    provenance: {
      source_kind: string;
      paper_title: string;
      authors: string;
      year: number | null;
      formula_excerpt: string;
      notes: string;
    };
  } | null;
  audit_report: {
    audit_status: string;
    lookahead_passed: boolean;
    lookahead?: { passed: boolean; reason?: string | null; max_abs_diff?: number | null };
    warnings?: string[];
  } | null;
  registered_factor?: QuantFactorRegisterResponse | null;
  ai_memo?: QuantFactorAiMemo | null;
  auto_register_warning?: string | null;
  error_message?: string;
  dictionary_meta: {
    dsl_operator_count: number;
    pit_panel_column_count: number;
    qdc_catalog_column_count: number;
  };
  execution: {
    provider: string;
    model: string;
    slot_index: number;
    is_mock: boolean;
    prompt_tokens: number;
    completion_tokens: number;
    latency_ms: number;
  };
  created_at: string;
}

export interface PostmortemFactorAdjustment {
  factor_id: string;
  action: 'flip_direction' | 'remove' | 'move_to_gate' | 'adjust_weight';
  value?: number;
}

export interface PostmortemSuggestedConfigPatch {
  top_n?: number;
  rebalance_freq?: 'daily' | 'weekly' | 'biweekly' | 'monthly';
  max_single_weight?: number;
  max_industry_weight?: number;
  enable_guojiutiao_basic?: boolean;
  timing_overlay_mode?: 'none' | 'thermometer' | 'causal_hmm' | 'vol_rsrs' | 'market_breadth' | 'macro_erp';
  factor_adjustments?: PostmortemFactorAdjustment[];
  backtest_risk_patch?: {
    stock_stop_loss_pct?: number;
    cash_parking_mode?: 'none' | 'rf_rate' | 'etf';
  };
}

export interface QuantPostmortemResponse {
  copilot_run_id: string;
  run_id: string | null;
  paper_portfolio_id: string | null;
  strategy_id?: string | null;
  strategy_version?: string | null;
  current_strategy_config?: QuantDeclarativeStrategyConfig | null;
  input_payload_bytes: number;
  input_budget_bytes: number;
  verdict: 'approve_prototype' | 'tighten_constraints' | 'hold_for_more_data' | 'reject';
  executive_summary: string;
  risk_flags: Array<{ code: string; severity: 'high' | 'medium' | 'low'; title: string; evidence: string }>;
  tuning_recommendations: Array<{
    parameter: string;
    current_signal: string;
    suggested_action: string;
    expected_impact: string;
  }>;
  suggested_config_patch?: PostmortemSuggestedConfigPatch;
  patch_summary?: string;
  obsidian_markdown: string;
  obsidian_export_mode: 'clipboard_only';
  execution: {
    provider: string;
    model: string;
    slot_index: number;
    is_mock: boolean;
    latency_ms: number;
  };
  created_at: string;
}

export interface CopilotFactorDossierMemoResponse {
  copilot_run_id: string | null;
  status: 'succeeded' | 'cached';
  generated_count: number;
  cached_count: number;
  llm_calls_made: number;
  prompt_bytes: number;
  items: Array<{
    factor_id: string;
    cached: boolean;
    ai_memo: QuantFactorAiMemo;
  }>;
  execution: {
    provider: string;
    model: string;
    slot_index: number;
    is_mock: boolean;
    prompt_tokens: number;
    completion_tokens: number;
    latency_ms: number;
  } | null;
  created_at: string;
}

export interface CopilotStrategyArchitectResponse {
  copilot_run_id: string;
  status: 'succeeded';
  requires_human_review: boolean;
  auto_registered: boolean;
  auto_deployed: boolean;
  input_payload_bytes: number;
  input_budget_bytes: number;
  strategy_name_suggestion: string;
  strategy_profile: 'index_enhancement' | 'absolute_return' | 'multi_asset';
  rationale_markdown: string;
  role_assignment_explanation: {
    ranking_factors: string;
    gate_factors: string;
    risk_controls: string;
  };
  declarative_config: QuantDeclarativeStrategyConfig;
  backtest_suggestions: {
    oos_split_date: string;
    stock_stop_loss_pct: number;
    cash_parking_mode: 'none' | 'rf_rate' | 'etf';
    notes: string;
  };
  sanitization_warnings: string[];
  execution: {
    provider: string;
    model: string;
    slot_index: number;
    is_mock: boolean;
    prompt_tokens: number;
    completion_tokens: number;
    latency_ms: number;
  };
  created_at: string;
}

export interface QuantBlViewDraftItem {
  view_id: string;
  target_kind: 'stock' | 'sector' | 'domain' | 'theme';
  target_code: string;
  view_type: 'absolute' | 'relative';
  expected_rel_return: number;
  confidence_0_1: number;
  rationale: string;
  evidence_refs: Array<{ news_id: string; title: string; event_date?: string }>;
  requires_human_approval: boolean;
  approved: boolean;
}

export interface QuantBlViewsDraftResponse {
  copilot_run_id: string | null;
  status: string;
  requires_human_approval: boolean;
  subjective_score_mutated: boolean;
  strategy_weights_mutated: boolean;
  adr_note?: string;
  lookback_days: number;
  frozen_article_count: number;
  domain_snapshot_count: number;
  summary: string;
  views: QuantBlViewDraftItem[];
  created_at: string;
}

export interface QuantAlphaEvolveCandidate {
  candidate_id: string;
  round_no: number;
  name: string;
  dsl_expr: string;
  rationale: string;
  hypothesis: string;
  direction: number;
  status: 'candidate' | 'blocked_lookahead' | 'redundant' | 'failed_eval' | 'adopted' | 'rejected';
  lookahead_passed: boolean;
  lookahead_reason?: string | null;
  metrics: {
    trading_days?: number;
    rank_ic_mean?: number;
    rank_icir?: number;
    t_stat?: number;
    top_turnover_mean?: number;
  };
  max_abs_corr: number;
  most_similar_factor: string | null;
  redundant: boolean;
  trial_id: string;
  error?: string | null;
  adopted_factor_id?: string | null;
}

export interface QuantAlphaEvolveSession {
  session_id: string;
  name: string;
  research_goal: string;
  initial_hypothesis: string;
  universe_id: string;
  strategy_family_id: string;
  max_rounds: number;
  current_round: number;
  total_trials: number;
  status: 'active' | 'completed' | 'archived';
  rounds: Array<{
    round_no: number;
    round_hypothesis: string;
    trials_added: number;
    candidates: QuantAlphaEvolveCandidate[];
    created_at: string;
  }>;
  candidates: QuantAlphaEvolveCandidate[];
  created_at: string;
  updated_at: string;
}

export interface QuantNlpAlphaCatalogResponse {
  generated_at: string;
  zero_token_cost: boolean;
  adr_note: string;
  model_status: {
    model_path: string;
    model_name: string;
    model_exists: boolean;
    safetensors_exists: boolean;
    ready: boolean;
    local_files_only: boolean;
    zero_token_cost: boolean;
    vram_cap_gb: number;
    gpu: QuantGpuStatus;
  };
  count: number;
  items: Array<{
    factor_id: string;
    name: string;
    category: string;
    source_tables: string[];
    hypothesis: string;
    direction: number;
    intraday_usable: boolean;
    cached: boolean;
    parquet_rel_path: string | null;
    cached_rows: number;
    date_range: string[];
  }>;
}

export interface QuantNlpAlphaBuildResponse {
  status: string;
  start_date: string;
  end_date: string;
  reports_scanned: number;
  news_scanned: number;
  unique_texts_encoded: number;
  worker_profile: {
    device: string;
    device_name: string;
    elapsed_seconds: number;
    peak_vram_mb: number;
    post_exit_host_vram_mb: number;
    local_files_only: boolean;
    zero_token_cost: boolean;
  };
  factors: Array<{
    factor_id: string;
    name: string;
    row_count: number;
    unique_instruments: number;
    unique_days: number;
    parquet_rel_path: string;
  }>;
}

export interface QuantCausalHmmResponse {
  status: string;
  n_states: number;
  state_labels: string[];
  trading_days: number;
  causal_mode: string;
  refit_count: number;
  latest_state: {
    trade_day: string;
    dominant_state: number;
    dominant_label: string;
    probs: number[];
    mkt_ret: number;
    realized_vol: number;
    breadth: number;
  } | null;
  state_distribution: Record<string, number>;
  series: Array<{
    trade_day: string;
    dominant_state: number;
    dominant_label: string;
    probs: number[];
    mkt_ret: number;
    realized_vol: number;
    breadth: number;
  }>;
  sample_adequacy: SampleAdequacyDetail;
  not_for_live_paper: boolean;
  adr_note: string;
  created_at: string;
}

export interface QuantDflTrainResponse {
  status: string;
  model_id: string;
  train_run_id: string;
  name: string;
  sub_family: string;
  device: string;
  device_name: string;
  trading_days: number;
  instrument_count: number;
  fold_count: number;
  turnover_cost_bps: number;
  max_single_weight: number;
  oos_net_sharpe_annual: number;
  oos_avg_turnover: number;
  peak_vram_mb: number;
  post_exit_host_vram_mb: number;
  sample_adequacy: SampleAdequacyDetail;
  not_for_live_paper: boolean;
  adr_note: string;
  created_at: string;
}

export function fetchQuantCopilotStatus() {
  return getJson<QuantCopilotStatusResponse>('/api/v2/quant/copilot/status');
}

export function compileQuantPaperToFactor(payload: {
  paper_text: string;
  paper_title?: string;
  authors?: string;
  year?: number | null;
  source_kind?: 'academic_paper' | 'broker_report' | 'in_house' | 'paid_vendor';
  preferred_mode?: 'auto' | 'dsl' | 'python_panel';
  provider?: 'deepseek' | 'qwen' | 'volcengine_ark' | 'zhipu' | 'custom';
  model?: string | null;
  confirm_paid_llm: boolean;
  max_repair_rounds?: number;
  auto_register_and_dossier?: boolean;
  generate_ai_memo?: boolean;
  factor_id_hint?: string | null;
}) {
  return postJson<QuantPaperToFactorResponse>('/api/v2/quant/copilot/paper-to-factor', payload);
}

export function generateQuantFactorDossierMemos(payload: {
  factor_ids: string[];
  provider?: 'deepseek' | 'qwen' | 'volcengine_ark' | 'zhipu' | 'custom';
  model?: string | null;
  confirm_paid_llm: boolean;
  force_regenerate?: boolean;
  auto_build_missing_dossier?: boolean;
}) {
  return postJson<CopilotFactorDossierMemoResponse>('/api/v2/quant/copilot/factor-dossier-memo', payload);
}

export function architectQuantStrategy(payload: {
  goal_text: string;
  universe_hint?: string | null;
  risk_preference?: 'conservative' | 'balanced' | 'aggressive';
  preferred_factor_ids?: string[] | null;
  provider?: 'deepseek' | 'qwen' | 'volcengine_ark' | 'zhipu' | 'custom';
  model?: string | null;
  confirm_paid_llm: boolean;
}) {
  return postJson<CopilotStrategyArchitectResponse>('/api/v2/quant/copilot/strategy-architect', payload);
}

export function runQuantCopilotPostmortem(payload: {
  run_id?: string | null;
  paper_portfolio_id?: string | null;
  extra_context?: Record<string, unknown>;
  provider?: 'deepseek' | 'qwen';
  confirm_paid_llm: boolean;
}) {
  return postJson<QuantPostmortemResponse>('/api/v2/quant/copilot/postmortem', payload);
}

export function draftQuantBlViews(payload: {
  lookback_days?: number;
  domain_ids?: string[];
  max_views?: number;
  provider?: 'deepseek' | 'qwen';
  confirm_paid_llm: boolean;
}) {
  return postJson<QuantBlViewsDraftResponse>('/api/v2/quant/copilot/bl-views-draft', payload);
}

export function fetchQuantAlphaEvolveSessions(limit = 30) {
  return getJson<{ count: number; items: QuantAlphaEvolveSession[] }>(
    `/api/v2/quant/copilot/evolve/sessions?limit=${limit}`,
  );
}

export function createQuantAlphaEvolveSession(payload: {
  name: string;
  research_goal: string;
  initial_hypothesis?: string;
  universe_id?: string;
  max_rounds?: number;
  candidates_per_round?: number;
  corr_dedup_threshold?: number;
}) {
  return postJson<QuantAlphaEvolveSession>('/api/v2/quant/copilot/evolve/sessions', payload);
}

export function stepQuantAlphaEvolveSession(
  sessionId: string,
  payload: {
    confirm_paid_llm: boolean;
    provider?: 'deepseek' | 'qwen';
    user_guidance?: string;
  },
) {
  return postJson<{
    copilot_run_id: string;
    session_id: string;
    round_no: number;
    max_rounds: number;
    session_status: string;
    round_hypothesis: string;
    trials_added: number;
    total_trials: number;
    candidates: QuantAlphaEvolveCandidate[];
    auto_promoted_to_validated: boolean;
  }>(`/api/v2/quant/copilot/evolve/sessions/${encodeURIComponent(sessionId)}/step`, payload);
}

export function adoptQuantAlphaEvolveCandidate(
  sessionId: string,
  payload: {
    candidate_id: string;
    action: 'adopt' | 'reject';
    factor_id?: string;
    name?: string;
    target_status?: 'draft' | 'testing' | 'validated';
  },
) {
  return postJson<{
    session_id: string;
    candidate_id: string;
    action: string;
    status: string;
    factor_id: string | null;
  }>(`/api/v2/quant/copilot/evolve/sessions/${encodeURIComponent(sessionId)}/adopt`, payload);
}

export function fetchQuantNlpAlphaCatalog() {
  return getJson<QuantNlpAlphaCatalogResponse>('/api/v2/quant/nlp-alpha/catalog');
}

export function buildQuantNlpAlphaFactors(payload: {
  factor_ids?: Array<'nlp_report_sentiment_delta' | 'nlp_analyst_dispersion' | 'nlp_news_novelty'>;
  start_date?: string;
  end_date?: string;
  device_pref?: 'auto' | 'cuda' | 'cpu';
  batch_size?: number;
  max_reports?: number;
  max_news?: number;
}) {
  return postJson<QuantNlpAlphaBuildResponse>('/api/v2/quant/nlp-alpha/build', payload);
}

export function fitQuantCausalHmm(payload: {
  n_states?: number;
  min_warmup_days?: number;
  refit_interval_days?: number;
}) {
  return postJson<QuantCausalHmmResponse>('/api/v2/quant/regime/hmm-fit', payload);
}

export function trainQuantDflPortfolio(payload: {
  name?: string;
  feature_columns?: string[];
  universe_id?: string;
  max_stocks?: number;
  max_single_weight?: number;
  turnover_cost_bps?: number;
  epochs?: number;
  n_splits?: number;
  device_pref?: 'auto' | 'cuda' | 'cpu';
}) {
  return postJson<QuantDflTrainResponse>('/api/v2/quant/ml/train-dfl', payload);
}

// ---------------------------------------------------------------------------
// SOP 23 Package O1: 5 Serendipity Out-of-the-Box PIT Builtin Factors (0 LLM)
// ---------------------------------------------------------------------------

export interface SerendipityBuiltinFactorItem {
  factor_id: string;
  name: string;
  category: string;
  direction: number;
  intraday_usable: boolean;
  hypothesis: string;
  data_sources: string[];
  adr_notes: string;
  data_ready: boolean;
  readiness_detail: string;
  registered: boolean;
  registered_status: string | null;
  active_version: string | null;
  updated_at: string | null;
}

export interface SerendipityBuiltinFactorsCatalogResponse {
  count: number;
  registered_count: number;
  ready_count: number;
  pit_ready: boolean;
  network_revision: number | null;
  items: SerendipityBuiltinFactorItem[];
  writes_performed: boolean;
  llm_calls: number;
  as_of: string;
}

export interface SerendipityBuiltinRegisterResultItem {
  factor_id: string;
  name: string;
  version: string | null;
  status: string | null;
  parquet_rel_path: string | null;
  lookahead_passed: boolean;
  audit_status: string | null;
  row_count: number | null;
  valid_rows: number | null;
}

export interface SerendipityBuiltinRegisterResponse {
  requested_count: number;
  registered_count: number;
  results: SerendipityBuiltinRegisterResultItem[];
  llm_calls: number;
  as_of: string;
}

export function fetchSerendipityBuiltinFactors() {
  return getJson<SerendipityBuiltinFactorsCatalogResponse>('/api/v2/quant/factors/serendipity-builtin');
}

export function registerSerendipityBuiltinFactors(payload?: {
  factor_ids?: string[];
  start_date?: string;
  end_date?: string;
  auto_promote_if_passed?: boolean;
}) {
  return postJson<SerendipityBuiltinRegisterResponse>(
    '/api/v2/quant/factors/serendipity-builtin/register',
    payload ?? {},
  );
}

export function runQuantFactorOrthogonalityCheck(payload: {
  factor_id: string;
  factor_version?: string;
  start_date?: string;
  end_date?: string;
  primary_horizon?: number;
  max_sample_days?: number;
  top_k?: number;
  orthogonalize_top_n?: number;
}) {
  return postJson<QuantFactorOrthogonalityResponse>('/api/v2/quant/factors/orthogonality-check', payload);
}

// ---------------------------------------------------------------------------
// Package QD1–QD4: One-Click 6-Group Factor Diagnostic & Multi-Factor Tournament (0 LLM)
// ---------------------------------------------------------------------------

export interface QuantDiagnosticFactorMeta {
  factor_id: string;
  name: string;
  category: string;
  compute_mode: string;
  source_kind: string;
  status: string;
  active_version: string;
  is_traditional_baseline: boolean;
}

export interface QuantDiagnosticGroupRow {
  group_key:
    | 'all_a_neutral'
    | 'all_a_raw'
    | 'hs300_neutral'
    | 'zz500_neutral'
    | 'zz1000_neutral'
    | 'all_a_rank'
    | string;
  label: string;
  universe_id: string;
  neutralized: boolean;
  standardize_method: string;
  valid_days: number;
  avg_stocks: number | null;
  rank_ic_mean: number | null;
  rank_icir: number | null;
  rank_ic_nw_t: number | null;
  rank_ic_win_rate: number | null;
  monotonicity_score: number | null;
  is_strictly_monotonic: boolean;
  top_turnover_mean: number | null;
  ew_ls_annualized_return: number | null;
  vw_ls_annualized_return: number | null;
  cost_20bps_ls_annualized_return: number | null;
  cost_20bps_top_annualized_return: number | null;
}

export interface QuantSingleFactorDiagnosticRequest {
  factor_id: string;
  factor_version?: string;
  start_date?: string;
  end_date?: string;
  auto_peak_horizon?: boolean;
  primary_horizon?: number;
  horizons?: number[];
  include_orthogonality?: boolean;
  ortho_max_sample_days?: number;
}

export interface QuantSingleFactorDiagnosticResponse {
  factor_id: string;
  factor_version: string;
  factor_meta: QuantDiagnosticFactorMeta;
  hygiene_defaults: {
    winsorize: string;
    winsorize_method: string;
    winsorize_n: number;
    nan_policy: string;
    standardize: string;
    n_quantiles: number;
    min_listed_days: number;
    exclude_st: boolean;
    exclude_suspended: boolean;
    exclude_one_word_limit: boolean;
  };
  start_date: string;
  end_date: string;
  trading_days: number;
  sample_adequacy: string;
  sample_adequacy_detail: SampleAdequacyDetail;
  auto_peak_horizon: boolean;
  best_horizon: number;
  suggested_direction: 1 | -1;
  best_universe_key: string | null;
  neutralization_retention: number | null;
  horizon_decay: QuantSingleFactorEvalResponse['horizon_decay'];
  groups: QuantDiagnosticGroupRow[];
  primary_detail: QuantSingleFactorEvalResponse;
  orthogonality: QuantFactorOrthogonalityResponse | null;
  writes_performed: boolean;
  llm_calls: number;
  elapsed_seconds: number;
  created_at: string;
}

export interface QuantTournamentRow {
  factor_id: string;
  name: string;
  category: string;
  compute_mode: string;
  source_kind: string;
  is_traditional_baseline: boolean;
  best_horizon: number;
  suggested_direction: 1 | -1;
  valid_days: number;
  rank_ic_mean: number | null;
  abs_rank_ic_mean: number | null;
  rank_icir: number | null;
  abs_rank_icir: number | null;
  rank_ic_nw_t: number | null;
  rank_ic_win_rate: number | null;
  monotonicity_score: number | null;
  is_strictly_monotonic: boolean;
  top_turnover_mean: number | null;
  ew_ls_annualized_return: number | null;
  vw_ls_annualized_return: number | null;
  cost_20bps_ls_annualized_return: number | null;
  sample_adequacy: string;
}

export interface QuantTournamentRequest {
  factor_ids?: string[];
  universe_id?: string;
  neutralize?: boolean;
  auto_peak_horizon?: boolean;
  primary_horizon?: number;
  horizons?: number[];
  start_date?: string;
  end_date?: string;
  corr_max_sample_days?: number;
}

export interface QuantTournamentResponse {
  universe_id: string;
  neutralized: boolean;
  auto_peak_horizon: boolean;
  evaluated_count: number;
  skipped_factors: Array<{ factor_id: string; reason: string }>;
  trading_days: number;
  sample_adequacy: string;
  sample_adequacy_detail: SampleAdequacyDetail;
  rows: QuantTournamentRow[];
  correlation: QuantCorrelationMatrixResponse;
  recommended_low_corr_ids: string[];
  recommendation_rationale: string;
  writes_performed: boolean;
  llm_calls: number;
  elapsed_seconds: number;
  created_at: string;
}

export function runQuantSingleFactorDiagnostic(payload: QuantSingleFactorDiagnosticRequest) {
  return postJson<QuantSingleFactorDiagnosticResponse>(
    '/api/v2/quant/evaluations/single-factor-diagnostic',
    payload,
  );
}

export function runQuantFactorTournament(payload: QuantTournamentRequest = {}) {
  return postJson<QuantTournamentResponse>('/api/v2/quant/evaluations/tournament', payload);
}

export function deleteQuantFactor(factorId: string) {
  return deleteJson<{ deleted: boolean; factor_id: string; cache_removed: boolean }>(
    `/api/v2/quant/factors/${encodeURIComponent(factorId)}`,
  );
}

export function updateQuantStrategyStatus(
  strategyId: string,
  payload: {
    status: QuantFactorStatus;
    curated_note?: string;
    strategy_role?: QuantStrategyRole | '';
    study_note?: string;
  },
) {
  return postJson<{
    strategy_id: string;
    name: string;
    strategy_kind: string;
    previous_status: string;
    status: QuantFactorStatus;
    source_metadata: Record<string, unknown>;
    updated_at: string;
  }>(`/api/v2/quant/strategies/${encodeURIComponent(strategyId)}/status`, payload);
}

export function fetchQuantRegimeArchive(includeFingerprints = true) {
  return getJson<QuantRegimeArchiveResponse>(
    `/api/v2/quant/regimes/archive?include_fingerprints=${includeFingerprints ? 'true' : 'false'}`,
  );
}

export function upsertQuantCustomRegime(payload: QuantRegimeUpsertRequest) {
  return postJson<QuantRegimeUpsertResponse>('/api/v2/quant/regimes/custom', payload);
}

export function deleteQuantCustomRegime(regimeId: string) {
  return deleteJson<{ deleted: boolean; regime_id: string; name?: string | null; llm_calls: number }>(
    `/api/v2/quant/regimes/custom/${encodeURIComponent(regimeId)}`,
  );
}

export function fetchQuantRegimeLeaderboard(
  regimeId: string,
  opts?: {
    sort_by?: 'sharpe' | 'strategy_return' | 'excess_return' | 'annual_return' | 'max_drawdown' | 'drawdown_ratio' | 'calmar';
    limit?: number;
  },
) {
  const sp = new URLSearchParams();
  if (opts?.sort_by) sp.set('sort_by', opts.sort_by);
  if (opts?.limit) sp.set('limit', String(opts.limit));
  const qs = sp.toString();
  return getJson<QuantRegimeLeaderboardResponse>(
    `/api/v2/quant/regimes/${encodeURIComponent(regimeId)}/leaderboard${qs ? `?${qs}` : ''}`,
  );
}

export function deleteQuantStrategy(strategyId: string) {
  return deleteJson<{
    deleted: boolean;
    strategy_id: string;
    removed_backtest_runs: number;
    removed_run_cache_dirs: number;
    deleted_multipod_id: string | null;
  }>(`/api/v2/quant/strategies/${encodeURIComponent(strategyId)}`);
}

export function deleteQuantMultiPod(multipodId: string) {
  return deleteJson<{
    deleted: boolean;
    multipod_id: string;
    strategy_id: string | null;
  }>(`/api/v2/quant/multipod/${encodeURIComponent(multipodId)}`);
}
