import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { EvidenceExplanation, FactEvidenceData, TradeConstraintsData, UniverseScope } from './admin';

export interface ScoreFactorV2 {
  factor_id: string;
  label?: string;
  raw_value?: unknown;
  score?: number;
  normalized_score?: number;
  weight?: number;
  contribution?: number;
  contribution_pct?: number | null;
  rule?: string;
  direction?: string;
  source_field?: string | null;
  source_refs?: string[];
  missing?: boolean;
  evidence?: Array<Record<string, unknown>>;
}

export interface ScoreProtocolV2 {
  evaluation_context?: StockEvaluationContext;
  score_type?: string;
  score_name?: string;
  score_version: string;
  score_schema_version?: string;
  as_of?: string;
  total_score: number;
  rating?: string;
  formula?: string;
  methodology?: string;
  analysis?: string;
  weights?: Record<string, number>;
  factors: ScoreFactorV2[];
  source_quality?: Record<string, unknown>;
  quality_status?: string;
  missing_items?: string[];
  disclaimer?: string;
  trade_date?: string | null;
  platform_updated_at?: string | null;
  time_mode?: string | null;
  weights_renormalized?: boolean;
  missing_dimensions?: string[];
  available_dimension_count?: number;
  total_dimension_count?: number;
  formal_text_adjustment?: boolean;
  qdc_five_domains?: Record<string, Record<string, unknown>>;
}

export interface StockProfileData {
  symbol: string;
  profile_at: string;
  as_of_date?: string | null;
  status: string;
  identity: null | Record<string, unknown>;
  quote: null | Record<string, unknown>;
  daily_summary: null | Record<string, unknown>;
  financial_summary: null | Record<string, unknown>;
  financial_boundary?: {
    is_boundary: boolean;
    status: string;
    stock_code: string;
    cell_count: number;
    case_count: number;
    cells: Array<{
      case_id?: string | null;
      report_period?: string | null;
      field?: string | null;
      last_checked_at?: string | null;
      evidence?: Record<string, unknown>;
    }>;
    message?: string | null;
  };
  source_summary: Array<Record<string, unknown>>;
  quality_flags: string[];
  qdc_five_domains?: Record<string, Record<string, unknown>>;
  qdc_watermarks?: Record<string, Record<string, unknown>>;
}

export interface StockSearchItem {
  stock_code: string;
  stock_name?: string | null;
  ts_code?: string | null;
  industry?: string | null;
  market?: string | null;
  exchange?: string | null;
  list_date?: string | null;
}

export interface StockSearchData {
  items: StockSearchItem[];
  count: number;
}

export interface StockScoreData {
  profile: StockProfileData;
  score: ScoreProtocolV2;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
}

export interface StockEvaluationContext {
  stock_code: string;
  score_kind: 'fact' | 'research_fit';
  score_version: string;
  analysis_cutoff: string;
  trade_date: string;
  universe_snapshot_id: string;
  domain_id: string;
  chain_node_id: string;
  config_hash: string;
}

export interface StockEvaluationData {
  context: Record<string, unknown> & {
    analysis_cutoff: string; trade_date: string; universe_snapshot_id: string;
    research_status: string; node_options: Array<{ node_id: string; name: string }>;
  };
  profile: StockProfileData;
  fact_score: ScoreProtocolV2 | null;
  research_fit: ScoreProtocolV2 | null;
  signal: TradeSignalData['signal'] | null;
  fact_evidence: FactEvidenceData | null;
  quality: { status: string; missing_inputs: string[] };
}

export function fetchStockEvaluation(
  symbol: string, asOf: string, universeSnapshotId?: string, domainId?: string, chainNodeId?: string,
): Promise<ApiResponse<StockEvaluationData>> {
  const query = new URLSearchParams({ as_of: asOf });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  if (domainId) query.set('domain_id', domainId);
  if (chainNodeId) query.set('chain_node_id', chainNodeId);
  return getJson<ApiResponse<StockEvaluationData>>(`/api/v2/stocks/${symbol}/evaluation?${query}`);
}

