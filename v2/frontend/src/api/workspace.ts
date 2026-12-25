import { deleteJson, getJson, postJson, putJson, type ApiResponse } from './http';
import type { SampleAdequacyDetail } from './quant';

export type CommandStripLevel = 'ok' | 'warn' | 'info' | 'muted';

export interface CommandStripItem {
  id: 'qdc_watermark' | 'news_inbox' | 'research_settlement' | 'quant_paper' | 'single_agent_lab' | string;
  label: string;
  status: string;
  level: CommandStripLevel;
  count: number;
  badge_text: string;
  summary: string;
  target_view: string | null;
  target_tool: string | null;
  error?: string;
  details: Record<string, string | number | boolean | null | number[] | undefined>;
}

export interface CommandStripData {
  status: string;
  as_of: string;
  trade_date: string;
  attention_count: number;
  items: CommandStripItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface SparklinePoint {
  trade_day: string;
  close: number | null;
}

export interface BroadIndexPulseItem {
  index_code: string;
  name: string;
  alias: string;
  trade_day: string | null;
  latest_available_day: string | null;
  observed_on_target_day: boolean;
  close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
  amount: number | null;
  pct_1d: number | null;
  pct_5d: number | null;
  sparkline_10d: SparklinePoint[];
  status: 'available' | 'missing' | string;
}

export interface ScissorSpreadItem {
  label: string;
  left_code: string;
  left_name: string;
  right_code: string;
  right_name: string;
  diff_1d_pct: number | null;
  diff_5d_pct: number | null;
}

export interface OverseasPulseItem {
  category: 'global_index' | 'us_futures' | string;
  symbol: string;
  name: string;
  unit: string | null;
  trade_day: string | null;
  prev_trade_day: string | null;
  close: number | null;
  prev_close: number | null;
  pct_1d: number | null;
  status: 'available' | 'missing' | string;
  source_calendar: 'source_observed' | string;
  formal_score_impact: boolean;
}

export interface MarketPulseData {
  status: 'ready' | 'partial' | 'empty' | 'unavailable' | string;
  reason?: string;
  as_of: string;
  trade_date: string | null;
  index_platform_updated_at: string | null;
  overseas_platform_updated_at: string | null;
  broad_indices: BroadIndexPulseItem[];
  scissors: {
    large_vs_small: ScissorSpreadItem;
    value_vs_star: ScissorSpreadItem;
  };
  overseas: {
    global_indices: OverseasPulseItem[];
    us_futures: OverseasPulseItem[];
    source_calendar: 'source_observed' | string;
    formal_score_impact: boolean;
    note?: string;
  };
  source: string;
  formal_score_impact: boolean;
  writes_performed: boolean;
  llm_calls: number;
}

export interface CrossDomainTopTheme {
  theme_id: string;
  theme_name: string;
  total_score: number | null;
  rating: string | null;
  snapshot_date: string;
}

export interface CrossDomainPulseItem {
  domain_id: string;
  name: string;
  description: string;
  status: 'ready' | 'no_snapshot' | 'config_unavailable' | string;
  config_hash: string | null;
  node_count: number;
  snapshot_date: string | null;
  theme_count: number;
  top_theme: CrossDomainTopTheme | null;
  top_theme_score: number | null;
  heating_count: number;
  cooling_count: number;
  priority_action_count: number;
  candidate_count: number;
  research_count: number;
  frozen_text_citations_7d: number;
  formal_score_impact: boolean;
}

export interface CrossDomainPulseData {
  status: 'ready' | 'empty' | string;
  as_of: string;
  trade_date: string;
  window_start: string;
  domain_count: number;
  domains: CrossDomainPulseItem[];
  formal_score_impact: boolean;
  writes_performed: boolean;
  llm_calls: number;
}

export interface QuantStyleSpreadItem {
  factor_id: string;
  name: string;
  short_label: string;
  direction: number;
  spread_1d_pct: number | null;
  spread_5d_pct: number | null;
  top_ret_1d_pct: number | null;
  bottom_ret_1d_pct: number | null;
  sample_count: number;
  valid_days_5d: number;
  status: 'available' | 'missing' | string;
}

export interface QuantStylesPulse {
  status: 'ready' | 'partial' | 'unavailable' | string;
  reason?: string;
  as_of_trade_day: string | null;
  window_days?: string[];
  methodology?: string;
  items: QuantStyleSpreadItem[];
}

export interface CausalHmmPulse {
  status: 'ready' | 'unavailable' | string;
  reason?: string;
  trade_day?: string | null;
  n_states?: number;
  state_labels?: string[];
  dominant_state?: number | null;
  dominant_label?: string | null;
  probabilities?: Record<string, number>;
  trading_days?: number;
  causal_mode: string;
  sample_adequacy?: SampleAdequacyDetail | null;
  not_for_live_paper?: boolean;
  adr_note?: string | null;
}

export interface QuantPaperPortfolioPulseItem {
  portfolio_id: string;
  name: string;
  strategy_id: string;
  strategy_version: string;
  universe_id: string;
  benchmark_code: string;
  latest_trade_day: string | null;
  latest_nav: number;
  latest_equity: number | null;
  daily_return_pct: number | null;
  daily_excess_pct: number | null;
  cum_return_pct: number | null;
  cum_excess_pct: number | null;
  max_drawdown_pct: number | null;
  holding_count: number;
  implementation_shortfall_bps: number | null;
  pending_eod: boolean;
  pending_orders_count: number;
}

export interface QuantPaperPortfoliosPulse {
  status: 'ready' | 'empty' | 'degraded' | string;
  error?: string;
  active_count: number;
  pending_eod_count: number;
  total_pending_orders: number;
  items: QuantPaperPortfolioPulseItem[];
}

export interface QuantPulseData {
  status: 'ready' | 'partial' | 'unavailable' | string;
  as_of: string;
  trade_date: string;
  styles: QuantStylesPulse;
  regime_hmm: CausalHmmPulse;
  paper_portfolios: QuantPaperPortfoliosPulse;
  formal_score_impact: boolean;
  writes_performed: boolean;
  llm_calls: number;
  adr_note: string;
}

export interface WatchlistGroupSummary {
  group_name: string;
  count: number;
}

export interface WatchlistItem {
  item_id: string;
  group_name: string;
  stock_code: string;
  stock_name: string | null;
  note: string;
  pinned: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
  instrument_id: string | null;
  market: string | null;
  industry: string | null;
  trade_day: string | null;
  close: number | null;
  pct_1d: number | null;
  pct_5d: number | null;
  amount_yuan: number | null;
  main_net_amount: number | null;
  main_net_ratio: number | null;
  fact_score: number | null;
  fact_rating: string | null;
  fact_quality_status: string | null;
  risk_status: string | null;
  enrichment_status: 'ready' | 'partial' | 'unavailable' | string;
  news_hit_count_7d: number;
  latest_news_id: string | null;
  latest_news_title: string | null;
  latest_news_date: string | null;
  formal_score_impact: boolean;
}

export interface WatchlistData {
  status: 'ready' | 'empty' | string;
  as_of: string;
  trade_date: string | null;
  groups: WatchlistGroupSummary[];
  items: WatchlistItem[];
  total_count: number;
  formal_score_impact: boolean;
  writes_performed: boolean;
  llm_calls: number;
}

export interface WatchlistUpsertPayload {
  stock_code: string;
  group_name?: string;
  stock_name?: string | null;
  note?: string | null;
  pinned?: boolean;
  sort_order?: number;
}

export interface WatchlistRawItem {
  item_id: string;
  group_name: string;
  stock_code: string;
  stock_name: string | null;
  note: string;
  pinned: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface WatchlistUpsertResult {
  created: boolean;
  item: WatchlistRawItem;
  llm_calls: number;
}

export interface WatchlistDeleteResult {
  deleted: boolean;
  item_id: string;
  llm_calls: number;
}

function buildQuery(params: Record<string, string | undefined>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val && val.trim()) {
      qs.set(key, val.trim());
    }
  });
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : '';
}

