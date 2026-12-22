import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { ScoreEvidenceDetail, ScoreFactorV2, ScoreProtocolV2, StockEvidenceData } from './stocks';
import type { ResearchStabilityConclusionRobustness } from './research';
import type { FactCoverageSummary, FactScoreSummary, PipelineRun, ResearchAttributionStock, UniverseScope } from './admin';

export interface ThemePreviewMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ThemePreviewChatResult {
  status: 'success' | 'error';
  content?: string;
  message?: string;
  caption?: string;
  error_category?: string;
  model?: string;
  key_slot?: string;
  selection_reason?: string;
  fallback_used?: boolean;
}

export interface DomainListItem {
  domain_id: string;
  name: string;
  description?: string;
  chain_count?: number;
  keyword_count?: number;
  creation_mode?: 'direct_creation' | 'reverse_discovery' | string;
  origin?: Record<string, unknown>;
  research_preferences?: DomainResearchPreferences;
  history?: {
    effective_from?: string | null;
    policy_version?: string | null;
    status?: string | null;
    strict_ready?: boolean;
  };
  error?: string;
}

export interface DomainConfigValidationIssue {
  severity: string;
  code: string;
  message: string;
  detail?: string;
}

export interface DomainConfigValidationResult {
  passed: boolean;
  saved?: boolean;
  domain_id?: string;
  config_path?: string;
  chain_path?: string;
  matching_network_initialization?: { status: 'queued' | 'failed'; run_id?: string; error?: string };
  issues: DomainConfigValidationIssue[];
  metrics: Record<string, number | string>;
  normalized_domain_yaml?: string | null;
  normalized_chain_json?: string | null;
}

export interface DomainInitializationStep {
  key: string;
  label: string;
  status: 'completed' | 'partial' | 'pending' | 'blocked' | 'deferred';
  completed: boolean;
  required: boolean;
  detail: string;
}

export interface DomainInitializationStatus {
  domain_id: string;
  object_identity?: { status: 'not_initialized' | 'ready' | 'pending'; expected_nodes: number; bound_nodes: number; pending_nodes: number; structural_nodes?: number } | null;
  matching_network: { status: 'ready'; network_id: string } | { status: 'blocked'; error_code: string };
  status: 'ready' | 'in_progress' | 'blocked';
  progress_pct: number;
  completed_count: number;
  total_count: number;
  steps: DomainInitializationStep[];
  stock_codes: string[];
  pending_steps: string[];
  deferred_steps?: string[];
  blocking_reasons: string[];
  readiness: Record<string, unknown>;
  metrics: Record<string, number>;
}

export interface DomainQdcCoverage {
  domain_id: string;
  store_ready: boolean;
  total_stocks: number;
  daily_covered_count: number;
  daily_coverage_pct: number;
  financial_covered_count: number;
  financial_coverage_pct: number;
  latest_trade_day: string | null;
  latest_report_period: string | null;
  missing_daily: string[];
  missing_financial: string[];
  source_note: string;
}

export function fetchDomainQdcCoverage(domainId: string): Promise<ApiResponse<DomainQdcCoverage>> {
  return getJson<ApiResponse<DomainQdcCoverage>>(`/api/v2/domains/${encodeURIComponent(domainId)}/qdc-coverage`);
}

export interface DomainWizardMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface DomainResearchPreferences {
  investment_horizon: 'short' | 'medium' | 'long' | 'mixed';
  horizon_days: number[];
  tracking_mode: 'event_driven' | 'trend' | 'mixed';
  market_scope: 'a_share' | 'a_share_overseas' | 'a_share_overseas_commodity_macro';
  focus_factors: string[];
  research_purpose: 'theme_discovery' | 'project_tracking' | 'chain_analysis';
  chain_scope: 'full_chain' | 'focus_chain' | 'reverse_expansion';
  mapping_preference: 'a_share_first' | 'include_reference';
}

export type DomainCreationOriginType = 'direct_creation' | 'reverse_discovery';

export interface DomainWizardChatResult {
  status: 'success' | 'error';
  content?: string;
  message?: string;
  domain_yaml?: string | null;
  chain_json?: string | null;
  chain_draft_status?: 'valid_structure' | 'invalid_structure' | 'missing';
  chain_draft_error?: string | null;
  chain_generation_stage_used?: boolean;
  explanation?: string;
  detected_domain_id?: string;
  caption?: string;
  error_category?: string;
  model?: string;
  key_slot?: string;
  selection_reason?: string;
  fallback_used?: boolean;
}

