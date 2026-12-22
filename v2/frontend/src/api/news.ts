import { getJson, postJson, textCutoff } from './http';
import type { ApiResponse } from './http';
import type { ScoreEvidenceDetail, StockEvidenceData } from './stocks';
import type { PersonalDelivery } from './admin';

export function readIdentityReview(domainId:string) {
  return getJson<{domain_id:string;config_hash:string;items:Array<{node_id:string;name:string;definition:string;
    reason:string;can_decide:boolean;expected_binding_id:string|null;
    candidates:Array<{object_id:string;name:string;definition:string}>}>}>(
      `/api/v2/object-graph/identity-review?${new URLSearchParams({domain_id:domainId})}`);
}

export function decideObjectIdentity(body:{domain_id:string;node_id:string;config_hash:string;expected_binding_id:string|null;
  action:'reuse'|'new'|'structural_group';object_id:string|null;confirm:boolean}) {
  return postJson<{created:boolean;run_id?:string;continuation_error?:string}>('/api/v2/object-graph/identity-decisions',body);
}

export interface StandardNodeImpacts {
  as_of: string;
  status: 'bound' | 'unbound' | 'stale' | 'structural_null';
  object_id?: string;
  object_name?: string;
  object_view?: NavigationObjectView;
}

export interface ProjectionEdgeRole {
  edge_id: string | null;
  source: string;
  target: string;
  source_name: string;
  target_name: string;
  kind: string | null;
  role_type: 'demand_pull' | 'cost_input' | 'substitute' | 'bottleneck' | 'company_exposure' | 'other' | null;
  polarity: -1 | 0 | 1 | null;
  lag: 'intraday_theme' | 'short_1_5d' | 'fundamental_quarter' | null;
}

export interface NavigationObjectView {
  object_id: string;
  object_name?: string;
  as_of: string;
  navigation_contract: string;
  edge_roles?: ProjectionEdgeRole[];
  items: Array<{
    object_id: string; job_id: string; news_id: string; title: string;
    disposition: 'related' | 'unknown'; published_at: string; decided_at: number;
    available_date?: string | null;
    intraday_usable?: boolean;
    time_scope?: 'intraday_exact' | 'eod_research_only';
    time_scope_notice?: string | null;
    age_days: number; profile_version: number;
    source: {kind: string; text: string};
    object_names: Record<string, string>;
    groups: Array<{direction: 'positive' | 'negative' | 'neutral' | 'uncertain'; path: string; condition: string; objects: string[]}>;
    edge_roles?: ProjectionEdgeRole[];
  }>;
}

export interface NavigationResearch {
  research_id: string; news_id: string; object_id: string; status: string;
  question: string; answer: string; parent_id: string | null; profile_version: number; decided_at: number | null;
  route: ResearchRoute | null; model: string | null;
}

export type ResearchRoute = 'qwen' | 'deepseek';

export interface ResearchRoutes {
  default_route: ResearchRoute;
  screening: string;
  routes: Array<{id: ResearchRoute; model: string; configured: boolean}>;
}

export const researchRouteNames: Record<ResearchRoute,string> = {qwen:'Qwen3.7-Flash',deepseek:'DeepSeek Flash'};

export function readResearchRoutes() {
  return getJson<ResearchRoutes>('/api/v2/text-research/routes');
}

export type WorkflowRouteChanges = {research?: ResearchRoute; screening?: 'deepseek' | 'jev'};

export interface WorkflowRoutes {
  configured_scope: string;
  execution_source: string;
  recommended_hints?: Record<string, { model: string; mode: string; reason: string }>;
  tasks: Record<string,{current: string; editable: boolean; config_source: string;
    execution_scope: string; options: Array<{
    id:string; model:string; mode:string; configured:boolean; route_order?:string[];
    contract:string; provider_policy:string; mode_scope:string;
    validation:'adopted'|'configured'; validation_ref:string;
  }> }>;
}

