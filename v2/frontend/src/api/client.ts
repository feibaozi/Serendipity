export type AuditMode = 'fast' | 'full';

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
export interface NavigationKnowledgePreview {
  status: string; change_set_id: string; source_kind: string;
  operations: Array<{path: string; action: string; content?: string}>;
  rollback_available?: boolean;
}
export function readNavigationResearch(newsId: string, objectId: string) {
  return getJson<{items: NavigationResearch[]}>(`/api/v2/text-research/answers?${new URLSearchParams({news_id:newsId,object_id:objectId,as_of:new Date().toISOString()})}`);
}
export function askNavigationResearch(newsId: string, objectId: string, question: string, parentId: string | null, route: ResearchRoute | null) {
  return postJson<NavigationResearch>('/api/v2/text-research/ask', {news_id:newsId,object_id:objectId,question,parent_id:parentId,route,as_of:new Date().toISOString()});
}
export function navigationKnowledge(action: 'preview'|'accept'|'rollback', researchId: string, vaultPath: string, changeSetId?: string) {
  return postJson<NavigationKnowledgePreview>(`/api/v2/text-research/knowledge/${action}`, {
    research_id:researchId,vault_path:vaultPath,...(action==='preview'?{}:{change_set_id:changeSetId,confirm:true}),
  });
}