export interface DomainOverview {
  domain: Record<string, unknown>;
  chain_summary: Record<string, unknown>;
  top_themes: ThemeSummary[];
  available_domain_count: number;
  generated_at: string;
}

export interface ThemeSummary {
  theme_id: string;
  theme_name: string;
  parent_node_id?: string | null;
  layer?: number | null;
  layer_name?: string | null;
  node_type?: string | null;
  description?: string;
  stock_count: number;
  stocks: Array<{ stock_code: string; stock_name?: string | null }>;
  mainline_score?: null | ScoreProtocolV2;
  industrial_logic_score?: null | ScoreProtocolV2;
  market_confirmation_score?: null | ScoreProtocolV2;
  bottleneck_score?: null | ScoreProtocolV2;
  fact_coverage?: FactCoverageSummary | null;
  fact_score_summary?: FactScoreSummary | null;
}

export interface ThemeDetail {
  domain_id: string;
  theme: ThemeSummary;
  parent_path: Array<Record<string, unknown>>;
  children: Array<Record<string, unknown>>;
  stock_scores: Array<Record<string, unknown>>;
  review_context?: ThemeReviewContext | null;
  dynamic_score_requested?: boolean;
}

export interface ThemeScoreSnapshot {
  snapshot_id: string;
  domain_id: string;
  theme_id: string;
  theme_name?: string | null;
  score_type: string;
  score_version: string;
  score_schema_version?: string;
  snapshot_date: string;
  as_of: string;
  total_score: number;
  rating?: string | null;
  score?: ScoreProtocolV2;
  source_quality?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  history_view_version?: string;
  score_axes?: {
    mainline: { score: number | null; available: boolean };
    industrial_logic: { score: number | null; available: boolean };
    market_confirmation: { score: number | null; available: boolean };
  };
  quadrant?: {
    key: string;
    label: string;
    threshold: number;
    industrial_logic_score: number | null;
    market_confirmation_score: number | null;
  };
  history_quality_status?: string;
}

export interface ThemeScoreHistory {
  domain_id: string;
  theme_id: string;
  score_version?: string | null;
  snapshot_count: number;
  snapshots: ThemeScoreSnapshot[];
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
  history_view_version?: string | null;
}

export interface ThemeStageSnapshot {
  stage_snapshot_id: string;
  domain_id: string;
  theme_id: string;
  theme_name?: string | null;
  stage_version: string;
  score_version: string;
  snapshot_date: string;
  as_of: string;
  stage_label: string;
  stage_score: number;
  confidence: number;
  previous_stage_label?: string | null;
  stage_changed: number;
  features?: Record<string, unknown>;
  weights?: Record<string, unknown>;
  source_quality?: Record<string, unknown>;
  evidence_refs?: Array<Record<string, unknown>>;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
}

export interface ThemeStageHistory {
  domain_id: string;
  theme_id: string;
  stage_version: string;
  snapshot_count: number;
  snapshots: ThemeStageSnapshot[];
  latest?: ThemeStageSnapshot | null;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
}

export interface ChainOpportunity {
  node_id: string;
  node_name: string;
  parent_node_id?: string | null;
  layer?: number | null;
  layer_name?: string | null;
  score_version: string;
  snapshot_date?: string;
  as_of?: string;
  total_score: number | null;
  rating?: string | null;
  quality_status?: string;
  factors?: ScoreFactorV2[];
  source_quality?: Record<string, unknown>;
  missing_items?: string[];
  formula?: string;
  methodology?: string;
  disclaimer?: string;
  a_share_tickers?: string[];
  a_share_names?: string[];
  evidence_refs?: Array<Record<string, unknown>>;
}

export interface ChainOpportunityFactCoverage {
  domain_id: string;
  node_id: string;
  node_name?: string | null;
  fact_coverage: FactCoverageSummary;
}

export interface ChainOpportunityList {
  domain_id: string;
  snapshot_date: string;
  score_version: string;
  opportunity_count: number;
  opportunities: ChainOpportunity[];
}

export interface ThemeReviewContextHorizon {
    horizon_days: number;
    status: 'available' | 'partial' | 'insufficient' | string;
    event_count: number;
  settled_event_count: number;
  coverage_pct: number;
  basket_return_count: number;
  benchmark_compared_count: number;
  excess_return_count: number;
  average_basket_return_pct?: number | null;
  average_benchmark_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_win_rate_pct?: number | null;
  conclusion_robustness?: ResearchStabilityConclusionRobustness | null;
  attribution?: ThemeReviewContextAttribution;
}