export function readWorkflowRoutes() {
  return getJson<WorkflowRoutes>('/api/v2/text-research/workflow-routes');
}

export async function saveWorkflowRoutes(changes: WorkflowRouteChanges): Promise<WorkflowRoutes> {
  const response = await fetch('/api/v2/text-research/workflow-routes', {
    method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(changes),
  });
  if (!response.ok) {
    const detail = await response.json().catch(()=>null);
    throw new Error(response.status===403?'仅限本机保存设置。':
      response.status===409?'所选路线未配置。':`保存失败（${response.status}）：${detail?.detail||''}`);
  }
  return response.json();
}

export function readObjectResearch(objectId: string, asOf: string) {
  return getJson<{object: {object_id: string; name: string; definition: string}; object_view: NavigationObjectView}>(
    `/api/v2/object-graph/objects/${encodeURIComponent(objectId)}/research?${new URLSearchParams({as_of: asOf})}`);
}

export function readNavigationResearch(newsId: string, objectId: string) {
  return getJson<{items: NavigationResearch[]}>(`/api/v2/text-research/answers?${new URLSearchParams({news_id:newsId,object_id:objectId,as_of:new Date().toISOString()})}`);
}

export function askNavigationResearch(
  newsId: string,
  objectId: string,
  question: string,
  parentId: string | null,
  route: ResearchRoute | null,
  confirmPaidLlm = false,
) {
  return postJson<NavigationResearch>('/api/v2/text-research/ask', {
    news_id: newsId,
    object_id: objectId,
    question,
    parent_id: parentId,
    route,
    as_of: new Date().toISOString(),
    confirm_paid_llm: confirmPaidLlm,
  });
}

export interface StandardTargetImpacts {
  status: 'ready' | 'partial';
  as_of: string;
  objects: NavigationObjectView[];
  object_count: number;
  has_eod_only_items?: boolean;
  time_scope_notice?: string | null;
  unresolved: Array<{ domain_id?: string; node_id?: string; symbol?: string; status: string; error?: string }>;
}

export interface SharedImpact {
  impact_id: string; news_id: string; driver_object_id: string;
  driver_name: string; driver_key: string;
  published_at: string; decided_at: string;
  outcome: string; direction: string; mechanism: string;
  conditions: string[]; horizon: string; limitations: string[];
  citations: Record<string, string>;
  edge_roles?: ProjectionEdgeRole[];
}

export interface SharedImpacts {
  as_of: string;
  market: string;
  impacts: SharedImpact[];
}

export function fetchStandardTargetImpacts(targetType: string, targetId: string, asOf: string, domainId?: string) {
  const params = new URLSearchParams({ target_type: targetType, target_id: targetId, as_of: textCutoff(asOf) });
  if (domainId) params.set('domain_id', domainId);
  return getJson<StandardTargetImpacts>(`/api/v2/object-graph/target-impacts?${params}`);
}

export function fetchSharedImpacts(asOf: string) {
  return getJson<SharedImpacts>(`/api/v2/object-graph/shared-impacts?${new URLSearchParams({ as_of: textCutoff(asOf) })}`);
}

export function fetchStandardNodeImpacts(domainId: string, nodeId: string, asOf: string) {
  const cutoff = textCutoff(asOf);
  const params = new URLSearchParams({ domain_id: domainId, node_id: nodeId, as_of: cutoff });
  return getJson<Omit<StandardNodeImpacts, 'as_of'>>(`/api/v2/object-graph/node-impacts?${params}`)
    .then(data => ({...data, as_of: cutoff}));
}

export interface StandardProcessingRecord {
  run_key: string; news_id: string; title: string; source_id: string; published_at: string;
  screening_status: string; updated_at: number; target_count: number; navigation_succeeded: number;
  consumption_status: string; related_count: number; unknown_count: number; excluded_count: number;
}