export function fetchWorkspaceCommandStrip(
  tradeDate?: string,
): Promise<ApiResponse<CommandStripData>> {
  return getJson<ApiResponse<CommandStripData>>(
    `/api/v2/workspace/command-strip${buildQuery({ trade_date: tradeDate })}`,
  );
}

export function fetchWorkspaceMarketPulse(
  tradeDate?: string,
): Promise<ApiResponse<MarketPulseData>> {
  return getJson<ApiResponse<MarketPulseData>>(
    `/api/v2/workspace/market-pulse${buildQuery({ trade_date: tradeDate })}`,
  );
}

export function fetchWorkspaceCrossDomainPulse(
  tradeDate?: string,
): Promise<ApiResponse<CrossDomainPulseData>> {
  return getJson<ApiResponse<CrossDomainPulseData>>(
    `/api/v2/workspace/cross-domain-pulse${buildQuery({ trade_date: tradeDate })}`,
  );
}

export function fetchWorkspaceQuantPulse(
  tradeDate?: string,
): Promise<ApiResponse<QuantPulseData>> {
  return getJson<ApiResponse<QuantPulseData>>(
    `/api/v2/workspace/quant-pulse${buildQuery({ trade_date: tradeDate })}`,
  );
}

export function fetchWorkspaceWatchlist(params?: {
  groupName?: string;
  tradeDate?: string;
}): Promise<ApiResponse<WatchlistData>> {
  return getJson<ApiResponse<WatchlistData>>(
    `/api/v2/workspace/watchlist${buildQuery({
      group_name: params?.groupName,
      trade_date: params?.tradeDate,
    })}`,
  );
}

export function upsertWorkspaceWatchlistItem(
  payload: WatchlistUpsertPayload,
): Promise<ApiResponse<WatchlistUpsertResult>> {
  return postJson<ApiResponse<WatchlistUpsertResult>>(
    '/api/v2/workspace/watchlist',
    payload,
  );
}

