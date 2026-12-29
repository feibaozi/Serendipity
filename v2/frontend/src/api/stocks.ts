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

// ---------------------------------------------------------------------------
// SOP 21 R1: QDC 4-Dimensional Stock Intelligence & M2 Graph Exposure
// ---------------------------------------------------------------------------

export interface StockRevenueSegmentItem {
  report_date: string;
  category_type: string;
  main_business_composition: string;
  operating_revenue: number | null;
  revenue_ratio: number | null;
  profit_ratio: number | null;
  gross_margin: number | null;
}

export interface StockAnnouncementItem {
  ann_id: string;
  title: string;
  category: string | null;
  disclosure_time: string | null;
  pdf_url: string | null;
}

export interface StockEarningsForecastItem {
  event_id: string | null;
  report_period: string | null;
  report_period_type: string | null;
  forecast_type: string | null;
  np_low: number | null;
  np_high: number | null;
  yoy_low: number | null;
  yoy_high: number | null;
  actual_np: number | null;
  within_range: boolean | null;
  gap_pct: number | null;
  status: string;
  revised_np_low?: number | null;
  revised_np_high?: number | null;
  revision_disclosure_time?: string | null;
  forecast_available_date?: string | null;
  actual_available_date?: string | null;
}

export interface StockBrokerResearchItem {
  info_code: string | null;
  title: string;
  org: string | null;
  researcher: string | null;
  publish_date: string | null;
  rating: string | null;
  rating_change: string | null;
  eps_y1: number | null;
  eps_y2: number | null;
  eps_y3: number | null;
  aim_price_low: number | null;
  aim_price_high: number | null;
}

export interface StockNewsHeatDayItem {
  trade_date: string;
  news_cnt: number | null;
  novel_cnt: number | null;
  title_hit_cnt: number | null;
  risk_cnt: number | null;
  policy_cnt: number | null;
}

export interface StockQdcIntelData {
  stock_code: string;
  qdc_root_available: boolean;
  latest_revenue_report_date: string | null;
  revenue_segments: StockRevenueSegmentItem[];
  announcements: StockAnnouncementItem[];
  earnings_forecasts: StockEarningsForecastItem[];
  broker_research: StockBrokerResearchItem[];
  news_heat_30d: StockNewsHeatDayItem[];
  availability: {
    revenue_segments: boolean;
    announcements: boolean;
    earnings_forecasts: boolean;
    broker_research: boolean;
    news_heat_30d: boolean;
  };
  counts: {
    revenue_segments: number;
    announcements: number;
    earnings_forecasts: number;
    broker_research: number;
    news_heat_30d: number;
  };
  formal_score_impact: boolean;
  llm_calls: number;
  adr_notice: string;
}

export interface StockDomainExposureItem {
  domain_id: string;
  domain_name: string;
  node_id: string;
  node_name: string;
  layer: number | null;
  layer_name: string | null;
  exposure_weight: number;
  exposure_tier: 'core' | 'partial' | 'concept' | string;
  basis?: string | null;
  bound_object_id: string | null;
}

export interface StockStandardObjectCardSummary {
  card_key?: string | null;
  profile_version?: number | null;
  contract_version?: string | null;
  summary: string | null;
  core_keywords: string[];
  key_mechanisms: string[];
  updated_at?: string | null;
}

export interface StockStandardObjectSummary {
  object_id: string;
  name: string;
  kind: string;
  definition: string;
  aliases: string[];
  identity: Record<string, unknown>;
  card_summary: StockStandardObjectCardSummary | null;
}

export interface StockRelationNeighborItem {
  edge_id: string;
  direction: 'upstream' | 'downstream';
  hop_source: 'company_object' | 'domain_node';
  via_object_id: string;
  via_domain_id: string | null;
  via_node_id: string | null;
  object_id: string;
  name: string;
  kind: string;
  peer_domains: Array<{ domain_id: string; node_id: string }>;
  relation_kind: string;
  role_type: string | null;
  polarity: number | null;
  lag: string | null;
  mechanism: string;
  condition: string;
}