export interface StandardProcessingRecords {
  records: StandardProcessingRecord[]; sources: string[]; total: number; writes_performed: false;
}

export interface StandardProcessingDetail {
  source_version: string | null; collection_enabled: boolean; source_changed: boolean;
  run_key: string; news_id: string; screening_status: string;
  news: { title: string; source_id: string; published_at: string; content: string; summary: string } | null;
  objects: Array<{ object_id: string; object_name: string; status: string; job_id: string | null;
    groups: NavigationObjectView['items'][number]['groups'] }>;
  writes_performed: false;
}

export function fetchStandardProcessingRecords(publishedDate: string, sourceId: string, offset = 0) {
  const params = new URLSearchParams({ limit: '20', offset: String(offset) });
  if (publishedDate) params.set('published_date', publishedDate);
  if (sourceId) params.set('source_id', sourceId);
  return getJson<ApiResponse<StandardProcessingRecords>>(`/api/v2/news-policy/processing-records?${params}`);
}

export function fetchStandardProcessingDetail(runKey: string) {
  return getJson<ApiResponse<StandardProcessingDetail>>(`/api/v2/news-policy/processing-records/${encodeURIComponent(runKey)}`);
}

export function collectOriginal(runKey: string, expectedVersion: string) {
  return postJson<ApiResponse<PersonalDelivery>>(`/api/v2/news-policy/processing-records/${encodeURIComponent(runKey)}/collect`, {expected_version:expectedVersion});
}

export function retryPersonalDelivery(identity: string, version: string) {
  return postJson<ApiResponse<PersonalDelivery>>('/api/v2/news-policy/personal-library/retry', {identity, version});
}

export type NewsBucket = 'all' | 'direct' | 'graph' | 'macro' | 'rest';
export type NewsInboxStatus = 'all' | 'pending' | 'navigated' | 'failed' | 'blocked';

export interface DirectLinkedStock {
  stock_code: string;
  stock_name: string;
  rel_tier: string;
  source: 'watchlist' | 'domain' | 'both';
  domain_ids: string[];
}

export interface PredictedObjectCapsule {
  object_id: string;
  name: string;
  kind: string;
  score: number;
  match_type: string;
  domain_ids: string[];
}

export interface NewsInboxItem {
  news_id: string;
  title: string;
  summary: string;
  source_id: string;
  source: string;
  published_at: string | null;
  available_date: string | null;
  fetched_at: string;
  intraday_usable: boolean;
  time_scope: 'intraday_exact' | 'eod_research_only';
  time_scope_notice: string | null;
  nav_status: 'pending' | 'navigated' | 'failed' | 'blocked';
  hit_object_count: number;
  bucket?: 'direct' | 'graph' | 'macro' | 'rest';
  repost_count?: number;
  direct_linked_stocks?: DirectLinkedStock[];
  predicted_objects?: PredictedObjectCapsule[];
  macro_tags?: string[];
  failure_summary?: string | null;
}

export interface NewsInboxData {
  items: NewsInboxItem[];
  total: number;
  limit: number;
  offset: number;
  sources: string[];
  available_dates: string[];
  bucket_counts?: Record<NewsBucket, number>;
  degraded_security_links?: boolean;
  time_scope_notice: string;
}

export interface ManualNavigateResult {
  mode: 'eod_research';
  intraday_usable: false;
  time_scope_notice: string;
  requested_count: number;
  executed_ids: string[];
  reused_ids: string[];
  skipped: Array<{ news_id: string; reason: string }>;
  llm_calls: number;
  executed_at: string;
}

export interface RetryFailedNewsResult {
  news_id: string;
  mode: 'eod_research';
  intraday_usable: false;
  time_scope_notice: string;
  reused: boolean;
  retried: boolean;
  reused_stages: string[];
  retried_stages: string[];
  llm_calls: number;
  executed_at: string;
}

