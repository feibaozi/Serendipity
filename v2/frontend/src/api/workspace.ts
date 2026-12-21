import { deleteJson, getJson, postJson, type ApiResponse } from './http';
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
