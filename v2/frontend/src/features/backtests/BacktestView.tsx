import React, { lazy, useEffect, useState } from 'react';
import { toast } from '../../components/ui';
import {
  evaluateBacktestOrderFacts,
  executeStaticBacktest,
  fetchBacktestAnalytics,
  fetchBacktestBenchmarkCoverage,
  fetchBacktestIndustryAttribution,
  fetchBacktestIndustryCurve,
  fetchBacktestLimitFactCoverage,
  fetchBacktestOrderFacts,
  fetchBacktestOrderSourceProbe,
  fetchBacktestReadiness,
  fetchStaticBacktest,
  fetchStaticBacktests,
  type BacktestAnalytics,
  type BacktestBenchmarkCoverage,
  type BacktestBulkDailyBackfillJob,
  type BacktestIndustryAttribution,
  type BacktestIndustryCurve,
  type BacktestLimitFactCoverage,
  type BacktestOrderFactCollection,
  type BacktestOrderSourceProbe,
  type BacktestReadiness,
  type BacktestRun,
  type BacktestRunSummary,
  type BacktestWeightMode,
  type PipelineRun,
} from '../../api/client';
import type { BacktestPanelProps } from '../../components/BacktestPanel';
import { BacktestPage } from '../backtest/BacktestPage';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import type { SectionKey } from '../shell/navigation';

const BacktestPanel = lazy(() =>
  import('../../components/BacktestPanel').then(({ BacktestPanel: Component }) => ({
    default: Component,
  })),
);