export interface StockGraphExposureData {
  stock_code: string;
  network_id: string | null;
  network_revision: number | null;
  domain_exposures: StockDomainExposureItem[];
  domain_exposure_count: number;
  standard_object: StockStandardObjectSummary | null;
  relation_neighbors: StockRelationNeighborItem[];
  relation_neighbor_count: number;
  formal_score_impact: boolean;
  llm_calls: number;
}

export function fetchStockQdcIntel(
  symbol: string,
  qdcRoot?: string,
): Promise<ApiResponse<StockQdcIntelData>> {
  const qs = qdcRoot ? `?qdc_root=${encodeURIComponent(qdcRoot)}` : '';
  return getJson<ApiResponse<StockQdcIntelData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/qdc-intel${qs}`,
  );
}

export function fetchStockGraphExposure(
  symbol: string,
): Promise<ApiResponse<StockGraphExposureData>> {
  return getJson<ApiResponse<StockGraphExposureData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/graph-exposure`,
  );
}

export interface StockUnlockItem {
  float_date: string;
  ann_date: string;
  days_to_float: number;
  holder_name: string;
  share_type: string;
  float_share: number | null;
  float_ratio_pct: number | null;
}

export interface StockBlockTradeItem {
  trade_date: string;
  close: number | null;
  trade_price: number | null;
  discount_rate_pct: number | null;
  trade_count: number;
  volume_wan_shares: number | null;
  amount_wan: number | null;
  float_mcap_ratio_pct: number | null;
}

export interface StockHolderNumPeriod {
  report_date: string;
  ann_date: string;
  holder_count: number | null;
  change_ratio_pct: number | null;
  avg_holdings_market_value: number | null;
  avg_holdings_shares: number | null;
}

export interface StockSurveyItem {
  surv_date: string;
  rece_org: string;
  org_type: string;
  rece_mode: string;
  rece_place: string;
}