export interface StandardObjectView {
  object_id: string;
  object_name?: string;
  evaluation: {
    rule_version: 'text_evidence_decay_v1'; unit: 'evidence_units';
    positive: number; negative: number; neutral: number; uncertain: number;
    source_count: number; impact_count: number; event_deduplication: 'exact_source_only';
  };
  relations: Array<{
    relation_id: string; news_id: string; relation_level: string; published_at: string;
    evaluation: {
      rule_version: 'text_evidence_decay_v1'; unit: 'evidence_units';
      basis: 'specific_event' | 'transmission_only'; budget: number; half_life_days: number;
      decay_factor: number; contribution_per_impact: number;
    };
    citations: Record<string, { text: string }>;
    profile_claims: Record<string, { value: string; scope: string; conditions: string[] }>;
    answer: {
      confidence: string; a: { reason: string }; b: { reason: string };
      evaluations: Array<{ outcome: string; direction: string; explanation: string }>;
      limitations: string[];
    };
  }>;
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

export interface BriefStandardImpacts extends StandardTargetImpacts {
  version: string;
  shared: SharedImpacts;
  navigation_contract: string;
  policy: { llm_calls: number; formal_score_adjustment: false; cross_object_aggregation: false;
    propagation_mode: string; source_tables: string[] };
}

function textCutoff(asOf: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return asOf;
  const end = `${asOf}T23:59:59.999+08:00`;
  const now = Date.now();
  return now >= Date.parse(`${asOf}T00:00:00+08:00`) && now < Date.parse(end)
    ? new Date(now).toISOString() : end;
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

export interface HealthResponse {
  ok: boolean;
  service: string;
  version: string;
  timestamp: string;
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
export interface PersonalDelivery {
  id: string; version: string; status: 'delivered' | 'delivery_failed'; collected: boolean;
  error?: string; receipt?: {path:string; sha256:string; duplicate:boolean};
}
export function collectOriginal(runKey: string, expectedVersion: string) {
  return postJson<ApiResponse<PersonalDelivery>>(`/api/v2/news-policy/processing-records/${encodeURIComponent(runKey)}/collect`, {expected_version:expectedVersion});
}
export function retryPersonalDelivery(identity: string, version: string) {
  return postJson<ApiResponse<PersonalDelivery>>('/api/v2/news-policy/personal-library/retry', {identity, version});
}

export interface AuditItem {
  category: string;
  provider: string;
  endpoint: string | null;
  status: string;
  latest_date: string | null;
  row_count: number | null;
  latency_ms: number | null;
  source_score: number;
  recommendation: string;
  error_type: string | null;
  error_message: string | null;
}

export interface DataSourceRecommendation {
  primary: string | null;
  fallback: string[];
  manual_review: string[];
  source_note?: string;
}

export interface SourceCapability {
  source_id: string;
  provider: string;
  endpoint: string | null;
  category: string;
  category_label: string;
  group_id: string;
  data_layer: string;
  required_fields: string[];
  freshness_rule: string;
  history_requirement: string;
  business_uses: string[];
  status: string;
  latest_date: string | null;
  row_count: number | null;
  source_score: number | null;
  recommendation: string;
  error_type: string | null;
  error_message: string | null;
  audited_at: string | null;
}

export interface SourceCapabilityGroup {
  group_id: string;
  label: string;
  description: string;
  status: string;
  source_count: number;
  status_counts: Record<string, number>;
  categories: string[];
}

export interface SourceCapabilityMatrix {
  audit_run_id: string | null;
  audited_at: string | null;
  groups: SourceCapabilityGroup[];
  sources: SourceCapability[];
  policy: Record<string, string>;
}

export interface AuditJob {
  job_id: string;
  mode: AuditMode;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  requested_at: string;
  started_at: string | null;
  finished_at: string | null;
  run_id: string | null;
  output_dir: string | null;
  summary: {
    item_count?: number;
    mode?: string;
    by_status?: Record<string, number>;
    by_category?: Record<string, number>;
  };
  error_message: string | null;
}

export interface AuditJobResponse {
  ok: boolean;
  data: AuditJob | null;
  error: string | null;
}

export interface AuditRunResponse {
  ok: boolean;
  run_id: string | null;
  status: string;
  output_dir: string | null;
  summary: {
    item_count?: number;
    mode?: string;
    by_status?: Record<string, number>;
    by_category?: Record<string, number>;
  };
  mode: string;
}

export interface AuditLatestResponse {
  ok: boolean;
  data: null | {
    run_id: string;
    started_at: string;
    finished_at: string | null;
    status: string;
    summary: {
      item_count?: number;
      mode?: string;
      by_status?: Record<string, number>;
      by_category?: Record<string, number>;
    };
    recommended_config?: Record<string, DataSourceRecommendation>;
    items: AuditItem[];
  };
  meta: Record<string, unknown>;
  error: string | null;
}

export interface ApiResponse<T> {
  ok: boolean;
  data: T | null;
  error: string | null;
}

export interface FullMarketSectorAuditSource {
  source_id: string;
  endpoint: string;
  scope: string;
  status: string;
  row_count?: number;
  capabilities?: Record<string, unknown>;
  samples?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface FullMarketSectorAuditReport {
  status: string;
  read_only: boolean;
  writes_performed: boolean;
  sources: FullMarketSectorAuditSource[];
  [key: string]: unknown;
}

export interface ChoiceSectorAuditResult {
  status: string;
  source_id: string;
  sector_type: string;
  sector_code: string;
  sector_name?: string | null;
  latest_date?: string | null;
  row_count: number;
  usable_row_count: number;
  missing_code_count: number;
  writes_performed: boolean;
  capabilities: {
    date_scoped_membership?: boolean;
    st_membership?: boolean;
    stock_master_match_rate?: number;
    stock_master_match_rate_pct?: number;
    excluded_non_a_share_count?: number;
    unmatched_local_master_count?: number;
    board_daily_quote_supported?: boolean;
    board_daily_quote_reason?: string;
    [key: string]: unknown;
  };
  sample?: Array<Record<string, unknown>>;
  unmatched_stock_codes?: string[];
  excluded_codes?: string[];
  error_type?: string | null;
  error_message?: string | null;
}

export interface ChoiceSectorCatalogRecord {
  board_code: string;
  board_name: string;
  kind: string;
  level?: number | null;
  parent_code?: string | null;
}

export interface ChoiceSourceBoundary {
  case_id: string;
  stock_code: string;
  boundary_start: string;
  boundary_end: string;
  observed_available_start?: string | null;
  observed_available_end?: string | null;
  resolution_state?: string;
  blocking?: boolean;
  reason?: string;
  source_ids?: string[];
}

export interface SystemSectorDailyQuality {
  trade_date: string | null;
  sector_source_id?: string | null;
  expected_sector_count: number;
  raw_sector_count: number;
  canonical_sector_count: number;
  metric_sector_count?: number;
  confirmed_empty_count?: number;
  resolved_sector_count: number;
  missing_sector_count: number;
  coverage_pct: number;
  status: string;
  missing_sectors?: Array<{
    sector_type: string;
    sector_code: string;
    sector_name: string;
  }>;
  missing_sectors_truncated?: boolean;
  policy?: Record<string, unknown>;
  sources?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface FullMarketSectorCoverage {
  status: string;
  read_only: boolean;
  ready_for_full_market_use: boolean;
  as_of_date: string | null;
  daily_trade_date: string | null;
  catalog: {
    status: string;
    sector_count: number;
    by_type: Record<string, Record<string, unknown>>;
  };
  current_membership: {
    selected_date: string | null;
    supported_types: string[];
    by_type: Record<string, Record<string, unknown>>;
  };
  historical_industry: Record<string, unknown> & {
    identity_alignment_status?: string;
    identity_alignment_note?: string;
    covered_sector_count?: number;
    expected_sector_count?: number;
  };
  daily: Record<string, unknown>;
  system_daily?: Record<string, unknown> & {
    expected_sector_count?: number;
    resolved_sector_count?: number;
    canonical_sector_count?: number;
    missing_sector_count?: number;
    coverage_pct?: number;
    status?: string;
    missing_sectors?: Array<{
      sector_type: string;
      sector_code: string;
      sector_name: string;
    }>;
    missing_sectors_truncated?: boolean;
  };
  gaps: {
    summary: {
      current_membership_count: number;
      daily_count: number;
      raw_daily_count?: number;
      historical_industry_count: number;
      total: number;
    };
    current_membership: Array<{
      sector_type: string;
      sector_code: string;
      sector_name: string;
      reason: string;
      latest_task_status?: string | null;
      latest_task_as_of_date?: string | null;
      latest_error_type?: string | null;
      latest_error_message?: string | null;
      latest_raw_member_count?: number | null;
      latest_matched_stock_count?: number | null;
      latest_missing_stock_count?: number | null;
      latest_processed_at?: string | null;
    }>;
    daily: Array<{
      sector_type: string;
      sector_code: string;
      sector_name: string;
      reason: string;
      catalog_sector_count?: number;
      source_sector_count?: number;
    }>;
    raw_daily?: Array<{
      sector_type: string;
      sector_code: string;
      sector_name: string;
      reason: string;
    }>;
    historical_industry: Array<{
      sector_type: string;
      sector_code: string;
      sector_name: string;
      reason: string;
    }>;
  };
  blockers: string[];
  warnings: string[];
}

export interface SectorTaxonomyCrosswalk {
  crosswalk_id: string;
  from_source_id: string;
  from_sector_type: string;
  from_sector_code: string;
  from_sector_name: string;
  to_source_id: string;
  to_sector_type: string;
  to_sector_code?: string | null;
  to_sector_name?: string | null;
  relation_type: string;
  confidence: string;
  evidence: Record<string, unknown>;
  valid_from?: string | null;
  valid_to?: string | null;
  from_taxonomy: string;
  to_taxonomy: string;
  display_only: boolean;
  strict_eligible: boolean;
}

export interface SectorTaxonomyCrosswalkOverview {
  status: string;
  display_only: boolean;
  strict_eligible_count: number;
  stored_count: number;
  evidence_complete_count: number;
  display_only_count: number;
  summary: Array<{ relation_type: string; quality_status: string; row_count: number }>;
  source_contract: Array<{
    taxonomy: string;
    source_id: string;
    role: string;
    strict_historical_source: boolean;
    allowed_for: string[];
  }>;
  crosswalks: SectorTaxonomyCrosswalk[];
  notice: string;
}

export interface SectorMembershipBulkJob {
  job_id: string;
  source_id: string;
  as_of_date: string;
  sector_types: string[];
  status: string;
  requested_at: string;
  started_at: string | null;
  finished_at: string | null;
  batch_size: number;
  confirm_write: boolean;
  total_sector_count: number;
  processed_sector_count: number;
  passed_sector_count: number;
  failed_sector_count: number;
  raw_member_count: number;
  written_member_count: number;
  summary: Record<string, unknown>;
  error_message: string | null;
  [key: string]: unknown;
}

export interface SectorMembershipBulkItem {
  job_id: string;
  sector_type: string;
  sector_code: string;
  sector_name: string;
  status: string;
  raw_member_count: number;
  usable_member_count: number;
  matched_stock_count: number;
  missing_stock_count: number;
  written_member_count: number;
  error_type: string | null;
  error_message: string | null;
  sample: Array<Record<string, unknown>>;
}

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

export interface HistoricalTableQuality {
  table_key?: string;
  row_count: number;
  stock_count?: number;
  entity_count?: number | null;
  coverage_dimension?: string;
  covered_date_count?: number | null;
  expected_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates?: string[];
  missing_dates_truncated?: boolean;
  calendar_expected_date_count?: number | null;
  applicable_date_count?: number | null;
  not_applicable_date_count?: number | null;
  not_applicable_dates?: string[];
  not_applicable_dates_truncated?: boolean;
  date_scope_note?: string | null;
  observed_date_count?: number;
  start_date?: string | null;
  end_date?: string | null;
  scope_key?: string;
  calendar_available?: boolean;
  calendar_status?: string;
  calendar_source_count?: number;
  coverage_pct?: number | null;
  coverage_status?: string;
  min_business_date?: string | null;
  max_business_date?: string | null;
  latest_business_date?: string | null;
  latest_ingested_at?: string | null;
  latest_update_at?: string | null;
  min_trade_date?: string | null;
  min_list_date?: string | null;
  max_list_date?: string | null;
  min_report_period?: string | null;
  max_report_period?: string | null;
  min_event_date?: string | null;
  min_snapshot_date?: string | null;
  max_snapshot_date?: string | null;
  max_event_date?: string | null;
  max_trade_date?: string | null;
  latest_fetched_at?: string | null;
  latest_created_at?: string | null;
  latest_updated_at?: string | null;
  score_json_valid_count?: number;
  score_json_invalid_count?: number;
  mapping_present_count?: number;
  mapping_missing_count?: number;
  mapping_coverage_pct?: number | null;
  latest_mapping_present_count?: number;
  latest_mapping_missing_count?: number;
  latest_mapping_row_count?: number;
  latest_mapping_coverage_pct?: number | null;
  mapping_quality_status?: string;
  latest_mapping_quality_status?: string;
  source_count?: number;
  date_count?: number;
  report_count?: number;
  snapshot_type_count?: number;
  theme_count?: number;
  sector_count?: number;
  missing_amount_count?: number;
  missing_amount_rate?: number;
  missing_volume_count?: number;
  missing_volume_rate?: number;
  amount_status?: 'available' | 'missing' | 'not_provided_by_source' | string;
  amount_note?: string | null;
  quality_counts?: Record<string, number>;
  quality_review_rows?: Array<Record<string, unknown>>;
  quality_review_row_count?: number;
  quality_review_truncated?: boolean;
  sources?: Array<Record<string, unknown>>;
}

export interface TradeCalendarQuality {
  market: string;
  row_count: number;
  date_count: number;
  source_count: number;
  open_row_count: number;
  open_date_count: number;
  min_trade_date?: string | null;
  max_trade_date?: string | null;
  latest_fetched_at?: string | null;
  calendar_status?: string;
  sources?: Array<Record<string, unknown>>;
  quality_counts?: Array<Record<string, unknown>>;
}

export interface SourceFactCoverage {
  table_key: string;
  label: string;
  data_layer: 'source_fact' | string;
  required_for_daily: boolean;
  source_policy: string;
  coverage_dimension: string;
  coverage_status: string;
  coverage_pct?: number | null;
  start_date?: string | null;
  end_date?: string | null;
  latest_business_date?: string | null;
  latest_ingested_at?: string | null;
  expected_date_count?: number | null;
  covered_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates?: string[];
  expected_observation_count?: number | null;
  covered_observation_count?: number | null;
  missing_observation_count?: number | null;
  observed_count?: number | null;
  row_count?: number | null;
  source_count?: number | null;
  quality_note?: string | null;
}

export interface SourceFactCoverageSummary {
  status: string;
  count: number;
  required_count: number;
  required_passed_count: number;
  required_incomplete_count: number;
  optional_incomplete_count: number;
}

export interface HistoryQualityCoverage {
  market: string;
  start_date?: string | null;
  end_date?: string | null;
  tables: HistoricalTableQuality[];
  calendar: TradeCalendarQuality;
  source_facts?: SourceFactCoverage[];
  source_fact_summary?: SourceFactCoverageSummary;
  official_scope?: {
    market: string;
    configured_start_date: string;
    start_date?: string | null;
    end_date?: string | null;
    calendar_status?: string;
    calendar_available: boolean;
    expected_date_count: number;
  };
}

export interface MarketContextQuality {
  market: string;
  start_date?: string | null;
  end_date?: string | null;
  expected_dates: string[];
  expected_date_count: number;
  calendar_status?: string | null;
  calendar_available: boolean;
  read_only: boolean;
  overall_status: string;
  blocking_reasons: string[];
  breadth: {
    status: string;
    status_reason: string;
    row_count: number;
    observed_date_count: number;
    covered_date_count: number;
    expected_date_count: number;
    missing_dates: string[];
    incomplete_dates: string[];
    latest_business_date?: string | null;
    latest_complete_date?: string | null;
    latest_fetched_at?: string | null;
    source_count: number;
    source_details: Array<Record<string, unknown>>;
    required_core_fields: string[];
    optional_context_fields: string[];
    field_labels: Record<string, string>;
    field_coverage_pct: Record<string, number | null>;
    field_missing_dates: Record<string, string[]>;
    rule_note: string;
  };
  snapshot: {
    status: string;
    status_reason: string;
    row_count: number;
    observed_date_count: number;
    covered_date_count: number;
    expected_date_count: number;
    missing_dates: string[];
    non_passed_dates: string[];
    latest_business_date?: string | null;
    latest_created_at?: string | null;
    snapshot_type_count: number;
    dependency_status: string;
    dependency_missing_dates: string[];
    dependency_reasons: string[];
    rule_note: string;
  };
}

export interface MarketContextAuditJob {
  job_id: string;
  job_type: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  start_date: string;
  end_date: string;
  total_date_count: number;
  processed_date_count: number;
  passed_date_count: number;
  warning_date_count: number;
  failed_date_count: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface MarketContextRepairJob {
  job_id: string;
  job_type: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  start_date: string;
  end_date: string;
  write_mode: string;
  total_date_count: number;
  processed_date_count: number;
  breadth_written_count: number;
  snapshot_written_count: number;
  passed_date_count: number;
  partial_date_count: number;
  failed_date_count: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface MarketContextSourceProbeCandidate {
  candidate_id: string;
  category: string;
  provider: string;
  endpoint: string;
  label: string;
  required_fields: string[];
}

export interface MarketContextSourceProbeComparison {
  identity_basis?: string | null;
  value_basis?: string | null;
  date_counts?: Record<string, number>;
  observations?: Array<Record<string, unknown>>;
}

export interface MarketContextSourceProbeResult {
  candidate_id: string;
  category: string;
  provider: string;
  endpoint: string;
  label: string;
  status: string;
  read_only: boolean;
  writes_performed: boolean;
  requested_date_count: number;
  requested_dates: string[];
  requested_symbol_count: number;
  requested_sector_count: number;
  successful_call_count: number;
  failed_call_count: number;
  row_count: number;
  observed_date_count: number;
  request_coverage_pct: number;
  event_date_coverage_pct: number;
  pair_coverage_pct?: number;
  observed_fields: string[];
  required_fields: string[];
  missing_required_fields: string[];
  latest_date?: string | null;
  latency_ms?: number | null;
  errors: Array<Record<string, unknown>>;
  capability_warnings?: Array<{ type?: string; field?: string; message?: string }>;
  field_capabilities?: Record<string, { status?: string; source_field?: string | null; note?: string }>;
  samples: Array<Record<string, unknown>>;
  comparison?: MarketContextSourceProbeComparison;
  capabilities?: Record<string, unknown>;
  request_strategy?: string;
  request_unit_count?: number;
  request_parallelism?: number;
  request_windows?: Array<{ start_date: string; end_date: string; trade_date_count: number }>;
  sector_codes?: string[];
  sector_date_coverage?: Record<string, number>;
  missing_dates_by_sector?: Record<string, string[]>;
}

export interface MarketContextCrossSourceCoverage {
  source_id: string;
  provider: string;
  status: string;
  observed_date_count: number;
  expected_date_count: number;
  coverage_pct: number;
  missing_dates: string[];
}

export interface MarketContextCrossSourceBlocker {
  source_id: string;
  provider: string;
  failure_kind: string;
  status: string;
  message: string;
}

export interface MarketContextCrossSourceCategoryReport {
  category: string;
  comparability_status: string;
  comparison_basis: string;
  value_comparison_note?: string;
  source_ids: string[];
  single_source_allowed?: boolean;
  usable_source_ids?: string[];
  operational_status?: string;
  operational_note?: string;
  source_blockers?: MarketContextCrossSourceBlocker[];
  coverage_by_source: MarketContextCrossSourceCoverage[];
  rows?: Array<Record<string, unknown>>;
  common_pair_count?: number;
  mismatch_count?: number;
  max_abs_diff?: number;
  status: string;
}

export interface MarketContextCrossSourceReport {
  read_only: boolean;
  writes_performed: boolean;
  expected_dates: string[];
  generated_at: string;
  categories: MarketContextCrossSourceCategoryReport[];
  mismatch_count: number;
  blocked_categories?: string[];
  warning_categories?: string[];
  status: string;
}

export interface MarketContextSourceProbeJob {
  job_id: string;
  job_type: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  start_date: string;
  end_date: string;
  max_dates: number;
  candidate_ids: string[];
  symbols: string[];
  sector_names: string[];
  total_probe_count: number;
  processed_probe_count: number;
  passed_count: number;
  partial_count: number;
  failed_count: number;
  active_candidate_id?: string | null;
  active_candidate_label?: string | null;
  summary: {
    read_only?: boolean;
    writes_performed?: boolean;
    requested_dates?: string[];
    results?: MarketContextSourceProbeResult[];
    cross_source_report?: MarketContextCrossSourceReport;
    [key: string]: unknown;
  };
  error_message?: string | null;
}

export interface MarketContextSourceBaseline {
  baseline_id: string;
  baseline_version: string;
  scope: string;
  category: string;
  primary_source_id: string;
  operational_status: string;
  source_probe_job_id: string;
  evidence_start_date: string;
  evidence_end_date: string;
  expected_date_count: number;
  observed_date_count: number;
  warning_count: number;
  warnings: Array<Record<string, unknown>>;
  evidence: Record<string, unknown>;
  approved_by: string;
  approved_at: string;
  created_at: string;
  updated_at: string;
}

export interface UniverseCoverageRule {
  rule_id: string;
  rule_version: string;
  snapshot_count: number;
  covered_date_count: number;
  missing_date_count: number;
  missing_dates: string[];
  latest_as_of_date?: string | null;
  latest_built_at?: string | null;
  latest_quality_status?: string | null;
}

export interface UniverseCoverage {
  market: string;
  rule_id?: string | null;
  rule_version?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  calendar: TradeCalendarQuality;
  master: {
    row_count: number;
    stock_count: number;
    source_count: number;
    min_list_date?: string | null;
    max_list_date?: string | null;
    latest_fetched_at?: string | null;
    latest_updated_at?: string | null;
    missing_name_count: number;
    st_count: number;
    missing_name_rate: number;
    quality_counts: Array<Record<string, unknown>>;
  };
  snapshot_count: number;
  covered_date_count: number;
  expected_date_count?: number | null;
  missing_date_count?: number | null;
  missing_dates: string[];
  latest_as_of_date?: string | null;
  latest_built_at?: string | null;
  snapshots: Array<Record<string, unknown>>;
  backtest_snapshots?: Array<Record<string, unknown>>;
  by_rule: UniverseCoverageRule[];
  coverage_status: string;
}

export interface UniverseScope {
  status: string;
  universe_snapshot_id: string | null;
  snapshot: Record<string, unknown> | null;
  is_strict: boolean;
}


export interface BacktestReadinessCheck {
  check_id: string;
  label: string;
  status: 'passed' | 'blocked' | string;
  observed?: unknown;
  expected?: unknown;
  detail: string;
  blocking_reason?: string | null;
}

export interface BacktestReadiness {
  status: 'ready' | 'blocked' | string;
  strict_ready: boolean;
  universe_scope: UniverseScope;
  entry_date?: string;
  end_date?: string;
  calendar_market?: string;
  checks: BacktestReadinessCheck[];
  blocking_reasons: string[];
  execution_policy: string;
}

export interface BacktestBenchmarkCoverage {
  benchmark_code: string;
  benchmark_name: string;
  calendar_market: string;
  start_date: string;
  end_date: string;
  expected_date_count: number;
  observed_date_count: number;
  raw_observation_count: number;
  missing_date_count: number;
  missing_dates: string[];
  coverage_pct: number | null;
  strict_quality_statuses: string[];
  source_ids: string[];
  first_observed_date?: string | null;
  last_observed_date?: string | null;
  status: 'ready' | 'blocked' | string;
  strict_ready: boolean;
  reason?: string | null;
}

export interface BacktestLimitFactCoverageRow {
  trade_date: string;
  source_id: string;
  fetch_status: string;
  row_count: number;
  fetched_at: string;
  quality_status: string;
  error_message?: string | null;
}

export interface BacktestLimitFactCoverage {
  source_id: string;
  start_date: string;
  end_date: string;
  expected_date_count: number;
  covered_date_count: number;
  coverage_pct: number;
  missing_dates: string[];
  failed_dates: string[];
  event_count: number;
  status: 'passed' | 'partial' | 'blocked' | string;
  rows: BacktestLimitFactCoverageRow[];
}

export interface BacktestLimitFactRefreshResult {
  source_id: string;
  start_date: string;
  end_date: string;
  expected_dates: string[];
  successful_dates: string[];
  failed_dates: string[];
  date_results: Array<BacktestLimitFactCoverageRow & { skipped_count?: number }>;
  row_count: number;
  status: string;
  write: {
    written_event_count: number;
    coverage_row_count: number;
    status: string;
  };
}

export interface BacktestOrderFact {
  run_id: string;
  order_id: string;
  stock_code: string;
  order_side: 'entry' | 'exit' | string;
  trade_date: string;
  order_timestamp?: string | null;
  order_status: 'filled' | 'partial' | 'rejected' | 'unknown' | string;
  order_quantity?: number | null;
  filled_quantity?: number | null;
  average_fill_price?: number | null;
  queue_position?: number | null;
  matched_volume?: number | null;
  partial_fill_rule?: string | null;
  source_id: string;
  fetched_at: string;
  data_version: string;
  quality_status: string;
}

export interface BacktestOrderFactCoverage {
  run_id: string;
  source_id: string;
  fetch_status: string;
  row_count: number;
  fetched_at: string;
  quality_status: string;
  missing_fields_json: string;
  error_message?: string | null;
}

export interface BacktestOrderFactCollection {
  run_id: string;
  facts: BacktestOrderFact[];
  coverage: BacktestOrderFactCoverage[];
  fact_count: number;
  coverage_count: number;
}

export interface BacktestOrderSourceProbeResult {
  source_id: string;
  label: string;
  kind: string;
  status: string;
  usable_for_order_replay: boolean;
  supported_fields: string[];
  missing_required_fields: string[];
  notes: string;
}

export interface BacktestOrderSourceProbe {
  version: string;
  checked_at: string;
  required_fields: string[];
  status: string;
  strict_ready: boolean;
  candidate_count: number;
  usable_candidate_count: number;
  results: BacktestOrderSourceProbeResult[];
  network_requests_performed: boolean;
  writes_performed: boolean;
  future_data_used: boolean;
  blocking_reasons: string[];
  next_step: string;
}

export interface BacktestEquityCurvePoint {
  trade_date: string;
  portfolio_value: number;
  cash_value: number;
  invested_value: number;
  daily_return_pct: number;
  actual_price_count: number;
  stale_mark_count: number;
  delayed_entry_count: number;
  unrealized_position_count: number;
  quality_status: string;
}

export interface BacktestPosition {
  stock_code: string;
  canonical_name?: string | null;
  weight: number;
  entry_price?: number | null;
  exit_price?: number | null;
  entry_close?: number | null;
  exit_close?: number | null;
  return_pct: number;
  actual_entry_date?: string | null;
  actual_exit_date?: string | null;
  entry_valuation_method: string;
  exit_valuation_method: string;
  is_stale_mark: number;
  is_realizable: number;
  source_ids?: string[];
}

export interface BacktestRun {
  run_id: string;
  universe_snapshot_id: string;
  strategy_id: string;
  entry_date: string;
  requested_end_date: string;
  exit_date: string;
  status: string;
  position_count: number;
  valuation_policy?: string;
  entry_policy?: string;
  weight_policy?: string;
  pricing_mode?: string;
  cost_model?: string;
  execution_constraint_model?: string;
  summary: Record<string, unknown>;
  provenance: Record<string, unknown>;
  positions: BacktestPosition[];
  equity_curve: BacktestEquityCurvePoint[];
}

export interface BacktestRunSummary {
  run_id: string;
  universe_snapshot_id: string;
  strategy_id: string;
  entry_date: string;
  requested_end_date: string;
  exit_date: string;
  status: string;
  position_count: number;
  summary?: Record<string, unknown>;
  created_at?: string | null;
  finished_at?: string | null;
  error_message?: string | null;
}

export interface BacktestBulkDailyBackfillJob {
  job_id: string;
  job_type: string;
  universe_snapshot_id: string;
  start_date: string;
  end_date: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  trade_dates: string[];
  total_count: number;
  processed_count: number;
  success_count: number;
  partial_count: number;
  failed_count: number;
  rows_written: number;
  summary?: Record<string, unknown>;
  error_message?: string | null;
}

export interface BacktestMetric {
  value: number | null;
  status: string;
  unit: string;
  formula: string;
  sample_size: number;
  reason?: string;
}

export interface BacktestAnalytics {
  analytics_version: string;
  analytics_id?: string;
  run_id?: string;
  input_equity_hash?: string;
  metrics: {
    returns: Record<string, BacktestMetric>;
    risk: Record<string, BacktestMetric | string | null>;
    exposure: Record<string, BacktestMetric>;
    positions: Record<string, BacktestMetric>;
    benchmark: Record<string, BacktestMetric>;
  };
  series: {
    nav: Array<{ trade_date: string; portfolio_value: number; daily_return_pct: number }>;
    drawdown: Array<{ trade_date: string; portfolio_value: number; running_peak: number; drawdown_pct: number }>;
    monthly_returns: Array<{ month: string; start_nav: number; end_nav: number; return_pct: number | null; trading_days: number }>;
    rolling_risk: Array<{ trade_date: string; volatility_20_pct: number | null; sharpe_20: number | null; sample_20: number; volatility_60_pct: number | null; sharpe_60: number | null; sample_60: number }>;
    daily_return_distribution: {
      histogram: Array<{ lower_pct: number; upper_pct: number; count: number }>;
      p5_pct: number | null;
      median_pct: number | null;
      p95_pct: number | null;
      positive_count: number;
      negative_count: number;
    };
    exposure: Array<{ trade_date: string; cash_pct: number; invested_pct: number; stale_mark_pct: number; delayed_entry_count: number }>;
    contributions: Array<{ stock_code: string; canonical_name?: string | null; weight: number; return_pct: number; contribution_pct: number; is_stale_mark: number }>;
    benchmark: Array<{ trade_date: string; portfolio_value: number; benchmark_value: number | null; portfolio_return_pct: number | null; benchmark_return_pct: number | null; excess_return_pct: number | null }>;
  };
  provenance: Record<string, unknown>;
  quality: {
    status: string;
    trading_days: number;
    curve_start_date?: string | null;
    curve_end_date?: string | null;
    stale_mark_count: number;
    actual_price_count: number;
    partial_date_count: number;
    daily_return_consistency_error_count: number;
    contribution_reconciliation_error_pct?: number | null;
    benchmark_status?: string;
    benchmark_quality?: Record<string, unknown>;
    warnings: string[];
  };
}

export interface BacktestIndustryAttributionRow {
  sector_code: string;
  sector_name: string;
  level: string;
  position_count: number;
  weight: number;
  weight_pct: number;
  industry_return_pct: number | null;
  contribution_pct: number;
  winner_count: number;
  loser_count: number;
  flat_count: number;
  win_rate_pct: number | null;
  average_stock_return_pct: number | null;
  source_ids: string[];
  stock_codes: string[];
}

export interface BacktestIndustryAttribution {
  run_id?: string;
  universe_snapshot_id?: string;
  entry_date?: string;
  exit_date?: string;
  status: string;
  strict_ready: boolean;
  attribution_version?: string;
  level?: string;
  scope?: string;
  reason?: string | null;
  rows: BacktestIndustryAttributionRow[];
  quality_gate: {
    status?: string;
    strict_ready?: boolean;
    expected_date_count?: number;
    expected_pair_count?: number;
    observed_pair_count?: number;
    missing_pair_count?: number;
    ambiguous_pair_count?: number;
    coverage_pct?: number | null;
    attributed_position_count?: number;
    industry_count?: number;
    missing_position_count?: number;
    missing_pairs_sample?: Array<{ stock_code: string; trade_date: string }>;
    ambiguous_pairs_sample?: Array<{ stock_code: string; trade_date: string }>;
    missing_stock_summary?: Array<{
      stock_code: string;
      missing_pair_count: number;
      first_missing_date: string;
      last_missing_date: string;
    }>;
    ambiguous_stock_summary?: Array<{
      stock_code: string;
      ambiguous_pair_count: number;
      first_ambiguous_date: string;
      last_ambiguous_date: string;
    }>;
    missing_positions_sample?: Array<{ stock_code: string; trade_date: string }>;
    source_ids?: string[];
  };
  full_range_evidence?: {
    expected_date_count?: number;
    expected_pair_count?: number;
    observed_pair_count?: number;
    coverage_pct?: number | null;
    source_ids?: string[];
  };
  provenance?: {
    membership_table?: string;
    membership_policy?: string;
    entry_date_policy?: string;
    current_label_fallback?: boolean;
    formula?: Record<string, string>;
    [key: string]: unknown;
  };
}

export interface BacktestIndustryCurveRow {
  trade_date: string;
  sector_code: string;
  sector_name: string;
  level: string;
  classification_status: string;
  position_count: number;
  weight_pct: number;
  industry_return_pct: number;
  contribution_pct: number;
  industry_nav: number;
  winner_count: number;
  loser_count: number;
  flat_count: number;
  stale_mark_count: number;
  unresolved_membership_count: number;
  source_ids: string[];
  stock_codes: string[];
}

export interface BacktestIndustryCurveDailySummary {
  trade_date: string;
  industry_count: number;
  entered_weight_pct: number;
  cash_weight_pct: number;
  stale_mark_count: number;
  unresolved_membership_count: number;
  quality_status: string;
}

export interface BacktestIndustryCurve {
  run_id?: string;
  status: string;
  strict_ready: boolean;
  mode?: string;
  curve_version?: string;
  level?: string;
  entry_date?: string;
  exit_date?: string;
  reason?: string | null;
  rows: BacktestIndustryCurveRow[];
  daily_summary: BacktestIndustryCurveDailySummary[];
  price_gap_sample?: Array<{ stock_code: string; trade_date: string }>;
  membership_gap_sample?: Array<{ stock_code: string; trade_date: string }>;
  unresolved_membership_pair_count?: number;
  quality_gate?: BacktestIndustryAttribution['quality_gate'] & {
    [key: string]: unknown;
  };
  provenance?: {
    curve_version?: string;
    weight_policy?: string;
    membership_policy?: string;
    daily_return_policy?: string;
    current_label_fallback?: boolean;
    [key: string]: unknown;
  };
  source_ids?: string[];
}

export interface UniverseMarketMetric {
  metric_snapshot_id: string;
  universe_snapshot_id: string;
  as_of_date: string;
  metric_version: string;
  scope_status: string;
  quality_status: string;
  member_count: number;
  observed_count: number;
  missing_count: number;
  coverage_pct: number | null;
  up_count: number | null;
  down_count: number | null;
  flat_count: number | null;
  limit_up_proxy_count: number | null;
  limit_down_proxy_count: number | null;
  total_amount: number | null;
  avg_pct_change: number | null;
  median_pct_change: number | null;
  source_quality: Record<string, unknown>;
  features: Record<string, unknown>;
  universe_scope?: UniverseScope | null;
  created_at: string;
  updated_at: string;
}


export interface UniverseBackfillJob {
  job_id: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  rule_version?: string | null;
  rule_ids: string[];
  start_date: string;
  end_date: string;
  max_dates: number;
  total_date_count: number;
  processed_date_count: number;
  success_date_count: number;
  failed_date_count: number;
  snapshot_count: number;
  last_completed_date?: string | null;
  source_run_id?: string | null;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface HistoryStateBackfillJob {
  job_id: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  as_of_dates: string[];
  rule_ids: string[];
  rule_version?: string | null;
  max_dates: number;
  dry_run: boolean;
  rebuild_snapshots: boolean;
  history_window_start?: string | null;
  history_window_end?: string | null;
  processed_date_count: number;
  success_date_count: number;
  strict_date_count: number;
  partial_date_count: number;
  failed_date_count: number;
  history_rows_written: number;
  verified_rows: number;
  snapshot_count: number;
  last_completed_date?: string | null;
  source_run_id?: string | null;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface DailyUniverseUpdateJob {
  job_id: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  as_of_date?: string | null;
  rule_ids: string[];
  rule_version?: string | null;
  dry_run: boolean;
  refresh_trade_calendar: boolean;
  refresh_stock_basic: boolean;
  materialize_prices: boolean;
  rebuild_snapshots: boolean;
  state_job_id?: string | null;
  snapshot_id?: string | null;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface DailyUniverseUpdateQuality {
  market: string;
  as_of_date?: string | null;
  quality_status: string;
  strict_ready: boolean;
  blocking_reasons: string[];
  stock_master_count: number;
  history_state: {
    row_count: number;
    verified_count: number;
    partial_count: number;
    coverage_pct?: number | null;
    latest_fetched_at?: string | null;
  };
  universe_snapshot: Record<string, unknown> | null;
  daily_price: {
    stock_count: number;
    expected_stock_count: number;
    missing_stock_count: number;
    coverage_pct?: number | null;
    missing_close_count: number;
    latest_fetched_at?: string | null;
  };
  latest_job: Record<string, unknown> | null;
}

export interface DailyUniverseQualityScanJob {
  job_id: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  market: string;
  start_date: string;
  end_date: string;
  max_dates: number;
  retryable_date_count: number;
  passed_date_count: number;
  partial_date_count: number;
  missing_date_count: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface HistoricalJob {
  job_id: string;
  job_type: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  per_stock_limit: number;
  batch_size: number;
  max_retries: number;
  total_count: number;
  processed_count: number;
  success_count: number;
  failed_count: number;
  rows_written: number;
  universe_snapshot_id?: string | null;
  job_context?: Record<string, unknown>;
  symbols_count?: number;
  failed_symbols_count?: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}


export interface CoverageGapJob {
  job_id: string;
  job_type: string;
  table_key: string;
  market: string;
  status: string;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  scope: Record<string, unknown>;
  missing_dates: string[];
  total_count: number;
  processed_count: number;
  success_count: number;
  failed_count: number;
  rows_written: number;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface DataGapRepairResult {
  job_type: 'coverage' | 'sector' | 'scheduler' | 'immediate';
  job_id: string;
  message: string;
  job?: CoverageGapJob;
  sector_job?: SectorMembershipBulkJob;
  pipeline_run?: PipelineRun;
}

export interface PipelineRun {
  owner_observation?: 'alive' | 'dead' | 'unknown';
  observation_notice?: string | null;
  run_id: string;
  run_type: string;
  status: string;
  repair_reused?: boolean;
  requested_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  task_names: string[];
  config: Record<string, unknown>;
  summary: Record<string, unknown>;
  error_message?: string | null;
}

export interface SchedulerRuntime {
  runtime_id: string;
  enabled: boolean;
  active: boolean;
  mode: string;
  timezone: string;
  recommended_time: string;
  poll_seconds: number;
  started_at?: string | null;
  stopped_at?: string | null;
  last_tick_at?: string | null;
  last_run_id?: string | null;
  next_run_at?: string | null;
  last_error?: string | null;
}

export interface SchedulerStatusData {
  mode: string;
  rules: Array<Record<string, unknown>>;
  active_run: PipelineRun | null;
  latest_run: PipelineRun | null;
  runtime?: SchedulerRuntime;
}

export interface FinancialCoverageDetail {
  stock_code: string;
  stock_name?: string | null;
  report_period: string;
  period_type?: string | null;
  expected_due_date?: string | null;
  announce_date?: string | null;
  source_id?: string | null;
  status: string;
  missing_fields: string[];
  reason?: string | null;
  quality_status?: string | null;
}

export interface FinancialCoverageSummary {
  as_of: string;
  rule_version: string;
  required_fields: string[];
  universe_source: string;
  universe_ready: boolean;
  universe_status: string;
  eligible_stock_count: number;
  applicable_stock_count?: number;
  due_report_period_count: number;
  expected_cell_count: number;
  not_applicable_cell_count?: number;
  fully_excluded_stock_count?: number;
  fully_excluded_stock_codes?: string[];
  usable_cell_count: number;
  raw_expected_cell_count?: number;
  raw_usable_cell_count?: number;
  reported_incomplete_count: number;
  missing_overdue_count: number;
  source_failed_count: number;
  coverage_pct?: number | null;
  effective_coverage_pct: number | null;
  raw_coverage_pct: number | null;
  field_completeness_pct?: number | null;
  raw_field_completeness_pct?: number | null;
  confirmed_exception_field_count?: number;
  confirmed_exception_cell_count: number;
  confirmed_exception_stock_codes: string[];
  unresolved_gap_count: number;
  raw_unresolved_gap_count?: number;
  gap_stock_count?: number;
  latest_announce_date?: string | null;
  latest_fetched_at?: string | null;
  detail_count: number;
  details: FinancialCoverageDetail[];
  details_truncated: boolean;
  coverage_status: string;
  quality_note?: string;
  report_periods: Array<Record<string, unknown>>;
}

export interface DataExceptionCase {
  case_id: string;
  fingerprint: string;
  object_type: string;
  object_key: string;
  exception_type: string;
  availability_state: string;
  resolution_state: string;
  impact_scope: string;
  blocking: boolean;
  retryable: boolean;
  scope: Record<string, unknown>;
  evidence_ids: string[];
  source_run_id?: string | null;
  llm_run_id?: string | null;
  detected_at: string;
  last_checked_at: string;
  next_review_at?: string | null;
  resolution_note?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DataExceptionSummary {
  total_count: number;
  blocking_count: number;
  pending_count: number;
  confirmed_count: number;
  resolved_count: number;
  manual_review_count: number;
  system_blocking_count: number;
  non_blocking_count: number;
  active_count?: number;
}

export interface DataExceptionInvestigationResult {
  case: DataExceptionCase;
  source: {
    status: string;
    reason?: string;
    records?: Array<Record<string, unknown>>;
    error?: string;
  };
  review: {
    status: string;
    reason?: string;
    classification?: string;
    next_action?: string;
    confidence?: number;
    rationale?: string;
    run_id?: number | null;
    error?: string;
  };
}

export interface HistoryQualityOverview {
  generated_at: string;
  summary?: {
    table_count: number;
    tables_with_data: number;
    latest_business_date?: string | null;
    latest_update_at?: string | null;
    calendar_status?: string;
    coverage_ready?: boolean;
    missing_date_count?: number | null;
    calendar_latest_date?: string | null;
    calendar_observed_latest_date?: string | null;
    calendar_source_count?: number;
    quality_domain_count?: number;
    quality_domain_passed_count?: number;
    quality_domain_attention_count?: number;
    quality_domain_blocked_count?: number;
    quality_domain_known_exception_count?: number;
    quality_domain_status_counts?: Record<string, number>;
    quality_domain_action_priority_counts?: Record<string, number>;
    quality_domain_data_layer_counts?: Record<string, number>;
    quality_domain_recommended_action_counts?: Record<string, number>;
    quality_domain_repairable_count?: number;
    quality_domain_manual_review_count?: number;
    core_universe_status?: string;
    core_universe_strict_ready?: boolean;
    all_quality_domains_complete?: boolean;
    all_quality_domains_status?: string;
    system_health_status?: string;
    system_blocking_domain_count?: number;
    operational_blocking_domain_count?: number;
    historical_blocking_domain_count?: number;
    known_exception_count?: number;
    exception_case_total_count?: number;
    pending_exception_count?: number;
  };
  tables: {
    stock_basic_v2: HistoricalTableQuality;
    stock_daily_v2: HistoricalTableQuality;
    stock_financial_v2: HistoricalTableQuality;
    sector_daily_v2: HistoricalTableQuality;
    market_breadth_daily_v2: HistoricalTableQuality;
    market_moneyflow_daily_v2: HistoricalTableQuality;
    news_policy_raw_v2: HistoricalTableQuality;
    market_snapshot_daily_v2: HistoricalTableQuality;
    theme_score_snapshot_v2: HistoricalTableQuality;
    theme_stage_snapshot_v2: HistoricalTableQuality;
    chain_opportunity_snapshot_v2: HistoricalTableQuality;
  };
  quality_domains?: QualityDomainStatus[];
  coverage_matrix: HistoryQualityCoverage | null;
  exceptions?: {
    summary: DataExceptionSummary;
    cases: DataExceptionCase[];
  };
  jobs: {
    stock_daily_update: {
      latest: HistoricalJob | null;
      recent: HistoricalJob[];
    };
  };
  financial_coverage?: FinancialCoverageSummary;
  data_source_audit: null | {
    run_id: string;
    started_at: string;
    finished_at?: string | null;
    status: string;
    summary: Record<string, unknown>;
  };
}

export interface DataBrowserColumn {
  name: string;
  type: string;
  required: boolean;
}

export interface DataBrowserDataset {
  dataset: string;
  label: string;
  description: string;
  table: string;
  date_field: string;
  entity_field: string;
  category: string;
  available: boolean;
  columns: DataBrowserColumn[];
  row_count: number;
  min_date: string | null;
  max_date: string | null;
  latest_updated_at: string | null;
}

export interface DataBrowserCatalog {
  datasets: DataBrowserDataset[];
  dataset_count: number;
  available_count: number;
  read_only: boolean;
  policy: string;
}

export interface DataBrowserRecords {
  dataset: string;
  label: string;
  table: string;
  date_field: string;
  entity_field: string;
  records: Array<Record<string, unknown>>;
  record_count: number;
  total_count: number;
  offset: number;
  limit: number;
  has_more: boolean;
  filters: {
    start_date: string | null;
    end_date: string | null;
    domain_id: string | null;
    entity: string | null;
  };
  read_only: boolean;
}

export interface QualityDomainStatus {
  domain_id: string;
  label: string;
  category: string;
  data_layer?: 'source_fact' | 'board_capability' | 'derived_materialization' | 'low_frequency_extension' | string;
  data_layer_label?: string;
  data_layer_description?: string;
  table_key: string;
  status: string;
  status_reason: string;
  retryable: boolean;
  action_priority?: string | null;
  impact_scope?: string[];
  recommended_action?: string;
  repairable?: boolean;
  blocking_scope?: 'operational' | 'historical_replay' | null;
  blocking_reasons: string[];
  quality_flags: string[];
  row_count: number;
  entity_count?: number | null;
  source_count: number;
  source_ids: string[];
  business_date_label: string;
  rule_note: string;
  source_details: Array<Record<string, unknown>>;
  observed_range: { start?: string | null; end?: string | null };
  expected_range: { start?: string | null; end?: string | null };
  snapshot_id?: string | null;
  latest_business_date?: string | null;
  min_business_date?: string | null;
  max_business_date?: string | null;
  latest_ingested_at?: string | null;
  coverage_pct?: number | null;
  expected_date_count?: number | null;
  covered_date_count?: number | null;
  missing_date_count?: number | null;
  missing_items: string[];
  exception_count?: number;
  exception_cases?: DataExceptionCase[];
}

export interface MarketSnapshot {
  snapshot_at: string;
  status: string;
  market_breadth: null | Record<string, unknown>;
  sector_leaders: Array<Record<string, unknown>>;
  watch_quotes: Array<Record<string, unknown>>;
  sector_source_id?: 'choice/sector' | null;
  source_summary: Array<Record<string, unknown>>;
  quality_flags: string[];
  qdc_five_domains?: Record<string, Record<string, unknown>>;
  qdc_watermarks?: Record<string, Record<string, unknown>>;
}

export interface MarketEnvironmentSnapshot {
  snapshot_id: string;
  trade_date: string;
  as_of: string;
  score_version: string;
  total_score: number | null;
  regime_label: string;
  quality_status: string;
  confidence?: number | null;
  features: Record<string, unknown>;
  weights: Record<string, number>;
  factor_breakdown: ScoreFactorV2[];
  source_quality: Record<string, unknown>;
  evidence_refs: string[];
  updated_at: string;
}

export interface MarketEnvironmentData {
  latest: MarketEnvironmentSnapshot | null;
  history: MarketEnvironmentSnapshot[];
  quality: Record<string, unknown>;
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

export interface FactCoverageLayer {
  key: string;
  label: string;
  status: string;
  required_fields: string[];
  stock_count: number;
  observed_stock_count: number;
  covered_stock_count: number;
  coverage_pct: number;
  missing_stock_codes: string[];
  partial_stock_codes: string[];
  source_ids: string[];
}

export interface FactCoverageSummary {
  trade_date: string;
  status: string;
  stock_count: number;
  total_mapped_count: number;
  complete_stock_count: number;
  coverage_pct: number;
  truncated: boolean;
  layers: FactCoverageLayer[];
  incomplete_layers: string[];
  source_policy: string;
}

export interface FactScoreStockRow {
  stock_code: string;
  stock_name?: string | null;
  ok: boolean;
  total_score?: number | null;
  rating?: string | null;
  quality_status?: string | null;
  fact_coverage?: FactCoverageSummary | null;
  missing_items?: string[];
  error?: string | null;
}

export interface FactScoreSummary {
  score_version: string;
  trade_date?: string | null;
  status: string;
  mapped_count: number;
  sample_count: number;
  sample_limit: number;
  scored_count: number;
  complete_coverage_count: number;
  average_score?: number | null;
  median_score?: number | null;
  min_score?: number | null;
  max_score?: number | null;
  scores: FactScoreStockRow[];
  reason: string;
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

export interface ChainOpportunityHistory {
  domain_id: string;
  node_id: string;
  score_version: string;
  snapshot_count: number;
  snapshots: Array<Record<string, unknown>>;
  latest?: Record<string, unknown> | null;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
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

export interface TradeConstraintCheck {
  check_id: string;
  label: string;
  status: 'passed' | 'warning' | 'blocked' | 'not_checked';
  observed: unknown;
  expected: unknown;
  rule: string;
  source_field?: string | null;
}

export interface TradeConstraintsData {
  constraint_version: string;
  status: 'passed' | 'partial' | 'blocked';
  is_executable: boolean | null;
  blocking_reasons: string[];
  warning_reasons: string[];
  missing_items: string[];
  not_checked_items: string[];
  checks: TradeConstraintCheck[];
  policy: Record<string, unknown>;
  price_reference: Record<string, unknown>;
  disclaimer: string;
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

export interface StockEvidenceData {
  score_record_key: string;
  evidence_count: number;
  link_count: number;
  evidence_ids: string[];
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
}

export interface EvidenceExplanation {
  score_table_label: string;
  score_record_key: string;
  formula: string;
  evidence_count: number;
  source_count: number;
  source_providers: string[];
  contribution_total: number | null;
  latest_published_at: string | null;
  factor_breakdown: Array<Record<string, unknown>>;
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

export interface ResearchReviewHorizon {
  horizon_days: number;
  status?: string;
  label?: string;
  recorded?: boolean;
  settlement_date?: string | null;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  coverage_pct?: number;
  settled_count?: number;
  stock_count?: number;
  top_contributor?: ResearchAttributionStock | null;
  top_drag?: ResearchAttributionStock | null;
  review?: ResearchReturnReview | null;
  cost_sensitivity?: ResearchCostSensitivity | null;
}

export interface ResearchCostSensitivityScenario {
  scenario_id: string;
  slippage_bps_per_side: number;
  total_cost_bps: number;
  total_cost_pct: number;
  net_return_pct?: number | null;
  net_excess_return_pct?: number | null;
  delta_from_gross_pct?: number | null;
  average_net_return_pct?: number | null;
  median_net_return_pct?: number | null;
  average_net_excess_return_pct?: number | null;
  median_net_excess_return_pct?: number | null;
  outperformed_event_count?: number;
  benchmark_win_rate_pct?: number | null;
}

export interface ResearchCostSensitivity {
  version: string;
  read_only?: boolean;
  status: string;
  reason: string;
  gross_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  event_count?: number;
  settled_event_count?: number;
  benchmark_compared_event_count?: number;
  benchmark_coverage_pct?: number;
  policy: {
    commission_bps_per_side: number;
    stamp_duty_bps_sell: number;
    transfer_fee_bps_per_side: number;
    slippage_scenarios_bps_per_side: number[];
    turnover_model: string;
    pricing_mode: string;
  };
  formula: {
    text: string;
    round_trip: boolean;
    benchmark_unchanged: boolean;
    source: string;
  };
  scenarios: ResearchCostSensitivityScenario[];
}

export interface ResearchConclusionRobustnessScenario {
  scenario_id?: string | null;
  slippage_bps_per_side?: number | null;
  total_cost_bps?: number | null;
  net_excess_return_pct?: number | null;
  direction?: string;
  direction_label?: string;
  same_as_gross?: boolean;
}

export interface ResearchConclusionRobustnessHorizon {
  horizon_days: number;
  settlement_status?: string;
  settlement_date?: string | null;
  status: string;
  label: string;
  reason: string;
  gross_excess_return_pct?: number | null;
  gross_direction?: string;
  gross_direction_label?: string;
  scenario_count: number;
  comparable_scenario_count: number;
  same_direction_count: number;
  same_direction_rate_pct?: number | null;
  positive_scenario_count: number;
  negative_scenario_count: number;
  neutral_scenario_count: number;
  survives_costs?: boolean | null;
  scenarios: ResearchConclusionRobustnessScenario[];
}

export interface ResearchConclusionRobustness {
  version: string;
  read_only?: boolean;
  status: string;
  label: string;
  reason: string;
  horizons: Record<string, ResearchConclusionRobustnessHorizon>;
  settled_horizon_count: number;
  available_horizon_count: number;
  robust_horizon_count: number;
  sensitive_horizon_count: number;
  quality_policy?: string | null;
}

export interface ResearchEventConclusionReadinessHorizon {
  horizon_days: number;
  status: string;
  label: string;
  comparable: boolean;
  excess_return_available: boolean;
}

export interface ResearchEventConclusionReadiness {
  version: string;
  status: 'ready' | 'partial' | 'insufficient' | string;
  label: string;
  event_date?: string | null;
  decision_evidence_status: string;
  decision_evidence_ready: boolean;
  decision_evidence_available_count: number;
  decision_evidence_required_count: number;
  missing_decision_nodes: string[];
  future_data_used: boolean;
  full_horizon_settlement: boolean;
  comparable_horizon_count: number;
  horizons: ResearchEventConclusionReadinessHorizon[];
  missing_horizons: number[];
  reason: string;
  next_action: string;
  quality_policy?: string | null;
}

export interface ResearchReviewSummary {
  version: 'research_review_summary_v1' | string;
  read_only?: boolean;
  research_event_id?: string;
  status?: string;
  status_label?: string;
  quality_status?: string;
  conclusion?: {
    code?: string;
    label?: string;
    reason?: string;
    confidence?: string;
    quality_status?: string;
  };
  conclusion_readiness?: ResearchEventConclusionReadiness;
  conclusion_robustness?: ResearchConclusionRobustness | null;
  basket?: {
    stock_count?: number;
    weight_sum?: number;
    weight_mode?: string | null;
    stocks?: ResearchBasketStock[];
  };
  horizons?: ResearchReviewHorizon[];
  cost_sensitivity?: Record<string, ResearchCostSensitivity>;
  tracking?: {
    status?: string;
    label?: string;
    reason?: string;
    horizon_status?: Record<string, {
      status?: string;
      label?: string;
      recorded?: boolean;
    }>;
    settled_horizons?: number[];
    pending_horizons?: number[];
    insufficient_horizons?: number[];
    standard_horizons?: number[];
    returns_deferred?: boolean;
  };
  attribution?: {
    top_contributors?: ResearchAttributionStock[];
    top_drags?: ResearchAttributionStock[];
  };
  action_context?: {
    event_date?: string | null;
    domain_id?: string | null;
    theme_id?: string | null;
    chain_node_id?: string | null;
    universe_snapshot_id?: string | null;
    source_type?: string | null;
    contributor_stock_codes?: string[];
    signal_filter?: {
      domain_id?: string | null;
      theme_id?: string | null;
      snapshot_date?: string | null;
      action_label?: string | null;
    };
  };
  evidence?: {
    source_tables?: string[];
    source_ids?: string[];
    source_dates?: string[];
    observation_dates?: string[];
    settlement_dates?: string[];
    future_data_used?: boolean | null;
    scope_status?: string | null;
    universe_snapshot_id?: string | null;
    version_chain?: string | null;
  };
  risk_flags?: ResearchEventRiskFlag[];
  calculation_policy?: {
    settlement_horizons?: number[];
    unsettled_excluded_from_conclusion?: boolean;
    future_data_used?: boolean;
  };
}

export type ResearchEventReviewSummary = ResearchReviewSummary;

export interface ResearchSimilarCaseHorizon {
  status?: string;
  recorded?: boolean;
  calc_date?: string | null;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
}

export interface ResearchSimilarCaseMatchReason {
  code: string;
  label: string;
  points: number;
  overlap_count?: number;
  overlap_ratio?: number;
}

export interface ResearchSimilarCase {
  research_event_id: string;
  event_date: string;
  event_type: string;
  domain_id: string;
  theme_id: string;
  theme_name?: string | null;
  chain_node_id?: string | null;
  recognition_mode?: string | null;
  status?: string | null;
  similarity_score: number;
  match_reasons: ResearchSimilarCaseMatchReason[];
  basket_overlap_count: number;
  horizon_summary: Record<string, ResearchSimilarCaseHorizon>;
}

export interface ResearchSimilarCasesData {
  version: string;
  target: {
    research_event_id: string;
    event_date: string;
    event_type: string;
    domain_id: string;
    theme_id: string;
    theme_name?: string | null;
    chain_node_id?: string | null;
    recognition_mode?: string | null;
  };
  cases: ResearchSimilarCase[];
  minimum_similarity_score: number;
  comparison_policy: Record<string, unknown>;
}

export interface ResearchObservationPoint {
  point_id: string;
  horizon_days: number;
  status: 'positive' | 'negative' | 'neutral' | 'insufficient' | string;
  quality_status?: string;
  label: string;
  reason: string;
  observed: {
    settled_case_count: number;
    average_excess_return_pct?: number | null;
    win_rate_pct?: number | null;
    source_event_ids: string[];
  };
  rule: Record<string, number>;
}

export interface ResearchObservationPointsData {
  version: string;
  read_only?: boolean;
  research_event_id: string;
  as_of_date?: string | null;
  similar_case_count: number;
  available_horizon_count: number;
  status: string;
  points: ResearchObservationPoint[];
  source_event_ids: string[];
  policy: {
    settlement_source?: string;
    unsettled_excluded?: boolean;
    future_data_used?: boolean;
    disclaimer?: string;
  };
}

export interface ResearchEventSummary {
  research_event_id: string;
  event_time: string;
  event_type: string;
  domain_id: string;
  theme_id: string;
  chain_node_id?: string | null;
  source_score_record_key?: string | null;
  user_note?: string | null;
  status: string;
  created_at: string;
  basket_size: number;
  metadata: Record<string, unknown>;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
  universe_scope?: UniverseScope | null;
  review_summary?: ResearchReviewSummary;
}

export interface ResearchBasketStock {
  stock_code: string;
  stock_name?: string | null;
  weight: number;
  entry_trade_date: string;
  entry_price?: number | null;
  selection_reason: Record<string, unknown>;
}

export interface ResearchAttributionStock {
  stock_code?: string;
  stock_name?: string | null;
  weight?: number | null;
  return_pct?: number | null;
  contribution_pct?: number | null;
  max_drawdown_pct?: number | null;
  entry_trade_date?: string | null;
  exit_trade_date?: string | null;
  entry_price?: number | null;
  exit_price?: number | null;
}

export interface ResearchAttribution {
  stocks?: ResearchAttributionStock[];
  top_contributors?: ResearchAttributionStock[];
  top_drags?: ResearchAttributionStock[];
  top1_abs_concentration_pct?: number | null;
}

export interface ResearchReturnCurvePoint {
  day_index: number;
  trade_date: string;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  settled_count?: number;
  stock_count?: number;
}

export interface ResearchExplanationBlock {
  title?: string;
  value?: string;
  detail?: string;
  code?: string;
  severity?: 'positive' | 'negative' | 'warning' | 'neutral' | string;
}

export interface ResearchReviewRule {
  rule_id: string;
  label: string;
  status: 'hit' | 'miss' | string;
  threshold: string;
  observed: string;
  rationale: string;
}

export interface ResearchReturnReview {
  verdict?: string;
  summary?: string;
  coverage_pct?: number;
  method?: string;
  structured?: Record<string, ResearchExplanationBlock>;
  rules?: ResearchReviewRule[];
}

export interface ResearchBasketReturn {
  horizon_days: number;
  calc_date: string;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  status: 'settled' | 'ongoing' | 'insufficient_data' | string;
  detail: {
    stocks?: Array<Record<string, unknown>>;
    settled_count?: number;
    stock_count?: number;
    curve?: ResearchReturnCurvePoint[];
    review?: ResearchReturnReview;
    benchmark?: Record<string, unknown> | null;
    attribution?: ResearchAttribution;
  };
}

export interface ResearchEventDetail {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
}

export interface ResearchProjectChainNode extends ChainOpportunity {
  score_status: string;
  node_type?: string | null;
  description?: string;
  mapping_source?: string;
  supply_data_source?: string;
  snapshot_id?: string | null;
}

export interface ResearchProjectChain {
  version: string;
  read_only: boolean;
  research_event_id: string;
  domain_id: string;
  theme_id?: string | null;
  event_date?: string | null;
  chain_id?: string | null;
  chain_name?: string | null;
  root_product?: string | null;
  source_node_id?: string | null;
  source_node_path: Array<{
    node_id: string;
    node_name: string;
    layer?: number | null;
  }>;
  universe_snapshot_id?: string | null;
  nodes: ResearchProjectChainNode[];
  levels: Array<{
    layer: number;
    layer_name: string;
    nodes: ResearchProjectChainNode[];
  }>;
  node_count: number;
  scored_node_count: number;
  quality: {
    status: string;
    blocking_reasons: string[];
    future_data_used: boolean;
    score_snapshot_date?: string | null;
    score_version?: string | null;
    source_tables?: string[];
  };
  policy: {
    read_only: boolean;
    uses_current_data: boolean;
    uses_llm: boolean;
    structure: string;
  };
}

export interface ResearchEventExplanationItem {
  key: string;
  label: string;
  value?: string | number | null;
  status?: string | null;
  detail?: string | null;
  source_ids?: string[];
}

export interface ResearchDecisionChainNode {
  key: string;
  label: string;
  value?: string | number | null;
  score?: number | null;
  status?: string | null;
  detail?: string | null;
  source?: {
    table?: string | null;
    record_id?: string | null;
    snapshot_date?: string | null;
    version?: string | null;
    stock_code?: string | null;
    quality_status?: string | null;
  } | null;
  rule?: {
    version?: string | null;
    formula?: string | null;
    methodology?: string | null;
    weights?: Record<string, number>;
    factors?: Array<Record<string, unknown>>;
  } | null;
}

export interface ResearchDecisionChain {
  version: string;
  status?: string | null;
  event_date?: string | null;
  future_data_used?: boolean | null;
  available_count?: number;
  required_count?: number;
  missing_nodes?: string[];
  nodes: ResearchDecisionChainNode[];
  policy?: string | null;
}

export interface ResearchDecisionChainCoverageNode {
  key: string;
  label: string;
  event_count: number;
  available_event_count: number;
  coverage_pct: number;
}

export interface ResearchDecisionChainCoverage {
  version: string;
  status: string;
  event_count: number;
  complete_event_count: number;
  partial_event_count: number;
  insufficient_event_count: number;
  complete_coverage_pct: number;
  required_node_count: number;
  nodes: ResearchDecisionChainCoverageNode[];
  quality_policy?: string | null;
}

export interface ResearchConclusionReadinessHorizon {
  horizon_days: number;
  event_count: number;
  decision_chain_complete_event_count: number;
  settled_event_count: number;
  ready_event_count: number;
  ready_coverage_pct: number;
}

export interface ResearchConclusionReadiness {
  version: string;
  status: string;
  event_count: number;
  ready_event_count: number;
  decision_chain_complete_event_count: number;
  full_horizon_settled_event_count: number;
  ready_coverage_pct: number;
  horizons: ResearchConclusionReadinessHorizon[];
  reason: string;
  quality_policy?: string | null;
}

export interface ResearchEventRiskFlag {
  code: string;
  label: string;
  severity?: string;
  detail?: string;
}

export interface ResearchEventExplanation {
  version: string;
  research_event_id: string;
  event: {
    event_type?: string | null;
    event_time?: string | null;
    domain_id?: string | null;
    theme_id?: string | null;
    status?: string | null;
    scope_status?: string | null;
    universe_snapshot_id?: string | null;
  };
  conclusion: {
    code?: string;
    label?: string;
    reason?: string;
    confidence?: string;
    quality_status?: string;
  };
  thesis: Record<string, unknown>;
  evidence_chain: ResearchEventExplanationItem[];
  decision_chain?: ResearchDecisionChain | null;
  score_timeline: Array<Record<string, unknown>>;
  return_validation: {
    settlement_status?: string;
    horizons?: ResearchBasketReturn[];
    settled_horizons?: number[];
    settled_count?: number;
    horizon_count?: number;
  };
  risk_flags: ResearchEventRiskFlag[];
  sources: string[];
  future_data_used?: boolean | null;
}

export interface ResearchEventAiReport {
  report_id: string;
  report_version: string;
  research_event_id: string;
  input_signature: string;
  status: string;
  content: string;
  sections: Record<string, string>;
  input_quality_status?: string | null;
  settlement_status?: string | null;
  source_tables: string[];
  source_dates: string[];
  facts?: Record<string, unknown>;
  caption?: string | null;
  model?: string | null;
  key_slot?: string | null;
  selection_reason?: string | null;
  fallback_used?: boolean;
  persisted_at?: string | null;
  cache_source?: string | null;
  feedback?: ResearchEventAiReportFeedback | null;
}

export interface ResearchEventAiReportFeedback {
  feedback_id: string;
  report_id: string;
  research_event_id: string;
  report_version: string;
  input_signature: string;
  rating: 'helpful' | 'needs_revision' | string;
  comment: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ResearchSampleRuleCheck {
  rule_id: string;
  label: string;
  status: 'hit' | 'partial' | 'blocked' | string;
  threshold: string;
  observed: string;
  rationale: string;
}

export interface ResearchSampleHorizonSummary {
  horizon_days: number;
  recorded_event_count: number;
  settled_event_count: number;
  insufficient_data_count: number;
  ongoing_count: number;
  coverage_pct: number;
  benchmark_compared_count: number;
  benchmark_coverage_pct: number;
  attribution_event_count: number;
  attribution_coverage_pct: number;
}

export interface ResearchDomainSampleReadiness {
  domain_id: string;
  status: 'ready' | 'partial' | 'blocked' | string;
  event_count: number;
  observation_ready: boolean;
  strong_comparison_ready: boolean;
  earliest_event_date?: string | null;
  latest_event_date?: string | null;
  horizons: Array<{
    horizon_days: number;
    recorded_event_count: number;
    settled_event_count: number;
    benchmark_compared_count: number;
  }>;
  next_action: string;
}

export interface ResearchSampleReadiness {
  status: 'ready' | 'partial' | 'blocked' | string;
  phase_d_ready: boolean;
  phase_d_label: string;
  sample_scope: string;
  event_count: number;
  domain_count: number;
  theme_count: number;
  event_types: Record<string, number>;
  earliest_event_date?: string | null;
  latest_event_date?: string | null;
  span_days: number;
  latest_settlement_date?: string | null;
  benchmark_coverage_pct: number;
  attribution_coverage_pct: number;
  horizons: ResearchSampleHorizonSummary[];
  domain_readiness: ResearchDomainSampleReadiness[];
  comparison_gate: {
    status: 'ready' | 'partial' | 'blocked' | string;
    ready: boolean;
    label: string;
    reason: string;
    minimum_domains: number;
    minimum_events_per_domain: number;
    minimum_settled_per_horizon: number;
    observed_domain_count: number;
    qualifying_domain_count: number;
  };
  rule_checks: ResearchSampleRuleCheck[];
  rules: Record<string, number>;
  writes_performed: boolean;
  future_data_used: boolean;
}

export interface ResearchEventListData {
  events: ResearchEventSummary[];
  event_count: number;
}

export interface ResearchComparisonMetrics {
  event_count?: number;
  recorded_event_count?: number;
  settled_event_count?: number;
  ongoing_event_count?: number;
  insufficient_data_event_count?: number;
  settlement_coverage_pct?: number | null;
  average_basket_return_pct?: number | null;
  average_benchmark_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_compared_event_count?: number;
  outperformed_event_count?: number;
  benchmark_win_rate_pct?: number | null;
  event_ids?: string[];
  event_dates?: string[];
  snapshot_count?: number;
  review_count?: number;
  settled_count?: number;
  coverage_pct?: number | null;
  average_forward_return_pct?: number | null;
  benchmark_compared_count?: number;
  outperformed_count?: number;
  status?: string;
}

export interface ResearchComparisonRow {
  key: string;
  domain_id: string;
  theme_id: string;
  theme_name: string;
  research?: ResearchComparisonMetrics | null;
  signal?: ResearchComparisonMetrics | null;
  status: string;
}

export interface ResearchComparisonData {
  comparison_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
    snapshot_date?: string | null;
    horizon_days: number;
    limit: number;
  };
  horizon_days: number;
  event_count: number;
  signal_review_count: number;
  overall: {
    research?: ResearchComparisonMetrics | null;
    signal?: ResearchComparisonMetrics | null;
  };
  rows: ResearchComparisonRow[];
  signal_by_action: TradeSignalSummaryGroup[];
  calculated_at?: string;
}

export interface ResearchDomainComparisonTheme {
  theme_id: string;
  theme_name: string;
  event_count: number;
  settled_event_count: number;
  settlement_coverage_pct: number;
  average_excess_return_pct?: number | null;
  status: string;
}

export interface ResearchDomainComparisonHighlight {
  research_event_id: string;
  event_date: string;
  theme_id?: string | null;
  theme_name?: string | null;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
}

export interface ResearchDomainComparisonRow {
  rank: number;
  domain_id: string;
  domain_name: string;
  theme_count: number;
  metrics: ResearchComparisonMetrics;
  best_event?: ResearchDomainComparisonHighlight | null;
  worst_event?: ResearchDomainComparisonHighlight | null;
  best_theme?: ResearchDomainComparisonTheme | null;
  themes: ResearchDomainComparisonTheme[];
}

export interface ResearchDomainComparisonData {
  comparison_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    snapshot_date?: string | null;
    horizon_days: number;
    limit: number;
  };
  horizon_days: number;
  domain_count: number;
  comparable_domain_count: number;
  overall: ResearchComparisonMetrics;
  conclusion: {
    code: string;
    label: string;
    quality_status: string;
    reason: string;
    comparable_domain_count: number;
    winner_domain_id?: string | null;
  };
  rows: ResearchDomainComparisonRow[];
  calculated_at?: string;
}

export interface ResearchRecognitionModeSummary {
  mode: 'first_signal' | 'lagged' | 'unclassified' | string;
  label: string;
  event_count: number;
  event_ids: string[];
  event_dates: string[];
  average_lag_days?: number | null;
  horizons: Record<string, ResearchComparisonMetrics>;
}

export interface ResearchRecognitionComparisonConclusion {
  status: string;
  label: string;
  quality_status: string;
  minimum_settled_events_per_mode: number;
  average_excess_delta_pct?: number | null;
  reason: string;
}

export interface ResearchRecognitionComparisonData {
  comparison_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    snapshot_date?: string | null;
    limit: number;
  };
  event_count: number;
  historical_backfill_event_count: number;
  unclassified_event_count: number;
  minimum_settled_events_per_mode: number;
  modes: ResearchRecognitionModeSummary[];
  conclusions: Record<string, ResearchRecognitionComparisonConclusion>;
  calculated_at?: string;
}

export interface ResearchComparisonPattern {
  code: string;
  label: string;
  quality_status: string;
  reason: string;
  observed_horizons?: number[];
  excess_by_horizon?: Record<string, number>;
}

export interface ResearchComparisonMatrixRow {
  key: string;
  domain_id?: string | null;
  theme_id?: string | null;
  theme_name?: string | null;
  horizons: Record<string, ResearchComparisonRow | null>;
  research_pattern: ResearchComparisonPattern;
  signal_pattern: ResearchComparisonPattern;
  combined_pattern: ResearchComparisonPattern;
}

export interface ResearchComparisonMatrixData {
  matrix_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
    snapshot_date?: string | null;
    limit: number;
  };
  horizons: number[];
  comparisons: Record<string, ResearchComparisonData>;
  rows: ResearchComparisonMatrixRow[];
  calculated_at?: string;
}

export interface ResearchEventComparisonHorizon {
  event_count: number;
  settled_event_count: number;
  coverage_pct: number;
  average_excess_return_pct?: number | null;
  win_rate_pct?: number | null;
}

export interface ResearchEventComparisonReturn {
  horizon_days: number;
  calc_date?: string | null;
  status: string;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  concentration_pct?: number | null;
  top_contributor?: {
    stock_code?: string | null;
    stock_name?: string | null;
    contribution_pct?: number | null;
    return_pct?: number | null;
  } | null;
}

export interface ResearchEventComparisonEvent {
  research_event_id: string;
  event_date: string;
  event_type?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  theme_name?: string | null;
  basket_size: number;
  theme_score?: number | null;
  theme_stage?: string | null;
  action_label?: string | null;
  recognition_mode?: string | null;
  sample_origin?: string | null;
  scope_status?: string | null;
  input_quality_status: string;
  decision_chain?: ResearchDecisionChain | null;
  horizons: Record<string, ResearchEventComparisonReturn>;
  preferred_outcome?: ResearchEventComparisonReturn | null;
}

export interface ResearchEventComparisonJudgment {
  code: string;
  label: string;
  quality_status: string;
  reason: string;
  observed_event_count?: number;
  win_rate_pct?: number | null;
  average_excess_return_pct?: number | null;
}

export interface ResearchEventPhaseTimelineRow {
  research_event_id: string;
  event_date: string;
  theme_score?: number | null;
  theme_stage?: string | null;
  previous_event_date?: string | null;
  previous_theme_score?: number | null;
  previous_theme_stage?: string | null;
  days_since_previous?: number | null;
  score_delta?: number | null;
  score_direction: string;
  stage_transition_code: string;
  stage_transition_label: string;
  post_transition_outcome?: {
    status?: string | null;
    horizon_days?: number | null;
    excess_return_pct?: number | null;
  } | null;
}

export interface ResearchEventPhaseSummary {
  quality_status: string;
  code: string;
  label: string;
  reason: string;
  observed_event_count: number;
  comparable_event_count: number;
  transition_count: number;
  transition_counts: Record<string, number>;
  stage_path: string[];
  score_start?: number | null;
  score_end?: number | null;
  score_delta?: number | null;
  score_direction: string;
  post_transition_outcome: {
    event_count: number;
    settled_event_count: number;
    coverage_pct: number;
    average_excess_return_pct?: number | null;
    win_rate_pct?: number | null;
  };
}

export interface ResearchEventComparisonGroup {
  key: string;
  domain_id: string;
  theme_id: string;
  theme_name: string;
  event_count: number;
  repeatability: ResearchEventComparisonJudgment;
  driver_pattern: {
    code: string;
    label: string;
    reason: string;
    average_concentration_pct?: number | null;
  };
  phase_summary: ResearchEventPhaseSummary;
  phase_timeline: ResearchEventPhaseTimelineRow[];
  horizon_summary: Record<string, ResearchEventComparisonHorizon>;
  events: ResearchEventComparisonEvent[];
}

export interface ResearchEventComparisonData {
  comparison_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    chain_node_id?: string | null;
    action_label?: string | null;
    recognition_mode?: string | null;
    decision_chain_status?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    limit: number;
  };
  horizons: number[];
  event_count: number;
  group_count: number;
  groups: ResearchEventComparisonGroup[];
  calculated_at?: string;
}

export interface ResearchStabilityEventHighlight {
  research_event_id: string;
  event_date: string;
  theme_id?: string | null;
  theme_name?: string | null;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
}

export interface ResearchStabilityUncertaintySummary {
  version: string;
  read_only?: boolean;
  future_data_used?: boolean;
  metric: string;
  horizon_days?: number | null;
  sample_count: number;
  mean_excess_return_pct?: number | null;
  median_excess_return_pct?: number | null;
  stddev_excess_return_pct?: number | null;
  standard_error_pct?: number | null;
  interval_method?: string | null;
  interval_lower_pct?: number | null;
  interval_upper_pct?: number | null;
  interval_crosses_zero?: boolean | null;
  direction: string;
  direction_label: string;
  status: string;
  label: string;
  minimum_observation_events: number;
  minimum_reference_events: number;
  reason: string;
  quality_policy?: string | null;
}

export interface ResearchStabilityHorizonSummary {
  event_count: number;
  settled_event_count: number;
  coverage_pct: number;
  benchmark_compared_event_count: number;
  average_basket_return_pct?: number | null;
  median_basket_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  median_excess_return_pct?: number | null;
  return_stddev_pct?: number | null;
  excess_stddev_pct?: number | null;
  excess_return_distribution: Array<{
    label: string;
    count: number;
    share_pct: number;
  }>;
  min_excess_return_pct?: number | null;
  max_excess_return_pct?: number | null;
  positive_return_event_count: number;
  positive_return_rate_pct?: number | null;
  outperformed_event_count: number;
  benchmark_win_rate_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  cost_sensitivity?: ResearchCostSensitivity | null;
  conclusion_robustness?: ResearchStabilityConclusionRobustness | null;
  uncertainty_summary?: ResearchStabilityUncertaintySummary | null;
  best_event?: ResearchStabilityEventHighlight | null;
  worst_event?: ResearchStabilityEventHighlight | null;
  status: string;
  label: string;
  quality_status: string;
}

export interface ResearchStatisticalInferenceHorizon {
  version: string;
  read_only?: boolean;
  future_data_used?: boolean;
  horizon_days: number;
  hypothesis: string;
  alternative: string;
  metric: string;
  sample_count: number;
  sample_event_ids: string[];
  sample_origin: string;
  sample_origin_counts: Record<string, number>;
  mean_excess_return_pct?: number | null;
  stddev_excess_return_pct?: number | null;
  standard_error_pct?: number | null;
  t_statistic?: number | null;
  p_value_two_sided?: number | null;
  p_value_holm?: number | null;
  wilcoxon_p_value_two_sided?: number | null;
  alpha: number;
  confidence_interval_lower_pct?: number | null;
  confidence_interval_upper_pct?: number | null;
  confidence_interval_crosses_zero?: boolean | null;
  status: string;
  label: string;
  significance_status: string;
  significance_label: string;
  minimum_test_events: number;
  minimum_reference_events: number;
  reason: string;
  quality_policy?: string | null;
}

export interface ResearchStatisticalInference {
  version: string;
  read_only?: boolean;
  future_data_used?: boolean;
  as_of_date?: string | null;
  method: string;
  robustness_method: string;
  multiple_testing_correction: {
    method: string;
    alpha: number;
    family: string[];
  };
  horizons: Record<string, ResearchStatisticalInferenceHorizon>;
  quality_policy?: string | null;
}

export interface ResearchStabilityConclusionRobustnessScenario {
  scenario_id?: string | null;
  slippage_bps_per_side?: number | null;
  total_cost_bps?: number | null;
  event_count: number;
  comparable_event_count: number;
  unavailable_net_excess_event_count: number;
  positive_net_excess_event_count: number;
  negative_net_excess_event_count: number;
  neutral_net_excess_event_count: number;
  positive_net_excess_rate_pct?: number | null;
  negative_net_excess_rate_pct?: number | null;
}

export interface ResearchStabilityConclusionRobustness {
  version: string;
  read_only?: boolean;
  status: string;
  label: string;
  reason: string;
  horizon_days: number;
  event_count: number;
  settled_event_count: number;
  available_event_count: number;
  robust_event_count: number;
  sensitive_event_count: number;
  neutral_event_count: number;
  robust_rate_pct?: number | null;
  cost_sensitive_rate_pct?: number | null;
  scenarios: ResearchStabilityConclusionRobustnessScenario[];
  quality_policy?: string | null;
}

export interface ResearchStabilityGroup {
  key: string;
  domain_id: string;
  theme_id: string;
  theme_name: string;
  event_count: number;
  status: string;
  horizons: Record<string, ResearchStabilityHorizonSummary>;
  events: ResearchEventComparisonEvent[];
}

export interface ResearchStabilitySummary {
  stability_version: string;
  filters: {
    domain_id?: string | null;
    theme_id?: string | null;
    chain_node_id?: string | null;
    action_label?: string | null;
    recognition_mode?: string | null;
    decision_chain_status?: string | null;
    start_date?: string | null;
    end_date?: string | null;
    as_of_date?: string | null;
    sample_origin?: string | null;
    limit: number;
  };
  sample_policy?: {
    version: string;
    included_origin: string;
    excluded_origins: string[];
    excluded_event_count: number;
    description: string;
  };
  status: string;
  label: string;
  reason: string;
  event_count: number;
  complete_event_count: number;
  group_count: number;
  minimum_observation_events: number;
  minimum_strong_events: number;
  horizons: number[];
  horizon_summary: Record<string, ResearchStabilityHorizonSummary>;
  statistical_inference?: ResearchStatisticalInference | null;
  decision_chain_coverage: ResearchDecisionChainCoverage;
  conclusion_readiness: ResearchConclusionReadiness;
  groups: ResearchStabilityGroup[];
  calculated_at?: string;
}

export interface DailyBriefMarketEnvironment {
  snapshot_id: string;
  trade_date: string;
  total_score: number;
  regime_label: string;
  quality_status: string;
  confidence?: number | null;
}

export interface DailyBriefMarketBreadth {
  trade_date: string;
  amount?: number | null;
  amount_unit?: string | null;
  up_count?: number | null;
  down_count?: number | null;
  limit_up_count?: number | null;
  limit_down_count?: number | null;
  broken_board_count?: number | null;
  total_stock_count?: number | null;
  source_id: string;
  quality_status: string;
}

export interface DailyBriefThemeResearchFeedbackHorizon {
  status: string;
  event_count: number;
  settled_event_count: number;
  coverage_pct?: number | null;
  average_excess_return_pct?: number | null;
  benchmark_win_rate_pct?: number | null;
  robustness_status?: string | null;
  robustness_label?: string | null;
}

export interface DailyBriefThemeResearchFeedback {
  version: string;
  status: string;
  label: string;
  reason: string;
  event_count: number;
  before_trade_date?: string | null;
  source_date_range: {
    min_event_date?: string | null;
    max_event_date?: string | null;
  };
  horizons: Record<string, DailyBriefThemeResearchFeedbackHorizon>;
  policy: {
    read_only?: boolean;
    future_data_used?: boolean;
    source_version?: string;
    disclaimer?: string;
  };
}

export interface DailyBriefTheme {
  domain_id: string;
  theme_id: string;
  theme_name: string;
  snapshot_date: string;
  total_score: number;
  rating?: string | null;
  scope_status: string;
  stage_label?: string | null;
  stage_score?: number | null;
  stage_date?: string | null;
  stage_changed: boolean;
  research_feedback?: DailyBriefThemeResearchFeedback;
}

export interface DailyBriefOpportunity {
  domain_id: string;
  node_id: string;
  node_name: string;
  layer?: number | null;
  layer_name?: string | null;
  snapshot_date: string;
  total_score: number;
  rating?: string | null;
  quality_status: string;
  scope_status: string;
}

export interface DailyBriefSignal {
  snapshot_id: string;
  stock_code: string;
  stock_name?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  snapshot_date: string;
  total_score: number;
  action_label: string;
  action_reason?: string | null;
  quality_status?: string | null;
  scope_status: string;
}

export interface DailyBriefThemeChange {
  domain_id?: string | null;
  theme_id: string;
  theme_name: string;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
  stage_label?: string | null;
  previous_stage_label?: string | null;
}

export interface DailyBriefOpportunityChange {
  domain_id?: string | null;
  node_id: string;
  node_name: string;
  layer_name?: string | null;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
}

export interface DailyBriefSignalChange {
  snapshot_id?: string | null;
  stock_code: string;
  stock_name?: string | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  snapshot_date?: string | null;
  total_score: number;
  previous_score?: number | null;
  score_delta?: number | null;
  action_label: string;
  previous_action_label?: string | null;
  action_reason?: string | null;
}

export interface DailyBriefCatalyst {
  event_id: string;
  news_id: string;
  event_date: string;
  event_time?: string | null;
  event_type: string;
  direction: string;
  impact_scope: string;
  impact_score: number;
  freshness_score?: number | null;
  confidence?: number | null;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  stock_code?: string | null;
  stock_name?: string | null;
  title: string;
  summary?: string | null;
  source?: string | null;
  source_id: string;
  quality_status: string;
}

export interface DailyBriefComparison {
  status: 'comparable' | 'unavailable' | 'partial' | string;
  previous_trade_date?: string | null;
  unavailable_reason?: string | null;
  theme_changes: {
    new: DailyBriefThemeChange[];
    removed: DailyBriefThemeChange[];
    score_up: DailyBriefThemeChange[];
    score_down: DailyBriefThemeChange[];
    stage_changed: DailyBriefThemeChange[];
  };
  opportunity_changes: {
    new: DailyBriefOpportunityChange[];
    removed: DailyBriefOpportunityChange[];
    score_up: DailyBriefOpportunityChange[];
    score_down: DailyBriefOpportunityChange[];
  };
  signal_changes: {
    new: DailyBriefSignalChange[];
    exited: DailyBriefSignalChange[];
    upgraded: DailyBriefSignalChange[];
    downgraded: DailyBriefSignalChange[];
  };
  catalysts: DailyBriefCatalyst[];
}

export interface DailyBriefReviewHintMetric {
  horizon_days: number;
  review_count: number;
  settled_count: number;
  coverage_pct?: number | null;
  average_forward_return_pct?: number | null;
  average_excess_return_pct?: number | null;
  average_max_drawdown_pct?: number | null;
  benchmark_compared_count: number;
  benchmark_win_rate_pct?: number | null;
}

export interface DailyBriefReviewHint {
  status: 'observed' | 'insufficient' | 'no_current_signal' | string;
  scope: {
    domain_id?: string | null;
    theme_ids: string[];
    action_labels: string[];
    before_trade_date: string;
  };
  primary_context: {
    domain_id?: string | null;
    theme_id?: string | null;
    action_label?: string | null;
  };
  review_row_count: number;
  settled_count: number;
  source_date_range: {
    min_snapshot_date?: string | null;
    max_snapshot_date?: string | null;
  };
  horizon_metrics: DailyBriefReviewHintMetric[];
}

export interface DailyBriefExplanationDriver {
  driver_id: string;
  label: string;
  direction: 'positive' | 'neutral' | 'negative' | 'risk' | string;
  value?: number | null;
  value_label?: string | null;
  source_table: string;
  source_date?: string | null;
  evidence_refs?: Array<{
    source_table?: string | null;
    source_id?: string | null;
    source_date?: string | null;
    fields?: Record<string, unknown>;
  }>;
  fact_score_summary?: FactScoreSummary | null;
  target?: {
    type: string;
    id?: string | null;
    domain_id?: string | null;
  };
  rationale: string;
}

export interface DailyBriefExplanationAction {
  action_id: string;
  label: string;
  target_type: string;
  target_id?: string | null;
  rationale: string;
}

export interface DailyBriefExplanation {
  explanation_version: string;
  trade_date: string;
  status: string;
  verdict: {
    code: 'watch' | 'selective' | 'quiet' | 'blocked' | string;
    label: string;
    severity: 'positive' | 'neutral' | 'negative' | 'blocking' | string;
  };
  summary: string;
  drivers: DailyBriefExplanationDriver[];
  actions: DailyBriefExplanationAction[];
  risk_notes: DailyBriefRiskFlag[];
  source_tables: string[];
}

export interface DailyBriefRiskFlag {
  code: string;
  label: string;
  severity: 'blocking' | 'warning' | string;
}

export interface DailyBriefResearchEvent {
  research_event_id: string;
  event_time: string;
  event_type: string;
  domain_id?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  status: string;
  scope_status: string;
  metadata: Record<string, unknown>;
  observation_status?: string;
  observation_points?: ResearchObservationPoint[];
  observation_policy?: Record<string, unknown>;
  review_summary?: ResearchEventReviewSummary;
}

export interface DailyBriefFollowUpObservation {
  research_event_id: string;
  event_date: string;
  domain_id?: string | null;
  theme_id?: string | null;
  theme_name: string;
  horizon_days: number;
  status: 'positive' | 'negative' | 'neutral' | 'insufficient' | string;
  quality_status?: string | null;
  label: string;
  reason: string;
  observed: {
    settled_case_count: number;
    average_excess_return_pct?: number | null;
    win_rate_pct?: number | null;
    source_event_ids: string[];
  };
}

export interface DailyBriefFollowUpObservations {
  version: string;
  status: string;
  as_of_date: string;
  event_count: number;
  point_count: number;
  available_point_count: number;
  rows: DailyBriefFollowUpObservation[];
  policy: {
    read_only?: boolean;
    future_data_used?: boolean;
    settlement_cutoff?: string;
    disclaimer?: string;
  };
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

export interface DailyResearchBrief {
  brief_version: string;
  text_observation_cutoff: string;
  version_contract?: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  trade_date: string;
  generated_at: string;
  status: 'passed' | 'partial' | 'blocked' | string;
  domain_id?: string | null;
  market: {
    quality_status: string;
    environment: DailyBriefMarketEnvironment | null;
    breadth: DailyBriefMarketBreadth | null;
    sector_observations?: Array<{
      system: string;
      board_code: string;
      name: string | null;
      publication_id: number;
      trade_date: string;
      pct_change: number | null;
      directory_pct_change: number | null;
      observed_member_count: number;
      matched_member_count: number | null;
      unmatched_member_count: number | null;
      expected_member_count: number | null;
      member_ranking_ready: boolean;
    }> | null;
    sector_observations_status?: 'observed' | 'empty' | 'unavailable' | string | null;
    sector_observations_unavailable_reason?: string | null;
    qdc_watermarks?: Record<string, {
      platform_updated_at?: string | null;
      source_min_day?: string | null;
      source_max_day?: string | null;
      publication_id?: number | null;
    }> | null;
  };
  domain: {
    domain_id?: string | null;
    theme_count: number;
    opportunity_count: number;
    signal_count: number;
    research_event_count: number;
    action_counts: Record<string, number>;
    text_impact: BriefStandardImpacts;
    top_themes: DailyBriefTheme[];
    top_opportunities: DailyBriefOpportunity[];
  };
  overseas_context?: {
    status: 'available' | 'no_mapping' | 'not_requested' | string;
    item_count: number;
    latest_observation_date?: string | null;
    items: Array<{
      link_id: string;
      series_id: string;
      series_name?: string | null;
      source_id?: string | null;
      observation_date: string;
      relation_type: string;
      mapping_rule_id: string;
      confidence?: number | null;
      quality_status?: string | null;
      rationale?: string | null;
      metrics: Record<string, unknown>;
    }>;
    policy: {
      source_calendar: string;
      formal_score_impact: boolean;
      action_signal_impact: boolean;
      llm_calls: number;
    };
  };
  priority_signals: DailyBriefSignal[];
  comparison: DailyBriefComparison;
  review_hint: DailyBriefReviewHint;
  theme_review_contexts?: Record<string, ThemeReviewContext>;
  explanation: DailyBriefExplanation;
  research_events: DailyBriefResearchEvent[];
  follow_up_observations: DailyBriefFollowUpObservations;
  risk_flags: DailyBriefRiskFlag[];
  writes_performed: boolean;
  source_tables: string[];
}

export interface DailyBriefComment {
  comment_version: string;
  status: 'success' | 'error' | string;
  trade_date: string;
  domain_id?: string | null;
  content?: string;
  sections?: {
    结论?: string;
    主要驱动?: string;
    风险与数据缺口?: string;
    后续观察?: string;
  };
  caption?: string;
  model?: string;
  key_slot?: string;
  selection_reason?: string;
  fallback_used?: boolean;
  input_quality_status: string;
  source_tables: string[];
  source_dates: Record<string, string | null>;
  persisted_at?: string;
  cache_source?: 'database' | string;
}

export interface CreateThemeResearchPayload {
  stock_limit?: number;
  weight_mode?: 'equal';
  event_time?: string | null;
  user_note?: string | null;
  benchmark_symbol?: string | null;
  benchmark_name?: string | null;
  universe_snapshot_id?: string | null;
  horizons?: number[];
  source_context?: Record<string, unknown>;
}

export interface ResearchEventPreview {
  preview_version: string;
  event: {
    research_event_id: string;
    event_type: string;
    event_time: string;
    event_date: string;
    domain_id: string;
    theme_id: string;
    theme_name: string;
    benchmark_symbol?: string | null;
    benchmark_name?: string | null;
  };
  theme: {
    theme_id: string;
    theme_name: string;
    total_score?: number | null;
    rating?: string | null;
    stage_label?: string | null;
    stage_score?: number | null;
    mainline_score?: Record<string, unknown> | null;
    industrial_logic_score?: Record<string, unknown> | null;
    market_confirmation_score?: Record<string, unknown> | null;
  };
  basket: ResearchBasketStock[];
  universe_scope: UniverseScope;
  idempotency_key: string;
  already_exists: boolean;
  existing_research_event_id?: string | null;
  policy: {
    read_only: boolean;
    writes_performed: boolean;
    returns_calculated: boolean;
    weight_mode: string;
    stock_limit: number;
    source_type: string;
  };
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: 'no-store' });
  if (!response.ok) {
    throw new Error(`${url} failed: ${response.status}`);
  }
  return response.json();
}

async function postJson<T>(url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method: 'POST' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(url, init);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status}${detail ? ` · ${detail.slice(0, 500)}` : ''}`);
  }
  return response.json();
}

export function fetchHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>('/api/v2/health');
}

export function fetchLatestAudit(): Promise<AuditLatestResponse> {
  return getJson<AuditLatestResponse>('/api/v2/data-sources/audit/latest');
}

export function fetchSourceCapabilities(): Promise<ApiResponse<SourceCapabilityMatrix>> {
  return getJson<ApiResponse<SourceCapabilityMatrix>>('/api/v2/data-sources/capabilities');
}

export function runDataSourceAudit(mode: AuditMode): Promise<AuditRunResponse> {
  return postJson<AuditRunResponse>(`/api/v2/data-sources/audit/run?mode=${mode}`);
}

export function createAuditJob(mode: AuditMode): Promise<AuditJobResponse> {
  return postJson<AuditJobResponse>(`/api/v2/data-sources/audit/jobs?mode=${mode}`);
}

export function fetchLatestAuditJob(): Promise<AuditJobResponse> {
  return getJson<AuditJobResponse>('/api/v2/data-sources/audit/jobs/latest');
}

export function runFullMarketSectorAudit(params: {
  tradeDates: string[];
  sampleSectorLimit?: number;
  sampleMemberLimit?: number;
}): Promise<ApiResponse<FullMarketSectorAuditReport>> {
  return postJson<ApiResponse<FullMarketSectorAuditReport>>('/api/v2/universe/sectors/full-audit', {
    trade_dates: params.tradeDates,
    sample_sector_limit: params.sampleSectorLimit ?? 3,
    sample_member_limit: params.sampleMemberLimit ?? 10,
  });
}

export function auditChoiceSectorMembership(params: {
  sectorType: 'concept' | 'industry';
  sectorCode: string;
  sectorName?: string;
  asOfDate: string;
  sampleLimit?: number;
}): Promise<ApiResponse<ChoiceSectorAuditResult>> {
  return postJson<ApiResponse<ChoiceSectorAuditResult>>('/api/v2/universe/sectors/source-audit', {
    source_id: 'choice/sector',
    sector_type: params.sectorType,
    sector_code: params.sectorCode,
    sector_name: params.sectorName ?? null,
    as_of_date: params.asOfDate,
    sample_limit: params.sampleLimit ?? 10,
  });
}

export function fetchChoiceSectorCatalogRecord(params: {
  sectorType: 'concept' | 'industry';
  sectorCode: string;
}): Promise<ApiResponse<{ sector: ChoiceSectorCatalogRecord | null }>> {
  const query = new URLSearchParams({
    sector_type: params.sectorType,
    sector_code: params.sectorCode,
  });
  return getJson<ApiResponse<{ sector: ChoiceSectorCatalogRecord | null }>>(`/api/v2/universe/sectors/choice-catalog?${query.toString()}`);
}

export function fetchChoiceSourceBoundaries(): Promise<ApiResponse<{ source_id: string; taxonomy: string; boundaries: ChoiceSourceBoundary[] }>> {
  return getJson<ApiResponse<{ source_id: string; taxonomy: string; boundaries: ChoiceSourceBoundary[] }>>('/api/v2/universe/sectors/choice-industry-boundaries');
}

export function fetchFullMarketSectorCoverage(asOfDate?: string): Promise<ApiResponse<FullMarketSectorCoverage>> {
  const query = asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : '';
  return getJson<ApiResponse<FullMarketSectorCoverage>>(`/api/v2/universe/sectors/quality/overview${query}`);
}

export function fetchSystemSectorDailyQuality(params: {
  tradeDate?: string;
  sectorSourceId?: 'choice/sector';
} = {}): Promise<ApiResponse<SystemSectorDailyQuality>> {
  const query = new URLSearchParams();
  if (params.tradeDate) query.set('trade_date', params.tradeDate);
  if (params.sectorSourceId) query.set('sector_source_id', params.sectorSourceId);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return getJson<ApiResponse<SystemSectorDailyQuality>>(`/api/v2/history/quality/sector-daily/system${suffix}`);
}

export function fetchSectorTaxonomyCrosswalk(): Promise<ApiResponse<SectorTaxonomyCrosswalkOverview>> {
  return getJson<ApiResponse<SectorTaxonomyCrosswalkOverview>>('/api/v2/universe/sectors/crosswalk');
}

export function backfillFullMarketSectorCatalog(confirmWrite = false): Promise<ApiResponse<Record<string, unknown>>> {
  return postJson<ApiResponse<Record<string, unknown>>>('/api/v2/universe/sectors/catalog/backfill', {
    confirm_write: confirmWrite,
  });
}

export function createSectorMembershipBulkJob(params: {
  asOfDate: string;
  sectorTypes: string[];
  sectorLimit: number;
  sectorOffset: number;
  batchSize: number;
  confirmWrite: boolean;
}): Promise<ApiResponse<{ job: SectorMembershipBulkJob }>> {
  return postJson<ApiResponse<{ job: SectorMembershipBulkJob }>>('/api/v2/universe/sectors/membership-bulk/jobs', {
    as_of_date: params.asOfDate,
    sector_types: params.sectorTypes,
    sector_limit: params.sectorLimit,
    sector_offset: params.sectorOffset,
    batch_size: params.batchSize,
    confirm_write: params.confirmWrite,
  });
}

export function runSectorMembershipBulkJob(jobId: string): Promise<ApiResponse<{ job: SectorMembershipBulkJob; status: string }>> {
  return postJson<ApiResponse<{ job: SectorMembershipBulkJob; status: string }>>(`/api/v2/universe/sectors/membership-bulk/jobs/${encodeURIComponent(jobId)}/run`);
}

export function fetchSectorMembershipBulkJobs(limit = 20): Promise<ApiResponse<{ jobs: SectorMembershipBulkJob[] }>> {
  return getJson<ApiResponse<{ jobs: SectorMembershipBulkJob[] }>>(`/api/v2/universe/sectors/membership-bulk/jobs?limit=${limit}`);
}

export function fetchSectorMembershipBulkJob(jobId: string): Promise<ApiResponse<{ job: SectorMembershipBulkJob }>> {
  return getJson<ApiResponse<{ job: SectorMembershipBulkJob }>>(`/api/v2/universe/sectors/membership-bulk/jobs/${encodeURIComponent(jobId)}`);
}

export function fetchSectorMembershipBulkItems(jobId: string, status?: string): Promise<ApiResponse<{ items: SectorMembershipBulkItem[] }>> {
  const query = status ? `?limit=100&status=${encodeURIComponent(status)}` : '?limit=100';
  return getJson<ApiResponse<{ items: SectorMembershipBulkItem[] }>>(`/api/v2/universe/sectors/membership-bulk/jobs/${encodeURIComponent(jobId)}/items${query}`);
}

export function fetchHistoryQualityOverview(): Promise<ApiResponse<HistoryQualityOverview>> {
  return getJson<ApiResponse<HistoryQualityOverview>>('/api/v2/history/quality/overview');
}

export function investigateDataExceptionCase(caseId: string): Promise<ApiResponse<DataExceptionInvestigationResult>> {
  return postJson<ApiResponse<DataExceptionInvestigationResult>>(
    '/api/v2/history/quality/exceptions/' + encodeURIComponent(caseId) + '/investigate',
  );
}

export function refreshHistoryTradeCalendar(params: {
  startDate?: string;
  endDate?: string;
  market?: string;
} = {}): Promise<ApiResponse<Record<string, unknown>>> {
  return postJson<ApiResponse<Record<string, unknown>>>('/api/v2/history/trade-calendar/refresh', {
    market: params.market ?? 'CN_A_SHARE',
    start_date: params.startDate ?? null,
    end_date: params.endDate ?? null,
  });
}

export function fetchHistoryQualityCoverage(params: {
  startDate?: string;
  endDate?: string;
  market?: string;
} = {}): Promise<ApiResponse<HistoryQualityCoverage>> {
  const query = new URLSearchParams();
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.market) query.set('market', params.market);
  const suffix = query.toString() ? '?' + query.toString() : '';
  return getJson<ApiResponse<HistoryQualityCoverage>>('/api/v2/history/quality/coverage' + suffix);
}

export function fetchMarketContextQuality(params: {
  startDate?: string;
  endDate?: string;
  market?: string;
} = {}): Promise<ApiResponse<MarketContextQuality>> {
  const query = new URLSearchParams();
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.market) query.set('market', params.market);
  const suffix = query.toString() ? '?' + query.toString() : '';
  return getJson<ApiResponse<MarketContextQuality>>('/api/v2/history/quality/market-context' + suffix);
}

export function fetchMarketContextAuditJobs(limit = 20): Promise<ApiResponse<{ jobs: MarketContextAuditJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: MarketContextAuditJob[]; count: number }>>(
    '/api/v2/history/quality/market-context/jobs?limit=' + encodeURIComponent(String(limit)),
  );
}

export function createMarketContextAuditJob(payload: {
  startDate?: string | null;
  endDate?: string | null;
  market?: string;
}): Promise<ApiResponse<MarketContextAuditJob>> {
  return postJson<ApiResponse<MarketContextAuditJob>>('/api/v2/history/quality/market-context/jobs', {
    start_date: payload.startDate ?? null,
    end_date: payload.endDate ?? null,
    market: payload.market ?? 'CN_A_SHARE',
  });
}

export function rerunMarketContextAuditJob(jobId: string): Promise<ApiResponse<MarketContextAuditJob>> {
  return postJson<ApiResponse<MarketContextAuditJob>>(
    '/api/v2/history/quality/market-context/jobs/' + encodeURIComponent(jobId) + '/run',
  );
}

export function fetchMarketContextRepairJobs(limit = 20): Promise<ApiResponse<{ jobs: MarketContextRepairJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: MarketContextRepairJob[]; count: number }>>(
    '/api/v2/history/quality/market-context/repairs?limit=' + encodeURIComponent(String(limit)),
  );
}

export function createMarketContextRepairJob(payload: {
  startDate: string;
  endDate: string;
  market?: string;
}): Promise<ApiResponse<MarketContextRepairJob>> {
  return postJson<ApiResponse<MarketContextRepairJob>>('/api/v2/history/quality/market-context/repairs', {
    start_date: payload.startDate,
    end_date: payload.endDate,
    market: payload.market ?? 'CN_A_SHARE',
    confirm_write: true,
  });
}

export function rerunMarketContextRepairJob(jobId: string): Promise<ApiResponse<MarketContextRepairJob>> {
  return postJson<ApiResponse<MarketContextRepairJob>>(
    '/api/v2/history/quality/market-context/repairs/' + encodeURIComponent(jobId) + '/run',
  );
}

export function fetchMarketContextSourceProbeCandidates(): Promise<ApiResponse<{ candidates: MarketContextSourceProbeCandidate[] }>> {
  return getJson<ApiResponse<{ candidates: MarketContextSourceProbeCandidate[] }>>(
    '/api/v2/history/quality/market-context/source-probes/candidates',
  );
}

export function fetchMarketContextSourceProbeJobs(limit = 20): Promise<ApiResponse<{ jobs: MarketContextSourceProbeJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: MarketContextSourceProbeJob[]; count: number }>>(
    '/api/v2/history/quality/market-context/source-probes?limit=' + encodeURIComponent(String(limit)),
  );
}

export function createMarketContextSourceProbeJob(payload: {
  startDate: string;
  endDate: string;
  market?: string;
  candidateIds?: string[];
  symbols?: string[];
  maxDates?: number;
}): Promise<ApiResponse<MarketContextSourceProbeJob>> {
  return postJson<ApiResponse<MarketContextSourceProbeJob>>('/api/v2/history/quality/market-context/source-probes', {
    start_date: payload.startDate,
    end_date: payload.endDate,
    market: payload.market ?? 'CN_A_SHARE',
    candidate_ids: payload.candidateIds ?? [],
    symbols: payload.symbols ?? [],
    max_dates: payload.maxDates ?? 31,
  });
}

export function rerunMarketContextSourceProbeJob(jobId: string): Promise<ApiResponse<MarketContextSourceProbeJob>> {
  return postJson<ApiResponse<MarketContextSourceProbeJob>>(
    '/api/v2/history/quality/market-context/source-probes/' + encodeURIComponent(jobId) + '/run',
  );
}

export function fetchMarketContextSourceBaselines(limit = 20): Promise<ApiResponse<{ baselines: MarketContextSourceBaseline[] }>> {
  return getJson<ApiResponse<{ baselines: MarketContextSourceBaseline[] }>>(
    '/api/v2/history/quality/market-context/source-baselines?limit=' + encodeURIComponent(String(limit)),
  );
}

export function approveMarketContextSourceBaselines(payload: {
  jobId: string;
  selections: Array<{ category: string; primarySourceId: string }>;
  approvedBy?: string;
}): Promise<ApiResponse<{ baseline_version: string; scope: string; source_probe_job_id: string; status: string; expected_date_count: number; read_only_evidence: boolean; writes_to_fact_tables: boolean; baselines: MarketContextSourceBaseline[] }>> {
  return postJson<ApiResponse<{ baseline_version: string; scope: string; source_probe_job_id: string; status: string; expected_date_count: number; read_only_evidence: boolean; writes_to_fact_tables: boolean; baselines: MarketContextSourceBaseline[] }>>(
    '/api/v2/history/quality/market-context/source-baselines',
    {
      job_id: payload.jobId,
      approved_by: payload.approvedBy ?? 'user',
      selections: payload.selections.map((item) => ({
        category: item.category,
        primary_source_id: item.primarySourceId,
      })),
    },
  );
}

export function fetchWriteMarketBreadth(payload: {
  tradeDate: string;
  sourceId?: string;
  confirmWrite?: boolean;
  enforceBaseline?: boolean;
}): Promise<ApiResponse<Record<string, unknown>>> {
  return postJson<ApiResponse<Record<string, unknown>>>('/api/v2/history/market-breadth/fetch-write', {
    trade_date: payload.tradeDate,
    source_id: payload.sourceId ?? 'derived/stock_daily_v2',
    confirm_write: payload.confirmWrite ?? false,
    enforce_baseline: payload.enforceBaseline ?? true,
  });
}

export function fetchUniverseCoverage(params: {
  startDate?: string;
  endDate?: string;
  market?: string;
} = {}): Promise<ApiResponse<UniverseCoverage>> {
  const query = new URLSearchParams();
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.market) query.set('market', params.market);
  const suffix = query.toString() ? '?' + query.toString() : '';
  return getJson<ApiResponse<UniverseCoverage>>('/api/v2/universe/coverage' + suffix);
}

export function fetchUniverseScope(snapshotId?: string): Promise<ApiResponse<UniverseScope>> {
  const suffix = snapshotId ? '?snapshot_id=' + encodeURIComponent(snapshotId) : '';
  return getJson<ApiResponse<UniverseScope>>('/api/v2/universe/scope' + suffix);
}

export function fetchBacktestReadiness(
  snapshotId?: string,
  endDate?: string,
  valuationPolicy?: string,
  entryDate?: string,
  symbols?: string[],
): Promise<ApiResponse<BacktestReadiness>> {
  const params = new URLSearchParams();
  if (snapshotId) params.set('universe_snapshot_id', snapshotId);
  if (entryDate) params.set('entry_date', entryDate);
  if (endDate) params.set('end_date', endDate);
  if (valuationPolicy) params.set('valuation_policy', valuationPolicy);
  if (symbols && symbols.length > 0) {
    symbols.forEach((sym) => params.append('symbols', sym));
  }
  const suffix = params.toString() ? '?' + params.toString() : '';
  return getJson<ApiResponse<BacktestReadiness>>('/api/v2/backtests/readiness' + suffix);
}

export function fetchBacktestBenchmarkCoverage(params: {
  benchmarkCode?: string;
  startDate: string;
  endDate: string;
  calendarMarket?: string;
}): Promise<ApiResponse<BacktestBenchmarkCoverage>> {
  const query = new URLSearchParams();
  query.set('benchmark_code', params.benchmarkCode || '000300.XSHG');
  query.set('start_date', params.startDate);
  query.set('end_date', params.endDate);
  query.set('calendar_market', params.calendarMarket || 'CN_A_SHARE');
  return getJson<ApiResponse<BacktestBenchmarkCoverage>>('/api/v2/backtests/benchmarks/coverage?' + query.toString());
}

export function fetchBacktestLimitFactCoverage(params: {
  startDate: string;
  endDate: string;
}): Promise<ApiResponse<BacktestLimitFactCoverage>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  return getJson<ApiResponse<BacktestLimitFactCoverage>>('/api/v2/backtests/execution-facts/limits/coverage?' + query.toString());
}

export function refreshBacktestLimitFacts(params: {
  startDate: string;
  endDate: string;
}): Promise<ApiResponse<BacktestLimitFactRefreshResult>> {
  return postJson<ApiResponse<BacktestLimitFactRefreshResult>>(
    '/api/v2/backtests/execution-facts/limits/refresh',
    { start_date: params.startDate, end_date: params.endDate },
  );
}

export function fetchBacktestOrderFacts(runId: string): Promise<ApiResponse<BacktestOrderFactCollection>> {
  return getJson<ApiResponse<BacktestOrderFactCollection>>(
    '/api/v2/backtests/static/' + encodeURIComponent(runId) + '/execution-facts/orders',
  );
}

export function writeBacktestOrderFacts(runId: string, payload: {
  source_id: string;
  records: Array<Record<string, unknown>>;
  data_version?: string;
  quality_status?: string;
  fetched_at?: string | null;
}): Promise<ApiResponse<Record<string, unknown>>> {
  return postJson<ApiResponse<Record<string, unknown>>>(
    '/api/v2/backtests/static/' + encodeURIComponent(runId) + '/execution-facts/orders',
    payload,
  );
}

export function evaluateBacktestOrderFacts(runId: string): Promise<ApiResponse<BacktestRun>> {
  return postJson<ApiResponse<BacktestRun>>(
    '/api/v2/backtests/static/' + encodeURIComponent(runId) + '/execution-facts/orders/evaluate',
    {},
  );
}

export function fetchBacktestOrderSourceProbe(): Promise<ApiResponse<BacktestOrderSourceProbe>> {
  return getJson<ApiResponse<BacktestOrderSourceProbe>>('/api/v2/backtests/execution-facts/orders/source-probe');
}

export function executeStaticBacktest(payload: {
  universe_snapshot_id?: string | null;
  entry_date?: string | null;
  end_date?: string | null;
  valuation_policy?: string;
  pricing_mode?: 'hfq' | 'raw';
  benchmark_code?: string;
  symbols?: string[] | null;
  cost_model?: 'zero' | 'simple_bps_v1';
  buy_cost_bps?: number;
  sell_cost_bps?: number;
  slippage_bps?: number;
  execution_constraint_model?: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
}): Promise<ApiResponse<BacktestRun>> {
  return postJson<ApiResponse<BacktestRun>>('/api/v2/backtests/static', payload);
}

export function startBacktestBulkDailyBackfill(payload: {
  universe_snapshot_id: string;
  start_date?: string | null;
  end_date?: string | null;
  max_retries?: number;
}): Promise<ApiResponse<BacktestBulkDailyBackfillJob>> {
  return postJson<ApiResponse<BacktestBulkDailyBackfillJob>>('/api/v2/backtests/daily-backfill/bulk', payload);
}

export function fetchBacktestBulkDailyBackfill(jobId: string): Promise<ApiResponse<BacktestBulkDailyBackfillJob>> {
  return getJson<ApiResponse<BacktestBulkDailyBackfillJob>>('/api/v2/backtests/daily-backfill/bulk/' + encodeURIComponent(jobId));
}

export function fetchStaticBacktests(params: {
  limit?: number;
  status?: string;
  universeSnapshotId?: string;
} = {}): Promise<ApiResponse<{ runs: BacktestRunSummary[]; count: number }>> {
  const query = new URLSearchParams();
  query.set('limit', String(params.limit ?? 20));
  if (params.status !== undefined) query.set('status', params.status);
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<{ runs: BacktestRunSummary[]; count: number }>>('/api/v2/backtests/static?' + query.toString());
}

export function fetchStaticBacktest(runId: string): Promise<ApiResponse<BacktestRun>> {
  return getJson<ApiResponse<BacktestRun>>('/api/v2/backtests/static/' + encodeURIComponent(runId));
}

export function fetchBacktestAnalytics(runId: string): Promise<ApiResponse<BacktestAnalytics>> {
  return getJson<ApiResponse<BacktestAnalytics>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/analytics');
}

export function fetchBacktestIndustryAttribution(runId: string, level = 'l3'): Promise<ApiResponse<BacktestIndustryAttribution>> {
  const query = new URLSearchParams({ level });
  return getJson<ApiResponse<BacktestIndustryAttribution>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/industry-attribution?' + query.toString());
}

export function fetchBacktestIndustryCurve(runId: string, level = 'l3', mode = 'strict'): Promise<ApiResponse<BacktestIndustryCurve>> {
  const query = new URLSearchParams({ level, mode });
  return getJson<ApiResponse<BacktestIndustryCurve>>('/api/v2/backtests/static/' + encodeURIComponent(runId) + '/industry-curve?' + query.toString());
}

export function fetchUniverseMarketMetric(snapshotId?: string): Promise<ApiResponse<UniverseMarketMetric>> {
  const suffix = snapshotId ? '?universe_snapshot_id=' + encodeURIComponent(snapshotId) : '';
  return getJson<ApiResponse<UniverseMarketMetric>>('/api/v2/universe/market-metrics' + suffix);
}

export function buildUniverseMarketMetric(snapshotId: string): Promise<ApiResponse<UniverseMarketMetric>> {
  return postJson<ApiResponse<UniverseMarketMetric>>('/api/v2/universe/market-metrics/build', {
    universe_snapshot_id: snapshotId,
  });
}

export function fetchUniverseBackfillJobs(limit = 20): Promise<ApiResponse<{ jobs: UniverseBackfillJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: UniverseBackfillJob[]; count: number }>>('/api/v2/universe/snapshots/backfill?limit=' + limit);
}

export function createUniverseBackfillJob(payload: {
  startDate?: string;
  endDate?: string;
  ruleIds?: string[];
  ruleVersion?: string;
  market?: string;
  maxDates?: number;
  sourceRunId?: string;
}): Promise<ApiResponse<UniverseBackfillJob>> {
  return postJson<ApiResponse<UniverseBackfillJob>>('/api/v2/universe/snapshots/backfill', {
    start_date: payload.startDate ?? null,
    end_date: payload.endDate ?? null,
    rule_ids: payload.ruleIds ?? ['BACKTEST_A'],
    rule_version: payload.ruleVersion ?? null,
    market: payload.market ?? 'A_SHARE',
    max_dates: payload.maxDates ?? 20,
    source_run_id: payload.sourceRunId ?? null,
  });
}

export function resumeUniverseBackfillJob(jobId: string): Promise<ApiResponse<UniverseBackfillJob>> {
  return postJson<ApiResponse<UniverseBackfillJob>>('/api/v2/universe/snapshots/backfill/' + encodeURIComponent(jobId) + '/resume');
}

export function fetchHistoryStateBackfillJobs(limit = 20): Promise<ApiResponse<{ jobs: HistoryStateBackfillJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: HistoryStateBackfillJob[]; count: number }>>(
    '/api/v2/universe/master/history/backfill?limit=' + limit,
  );
}

export function resumeHistoryStateBackfillJob(jobId: string): Promise<ApiResponse<HistoryStateBackfillJob>> {
  return postJson<ApiResponse<HistoryStateBackfillJob>>(
    '/api/v2/universe/master/history/backfill/' + encodeURIComponent(jobId) + '/resume',
  );
}

export function fetchDailyUniverseUpdateJobs(limit = 20): Promise<ApiResponse<{ jobs: DailyUniverseUpdateJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: DailyUniverseUpdateJob[]; count: number }>>(
    '/api/v2/universe/daily-update/jobs?limit=' + limit,
  );
}

export function createDailyUniverseUpdateJob(payload: {
  asOfDate?: string;
  dryRun: boolean;
  refreshTradeCalendar?: boolean;
  refreshStockBasic?: boolean;
  materializePrices?: boolean;
  rebuildSnapshots?: boolean;
}): Promise<ApiResponse<DailyUniverseUpdateJob>> {
  return postJson<ApiResponse<DailyUniverseUpdateJob>>('/api/v2/universe/daily-update/jobs', {
    as_of_date: payload.asOfDate ?? null,
    dry_run: payload.dryRun,
    refresh_trade_calendar: payload.refreshTradeCalendar ?? true,
    refresh_stock_basic: payload.refreshStockBasic ?? true,
    materialize_prices: payload.materializePrices ?? true,
    rebuild_snapshots: payload.rebuildSnapshots ?? true,
  });
}

export function resumeDailyUniverseUpdateJob(jobId: string): Promise<ApiResponse<DailyUniverseUpdateJob>> {
  return postJson<ApiResponse<DailyUniverseUpdateJob>>(
    '/api/v2/universe/daily-update/jobs/' + encodeURIComponent(jobId) + '/resume',
  );
}

export function fetchDailyUniverseUpdateQuality(asOfDate?: string): Promise<ApiResponse<DailyUniverseUpdateQuality>> {
  const suffix = asOfDate ? '?as_of_date=' + encodeURIComponent(asOfDate) : '';
  return getJson<ApiResponse<DailyUniverseUpdateQuality>>('/api/v2/universe/daily-update/quality' + suffix);
}

export function fetchDailyUniverseQualityScanJobs(limit = 20): Promise<ApiResponse<{ jobs: DailyUniverseQualityScanJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: DailyUniverseQualityScanJob[]; count: number }>>(
    '/api/v2/universe/daily-update/quality-scans?limit=' + limit,
  );
}

export function createDailyUniverseQualityScanJob(payload: {
  startDate?: string;
  endDate?: string;
  market?: string;
  maxDates?: number;
} = {}): Promise<ApiResponse<DailyUniverseQualityScanJob>> {
  return postJson<ApiResponse<DailyUniverseQualityScanJob>>('/api/v2/universe/daily-update/quality-scans', {
    start_date: payload.startDate ?? null,
    end_date: payload.endDate ?? null,
    market: payload.market ?? 'A_SHARE',
    max_dates: payload.maxDates ?? 31,
  });
}

export function retryDailyUniverseQualityScanJob(
  jobId: string,
  payload: { dryRun?: boolean; maxDates?: number } = {},
): Promise<ApiResponse<DailyUniverseQualityScanJob>> {
  return postJson<ApiResponse<DailyUniverseQualityScanJob>>(
    '/api/v2/universe/daily-update/quality-scans/' + encodeURIComponent(jobId) + '/retry',
    {
      dry_run: payload.dryRun ?? true,
      max_dates: payload.maxDates ?? 50,
    },
  );
}

export function fetchCoverageGapJobs(limit = 20): Promise<ApiResponse<{ jobs: CoverageGapJob[] }>> {
  return getJson<ApiResponse<{ jobs: CoverageGapJob[] }>>('/api/v2/history/quality/gap-jobs?limit=' + limit);
}

export function createCoverageGapJob(payload: {
  tableKey: string;
  startDate: string;
  endDate: string;
  market?: string;
  sourceId?: string;
  stockCode?: string;
  sectorCode?: string;
  domainId?: string;
  themeId?: string;
  snapshotType?: string;
  scoreVersion?: string;
  maxSymbols?: number;
  maxRetries?: number;
}): Promise<ApiResponse<CoverageGapJob>> {
  return postJson<ApiResponse<CoverageGapJob>>('/api/v2/history/quality/gap-jobs', {
    table_key: payload.tableKey,
    start_date: payload.startDate,
    end_date: payload.endDate,
    market: payload.market ?? 'CN_A_SHARE',
    source_id: payload.sourceId ?? null,
    stock_code: payload.stockCode ?? null,
    sector_code: payload.sectorCode ?? null,
    domain_id: payload.domainId ?? null,
    theme_id: payload.themeId ?? null,
    snapshot_type: payload.snapshotType ?? null,
    score_version: payload.scoreVersion ?? null,
    max_symbols: payload.maxSymbols ?? 5000,
    max_retries: payload.maxRetries ?? 1,
  });
}

export function repairHistoryQualityGap(objectKey: string): Promise<ApiResponse<DataGapRepairResult>> {
  return postJson<ApiResponse<DataGapRepairResult>>('/api/v2/history/quality/repair', {
    table_key: objectKey,
  });
}

export function createStockDailyJob(payload: {
  symbols: string[];
  startDate?: string;
  endDate?: string;
  perStockLimit?: number;
  batchSize?: number;
  maxRetries?: number;
}): Promise<ApiResponse<HistoricalJob>> {
  return postJson<ApiResponse<HistoricalJob>>('/api/v2/history/jobs/stock-daily', {
    symbols: payload.symbols,
    full_market: false,
    start_date: payload.startDate ?? null,
    end_date: payload.endDate ?? null,
    per_stock_limit: payload.perStockLimit ?? 500,
    batch_size: payload.batchSize ?? 20,
    max_retries: payload.maxRetries ?? 1,
  });
}

export function createFinancialCoverageGapJob(payload: {
  asOf?: string;
  startPeriod?: string;
  endPeriod?: string;
  stockCode?: string;
  stockCodes?: string[];
  maxSymbols?: number;
  maxRetries?: number;
} = {}): Promise<ApiResponse<CoverageGapJob>> {
  return postJson<ApiResponse<CoverageGapJob>>('/api/v2/history/quality/financial-gap-jobs', {
    as_of: payload.asOf ?? null,
    start_period: payload.startPeriod ?? null,
    end_period: payload.endPeriod ?? null,
    stock_code: payload.stockCode ?? null,
    stock_codes: payload.stockCodes ?? [],
    max_symbols: payload.maxSymbols ?? 5000,
    max_retries: payload.maxRetries ?? 1,
  });
}

export function runCoverageGapJob(jobId: string): Promise<ApiResponse<CoverageGapJob>> {
  return postJson<ApiResponse<CoverageGapJob>>('/api/v2/history/quality/gap-jobs/' + jobId + '/run');
}

export function fetchStockDailyJobs(limit = 20): Promise<ApiResponse<{ jobs: HistoricalJob[]; count: number }>> {
  return getJson<ApiResponse<{ jobs: HistoricalJob[]; count: number }>>(
    `/api/v2/history/jobs/stock-daily?limit=${limit}`,
  );
}


export function fetchSchedulerStatus(): Promise<ApiResponse<SchedulerStatusData>> {
  return getJson<ApiResponse<SchedulerStatusData>>('/api/v2/scheduler/status');
}

export function createMarketDiscoveryAnomalyRun(options: {
  tradeDate: string;
  sectorType?: 'all' | 'industry' | 'concept';
  profileId?: string;
  sectorLimit?: number;
  sectorSourceId?: 'choice/sector';
}): Promise<ApiResponse<PipelineRun>> {
  const body: Record<string, unknown> = {
    trade_date: options.tradeDate,
    sector_type: options.sectorType ?? 'all',
    profile_id: options.profileId ?? 'market_confirmation',
    sector_limit: options.sectorLimit ?? 5000,
  };
  if (options.sectorSourceId) body.sector_source_id = options.sectorSourceId;
  return postJson<ApiResponse<PipelineRun>>('/api/v2/market-discovery/anomaly-runs', body);
}

export function fetchMarketDiscoveryAnomalySnapshots(options: {
  tradeDate: string;
  sectorType?: 'all' | 'industry' | 'concept';
  profileId?: string;
  qualityStatus?: 'passed' | 'partial' | 'blocked';
  limit?: number;
  offset?: number;
  sectorSourceId?: 'choice/sector';
}): Promise<ApiResponse<MarketDiscoveryAnomalySnapshotList>> {
  const query = new URLSearchParams({
    trade_date: options.tradeDate,
    sector_type: options.sectorType ?? 'all',
    profile_id: options.profileId ?? 'market_confirmation',
    limit: String(options.limit ?? 100),
    offset: String(options.offset ?? 0),
  });
  if (options.qualityStatus) query.set('quality_status', options.qualityStatus);
  if (options.sectorSourceId) query.set('sector_source_id', options.sectorSourceId);
  return getJson<ApiResponse<MarketDiscoveryAnomalySnapshotList>>(`/api/v2/market-discovery/anomaly-snapshots?${query.toString()}`);
}

export function fetchMarketDiscoveryAnomalySnapshot(snapshotId: string): Promise<ApiResponse<MarketDiscoveryAnomalySnapshot>> {
  return getJson<ApiResponse<MarketDiscoveryAnomalySnapshot>>(`/api/v2/market-discovery/anomaly-snapshots/${encodeURIComponent(snapshotId)}`);
}

export interface MarketDiscoveryHistoricalMemberReview {
  stock_code: string;
  status: string;
  entry_trade_date?: string | null;
  entry_price?: number | null;
  exit_trade_date?: string | null;
  exit_price?: number | null;
  forward_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  detail?: Record<string, unknown>;
}

export interface MarketDiscoveryHistoricalHorizonResult {
  horizon_days: number;
  status: string;
  member_count: number;
  settled_member_count: number;
  settlement_coverage_pct: number;
  basket_return_pct?: number | null;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  max_drawdown_pct?: number | null;
  benchmark_compared_member_count: number;
  missing_member_codes: string[];
  member_reviews: MarketDiscoveryHistoricalMemberReview[];
  detail?: Record<string, unknown>;
}

export interface MarketDiscoveryHistoricalSignalResult {
  snapshot_id: string;
  trade_date: string;
  sector_id: string;
  sector_type: string;
  sector_code: string;
  sector_name?: string | null;
  profile_id: string;
  anomaly_score?: number | null;
  capital_score?: number | null;
  snapshot_quality_status: string;
  member_count: number;
  membership_status: string;
  horizons: MarketDiscoveryHistoricalHorizonResult[];
}

export interface MarketDiscoveryHistoricalEvaluation {
  status: string;
  evaluation_rule_version: string;
  source: string;
  start_date: string;
  end_date: string;
  sector_type: string;
  sector_source_id?: string | null;
  profile_id: string;
  min_signal_score: number;
  horizons: number[];
  signal_count: number;
  benchmark: { code: string; available: boolean; strict_quality_statuses: string[] };
  input_contract: Record<string, unknown>;
  coverage: {
    benchmark_row_count: number;
    member_stock_count: number;
    priced_stock_count: number;
    priced_stock_coverage_pct: number;
  };
  by_horizon: Record<string, {
    horizon_days: number;
    signal_count: number;
    settled_signal_count: number;
    partial_signal_count: number;
    observed_signal_count: number;
    settlement_coverage_pct: number;
    average_basket_return_pct?: number | null;
    median_basket_return_pct?: number | null;
    positive_rate_pct?: number | null;
    average_excess_return_pct?: number | null;
    average_max_drawdown_pct?: number | null;
    benchmark_compared_signal_count: number;
    status: string;
  }>;
  missing_reasons: Record<string, number>;
  signals: MarketDiscoveryHistoricalSignalResult[];
}

export interface MarketDiscoveryHistoricalComparisonCell {
  profile_id: string;
  min_signal_score: number;
  status: string;
  signal_count: number;
  coverage: {
    benchmark_row_count: number;
    member_stock_count: number;
    priced_stock_count: number;
    priced_stock_coverage_pct: number;
  };
  by_horizon: MarketDiscoveryHistoricalEvaluation['by_horizon'];
  missing_reasons: Record<string, number>;
  statistical_inference: ResearchStatisticalInference;
}

export interface MarketDiscoveryHistoricalComparison {
  status: string;
  comparison_rule_version: string;
  source: string;
  start_date: string;
  end_date: string;
  sector_type: string;
  sector_source_id?: string | null;
  profiles: string[];
  thresholds: number[];
  horizons: number[];
  input_contract: Record<string, unknown>;
  cells: MarketDiscoveryHistoricalComparisonCell[];
}

export function fetchMarketDiscoveryHistoricalEvaluation(options: {
  startDate: string;
  endDate: string;
  sectorType?: 'all' | 'industry' | 'concept';
  profileId?: string;
  minSignalScore?: number;
  limit?: number;
  sectorSourceId?: 'choice/sector';
}): Promise<ApiResponse<MarketDiscoveryHistoricalEvaluation>> {
  const query = new URLSearchParams({
    start_date: options.startDate,
    end_date: options.endDate,
    sector_type: options.sectorType ?? 'all',
    profile_id: options.profileId ?? 'market_confirmation',
    min_signal_score: String(options.minSignalScore ?? 55),
    limit: String(options.limit ?? 500),
  });
  if (options.sectorSourceId) query.set('sector_source_id', options.sectorSourceId);
  return getJson<ApiResponse<MarketDiscoveryHistoricalEvaluation>>(`/api/v2/market-discovery/historical-evaluation?${query.toString()}`);
}

export function fetchMarketDiscoveryHistoricalComparison(options: {
  startDate: string;
  endDate: string;
  sectorType?: 'all' | 'industry' | 'concept';
  profiles?: string[];
  thresholds?: number[];
  limit?: number;
  sectorSourceId?: 'choice/sector';
}): Promise<ApiResponse<MarketDiscoveryHistoricalComparison>> {
  const query = new URLSearchParams({
    start_date: options.startDate,
    end_date: options.endDate,
    sector_type: options.sectorType ?? 'all',
    profiles: (options.profiles ?? ['market_confirmation', 'capital_driven', 'industrial_spread', 'conservative']).join(','),
    thresholds: (options.thresholds ?? [45, 55, 65]).join(','),
    limit: String(options.limit ?? 500),
  });
  if (options.sectorSourceId) query.set('sector_source_id', options.sectorSourceId);
  return getJson<ApiResponse<MarketDiscoveryHistoricalComparison>>(`/api/v2/market-discovery/historical-evaluation/compare?${query.toString()}`);
}

export function createMarketDiscoveryCandidate(snapshotId: string): Promise<ApiResponse<Record<string, unknown> & { candidate_id?: string; status?: string; writes_performed?: boolean }>> {
  return postJson<ApiResponse<Record<string, unknown> & { candidate_id?: string; status?: string; writes_performed?: boolean }>>('/api/v2/market-discovery/candidates', {
    snapshot_id: snapshotId,
  });
}

export function createMarketDiscoveryJointCandidate(snapshotIds: string[]): Promise<ApiResponse<MarketDiscoveryCandidate & { blocking_reasons?: string[] }>> {
  return postJson<ApiResponse<MarketDiscoveryCandidate & { blocking_reasons?: string[] }>>('/api/v2/market-discovery/candidates/merge', {
    snapshot_ids: snapshotIds,
  });
}

export function fetchMarketDiscoveryCandidates(options: {
  triggerDate?: string;
  status?: 'all' | 'draft' | 'blocked' | 'in_review' | 'approved' | 'rejected' | 'merged';
  limit?: number;
} = {}): Promise<ApiResponse<MarketDiscoveryCandidateList>> {
  const query = new URLSearchParams({
    status: options.status ?? 'all',
    limit: String(options.limit ?? 100),
  });
  if (options.triggerDate) query.set('trigger_date', options.triggerDate);
  return getJson<ApiResponse<MarketDiscoveryCandidateList>>(`/api/v2/market-discovery/candidates?${query.toString()}`);
}

export function fetchMarketDiscoveryCandidate(candidateId: string): Promise<ApiResponse<MarketDiscoveryCandidate>> {
  return getJson<ApiResponse<MarketDiscoveryCandidate>>(`/api/v2/market-discovery/candidates/${encodeURIComponent(candidateId)}`);
}

export function fetchMarketDiscoveryCandidateCollaboration(candidateId: string): Promise<ApiResponse<MarketDiscoveryCandidateCollaboration>> {
  return getJson<ApiResponse<MarketDiscoveryCandidateCollaboration>>(`/api/v2/market-discovery/candidates/${encodeURIComponent(candidateId)}/collaboration`);
}

export function fetchMarketDiscoveryCandidateValidation(candidateId: string, revisionId?: string): Promise<ApiResponse<MarketDiscoveryCandidateValidation>> {
  const query = revisionId ? `?revision_id=${encodeURIComponent(revisionId)}` : '';
  return getJson<ApiResponse<MarketDiscoveryCandidateValidation>>(`/api/v2/market-discovery/candidates/${encodeURIComponent(candidateId)}/validation${query}`);
}

export function sendMarketDiscoveryCandidateChat(candidateId: string, userMessage: string): Promise<ApiResponse<MarketDiscoveryCandidateChatResult>> {
  return postJson<ApiResponse<MarketDiscoveryCandidateChatResult>>(`/api/v2/market-discovery/candidates/${encodeURIComponent(candidateId)}/chat`, {
    user_message: userMessage,
  });
}

export function governMarketDiscoveryCandidate(candidateId: string, action: 'approve' | 'reject' | 'keep', reason = ''): Promise<ApiResponse<MarketDiscoveryCandidateGovernanceResult>> {
  return postJson<ApiResponse<MarketDiscoveryCandidateGovernanceResult>>(`/api/v2/market-discovery/candidates/${encodeURIComponent(candidateId)}/governance`, {
    action,
    reason,
  });
}

export function fetchStockDailyJob(jobId: string): Promise<ApiResponse<HistoricalJob>> {
  return getJson<ApiResponse<HistoricalJob>>(`/api/v2/history/jobs/stock-daily/${encodeURIComponent(jobId)}`);
}

export function runStockDailyJob(jobId: string): Promise<ApiResponse<HistoricalJob>> {
  return postJson<ApiResponse<HistoricalJob>>(`/api/v2/history/jobs/stock-daily/${encodeURIComponent(jobId)}/run`);
}

export function retryStockDailyJob(jobId: string): Promise<ApiResponse<HistoricalJob>> {
  return postJson<ApiResponse<HistoricalJob>>(`/api/v2/history/jobs/stock-daily/${encodeURIComponent(jobId)}/retry`);
}

export function createHistoricalThemeV2DailyRefill(payload: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  lookbackSessions?: number;
  maxRetries?: number;
}): Promise<ApiResponse<{
  job: HistoricalJob;
  created: boolean;
  idempotency_key: string;
  selection: Record<string, unknown>;
  audit: HistoricalThemeScoreReadiness;
}>> {
  return postJson<ApiResponse<{
    job: HistoricalJob;
    created: boolean;
    idempotency_key: string;
    selection: Record<string, unknown>;
    audit: HistoricalThemeScoreReadiness;
  }>>('/api/v2/scheduler/historical-replay/theme-score-v2-input-refill', {
    trade_date: payload.tradeDate,
    domain_id: payload.domainId,
    universe_snapshot_id: payload.universeSnapshotId,
    lookback_sessions: payload.lookbackSessions ?? 20,
    max_retries: payload.maxRetries ?? 2,
  });
}

export function createHistoricalThemeV2FinancialRefill(payload: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  maxRetries?: number;
}): Promise<ApiResponse<{
  job: CoverageGapJob;
  created: boolean;
  idempotency_key: string;
  selection: Record<string, unknown>;
  audit: HistoricalThemeScoreReadiness;
}>> {
  return postJson<ApiResponse<{
    job: CoverageGapJob;
    created: boolean;
    idempotency_key: string;
    selection: Record<string, unknown>;
    audit: HistoricalThemeScoreReadiness;
  }>>('/api/v2/scheduler/historical-replay/theme-score-v2-financial-refill', {
    trade_date: payload.tradeDate,
    domain_id: payload.domainId,
    universe_snapshot_id: payload.universeSnapshotId,
    max_retries: payload.maxRetries ?? 2,
  });
}

export function fetchSchedulerRuns(limit = 20): Promise<ApiResponse<{ runs: PipelineRun[]; count: number }>> {
  return getJson<ApiResponse<{ runs: PipelineRun[]; count: number }>>(
    `/api/v2/scheduler/runs?limit=${Math.max(1, Math.min(limit, 100))}`,
  );
}


export interface OverseasFactSeries {
  series_id: string;
  series_name: string;
  category: 'commodity' | 'macro' | string;
  frequency: string;
  value_unit: string;
  source_id: string;
  fields: string[];
  coverage_rule?: string;
}

export interface OverseasFactCatalog {
  series: OverseasFactSeries[];
}

export interface OverseasFactCoverageRow {
  series_id: string;
  series_name?: string;
  source_id?: string;
  coverage_rule?: string;
  expected_date_count: number;
  checked_date_count?: number;
  covered_date_count: number;
  observed_date_count?: number;
  normal_empty_date_count?: number;
  resolved_date_count?: number;
  coverage_pct: number;
  resolution_pct?: number;
  missing_dates: string[];
  normal_empty_dates?: string[];
  partial_dates: string[];
  failed_dates: string[];
  status: string;
}

export interface OverseasFactCoverage {
  start_date: string;
  end_date: string;
  expected_date_count: number;
  coverage_rule?: string;
  status: string;
  by_series: Record<string, OverseasFactCoverageRow>;
}

export interface OverseasFactMetric {
  trade_date: string;
  series_id: string;
  series_name: string;
  source_id: string;
  derived_source_id: string;
  base_value: number;
  change_1d_pct: number | null;
  change_5d_pct: number | null;
  moving_avg_5: number | null;
  moving_avg_20: number | null;
  percentile_60: number | null;
  trend_label: 'uptrend' | 'downtrend' | 'range' | 'insufficient_history' | string;
  lookback_observation_count: number;
  metric_version: string;
  quality_status: string;
  calculation?: Record<string, unknown>;
}

export interface OverseasFactMetrics {
  start_date: string;
  end_date: string;
  metric_version: string;
  status: string;
  row_count: number;
  by_series: Record<string, OverseasFactMetric[]>;
}

export interface OverseasFactContextLink {
  link_id: string;
  trade_date: string;
  series_id: string;
  series_name: string;
  source_id: string;
  target_type: 'domain' | 'theme' | 'chain_node' | string;
  target_id: string;
  relation_type: string;
  mapping_rule_id: string;
  confidence: number;
  metric_version: string;
  quality_status: string;
  linked_at: string;
  evidence?: Record<string, unknown>;
}

export interface OverseasFactContextLinks {
  start_date: string;
  end_date: string;
  linkage_version: string;
  status: string;
  row_count: number;
  links: OverseasFactContextLink[];
}

export interface OverseasFactReplayReadiness {
  readiness_version: string;
  metric_version: string;
  linkage_version: string;
  start_date: string;
  end_date: string;
  as_of_date: string;
  status: string;
  quality_state: string;
  cutoff_applied: boolean;
  future_rows_returned: number;
  metric_rows_in_window: number;
  metric_rows_visible: number;
  metric_rows_excluded_future: number;
  link_rows_in_window: number;
  link_rows_visible: number;
  link_rows_excluded_future: number;
  latest_visible_metric_date: string | null;
  latest_visible_link_date: string | null;
  visible_series: string[];
  visible_targets: string[];
  blocking_reasons: string[];
  consumption_policy: string;
}

export interface MarketDiscoveryAnomalyFactor {
  factor: string;
  raw_value?: number | null;
  normalized_value?: number | null;
  weight?: number | null;
  contribution?: number | null;
  status?: string;
  [key: string]: unknown;
}

export interface MarketDiscoveryAnomalySnapshot {
  snapshot_id: string;
  trade_date: string;
  sector_id: string;
  sector_type: 'industry' | 'concept' | string;
  sector_code: string;
  sector_name?: string | null;
  sector_source_id?: 'choice/sector' | null;
  universe_snapshot_id: string;
  rule_version: string;
  profile_id: string;
  anomaly_score?: number | null;
  quality_status: string;
  capital_score?: number | null;
  cause_confidence?: number | null;
  preheat_score?: number | null;
  risk_score?: number | null;
  capital_data_mode: string;
  components: {
    factor_details?: MarketDiscoveryAnomalyFactor[];
    capital_factor_details?: MarketDiscoveryAnomalyFactor[];
    input_summary?: Record<string, unknown>;
    capital_input_summary?: Record<string, unknown>;
    calculation?: Record<string, unknown>;
    capital_calculation?: Record<string, unknown>;
    capital_rule_version?: string | null;
    score_status?: string | null;
    used_weight?: number | null;
    capital_score_status?: string | null;
    capital_used_weight?: number | null;
    attribution_rule_version?: string | null;
    attribution?: Record<string, unknown>;
    attribution_input_summary?: Record<string, unknown>;
    attribution_calculation?: Record<string, unknown>;
    attribution_evidence?: Array<Record<string, unknown>>;
    cause_confidence_status?: string | null;
    cause_confidence_components?: Record<string, number>;
    cause_confidence_weights?: Record<string, number>;
  };
  evidence: {
    source_refs?: Array<Record<string, unknown>>;
    readiness?: Record<string, unknown>;
  };
  missing_items: string[];
  future_data_used: boolean;
  created_at: string;
  updated_at: string;
}

export interface MarketDiscoveryAnomalySnapshotList {
  trade_date: string;
  sector_type: string;
  profile_id: string;
  rule_version: string;
  universe_snapshot_id: string;
  count: number;
  limit: number;
  offset: number;
  snapshots: MarketDiscoveryAnomalySnapshot[];
}

export interface MarketDiscoveryReadinessLayer {
  status: string;
  [key: string]: unknown;
}

export interface PublishedBoardMemberObservation {
  symbol: string;
  name?: string | null;
  trade_date: string;
  status: 'observed' | 'unmatched' | 'not_checked' | string;
  missing_fields: string[];
  daily: {
    open: number | null;
    high: number | null;
    low: number | null;
    close: number | null;
    volume: number | null;
    amount: number | null;
    pct_chg?: number | null;
  } | null;
  mainflow?: {
    main_net_amount: number | null;
    main_net_ratio: number | null;
    mega_net_amount: number | null;
    large_net_amount: number | null;
  } | null;
}

export interface MarketDiscoveryReadiness {
  contract_version: string;
  trade_date: string;
  sector_scope: {
    sector_type: string;
    sector_code?: string | null;
    sector_count: number;
    sector_source_id?: string;
  };
  status: string;
  core_status: string;
  read_only: boolean;
  writes_performed: boolean;
  future_data_used: boolean | null;
  can_compute_base_anomaly: boolean;
  can_compute_capital_score: boolean;
  capital_data_mode: string;
  layers: Record<string, MarketDiscoveryReadinessLayer>;
  blocking_reasons: string[];
  warnings: string[];
  rules: Record<string, unknown>;
  sectors: Array<Record<string, unknown> & {
    observation?: {
      system: string;
      board_code: string;
      name: string | null;
      classification: string | null;
      trade_date: string;
      publication_id: number;
      close: number | null;
      pct_change: number | null;
      directory_pct_change: number | null;
      observed_member_count: number;
      matched_member_count: number | null;
      unmatched_member_count: number | null;
      expected_member_count: number | null;
      member_status: string;
      member_ranking_ready: boolean;
      member_observations?: PublishedBoardMemberObservation[];
    };
  }>;
}

export function fetchMarketDiscoveryReadiness(options: {
  tradeDate: string;
  sectorType?: 'all' | 'industry' | 'concept';
  sectorCode?: string;
  sectorSourceId?: string;
}): Promise<ApiResponse<MarketDiscoveryReadiness>> {
  const query = new URLSearchParams({
    trade_date: options.tradeDate,
    sector_type: options.sectorType ?? 'all',
  });
  if (options.sectorCode) query.set('sector_code', options.sectorCode);
  if (options.sectorSourceId) query.set('sector_source_id', options.sectorSourceId);
  return getJson<ApiResponse<MarketDiscoveryReadiness>>(`/api/v2/market-discovery/readiness?${query.toString()}`);
}

export interface MarketDiscoveryCandidate {
  candidate_id: string;
  candidate_type: string;
  candidate_name: string;
  trigger_date: string;
  sector_id: string;
  sector_type: string;
  sector_code: string;
  domain_id?: string | null;
  status: string;
  candidate_version: number;
  candidate_score?: number | null;
  diffusion_score?: number | null;
  preheat_score?: number | null;
  source_snapshot_id: string;
  source_snapshot_ids: string[];
  candidate: Record<string, unknown>;
  evidence: Record<string, unknown>;
  validation: Record<string, unknown>;
  chain_generation?: Record<string, unknown>;
  formal_readiness?: {
    status: string;
    passed: boolean;
    issues: MarketDiscoveryCandidateValidationError[];
    metrics: Record<string, unknown>;
    blocking_reasons: string[];
  };
  future_data_used: boolean;
  created_at: string;
  updated_at: string;
}

export interface MarketDiscoveryCandidateList {
  trigger_date?: string | null;
  status: string;
  count: number;
  candidates: MarketDiscoveryCandidate[];
}

export interface MarketDiscoveryCandidateMessage {
  message_id: string;
  candidate_id: string;
  turn_no: number;
  role: 'user' | 'assistant' | string;
  content: string;
  created_at: string;
}

export interface MarketDiscoveryCandidateRevision {
  revision_id: string;
  candidate_id: string;
  revision_no: number;
  source: string;
  candidate: Record<string, unknown>;
  validation: Record<string, unknown>;
  created_at: string;
}

export interface MarketDiscoveryGovernanceEvent {
  event_id: string;
  candidate_id: string;
  action: string;
  from_status: string | null;
  to_status: string;
  revision_id: string | null;
  reason: string;
  created_at: string;
}

export interface MarketDiscoveryCandidateCollaboration {
  candidate: MarketDiscoveryCandidate;
  messages: MarketDiscoveryCandidateMessage[];
  revisions: MarketDiscoveryCandidateRevision[];
  governance_events: MarketDiscoveryGovernanceEvent[];
  validation: MarketDiscoveryCandidateValidation;
  revision_diffs: MarketDiscoveryCandidateRevisionDiff[];
  collaboration_rule_version: string;
}

export interface MarketDiscoveryCandidateValidationError {
  field: string;
  code: string;
  message: string;
  detail?: string;
}

export interface MarketDiscoveryCandidateRevisionDiff {
  revision_id: string;
  revision_no: number;
  source: string;
  created_at: string;
  compared_to_revision_no: number | null;
  baseline_available: boolean;
  changed_fields: Array<Record<string, unknown>>;
  protected_fields_unchanged: string[];
  protected_fields_changed: string[];
}

export interface MarketDiscoveryCandidateValidation {
  status: string;
  rule_version: string;
  candidate_id: string;
  revision_id: string | null;
  revision_no: number | null;
  source_snapshot_ids: string[];
  source_snapshot_count: number;
  immutable_fields_preserved: boolean;
  immutable_field_checks?: Record<string, { status: string; present: boolean }>;
  source_evidence?: { source_refs_count: number; attribution_evidence_count: number; future_data_used: boolean };
  future_data_used: boolean;
  errors: MarketDiscoveryCandidateValidationError[];
  revision_diffs: MarketDiscoveryCandidateRevisionDiff[];
  writes_performed: boolean;
}

export interface MarketDiscoveryCandidateChatResult {
  status: string;
  message?: string;
  candidate?: Record<string, unknown>;
  revision?: MarketDiscoveryCandidateRevision;
  user_message?: MarketDiscoveryCandidateMessage;
  assistant_message?: MarketDiscoveryCandidateMessage;
  model?: string;
  key_slot?: string;
  caption?: string;
  validation?: Record<string, unknown>;
  writes_performed?: boolean;
}

export interface MarketDiscoveryCandidateGovernanceResult {
  status: string;
  candidate_id?: string;
  action?: string;
  from_status?: string;
  to_status?: string;
  revision_id?: string | null;
  reason?: string;
  event_id?: string;
  message?: string;
  writes_performed?: boolean;
}

export interface HistoricalReplayReadinessLayer {
  key: string;
  label: string;
  required_for_strict: boolean;
  status: string;
  expected_date_count: number;
  covered_date_count: number;
  missing_date_count: number;
  coverage_pct?: number | null;
  missing_dates: string[];
  signal_stock_count?: number;
  blocking_reasons?: string[];
  effective_from?: string | null;
  config_version?: string | null;
  chain_version?: string | null;
  policy_version?: string | null;
}

export interface HistoricalReplayReadinessDomain {
  domain_id: string;
  status: string;
  strict_ready: boolean;
  expected_date_count: number;
  covered_date_count: number;
  coverage_pct?: number | null;
  missing_dates: string[];
  blocking_layers: string[];
  layers: Record<string, HistoricalReplayReadinessLayer>;
}

export interface HistoricalReplayReadiness {
  readiness_version: string;
  market: string;
  start_date: string;
  end_date: string;
  domain_ids: string[];
  universe_snapshot_id?: string | null;
  expected_trade_dates: string[];
  expected_date_count: number;
  strict_ready: boolean;
  status: string;
  blocking_reasons: string[];
  market_layers: HistoricalReplayReadinessLayer[];
  universe: HistoricalReplayReadinessLayer & {
    strict_ready: boolean;
    reason?: string | null;
    snapshot?: Record<string, unknown> | null;
  };
  domain_results: HistoricalReplayReadinessDomain[];
  outcome_layer: HistoricalReplayReadinessLayer;
  rules: Record<string, unknown>;
}

export interface HistoricalThemeScoreReadinessLayer {
  key: string;
  label: string;
  status: string;
  required_for_strict: boolean;
  expected_count: number;
  covered_count: number;
  missing_count: number;
  coverage_pct?: number | null;
  missing_items: string[];
  blocking_reasons?: string[];
  effective_from?: string | null;
  config_version?: string | null;
  chain_version?: string | null;
  source_id?: string | null;
  lookback_dates?: string[];
  [key: string]: unknown;
}

export interface HistoricalThemeScoreReadiness {
  readiness_version: string;
  score_versions?: Record<string, string>;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  status: string;
  strict_ready: boolean;
  blocking_reasons: string[];
  layers: HistoricalThemeScoreReadinessLayer[];
  writes_performed: boolean;
  future_data_used: boolean;
  rules: Record<string, unknown>;
}

export interface HistoricalThemeV2MaterializationResult {
  materialization_version: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  score_versions: Record<string, string>;
  status: string;
  writes_performed: boolean;
  future_data_used: boolean;
  blocking_reasons: string[];
  result_count: number;
  written_count: number;
  partial_count: number;
  failed_count: number;
  stock_code_count?: number;
  stock_score_count?: number;
  stock_score_failed_count?: number;
  audit: HistoricalThemeScoreReadiness;
  results: Array<{
    theme_id: string;
    theme_name?: string | null;
    layer?: number | null;
    status: string;
    quality_status?: string | null;
    snapshot_id?: string | null;
    total_score?: number | null;
    industrial_logic_score?: number | null;
    market_confirmation_score?: number | null;
    related_stock_count?: number;
    stock_score_count?: number;
    missing_items?: string[];
    error?: string | null;
    future_data_used?: boolean;
  }>;
}

export interface HistoricalScoringCalculationExplanation {
  score_version?: string | null;
  formula?: string | null;
  methodology?: string | null;
  disclaimer?: string | null;
  weights?: Record<string, unknown>;
  factor_count?: number;
  missing_components?: string[];
  proxy_factor_ids?: string[];
  rule_checks?: Array<Record<string, unknown>>;
  features?: Record<string, unknown>;
  source_quality?: Record<string, unknown>;
  evidence_refs?: Array<Record<string, unknown>>;
}

export interface HistoricalThemeScoreRecomputeResult {
  theme_id: string;
  theme_name?: string | null;
  layer?: number | null;
  status: string;
  missing_inputs: string[];
  original?: {
    snapshot_id?: string | null;
    score_version?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
  } | null;
  recomputed?: {
    score_version?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
    weights?: Record<string, unknown>;
    factors?: Array<Record<string, unknown>>;
    source_quality?: Record<string, unknown>;
    calculation_explanation?: HistoricalScoringCalculationExplanation;
  } | null;
  score_delta?: number | null;
  rating_changed?: boolean;
  source_summary?: {
    mapped_stock_count?: number;
    stock_snapshot_count?: number;
    alpha_partial_count?: number;
    historical_news_count?: number;
    future_news_excluded_count?: number;
    recomputed_factor_ids?: Array<string | null>;
    original_snapshot_id?: string | null;
  };
}

export interface HistoricalThemeScoreRecompute {
  recompute_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  gate: {
    strict_ready: boolean;
    readiness?: HistoricalThemeScoreReadiness;
    universe_scope?: Record<string, unknown>;
    theme_count: number;
    stock_snapshot_count: number;
    blocking_reasons: string[];
  };
  rules: Record<string, unknown>;
  status: string;
  result_count: number;
  changed_count: number;
  unchanged_count: number;
  partial_count: number;
  blocked_count: number;
  results: HistoricalThemeScoreRecomputeResult[];
}

export interface HistoricalScoringLinkageSignalPreview {
  stock_code: string;
  stock_name?: string | null;
  theme_id: string;
  chain_node_id: string;
  status: string;
  missing_components: string[];
  total_score?: number | null;
  action_label?: string | null;
  action_reason?: string | null;
  quality_status?: string | null;
  proxy_factor_ids: string[];
  factors: Array<Record<string, unknown>>;
  source_quality?: Record<string, unknown>;
  calculation_explanation?: HistoricalScoringCalculationExplanation;
}

export interface HistoricalScoringLinkageTheme {
  theme_id: string;
  theme_name?: string | null;
  status: string;
  missing_components?: string[];
  theme_score?: HistoricalThemeScoreRecomputeResult | null;
  explanation?: HistoricalScoringCalculationExplanation & {
    evidence_count?: number;
    component_count?: number;
    source_ids?: string[];
  };
  theme_stage?: {
    status: string;
    stage_label?: string | null;
    stage_score?: number | null;
    confidence?: number | null;
    quality_status?: string | null;
    features?: Record<string, unknown>;
    weights?: Record<string, unknown>;
    source_quality?: Record<string, unknown>;
    evidence_refs?: Array<Record<string, unknown>>;
    calculation_explanation?: HistoricalScoringCalculationExplanation;
    missing_components?: string[];
    error?: string | null;
  } | null;
  chain_opportunity?: {
    status: string;
    node_id?: string | null;
    node_name?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
    factors?: Array<Record<string, unknown>>;
    source_quality?: Record<string, unknown>;
    evidence_refs?: Array<Record<string, unknown>>;
    calculation_explanation?: HistoricalScoringCalculationExplanation;
    missing_components?: string[];
    error?: string | null;
  } | null;
  signals: HistoricalScoringLinkageSignalPreview[];
  source_summary?: Record<string, unknown>;
}

export interface HistoricalScoringLinkageRecompute {
  recompute_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  gate: {
    strict_ready: boolean;
    blocking_reasons: string[];
    universe_scope?: Record<string, unknown>;
  };
  rules: Record<string, unknown>;
  status: string;
  theme_count: number;
  signal_count: number;
  partial_count: number;
  blocked_count: number;
  layers: Record<string, {
    status: string;
    result_count: number;
    partial_count?: number;
    blocked_count?: number;
    missing_components?: string[];
  }>;
  explanation_policy?: Record<string, unknown>;
  quality_summary?: {
    missing_components?: string[];
    proxy_factor_ids?: string[];
    source_ids?: string[];
    evidence_count?: number;
  };
  themes: HistoricalScoringLinkageTheme[];
}

export interface HistoricalScoringLinkageMaterialization {
  materialization_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  status: string;
  writes_performed: boolean;
  materialized_count: number;
  skipped_count: number;
  blocking_reasons?: string[];
  results: Array<{
    stock_code: string;
    stock_name?: string | null;
    theme_id: string;
    snapshot_id?: string | null;
    snapshot_date?: string | null;
    action_label?: string | null;
    total_score?: number | null;
    quality_status?: string | null;
  }>;
  skipped: Array<{
    theme_id?: string | null;
    stock_code?: string | null;
    reason: string[];
  }>;
  idempotent: boolean;
}

export interface HistoricalScoringLinkageReplayPoint {
  trade_date: string;
  status?: string | null;
  theme_score?: number | null;
  theme_rating?: string | null;
  theme_quality_status?: string | null;
  stage_label?: string | null;
  stage_score?: number | null;
  stage_quality_status?: string | null;
  chain_score?: number | null;
  chain_rating?: string | null;
  chain_quality_status?: string | null;
  version_contract?: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  signal_count?: number;
  action_counts?: Record<string, number>;
  signals?: Array<{
    stock_code?: string | null;
    stock_name?: string | null;
    action_label?: string | null;
    total_score?: number | null;
    quality_status?: string | null;
    status?: string | null;
    missing_components?: string[];
    proxy_factor_ids?: string[];
    theme_score_version?: string | null;
    theme_stage_version?: string | null;
    theme_linkage_status?: string | null;
    trade_signal_version?: string | null;
  }>;
  missing_components?: string[];
  proxy_factor_ids?: string[];
  evidence_count?: number;
}

export interface HistoricalScoringLinkageReplay {
  replay_version: string;
  mode: string;
  start_date: string;
  end_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  version_contract: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  rules: Record<string, unknown>;
  expected_trade_dates: string[];
  expected_date_count: number;
  observed_date_count: number;
  strict_ready_date_count: number;
  blocked_date_count: number;
  partial_date_count: number;
  succeeded_date_count: number;
  strict_ready: boolean;
  status: string;
  blocking_reasons: string[];
  blocked_dates?: string[];
  partial_dates?: string[];
  replay_errors?: Array<Record<string, string>>;
  signal_count: number;
  theme_count: number;
  transition_count: number;
  signal_transition_count: number;
  acceptance: {
    acceptance_version: string;
    status: string;
    checks: Record<string, boolean>;
    blocking_reasons: string[];
    can_materialize_formal: boolean;
    rule: string;
  };
  daily_signal_activity: Array<{
    trade_date: string;
    status?: string | null;
    new_signal_count: number;
    retained_signal_count: number;
    exited_signal_count: number;
    reactivated_signal_count: number;
    action_upgrade_count: number;
    action_downgrade_count: number;
    active_signal_count: number;
    active_theme_count: number;
  }>;
  daily: Array<{
    trade_date: string;
    status?: string | null;
    strict_ready?: boolean;
    blocking_reasons?: string[];
    theme_count?: number;
    signal_count?: number;
    partial_count?: number;
    blocked_count?: number;
    signal_activity?: {
      new_signal_count: number;
      retained_signal_count: number;
      exited_signal_count: number;
      reactivated_signal_count: number;
      action_upgrade_count: number;
      action_downgrade_count: number;
      active_signal_count: number;
      active_theme_count: number;
    };
    layers?: Record<string, Record<string, unknown>>;
    quality_summary?: Record<string, unknown>;
  }>;
  theme_series: Array<{
    theme_id: string;
    theme_name?: string | null;
    point_count: number;
    signal_days: number;
    first_signal_date?: string | null;
    stage_transition_count: number;
    stage_transitions: Array<Record<string, unknown>>;
    score_min?: number | null;
    score_max?: number | null;
    active_signal_count: number;
    new_signal_count: number;
    retained_signal_count: number;
    exited_signal_count: number;
    reactivated_signal_count: number;
    action_upgrade_count: number;
    action_downgrade_count: number;
    signal_transition_count: number;
    signal_lifecycle: Array<{
      stock_code: string;
      stock_name?: string | null;
      first_signal_date?: string | null;
      last_signal_date?: string | null;
      active_days: number;
      current_streak: number;
      reentry_count: number;
      current_action_label?: string | null;
      peak_action_label?: string | null;
      peak_action_rank: number;
      status: string;
    }>;
    points: HistoricalScoringLinkageReplayPoint[];
  }>;
}

export interface HistoricalResearchEventPreview {
  preview_id: string;
  event_type: string;
  domain_id: string;
  universe_snapshot_id: string;
  theme_id: string;
  theme_name?: string | null;
  stock_code: string;
  stock_name?: string | null;
  event_date: string;
  status: 'active' | 'exited' | 'reentered' | string;
  lifecycle: {
    first_signal_date?: string | null;
    last_signal_date?: string | null;
    active_days: number;
    current_streak: number;
    reentry_count: number;
    current_action_label?: string | null;
    peak_action_label?: string | null;
    status: string;
  };
  score_range: {
    theme_score_min?: number | null;
    theme_score_max?: number | null;
  };
  timeline: Array<{
    trade_date: string;
    status?: string | null;
    theme_score?: number | null;
    stage_label?: string | null;
    stage_score?: number | null;
    chain_score?: number | null;
    action_label?: string | null;
    action_score?: number | null;
    quality_status?: string | null;
    missing_components?: string[];
    proxy_factor_ids?: string[];
  }>;
  evidence: {
    source_ids: string[];
    source_mode?: string;
    formal_materialization_confirmed?: boolean;
    materialization_version?: string | null;
    quality_statuses: string[];
    blocking_reasons: string[];
    future_data_used: boolean;
    version_contract?: {
      theme_score_version: string;
      theme_stage_version: string;
      trade_signal_version: string;
      linkage_status: string;
    };
  };
}

export interface HistoricalResearchEventLinkage {
  linkage_version: string;
  status: string;
  mode: string;
  start_date: string;
  end_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  source_mode?: string;
  formal_materialization_confirmed?: boolean;
  materialization_readiness?: Record<string, unknown> | null;
  strict_ready: boolean;
  blocking_reasons: string[];
  writes_performed: boolean;
  future_data_used: boolean;
  version_contract?: {
    theme_score_version: string;
    theme_stage_version: string;
    trade_signal_version: string;
    linkage_status: string;
  };
  event_count: number;
  events: HistoricalResearchEventPreview[];
}

export interface HistoricalResearchEventConfirmation {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  preview_id: string;
  recognition_mode?: 'first_signal' | 'lagged' | string;
  recognition_date?: string | null;
  created: boolean;
  already_exists: boolean;
}

export interface HistoricalResearchEventSettlement {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  settled: boolean;
  already_settled: boolean;
  horizons: number[];
}

export interface HistoricalSeedSettlementReadiness {
  future_trade_date_count: number;
  horizons: Record<string, {
    target_date?: string | null;
    ready: boolean;
    covered_stock_count: number;
    stock_count: number;
    benchmark_covered_date_count: number;
    benchmark_ready: boolean;
  }>;
  benchmark_000300_rows: number;
  ready_for_all_standard_horizons: boolean;
}

export interface HistoricalSeedPoint {
  theme_id: string;
  theme_name?: string | null;
  trade_date: string;
  universe_snapshot_id: string;
  universe_snapshot_as_of_date?: string | null;
  universe_scope_date_relation?: 'same_date' | 'fixed_scope' | string;
  scope_status: string;
  theme_score?: number | null;
  theme_rating?: string | null;
  stage_label?: string | null;
  stage_score?: number | null;
  chain_node_id?: string | null;
  chain_node_name?: string | null;
  chain_score?: number | null;
  signal_count: number;
  selected_signals: Array<{
    stock_code: string;
    stock_name?: string | null;
    action_label?: string | null;
    total_score?: number | null;
    snapshot_id?: string | null;
    chain_node_id?: string | null;
    quality_status?: string | null;
  }>;
  settlement?: HistoricalSeedSettlementReadiness;
  source_snapshot_ids: {
    theme_score?: string | null;
    theme_stage?: string | null;
    chain_opportunity?: string | null;
    trade_signal?: Array<string | null>;
  };
}

export interface HistoricalSeedOption {
  seed_type: 'first_valid' | 'confirmation' | 'lagged' | string;
  trigger_date: string;
  label: string;
  settlement: HistoricalSeedSettlementReadiness;
}

export interface HistoricalSeedCandidate {
  candidate_id: string;
  domain_id: string;
  theme_id: string;
  theme_name?: string | null;
  primary_date: string;
  confirmation_date?: string | null;
  lagged_date?: string | null;
  valid_date_count: number;
  valid_dates: HistoricalSeedPoint[];
  seed_options: HistoricalSeedOption[];
  source_mode: string;
  future_data_used: boolean;
}

export interface HistoricalSeedCandidates {
  candidate_version: string;
  domain_id: string;
  start_date: string;
  end_date: string;
  universe_snapshot_id?: string | null;
  scope_policy: string;
  source_mode: string;
  future_data_used: boolean;
  writes_performed: boolean;
  expected_trade_date_count: number;
  scanned_trade_date_count: number;
  eligible_date_count: number;
  candidate_count: number;
  themes_with_candidates: number;
  themes_without_candidates: number;
  scope_by_date: Record<string, string>;
  excluded_dates: Array<{
    trade_date: string;
    reasons: string[];
    universe_snapshot_id?: string | null;
  }>;
  candidates: HistoricalSeedCandidate[];
}

export interface HistoricalSeedCreation {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  seed_type: string;
  trigger_date: string;
  created: boolean;
  already_exists: boolean;
  future_data_used: boolean;
}

export interface HistoricalDecisionRecomputeResult {
  stock_code: string;
  stock_name?: string | null;
  theme_id?: string | null;
  chain_node_id?: string | null;
  status: string;
  missing_components: string[];
  original?: {
    snapshot_id?: string | null;
    score_version?: string | null;
    total_score?: number | null;
    action_label?: string | null;
    quality_status?: string | null;
  };
  recomputed?: {
    score_version?: string | null;
    total_score?: number | null;
    action_label?: string | null;
    quality_status?: string | null;
    proxy_factor_ids?: string[];
  };
  score_delta?: number | null;
  action_changed?: boolean;
  quality_changed?: boolean;
  factor_deltas?: Array<{
    factor_id: string;
    label: string;
    old_score?: number | null;
    recomputed_score?: number | null;
    delta?: number | null;
    old_missing: boolean;
    recomputed_missing: boolean;
  }>;
  evidence?: Array<Record<string, unknown>>;
}

export interface HistoricalDecisionRecompute {
  recompute_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  strict_ready: boolean;
  status: string;
  readiness: HistoricalReplayReadiness;
  writes_performed: boolean;
  rules: Record<string, unknown>;
  result_count: number;
  changed_count: number;
  unchanged_count: number;
  blocked_count: number;
  input_summary?: Record<string, number>;
  results: HistoricalDecisionRecomputeResult[];
}

export interface HistoricalThemeStageRecomputeResult {
  theme_id: string;
  theme_name?: string | null;
  status: string;
  missing_inputs: string[];
  error?: string | null;
  original?: {
    stage_snapshot_id?: string | null;
    stage_version?: string | null;
    stage_label?: string | null;
    stage_score?: number | null;
    confidence?: number | null;
    quality_status?: string | null;
  } | null;
  recomputed?: {
    stage_version?: string | null;
    stage_label?: string | null;
    stage_score?: number | null;
    confidence?: number | null;
    quality_status?: string | null;
    features?: Record<string, unknown>;
    weights?: Record<string, unknown>;
    evidence_refs?: Array<Record<string, unknown>>;
  };
  stage_score_delta?: number | null;
  stage_label_changed?: boolean;
  source_summary?: {
    score_snapshot_count?: number;
    catalyst_count?: number;
    score_version?: string | null;
  };
}

export interface HistoricalThemeStageRecompute {
  recompute_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  gate: {
    strict_ready: boolean;
    target_theme_score_count: number;
    blocking_reasons: string[];
    universe_scope?: Record<string, unknown>;
  };
  rules: Record<string, unknown>;
  status: string;
  result_count: number;
  changed_count: number;
  unchanged_count: number;
  partial_count: number;
  blocked_count: number;
  results: HistoricalThemeStageRecomputeResult[];
}

export interface HistoricalChainOpportunityRecomputeResult {
  node_id: string;
  node_name?: string | null;
  layer?: number | null;
  status: string;
  missing_inputs: string[];
  original?: {
    snapshot_id?: string | null;
    score_version?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
  };
  recomputed?: {
    score_version?: string | null;
    total_score?: number | null;
    rating?: string | null;
    quality_status?: string | null;
    factors?: Array<Record<string, unknown>>;
    source_quality?: Record<string, unknown>;
  };
  score_delta?: number | null;
  rating_changed?: boolean;
  source_summary?: {
    historical_catalyst_count?: number;
    future_catalyst_excluded_count?: number;
    recomputed_factor_ids?: string[];
    original_snapshot_id?: string | null;
  };
  evidence?: Array<Record<string, unknown>>;
}

export interface HistoricalChainOpportunityRecompute {
  recompute_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  writes_performed: boolean;
  future_data_used: boolean;
  gate: {
    strict_ready: boolean;
    target_chain_snapshot_count: number;
    blocking_reasons: string[];
    universe_scope?: Record<string, unknown>;
  };
  rules: Record<string, unknown>;
  status: string;
  result_count: number;
  changed_count: number;
  unchanged_count: number;
  partial_count: number;
  blocked_count: number;
  results: HistoricalChainOpportunityRecomputeResult[];
}

export interface HistoricalScoringLinkageAudit {
  audit_version: string;
  mode: string;
  trade_date: string;
  domain_id: string;
  universe_snapshot_id: string;
  status: string;
  gate: {
    strict_ready: boolean;
    blocking_reasons: string[];
    universe_scope?: Record<string, unknown>;
    theme_score_count: number;
    theme_stage_count: number;
    chain_opportunity_count: number;
  };
  layers: Record<string, {
    row_count: number;
    entity_count: number;
    score_versions: string[];
    stage_versions: string[];
    quality_status_counts: Record<string, number>;
    evidence_row_count: number;
    evidence_coverage_pct: number;
  }>;
  alignment: {
    check_count: number;
    passed_check_count: number;
    checks: Record<string, boolean>;
    stage_reference_mismatch_count: number;
    evidence_incomplete_layers: string[];
    non_passed_layers: string[];
    issues: string[];
    theme_node_relation_status: string;
  };
  rules: Record<string, string>;
  writes_performed: boolean;
  future_data_used: boolean;
}






export function updateSchedulerRuntime(enabled: boolean, pollSeconds = 30): Promise<ApiResponse<SchedulerRuntime>> {
  return postJson<ApiResponse<SchedulerRuntime>>('/api/v2/scheduler/runtime', {
    enabled,
    poll_seconds: pollSeconds,
  });
}

export function fetchSchedulerRun(runId: string): Promise<ApiResponse<PipelineRun>> {
  return getJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs/' + runId);
}

export function fetchHistoricalReplayReadiness(params: {
  startDate: string;
  endDate: string;
  domainIds: string[];
  universeSnapshotId?: string | null;
  market?: string;
}): Promise<ApiResponse<HistoricalReplayReadiness>> {
  const query = new URLSearchParams({
    start_date: params.startDate,
    end_date: params.endDate,
    market: params.market ?? 'CN_A_SHARE',
  });
  params.domainIds.forEach((domainId) => query.append('domain_ids', domainId));
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalReplayReadiness>>(
    '/api/v2/scheduler/historical-replay/readiness?' + query.toString(),
  );
}

export function fetchHistoricalThemeScoreReadiness(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  lookbackSessions?: number;
}): Promise<ApiResponse<HistoricalThemeScoreReadiness>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    lookback_sessions: String(params.lookbackSessions ?? 20),
  });
  return getJson<ApiResponse<HistoricalThemeScoreReadiness>>(
    '/api/v2/scheduler/historical-replay/theme-score-readiness?' + query.toString(),
  );
}

export function fetchHistoricalThemeV2Readiness(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  lookbackSessions?: number;
}): Promise<ApiResponse<HistoricalThemeScoreReadiness>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    lookback_sessions: String(params.lookbackSessions ?? 20),
  });
  return getJson<ApiResponse<HistoricalThemeScoreReadiness>>(
    '/api/v2/scheduler/historical-replay/theme-score-v2-readiness?' + query.toString(),
  );
}

export function materializeHistoricalThemeV2Scores(payload: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  lookbackSessions?: number;
}): Promise<ApiResponse<HistoricalThemeV2MaterializationResult>> {
  return postJson<ApiResponse<HistoricalThemeV2MaterializationResult>>(
    '/api/v2/scheduler/historical-replay/theme-score-v2-materialize',
    {
      trade_date: payload.tradeDate,
      domain_id: payload.domainId,
      universe_snapshot_id: payload.universeSnapshotId,
      lookback_sessions: payload.lookbackSessions ?? 20,
    },
  );
}

export function createHistoricalThemeV2BatchRun(payload: {
  startDate: string;
  endDate: string;
  domainId: string;
  universeSnapshotId?: string;
  lookbackSessions?: number;
  resume?: boolean;
}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/historical-replay/theme-score-v2-batch', {
    start_date: payload.startDate,
    end_date: payload.endDate,
    domain_id: payload.domainId,
    universe_snapshot_id: payload.universeSnapshotId,
    lookback_sessions: payload.lookbackSessions ?? 20,
    resume: payload.resume ?? true,
  });
}

export function createHistoricalAnalysisMaterializationBatchRun(payload: {
  startDate: string;
  endDate: string;
  domainId: string;
  universeSnapshotId?: string;
  lookbackSessions?: number;
  resume?: boolean;
}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/historical-replay/analysis-materialization-batch', {
    start_date: payload.startDate,
    end_date: payload.endDate,
    domain_id: payload.domainId,
    universe_snapshot_id: payload.universeSnapshotId,
    lookback_sessions: payload.lookbackSessions ?? 20,
    resume: payload.resume ?? true,
  });
}

export function fetchHistoricalThemeScoreRecompute(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
  lookbackSessions?: number;
}): Promise<ApiResponse<HistoricalThemeScoreRecompute>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    lookback_sessions: String(params.lookbackSessions ?? 20),
  });
  return getJson<ApiResponse<HistoricalThemeScoreRecompute>>(
    '/api/v2/scheduler/historical-replay/theme-score-recompute?' + query.toString(),
  );
}

export function fetchHistoricalScoringLinkageRecompute(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
}): Promise<ApiResponse<HistoricalScoringLinkageRecompute>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
  });
  return getJson<ApiResponse<HistoricalScoringLinkageRecompute>>(
    '/api/v2/scheduler/historical-replay/linkage-recompute?' + query.toString(),
  );
}

export function materializeHistoricalScoringLinkage(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId: string;
}): Promise<ApiResponse<HistoricalScoringLinkageMaterialization>> {
  return postJson<ApiResponse<HistoricalScoringLinkageMaterialization>>('/api/v2/scheduler/historical-replay/linkage-materialize', {
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
  });
}

export function fetchHistoricalScoringLinkageReplay(params: {
  startDate: string;
  endDate: string;
  domainId: string;
  universeSnapshotId: string;
  mode?: 'strict' | 'partial';
}): Promise<ApiResponse<HistoricalScoringLinkageReplay>> {
  const query = new URLSearchParams({
    start_date: params.startDate,
    end_date: params.endDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    mode: params.mode ?? 'strict',
  });
  return getJson<ApiResponse<HistoricalScoringLinkageReplay>>(
    '/api/v2/scheduler/historical-replay/linkage-replay?' + query.toString(),
  );
}

export function fetchHistoricalResearchEventLinkage(params: {
  startDate: string;
  endDate: string;
  domainId: string;
  universeSnapshotId: string;
  mode?: 'strict' | 'partial';
  themeId?: string | null;
  stockCode?: string | null;
  limit?: number;
}): Promise<ApiResponse<HistoricalResearchEventLinkage>> {
  const query = new URLSearchParams({
    start_date: params.startDate,
    end_date: params.endDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    mode: params.mode ?? 'partial',
    limit: String(params.limit ?? 200),
  });
  if (params.themeId) query.set('theme_id', params.themeId);
  if (params.stockCode) query.set('stock_code', params.stockCode);
  return getJson<ApiResponse<HistoricalResearchEventLinkage>>(
    '/api/v2/scheduler/historical-replay/research-event-preview?' + query.toString(),
  );
}

export function confirmHistoricalResearchPreview(params: {
  startDate: string;
  endDate: string;
  domainId: string;
  universeSnapshotId: string;
  previewId: string;
  mode?: 'strict' | 'partial';
  userNote?: string | null;
  recognitionMode?: 'first_signal' | 'lagged';
  recognitionDate?: string | null;
}): Promise<ApiResponse<HistoricalResearchEventConfirmation>> {
  return postJson<ApiResponse<HistoricalResearchEventConfirmation>>('/api/v2/research/historical-preview/confirm', {
    start_date: params.startDate,
    end_date: params.endDate,
    domain_id: params.domainId,
    universe_snapshot_id: params.universeSnapshotId,
    preview_id: params.previewId,
    mode: params.mode ?? 'partial',
    user_note: params.userNote ?? null,
    recognition_mode: params.recognitionMode ?? 'first_signal',
    recognition_date: params.recognitionDate ?? null,
  });
}

export function fetchHistoricalSeedCandidates(params: {
  domainId: string;
  startDate?: string | null;
  endDate?: string | null;
  universeSnapshotId?: string | null;
  stockLimit?: number;
  limit?: number;
}): Promise<ApiResponse<HistoricalSeedCandidates>> {
  const query = new URLSearchParams({
    domain_id: params.domainId,
    stock_limit: String(params.stockLimit ?? 5),
    limit: String(params.limit ?? 200),
  });
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalSeedCandidates>>(
    '/api/v2/research/historical-seeds/candidates?' + query.toString(),
  );
}

export function createHistoricalSeed(params: {
  domainId: string;
  themeId: string;
  triggerDate: string;
  universeSnapshotId: string;
  seedType: 'first_valid' | 'confirmation' | 'lagged';
  stockLimit?: number;
  userNote?: string | null;
}): Promise<ApiResponse<HistoricalSeedCreation>> {
  return postJson<ApiResponse<HistoricalSeedCreation>>('/api/v2/research/historical-seeds/create', {
    domain_id: params.domainId,
    theme_id: params.themeId,
    trigger_date: params.triggerDate,
    universe_snapshot_id: params.universeSnapshotId,
    seed_type: params.seedType,
    stock_limit: params.stockLimit ?? 5,
    user_note: params.userNote ?? null,
  });
}

export function settleResearchEvent(
  researchEventId: string,
  horizons: number[] = [5, 10, 20],
): Promise<ApiResponse<HistoricalResearchEventSettlement>> {
  return postJson<ApiResponse<HistoricalResearchEventSettlement>>(
    `/api/v2/research/events/${encodeURIComponent(researchEventId)}/settle`,
    { horizons },
  );
}

export function fetchHistoricalDecisionRecompute(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId?: string | null;
  market?: string;
}): Promise<ApiResponse<HistoricalDecisionRecompute>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
    market: params.market ?? 'CN_A_SHARE',
  });
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalDecisionRecompute>>(
    '/api/v2/scheduler/historical-replay/recompute?' + query.toString(),
  );
}

export function fetchHistoricalThemeStageRecompute(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId?: string | null;
}): Promise<ApiResponse<HistoricalThemeStageRecompute>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
  });
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalThemeStageRecompute>>(
    '/api/v2/scheduler/historical-replay/stage-recompute?' + query.toString(),
  );
}

export function fetchHistoricalChainOpportunityRecompute(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId?: string | null;
}): Promise<ApiResponse<HistoricalChainOpportunityRecompute>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
  });
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalChainOpportunityRecompute>>(
    '/api/v2/scheduler/historical-replay/chain-recompute?' + query.toString(),
  );
}

export function fetchHistoricalScoringLinkageAudit(params: {
  tradeDate: string;
  domainId: string;
  universeSnapshotId?: string | null;
}): Promise<ApiResponse<HistoricalScoringLinkageAudit>> {
  const query = new URLSearchParams({
    trade_date: params.tradeDate,
    domain_id: params.domainId,
  });
  if (params.universeSnapshotId) query.set('universe_snapshot_id', params.universeSnapshotId);
  return getJson<ApiResponse<HistoricalScoringLinkageAudit>>(
    '/api/v2/scheduler/historical-replay/linkage-audit?' + query.toString(),
  );
}

export function retrySchedulerRun(runId: string): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs/' + runId + '/retry', {});
}

export function repairSchedulerRun(runId: string, actionId: string): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs/' + runId + '/repair', {
    action_id: actionId,
  });
}

export function fetchOverseasFactCatalog(): Promise<ApiResponse<OverseasFactCatalog>> {
  return getJson<ApiResponse<OverseasFactCatalog>>('/api/v2/overseas-facts/catalog');
}

export function fetchOverseasFactCoverage(params: {
  startDate: string;
  endDate: string;
  seriesId?: string;
}): Promise<ApiResponse<OverseasFactCoverage>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.seriesId) query.set('series_id', params.seriesId);
  return getJson<ApiResponse<OverseasFactCoverage>>(`/api/v2/overseas-facts/coverage?${query.toString()}`);
}

export function fetchOverseasFactMetrics(params: {
  startDate: string;
  endDate: string;
  seriesId?: string;
}): Promise<ApiResponse<OverseasFactMetrics>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.seriesId) query.set('series_id', params.seriesId);
  return getJson<ApiResponse<OverseasFactMetrics>>(`/api/v2/overseas-facts/metrics?${query.toString()}`);
}

export function fetchOverseasFactContextLinks(params: {
  startDate: string;
  endDate: string;
}): Promise<ApiResponse<OverseasFactContextLinks>> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  return getJson<ApiResponse<OverseasFactContextLinks>>(`/api/v2/overseas-facts/context-links?${query.toString()}`);
}

export function fetchOverseasFactReplayReadiness(params: {
  startDate: string;
  endDate: string;
  asOfDate: string;
}): Promise<ApiResponse<OverseasFactReplayReadiness>> {
  const query = new URLSearchParams({
    start_date: params.startDate,
    end_date: params.endDate,
    as_of_date: params.asOfDate,
  });
  return getJson<ApiResponse<OverseasFactReplayReadiness>>(`/api/v2/overseas-facts/replay-readiness?${query.toString()}`);
}

export function createSchedulerRun(options: {
  fullMarket?: boolean;
  profile?: 'legacy' | 'core_daily' | 'analysis_snapshot' | 'daily_closeout' | 'historical_replay';
  enforceSourceBaseline?: boolean;
  formalMarketBreadthWrite?: boolean;
  tasks?: string[];
  themeDomainIds?: string[];
  themeLimit?: number;
  themeWorkers?: number;
  chainNodeLimit?: number;
  startDate?: string;
  endDate?: string;
  batchSize?: number;
  maxRetries?: number;
  financialAsOf?: string;
  financialStartPeriod?: string;
  financialEndPeriod?: string;
  financialMaxSymbols?: number;
  financialMode?: 'daily_incremental' | 'full_gap_refill';
  universeMarket?: string;
  universeAsOfDate?: string;
  universeDailyDryRun?: boolean;
  choiceSectorAsOfDate?: string;
  choiceSectorDryRun?: boolean;
  choiceSectorMaxRetries?: number;
  universeScanStartDate?: string;
  universeScanEndDate?: string;
  universeScanMaxDates?: number;
  universeScanScope?: 'target_day' | 'rolling_window';
  universeAutoRetry?: boolean;
  universeRetryDryRun?: boolean;
  analysisStockLimit?: number;
  analysisUniverseSnapshotId?: string;
  replayMode?: 'strict' | 'partial';
  replayHorizons?: number[];
} = {}): Promise<ApiResponse<PipelineRun>> {
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs', {
    symbols: [],
    full_market: options.fullMarket ?? false,
    start_date: options.startDate ?? null,
    end_date: options.endDate ?? null,
    batch_size: options.batchSize ?? 20,
    max_retries: options.maxRetries ?? 1,
    profile: options.profile ?? 'legacy',
    enforce_source_baseline: options.enforceSourceBaseline ?? false,
    formal_market_breadth_write: options.formalMarketBreadthWrite ?? null,
    theme_domain_ids: options.themeDomainIds ?? [],
    theme_limit: options.themeLimit ?? 100,
    theme_workers: options.themeWorkers ?? 2,
    chain_node_limit: options.chainNodeLimit ?? 200,
    financial_as_of: options.financialAsOf ?? null,
    financial_start_period: options.financialStartPeriod ?? null,
    financial_end_period: options.financialEndPeriod ?? null,
    financial_max_symbols: options.financialMaxSymbols ?? 5000,
    financial_mode: options.financialMode ?? null,
    universe_market: options.universeMarket ?? 'A_SHARE',
    universe_as_of_date: options.universeAsOfDate ?? null,
    universe_daily_dry_run: options.universeDailyDryRun ?? true,
    choice_sector_as_of_date: options.choiceSectorAsOfDate ?? null,
    choice_sector_dry_run: options.choiceSectorDryRun ?? null,
    choice_sector_max_retries: options.choiceSectorMaxRetries ?? 2,
    universe_scan_start_date: options.universeScanStartDate ?? null,
    universe_scan_end_date: options.universeScanEndDate ?? null,
    universe_scan_max_dates: options.universeScanMaxDates ?? 31,
    universe_scan_scope: options.universeScanScope ?? null,
    universe_auto_retry: options.universeAutoRetry ?? false,
    universe_retry_dry_run: options.universeRetryDryRun ?? true,
    analysis_stock_limit: options.analysisStockLimit ?? 20,
    analysis_universe_snapshot_id: options.analysisUniverseSnapshotId ?? null,
    replay_mode: options.replayMode ?? 'strict',
    replay_horizons: options.replayHorizons ?? [5, 10, 20],
    tasks: options.tasks ?? ['source_audit_fast', 'stock_basic_update', 'market_breadth_update', 'news_policy_update', 'stock_daily_update', 'stock_fact_update', 'financial_update', 'market_snapshot_update', 'theme_score_snapshot_update', 'quality_summary'],
  });
}

export function fetchAuditJob(jobId: string): Promise<AuditJobResponse> {
  return getJson<AuditJobResponse>(`/api/v2/data-sources/audit/jobs/${jobId}`);
}

export function fetchDataBrowserCatalog(): Promise<ApiResponse<DataBrowserCatalog>> {
  return getJson<ApiResponse<DataBrowserCatalog>>('/api/v2/data-browser/catalog');
}

export function fetchDataBrowserRecords(params: {
  dataset: string;
  startDate?: string;
  endDate?: string;
  domainId?: string;
  entity?: string;
  limit?: number;
  offset?: number;
}): Promise<ApiResponse<DataBrowserRecords>> {
  const query = new URLSearchParams({
    dataset: params.dataset,
    limit: String(params.limit ?? 100),
    offset: String(params.offset ?? 0),
  });
  if (params.startDate) query.set('start_date', params.startDate);
  if (params.endDate) query.set('end_date', params.endDate);
  if (params.domainId) query.set('domain_id', params.domainId);
  if (params.entity) query.set('entity', params.entity);
  return getJson<ApiResponse<DataBrowserRecords>>(`/api/v2/data-browser/records?${query.toString()}`);
}

export function fetchMarketSnapshot(symbols: string[] = ['000001', '600519', '300750'], sectorSourceId?: 'choice/sector'): Promise<ApiResponse<MarketSnapshot>> {
  const params = new URLSearchParams();
  symbols.forEach((symbol) => params.append('symbols', symbol));
  params.set('sector_limit', '8');
  params.set('quote_limit', '12');
  if (sectorSourceId) params.set('sector_source_id', sectorSourceId);
  return getJson<ApiResponse<MarketSnapshot>>(`/api/v2/market/snapshot?${params.toString()}`);
}

export function fetchMarketEnvironment(limit = 90): Promise<ApiResponse<MarketEnvironmentData>> {
  return getJson<ApiResponse<MarketEnvironmentData>>(`/api/v2/scores/market-environment?limit=${limit}`);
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

export function fetchChainOpportunityHistory(
  domainId: string,
  nodeId: string,
  limit = 90,
  universeSnapshotId?: string | null,
): Promise<ApiResponse<ChainOpportunityHistory>> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<ChainOpportunityHistory>>(
    `/api/v2/domains/${domainId}/chain-opportunities/${encodeURIComponent(nodeId)}/history?${query.toString()}`,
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

export function fetchStockProfile(symbol: string): Promise<ApiResponse<StockProfileData>> {
  return getJson<ApiResponse<StockProfileData>>(`/api/v2/stocks/${symbol}/profile?lookback_days=180`);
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


export function persistThemeBottleneckEvidence(domainId: string, themeId: string): Promise<ApiResponse<{ theme: ThemeSummary; evidence: StockEvidenceData }>> {
  return postJson<ApiResponse<{ theme: ThemeSummary; evidence: StockEvidenceData }>>(
    `/api/v2/domains/${domainId}/themes/${themeId}/evidence?stock_limit=20`,
  );
}

export function fetchLatestThemeBottleneckEvidence(domainId: string, themeId: string): Promise<ApiResponse<ScoreEvidenceDetail>> {
  return getJson<ApiResponse<ScoreEvidenceDetail>>(`/api/v2/domains/${domainId}/themes/${themeId}/evidence`);
}


export function persistMarketSnapshotEvidence(symbols: string[] = ['000001', '600519', '300750'], sectorSourceId?: 'choice/sector'): Promise<ApiResponse<{ snapshot: MarketSnapshot; evidence: StockEvidenceData }>> {
  const params = new URLSearchParams();
  symbols.forEach((symbol) => params.append('symbols', symbol));
  params.set('sector_limit', '8');
  params.set('quote_limit', '12');
  if (sectorSourceId) params.set('sector_source_id', sectorSourceId);
  return postJson<ApiResponse<{ snapshot: MarketSnapshot; evidence: StockEvidenceData }>>(`/api/v2/market/snapshot/evidence?${params.toString()}`);
}

export function fetchLatestMarketSnapshotEvidence(): Promise<ApiResponse<ScoreEvidenceDetail>> {
  return getJson<ApiResponse<ScoreEvidenceDetail>>('/api/v2/market/snapshot/evidence');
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


export function fetchStockFactScore(symbol: string, asOf: string, universeSnapshotId?: string): Promise<ApiResponse<StockFactScoreData>> {
  const query = new URLSearchParams({ as_of: asOf });
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<StockFactScoreData>>(`/api/v2/scores/stocks/${symbol}/fact-score?${query.toString()}`);
}

export interface FactEvidenceLayer {
  key: string;
  label: string;
  status: string;
  row_count: number;
  source_ids: string[];
  latest_date: string | null;
  missing_fields: string[];
  truncated?: boolean;
  rows: Array<Record<string, unknown>>;
  note?: string | null;
}

export interface FactEvidenceData {
  trade_date: string;
  stock_code: string | null;
  status: string;
  available_layer_count: number;
  layer_count: number;
  incomplete_layers: string[];
  facts: Record<string, FactEvidenceLayer>;
  source_policy: string;
}

export interface EvidenceRelationRelevance {
  relevance_class: 'direct' | 'context' | 'unmatched' | string;
  rule_version: string;
  reason_code: string;
  evidence_terms: string[];
  evaluated_at: string;
  formal_eligible: boolean;
}

export interface EvidenceRelation {
  relation_id: string;
  evidence_id: string;
  target_type: string;
  target_id: string;
  relation_type: string;
  match_method: string;
  matched_terms: string[];
  confidence: number;
  review_status: string;
  relevance?: EvidenceRelationRelevance | null;
  formal_eligible?: boolean;
  valid_from?: string | null;
  valid_to?: string | null;
  task_run_id?: number | null;
    created_at: string;
}

export interface EvidenceRelationReviewEvent {
  review_event_id: string;
  relation_id: string;
  review_status: string;
  effective_at: string;
  reviewer_kind: string;
  review_reason: string;
  replacement_relation_id?: string | null;
  created_at: string;
}

export interface EvidenceRelationReviewHistory {
  relation_id: string;
  current_projection_status: string;
  history_available: boolean;
  events: EvidenceRelationReviewEvent[];
  event_count: number;
}

export interface RawEvidenceRecord {
  evidence_id: string;
  evidence_type: string;
  source_provider: string;
  source_name?: string | null;
  url?: string | null;
  title?: string | null;
  summary?: string | null;
  published_at?: string | null;
  fetched_at?: string | null;
  related_domain_ids: string[];
  related_themes: string[];
  related_chain_nodes: string[];
  related_stocks: string[];
  llm_extract: Record<string, unknown>;
  reliability_score?: number | null;
  created_at: string;
}

export interface SourceNewsArticle {
  news_id: string;
  published_at?: string | null;
  event_date?: string | null;
  title?: string | null;
  summary?: string | null;
  content?: string | null;
  url?: string | null;
  source?: string | null;
  source_id?: string | null;
  fetched_at?: string | null;
}

export interface EvidenceTextQuality {
  level: 'full_text' | 'summary_only' | 'metadata_only' | 'not_applicable' | string;
  label: string;
  body_available: boolean;
  citation_ready: boolean;
  reason: string;
}

export interface EvidenceRelationContext {
  relation: EvidenceRelation;
  evidence: RawEvidenceRecord | null;
  source_article: (SourceNewsArticle & { text_quality?: EvidenceTextQuality }) | null;
  text_quality: EvidenceTextQuality;
}

export interface EvidenceRelationsData {
  relations: EvidenceRelation[];
  record_count: number;
  total_count: number;
  limit: number;
  offset: number;
  filters: Record<string, unknown>;
}

export interface EvidenceGraphNode {
  node_id: string;
  node_type: string;
  node_key: string;
  label: string;
}

export interface EvidenceGraphRecord {
  edge_id: string;
  relation: EvidenceRelation;
  evidence: RawEvidenceRecord | null;
  source_article: (Omit<SourceNewsArticle, 'content'> & { text_quality?: EvidenceTextQuality }) | null;
  text_quality: EvidenceTextQuality;
}

export interface EvidenceGraphData {
  nodes: EvidenceGraphNode[];
  edges: Array<{
    edge_id: string;
    source: string;
    target: string;
    relation: EvidenceRelation;
  }>;
  records: EvidenceGraphRecord[];
  edge_count: number;
  total_count: number;
  truncated: boolean;
  filters: Record<string, unknown>;
  temporal_policy: string;
}

export interface EvidenceRelationStats {
  total_count: number;
  low_confidence_threshold: number;
  low_confidence_count: number;
  status_counts: Record<string, number>;
  match_method_counts: Record<string, number>;
  target_type_counts: Record<string, number>;
  relation_type_counts: Record<string, number>;
  filters: Record<string, unknown>;
}


export interface TextEvidenceImpactMechanism {
  direction: string;
  mechanism: string;
  statement: string;
  transmission_stage: string;
  impact_scope: string;
  time_horizon: string;
  confidence?: number | null;
  uncertainty?: number | null;
  evidence_ids: string[];
}

export interface TextEvidenceImpactItem {
  relation_id: string;
  snapshot_id: string;
  evidence_id: string;
  evidence_ids: string[];
  event_date?: string | null;
  anchor_as_of?: string | null;
  direction: string;
  transmission_stage: string;
  time_horizon: string;
  impact_scope: string;
  base_strength?: number | null;
  uncertainty_adjustment?: number | null;
  time_decay?: number | null;
  effective_weight?: number | null;
  signed_intensity?: number | null;
  contribution?: number | null;
  confidence?: number | null;
  uncertainty?: number | null;
  mechanisms: TextEvidenceImpactMechanism[];
  unknowns_and_risks: Array<{ statement: string; evidence_ids: string[] }>;
}

export interface TextEvidenceImpactHeadline {
  target_type: string;
  target_id: string;
  as_of: string;
  score: number | null;
  positive_pressure: number;
  negative_pressure: number;
  gross_pressure: number;
  net_pressure: number;
  conflict_ratio: number;
  directional_state: string;
  relation_count: number;
  snapshot_count: number;
  evidence_count: number;
  unresolved_direction_count: number;
}

export interface TextEvidenceImpactSummary {
  summary_version: string;
  read_only: boolean;
  score_input_status: string;
  formal_score_impact: boolean;
  input_contract_version?: string;
  input_status?: string;
  input_quality_status?: string;
  input_propagation_mode?: string;
  input_llm_calls?: number;
  input_writes_performed?: boolean;
  input_formal_score_impact?: boolean;
  input_missing_inputs?: string[];
  status: 'ready' | 'partial' | 'empty' | string;
  target_type: string;
  target_id: string;
  as_of: string;
  headline: TextEvidenceImpactHeadline;
  supporting_evidence: TextEvidenceImpactItem[];
  constraining_evidence: TextEvidenceImpactItem[];
  unresolved_evidence: TextEvidenceImpactItem[];
  unknowns_and_risks: Array<{ snapshot_id: string; evidence_ids: string[]; statement: string }>;
  mechanism_distribution: Record<string, number>;
  horizon_distribution: Record<string, number>;
  filters: Record<string, unknown>;
}


export interface ObsidianSourcePreviewData {
  preview_only: boolean;
  write_performed: boolean;
  source_policy: string;
  doc_id: string;
  relative_path: string;
  frontmatter: Record<string, unknown>;
  markdown: string;
  text_quality: EvidenceTextQuality;
  relation: EvidenceRelation;
}

export interface ObsidianSourceExportData extends ObsidianSourcePreviewData {
  export_status: 'created' | 'unchanged' | 'updated' | string;
  vault_path: string;
  absolute_path: string;
  markdown_sha256: string;
  overwrite: boolean;
}

export interface ObsidianImpactSummaryPreviewData {
  preview_only: boolean;
  write_performed: boolean;
  source_policy: string;
  doc_id: string;
  relative_path: string;
  frontmatter: Record<string, unknown>;
  markdown: string;
  summary: TextEvidenceImpactSummary;
}

export interface ObsidianImpactSummaryExportData extends ObsidianImpactSummaryPreviewData {
  export_status: 'created' | 'unchanged' | 'updated' | string;
  vault_path: string;
  absolute_path: string;
  markdown_sha256: string;
  overwrite: boolean;
}

export interface AffectedPageItem {
  page_type: string;
  page_label: string;
  target_id: string;
  relative_path: string;
  path_status: 'exists' | 'missing' | 'not_checked' | string;
  exists: boolean | null;
  relation_ids: string[];
  relation_types: string[];
  max_confidence: number;
}

export interface AffectedPageSource {
  doc_id: string;
  evidence_id: string;
  relative_path: string;
  path_status: 'exists' | 'missing' | 'not_checked' | string;
  exists: boolean | null;
}

export interface AffectedPagesData {
  status: 'ready' | 'empty' | 'blocked' | string;
  reason?: string | null;
  source_policy: string;
  relation_id: string;
  evidence_id: string;
  as_of?: string | null;
  source_page: AffectedPageSource | null;
  pages: AffectedPageItem[];
  unmapped_targets: Array<{
    target_type: string;
    target_label: string;
    target_id: string;
    relation_id: string;
    reason: string;
  }>;
  counts: {
    confirmed_relations: number;
    page_count: number;
    unmapped_count: number;
  };
  notes?: string[];
}

export interface VaultLintFinding {
  severity: 'error' | 'warning' | 'info' | string;
  category: string;
  message: string;
  path?: string | null;
  line?: number | null;
  details: Record<string, unknown>;
}

export interface VaultLintData {
  status: 'passed' | 'partial' | 'blocked' | string;
  vault_path: string;
  as_of?: string | null;
  read_only: boolean;
  summary: {
    file_count: number;
    source_page_count: number;
    root_file_count: number;
    link_count: number;
    finding_count: number;
    error_count: number;
    warning_count: number;
    info_count: number;
  };
  findings: VaultLintFinding[];
  policy: string[];
}

export interface KnowledgePatchOperation {
  operation_id: string;
  operation_type: string;
  action: string;
  path: string;
  base_sha256?: string | null;
  proposed_sha256?: string | null;
  evidence_id?: string;
  relation_id?: string;
  target_type?: string;
  target_id?: string;
  source_path?: string;
  relation_ids?: string[];
  relation_types?: string[];
  max_confidence?: number;
  content?: string;
  write_allowed: boolean;
}

export interface KnowledgePatchPreviewData {
  status: 'previewed' | 'conflicted' | 'blocked' | 'empty' | 'accepted' | 'rejected' | 'rolled_back' | 'rollback_conflicted' | 'rollback_failed' | string;
  preview_only: boolean;
  write_performed: boolean;
  lifecycle?: string;
  change_set_id?: string | null;
  relation_id: string;
  evidence_id?: string | null;
  as_of?: string | null;
  source_policy?: string;
  source_doc_id?: string | null;
  reason?: string | null;
  operations: KnowledgePatchOperation[];
  conflicts: Array<{
    operation_id: string;
    path: string;
    reason: string;
    base_sha256?: string | null;
    proposed_sha256?: string | null;
  }>;
  counts?: {
    operation_count: number;
    create_count: number;
    link_proposal_count: number;
    unchanged_count: number;
    conflict_count: number;
  };
  policy: string[];
  manifest_path?: string;
  written_paths?: string[];
  snapshot_paths?: string[];
  rollback_status?: 'rolled_back' | 'rollback_conflicted' | 'rollback_failed' | string;
  rollback_id?: string;
  restored_paths?: string[];
  deleted_paths?: string[];
  error?: string | null;
  idempotent?: boolean;
  rollback_available?: boolean;
}

export interface ResearchSynthesisPatchData extends KnowledgePatchPreviewData {
  target_type?: 'domain' | 'theme' | 'chain_node' | 'stock';
  target_id?: string;
  domain_id?: string | null;
  question?: string;
  counts?: KnowledgePatchPreviewData['counts'] & {
    claim_count?: number;
    relation_count?: number;
    evidence_count?: number;
    knowledge_source_count?: number;
  };
  research_synthesis?: {
    proposal_id?: string;
    target_type?: string;
    target_id?: string;
    question?: string;
    as_of?: string;
    status?: string;
    proposal?: {
      title?: string;
      summary?: string;
      claims?: Array<{
        text: string;
        relation_ids: string[];
        evidence_ids: string[];
        confidence: number;
        uncertainty: string;
      }>;
      unknowns?: string[];
      follow_up_questions?: string[];
    };
  };
  evidence_pack?: {
    usable_relation_count?: number;
    evidence_ids?: string[];
    unresolved?: unknown[];
    items?: Array<StandardObjectView['relations'][number] & {object_name: string; title: string}>;
  };
}

export interface KnowledgeChangeSetSummary {
  change_set_id: string;
  relation_id: string;
  source_kind?: 'standard_text_relation' | 'market_driver_impact' | 'evidence_relation' | 'navigation_research';
  evidence_id?: string | null;
  vault_path: string;
  as_of?: string | null;
  status: 'previewed' | 'accepted' | 'rejected' | 'conflicted' | 'expired' | string;
  base_fingerprint: string;
  operation_count: number;
  manifest_path?: string | null;
  created_at: string;
  updated_at: string;
  decided_at?: string | null;
}

export interface KnowledgeChangeSetListData {
  items: KnowledgeChangeSetSummary[];
  total: number;
  limit: number;
  offset: number;
}

export function fetchFactEvidence(tradeDate?: string, stockCode?: string, stockLimit = 20): Promise<ApiResponse<FactEvidenceData>> {
  const params = new URLSearchParams();
  if (tradeDate) params.set('trade_date', tradeDate);
  if (stockCode) params.set('stock_code', stockCode);
  params.set('stock_limit', String(stockLimit));
  const query = params.toString();
  return getJson<ApiResponse<FactEvidenceData>>(`/api/v2/evidence/facts${query ? `?${query}` : ''}`);
}

export function fetchEvidenceRelations(params: {
  reviewStatus?: string;
  matchMethod?: string;
  targetType?: string;
  confidenceLt?: number;
  limit?: number;
  offset?: number;
} = {}): Promise<ApiResponse<EvidenceRelationsData>> {
  const query = new URLSearchParams();
  if (params.reviewStatus) query.set('review_status', params.reviewStatus);
  if (params.matchMethod) query.set('match_method', params.matchMethod);
  if (params.targetType) query.set('target_type', params.targetType);
  if (params.confidenceLt !== undefined) query.set('confidence_lt', String(params.confidenceLt));
  query.set('limit', String(params.limit ?? 100));
  query.set('offset', String(params.offset ?? 0));
  return getJson<ApiResponse<EvidenceRelationsData>>(`/api/v2/evidence/relations?${query.toString()}`);
}

export function fetchEvidenceRelationReviewHistory(
  relationId: string,
): Promise<ApiResponse<EvidenceRelationReviewHistory>> {
  return getJson<ApiResponse<EvidenceRelationReviewHistory>>(
    `/api/v2/evidence/relations/${encodeURIComponent(relationId)}/review-history`,
  );
}

export function fetchEvidenceGraph(params: {
  targetType?: string;
  targetId?: string;
  reviewStatus?: string;
  matchMethod?: string;
  asOf?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<ApiResponse<EvidenceGraphData>> {
  const query = new URLSearchParams();
  if (params.targetType) query.set('target_type', params.targetType);
  if (params.targetId) query.set('target_id', params.targetId);
  if (params.reviewStatus) query.set('review_status', params.reviewStatus);
  if (params.matchMethod) query.set('match_method', params.matchMethod);
  if (params.asOf) query.set('as_of', params.asOf);
  query.set('limit', String(params.limit ?? 100));
  query.set('offset', String(params.offset ?? 0));
  return getJson<ApiResponse<EvidenceGraphData>>(`/api/v2/evidence/graph?${query.toString()}`);
}

export function fetchEvidenceRelationStats(params: {
  matchMethod?: string;
  targetType?: string;
  asOf?: string;
} = {}): Promise<ApiResponse<EvidenceRelationStats>> {
  const query = new URLSearchParams();
  if (params.matchMethod) query.set('match_method', params.matchMethod);
  if (params.targetType) query.set('target_type', params.targetType);
  if (params.asOf) query.set('as_of', params.asOf);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return getJson<ApiResponse<EvidenceRelationStats>>(`/api/v2/evidence/relations/stats${suffix}`);
}

export function fetchEvidenceRelationContext(relationId: string): Promise<ApiResponse<EvidenceRelationContext>> {
  return getJson<ApiResponse<EvidenceRelationContext>>(`/api/v2/evidence/relations/${encodeURIComponent(relationId)}/context`);
}

export function fetchEvidenceImpactSummary(params: {
  asOf: string;
  targetType: string;
  targetId: string;
  limit?: number;
}): Promise<ApiResponse<TextEvidenceImpactSummary>> {
  const query = new URLSearchParams({
    as_of: params.asOf,
    target_type: params.targetType,
    target_id: params.targetId,
    limit: String(params.limit ?? 5000),
  });
  return getJson<ApiResponse<TextEvidenceImpactSummary>>(`/api/v2/evidence/impact-summary?${query.toString()}`);
}

// Historical snapshots are retained for audit only, not live scoring.
export function fetchEvidenceObsidianSourcePreview(
  relationId: string,
  asOf?: string,
): Promise<ApiResponse<ObsidianSourcePreviewData>> {
  const query = new URLSearchParams({ relation_id: relationId });
  if (asOf) query.set('as_of', asOf);
  return getJson<ApiResponse<ObsidianSourcePreviewData>>(`/api/v2/evidence/obsidian-source-preview?${query.toString()}`);
}

export function exportEvidenceObsidianSource(params: {
  relationId: string;
  vaultPath: string;
  asOf?: string;
  overwrite?: boolean;
}): Promise<ApiResponse<ObsidianSourceExportData>> {
  return postJson<ApiResponse<ObsidianSourceExportData>>('/api/v2/evidence/obsidian-source-export', {
    relation_id: params.relationId,
    vault_path: params.vaultPath,
    as_of: params.asOf || null,
    overwrite: Boolean(params.overwrite),
  });
}

export function fetchEvidenceObsidianImpactSummaryPreview(params: {
  targetType: 'domain' | 'theme' | 'chain_node' | 'stock';
  targetId: string;
  asOf: string;
  limit?: number;
}): Promise<ApiResponse<ObsidianImpactSummaryPreviewData>> {
  const query = new URLSearchParams({
    target_type: params.targetType,
    target_id: params.targetId,
    as_of: params.asOf,
    limit: String(params.limit ?? 500),
  });
  return getJson<ApiResponse<ObsidianImpactSummaryPreviewData>>(`/api/v2/evidence/obsidian-impact-summary-preview?${query.toString()}`);
}

export function exportEvidenceObsidianImpactSummary(params: {
  targetType: 'domain' | 'theme' | 'chain_node' | 'stock';
  targetId: string;
  asOf: string;
  vaultPath: string;
  overwrite?: boolean;
  limit?: number;
}): Promise<ApiResponse<ObsidianImpactSummaryExportData>> {
  return postJson<ApiResponse<ObsidianImpactSummaryExportData>>('/api/v2/evidence/obsidian-impact-summary-export', {
    target_type: params.targetType,
    target_id: params.targetId,
    as_of: params.asOf,
    vault_path: params.vaultPath,
    overwrite: Boolean(params.overwrite),
    limit: params.limit ?? 500,
  });
}

export function fetchEvidenceAffectedPages(params: {
  relationId: string;
  asOf?: string;
  vaultPath?: string;
}): Promise<ApiResponse<AffectedPagesData>> {
  const query = new URLSearchParams({ relation_id: params.relationId });
  if (params.asOf) query.set('as_of', params.asOf);
  if (params.vaultPath) query.set('vault_path', params.vaultPath);
  return getJson<ApiResponse<AffectedPagesData>>(`/api/v2/evidence/affected-pages?${query.toString()}`);
}

export function fetchEvidenceVaultLint(params: {
  vaultPath: string;
  asOf?: string;
}): Promise<ApiResponse<VaultLintData>> {
  const query = new URLSearchParams({ vault_path: params.vaultPath });
  if (params.asOf) query.set('as_of', params.asOf);
  return getJson<ApiResponse<VaultLintData>>(`/api/v2/evidence/vault-lint?${query.toString()}`);
}

function knowledgePatchPath(relationId: string, action: 'preview' | 'accept' | 'reject'): string {
  const origin = relationId.startsWith('driver_reading_') ? 'market-driver-'
    : relationId.startsWith('stdrel_') ? 'standard-text-' : '';
  return `/api/v2/evidence/${origin}knowledge-patch-${action}`;
}

function knowledgePatchIdentity(sourceId: string) {
  return sourceId.startsWith('driver_reading_') ? {impact_id: sourceId} : {relation_id: sourceId};
}

export function previewEvidenceKnowledgePatch(params: {
  relationId: string;
  vaultPath: string;
  asOf?: string;
}): Promise<ApiResponse<KnowledgePatchPreviewData>> {
  if (params.relationId.startsWith('navresearch_')) return postJson<KnowledgePatchPreviewData>('/api/v2/text-research/knowledge/preview', {
    research_id:params.relationId,vault_path:params.vaultPath,
  }).then(data=>({ok:true,data,error:null}));
  return postJson<ApiResponse<KnowledgePatchPreviewData>>(knowledgePatchPath(params.relationId, 'preview'), {
    ...knowledgePatchIdentity(params.relationId),
    vault_path: params.vaultPath,
    as_of: params.asOf || null,
  });
}

export function fetchEvidenceKnowledgeChangeSets(params: {
  status?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<ApiResponse<KnowledgeChangeSetListData>> {
  const query = new URLSearchParams();
  if (params.status) query.set('status', params.status);
  query.set('limit', String(params.limit ?? 50));
  query.set('offset', String(params.offset ?? 0));
  return getJson<ApiResponse<KnowledgeChangeSetListData>>(`/api/v2/evidence/knowledge-change-sets?${query.toString()}`);
}

export function acceptEvidenceKnowledgePatch(params: {
  changeSetId: string;
  relationId: string;
  vaultPath: string;
  asOf?: string;
}): Promise<ApiResponse<KnowledgePatchPreviewData>> {
  if (params.relationId.startsWith('navresearch_')) return postJson<KnowledgePatchPreviewData>('/api/v2/text-research/knowledge/accept', {
    research_id:params.relationId,vault_path:params.vaultPath,change_set_id:params.changeSetId,confirm:true,
  }).then(data=>({ok:true,data,error:null}));
  return postJson<ApiResponse<KnowledgePatchPreviewData>>(knowledgePatchPath(params.relationId, 'accept'), {
    change_set_id: params.changeSetId,
    ...knowledgePatchIdentity(params.relationId),
    vault_path: params.vaultPath,
    as_of: params.asOf || null,
    confirm_write: true,
  });
}

export function rejectEvidenceKnowledgePatch(params: {
  changeSetId: string;
  relationId: string;
  vaultPath: string;
  asOf?: string;
}): Promise<ApiResponse<KnowledgePatchPreviewData>> {
  if (params.relationId.startsWith('navresearch_')) return postJson<KnowledgePatchPreviewData>('/api/v2/text-research/knowledge/reject', {
    research_id:params.relationId,vault_path:params.vaultPath,change_set_id:params.changeSetId,confirm:true,
  }).then(data=>({ok:true,data,error:null}));
  return postJson<ApiResponse<KnowledgePatchPreviewData>>(knowledgePatchPath(params.relationId, 'reject'), {
    change_set_id: params.changeSetId,
    ...knowledgePatchIdentity(params.relationId),
    vault_path: params.vaultPath,
    as_of: params.asOf || null,
    confirm_write: false,
  });
}

export function rollbackEvidenceKnowledgePatch(params: {
  changeSetId: string;
  vaultPath: string;
}): Promise<ApiResponse<KnowledgePatchPreviewData>> {
  return postJson<ApiResponse<KnowledgePatchPreviewData>>('/api/v2/evidence/knowledge-patch-rollback', {
    change_set_id: params.changeSetId,
    vault_path: params.vaultPath,
    confirm_rollback: true,
  });
}

export function previewEvidenceResearchSynthesisPatch(params: {
  targetType: 'domain' | 'theme' | 'chain_node' | 'stock';
  targetId: string;
  domainId?: string;
  question: string;
  asOf: string;
  vaultPath: string;
}): Promise<ApiResponse<ResearchSynthesisPatchData>> {
  return postJson<ApiResponse<ResearchSynthesisPatchData>>('/api/v2/evidence/research-synthesis-patch-preview', {
    target_type: params.targetType,
    target_id: params.targetId,
    domain_id: params.domainId,
    question: params.question,
    as_of: params.asOf,
    vault_path: params.vaultPath,
  });
}

export function acceptEvidenceResearchSynthesisPatch(params: {
  changeSetId: string;
  targetType: 'domain' | 'theme' | 'chain_node' | 'stock';
  targetId: string;
  domainId?: string;
  question: string;
  asOf: string;
  vaultPath: string;
}): Promise<ApiResponse<ResearchSynthesisPatchData>> {
  return postJson<ApiResponse<ResearchSynthesisPatchData>>('/api/v2/evidence/research-synthesis-patch-accept', {
    change_set_id: params.changeSetId,
    target_type: params.targetType,
    target_id: params.targetId,
    domain_id: params.domainId,
    question: params.question,
    as_of: params.asOf,
    vault_path: params.vaultPath,
    confirm_write: true,
  });
}

export function rejectEvidenceResearchSynthesisPatch(params: {
  changeSetId: string;
  targetType: 'domain' | 'theme' | 'chain_node' | 'stock';
  targetId: string;
  domainId?: string;
  question: string;
  asOf: string;
  vaultPath: string;
}): Promise<ApiResponse<ResearchSynthesisPatchData>> {
  return postJson<ApiResponse<ResearchSynthesisPatchData>>('/api/v2/evidence/research-synthesis-patch-reject', {
    change_set_id: params.changeSetId,
    target_type: params.targetType,
    target_id: params.targetId,
    domain_id: params.domainId,
    question: params.question,
    as_of: params.asOf,
    vault_path: params.vaultPath,
    confirm_write: false,
  });
}



export function fetchStockTradeSignal(
  symbol: string,
  domainId?: string,
  universeSnapshotId?: string,
): Promise<ApiResponse<TradeSignalData>> {
  const query = new URLSearchParams({ lookback_days: '180' });
  if (domainId) query.set('domain_id', domainId);
  if (universeSnapshotId) query.set('universe_snapshot_id', universeSnapshotId);
  return getJson<ApiResponse<TradeSignalData>>(`/api/v2/signals/stocks/${symbol}/trade-score?${query.toString()}`);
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

export function fetchCatalystEvents(domainId?: string, limit = 12): Promise<ApiResponse<CatalystEventData>> {
  const params = new URLSearchParams();
  if (domainId) params.set('domain_id', domainId);
  params.set('limit', String(limit));
  return getJson<ApiResponse<CatalystEventData>>(`/api/v2/news-policy/catalysts?${params.toString()}`);
}


export function fetchResearchEvents(limit = 20): Promise<ApiResponse<ResearchEventListData>> {
  return getJson<ApiResponse<ResearchEventListData>>(`/api/v2/research/events?limit=${limit}`);
}

export function fetchResearchComparison(
  filters: TradeSignalReviewFilters = {},
): Promise<ApiResponse<ResearchComparisonData>> {
  const query = new URLSearchParams({
    horizon_days: String(filters.horizonDays || 5),
    limit: '5000',
  });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.actionLabel) query.set('action_label', filters.actionLabel);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  return getJson<ApiResponse<ResearchComparisonData>>(`/api/v2/research/comparison?${query.toString()}`);
}

export function fetchResearchDomainComparison(
  filters: { domainId?: string; themeId?: string; snapshotDate?: string; horizonDays?: number; limit?: number } = {},
): Promise<ApiResponse<ResearchDomainComparisonData>> {
  const query = new URLSearchParams({
    horizon_days: String(filters.horizonDays || 5),
    limit: String(filters.limit || 5000),
  });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  return getJson<ApiResponse<ResearchDomainComparisonData>>(`/api/v2/research/domain-comparison?${query.toString()}`);
}

export function fetchResearchRecognitionComparison(
  filters: { domainId?: string; themeId?: string; snapshotDate?: string; limit?: number } = {},
): Promise<ApiResponse<ResearchRecognitionComparisonData>> {
  const query = new URLSearchParams({ limit: String(filters.limit || 5000) });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  return getJson<ApiResponse<ResearchRecognitionComparisonData>>(`/api/v2/research/recognition-comparison?${query.toString()}`);
}

export function fetchResearchComparisonMatrix(
  filters: TradeSignalReviewFilters = {},
): Promise<ApiResponse<ResearchComparisonMatrixData>> {
  const query = new URLSearchParams({ limit: '5000' });
  if (filters.domainId) query.set('domain_id', filters.domainId);
  if (filters.themeId) query.set('theme_id', filters.themeId);
  if (filters.actionLabel) query.set('action_label', filters.actionLabel);
  if (filters.snapshotDate) query.set('snapshot_date', filters.snapshotDate);
  return getJson<ApiResponse<ResearchComparisonMatrixData>>(`/api/v2/research/comparison-matrix?${query.toString()}`);
}

export function fetchResearchEventComparison(options: {
  domainId?: string;
  themeId?: string;
  chainNodeId?: string;
  actionLabel?: string;
  recognitionMode?: string;
  decisionChainStatus?: string;
  startDate?: string;
  endDate?: string;
  limit?: number;
} = {}): Promise<ApiResponse<ResearchEventComparisonData>> {
  const query = new URLSearchParams({ limit: String(options.limit ?? 5000) });
  if (options.domainId) query.set('domain_id', options.domainId);
  if (options.themeId) query.set('theme_id', options.themeId);
  if (options.chainNodeId) query.set('chain_node_id', options.chainNodeId);
  if (options.actionLabel) query.set('action_label', options.actionLabel);
  if (options.recognitionMode) query.set('recognition_mode', options.recognitionMode);
  if (options.decisionChainStatus) query.set('decision_chain_status', options.decisionChainStatus);
  if (options.startDate) query.set('start_date', options.startDate);
  if (options.endDate) query.set('end_date', options.endDate);
  return getJson<ApiResponse<ResearchEventComparisonData>>(`/api/v2/research/event-comparison?${query.toString()}`);
}

export function fetchResearchStabilitySummary(options: {
  domainId?: string;
  themeId?: string;
  chainNodeId?: string;
  actionLabel?: string;
  recognitionMode?: string;
  decisionChainStatus?: string;
  startDate?: string;
  endDate?: string;
  asOfDate?: string;
  limit?: number;
} = {}): Promise<ApiResponse<ResearchStabilitySummary>> {
  const query = new URLSearchParams({ limit: String(options.limit ?? 5000) });
  if (options.domainId) query.set('domain_id', options.domainId);
  if (options.themeId) query.set('theme_id', options.themeId);
  if (options.chainNodeId) query.set('chain_node_id', options.chainNodeId);
  if (options.actionLabel) query.set('action_label', options.actionLabel);
  if (options.recognitionMode) query.set('recognition_mode', options.recognitionMode);
  if (options.decisionChainStatus) query.set('decision_chain_status', options.decisionChainStatus);
  if (options.startDate) query.set('start_date', options.startDate);
  if (options.endDate) query.set('end_date', options.endDate);
  if (options.asOfDate) query.set('as_of_date', options.asOfDate);
  return getJson<ApiResponse<ResearchStabilitySummary>>(`/api/v2/research/stability-summary?${query.toString()}`);
}

export function fetchDailyResearchBrief(options: {
  tradeDate?: string;
  domainId?: string;
  limit?: number;
} = {}): Promise<ApiResponse<DailyResearchBrief>> {
  const params = new URLSearchParams();
  if (options.tradeDate) params.set('trade_date', options.tradeDate);
  if (options.domainId) params.set('domain_id', options.domainId);
  params.set('limit', String(options.limit ?? 8));
  return getJson<ApiResponse<DailyResearchBrief>>(`/api/v2/research/daily-brief?${params.toString()}`);
}

export function generateDailyBriefComment(options: {
  tradeDate?: string;
  domainId?: string;
  limit?: number;
} = {}): Promise<ApiResponse<DailyBriefComment>> {
  return postJson<ApiResponse<DailyBriefComment>>('/api/v2/research/daily-brief-comment', {
    trade_date: options.tradeDate || null,
    domain_id: options.domainId || null,
    limit: options.limit ?? 8,
  });
}

export function fetchDailyBriefComment(options: {
  tradeDate: string;
  domainId?: string;
}): Promise<ApiResponse<DailyBriefComment>> {
  const params = new URLSearchParams({ trade_date: options.tradeDate });
  if (options.domainId) params.set('domain_id', options.domainId);
  return getJson<ApiResponse<DailyBriefComment>>(`/api/v2/research/daily-brief-comment?${params.toString()}`);
}

export function fetchResearchEvent(researchEventId: string): Promise<ApiResponse<ResearchEventDetail>> {
  return getJson<ApiResponse<ResearchEventDetail>>(`/api/v2/research/events/${researchEventId}`);
}

export function fetchResearchEventChain(researchEventId: string): Promise<ApiResponse<ResearchProjectChain>> {
  return getJson<ApiResponse<ResearchProjectChain>>(`/api/v2/research/events/${researchEventId}/chain`);
}

export function fetchResearchEventExplanation(researchEventId: string): Promise<ApiResponse<ResearchEventExplanation>> {
  return getJson<ApiResponse<ResearchEventExplanation>>(`/api/v2/research/events/${researchEventId}/explanation`);
}

export function fetchResearchReviewSummary(researchEventId: string): Promise<ApiResponse<ResearchReviewSummary>> {
  return getJson<ApiResponse<ResearchReviewSummary>>(`/api/v2/research/events/${researchEventId}/review-summary`);
}

export function fetchResearchSimilarCases(
  researchEventId: string,
  limit = 5,
): Promise<ApiResponse<ResearchSimilarCasesData>> {
  return getJson<ApiResponse<ResearchSimilarCasesData>>(`/api/v2/research/events/${researchEventId}/similar-cases?limit=${limit}`);
}

export function fetchResearchObservationPoints(
  researchEventId: string,
  limit = 5,
  asOfDate?: string,
): Promise<ApiResponse<ResearchObservationPointsData>> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (asOfDate) params.set('as_of_date', asOfDate);
  return getJson<ApiResponse<ResearchObservationPointsData>>(
    `/api/v2/research/events/${researchEventId}/observation-points?${params.toString()}`,
  );
}

export function fetchResearchEventAiReport(researchEventId: string): Promise<ApiResponse<ResearchEventAiReport>> {
  return getJson<ApiResponse<ResearchEventAiReport>>(`/api/v2/research/events/${researchEventId}/ai-report`);
}

export function generateResearchEventAiReport(researchEventId: string): Promise<ApiResponse<ResearchEventAiReport>> {
  return postJson<ApiResponse<ResearchEventAiReport>>(`/api/v2/research/events/${researchEventId}/ai-report`, {});
}

export function submitResearchEventAiReportFeedback(
  researchEventId: string,
  payload: { reportId: string; rating: 'helpful' | 'needs_revision'; comment?: string },
): Promise<ApiResponse<ResearchEventAiReportFeedback>> {
  return postJson<ApiResponse<ResearchEventAiReportFeedback>>(`/api/v2/research/events/${researchEventId}/ai-report/feedback`, {
    report_id: payload.reportId,
    rating: payload.rating,
    comment: payload.comment || '',
  });
}

export function fetchResearchSampleReadiness(): Promise<ApiResponse<ResearchSampleReadiness>> {
  return getJson<ApiResponse<ResearchSampleReadiness>>('/api/v2/research/sample-readiness');
}

export function createThemeResearchEvent(
  domainId: string,
  themeId: string,
  payload: CreateThemeResearchPayload = {},
): Promise<ApiResponse<ResearchEventDetail>> {
  return postJson<ApiResponse<ResearchEventDetail>>(`/api/v2/research/theme-push/${domainId}/${themeId}`, payload);
}

export function fetchThemeResearchPreview(
  domainId: string,
  themeId: string,
  payload: CreateThemeResearchPayload = {},
): Promise<ApiResponse<ResearchEventPreview>> {
  return postJson<ApiResponse<ResearchEventPreview>>(`/api/v2/research/theme-push-preview/${domainId}/${themeId}`, payload);
}

export interface QdcWatermarkProduct {
  product_id: string;
  publication_id: number;
  pause_reason?: string | null;
  enabled: number;
}

export interface QdcWatermarkDomain {
  domain: string;
  label: string;
  status: 'ready' | 'empty' | 'paused' | 'unconfigured' | 'missing' | string;
  publication_id?: number | null;
  publication_count?: number;
  batch_key?: string | null;
  platform_updated_at?: string | null;
  source_min_day?: string | null;
  source_max_day?: string | null;
  row_count: number;
  revision_count?: number;
  inserted?: number;
  revised?: number;
  unchanged?: number;
  missing_files?: string[];
  paused: boolean;
  pause_reason?: string | null;
  enabled: boolean;
  gap_summary: string;
  products?: QdcWatermarkProduct[];
}

export interface QdcWatermarksOverview {
  configured: boolean;
  store_exists: boolean;
  writes_performed: boolean;
  store_path?: string | null;
  domain_count: number;
  ready_count: number;
  empty_count: number;
  paused_count: number;
  total_row_count: number;
  latest_trade_day?: string | null;
  domains: Record<string, QdcWatermarkDomain>;
  domain_list: QdcWatermarkDomain[];
}

export function fetchQdcWatermarks(): Promise<ApiResponse<QdcWatermarksOverview>> {
  return getJson<ApiResponse<QdcWatermarksOverview>>('/api/v2/scheduler/qdc-watermarks');
}

export function startQdcPlatformSync(payload: {
  domains?: string[];
} = {}): Promise<ApiResponse<PipelineRun>> {
  const qdcMarket: Record<string, unknown> = {};
  if (payload.domains && payload.domains.length > 0) {
    qdcMarket.domains = payload.domains;
  }
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs', {
    profile: 'qdc_platform_sync',
    tasks: ['qdc_platform_sync'],
    qdc_market: qdcMarket,
  });
}

export interface QdcEodUpdateOptions {
  domains?: string[];
  target_date?: string;
  include_news_import?: boolean;
  news_sources?: string[];
  news_limit?: number;
  exclude_reposts?: boolean;
  include_brief_check?: boolean;
  brief_domain_id?: string;
}

export function startQdcEodUpdate(
  payload: QdcEodUpdateOptions = {},
): Promise<ApiResponse<PipelineRun>> {
  const qdcEod: Record<string, unknown> = {
    include_news_import: payload.include_news_import ?? true,
    news_limit: payload.news_limit ?? 50,
    exclude_reposts: payload.exclude_reposts ?? true,
    include_brief_check: payload.include_brief_check ?? true,
  };
  if (payload.domains && payload.domains.length > 0) {
    qdcEod.domains = payload.domains;
  }
  if (payload.target_date && payload.target_date.trim()) {
    qdcEod.target_date = payload.target_date.trim();
  }
  if (payload.news_sources && payload.news_sources.length > 0) {
    qdcEod.news_sources = payload.news_sources;
  }
  if (payload.brief_domain_id && payload.brief_domain_id.trim()) {
    qdcEod.brief_domain_id = payload.brief_domain_id.trim();
  }
  return postJson<ApiResponse<PipelineRun>>('/api/v2/scheduler/runs', {
    profile: 'qdc_eod_update',
    tasks: ['qdc_eod_update'],
    qdc_eod: qdcEod,
  });
}
