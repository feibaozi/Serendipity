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
  latest_rank_icir: number | null;
  latest_rank_ic_mean: number | null;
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
  elapsed_seconds: number;
  created_at: string;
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
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status}${detail ? ` · ${detail.slice(0, 300)}` : ''}`);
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
}) {
  const qs = new URLSearchParams();
  if (params?.category) qs.set('category', params.category);
  if (params?.source_kind) qs.set('source_kind', params.source_kind);
  if (params?.status) qs.set('status', params.status);
  if (params?.compute_mode) qs.set('compute_mode', params.compute_mode);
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

export function seedQuantLiteBarra() {
  return postJson<Record<string, unknown>>('/api/v2/quant/factors/seed-lite-barra');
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
}) {
  return postJson<QuantFactorRegisterResponse>('/api/v2/quant/factors/register', payload);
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