export interface StockChipInstIntelData {
  symbol: string;
  code6: string;
  as_of_date: string;
  unlocks: {
    summary: {
      ratio_30d_pct: number;
      share_30d: number;
      count_30d: number;
      ratio_90d_pct: number;
      share_90d: number;
      count_90d: number;
      ratio_180d_pct: number;
      share_180d: number;
      count_180d: number;
      by_share_type: Array<{ share_type: string; ratio_180d_pct: number; count: number }>;
    };
    items: StockUnlockItem[];
  };
  block_trades: {
    summary: {
      trade_count: number;
      total_amount_wan: number;
      weighted_discount_rate_pct: number | null;
      cum_float_mcap_ratio_pct: number;
    };
    items: StockBlockTradeItem[];
  };
  equity_events: Array<{
    ann_date: string;
    holder_name: string;
    holder_type: string;
    direction: string;
    change_vol: number | null;
    change_ratio_pct: number | null;
    avg_price: number | null;
  }>;
  holder_num: {
    periods: StockHolderNumPeriod[];
    latest_change_ratio_pct: number | null;
    consecutive_decrease_periods: number;
  };
  surveys: {
    summary: {
      recent_30d_count: number;
      past_12m_total_count: number;
      past_12m_monthly_avg: number;
      surv_surge_ratio: number | null;
      org_type_breakdown: Array<{ org_type: string; count: number }>;
    };
    items: StockSurveyItem[];
  };
  broker_recommend: {
    target_month: string;
    current_month_broker_count: number;
    current_month_brokers: string[];
    consecutive_months: number;
    crowding_label: string;
    recent_months: Array<{ month: string; broker_count: number; brokers: string[] }>;
  };
  quarterly_holdings: {
    quarterly_lag_notice: string;
    fund_summary: {
      report_period: string;
      fund_holder_count: number | null;
      holding_shares: number | null;
      holding_market_cap: number | null;
      share_change: string;
      share_change_ratio_pct: number | null;
    } | null;
    free_top10_meta: { report_period: string | null; announce_date: string | null };
    free_top10: Array<{
      shareholder_name: string;
      shareholder_type: string;
      end_holding_qty: number | null;
      end_holding_change: string;
      change_ratio_pct: number | null;
      market_cap: number | null;
    }>;
  };
  glassbox: {
    formula: string;
    substitution: string;
    lineage: {
      datasets: string[];
      as_of_date: string;
      availability_note: string;
      limitations: string[];
    };
  };
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchStockChipInstIntel(
  symbol: string,
  asOfDate?: string,
): Promise<ApiResponse<StockChipInstIntelData>> {
  const qs = asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : '';
  return getJson<ApiResponse<StockChipInstIntelData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/chip-inst-intel${qs}`,
  );
}

export interface StockEtfPassiveFlowItem {
  etf_code: string;
  name: string;
  category: string;
  shares_prev: number | null;
  shares_curr: number | null;
  delta_shares: number | null;
  cu_unit: number | null;
  delta_cu: number | null;
  qty_per_cu: number | null;
  delta_stock_shares: number | null;
  stock_close: number | null;
  est_flow_yuan: number | null;
  substitution_flag: string;
}

export interface StockEtfPassiveFlowData {
  symbol: string;
  code6: string;
  name?: string;
  trade_date: string | null;
  status: 'ready' | 'empty' | string;
  summary: {
    total_passive_flow_yuan: number;
    broad_etf_flow_yuan: number;
    sector_etf_flow_yuan: number;
    stock_close?: number | null;
    stock_amount_yuan?: number | null;
    passive_turnover_ratio_pct?: number | null;
    contributing_etf_count: number;
    must_cash_sub_etf_count: number;
    split_excluded_etf_count: number;
  };
  top_etfs: StockEtfPassiveFlowItem[];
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
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchStockEtfPassiveFlow(
  symbol: string,
  tradeDate?: string,
): Promise<ApiResponse<StockEtfPassiveFlowData>> {
  const qs = tradeDate ? `?trade_date=${encodeURIComponent(tradeDate)}` : '';
  return getJson<ApiResponse<StockEtfPassiveFlowData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/etf-passive-flow${qs}`,
  );
}

