import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { ScoreEvidenceDetail, ScoreFactorV2, StockEvidenceData } from './stocks';
import type { PipelineRun, PublishedBoardMemberObservation, ResearchStatisticalInference, SystemSectorDailyQuality } from './admin';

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
      volume?: number | null;
      amount?: number | null;
      pct_change: number | null;
      directory_pct_change: number | null;
      recent_5d_closes?: number[];
      observed_member_count: number;
      matched_member_count: number | null;
      unmatched_member_count: number | null;
      mainflow_observed_count?: number | null;
      mainflow_net_amount_sum?: number | null;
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

export interface QdcSectorRotationLeader {
  symbol: string;
  name: string;
  pct_chg: number | null;
  close: number | null;
  main_net_amount: number | null;
}

export interface QdcSectorRotationItem {
  board_code: string;
  name: string;
  classification: string | null;
  trade_date: string;
  close: number | null;
  amount: number | null;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_10d: number | null;
  ret_20d: number | null;
  excess_1d: number | null;
  excess_5d: number | null;
  excess_10d: number | null;
  excess_20d: number | null;
  observed_member_count: number;
  expected_member_count: number | null;
  member_ranking_ready: boolean;
  observed_priced_count: number;
  advance_count: number;
  decline_count: number;
  flat_count: number;
  advance_ratio_pct: number | null;
  mainflow_observed_count: number;
  main_net_amount_1d: number | null;
  main_net_amount_5d: number | null;
  main_net_ratio_1d: number | null;
  top_leaders: QdcSectorRotationLeader[];
}

export interface QdcSectorRotationData {
  trade_date: string | null;
  system: string;
  sector_type: 'all' | 'industry' | 'concept';
  sort_by: string;
  benchmark_code: string;
  benchmark_returns: {
    ret_1d: number | null;
    ret_5d: number | null;
    ret_10d: number | null;
    ret_20d: number | null;
  };
  total_boards: number;
  returned_count: number;
  expected_member_count: number | null;
  member_ranking_ready: boolean;
  observation_scope_note: string;
  items: QdcSectorRotationItem[];
}

export type QdcRotationSortKey =
  | 'ret_1d'
  | 'ret_5d'
  | 'ret_10d'
  | 'ret_20d'
  | 'excess_1d'
  | 'excess_5d'
  | 'main_net_amount_1d'
  | 'main_net_amount_5d'
  | 'advance_ratio_pct';

export function fetchQdcSectorRotation(options: {
  tradeDate?: string;
  sectorType?: 'all' | 'industry' | 'concept';
  limit?: number;
  sortBy?: QdcRotationSortKey;
} = {}): Promise<ApiResponse<QdcSectorRotationData>> {
  const query = new URLSearchParams();
  if (options.tradeDate) query.set('trade_date', options.tradeDate);
  if (options.sectorType) query.set('sector_type', options.sectorType);
  if (options.limit != null) query.set('limit', String(options.limit));
  if (options.sortBy) query.set('sort_by', options.sortBy);
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return getJson<ApiResponse<QdcSectorRotationData>>(`/api/v2/market-discovery/qdc-sector-rotation${suffix}`);
}

export type QdcRotationDynamicsSelectBy = 'amount' | 'ret_5d' | 'ret_1d';
export type QdcRrgQuadrant = 'leading' | 'weakening' | 'lagging' | 'improving' | 'unknown';

export interface QdcRotationDynamicsPoint {
  trade_day: string;
  close: number | null;
  ret_1d: number | null;
  amount: number | null;
  rs_ratio: number | null;
  rs_momentum: number | null;
}

export interface QdcRotationDynamicsBoard {
  board_code: string;
  name: string;
  classification: string | null;
  latest_amount: number | null;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_window: number | null;
  latest_rs_ratio: number | null;
  latest_rs_momentum: number | null;
  latest_quadrant: QdcRrgQuadrant;
  points: QdcRotationDynamicsPoint[];
}

export interface QdcRotationSpeedPoint {
  trade_day: string;
  rotation_speed: number | null;
  top5_crowding_pct: number | null;
  top5_retention_pct: number | null;
  valid_board_count: number;
  top1_board_code: string | null;
  top1_board_name: string | null;
  top1_ret_1d: number | null;
}

export interface QdcRotationRegimeSummary {
  regime_code: 'crowded_mainline' | 'transition' | 'electric_fan' | 'unavailable';
  regime_label: string;
  latest_speed: number | null;
  latest_crowding_pct: number | null;
  latest_retention_pct: number | null;
  strategy_hint: string;
}

export interface QdcSectorRotationDynamicsData {
  trade_date: string | null;
  system: string;
  sector_type: 'all' | 'industry' | 'concept';
  select_by: QdcRotationDynamicsSelectBy;
  exclude_meta_boards?: boolean;
  window_days: number;
  top_n: number;
  benchmark_code: string;
  total_boards: number;
  days: string[];
  boards: QdcRotationDynamicsBoard[];
  speed_series: QdcRotationSpeedPoint[];
  regime_summary: QdcRotationRegimeSummary;
  calendar_summary: {
    top3_king: { board_code: string; name: string; top3_days: number; total_days: number } | null;
    fastest_riser: { board_code: string; name: string; rank_gain: number } | null;
    fastest_fader: { board_code: string; name: string; rank_gain: number } | null;
  };
  expected_member_count: number | null;
  member_ranking_ready: boolean;
  observation_scope_note: string;
}

export function fetchQdcSectorRotationDynamics(options: {
  tradeDate?: string;
  sectorType?: 'all' | 'industry' | 'concept';
  windowDays?: number;
  topN?: number;
  selectBy?: QdcRotationDynamicsSelectBy;
  excludeMetaBoards?: boolean;
} = {}): Promise<ApiResponse<QdcSectorRotationDynamicsData>> {
  const query = new URLSearchParams();
  if (options.tradeDate) query.set('trade_date', options.tradeDate);
  if (options.sectorType) query.set('sector_type', options.sectorType);
  if (options.windowDays != null) query.set('window_days', String(options.windowDays));
  if (options.topN != null) query.set('top_n', String(options.topN));
  if (options.selectBy) query.set('select_by', options.selectBy);
  if (options.excludeMetaBoards != null) query.set('exclude_meta_boards', String(options.excludeMetaBoards));
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return getJson<ApiResponse<QdcSectorRotationDynamicsData>>(
    `/api/v2/market-discovery/qdc-sector-rotation/dynamics${suffix}`,
  );
}

export function createQdcBoardCandidate(params: {
  tradeDate: string;
  boardCodes: string[];
  note?: string;
}): Promise<ApiResponse<MarketDiscoveryCandidate>> {
  return postJson<ApiResponse<MarketDiscoveryCandidate>>('/api/v2/market-discovery/qdc-candidates', {
    trade_date: params.tradeDate,
    board_codes: params.boardCodes,
    note: params.note ?? null,
  });
}