export interface ThemeReviewContextAttribution {
  status: 'available' | 'partial' | 'insufficient' | string;
  stock_count: number;
  covered_stock_count: number;
  coverage_pct?: number | null;
  top_contributors: ResearchAttributionStock[];
  top_drags: ResearchAttributionStock[];
  top1_abs_concentration_pct?: number | null;
  source_table?: string;
}

export interface ThemeReviewContextActionSignal {
  status: 'available' | 'partial' | 'missing' | string;
  source_table?: string;
  snapshot_date?: string | null;
  basket_stock_count: number;
  matched_stock_count: number;
  coverage_pct?: number | null;
  action_label_counts: Record<string, number>;
  signals: Array<{
    stock_code: string;
    stock_name?: string | null;
    snapshot_date?: string | null;
    total_score?: number | null;
    action_label?: string | null;
    scope_status?: string | null;
    score_version?: string | null;
    source_snapshot_id?: string | null;
  }>;
}

export interface ThemeReviewContext {
  version: string;
  status: 'observed' | 'partial' | 'insufficient' | 'no_history' | string;
  label: string;
  reason: string;
  domain_id: string;
  theme_id: string;
  before_trade_date: string;
  event_count: number;
  source_event_ids: string[];
  source_date_range: {
    min_event_date?: string | null;
    max_event_date?: string | null;
  };
  horizons: Record<string, ThemeReviewContextHorizon>;
  policy: {
    read_only?: boolean;
    future_data_used?: boolean;
    event_cutoff?: string;
    settlement_cutoff?: string;
    unsettled_excluded_from_metrics?: boolean;
    current_score_not_used?: boolean;
    disclaimer?: string;
  };
  source_tables: string[];
    events: Array<{
    research_event_id: string;
    event_date: string;
    event_type?: string | null;
    domain_id?: string | null;
    theme_id?: string | null;
    theme_name?: string | null;
    chain_node_id?: string | null;
    action_signal: ThemeReviewContextActionSignal;
    horizons: Record<string, {
      status: string;
      calc_date?: string | null;
      settlement_trade_date?: string | null;
      basket_return_pct?: number | null;
      benchmark_return_pct?: number | null;
      excess_return_pct?: number | null;
      max_drawdown_pct?: number | null;
      attribution?: ThemeReviewContextAttribution;
    }>;
  }>;
}

export function fetchDomains(): Promise<ApiResponse<DomainListItem[]>> {
  return getJson<ApiResponse<DomainListItem[]>>('/api/v2/domains');
}

export function previewDomainConfig(payload: {
  domainId: string;
  domainYaml: string;
  chainJson: string;
  preferences?: DomainResearchPreferences;
  originType?: DomainCreationOriginType;
  sourceCandidateId?: string;
}): Promise<ApiResponse<DomainConfigValidationResult>> {
  return postJson<ApiResponse<DomainConfigValidationResult>>('/api/v2/domains/config/preview', {
    domain_id: payload.domainId,
    domain_yaml: payload.domainYaml,
    chain_json: payload.chainJson,
    preferences: payload.preferences ?? {},
    origin_type: payload.originType ?? 'direct_creation',
    source_candidate_id: payload.sourceCandidateId ?? '',
  });
}

export function saveDomainConfig(payload: {
  domainId: string;
  domainYaml: string;
  chainJson: string;
  overwrite: boolean;
  preferences?: DomainResearchPreferences;
  originType?: DomainCreationOriginType;
  sourceCandidateId?: string;
}): Promise<ApiResponse<DomainConfigValidationResult>> {
  return postJson<ApiResponse<DomainConfigValidationResult>>('/api/v2/domains/config/save', {
    domain_id: payload.domainId,
    domain_yaml: payload.domainYaml,
    chain_json: payload.chainJson,
    overwrite: payload.overwrite,
    preferences: payload.preferences ?? {},
    origin_type: payload.originType ?? 'direct_creation',
    source_candidate_id: payload.sourceCandidateId ?? '',
  });
}

export function fetchDomainInitializationStatus(domainId: string): Promise<ApiResponse<DomainInitializationStatus>> {
  return getJson<ApiResponse<DomainInitializationStatus>>(
    `/api/v2/domains/${encodeURIComponent(domainId)}/initialization-status`,
  );
}