export interface StockHeatAndCbData {
  symbol: string;
  code6: string;
  keywords: {
    coverage_start_date: string | null;
    latest_date: string | null;
    items: Array<{ concept_name: string; concept_code: string; heat: number }>;
    trajectory: Array<{ snap_date: string; total_heat: number; top_concept: string; keyword_count: number }>;
  };
  cb_linkage: {
    has_cb: boolean;
    cb_symbol: string | null;
    cb_name: string | null;
    cb_match_source: string;
    trade_date: string | null;
    reason: string | null;
    bar_count?: number;
    series: Array<{
      time: string;
      stock_close: number;
      cb_close: number;
      stock_pct: number;
      cb_pct: number;
      spread_pct: number;
    }>;
    lead_lag: Array<{
      lag_minutes: number;
      label: string;
      correlation: number | null;
      sample_bars: number;
    }>;
    tick_summary: {
      tick_count: number;
      active_buy_amt: number;
      active_sell_amt: number;
      net_active_amt: number;
    } | null;
  };
  glassbox: {
    formula: string;
    substitution: string;
    lineage: {
      datasets: string[];
      as_of_date: string | null;
      availability_note: string;
      limitations: string[];
    };
  };
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchStockHeatAndCb(
  symbol: string,
  tradeDate?: string,
  cbSymbol?: string,
): Promise<ApiResponse<StockHeatAndCbData>> {
  const params = new URLSearchParams();
  if (tradeDate) params.set('trade_date', tradeDate);
  if (cbSymbol) params.set('cb_symbol', cbSymbol);
  const qs = params.toString() ? `?${params.toString()}` : '';
  return getJson<ApiResponse<StockHeatAndCbData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/heat-and-cb${qs}`,
  );
}

/* ---------- Wave 1 · R1: Stock Deep Fundamentals & Valuation Bands ---------- */

export interface ValuationMetricBand {
  metric: 'pe_ttm' | 'pb' | 'ps_ttm' | string;
  current: number | null;
  p20: number | null;
  p50: number | null;
  p80: number | null;
  min: number | null;
  max: number | null;
  current_percentile: number | null;
  sample_count: number;
  zone: 'undervalued' | 'low' | 'fair' | 'high' | 'overvalued' | 'unavailable' | string;
  zone_label: string;
  price_band: {
    p20: number | null;
    p50: number | null;
    p80: number | null;
  };
}

export interface ValuationDailyPoint {
  trade_day: string;
  close: number | null;
  pe_ttm: number | null;
  pb: number | null;
  ps_ttm: number | null;
  market_cap: number | null;
}

export interface FinancialTrendPeriod {
  report_date: string;
  period_label: string;
  report_type: string;
  notice_date: string | null;
  cum_revenue: number | null;
  cum_parent_netprofit: number | null;
  cum_deducted_netprofit: number | null;
  cum_revenue_yoy_pct: number | null;
  cum_parent_netprofit_yoy_pct: number | null;
  cum_deducted_netprofit_yoy_pct: number | null;
  q_revenue: number | null;
  q_parent_netprofit: number | null;
  q_deducted_netprofit: number | null;
  q_operating_cashflow: number | null;
  q_revenue_yoy_pct: number | null;
  q_deducted_netprofit_yoy_pct: number | null;
  gross_margin_pct: number | null;
  net_margin_pct: number | null;
  roe_pct: number | null;
  debt_to_assets_pct: number | null;
  ocf_to_netprofit: number | null;
  eps: number | null;
  bps: number | null;
}

export interface RevenueSegmentItem {
  report_date: string;
  category_type: string;
  name: string;
  operating_revenue: number | null;
  revenue_ratio_pct: number | null;
  gross_margin_pct: number | null;
}

export interface KlineEventAnchor {
  date: string;
  kind: 'earnings' | 'unlock';
  label: string;
  report_date?: string;
  float_ratio_pct?: number | null;
}

export interface AnomalySignalTag {
  code: string;
  label: string;
  tone: 'bullish' | 'warning' | 'risk' | string;
  evidence: string;
}

export interface StockFundamentalsDeepData {
  symbol: string;
  code6: string;
  ts_code: string;
  years: number;
  quarters: number;
  as_of_date: string | null;
  anomaly_signals?: AnomalySignalTag[];
  valuation: {
    summary_text: string;
    point_count: number;
    start_date: string | null;
    end_date: string | null;
    bands: {
      pe_ttm: ValuationMetricBand;
      pb: ValuationMetricBand;
      ps_ttm: ValuationMetricBand;
    };
    series: ValuationDailyPoint[];
  };
  financial_trends: {
    available: boolean;
    count: number;
    periods: FinancialTrendPeriod[];
  };
  revenue_structure: {
    available: boolean;
    report_date: string | null;
    category_type: string | null;
    items: RevenueSegmentItem[];
  };
  kline_anchors: {
    earnings: KlineEventAnchor[];
    unlocks: KlineEventAnchor[];
  };
  contract: {
    writes_performed: boolean;
    llm_calls: number;
    time_mode: string;
    missing_policy: string;
    sources: string[];
  };
}

export function fetchStockFundamentalsDeep(
  symbol: string,
  options?: { years?: number; quarters?: number; asOfDate?: string },
): Promise<ApiResponse<StockFundamentalsDeepData>> {
  const params = new URLSearchParams();
  if (options?.years != null) params.set('years', String(options.years));
  if (options?.quarters != null) params.set('quarters', String(options.quarters));
  if (options?.asOfDate) params.set('as_of_date', options.asOfDate);
  const qs = params.toString() ? `?${params.toString()}` : '';
  return getJson<ApiResponse<StockFundamentalsDeepData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/fundamentals-deep${qs}`,
  );
}