export interface QdcNewsImportResult {
  status: 'succeeded' | 'empty';
  target_date: string;
  sources: string[];
  limit: number;
  apply_noise_filter: boolean;
  received: number;
  inserted: number;
  reused: number;
  metadata_updated: number;
  replaced: number;
  total_scanned: number;
  skipped_reposts: number;
  filtered_noise: number;
  noise_breakdown: Record<string, number>;
  cleaned_count: number;
  selected_count: number;
  bucket_counts: Record<'direct' | 'graph' | 'macro' | 'rest', number>;
  degraded_security_links: boolean;
  llm_calls: 0;
}

export interface NewsDetailNavigationGroup {
  direction: 'positive' | 'negative' | 'neutral' | 'uncertain';
  path: string;
  condition: string;
  objects: Array<{ object_id: string; object_name: string }>;
  edge_roles: ProjectionEdgeRole[];
}

export interface NewsDetailSharedImpact {
  impact_id: string;
  driver_object_id: string;
  driver_key: string;
  driver_name: string;
  markets: string[];
  direction: string | null;
  channel: string;
  summary: string;
  limitations: string[];
}

export interface NewsDetailResearchAnswer {
  research_id: string;
  object_id: string;
  object_name: string;
  question: string;
  parent_id: string | null;
  route: ResearchRoute | null;
  model: string | null;
  answer: string;
  decided_at: number | null;
}

export interface NewsInboxDetailData {
  news: {
    news_id: string;
    title: string;
    summary: string;
    content: string;
    url: string | null;
    source_id: string;
    source: string;
    published_at: string | null;
    available_date: string | null;
    fetched_at: string;
    intraday_usable: boolean;
    time_scope: 'intraday_exact' | 'eod_research_only';
    time_scope_notice: string | null;
    is_repost: boolean;
    origin_news_id: string | null;
    repost_count: number;
  };
  triage: {
    bucket: 'direct' | 'graph' | 'macro' | 'rest';
    direct_linked_stocks: DirectLinkedStock[];
    predicted_objects: PredictedObjectCapsule[];
    macro_tags: string[];
    degraded_security_links: boolean;
  };
  checkpoint: {
    source_low_succeeded: boolean;
    source_low_failed: boolean;
    screening_complete: boolean;
    screening_pending: boolean;
    navigation_succeeded: boolean;
    navigation_failed: boolean;
    has_failure: boolean;
    is_complete: boolean;
    failure_summary: string | null;
    nav_status: 'pending' | 'navigated' | 'failed' | 'blocked';
  };
  navigation: {
    job_ids: string[];
    groups: NewsDetailNavigationGroup[];
    unknown: Array<{ object_id: string; object_name: string }>;
    excluded_count: number;
  };
  shared_impacts: NewsDetailSharedImpact[];
  research_answers: NewsDetailResearchAnswer[];
  llm_calls: 0;
  writes_performed: false;
}

export interface UnmappedEntityClueSample {
  news_id: string;
  category: string;
  claim: string;
}

export interface UnmappedEntityWizardSeed {
  name: string;
  kind: string;
  aliases: string[];
  context_label: string;
  evidence_news_ids: string[];
  sample_claims: string[];
  target_route: string;
}

export interface UnmappedEntityClue {
  clue_id: string;
  canonical_name: string;
  context_label: string;
  suggested_kind: string;
  candidate_aliases: string[];
  distinct_news_count: number;
  non_market_event_count: number;
  market_event_count: number;
  weighted_score: number;
  top_categories: string[];
  sample_claims: UnmappedEntityClueSample[];
  wizard_seed: UnmappedEntityWizardSeed;
}

export interface UnmappedEntityCluesData {
  items: UnmappedEntityClue[];
  total: number;
  scanned_profiles: number;
  min_news_count: number;
  exclude_market_only: boolean;
  llm_calls: 0;
  writes_performed: false;
}

