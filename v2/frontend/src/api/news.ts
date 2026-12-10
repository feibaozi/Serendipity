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
  action:'reuse'|'new';object_id:string|null;confirm:boolean}) {
  return postJson<{created:boolean;run_id?:string;continuation_error?:string}>('/api/v2/object-graph/identity-decisions',body);
}

export interface StandardNodeImpacts {
  as_of: string;
  status: 'bound' | 'unbound' | 'stale' | 'structural_null';
  object_id?: string;
  object_name?: string;
  object_view?: NavigationObjectView;
}

export interface NavigationObjectView {
  object_id: string;
  object_name?: string;
  as_of: string;
  navigation_contract: string;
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

export function askNavigationResearch(newsId: string, objectId: string, question: string, parentId: string | null, route: ResearchRoute | null) {
  return postJson<NavigationResearch>('/api/v2/text-research/ask', {news_id:newsId,object_id:objectId,question,parent_id:parentId,route,as_of:new Date().toISOString()});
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
  nav_status: 'pending' | 'navigated' | 'blocked';
  hit_object_count: number;
}

export interface NewsInboxData {
  items: NewsInboxItem[];
  total: number;
  limit: number;
  offset: number;
  sources: string[];
  available_dates: string[];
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

export interface LlmSlotHealthData {
  generated_at: string;
  window_days: number;
  slots: LlmSlotHealthItem[];
  security_note: string;
}

export function fetchNewsInbox(params: {
  available_date?: string;
  source_id?: string;
  keyword?: string;
  status?: 'all' | 'pending' | 'navigated' | 'blocked';
  limit?: number;
  offset?: number;
} = {}): Promise<ApiResponse<NewsInboxData>> {
  const query = new URLSearchParams();
  if (params.available_date) query.set('available_date', params.available_date);
  if (params.source_id) query.set('source_id', params.source_id);
  if (params.keyword) query.set('keyword', params.keyword);
  if (params.status) query.set('status', params.status);
  query.set('limit', String(params.limit ?? 30));
  query.set('offset', String(params.offset ?? 0));
  return getJson<ApiResponse<NewsInboxData>>(`/api/v2/news-policy/inbox?${query.toString()}`);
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