/* ---------- Wave 1 · R2: Peer Comps Matrix ---------- */

export interface PeerCompRow {
  code6: string;
  symbol: string;
  name: string;
  industry: string | null;
  exposure_weight: number | null;
  exposure_tier: string | null;
  market_cap_yuan: number | null;
  pe_ttm: number | null;
  pe_3y_percentile: number | null;
  pb: number | null;
  consensus_pe_fy1: number | null;
  revenue_yoy_pct: number | null;
  netprofit_yoy_pct: number | null;
  gross_margin_pct: number | null;
  roe_pct: number | null;
  pct_1d: number | null;
  pct_5d: number | null;
  pct_20d: number | null;
  main_net_5d_yuan: number | null;
  etf_passive_5d_yuan: number | null;
  inst_survey_90d_count: number | null;
  anomaly_signals?: AnomalySignalTag[];
}

export interface PeerCompsMedianRow {
  market_cap_yuan: number | null;
  pe_ttm: number | null;
  pe_3y_percentile: number | null;
  pb: number | null;
  consensus_pe_fy1: number | null;
  revenue_yoy_pct: number | null;
  netprofit_yoy_pct: number | null;
  gross_margin_pct: number | null;
  roe_pct: number | null;
  pct_1d: number | null;
  pct_5d: number | null;
  pct_20d: number | null;
  main_net_5d_yuan: number | null;
  etf_passive_5d_yuan: number | null;
  inst_survey_90d_count: number | null;
}

export interface PeerCompsData {
  source_mode: 'symbols' | 'domain_node' | 'board_code';
  scope_label: string;
  as_of_date: string | null;
  count: number;
  has_exposure_weight: boolean;
  rows: PeerCompRow[];
  median: PeerCompsMedianRow;
  contract: {
    writes_performed: boolean;
    llm_calls: number;
    missing_policy: string;
    expected_member_count?: number | null;
    member_ranking_ready?: boolean;
    sources: string[];
  };
}

export interface PeerCompsPayload {
  symbols?: string[];
  domain_id?: string;
  node_id?: string;
  board_code?: string;
  as_of_date?: string;
}

export function fetchStockPeerComps(
  payload: PeerCompsPayload,
): Promise<ApiResponse<PeerCompsData>> {
  return postJson<ApiResponse<PeerCompsData>>('/api/v2/stocks/peer-comps', payload);
}

/* ---------- Universal Multi-Asset Compare Engine (C1–C4) ---------- */

export type CompareAssetType = 'stock' | 'index' | 'etf';
export type CompareFreq = '1d' | '1w' | '1M' | '1m' | '5m' | '15m' | '30m' | '60m';
export type ComparePresetWindow = '6m' | '1y' | '3y' | '5y' | 'all' | 'ytd';
export type CompareAdjust = 'qfq' | 'hfq' | 'raw';
export type CompareMetricKind = 'timeseries' | 'snapshot' | 'matrix' | 'macro_anchor';

export interface CompareCarryContext {
  symbols: string[];
  freq?: CompareFreq;
  startDate?: string;
  endDate?: string;
  intradayDate?: string;
  intradayDays?: number;
  benchmark?: string;
}

export interface StockComparePayload {
  symbols: Array<string | { symbol: string; asset_type?: CompareAssetType | 'auto' }>;
  window_days?: number;
  preset_window?: ComparePresetWindow | null;
  start_date?: string | null;
  end_date?: string | null;
  freq?: CompareFreq;
  intraday_date?: string | null;
  intraday_days?: number;
  benchmark?: string;
  adjust?: CompareAdjust;
  as_of_date?: string | null;
  metrics?: string[];
  include_radar?: boolean;
}