export function createDomainInitializationRun(payload: {
  domainId: string;
  universeSnapshotId?: string;
  themeLimit?: number;
  themeWorkers?: number;
  chainNodeLimit?: number;
  analysisStockLimit?: number;
  confirmPaidLlm?: boolean;
}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>(
    `/api/v2/domains/${encodeURIComponent(payload.domainId)}/initialization`,
    {
      universe_snapshot_id: payload.universeSnapshotId ?? null,
      theme_limit: payload.themeLimit ?? 100,
      theme_workers: payload.themeWorkers ?? 2,
      chain_node_limit: payload.chainNodeLimit ?? 200,
      analysis_stock_limit: payload.analysisStockLimit ?? 20,
      confirm_paid_llm: Boolean(payload.confirmPaidLlm),
    },
  );
}

export function sendDomainWizardChat(
  userMessage: string,
  conversationHistory: DomainWizardMessage[] = [],
  domainId = '',
  options: {
    preferences?: DomainResearchPreferences;
    originType?: DomainCreationOriginType;
    sourceCandidateId?: string;
    domainYaml?: string;
    chainJson?: string;
    confirmPaidLlm?: boolean;
  } = {},
): Promise<ApiResponse<DomainWizardChatResult>> {
  return postJson<ApiResponse<DomainWizardChatResult>>('/api/v2/domains/config/chat', {
    user_message: userMessage,
    conversation_history: conversationHistory.slice(-12),
    domain_id: domainId,
    preferences: options.preferences ?? {},
    origin_type: options.originType ?? 'direct_creation',
    source_candidate_id: options.sourceCandidateId ?? '',
    domain_yaml: options.domainYaml ?? '',
    chain_json: options.chainJson ?? '',
    confirm_paid_llm: Boolean(options.confirmPaidLlm),
  });
}

export function fetchDomainOverview(domainId: string): Promise<ApiResponse<DomainOverview>> {
  return getJson<ApiResponse<DomainOverview>>(`/api/v2/domains/${domainId}/overview?theme_limit=8`);
}

export function fetchDomainThemes(domainId: string): Promise<ApiResponse<{ domain_id: string; theme_count: number; themes: ThemeSummary[] }>> {
  return getJson<ApiResponse<{ domain_id: string; theme_count: number; themes: ThemeSummary[] }>>(
    `/api/v2/domains/${domainId}/themes?stock_limit=6`,
  );
}

export function fetchThemeDetail(
  domainId: string,
  themeId: string,
  includeStockScores = false,
  includeDynamicScore = false,
  includeFactScores = false,
  reviewDate?: string,
): Promise<ApiResponse<ThemeDetail>> {
  const query = new URLSearchParams({
    stock_limit: '5',
    include_stock_scores: String(includeStockScores),
    include_dynamic_score: String(includeDynamicScore),
    include_fact_scores: String(includeFactScores),
  });
  if (reviewDate) query.set('review_date', reviewDate);
  return getJson<ApiResponse<ThemeDetail>>(
    `/api/v2/domains/${domainId}/themes/${themeId}?${query.toString()}`,
  );
}

export function persistThemeScoreSnapshot(
  domainId: string,
  themeId: string,
  stockLimit = 5,
  universeSnapshotId?: string | null,
): Promise<ApiResponse<{ theme: ThemeSummary; snapshot: ThemeScoreSnapshot; history: ThemeScoreHistory }>> {
  const query = new URLSearchParams({ stock_limit: String(stockLimit) });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return postJson<ApiResponse<{ theme: ThemeSummary; snapshot: ThemeScoreSnapshot; history: ThemeScoreHistory }>>(
    `/api/v2/domains/${domainId}/themes/${themeId}/score-snapshots?${query.toString()}`,
  );
}

export function fetchThemeScoreHistory(
  domainId: string,
  themeId: string,
  limit = 90,
  universeSnapshotId?: string | null,
): Promise<ApiResponse<ThemeScoreHistory>> {
  const query = new URLSearchParams({
    limit: String(limit),
    score_version: 'theme_mainline_dynamic_v3',
  });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<ThemeScoreHistory>>(
    `/api/v2/domains/${domainId}/themes/${themeId}/score-snapshots?${query.toString()}`,
  );
}

export function sendThemePreviewChat(
  domainId: string,
  themeId: string,
  userMessage: string,
  conversationHistory: ThemePreviewMessage[] = [],
  confirmPaidLlm = true,
): Promise<ApiResponse<ThemePreviewChatResult>> {
  return postJson<ApiResponse<ThemePreviewChatResult>>('/api/v2/llm/theme-preview-chat', {
    domain_id: domainId,
    theme_id: themeId,
    user_message: userMessage,
    conversation_history: conversationHistory.slice(-30),
    confirm_paid_llm: confirmPaidLlm,
  });
}