export function useBacktestWorkspaceState(pipelineRun: PipelineRun | null, enabled = true) {
  const bgTasks = useBackgroundTasks();
  const [backtestReadiness, setBacktestReadiness] = useState<BacktestReadiness | null>(null);
  const [backtestReadinessLoading, setBacktestReadinessLoading] = useState(false);
  const [backtestBenchmarkCoverage, setBacktestBenchmarkCoverage] = useState<BacktestBenchmarkCoverage | null>(null);
  const [backtestBenchmarkCoverageLoading, setBacktestBenchmarkCoverageLoading] = useState(false);
  const [backtestBenchmarkCoverageError, setBacktestBenchmarkCoverageError] = useState<string | null>(null);
  const [backtestLimitFactCoverage, setBacktestLimitFactCoverage] = useState<BacktestLimitFactCoverage | null>(null);
  const [backtestLimitFactLoading, setBacktestLimitFactLoading] = useState(false);
  const [backtestLimitFactError, setBacktestLimitFactError] = useState<string | null>(null);
  const [backtestOrderFacts, setBacktestOrderFacts] = useState<BacktestOrderFactCollection | null>(null);
  const [backtestOrderFactLoading, setBacktestOrderFactLoading] = useState(false);
  const [backtestOrderFactError, setBacktestOrderFactError] = useState<string | null>(null);
  const [backtestOrderSourceProbe, setBacktestOrderSourceProbe] = useState<BacktestOrderSourceProbe | null>(null);
  const [backtestOrderSourceProbeLoading, setBacktestOrderSourceProbeLoading] = useState(false);
  const [backtestOrderSourceProbeError, setBacktestOrderSourceProbeError] = useState<string | null>(null);
  const [backtestRun, setBacktestRun] = useState<BacktestRun | null>(null);
  const [backtestHistoricalRuns, setBacktestHistoricalRuns] = useState<BacktestRunSummary[]>([]);
  const [backtestHistoricalRunsLoading, setBacktestHistoricalRunsLoading] = useState(false);
  const [backtestHistoricalRunsError, setBacktestHistoricalRunsError] = useState<string | null>(null);
  const [backtestBulkBackfillJob] = useState<BacktestBulkDailyBackfillJob | null>(null);
  const [backtestBulkBackfillLoading] = useState(false);
  const [backtestBulkBackfillError, setBacktestBulkBackfillError] = useState<string | null>(null);
  const [selectedBacktestRunId, setSelectedBacktestRunId] = useState('');
  const [backtestAnalytics, setBacktestAnalytics] = useState<BacktestAnalytics | null>(null);
  const [backtestAnalyticsLoading, setBacktestAnalyticsLoading] = useState(false);
  const [backtestAnalyticsError, setBacktestAnalyticsError] = useState<string | null>(null);
  const [backtestIndustryAttribution, setBacktestIndustryAttribution] = useState<BacktestIndustryAttribution | null>(null);
  const [backtestIndustryAttributionLoading, setBacktestIndustryAttributionLoading] = useState(false);
  const [backtestIndustryAttributionError, setBacktestIndustryAttributionError] = useState<string | null>(null);
  const [backtestIndustryCurve, setBacktestIndustryCurve] = useState<BacktestIndustryCurve | null>(null);
  const [backtestIndustryCurveLoading, setBacktestIndustryCurveLoading] = useState(false);
  const [backtestIndustryCurveError, setBacktestIndustryCurveError] = useState<string | null>(null);
  const [backtestLoading, setBacktestLoading] = useState(false);
  const [backtestError, setBacktestError] = useState<string | null>(null);
  const initialParams = new URLSearchParams(window.location.search);
  const todayIso = new Date().toISOString().slice(0, 10);
  const thirtyDaysAgoIso = new Date(Date.now() - 30 * 86400 * 1000).toISOString().slice(0, 10);
  const [backtestEntryDate, setBacktestEntryDate] = useState(initialParams.get('entry_date') || thirtyDaysAgoIso);
  const [backtestEndDate, setBacktestEndDate] = useState(initialParams.get('end_date') || todayIso);
  const [backtestPricingMode, setBacktestPricingMode] = useState<'hfq' | 'raw'>('hfq');
  const [backtestBenchmarkCode, setBacktestBenchmarkCode] = useState('000300.XSHG');
  const [backtestSymbolsText, setBacktestSymbolsText] = useState(initialParams.get('symbols') || '600519,000001');
  const [backtestRebalanceFrequency, setBacktestRebalanceFrequency] = useState<'buy_and_hold' | 'weekly' | 'monthly'>('buy_and_hold');
  const [backtestWeightMode, setBacktestWeightMode] = useState<BacktestWeightMode>('equal');
  const [backtestCustomWeights, setBacktestCustomWeights] = useState<Record<string, number>>({});
  const [backtestStockNames, setBacktestStockNames] = useState<Record<string, string>>({});
  const [backtestCostModel, setBacktestCostModel] = useState<'zero' | 'simple_bps_v1'>('zero');
  const [backtestBuyCostBps, setBacktestBuyCostBps] = useState(0);
  const [backtestSellCostBps, setBacktestSellCostBps] = useState(0);
  const [backtestSlippageBps, setBacktestSlippageBps] = useState(0);
  const [backtestExecutionConstraintModel, setBacktestExecutionConstraintModel] = useState<
    'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2'
  >('a_share_fact_check_v2');

  function refreshBacktestHistory() {
    setBacktestHistoricalRunsLoading(true);
    setBacktestHistoricalRunsError(null);
    fetchStaticBacktests({ limit: 50 })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取历史回测列表失败');
        }
        setBacktestHistoricalRuns(result.data.runs ?? []);
      })
      .catch((err: Error) => setBacktestHistoricalRunsError(err.message))
      .finally(() => setBacktestHistoricalRunsLoading(false));
  }

  const historyLoadedOnceRef = React.useRef(false);
  useEffect(() => {
    if (!enabled || historyLoadedOnceRef.current) return;
    historyLoadedOnceRef.current = true;
    refreshBacktestHistory();
  }, [enabled]);

  function parsedBacktestSymbols(): string[] | undefined {
    const items = backtestSymbolsText
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    return items.length > 0 ? items : undefined;
  }

  function refreshBenchmarkCoverage(
    startDate = backtestEntryDate,
    endDate?: string,
    benchmarkOverride?: string,
  ) {
    const resolvedEndDate = endDate || backtestEndDate || startDate;
    if (!startDate || !resolvedEndDate) {
      setBacktestBenchmarkCoverage(null);
      return;
    }
    setBacktestBenchmarkCoverageLoading(true);
    setBacktestBenchmarkCoverageError(null);
    fetchBacktestBenchmarkCoverage({
      benchmarkCode: benchmarkOverride || backtestBenchmarkCode,
      startDate,
      endDate: resolvedEndDate,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || 'Benchmark coverage check failed');
        }
        setBacktestBenchmarkCoverage(result.data);
      })
      .catch((err: Error) => setBacktestBenchmarkCoverageError(err.message))
      .finally(() => setBacktestBenchmarkCoverageLoading(false));
  }

  function refreshSelectedBacktestLimitFacts() {
    const startDate = backtestEntryDate;
    const resolvedEndDate = backtestEndDate || startDate;
    if (!startDate || !resolvedEndDate) return;
    setBacktestLimitFactLoading(true);
    setBacktestLimitFactError(null);
    fetchBacktestLimitFactCoverage({ startDate, endDate: resolvedEndDate })
      .then((coverageResult) => {
        if (!coverageResult.ok || !coverageResult.data) {
          throw new Error(coverageResult.error || '读取 QDC 涨跌停事实覆盖失败');
        }
        setBacktestLimitFactCoverage(coverageResult.data);
      })
      .catch((err: Error) => setBacktestLimitFactError(err.message))
      .finally(() => setBacktestLimitFactLoading(false));
  }

  function refreshSelectedBacktestOrderFacts() {
    if (!backtestRun?.run_id) return;
    setBacktestOrderFactLoading(true);
    setBacktestOrderFactError(null);
    fetchBacktestOrderFacts(backtestRun.run_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取订单事实失败');
        setBacktestOrderFacts(result.data);
      })
      .catch((err: Error) => setBacktestOrderFactError(err.message))
      .finally(() => setBacktestOrderFactLoading(false));
  }

  function evaluateSelectedBacktestOrderFacts() {
    if (!backtestRun?.run_id) return;
    setBacktestOrderFactLoading(true);
    setBacktestOrderFactError(null);
    evaluateBacktestOrderFacts(backtestRun.run_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '评估订单事实失败');
        setBacktestRun(result.data);
      })
      .catch((err: Error) => setBacktestOrderFactError(err.message))
      .finally(() => setBacktestOrderFactLoading(false));
  }

  function refreshBacktestOrderSourceProbe() {
    setBacktestOrderSourceProbeLoading(true);
    setBacktestOrderSourceProbeError(null);
    fetchBacktestOrderSourceProbe()
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '检查订单数据源能力失败');
        setBacktestOrderSourceProbe(result.data);
      })
      .catch((err: Error) => setBacktestOrderSourceProbeError(err.message))
      .finally(() => setBacktestOrderSourceProbeLoading(false));
  }

  function refreshSelectedBacktestReadiness() {
    const effectiveEntry = backtestEntryDate;
    if (!effectiveEntry) return;
    setBacktestReadinessLoading(true);
    setBacktestError(null);
    fetchBacktestReadiness(
      undefined,
      backtestEndDate || undefined,
      'carry_forward_last_close',
      effectiveEntry,
      parsedBacktestSymbols(),
    )
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取回测准入失败');
        setBacktestReadiness(result.data);
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestReadinessLoading(false));
    refreshBenchmarkCoverage(effectiveEntry, backtestEndDate || undefined);
  }

  function startBacktestBulkBackfill() {
    setBacktestBulkBackfillError('QDC 原生双库模式下无需旧宇宙批量回填，请在系统管理执行今日盘后更新。');
  }

  function clearSelectedBacktestResult() {
    setBacktestRun(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    setBacktestAnalytics(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
  }

  function changeBacktestEndDate(value: string) {
    setBacktestEndDate(value);
    setBacktestReadiness(null);
    setBacktestBenchmarkCoverage(null);
    setBacktestBenchmarkCoverageError(null);
    setBacktestLimitFactCoverage(null);
    setBacktestLimitFactError(null);
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestError(null);
    refreshBenchmarkCoverage(undefined, value);
  }

  function clearBacktestCostResult() {
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestError(null);
  }

  function changeBacktestCostModel(value: 'zero' | 'simple_bps_v1') {
    setBacktestCostModel(value);
    if (value === 'zero') {
      setBacktestBuyCostBps(0);
      setBacktestSellCostBps(0);
      setBacktestSlippageBps(0);
    }
    clearBacktestCostResult();
  }

  function changeBacktestExecutionConstraintModel(
    value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2',
  ) {
    setBacktestExecutionConstraintModel(value);
    clearBacktestCostResult();
  }

  function refreshBacktestIndustryAttribution(level = 'l3') {
    if (!backtestRun?.run_id) return;
    setBacktestIndustryAttributionLoading(true);
    setBacktestIndustryAttributionError(null);
    fetchBacktestIndustryAttribution(backtestRun.run_id, level)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '行业归因读取失败');
        setBacktestIndustryAttribution(result.data);
      })
      .catch((err: Error) => setBacktestIndustryAttributionError(err.message))
      .finally(() => setBacktestIndustryAttributionLoading(false));
  }

  function refreshBacktestIndustryCurve(level = 'l3', mode = 'strict') {
    if (!backtestRun?.run_id) return;
    setBacktestIndustryCurveLoading(true);
    setBacktestIndustryCurveError(null);
    fetchBacktestIndustryCurve(backtestRun.run_id, level, mode)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '行业曲线读取失败');
        setBacktestIndustryCurve(result.data);
      })
      .catch((err: Error) => setBacktestIndustryCurveError(err.message))
      .finally(() => setBacktestIndustryCurveLoading(false));
  }

  function selectHistoricalBacktest(runId: string) {
    setSelectedBacktestRunId(runId);
    if (!runId) {
      clearSelectedBacktestResult();
      return;
    }
    setBacktestLoading(true);
    setBacktestError(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    fetchStaticBacktest(runId)
      .then((runResult) => {
        if (!runResult.ok || !runResult.data) throw new Error(runResult.error || '读取历史回测失败');
        const loadedRun = runResult.data;
        const requestedEnd = loadedRun.requested_end_date || loadedRun.exit_date;
        setBacktestRun(loadedRun);
        setBacktestEntryDate(loadedRun.entry_date);
        setBacktestEndDate(requestedEnd);
        setBacktestPricingMode(loadedRun.pricing_mode === 'raw' ? 'raw' : 'hfq');
        setBacktestExecutionConstraintModel(
          loadedRun.execution_constraint_model === 'a_share_fact_check_v2'
            ? 'a_share_fact_check_v2'
            : loadedRun.execution_constraint_model === 'a_share_fact_check_v1'
              ? 'a_share_fact_check_v1'
              : 'valuation_only',
        );
        return Promise.all([
          fetchBacktestAnalytics(runId),
          fetchBacktestBenchmarkCoverage({ startDate: loadedRun.entry_date, endDate: loadedRun.exit_date }),
        ]);
      })
      .then(([analyticsResult, benchmarkResult]) => {
        if (analyticsResult.ok && analyticsResult.data) setBacktestAnalytics(analyticsResult.data);
        else setBacktestAnalyticsError(analyticsResult.error || '读取历史回测分析失败');
        if (benchmarkResult.ok && benchmarkResult.data) setBacktestBenchmarkCoverage(benchmarkResult.data);
        else setBacktestBenchmarkCoverageError(benchmarkResult.error || '读取基准覆盖失败');
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestLoading(false));
  }

  function applyScenarioPreset(preset: {
    symbols: string[];
    entryDate?: string;
    endDate?: string;
    weights?: Record<string, number> | null;
    weightMode?: BacktestWeightMode;
    stockNames?: Record<string, string>;
  }) {
    if (preset.symbols.length > 0) {
      setBacktestSymbolsText(preset.symbols.join(','));
    }
    if (preset.entryDate) {
      setBacktestEntryDate(preset.entryDate);
    }
    if (preset.endDate) {
      setBacktestEndDate(preset.endDate);
    }
    if (preset.stockNames) {
      setBacktestStockNames((prev) => ({ ...prev, ...preset.stockNames }));
    }
    if (preset.weightMode) {
      setBacktestWeightMode(preset.weightMode);
    }
    if (preset.weights) {
      setBacktestCustomWeights(preset.weights);
    }
    setBacktestReadiness(null);
    clearBacktestCostResult();
  }

  function runStaticBacktest(pricingModeOverride?: 'hfq' | 'raw') {
    const entryDate = backtestEntryDate;
    const resolvedPricingMode = pricingModeOverride ?? backtestPricingMode;
    if (!entryDate) return;
    setBacktestLoading(true);
    setBacktestError(null);
    if (!pricingModeOverride) {
      setBacktestAnalytics(null);
      setBacktestAnalyticsError(null);
    }
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    setBacktestAnalyticsLoading(false);
    const btTaskId = bgTasks.registerTask({
      id: `backtest_run:${Date.now()}`,
      kind: 'backtest_run',
      title: `投资检验验算 (${entryDate})`,
      stageText: `正在计算 ${resolvedPricingMode} 净值与单票贡献…`,
      targetView: 'backtest',
    });
    const parsedSyms = parsedBacktestSymbols();
    const customWeightsPayload: Record<string, number> | undefined =
      backtestWeightMode === 'custom' && parsedSyms && parsedSyms.length > 0
        ? Object.fromEntries(
            parsedSyms
              .map((s): [string, number] => [s, Number(backtestCustomWeights[s] ?? backtestCustomWeights[s.split('.')[0]] ?? 0)])
              .filter(([, v]) => Number.isFinite(v) && v > 0),
          )
        : undefined;
    executeStaticBacktest({
      entry_date: entryDate,
      end_date: backtestEndDate || entryDate,
      valuation_policy: 'carry_forward_last_close',
      pricing_mode: resolvedPricingMode,
      benchmark_code: backtestBenchmarkCode,
      symbols: parsedSyms,
      rebalance_frequency: backtestRebalanceFrequency,
      weight_mode: backtestWeightMode,
      custom_weights: customWeightsPayload && Object.keys(customWeightsPayload).length > 0 ? customWeightsPayload : null,
      cost_model: backtestCostModel,
      buy_cost_bps: backtestCostModel === 'simple_bps_v1' ? backtestBuyCostBps : 0,
      sell_cost_bps: backtestCostModel === 'simple_bps_v1' ? backtestSellCostBps : 0,
      slippage_bps: backtestCostModel === 'simple_bps_v1' ? backtestSlippageBps : 0,
      execution_constraint_model: backtestExecutionConstraintModel,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '回测执行失败');
        setBacktestRun(result.data);
        setSelectedBacktestRunId(result.data.run_id);
        setBacktestHistoricalRuns((previous) => [
          result.data as BacktestRunSummary,
          ...previous.filter((item) => item.run_id !== result.data?.run_id),
        ]);
        const netRet = Number(result.data.summary?.net_return_pct ?? result.data.summary?.gross_return_pct);
        bgTasks.completeTask(btTaskId, {
          stageText: `${result.data.position_count} 只标的${Number.isFinite(netRet) ? ` · 收益 ${netRet > 0 ? '+' : ''}${netRet.toFixed(2)}%` : ''}`,
        });
        toast.success(
          `静态回测完成（${resolvedPricingMode}）`,
          {
            description: `${result.data.entry_date} → ${result.data.exit_date} · ${result.data.position_count} 只标的${Number.isFinite(netRet) ? ` · 收益 ${netRet > 0 ? '+' : ''}${netRet.toFixed(2)}%` : ''}`,
          },
        );
        setBacktestAnalyticsLoading(true);
        fetchBacktestAnalytics(result.data.run_id)
          .then((analyticsResult) => {
            if (!analyticsResult.ok || !analyticsResult.data) throw new Error(analyticsResult.error || '读取回测分析失败');
            setBacktestAnalytics(analyticsResult.data);
          })
          .catch((analyticsError: Error) => setBacktestAnalyticsError(analyticsError.message))
          .finally(() => setBacktestAnalyticsLoading(false));
        fetchBacktestIndustryAttribution(result.data.run_id, 'l1')
          .then((attrResult) => {
            if (attrResult.ok && attrResult.data) setBacktestIndustryAttribution(attrResult.data);
          })
          .catch(() => undefined);
      })
      .catch((err: Error) => {
        bgTasks.failTask(btTaskId, err.message);
        setBacktestError(err.message);
        toast.error('静态回测执行失败', { description: err.message });
      })
      .finally(() => setBacktestLoading(false));
  }

  function quickSwitchPricingMode(nextMode: 'hfq' | 'raw') {
    setBacktestPricingMode(nextMode);
    if (!backtestRun || backtestLoading) return;
    if (backtestRun.pricing_mode === nextMode) return;
    if (backtestReadiness?.strict_ready) {
      runStaticBacktest(nextMode);
    }
  }

  const panelProps: Omit<BacktestPanelProps, 'section'> = {
      coverage: null,
      scope: null,
      readiness: backtestReadiness,
      benchmarkCoverage: backtestBenchmarkCoverage,
      benchmarkCoverageLoading: backtestBenchmarkCoverageLoading,
      benchmarkCoverageError: backtestBenchmarkCoverageError,
      limitFactCoverage: backtestLimitFactCoverage,
      limitFactLoading: backtestLimitFactLoading,
      limitFactError: backtestLimitFactError,
      orderFacts: backtestOrderFacts,
      orderFactLoading: backtestOrderFactLoading,
      orderFactError: backtestOrderFactError,
      orderSourceProbe: backtestOrderSourceProbe,
      orderSourceProbeLoading: backtestOrderSourceProbeLoading,
      orderSourceProbeError: backtestOrderSourceProbeError,
      run: backtestRun,
      historicalSignalReplayRun: pipelineRun,
      historicalScoringLinkageReplay: null,
      historicalResearchEventLinkage: null,
      analytics: backtestAnalytics,
      analyticsLoading: backtestAnalyticsLoading,
      analyticsError: backtestAnalyticsError,
      industryAttribution: backtestIndustryAttribution,
      industryAttributionLoading: backtestIndustryAttributionLoading,
      industryAttributionError: backtestIndustryAttributionError,
      industryCurve: backtestIndustryCurve,
      industryCurveLoading: backtestIndustryCurveLoading,
      industryCurveError: backtestIndustryCurveError,
      historicalRuns: backtestHistoricalRuns,
      selectedRunId: selectedBacktestRunId,
      historicalRunsLoading: backtestHistoricalRunsLoading,
      historicalRunsError: backtestHistoricalRunsError,
      onRefreshHistoricalRuns: refreshBacktestHistory,
      bulkBackfillJob: backtestBulkBackfillJob,
      bulkBackfillLoading: backtestBulkBackfillLoading,
      bulkBackfillError: backtestBulkBackfillError,
      onStartBulkBackfill: startBacktestBulkBackfill,
      entryDate: backtestEntryDate,
      onEntryDateChange: (value: string) => {
        setBacktestEntryDate(value);
        setBacktestReadiness(null);
        clearBacktestCostResult();
      },
      pricingMode: backtestPricingMode,
      onPricingModeChange: (value: 'hfq' | 'raw') => {
        setBacktestPricingMode(value);
        clearBacktestCostResult();
      },
      onQuickSwitchPricingMode: quickSwitchPricingMode,
      benchmarkCode: backtestBenchmarkCode,
      onBenchmarkCodeChange: (value: string) => {
        setBacktestBenchmarkCode(value);
        clearBacktestCostResult();
        refreshBenchmarkCoverage(undefined, undefined, value);
      },
      symbolsText: backtestSymbolsText,
      onSymbolsTextChange: (value: string) => {
        setBacktestSymbolsText(value);
        setBacktestReadiness(null);
        clearBacktestCostResult();
      },
      rebalanceFrequency: backtestRebalanceFrequency,
      onRebalanceFrequencyChange: (value: 'buy_and_hold' | 'weekly' | 'monthly') => {
        setBacktestRebalanceFrequency(value);
        clearBacktestCostResult();
      },
      weightMode: backtestWeightMode,
      onWeightModeChange: (value: BacktestWeightMode) => {
        setBacktestWeightMode(value);
        clearBacktestCostResult();
      },
      customWeights: backtestCustomWeights,
      onCustomWeightsChange: (next: Record<string, number>) => {
        setBacktestCustomWeights(next);
      },
      onApplyScenarioPreset: applyScenarioPreset,
      stockNamesMap: backtestStockNames,
      endDate: backtestEndDate,
      costModel: backtestCostModel,
      buyCostBps: backtestBuyCostBps,
      sellCostBps: backtestSellCostBps,
      slippageBps: backtestSlippageBps,
      executionConstraintModel: backtestExecutionConstraintModel,
      loading: backtestLoading,
      readinessLoading: backtestReadinessLoading,
      error: backtestError,
      onEndDateChange: changeBacktestEndDate,
      onRefreshReadiness: refreshSelectedBacktestReadiness,
      onRefreshBenchmarkCoverage: () => refreshBenchmarkCoverage(),
      onRefreshLimitFacts: refreshSelectedBacktestLimitFacts,
      onRefreshOrderFacts: refreshSelectedBacktestOrderFacts,
      onEvaluateOrderFacts: evaluateSelectedBacktestOrderFacts,
      onRefreshOrderSourceProbe: refreshBacktestOrderSourceProbe,
      onRefreshIndustryAttribution: refreshBacktestIndustryAttribution,
      onRefreshIndustryCurve: refreshBacktestIndustryCurve,
      onSelectHistoricalRun: selectHistoricalBacktest,
      onCostModelChange: changeBacktestCostModel,
      onBuyCostBpsChange: (value: number) => {
        setBacktestBuyCostBps(value);
        clearBacktestCostResult();
      },
      onSellCostBpsChange: (value: number) => {
        setBacktestSellCostBps(value);
        clearBacktestCostResult();
      },
      onSlippageBpsChange: (value: number) => {
        setBacktestSlippageBps(value);
        clearBacktestCostResult();
      },
      onExecutionConstraintModelChange: changeBacktestExecutionConstraintModel,
      onRun: () => runStaticBacktest(),
  };

  return {
    backtestEndDate,
    panelProps,
  };
}

export function BacktestView({
  section,
  panelProps,
  onPickStock,
}: {
  section: SectionKey;
  panelProps: Omit<BacktestPanelProps, 'section'>;
  onPickStock?: (stockCode: string) => void;
}) {
  return (
    <BacktestPage
      components={{ BacktestPanel }}
      context={{ section, panelProps: { ...panelProps, onPickStock } }}
    />
  );
}