export interface StockCompareItem {
  code6: string;
  symbol: string;
  name: string;
  asset_type?: CompareAssetType;
  industry: string | null;
  pct_return_series?: Array<number | null>;
  nav_series: Array<number | null>;
  excess_series: Array<number | null>;
  drawdown_series?: Array<number | null>;
  open_series?: Array<number | null>;
  high_series?: Array<number | null>;
  low_series?: Array<number | null>;
  close_series?: Array<number | null>;
  volume_series?: Array<number | null>;
  amount_series?: Array<number | null>;
  ohlc_summary?: {
    start_close: number | null;
    end_close: number | null;
    high: number | null;
    low: number | null;
    total_volume: number | null;
    total_amount_yuan: number | null;
    bar_count: number;
  };
  risk: {
    period_return_pct: number | null;
    excess_return_pct: number | null;
    max_drawdown_pct: number | null;
    annualized_volatility_pct: number | null;
    sharpe_rough: number | null;
  };
  chip: {
    winner_rate_pct: number | null;
    avg_cost: number | null;
    avg_cost_deviation_pct: number | null;
    concentration_90_pct: number | null;
  };
  radar: {
    valuation_cheapness: number;
    growth: number;
    profitability: number;
    momentum: number;
    capital_flow: number;
    chip_profit: number;
    missing_dims: string[];
  } | null;
  metrics: {
    close: number | null;
    market_cap_yuan: number | null;
    pe_ttm: number | null;
    pe_3y_percentile: number | null;
    pb: number | null;
    ps_ttm: number | null;
    revenue_yoy_pct: number | null;
    netprofit_yoy_pct: number | null;
    gross_margin_pct: number | null;
    net_margin_pct: number | null;
    roe_pct: number | null;
    debt_to_assets_pct: number | null;
    main_net_5d_yuan: number | null;
  };
}

export interface CompareCorrelationMatrix {
  symbols: string[];
  matrix: Array<Array<number | null>>;
}

export interface StockCompareData {
  window_days: number;
  preset_window?: string | null;
  freq?: CompareFreq;
  intraday_days?: number;
  start_date?: string | null;
  end_date?: string | null;
  intraday_date?: string | null;
  benchmark: string;
  benchmark_is_member?: boolean;
  adjust: string;
  as_of_date: string | null;
  dates: string[];
  benchmark_nav: Array<number | null>;
  benchmark_pct_return?: Array<number | null>;
  benchmark_return_pct: number | null;
  requested_metrics?: string[];
  stocks: StockCompareItem[];
  assets?: StockCompareItem[];
  timeseries?: Record<string, Record<string, Array<number | null>>>;
  snapshots?: Record<string, Record<string, number | null>>;
  macro_anchors?: Record<string, Array<number | null>>;
  correlation_matrix?: CompareCorrelationMatrix | null;
  contract: {
    writes_performed: boolean;
    llm_calls: number;
    missing_policy: string;
    pit_policy?: string;
    sources: string[];
    scanned_modules?: string[];
  };
}

export interface CompareMetricGroup {
  id: string;
  label: string;
  color: string;
}

export interface CompareMetricMeta {
  key: string;
  label: string;
  group: string;
  kind: CompareMetricKind;
  unit: string;
  asset_scope: 'all' | 'stock' | 'etf' | 'market' | string;
  default_chart_type: 'line' | 'bar' | 'heatmap' | string;
  description: string;
}

export interface CompareBuiltinPreset {
  id: string;
  name: string;
  description: string;
  main_mode: 'pct_return' | 'nav' | 'excess' | 'drawdown' | 'close';
  benchmark: string;
  metrics: string[];
}

export interface CompareIndexPack {
  pack_id: string;
  name: string;
  description: string;
  symbols: string[];
}

export interface CompareCatalogData {
  groups: CompareMetricGroup[];
  metrics: CompareMetricMeta[];
  builtin_presets: CompareBuiltinPreset[];
  index_packs: CompareIndexPack[];
  supported_freqs: CompareFreq[];
  supported_adjusts?: CompareAdjust[];
  supported_windows: number[];
  supported_preset_windows: ComparePresetWindow[];
  contract: {
    writes_performed: boolean;
    llm_calls: number;
  };
}