export function fetchChainOpportunities(
  domainId: string,
  limit = 200,
  asOf?: string,
): Promise<ApiResponse<ChainOpportunityList>> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (asOf) query.set('as_of', asOf);
  return getJson<ApiResponse<ChainOpportunityList>>(
    `/api/v2/domains/${domainId}/chain-opportunities?${query.toString()}`,
  );
}

export function fetchChainOpportunityFactCoverage(
  domainId: string,
  nodeId: string,
  tradeDate?: string,
): Promise<ApiResponse<ChainOpportunityFactCoverage>> {
  const query = tradeDate ? `?trade_date=${encodeURIComponent(tradeDate)}` : '';
  return getJson<ApiResponse<ChainOpportunityFactCoverage>>(
    `/api/v2/domains/${domainId}/chain-opportunities/${encodeURIComponent(nodeId)}/fact-coverage${query}`,
  );
}

export function fetchThemeStageHistory(
  domainId: string,
  themeId: string,
  limit = 90,
  universeSnapshotId?: string | null,
): Promise<ApiResponse<ThemeStageHistory>> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<ThemeStageHistory>>(
    `/api/v2/domains/${domainId}/themes/${themeId}/stage-history?${query.toString()}`,
  );
}

export function persistThemeBottleneckEvidence(domainId: string, themeId: string): Promise<ApiResponse<{ theme: ThemeSummary; evidence: StockEvidenceData }>> {
  return postJson<ApiResponse<{ theme: ThemeSummary; evidence: StockEvidenceData }>>(
    `/api/v2/domains/${domainId}/themes/${themeId}/evidence?stock_limit=20`,
  );
}

export function fetchLatestThemeBottleneckEvidence(domainId: string, themeId: string): Promise<ApiResponse<ScoreEvidenceDetail>> {
  return getJson<ApiResponse<ScoreEvidenceDetail>>(`/api/v2/domains/${domainId}/themes/${themeId}/evidence`);
}

/* ── SOP 18 G0 + G1 Domain Snapshot Refresh, Live Chain Heatmap, Object Explorer & Config Diff ── */

export interface DomainSnapshotRefreshResult {
  domain_id: string;
  config_hash: string;
  universe_snapshot_id: string;
  scope_status: string;
  status: string;
  quality_status: string;
  trade_dates: string[];
  latest_trade_date?: string | null;
  lookback_days?: number;
  node_count?: number;
  theme_score_count: number;
  theme_stage_count: number;
  stage_ready_count?: number;
  stage_warmup_count?: number;
  chain_opportunity_count: number;
  partial_count: number;
  llm_calls: number;
  refreshed_at?: string;
  elapsed_seconds?: number;
  note?: string;
}

export interface AllDomainSnapshotRefreshResult {
  status: string;
  quality_status: string;
  universe_snapshot_id: string;
  scope_status: string;
  domain_count: number;
  succeeded_domain_count: number;
  failed_domain_count: number;
  theme_score_count: number;
  theme_stage_count: number;
  chain_opportunity_count: number;
  llm_calls: number;
  domains: DomainSnapshotRefreshResult[];
  failed_domains: Array<{ domain_id: string; error: string }>;
  refreshed_at: string;
  elapsed_seconds: number;
}

export type StockExposureTier = 'core' | 'partial' | 'concept';

export interface StockExposureWeightEntry {
  tier: StockExposureTier;
  weight: number;
  basis?: string;
}

export type EdgeRoleType =
  | 'demand_pull'
  | 'cost_input'
  | 'substitute'
  | 'bottleneck'
  | 'company_exposure'
  | 'other';

export type EdgePolarity = -1 | 0 | 1;

export type EdgeLagType = 'intraday_theme' | 'short_1_5d' | 'fundamental_quarter';

export interface ChainHeatmapStockLeader {
  code6: string;
  symbol: string;
  stock_name: string;
  close: number;
  pct_1d: number | null;
  pct_5d: number | null;
  pct_20d: number | null;
  amount_yuan: number | null;
  main_net_1d_yuan: number | null;
  main_net_5d_yuan: number | null;
  exposure_weight?: number;
  exposure_tier?: StockExposureTier | string;
}