export function deleteWorkspaceWatchlistItem(
  itemId: string,
): Promise<ApiResponse<WatchlistDeleteResult>> {
  return deleteJson<ApiResponse<WatchlistDeleteResult>>(
    `/api/v2/workspace/watchlist/${encodeURIComponent(itemId)}`,
  );
}

// ---------------------------------------------------------------------------
// SOP 23 Package O0: Global Entity Search & 4-Step Daily Ritual Status (0 LLM)
// ---------------------------------------------------------------------------

export type GlobalSearchEntityType = 'watchlist' | 'stock' | 'object' | 'domain' | 'board';

export interface GlobalSearchCandidate {
  entity_type: GlobalSearchEntityType;
  id: string;
  title: string;
  subtitle: string;
  badge: string;
  url: string;
  target_view: string;
  target_params: Record<string, string>;
  score: number;
}

export interface GlobalSearchData {
  query: string;
  total: number;
  groups: {
    watchlist: GlobalSearchCandidate[];
    stocks: GlobalSearchCandidate[];
    objects: GlobalSearchCandidate[];
    domains: GlobalSearchCandidate[];
    boards: GlobalSearchCandidate[];
  };
  items: GlobalSearchCandidate[];
  elapsed_ms: number;
  writes_performed: boolean;
  llm_calls: number;
}

export interface DailyRitualStepItem {
  step: number;
  id: 'eod_sync' | 'market_and_watchlist' | 'news_and_domain' | 'stock_and_hypothesis' | string;
  title: string;
  completed: boolean;
  status: 'done' | 'pending' | string;
  summary: string;
  target_view: string;
  url: string;
  metrics: Record<string, string | number | boolean | null>;
}

export interface DailyRitualStatusData {
  trade_date: string;
  completed_steps: number;
  total_steps: number;
  steps: DailyRitualStepItem[];
  writes_performed: boolean;
  llm_calls: number;
  as_of: string;
}

export function fetchGlobalSearch(
  q: string,
  limit = 20,
): Promise<ApiResponse<GlobalSearchData>> {
  const qs = new URLSearchParams({ q, limit: String(limit) });
  return getJson<ApiResponse<GlobalSearchData>>(
    `/api/v2/workspace/global-search?${qs.toString()}`,
  );
}

export function fetchDailyRitualStatus(
  tradeDate?: string,
): Promise<ApiResponse<DailyRitualStatusData>> {
  return getJson<ApiResponse<DailyRitualStatusData>>(
    `/api/v2/workspace/daily-ritual-status${buildQuery({ trade_date: tradeDate })}`,
  );
}

/* ==================== Market Cockpit Terminal (Scheme A + S1) ==================== */

export interface CockpitOverlayOption {
  id: string;
  label: string;
  unit: string;
}

