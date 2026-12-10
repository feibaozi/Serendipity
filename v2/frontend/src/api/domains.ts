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
  object_identity?: { status: 'not_initialized' | 'ready' | 'pending'; expected_nodes: number; bound_nodes: number; pending_nodes: number } | null;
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
}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>(
    `/api/v2/domains/${encodeURIComponent(payload.domainId)}/initialization`,
    {
      universe_snapshot_id: payload.universeSnapshotId ?? null,
    theme_limit: payload.themeLimit ?? 100,
      theme_workers: payload.themeWorkers ?? 2,
      chain_node_limit: payload.chainNodeLimit ?? 200,
      analysis_stock_limit: payload.analysisStockLimit ?? 20,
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
): Promise<ApiResponse<ThemePreviewChatResult>> {
  return postJson<ApiResponse<ThemePreviewChatResult>>('/api/v2/llm/theme-preview-chat', {
    domain_id: domainId,
    theme_id: themeId,
    user_message: userMessage,
    conversation_history: conversationHistory.slice(-8),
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
