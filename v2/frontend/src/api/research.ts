import { getJson, postJson } from './http';
import type { ApiResponse } from './http';
import type { ChainOpportunity, ThemeReviewContext } from './domains';
import type { TradeSignalReviewFilters, TradeSignalSummaryGroup } from './stocks';
import type { SharedImpacts, StandardTargetImpacts } from './news';
import type { CreateThemeResearchPayload, DailyBriefComment, DailyBriefComparison, DailyBriefExplanation, DailyBriefFollowUpObservations, DailyBriefMarketBreadth, DailyBriefMarketEnvironment, DailyBriefOpportunity, DailyBriefResearchEvent, DailyBriefReviewHint, DailyBriefRiskFlag, DailyBriefSignal, DailyBriefTheme, HistoricalResearchEventSettlement, HistoricalSeedCandidates, HistoricalSeedCreation, ResearchAttribution, ResearchAttributionStock, ResearchCostSensitivity, ResearchReturnCurvePoint, ResearchReturnReview, ResearchStatisticalInference, UniverseScope } from './admin';

export interface BriefStandardImpacts extends StandardTargetImpacts {
  version: string;
  shared: SharedImpacts;
  navigation_contract: string;
  policy: { llm_calls: number; formal_score_adjustment: false; cross_object_aggregation: false;
    propagation_mode: string; source_tables: string[] };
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

export interface ResearchReviewRule {
  rule_id: string;
  label: string;
  status: 'hit' | 'miss' | string;
  threshold: string;
  observed: string;
  rationale: string;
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
    recent_breadth_series?: Array<{
      trade_date: string;
      amount?: number | null;
      amount_unit?: string | null;
      up_count?: number | null;
      down_count?: number | null;
    }> | null;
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
  confirmPaidLlm?: boolean;
} = {}): Promise<ApiResponse<DailyBriefComment>> {
  return postJson<ApiResponse<DailyBriefComment>>('/api/v2/research/daily-brief-comment', {
    trade_date: options.tradeDate || null,
    domain_id: options.domainId || null,
    limit: options.limit ?? 8,
    confirm_paid_llm: Boolean(options.confirmPaidLlm),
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

export function generateResearchEventAiReport(
  researchEventId: string,
  options: { confirmPaidLlm?: boolean } = {},
): Promise<ApiResponse<ResearchEventAiReport>> {
  return postJson<ApiResponse<ResearchEventAiReport>>(
    `/api/v2/research/events/${researchEventId}/ai-report`,
    { confirm_paid_llm: Boolean(options.confirmPaidLlm) },
  );
}

export type QuickCreateSourceSurface = 'stock' | 'backtest' | 'domain' | 'manual';

export interface QuickCreateResearchEventPayload {
  title: string;
  symbols: string[];
  hypothesis_note?: string;
  source_surface?: QuickCreateSourceSurface;
  domain_id?: string | null;
  theme_id?: string | null;
  entry_date?: string | null;
  benchmark_symbol?: string | null;
  benchmark_name?: string | null;
}

export interface QuickCreateResearchEventData extends ResearchEventDetail {
  created: boolean;
  already_exists: boolean;
  idempotency_key: string;
  llm_calls: number;
}

export function quickCreateResearchEvent(
  payload: QuickCreateResearchEventPayload,
): Promise<ApiResponse<QuickCreateResearchEventData>> {
  return postJson<ApiResponse<QuickCreateResearchEventData>>(
    '/api/v2/research/events/quick-create',
    payload,
  );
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
