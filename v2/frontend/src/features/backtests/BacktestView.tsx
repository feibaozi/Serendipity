import { lazy, useEffect, useState } from 'react';
import { toast } from '../../components/ui';
import {
  evaluateBacktestOrderFacts,
  executeStaticBacktest,
  fetchBacktestAnalytics,
  fetchBacktestBenchmarkCoverage,
  fetchBacktestBulkDailyBackfill,
  fetchBacktestIndustryAttribution,
  fetchBacktestIndustryCurve,
  fetchBacktestLimitFactCoverage,
  fetchBacktestOrderFacts,
  fetchBacktestOrderSourceProbe,
  fetchBacktestReadiness,
  fetchStaticBacktest,
  fetchStaticBacktests,
  fetchUniverseScope,
  refreshBacktestLimitFacts as refreshBacktestLimitFactsApi,
  startBacktestBulkDailyBackfill,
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
  type PipelineRun,
  type UniverseScope,
} from '../../api/client';
import { BacktestPage } from '../backtest/BacktestPage';
import type { SectionKey } from '../shell/navigation';

const BacktestPanel = lazy(() =>
  import('../../components/BacktestPanel').then(({ BacktestPanel: Component }) => ({
    default: Component,
  })),
);

export function useBacktestWorkspaceState(pipelineRun: PipelineRun | null) {
  const [universeScopeId, setUniverseScopeId] = useState('');
  const [universeScope, setUniverseScope] = useState<UniverseScope | null>(null);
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
  const [backtestBulkBackfillJob, setBacktestBulkBackfillJob] = useState<BacktestBulkDailyBackfillJob | null>(null);
  const [backtestBulkBackfillLoading, setBacktestBulkBackfillLoading] = useState(false);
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
  const [backtestEntryDate, setBacktestEntryDate] = useState(initialParams.get('entry_date') || '2026-06-15');
  const [backtestEndDate, setBacktestEndDate] = useState(initialParams.get('end_date') || '2026-07-15');
  const [backtestPricingMode, setBacktestPricingMode] = useState<'hfq' | 'raw'>('hfq');
  const [backtestBenchmarkCode, setBacktestBenchmarkCode] = useState('000300.XSHG');
  const [backtestSymbolsText, setBacktestSymbolsText] = useState(initialParams.get('symbols') || '600519,000001');
  const [backtestRebalanceFrequency, setBacktestRebalanceFrequency] = useState<'buy_and_hold' | 'weekly' | 'monthly'>('buy_and_hold');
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

  function refreshUniverseScope(snapshotId = universeScopeId, endDateOverride?: string) {
    const resolvedEndDate = endDateOverride || backtestEndDate;
    if (!snapshotId) {
      setBacktestReadiness(null);
      setBacktestReadinessLoading(false);
      setBacktestBenchmarkCoverage(null);
      setBacktestBenchmarkCoverageError(null);
      fetchUniverseScope()
        .then((result) => {
          if (!result.ok || !result.data) {
            throw new Error(result.error || '解析宇宙作用域失败');
          }
          setUniverseScope(result.data);
          setBacktestBenchmarkCoverage(null);
          setBacktestBenchmarkCoverageError(null);
        })
        .catch(() => undefined);
      return;
    }
    setBacktestReadinessLoading(true);
    Promise.all([
      fetchUniverseScope(snapshotId),
      fetchBacktestReadiness(snapshotId, resolvedEndDate || undefined, 'carry_forward_last_close'),
    ])
      .then(([scopeResult, readinessResult]) => {
        if (!scopeResult.ok || !scopeResult.data) {
          throw new Error(scopeResult.error || '解析宇宙作用域失败');
        }
        setUniverseScope(scopeResult.data);
        if (!readinessResult.ok || !readinessResult.data) {
          throw new Error(readinessResult.error || '读取回测准入失败');
        }
        setBacktestReadiness(readinessResult.data);
        refreshBenchmarkCoverage(
          String(scopeResult.data.snapshot?.as_of_date ?? ''),
          resolvedEndDate || String(scopeResult.data.snapshot?.as_of_date ?? ''),
        );
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestReadinessLoading(false));
  }

  useEffect(() => {
    refreshBacktestHistory();
    refreshUniverseScope('');
  }, []);

  useEffect(() => {
    const snapshotDate = String(universeScope?.snapshot?.as_of_date ?? '');
    if (snapshotDate) {
      setBacktestEndDate((previous) => (previous && previous >= snapshotDate ? previous : snapshotDate));
    } else {
      setBacktestEndDate('2026-07-15');
    }
    setBacktestRun(null);
    setBacktestAnalytics(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestError(null);
  }, [universeScopeId, universeScope?.snapshot?.as_of_date]);

  function parsedBacktestSymbols(): string[] | undefined {
    const items = backtestSymbolsText
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    return items.length > 0 ? items : undefined;
  }

  function refreshBenchmarkCoverage(
    startDate = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? ''),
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
    const startDate = String(universeScope?.snapshot?.as_of_date ?? '');
    const resolvedEndDate = backtestEndDate || startDate;
    if (!startDate || !resolvedEndDate) return;
    setBacktestLimitFactLoading(true);
    setBacktestLimitFactError(null);
    refreshBacktestLimitFactsApi({ startDate, endDate: resolvedEndDate })
      .then((refreshResult) => {
        if (!refreshResult.ok) throw new Error(refreshResult.error || '抓取涨跌停事实失败');
        return fetchBacktestLimitFactCoverage({ startDate, endDate: resolvedEndDate });
      })
      .then((coverageResult) => {
        if (!coverageResult.ok || !coverageResult.data) {
          throw new Error(coverageResult.error || '读取涨跌停事实覆盖失败');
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
    const effectiveEntry = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? '');
    const effectiveSnap = universeScopeId || (effectiveEntry ? `qdc_universe:${effectiveEntry}` : '');
    if (!effectiveSnap && !effectiveEntry) return;
    setBacktestReadinessLoading(true);
    setBacktestError(null);
    fetchBacktestReadiness(
      effectiveSnap || undefined,
      backtestEndDate || undefined,
      'carry_forward_last_close',
      effectiveEntry || undefined,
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

  function pollBacktestBulkBackfill(jobId: string, attempt = 0) {
    fetchBacktestBulkDailyBackfill(jobId)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取日行情回填状态失败');
        const job = result.data;
        setBacktestBulkBackfillJob(job);
        if (['queued', 'running'].includes(job.status) && attempt < 180) {
          window.setTimeout(() => pollBacktestBulkBackfill(jobId, attempt + 1), 2000);
          return;
        }
        setBacktestBulkBackfillLoading(false);
        if (job.status === 'succeeded' || job.status === 'partial') {
          refreshSelectedBacktestReadiness();
        }
      })
      .catch((err: Error) => {
        setBacktestBulkBackfillError(err.message);
        setBacktestBulkBackfillLoading(false);
      });
  }

  function startBacktestBulkBackfill() {
    if (!universeScopeId) return;
    setBacktestBulkBackfillLoading(true);
    setBacktestBulkBackfillError(null);
    startBacktestBulkDailyBackfill({
      universe_snapshot_id: universeScopeId,
      start_date: String(universeScope?.snapshot?.as_of_date ?? ''),
      end_date: backtestEndDate || undefined,
      max_retries: 2,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '启动日行情批量回填失败');
        setBacktestBulkBackfillJob(result.data);
        pollBacktestBulkBackfill(result.data.job_id);
      })
      .catch((err: Error) => {
        setBacktestBulkBackfillError(err.message);
        setBacktestBulkBackfillLoading(false);
      });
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
        setUniverseScopeId(loadedRun.universe_snapshot_id);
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
        if (!String(loadedRun.universe_snapshot_id || '').startsWith('qdc_universe:')) {
          refreshUniverseScope(loadedRun.universe_snapshot_id, requestedEnd);
        }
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

  function runStaticBacktest(pricingModeOverride?: 'hfq' | 'raw') {
    const entryDate = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? '');
    const effectiveSnap = universeScopeId || (entryDate ? `qdc_universe:${entryDate}` : '');
    const resolvedPricingMode = pricingModeOverride ?? backtestPricingMode;
    if ((!effectiveSnap && !entryDate) || !entryDate || (!pricingModeOverride && !backtestReadiness?.strict_ready)) return;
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
    executeStaticBacktest({
      universe_snapshot_id: effectiveSnap || undefined,
      entry_date: entryDate,
      end_date: backtestEndDate || entryDate,
      valuation_policy: 'carry_forward_last_close',
      pricing_mode: resolvedPricingMode,
      benchmark_code: backtestBenchmarkCode,
      symbols: parsedBacktestSymbols(),
      rebalance_frequency: backtestRebalanceFrequency,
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

  function selectUniverseScope(snapshotId: string) {
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestLimitFactCoverage(null);
    setBacktestLimitFactError(null);
    setUniverseScopeId(snapshotId);
    refreshUniverseScope(snapshotId);
  }

  return {
    universeScopeId,
    backtestEndDate,
    panelProps: {
      coverage: null,
      scope: universeScope,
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
      onSelectSnapshot: selectUniverseScope,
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
    },
  };
}

export function BacktestView({
  section,
  panelProps,
}: {
  section: SectionKey;
  panelProps: Record<string, any>;
}) {
  return (
    <BacktestPage
      components={{ BacktestPanel }}
      context={{ section, panelProps }}
    />
  );
}