export interface ChainHeatmapNode {
  node_id: string;
  node_name: string;
  parent_node_id: string | null;
  layer: number;
  layer_name: string;
  mapping_scope: string | null;
  object_id: string | null;
  mapped_count: number;
  valid_count: number;
  up_count: number | null;
  up_ratio_pct: number | null;
  pct_1d_median: number | null;
  pct_5d_median: number | null;
  pct_20d_median: number | null;
  weighted_pct_1d: number | null;
  weighted_pct_5d: number | null;
  weighted_pct_20d: number | null;
  amount_yuan_total: number | null;
  amount_share_pct: number | null;
  main_net_1d_yuan: number | null;
  main_net_5d_yuan: number | null;
  weighted_net_inflow_1d: number | null;
  weighted_net_inflow_5d: number | null;
  top_leaders: ChainHeatmapStockLeader[];
  quality_status: 'passed' | 'partial' | 'missing' | 'reference_only' | string;
  missing_items: string[];
}

export interface ChainHeatmapLayer {
  layer: number;
  layer_name: string;
  node_count: number;
  nodes: ChainHeatmapNode[];
}

export interface DomainChainMarketHeatmap {
  domain_id: string;
  chain_name: string;
  config_hash: string;
  trade_date: string | null;
  as_of: string | null;
  generated_at: string;
  layers: ChainHeatmapLayer[];
  nodes: ChainHeatmapNode[];
  summary: {
    total_nodes: number;
    total_unique_tickers: number;
    valid_ticker_count: number;
    total_amount_yuan: number | null;
    main_net_1d_yuan: number | null;
    main_net_5d_yuan: number | null;
    quality_status: string;
  };
  llm_calls: number;
}

export interface ObjectCatalogBinding {
  binding_id: string;
  domain_id: string;
  node_id: string;
  config_hash: string;
  reason: string;
}

export interface ObjectCatalogItem {
  object_id: string;
  kind: string;
  name: string;
  definition: string;
  aliases: string[];
  bindings: ObjectCatalogBinding[];
  domain_ids: string[];
  binding_count: number;
  in_degree: number;
  out_degree: number;
  relation_degree: number;
  card_summary: string;
  recent_news_7d_count: number;
  has_recent_news: boolean;
  updated_at: string;
}

export interface ObjectCatalogData {
  network_id: string | null;
  network_revision: number | null;
  total: number;
  limit: number;
  offset: number;
  kind_counts: Record<string, number>;
  domain_counts: Record<string, number>;
  items: ObjectCatalogItem[];
  llm_calls: number;
}

export interface ObjectPanoramaNeighbor {
  edge_id: string;
  object_id: string;
  name: string;
  kind: string;
  relation_kind: string;
  role_type?: EdgeRoleType | null;
  polarity?: EdgePolarity | null;
  lag?: EdgeLagType | null;
  mechanism: string;
  condition: string;
}

export interface ObjectPanoramaStockQuote {
  code6: string;
  symbol: string;
  stock_name: string;
  trade_date: string | null;
  latest_close: number | null;
  pct_1d: number | null;
  amount_yuan: number | null;
  stock_fact_v3: {
    score_version?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
  } | null;
}

export interface ObjectPanoramaNewsItem {
  news_id: string;
  label: string;
  title: string;
  summary: string;
  published_at: string | null;
  event_date: string | null;
  source: string | null;
  url: string | null;
}

export interface ObjectPanoramaData {
  object: {
    object_id: string;
    kind: string;
    name: string;
    definition: string;
    aliases: string[];
    identity: Record<string, unknown>;
    evidence: unknown[];
    created_at?: string;
    updated_at?: string;
  };
  profile: {
    version: number;
    profile_hash: string;
    created_at: string;
    claims: Array<Record<string, unknown>>;
    sources: Array<Record<string, unknown>>;
  } | null;
  card: {
    card_key: string;
    profile_version: number;
    contract_version: string;
    claimed_at: string;
    summary: string;
    parsed: Record<string, unknown> | null;
    raw_answer: string;
  } | null;
  bindings: Array<{
    binding_id: string;
    domain_id: string;
    node_id: string;
    config_hash: string;
    research_profile: Record<string, unknown>;
    reason: string;
    created_at: string;
  }>;
  relations: {
    network_id: string | null;
    network_revision: number | null;
    upstream: ObjectPanoramaNeighbor[];
    downstream: ObjectPanoramaNeighbor[];
    in_degree: number;
    out_degree: number;
  };
  associated_stocks: ObjectPanoramaStockQuote[];
  recent_news: ObjectPanoramaNewsItem[];
  adr_05_notice: string;
  llm_calls: number;
}

export interface DomainConfigRawLayer {
  layer: number;
  name: string;
  nodes: Array<Record<string, unknown>>;
}