export interface StockFactScoreData extends StockScoreData {
  fact_evidence: FactEvidenceData | null;
}

export interface StockAlphaData extends StockScoreData {
  context?: Record<string, unknown>;
}

export interface TradeSignalReviewHorizon {
  review_id?: string;
  horizon_days: number;
  status: string;
  entry_trade_date?: string | null;
  entry_price?: number | null;
  exit_trade_date?: string | null;
  exit_price?: number | null;
  forward_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  benchmark_status?: string;
  outcome?: string;
  observed_session_count?: number;
  expected_session_count?: number;
  quality_status?: string;
  detail?: Record<string, unknown>;
}

export interface TradeSignalReviewSnapshot {
  snapshot_id: string;
  snapshot_date: string;
  stock_code: string;
  stock_name?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  action_label?: string;
  total_score?: number;
  horizons: TradeSignalReviewHorizon[];
}

export interface TradeSignalReviewData {
  stock_code: string;
  domain_id?: string | null;
  theme_id?: string | null;
  review_version: string;
  horizons: number[];
  snapshot_count: number;
  review_count: number;
  settled_count: number;
  coverage_status: string;
  benchmark?: {
    benchmark_code: string;
    status: string;
    row_count: number;
  };
  snapshots: TradeSignalReviewSnapshot[];
  by_action: Array<{
    action_label: string;
    snapshot_count: number;
    horizons: Record<string, {
      settled_count: number;
      benchmark_compared_count: number;
      outperformed_count: number;
      average_forward_return_pct?: number | null;
      average_max_drawdown_pct?: number | null;
      average_excess_return_pct?: number | null;
      benchmark_win_rate_pct?: number | null;
    }>;
  }>;
  calculated_at?: string;
}

export interface TradeSignalSummaryGroup {
  key: string;
  label: string;
  domain_id?: string;
  theme_id?: string;
  snapshot_count: number;
  review_count: number;
  settled_count: number;
  coverage_pct?: number | null;
  average_forward_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_compared_count: number;
  outperformed_count: number;
  benchmark_win_rate_pct?: number | null;
}

export interface TradeSignalSummaryHorizon {
  overall: TradeSignalSummaryGroup;
  by_action: TradeSignalSummaryGroup[];
  by_domain: TradeSignalSummaryGroup[];
  by_theme: TradeSignalSummaryGroup[];
  by_stock: TradeSignalSummaryGroup[];
}

export interface TradeSignalSummaryData {
  summary_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
    snapshot_date?: string | null;
    horizon_days?: number | null;
    limit: number;
  };
  horizon_days: number[];
  review_row_count: number;
  benchmark: {
    status: string;
    compared_row_count: number;
  };
  by_horizon: Record<string, TradeSignalSummaryHorizon>;
  calculated_at?: string;
}

export interface TradeSignalReviewCohort {
  cohort_key: string;
  snapshot_date?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  action_label?: string | null;
  horizon_days: number;
  member_count: number;
  settled_count: number;
  coverage_pct?: number | null;
  portfolio_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  average_member_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_compared_count: number;
  benchmark_status: string;
  status: string;
  explanation?: {
    explanation_version: string;
    verdict: {
      code: string;
      label: string;
      severity: string;
      summary: string;
    };
    rules: Array<{
      rule_id: string;
      label: string;
      threshold: string;
      observed?: unknown;
      status: string;
      rationale: string;
    }>;
    risk_flags: Array<{
      rule_id: string;
      label: string;
      observed?: unknown;
      rationale: string;
    }>;
    evidence: Record<string, unknown>;
  };
  top_contributors: Array<{
    stock_code: string;
    stock_name?: string | null;
    forward_return_pct?: number | null;
    contribution_pct_points?: number | null;
  }>;
}