export interface CompareResolvedItem {
  symbol: string;
  code6: string;
  name: string;
  asset_type: CompareAssetType;
}

export interface CompareResolveGroupPayload {
  source_type: 'watchlist_group' | 'domain_node' | 'eastmoney_board' | 'index_pack';
  pack_id?: string;
  group_name?: string;
  domain_id?: string;
  node_id?: string;
  board_code?: string;
  as_of_date?: string;
  limit?: number;
}

export interface CompareResolveGroupData {
  source_type: string;
  label: string;
  count: number;
  items: CompareResolvedItem[];
  contract: {
    writes_performed: boolean;
    llm_calls: number;
  };
}

export interface ComparePresetItem {
  preset_id: number;
  name: string;
  description: string;
  symbols: Array<string | { symbol: string; asset_type?: string }>;
  metrics: string[];
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ComparePresetListData {
  items: ComparePresetItem[];
  count: number;
  table_ready: boolean;
  contract: {
    writes_performed: boolean;
    llm_calls: number;
  };
}

export interface ComparePresetCreatePayload {
  name: string;
  description?: string;
  symbols: Array<string | { symbol: string; asset_type?: string }>;
  metrics?: string[];
  config?: Record<string, unknown>;
}

export interface ComparePresetUpdatePayload {
  name?: string;
  description?: string;
  symbols?: Array<string | { symbol: string; asset_type?: string }>;
  metrics?: string[];
  config?: Record<string, unknown>;
}

export function fetchStockCompare(
  payload: StockComparePayload,
): Promise<ApiResponse<StockCompareData>> {
  return postJson<ApiResponse<StockCompareData>>('/api/v2/stocks/compare', payload);
}

/* ---------- Pro Charting Overhaul · V2/V3: Proprietary Research Overlays ---------- */

export interface ChartOverlayPriceAnchors {
  pe_3y_median_price: number | null;
  pe_3y_median: number | null;
  pe_3y_sample_count: number;
  user_target_price: number | null;
  user_target_excerpt: string | null;
  user_kill_price: number | null;
  user_kill_excerpt: string | null;
}

export type ChartOverlayEventCategory =
  | 'ex_dividend'
  | 'earnings'
  | 'unlock'
  | 'inst_survey'
  | 'block_trade'
  | 'hypothesis';

export interface ChartOverlayEventItem {
  date: string;
  category: ChartOverlayEventCategory | string;
  badge: string;
  title: string;
  detail: string;
  tone: 'positive' | 'warning' | 'info' | 'accent' | 'neutral' | string;
  meta: Record<string, string | number | boolean | null>;
}

export interface StockChartOverlaysData {
  symbol: string;
  code6: string;
  asset_type: 'stock' | 'index' | 'etf' | string;
  start_date: string;
  end_date: string;
  as_of_date: string;
  price_anchors: ChartOverlayPriceAnchors;
  events: ChartOverlayEventItem[];
  range_flow_series: {
    etf_passive_daily?: Record<string, number | null>;
  };
  contract: {
    writes_performed: boolean;
    llm_calls: number;
    pit_policy: string;
    missing_policy: string;
    sources: string[];
  };
}

export function fetchStockChartOverlays(
  symbol: string,
  params?: {
    startDate?: string;
    endDate?: string;
    asOfDate?: string;
    includeEtfFlow?: boolean;
  },
): Promise<ApiResponse<StockChartOverlaysData>> {
  const qs = new URLSearchParams();
  if (params?.startDate) qs.set('start_date', params.startDate);
  if (params?.endDate) qs.set('end_date', params.endDate);
  if (params?.asOfDate) qs.set('as_of_date', params.asOfDate);
  if (params?.includeEtfFlow) qs.set('include_etf_flow', 'true');
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return getJson<ApiResponse<StockChartOverlaysData>>(
    `/api/v2/stocks/${encodeURIComponent(symbol)}/chart-overlays${suffix}`,
  );
}
