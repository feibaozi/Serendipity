import { getJson, postJson, type ApiResponse } from './http';

export type GlobalRefCategory =
  | 'commodity'
  | 'shipping_energy'
  | 'us_equity'
  | 'hk_ccass'
  | 'tariff_sanction'
  | 'macro_rate';

export interface GlobalRefCatalogItem {
  category: GlobalRefCategory;
  key: string;
  label: string;
  sublabel: string;
}

export interface GlobalRefCatalogPayload {
  category: GlobalRefCategory;
  category_label: string;
  query: string;
  count: number;
  items: GlobalRefCatalogItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface GlobalRefRuleItem {
  rule_id: string;
  triggered_condition: string;
  objective_reading: string;
  severity: 'high' | 'medium' | 'warn' | 'info' | 'muted' | string;
}

export interface GlobalRefRuleReading {
  mode: string;
  llm_calls: number;
  affected_sectors: string[];
  rules: GlobalRefRuleItem[];
}

export interface GlobalRefRelatedNewsItem {
  news_id: string;
  title: string;
  source: string;
  available_date: string;
  origin: string;
}

export interface GlobalRefTable {
  title: string;
  columns: string[];
  rows: Array<Array<string | number | null>>;
}

export interface GlobalRefDetailPayload {
  category: GlobalRefCategory;
  category_label: string;
  key: string;
  status: 'available' | 'not_found' | 'empty' | string;
  reason?: string;
  label: string;
  as_of: string | null;
  series: Array<{ date: string; value: number | null }>;
  series_label?: string;
  series2?: Array<{ date: string; value: number | null }>;
  series2_label?: string;
  metrics: Record<string, string | number | null | undefined>;
  tables: GlobalRefTable[];
  tone: 'up' | 'down' | 'flat' | string;
  summary_text?: string;
  glassbox: {
    formula: string;
    substitution: string;
    lineage: {
      datasets: string[];
      as_of_date?: string | null;
      availability_note?: string;
      limitations?: string[];
    };
  } | null;
  rule_reading: GlobalRefRuleReading;
  related_news: GlobalRefRelatedNewsItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface GlobalRefSnapshotItem {
  category: GlobalRefCategory;
  key: string;
  status: string;
  label: string;
  summary_text: string;
  tone: 'up' | 'down' | 'flat' | string;
  as_of: string | null;
  reason?: string;
}

export interface GlobalRefSnapshotsPayload {
  count: number;
  snapshots: GlobalRefSnapshotItem[];
  writes_performed: boolean;
  llm_calls: number;
}

export interface GlobalRefAiBriefPayload {
  status: string;
  category: GlobalRefCategory;
  key: string;
  label?: string;
  as_of?: string | null;
  content?: string;
  model?: string;
  key_slot?: string;
  message?: string;
  caption?: string;
  llm_calls?: number;
}

export function fetchGlobalRefCatalog(params: {
  category: GlobalRefCategory;
  q?: string;
  limit?: number;
}): Promise<ApiResponse<GlobalRefCatalogPayload>> {
  const qs = new URLSearchParams({ category: params.category });
  if (params.q) qs.set('q', params.q);
  if (params.limit) qs.set('limit', String(params.limit));
  return getJson<ApiResponse<GlobalRefCatalogPayload>>(`/api/v2/global-ref/catalog?${qs.toString()}`);
}

export function fetchGlobalRefDetail(params: {
  category: GlobalRefCategory;
  key: string;
  seriesLimit?: number;
}): Promise<ApiResponse<GlobalRefDetailPayload>> {
  const qs = new URLSearchParams({ category: params.category, key: params.key });
  if (params.seriesLimit) qs.set('series_limit', String(params.seriesLimit));
  return getJson<ApiResponse<GlobalRefDetailPayload>>(`/api/v2/global-ref/detail?${qs.toString()}`);
}

export function fetchGlobalRefSnapshots(
  items: Array<{ category: GlobalRefCategory; key: string }>,
): Promise<ApiResponse<GlobalRefSnapshotsPayload>> {
  return postJson<ApiResponse<GlobalRefSnapshotsPayload>>('/api/v2/global-ref/snapshots', { items });
}

export function generateGlobalRefAiBrief(payload: {
  category: GlobalRefCategory;
  key: string;
  user_question?: string;
  confirm_paid_llm: boolean;
}): Promise<ApiResponse<GlobalRefAiBriefPayload>> {
  return postJson<ApiResponse<GlobalRefAiBriefPayload>>('/api/v2/global-ref/ai-brief', payload);
}