export interface CockpitStatusData {
  ready: boolean;
  db_path: string;
  db_size_mb?: number;
  first_trade_day: string | null;
  latest_trade_day: string | null;
  available_dates_count: number;
  recent_dates: string[];
  watermarks: Record<string, {
    dataset: string;
    first_trade_day: string | null;
    last_trade_day: string | null;
    row_count: number;
    synced_at_utc: string;
  }>;
  overlay_options?: CockpitOverlayOption[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitInstrumentItem {
  symbol: string;
  code: string;
  name: string;
  group: string;
  asset_type: 'index' | 'etf' | 'stock';
  amount_yuan?: number | null;
  pct_chg?: number | null;
}

export interface CockpitInstrumentCatalog {
  indices: CockpitInstrumentItem[];
  featured_etfs: CockpitInstrumentItem[];
  active_etfs: CockpitInstrumentItem[];
  overlay_options: CockpitOverlayOption[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitBarPoint {
  trade_day: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  amount: number | null;
  pct_chg: number | null;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
  ma60: number | null;
  boll_mid: number | null;
  boll_up: number | null;
  boll_dn: number | null;
  macd_dif: number | null;
  macd_dea: number | null;
  macd_hist: number | null;
  kdj_k: number | null;
  kdj_d: number | null;
  kdj_j: number | null;
  rsi6?: number | null;
  rsi12?: number | null;
  rsi24?: number | null;
  raw_close?: number | null;
  hfq_factor?: number | null;
  main_net_amount?: number | null;
  mega_net_amount?: number | null;
  main_net_ratio?: number | null;
  turnover_rate_pct?: number | null;
}

export interface CockpitBarsData {
  symbol: string;
  name: string;
  asset_type: 'index' | 'etf' | 'stock';
  period: '1d' | '1w' | '1M' | '15m' | '30m' | '60m';
  adjust?: 'qfq' | 'hfq' | 'raw';
  latest_bar: CockpitBarPoint | null;
  bars: CockpitBarPoint[];
  start_date?: string | null;
  end_date?: string | null;
  truncated?: boolean;
  max_bars_cap?: number;
  overlay?: CockpitOverlayOption | null;
  overlay_series: Array<{ trade_day: string; value: number | null }>;
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitIntradayPoint {
  time: string;
  ts: number;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  avg_price: number | null;
  date?: string;
  slot_label?: string;
  cum_avg_price?: number | null;
  volume: number | null;
  amount: number | null;
  pct_chg: number | null;
  intraday_pct_chg?: number | null;
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
  ma60?: number | null;
  boll_mid?: number | null;
  boll_up?: number | null;
  boll_dn?: number | null;
  macd_dif?: number | null;
  macd_dea?: number | null;
  macd_hist?: number | null;
  kdj_k?: number | null;
  kdj_d?: number | null;
  kdj_j?: number | null;
  rsi6?: number | null;
  rsi12?: number | null;
  rsi24?: number | null;
}

export interface CockpitIntradayFlowPoint {
  date?: string;
  time: string;
  bar_main_net: number | null;
  cum_main_net: number | null;
  cum_mega_net: number | null;
  cum_large_net: number | null;
  cum_mid_net: number | null;
  cum_small_net: number | null;
  cum_total_net: number | null;
  cum_broad_etf_net: number | null;
}

export interface CockpitIntradayFlowSummary {
  main_net: number | null;
  mega_net: number | null;
  large_net: number | null;
  mid_net: number | null;
  small_net: number | null;
  total_net: number | null;
  active_buy_amt: number | null;
  active_sell_amt: number | null;
  broad_etf_net: number | null;
}

export interface CockpitIntradayFlowData {
  ready: boolean;
  disabled_reason?: string | null;
  max_flow_days?: number;
  scope: 'market_all_a' | 'etf_single' | 'stock_single' | string;
  scope_label: string;
  tick_count: number;
  summary: CockpitIntradayFlowSummary | null;
  points: CockpitIntradayFlowPoint[];
  methodology_note: string;
}

export interface CockpitIntradayOverlayPoint {
  date: string;
  time: string;
  close: number | null;
  pct_chg: number | null;
  intraday_pct_chg: number | null;
}

export interface CockpitIntradayOverlaySeries {
  symbol: string;
  name: string;
  asset_type: 'index' | 'etf' | 'stock';
  base_pre_close: number | null;
  points: CockpitIntradayOverlayPoint[];
}

export interface CockpitIntradayData {
  symbol: string;
  name: string;
  asset_type: 'index' | 'etf' | 'stock';
  trade_date: string | null;
  freq: '1m' | '5m';
  effective_freq?: '1m' | '5m';
  auto_downsampled?: boolean;
  truncated?: boolean;
  max_days_cap?: number;
  days_count?: number;
  trade_dates?: string[];
  start_date?: string | null;
  end_date?: string | null;
  pre_close: number | null;
  base_pre_close?: number | null;
  day_pre_closes?: Record<string, number>;
  prev_trade_date: string | null;
  next_trade_date: string | null;
  day_boundaries?: number[];
  total_amount_yuan?: number | null;
  points: CockpitIntradayPoint[];
  overlay_series?: CockpitIntradayOverlaySeries[];
  intraday_flow?: CockpitIntradayFlowData | null;
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitMacroDay {
  trade_day: string;
  total_amount_yuan: number | null;
  up_count: number | null;
  down_count: number | null;
  flat_count: number | null;
  main_net_inflow: number | null;
  mega_net_inflow: number | null;
  large_net_inflow: number | null;
  mid_net_inflow: number | null;
  small_net_inflow: number | null;
  margin_balance: number | null;
  margin_buy_amount: number | null;
  margin_repay_amount: number | null;
  margin_net_buy: number | null;
  short_sell_balance: number | null;
  margin_total_balance: number | null;
  north_value: number | null;
  north_metric: string | null;
  north_unit: string | null;
  south_net_buy_hkd: number | null;
  avg_winner_rate: number | null;
  chips_low_pct: number | null;
  chips_high_pct: number | null;
  above_ma20_pct: number | null;
  above_ma60_pct: number | null;
  macd_golden_pct: number | null;
  kdj_oversold_pct: number | null;
  kdj_overbought_pct: number | null;
  limit_up_count: number | null;
  limit_down_count: number | null;
  broken_board_count: number | null;
  broken_board_rate: number | null;
  max_streak: number | null;
  streak_2_plus_count: number | null;
  promotion_1_to_2_rate: number | null;
  promotion_2_to_3_rate: number | null;
  prev_limit_up_avg_pct: number | null;
  limit_order_total_yuan: number | null;
  auction_total_amount: number | null;
  auction_surge_count: number | null;
  auction_plunge_count: number | null;
  opt_atm_iv_300: number | null;
  opt_atm_iv_50: number | null;
  opt_atm_iv_1000: number | null;
}

export interface CockpitMacroSeriesData {
  ready: boolean;
  latest_day: CockpitMacroDay | null;
  items: CockpitMacroDay[];
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchCockpitStatus(): Promise<ApiResponse<CockpitStatusData>> {
  return getJson<ApiResponse<CockpitStatusData>>('/api/v2/workspace/cockpit/status');
}

export function fetchCockpitInstruments(
  q?: string,
): Promise<ApiResponse<CockpitInstrumentCatalog>> {
  return getJson<ApiResponse<CockpitInstrumentCatalog>>(
    `/api/v2/workspace/cockpit/instruments${buildQuery({ q })}`,
  );
}

export function fetchCockpitBars(params: {
  symbol: string;
  period?: '1d' | '1w' | '1M' | '5m' | '15m' | '30m' | '60m';
  startDate?: string;
  endDate?: string;
  limit?: number;
  assetType?: 'auto' | 'index' | 'etf' | 'stock';
  overlay?: string;
  adjust?: 'qfq' | 'hfq' | 'raw';
  includeFlow?: boolean;
}): Promise<ApiResponse<CockpitBarsData>> {
  return getJson<ApiResponse<CockpitBarsData>>(
    `/api/v2/workspace/cockpit/bars${buildQuery({
      symbol: params.symbol,
      period: params.period || '1d',
      start_date: params.startDate,
      end_date: params.endDate,
      limit: params.limit ? String(params.limit) : '240',
      asset_type: params.assetType || 'auto',
      overlay: params.overlay || undefined,
      adjust: params.adjust,
      include_flow: params.includeFlow ? 'true' : undefined,
    })}`,
  );
}

export function fetchCockpitIntraday(params: {
  symbol: string;
  tradeDate?: string;
  startDate?: string;
  endDate?: string;
  days?: number;
  freq?: '1m' | '5m';
  assetType?: 'auto' | 'index' | 'etf' | 'stock';
  overlaySymbols?: string[];
  includeFlow?: boolean;
}): Promise<ApiResponse<CockpitIntradayData>> {
  const cleanOverlays = params.overlaySymbols
    ?.map((s) => s.trim())
    .filter(Boolean)
    .join(',');
  return getJson<ApiResponse<CockpitIntradayData>>(
    `/api/v2/workspace/cockpit/intraday${buildQuery({
      symbol: params.symbol,
      trade_date: params.tradeDate,
      start_date: params.startDate,
      end_date: params.endDate,
      days: params.days && params.days > 1 ? String(params.days) : undefined,
      freq: params.freq || '1m',
      asset_type: params.assetType || 'auto',
      overlay_symbols: cleanOverlays || undefined,
      include_flow: params.includeFlow ? 'true' : undefined,
    })}`,
  );
}

export function fetchCockpitMacroSeries(params?: {
  endDate?: string;
  limit?: number;
}): Promise<ApiResponse<CockpitMacroSeriesData>> {
  return getJson<ApiResponse<CockpitMacroSeriesData>>(
    `/api/v2/workspace/cockpit/macro-series${buildQuery({
      end_date: params?.endDate,
      limit: params?.limit ? String(params.limit) : '120',
    })}`,
  );
}

export interface CockpitEtfCategorySummary {
  category: string;
  etf_count: number;
  net_flow_yuan: number | null;
  inflow_yuan: number | null;
  outflow_yuan: number | null;
  amount_yuan: number | null;
}

export interface CockpitCapitalOverviewData {
  ready: boolean;
  trade_date: string | null;
  margin_trade_day: string | null;
  chips_trade_day: string | null;
  hsgt_trade_day: string | null;
  etf_flow_trade_day: string | null;
  latest: CockpitMacroDay | null;
  latest_margin: CockpitMacroDay | null;
  latest_chips: CockpitMacroDay | null;
  latest_hsgt: CockpitMacroDay | null;
  series: CockpitMacroDay[];
  etf_category_summary: CockpitEtfCategorySummary[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitEtfFlowItem {
  trade_day: string;
  code: string;
  symbol: string;
  name: string | null;
  category: string;
  close: number | null;
  pct_chg: number | null;
  amount_yuan: number | null;
  shares: number | null;
  shares_change: number | null;
  est_net_flow_yuan: number | null;
  unit_nav: number | null;
  premium_rate_pct: number | null;
}

export interface CockpitEtfFlowsData {
  ready: boolean;
  trade_date: string | null;
  category: string;
  sort: string;
  items: CockpitEtfFlowItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitMarginLeaderItem {
  code: string;
  name: string;
  margin_balance: number | null;
  margin_buy_amount: number | null;
  margin_repay_amount: number | null;
  margin_net_buy: number | null;
}

export interface CockpitAuctionLeaderItem {
  code: string;
  name: string;
  auction_price: number | null;
  auction_change: number | null;
  auction_amount: number | null;
  auction_turnover_rate: number | null;
  vol_ratio: number | null;
}

export interface CockpitCapitalLeadersData {
  margin_trade_day: string | null;
  margin_top_buy: CockpitMarginLeaderItem[];
  margin_top_sell: CockpitMarginLeaderItem[];
  auction_trade_day: string | null;
  auction_surge: CockpitAuctionLeaderItem[];
  auction_plunge: CockpitAuctionLeaderItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchCockpitCapitalOverview(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<CockpitCapitalOverviewData>> {
  return getJson<ApiResponse<CockpitCapitalOverviewData>>(
    `/api/v2/workspace/cockpit/capital-overview${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '60',
    })}`,
  );
}

export function fetchCockpitEtfFlows(params?: {
  tradeDate?: string;
  category?: string;
  sort?: 'inflow' | 'outflow' | 'amount' | 'premium';
  limit?: number;
}): Promise<ApiResponse<CockpitEtfFlowsData>> {
  return getJson<ApiResponse<CockpitEtfFlowsData>>(
    `/api/v2/workspace/cockpit/etf-flows${buildQuery({
      trade_date: params?.tradeDate,
      category: params?.category || 'all',
      sort: params?.sort || 'inflow',
      limit: params?.limit ? String(params.limit) : '25',
    })}`,
  );
}

export function fetchCockpitLeaders(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<CockpitCapitalLeadersData>> {
  return getJson<ApiResponse<CockpitCapitalLeadersData>>(
    `/api/v2/workspace/cockpit/leaders${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '15',
    })}`,
  );
}

export interface CockpitLadderItem {
  trade_day: string;
  symbol: string;
  code6: string;
  name: string;
  status: 'limit_up' | 'broken' | 'limit_down' | string;
  streak: number;
  first_limit_time: string | null;
  last_limit_time: string | null;
  open_times: number | null;
  limit_order_yuan: number | null;
  amount_yuan: number | null;
  turnover_rate: number | null;
  pct_chg: number | null;
  auction_chg: number | null;
  auction_amount_yuan: number | null;
  main_net_amount_yuan: number | null;
  sector: string | null;
  theme: string | null;
  reason: string | null;
}

export interface CockpitLadderGroup {
  streak: number;
  label: string;
  count: number;
  items: CockpitLadderItem[];
}

export interface CockpitSentimentLadderData {
  ready: boolean;
  trade_date: string | null;
  ladder_trade_day: string | null;
  latest: CockpitMacroDay | null;
  series: CockpitMacroDay[];
  ladder_groups: CockpitLadderGroup[];
  broken_pool: CockpitLadderItem[];
  limit_down_pool: CockpitLadderItem[];
  sector_counts: Array<{ sector: string; count: number }>;
  writes_performed: boolean;
  llm_calls: number;
}

export interface CockpitLhbSeat {
  direction: string | null;
  seq_no: number | null;
  branch_name: string;
  is_institution: boolean;
  buy_amount_yuan: number;
  sell_amount_yuan: number;
  net_amount_yuan: number;
}

export interface CockpitLhbInstitutionStock {
  code6: string;
  symbol: string;
  name: string;
  lhb_type: string | null;
  seat_count: number;
  buy_yuan: number;
  sell_yuan: number;
  net_yuan: number;
}

export interface CockpitLhbHotBranch {
  branch_name: string;
  stock_count: number;
  buy_yuan: number;
  sell_yuan: number;
  net_yuan: number;
  stock_names: string[];
}

export interface CockpitLhbStockDetail {
  code6: string;
  symbol: string;
  name: string;
  lhb_type: string | null;
  buy_yuan: number;
  sell_yuan: number;
  net_yuan: number;
  inst_net_yuan: number;
  seats: CockpitLhbSeat[];
}

export interface CockpitLhbOverviewData {
  ready: boolean;
  trade_date: string | null;
  total_stocks?: number;
  institution_stocks: CockpitLhbInstitutionStock[];
  hot_branches: CockpitLhbHotBranch[];
  stock_list: CockpitLhbStockDetail[];
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchCockpitSentimentLadder(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<CockpitSentimentLadderData>> {
  return getJson<ApiResponse<CockpitSentimentLadderData>>(
    `/api/v2/workspace/cockpit/sentiment-ladder${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '45',
    })}`,
  );
}

export function fetchCockpitLhb(params?: {
  tradeDate?: string;
  limit?: number;
  branchQ?: string;
}): Promise<ApiResponse<CockpitLhbOverviewData>> {
  return getJson<ApiResponse<CockpitLhbOverviewData>>(
    `/api/v2/workspace/cockpit/lhb${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '30',
      branch_q: params?.branchQ,
    })}`,
  );
}

export interface CockpitMacroErpRow {
  trade_day: string;
  hs300_pe_ttm: number | null;
  hs300_earnings_yield_pct: number | null;
  hs300_dv_ttm: number | null;
  hs300_member_count: number | null;
  pe_source: string | null;
  cn_10y_yield: number | null;
  cn_1y_yield: number | null;
  cn_aaa_10y_yield: number | null;
  erp_pct: number | null;
  div_spread_pct: number | null;
  cn_term_spread_bp: number | null;
  cn_credit_spread_bp: number | null;
  us_10y_yield: number | null;
  us_10y_real_yield: number | null;
  us_breakeven_10y: number | null;
  cn_us_10y_spread_bp: number | null;
  usdcnh_close: number | null;
  erp_pct_rank_5y: number | null;
  erp_pct_rank_10y: number | null;
  policy_total: number | null;
  monetary_cnt: number | null;
  regulation_cnt: number | null;
  enforcement_cnt: number | null;
  policy_total_20d_ma: number | null;
  monetary_cnt_20d_ma: number | null;
  regulation_cnt_20d_ma: number | null;
}

export interface CockpitMacroErpSpreadItem {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  components: string;
}

export interface CockpitMacroErpGlassBox {
  formula: string;
  substitution: string;
  spreads: CockpitMacroErpSpreadItem[];
  lineage: {
    datasets: string[];
    as_of_date: string | null;
    pe_source: string;
    pe_source_label: string;
    availability_note: string;
    limitations: string[];
  };
}

export interface CockpitMacroErpData {
  status: 'ready' | 'empty' | string;
  reason?: string;
  trade_date?: string | null;
  latest: CockpitMacroErpRow | null;
  series: CockpitMacroErpRow[];
  percentile_bands: {
    p20: number | null;
    p50: number | null;
    p80: number | null;
    sample_days: number;
  };
  glassbox: CockpitMacroErpGlassBox | null;
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchCockpitMacroErp(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<CockpitMacroErpData>> {
  return getJson<ApiResponse<CockpitMacroErpData>>(
    `/api/v2/workspace/cockpit/macro-erp${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '250',
    })}`,
  );
}

export interface MarketChipInstRadarsData {
  as_of_date: string;
  broker_effective_month: string | null;
  broker_new_consensus: Array<{
    code6: string;
    symbol: string;
    name: string;
    month: string;
    broker_count: number;
    prev_month_broker_count: number;
    is_new_consensus: boolean;
    brokers: string[];
  }>;
  survey_surge: Array<{
    code6: string;
    symbol: string;
    name: string;
    recent_30d_count: number;
    past_12m_monthly_avg: number;
    surv_surge_ratio: number | null;
    latest_surv_date: string;
  }>;
  unlock_warning_30d: Array<{
    code6: string;
    symbol: string;
    next_float_date: string;
    days_to_float: number;
    total_float_ratio_30d_pct: number | null;
    total_float_share_30d: number | null;
    event_count: number;
    share_types: string[];
  }>;
  pit_enforced: boolean;
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchMarketChipInstRadars(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<MarketChipInstRadarsData>> {
  return getJson<ApiResponse<MarketChipInstRadarsData>>(
    `/api/v2/workspace/cockpit/chip-inst-radars${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '30',
    })}`,
  );
}

export interface MarketEtfPassiveLeaderItem {
  code6: string;
  symbol: string;
  name: string;
  industry: string;
  passive_flow_yuan: number;
  broad_etf_flow_yuan: number;
  sector_etf_flow_yuan: number;
  etf_count: number;
  amount_yuan: number | null;
  passive_turnover_ratio_pct: number | null;
}

export interface MarketEtfPassiveIndustryItem {
  industry: string;
  passive_flow_yuan: number;
  broad_etf_flow_yuan: number;
  sector_etf_flow_yuan: number;
  stock_count: number;
}

export interface MarketEtfPassiveLeadersData {
  status: 'ready' | 'empty' | string;
  trade_date: string | null;
  data_source: string;
  stock_count: number;
  market_total_passive_flow_yuan: number;
  broad_total_yuan: number;
  sector_total_yuan: number;
  inflow_top20: MarketEtfPassiveLeaderItem[];
  outflow_top20: MarketEtfPassiveLeaderItem[];
  industry_summary: MarketEtfPassiveIndustryItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export function fetchMarketEtfPassiveLeaders(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<MarketEtfPassiveLeadersData>> {
  return getJson<ApiResponse<MarketEtfPassiveLeadersData>>(
    `/api/v2/workspace/cockpit/etf-passive-leaders${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '20',
    })}`,
  );
}

export interface HeatCrowdingPoint {
  code6: string;
  symbol: string;
  name: string;
  current_rank: number | null;
  rank_change: number | null;
  pct_chg: number | null;
  last_price: number | null;
  main_net_inflow_ratio: number | null;
  main_net_inflow_wan: number | null;
  winner_rate: number | null;
  top_keywords: string[];
}

export interface HeatConceptTopItem {
  rank: number | null;
  sector_name: string;
  sector_code: string;
  pct_chg: number | null;
  turnover_rate: number | null;
  up_count: number | null;
  down_count: number | null;
  leading_stock: string;
  leading_stock_chg: number | null;
}

export interface MarketHeatCrowdingData {
  status: 'ready' | 'empty' | string;
  trade_date: string | null;
  chips_trade_date?: string | null;
  concept_trade_date?: string | null;
  coverage_start_date: string | null;
  point_count?: number;
  points: HeatCrowdingPoint[];
  concept_top15: HeatConceptTopItem[];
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

export function fetchMarketHeatCrowding(params?: {
  tradeDate?: string;
  limit?: number;
}): Promise<ApiResponse<MarketHeatCrowdingData>> {
  return getJson<ApiResponse<MarketHeatCrowdingData>>(
    `/api/v2/workspace/cockpit/heat-crowding${buildQuery({
      trade_date: params?.tradeDate,
      limit: params?.limit ? String(params.limit) : '100',
    })}`,
  );
}

/* ---------- Wave 2 · R4: Future 30-Day Catalyst Calendar ---------- */

export interface CatalystEventItem {
  id: string;
  event_id?: number;
  event_date: string;
  category: 'unlock' | 'earnings' | 'dividend' | 'macro' | 'custom' | string;
  sub_category?: string;
  color: 'red' | 'blue' | 'purple' | 'gold' | string;
  importance: 'high' | 'normal' | 'low' | string;
  symbol: string | null;
  domain_id?: string | null;
  stock_name: string | null;
  title: string;
  detail: string;
  source: string;
  editable: boolean;
}

export interface CatalystCalendarData {
  scope: 'all' | 'watchlist' | 'domain';
  domain_id: string | null;
  symbol: string | null;
  as_of_date: string;
  end_date: string;
  days_ahead: number;
  total_count: number;
  counts_by_category: Record<string, number>;
  grouped_by_date: Array<{ date: string; items: CatalystEventItem[] }>;
  events: CatalystEventItem[];
  writes_performed: boolean;
  llm_calls: number;
  sources: string[];
}

export function fetchCatalystCalendar(params?: {
  scope?: 'all' | 'watchlist' | 'domain';
  domainId?: string;
  symbol?: string;
  daysAhead?: number;
  asOfDate?: string;
}): Promise<ApiResponse<CatalystCalendarData>> {
  return getJson<ApiResponse<CatalystCalendarData>>(
    `/api/v2/workspace/catalyst-calendar${buildQuery({
      scope: params?.scope || 'all',
      domain_id: params?.domainId,
      symbol: params?.symbol,
      days_ahead: params?.daysAhead ? String(params.daysAhead) : '30',
      as_of_date: params?.asOfDate,
    })}`,
  );
}

export function createCustomCatalystEvent(payload: {
  event_date: string;
  title: string;
  category?: string;
  symbol?: string;
  domain_id?: string;
  importance?: 'high' | 'normal' | 'low';
  note?: string;
}): Promise<ApiResponse<{ event: Record<string, unknown>; llm_calls: number }>> {
  return postJson<ApiResponse<{ event: Record<string, unknown>; llm_calls: number }>>(
    '/api/v2/workspace/catalyst-calendar/custom',
    payload,
  );
}

export function deleteCustomCatalystEvent(
  eventId: number,
): Promise<ApiResponse<{ deleted: boolean; event_id: number; llm_calls: number }>> {
  return deleteJson<ApiResponse<{ deleted: boolean; event_id: number; llm_calls: number }>>(
    `/api/v2/workspace/catalyst-calendar/custom/${eventId}`,
  );
}

/* ---------- Pro Charting Overhaul · V1/V3: Chart Drawings CRUD ---------- */

export type ChartDrawingType = 'hline' | 'trendline' | 'price_note';
export type ChartDrawingLineStyle = 'solid' | 'dashed' | 'dotted';

export interface ChartDrawingPoint {
  time?: string;
  price: number;
}

export interface ChartDrawingItem {
  drawing_id: number;
  symbol: string;
  period: string;
  drawing_type: ChartDrawingType;
  label: string;
  color: string;
  line_style: ChartDrawingLineStyle;
  points: ChartDrawingPoint[];
  visible: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChartDrawingListData {
  symbol: string;
  period: string | null;
  items: ChartDrawingItem[];
  count: number;
  table_ready: boolean;
  writes_performed: boolean;
  llm_calls: number;
}

export interface ChartDrawingCreatePayload {
  symbol: string;
  period?: string;
  drawing_type: ChartDrawingType;
  label?: string;
  color?: string;
  line_style?: ChartDrawingLineStyle;
  points: ChartDrawingPoint[];
  visible?: boolean;
}

export interface ChartDrawingUpdatePayload {
  label?: string;
  color?: string;
  line_style?: ChartDrawingLineStyle;
  points?: ChartDrawingPoint[];
  visible?: boolean;
}

export function fetchChartDrawings(params: {
  symbol: string;
  period?: string;
}): Promise<ApiResponse<ChartDrawingListData>> {
  return getJson<ApiResponse<ChartDrawingListData>>(
    `/api/v2/workspace/chart-drawings${buildQuery({
      symbol: params.symbol,
      period: params.period,
    })}`,
  );
}

export function createChartDrawing(
  payload: ChartDrawingCreatePayload,
): Promise<ApiResponse<{ item: ChartDrawingItem; llm_calls: number }>> {
  return postJson<ApiResponse<{ item: ChartDrawingItem; llm_calls: number }>>(
    '/api/v2/workspace/chart-drawings',
    payload,
  );
}

export function updateChartDrawing(
  drawingId: number,
  payload: ChartDrawingUpdatePayload,
): Promise<ApiResponse<{ item: ChartDrawingItem; llm_calls: number }>> {
  return putJson<ApiResponse<{ item: ChartDrawingItem; llm_calls: number }>>(
    `/api/v2/workspace/chart-drawings/${drawingId}`,
    payload,
  );
}

export function deleteChartDrawing(
  drawingId: number,
): Promise<ApiResponse<{ deleted: boolean; drawing_id: number; llm_calls: number }>> {
  return deleteJson<ApiResponse<{ deleted: boolean; drawing_id: number; llm_calls: number }>>(
    `/api/v2/workspace/chart-drawings/${drawingId}`,
  );
}