export interface DomainConfigRawData {
  domain_id: string;
  domain_name: string;
  config_hash: string;
  domain_yaml: string;
  chain_json: string;
  layers: DomainConfigRawLayer[];
  node_count: number;
  llm_calls: number;
}

export interface DomainConfigDiffData {
  domain_id: string;
  is_new_domain: boolean;
  current_config_hash: string | null;
  draft_config_hash: string;
  yaml_changed: boolean;
  config_changed: boolean;
  summary: {
    draft_node_count: number;
    current_node_count: number;
    nodes_added_count: number;
    nodes_removed_count: number;
    nodes_modified_count: number;
    stocks_added_count: number;
    stocks_removed_count: number;
    weight_changes_count?: number;
    reusable_bindings_count: number;
    incremental_objects_needed_count: number;
    structural_group_count: number;
  };
  nodes_added: Array<{ node_id: string; name: string; layer: number; parent?: string | null; stock_count: number }>;
  nodes_removed: Array<{ node_id: string; name: string; layer: number; stock_count: number }>;
  nodes_modified: Array<{ node_id: string; name: string; changed_fields: string[]; identity_changed: boolean }>;
  stocks_added: Array<{ node_id: string; code6: string }>;
  stocks_removed: Array<{ node_id: string; code6: string }>;
  weight_changes?: Array<{
    node_id: string;
    code6: string;
    before_tier: StockExposureTier | null;
    before_weight: number | null;
    after_tier: StockExposureTier | null;
    after_weight: number | null;
  }>;
  llm_calls: number;
}

export interface EastmoneySeedStockItem {
  code6: string;
  symbol: string;
  stock_name: string;
  latest_close: number | null;
  pct_1d: number | null;
  trade_date: string | null;
  matched_boards: string[];
}

export interface EastmoneySeedStocksData {
  system: string;
  board_codes: string[];
  trade_date: string | null;
  boards: Array<{
    board_code: string;
    name: string | null;
    classification: string | null;
    trade_day: string;
    observed_member_count: number;
    expected_member_count: null;
    member_ranking_ready: false;
  }>;
  stock_count: number;
  stocks: EastmoneySeedStockItem[];
  expected_member_count: null;
  member_ranking_ready: false;
  adr_02_notice: string;
  llm_calls: number;
}

export function refreshDomainSnapshots(
  domainId: string,
  options: { tradeDate?: string; lookbackDays?: number } = {},
): Promise<ApiResponse<DomainSnapshotRefreshResult>> {
  return postJson<ApiResponse<DomainSnapshotRefreshResult>>(
    `/api/v2/domains/${encodeURIComponent(domainId)}/snapshots/refresh`,
    {
      trade_date: options.tradeDate ?? null,
      lookback_days: options.lookbackDays ?? 1,
    },
  );
}

export function refreshAllDomainSnapshots(
  options: { tradeDate?: string; lookbackDays?: number } = {},
): Promise<ApiResponse<AllDomainSnapshotRefreshResult>> {
  return postJson<ApiResponse<AllDomainSnapshotRefreshResult>>(
    '/api/v2/domains/snapshots/refresh-all',
    {
      trade_date: options.tradeDate ?? null,
      lookback_days: options.lookbackDays ?? 1,
    },
  );
}

export function fetchDomainChainHeatmap(
  domainId: string,
  tradeDate?: string,
): Promise<ApiResponse<DomainChainMarketHeatmap>> {
  const query = tradeDate ? `?trade_date=${encodeURIComponent(tradeDate)}` : '';
  return getJson<ApiResponse<DomainChainMarketHeatmap>>(
    `/api/v2/domains/${encodeURIComponent(domainId)}/chain-market-heatmap${query}`,
  );
}

export function fetchObjectGraphCatalog(params: {
  kind?: string;
  domainId?: string;
  q?: string;
  hasRecentNews?: boolean;
  limit?: number;
  offset?: number;
} = {}): Promise<ObjectCatalogData> {
  const query = new URLSearchParams();
  if (params.kind) query.set('kind', params.kind);
  if (params.domainId) query.set('domain_id', params.domainId);
  if (params.q) query.set('q', params.q);
  if (params.hasRecentNews !== undefined) query.set('has_recent_news', String(params.hasRecentNews));
  if (params.limit !== undefined) query.set('limit', String(params.limit));
  if (params.offset !== undefined) query.set('offset', String(params.offset));
  const qs = query.toString();
  return getJson<ObjectCatalogData>(`/api/v2/object-graph/catalog${qs ? `?${qs}` : ''}`);
}