export interface TradeSignalReviewCohortData {
  cohort_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
    snapshot_date?: string | null;
    horizon_days?: number | null;
    limit: number;
  };
  horizon_days: number[];
  review_row_count: number;
  cohort_count: number;
  cohorts: TradeSignalReviewCohort[];
  calculated_at?: string;
}

export interface TradeSignalData {
  profile: StockProfileData;
  context?: Record<string, unknown>;
  alpha_score?: ScoreProtocolV2 | null;
  market_environment?: Record<string, unknown> | null;
  theme_stage?: Record<string, unknown> | null;
  chain_opportunity?: Record<string, unknown> | null;
  constraints?: TradeConstraintsData | null;
  signal: ScoreProtocolV2 & {
    action_label?: string;
    action_reason?: string;
    action_rules?: Array<Record<string, unknown>>;
    proxy_factor_ids?: string[];
    quality_status?: string;
    execution_status?: string;
    constraints?: TradeConstraintsData | null;
  };
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
}

export interface StockEvidenceData {
  score_record_key: string;
  evidence_count: number;
  link_count: number;
  evidence_ids: string[];
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
}

export interface ScoreEvidenceDetail {
  score_table: string;
  score_record_key: string;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
  explanation?: EvidenceExplanation | null;
  evidence: Array<Record<string, unknown>>;
}

export function searchStockBasic(query: string, limit = 12): Promise<ApiResponse<StockSearchData>> {
  const params = new URLSearchParams({ query, limit: String(limit) });
  return getJson<ApiResponse<StockSearchData>>(`/api/v2/stocks/search?${params.toString()}`);
}

export function persistStockScoreEvidence(symbol: string, context: StockEvaluationContext): Promise<ApiResponse<StockScoreData & { evidence: StockEvidenceData; evidence_detail: ScoreEvidenceDetail | null }>> {
  return postJson(`/api/v2/scores/stocks/${symbol}/evidence`, { context });
}

export function fetchStockScoreEvidence(context: StockEvaluationContext): Promise<ApiResponse<ScoreEvidenceDetail>> {
  const query = new URLSearchParams({ ...context });
  return getJson(`/api/v2/scores/stocks/${context.stock_code}/evidence?${query}`);
}

export function fetchStockTradeSignalReview(
  symbol: string,
  domainId?: string,
  universeSnapshotId?: string,
  asOf?: string,
  chainNodeId?: string,
): Promise<ApiResponse<TradeSignalReviewData>> {
  const query = new URLSearchParams({ limit: '90' });
  if (asOf) query.set('as_of', asOf);
  if (chainNodeId) query.set('theme_id', chainNodeId);
  if (domainId) query.set('domain_id', domainId);
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<TradeSignalReviewData>>(`/api/v2/signals/stocks/${symbol}/trade-score/review?${query.toString()}`);
}

export interface TradeSignalReviewFilters {
  domainId?: string;
  themeId?: string;
  actionLabel?: string;
  snapshotDate?: string;
  horizonDays?: number;
}

export function fetchTradeSignalReviewSummary(
  filters: TradeSignalReviewFilters = {},
): Promise<ApiResponse<TradeSignalSummaryData>> {
  const query = new URLSearchParams({ limit: '5000' });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.actionLabel) query.set('action_label', filters.actionLabel);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  if (filters.horizonDays) query.set('horizon_days', String(filters.horizonDays));
  return getJson<ApiResponse<TradeSignalSummaryData>>(`/api/v2/signals/review-summary?${query.toString()}`);
}

export function fetchTradeSignalReviewCohorts(
  filters: TradeSignalReviewFilters = {},
): Promise<ApiResponse<TradeSignalReviewCohortData>> {
  const query = new URLSearchParams({ limit: '5000' });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.actionLabel) query.set('action_label', filters.actionLabel);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  if (filters.horizonDays) query.set('horizon_days', String(filters.horizonDays));
  return getJson<ApiResponse<TradeSignalReviewCohortData>>(`/api/v2/signals/review-cohorts?${query.toString()}`);
}