export interface LlmSlotHealthItem {
  provider: string;
  slot_index: number;
  label: string;
  env_key_name: string;
  configured: boolean;
  health_status:
    | 'healthy'
    | 'quota_exhausted_402'
    | 'auth_forbidden_403'
    | 'rate_limited_429'
    | 'error'
    | 'unverified';
  last_checked_at: string | null;
  recent_calls_7d: number;
  recent_errors_7d: number;
}

export interface LlmTaskRoutingSummaryItem {
  task_id: string;
  label: string;
  module: string;
  primary_provider: string;
  primary_slot_label: string;
  fallback_enabled: boolean;
  confirm_paid_llm_required: boolean;
  slot_configured: boolean;
  slot_health_status: LlmSlotHealthItem['health_status'];
  notes: string;
}

export interface LlmSlotHealthData {
  generated_at: string;
  window_days: number;
  slots: LlmSlotHealthItem[];
  task_routing_summary?: LlmTaskRoutingSummaryItem[];
  security_note: string;
}

export function fetchNewsInbox(params: {
  available_date?: string;
  source_id?: string;
  keyword?: string;
  status?: NewsInboxStatus;
  bucket?: NewsBucket;
  limit?: number;
  offset?: number;
} = {}): Promise<ApiResponse<NewsInboxData>> {
  const query = new URLSearchParams();
  if (params.available_date) query.set('available_date', params.available_date);
  if (params.source_id) query.set('source_id', params.source_id);
  if (params.keyword) query.set('keyword', params.keyword);
  if (params.status) query.set('status', params.status);
  if (params.bucket) query.set('bucket', params.bucket);
  query.set('limit', String(params.limit ?? 30));
  query.set('offset', String(params.offset ?? 0));
  return getJson<ApiResponse<NewsInboxData>>(`/api/v2/news-policy/inbox?${query.toString()}`);
}

export function triggerQdcNewsImport(payload: {
  target_date?: string | null;
  sources?: string[] | null;
  limit?: number;
  apply_noise_filter?: boolean;
} = {}): Promise<ApiResponse<QdcNewsImportResult>> {
  return postJson<ApiResponse<QdcNewsImportResult>>('/api/v2/news-policy/qdc-import', {
    target_date: payload.target_date || null,
    sources: payload.sources || null,
    limit: payload.limit ?? 300,
    apply_noise_filter: payload.apply_noise_filter ?? true,
  });
}

export function fetchNewsInboxDetail(newsId: string): Promise<ApiResponse<NewsInboxDetailData>> {
  return getJson<ApiResponse<NewsInboxDetailData>>(`/api/v2/news-policy/inbox/${encodeURIComponent(newsId)}/detail`);
}

export function retryFailedNews(payload: {
  news_id: string;
  mode?: 'eod_research';
  confirm_paid_llm: boolean;
}): Promise<ApiResponse<RetryFailedNewsResult>> {
  return postJson<ApiResponse<RetryFailedNewsResult>>('/api/v2/news-policy/retry-failed', {
    news_id: payload.news_id,
    mode: payload.mode ?? 'eod_research',
    confirm_paid_llm: payload.confirm_paid_llm,
  });
}

export function fetchUnmappedEntityClues(params: {
  min_news_count?: number;
  exclude_market_only?: boolean;
  limit?: number;
} = {}): Promise<ApiResponse<UnmappedEntityCluesData>> {
  const query = new URLSearchParams();
  if (params.min_news_count !== undefined) query.set('min_news_count', String(params.min_news_count));
  if (params.exclude_market_only !== undefined) query.set('exclude_market_only', String(params.exclude_market_only));
  if (params.limit !== undefined) query.set('limit', String(params.limit));
  return getJson<ApiResponse<UnmappedEntityCluesData>>(`/api/v2/news-policy/unmapped-entity-clues?${query.toString()}`);
}

