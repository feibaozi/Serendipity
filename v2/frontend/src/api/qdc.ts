import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { PipelineRun } from './admin';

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

export interface QuantLakeStatus {
  configured: boolean;
  exists: boolean;
  pit_ready: boolean;
  pit_years: number[];
  latest_year: number | null;
  pit_file_count: number;
  pit_total_mb: number;
  style_factor_count: number;
  nlp_factor_count: number;
  latest_updated_at: string | null;
  status: 'ready' | 'empty' | 'missing_directory' | 'unconfigured' | string;
  writes_performed: boolean;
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
  quant_lake_status?: QuantLakeStatus | null;
  universe_snapshot_id?: string | null;
  scope_status?: string | null;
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
  include_domain_snapshots?: boolean;
  include_quant_pit_refresh?: boolean;
}

export function startQdcEodUpdate(
  payload: QdcEodUpdateOptions = {},
): Promise<ApiResponse<PipelineRun>> {
  const qdcEod: Record<string, unknown> = {
    include_news_import: payload.include_news_import ?? true,
    news_limit: payload.news_limit ?? 300,
    exclude_reposts: payload.exclude_reposts ?? true,
    include_brief_check: payload.include_brief_check ?? true,
    include_domain_snapshots: payload.include_domain_snapshots ?? true,
    include_quant_pit_refresh: payload.include_quant_pit_refresh ?? false,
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