export function fetchObjectPanorama(
  objectId: string,
  newsLimit = 20,
): Promise<ObjectPanoramaData> {
  return getJson<ObjectPanoramaData>(
    `/api/v2/object-graph/objects/${encodeURIComponent(objectId)}/panorama?news_limit=${newsLimit}`,
  );
}

export function fetchDomainConfigRaw(domainId: string): Promise<ApiResponse<DomainConfigRawData>> {
  return getJson<ApiResponse<DomainConfigRawData>>(
    `/api/v2/domains/${encodeURIComponent(domainId)}/config/raw`,
  );
}

export function diffDomainConfig(payload: {
  domainId: string;
  domainYaml: string;
  chainJson: string;
}): Promise<ApiResponse<DomainConfigDiffData>> {
  return postJson<ApiResponse<DomainConfigDiffData>>('/api/v2/domains/config/diff', {
    domain_id: payload.domainId,
    domain_yaml: payload.domainYaml,
    chain_json: payload.chainJson,
  });
}

export function fetchEastmoneySeedStocks(
  boardCodes: string[],
  tradeDate?: string,
): Promise<ApiResponse<EastmoneySeedStocksData>> {
  const query = new URLSearchParams({ board_codes: boardCodes.join(',') });
  if (tradeDate) query.set('trade_date', tradeDate);
  return getJson<ApiResponse<EastmoneySeedStocksData>>(
    `/api/v2/domains/eastmoney-seed-stocks?${query.toString()}`,
  );
}

export interface EdgeRoleClassifyResult {
  mode: 'heuristic' | 'llm';
  dry_run: boolean;
  only_unclassified: boolean;
  network_id: string | null;
  revision: number | null;
  published: boolean;
  total_edges: number;
  target_edges: number;
  classified_count: number;
  changed_count: number;
  role_distribution: Record<string, number>;
  sample_classifications: Array<{
    edge_id: string;
    role_type: EdgeRoleType;
    polarity: EdgePolarity;
    lag: EdgeLagType;
  }>;
  errors: string[];
  llm_calls: number;
  generated_at: string;
}

export interface DiffusionMatrixNode {
  object_id: string;
  name: string;
  kind: string;
  terminal: boolean;
  domain_ids: string[];
}

export interface DiffusionMatrixEdge {
  edge_id: string;
  source: string;
  target: string;
  kind: string;
  role_type: EdgeRoleType | null;
  polarity: EdgePolarity | null;
  lag: EdgeLagType | null;
  mechanism: string;
  condition: string;
}

export interface DiffusionMatrixCompanyExposure {
  domain_id: string;
  node_id: string;
  node_name: string;
  object_id: string | null;
  code6: string;
  stock_name: string;
  exposure_weight: number;
  exposure_tier: StockExposureTier | string;
}

export interface DiffusionMatrixData {
  network_id: string | null;
  network_revision: number | null;
  domain_id: string | null;
  min_exposure_weight: number | null;
  nodes: DiffusionMatrixNode[];
  edges: DiffusionMatrixEdge[];
  company_exposures: DiffusionMatrixCompanyExposure[];
  summary: {
    node_count: number;
    edge_count: number;
    classified_edge_count: number;
    unclassified_edge_count: number;
    company_exposure_count: number;
    unique_stock_count: number;
  };
  llm_calls: number;
  generated_at: string;
}

export function classifyObjectGraphEdgeRoles(payload: {
  mode?: 'heuristic' | 'llm';
  confirmPaidLlm?: boolean;
  dryRun?: boolean;
  onlyUnclassified?: boolean;
  batchSize?: number;
} = {}): Promise<EdgeRoleClassifyResult> {
  return postJson<EdgeRoleClassifyResult>('/api/v2/object-graph/edges/classify-roles', {
    mode: payload.mode ?? 'heuristic',
    confirm_paid_llm: Boolean(payload.confirmPaidLlm),
    dry_run: payload.dryRun ?? true,
    only_unclassified: payload.onlyUnclassified ?? true,
    batch_size: payload.batchSize ?? 20,
  });
}

export function fetchObjectGraphDiffusionMatrix(params: {
  domainId?: string;
  minExposureWeight?: number;
} = {}): Promise<DiffusionMatrixData> {
  const query = new URLSearchParams();
  if (params.domainId) query.set('domain_id', params.domainId);
  if (params.minExposureWeight !== undefined) query.set('min_exposure_weight', String(params.minExposureWeight));
  const qs = query.toString();
  return getJson<DiffusionMatrixData>(`/api/v2/object-graph/diffusion-matrix${qs ? `?${qs}` : ''}`);
}