export function triggerManualNavigate(payload: {
  news_ids: string[];
  mode?: 'eod_research';
  confirm_paid_llm: boolean;
}): Promise<ApiResponse<ManualNavigateResult>> {
  return postJson<ApiResponse<ManualNavigateResult>>('/api/v2/news-policy/manual-navigate', {
    news_ids: payload.news_ids,
    mode: payload.mode ?? 'eod_research',
    confirm_paid_llm: payload.confirm_paid_llm,
  });
}

export function fetchLlmSlotHealth(): Promise<LlmSlotHealthData> {
  return getJson<LlmSlotHealthData>('/api/v2/text-research/slot-health');
}

export interface NewsPolicyArticle {
  published_at: string | null;
  title: string;
  summary: string;
  content?: string;
  url?: string | null;
  source: string;
  stock_code?: string | null;
  stock_name?: string | null;
  related_domain_ids: string[];
  related_themes: string[];
  matched_terms: string[];
  relevance_score: number;
}

export interface NewsPolicyFeed {
  feed_at: string;
  domain_id?: string | null;
  symbol?: string | null;
  articles: NewsPolicyArticle[];
  article_count: number;
  raw_article_count?: number;
  relevant_article_count?: number;
  source_summary: Array<Record<string, unknown>>;
  quality_flags: string[];
  qdc_five_domains?: Record<string, Record<string, unknown>>;
  qdc_watermarks?: Record<string, Record<string, unknown>>;
}

export interface CatalystEvent {
  event_id: string;
  news_id: string;
  event_date: string;
  event_time?: string | null;
  as_of: string;
  published_at?: string | null;
  event_type: string;
  direction: string;
  impact_scope: string;
  impact_score: number;
  freshness_score: number;
  confidence: number;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  stock_code?: string | null;
  stock_name?: string | null;
  title: string;
  summary: string;
  source?: string | null;
  source_id: string;
  url?: string | null;
  matched_terms: string[];
  evidence_refs: Array<Record<string, unknown>>;
  features: Record<string, unknown>;
  quality_status: string;
}

export interface CatalystEventData {
  events: CatalystEvent[];
  count: number;
  quality: Record<string, unknown>;
}

export function fetchNewsPolicyFeed(domainId?: string, symbol?: string, limit = 12): Promise<ApiResponse<NewsPolicyFeed>> {
  const params = new URLSearchParams();
  if (domainId) params.set('domain_id', domainId);
  if (symbol) params.set('symbol', symbol);
  params.set('limit', String(limit));
  return getJson<ApiResponse<NewsPolicyFeed>>(`/api/v2/news-policy/feed?${params.toString()}`);
}

export function persistNewsPolicyEvidence(domainId?: string, symbol?: string, limit = 12): Promise<ApiResponse<{ feed: NewsPolicyFeed; evidence: StockEvidenceData }>> {
  const params = new URLSearchParams();
  if (domainId) params.set('domain_id', domainId);
  if (symbol) params.set('symbol', symbol);
  params.set('limit', String(limit));
  return postJson<ApiResponse<{ feed: NewsPolicyFeed; evidence: StockEvidenceData }>>(`/api/v2/news-policy/evidence?${params.toString()}`);
}

export function fetchLatestNewsPolicyEvidence(domainId?: string, symbol?: string): Promise<ApiResponse<ScoreEvidenceDetail>> {
  const params = new URLSearchParams();
  if (domainId) params.set('domain_id', domainId);
  if (symbol) params.set('symbol', symbol);
  const query = params.toString();
  return getJson<ApiResponse<ScoreEvidenceDetail>>(`/api/v2/news-policy/evidence${query ? `?${query}` : ''}`);
}

export function fetchCatalystEvents(domainId?: string, limit = 12): Promise<ApiResponse<CatalystEventData>> {
  const params = new URLSearchParams();
  if (domainId) params.set('domain_id', domainId);
  params.set('limit', String(limit));
  return getJson<ApiResponse<CatalystEventData>>(`/api/v2/news-policy/catalysts?${params.toString()}`);
}
