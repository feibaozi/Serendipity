import type {
  BacktestAnalytics,
  BacktestBenchmarkCoverage,
  BacktestBulkDailyBackfillJob,
  BacktestIndustryAttribution,
  BacktestIndustryCurve,
  BacktestLimitFactCoverage,
  BacktestOrderFactCollection,
  BacktestOrderSourceProbe,
  BacktestReadiness,
  BacktestRebalanceFrequency,
  BacktestRun,
  BacktestRunSummary,
  BacktestWeightMode,
  HistoricalResearchEventLinkage,
  HistoricalScoringLinkageReplay,
  PipelineRun,
  UniverseCoverage,
  UniverseScope,
} from '../../api/client';

export interface BacktestPanelProps {
  coverage: UniverseCoverage | null;
  scope: UniverseScope | null;
  readiness: BacktestReadiness | null;
  benchmarkCoverage: BacktestBenchmarkCoverage | null;
  benchmarkCoverageLoading: boolean;
  benchmarkCoverageError: string | null;
  limitFactCoverage: BacktestLimitFactCoverage | null;
  limitFactLoading: boolean;
  limitFactError: string | null;
  orderFacts: BacktestOrderFactCollection | null;
  orderFactLoading: boolean;
  orderFactError: string | null;
  orderSourceProbe: BacktestOrderSourceProbe | null;
  orderSourceProbeLoading: boolean;
  orderSourceProbeError: string | null;
  run: BacktestRun | null;
  historicalSignalReplayRun: PipelineRun | null;
  historicalScoringLinkageReplay: HistoricalScoringLinkageReplay | null;
  historicalResearchEventLinkage: HistoricalResearchEventLinkage | null;
  analytics: BacktestAnalytics | null;
  analyticsLoading: boolean;
  analyticsError: string | null;
  industryAttribution: BacktestIndustryAttribution | null;
  industryAttributionLoading: boolean;
  industryAttributionError: string | null;
  industryCurve: BacktestIndustryCurve | null;
  industryCurveLoading: boolean;
  industryCurveError: string | null;
  historicalRuns: BacktestRunSummary[];
  selectedRunId: string;
  historicalRunsLoading: boolean;
  historicalRunsError: string | null;
  onRefreshHistoricalRuns: () => void;
  bulkBackfillJob: BacktestBulkDailyBackfillJob | null;
  bulkBackfillLoading: boolean;
  bulkBackfillError: string | null;
  onStartBulkBackfill: () => void;
  entryDate?: string;
  onEntryDateChange?: (value: string) => void;
  pricingMode?: 'hfq' | 'raw';
  onPricingModeChange?: (value: 'hfq' | 'raw') => void;
  onQuickSwitchPricingMode?: (value: 'hfq' | 'raw') => void;
  benchmarkCode?: string;
  onBenchmarkCodeChange?: (value: string) => void;
  symbolsText?: string;
  onSymbolsTextChange?: (value: string) => void;
  rebalanceFrequency?: BacktestRebalanceFrequency;
  onRebalanceFrequencyChange?: (value: BacktestRebalanceFrequency) => void;
  weightMode?: BacktestWeightMode;
  onWeightModeChange?: (value: BacktestWeightMode) => void;
  customWeights?: Record<string, number>;
  onCustomWeightsChange?: (next: Record<string, number>) => void;
  onApplyScenarioPreset?: (preset: {
    symbols: string[];
    entryDate?: string;
    endDate?: string;
    weights?: Record<string, number> | null;
    weightMode?: BacktestWeightMode;
    stockNames?: Record<string, string>;
  }) => void;
  stockNamesMap?: Record<string, string>;
  onPickStock?: (stockCode: string) => void;
  endDate: string;
  costModel: 'zero' | 'simple_bps_v1';
  buyCostBps: number;
  sellCostBps: number;
  slippageBps: number;
  executionConstraintModel: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
  loading: boolean;
  readinessLoading: boolean;
  error: string | null;
  onEndDateChange: (value: string) => void;
  onSelectSnapshot?: (snapshotId: string) => void;
  onRefreshReadiness: () => void;
  onRefreshBenchmarkCoverage: () => void;
  onRefreshLimitFacts: () => void;
  onRefreshOrderFacts: () => void;
  onEvaluateOrderFacts: () => void;
  onRefreshOrderSourceProbe: () => void;
  onRefreshIndustryAttribution: (level: string) => void;
  onRefreshIndustryCurve: (level: string, mode: string) => void;
  onSelectHistoricalRun: (runId: string) => void;
  onCostModelChange: (value: 'zero' | 'simple_bps_v1') => void;
  onBuyCostBpsChange: (value: number) => void;
  onSellCostBpsChange: (value: number) => void;
  onSlippageBpsChange: (value: number) => void;
  onExecutionConstraintModelChange: (value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2') => void;
  onRun: () => void;
  section: 'run' | 'result' | 'attribution';
}

export function numberValue(value: unknown, digits = 2): string {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

export function summaryNumber(summary: Record<string, unknown> | undefined, key: string, digits = 2): string {
  return numberValue(summary?.[key], digits);
}

export function policyLabel(value: unknown, fallback = '-'): string {
  return typeof value === 'string' && value ? value : fallback;
}

export function dateLabel(value: string | null | undefined): string {
  return value || '-';
}
