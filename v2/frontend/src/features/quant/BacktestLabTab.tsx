import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import {
  AlertOctagon,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  GitCompareArrows,
  LineChart,
  Play,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import type { CompareCarryContext } from '../../api/stocks';
import {
  fetchQuantBacktestBlockedOrders,
  fetchQuantBacktestBrinson,
  fetchQuantBacktestCapacity,
  fetchQuantBacktestDetail,
  fetchQuantBacktestPositions,
  fetchQuantBacktests,
  fetchQuantBacktestTrades,
  fetchQuantRegimeArchive,
  fetchQuantStrategies,
  fetchQuantTrialLedger,
  runQuantBacktest,
  type QuantBacktestRunItem,
  type QuantBlockedOrderRecord,
  type QuantBrinsonResponse,
  type QuantCapacityResponse,
  type QuantPositionRecord,
  type QuantRegimeArchiveItem,
  type QuantStrategyListItem,
  type QuantStrategyProfile,
  type QuantTradeRecord,
  type QuantTrialLedgerResponse,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import { HedgeAndAssetPanel } from './HedgeAndAssetPanel';
import { CopilotPostmortemCard, type AiTuningDraftPayload } from './CopilotPostmortemCard';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import { evaluateBacktestVerdict, type BacktestEvalTrack } from './quantVerdictEngine';
import { BacktestRigorPanels } from './BacktestRigorPanels';
import { BacktestAdaptiveEvalCard } from './BacktestAdaptiveEvalCard';
import { MarketRegimeArchivePanel } from './MarketRegimeArchivePanel';
import { useRequestGuard } from './useLatestAsync';

interface BacktestLabTabProps {
  initialStrategyId?: string;
  refreshTick: number;
  onSendRunToAttribution?: (runId: string) => void;
  onApplyAiPatchToBuilder?: (draft: AiTuningDraftPayload) => void;
  onOpenStock?: (symbol: string) => void;
  onCarryToCompare?: (ctx: CompareCarryContext) => void;
}

const CURVE_PALETTE = ['#3b82f6', '#10b981', '#f59e0b', '#ec4899', '#8b5cf6'];

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return v.toFixed(digits);
}

function getRunTrackLabel(run: QuantBacktestRunItem): string {
  if (run.capabilities?.mode_label) return run.capabilities.mode_label;
  const track = run.kpis?.pod_track_type;
  if (track === 'multi_pod' || run.universe_id === 'MULTI_POD') return 'Multi-Pod';
  if (track === 'multi_asset_etf') return 'ETF 轮动';
  if (track === 'multi_asset_cb') return '转债轮动';
  if (track === 'futures_hedge') return '期货对冲';
  return run.engine_type === 'event_astock' ? '高保真' : '向量化';
}

function isCompositeOrNonStockRun(run: QuantBacktestRunItem | undefined): boolean {
  if (!run) return false;
  if (run.capabilities) return !run.capabilities.can_stock_attribution;
  const track = run.kpis?.pod_track_type;
  return (
    track === 'multi_pod' ||
    track === 'multi_asset_etf' ||
    track === 'multi_asset_cb' ||
    track === 'futures_hedge' ||
    run.universe_id === 'MULTI_POD'
  );
}

function QuantSvgChart({
  option,
  height,
  testId,
  marginTop,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
  marginTop?: number;
}) {
  return (
    <QuantProSvgChart
      option={option}
      height={height}
      testId={testId}
      marginTop={marginTop}
      enableZoom={testId === 'quant-bt-nav-chart'}
    />
  );
}

export function BacktestLabTab({
  initialStrategyId,
  refreshTick,
  onSendRunToAttribution,
  onApplyAiPatchToBuilder,
  onOpenStock,
  onCarryToCompare,
}: BacktestLabTabProps) {
  const bgTasks = useBackgroundTasks();
  const [strategies, setStrategies] = useState<QuantStrategyListItem[]>([]);
  const [runs, setRuns] = useState<QuantBacktestRunItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);

  // Launcher params
  const [strategyId, setStrategyId] = useState(initialStrategyId || '');
  const [engineType, setEngineType] = useState<'vectorized' | 'event_astock'>('event_astock');
  const [benchmarkCode, setBenchmarkCode] = useState('000300.XSHG');
  const [initialCapital, setInitialCapital] = useState(1_000_000);
  const [priceMode, setPriceMode] = useState<'next_open' | 'vwap' | 'close'>('next_open');
  const [excludeUnlockGt, setExcludeUnlockGt] = useState<string>('');
  const [strategyProfile, setStrategyProfile] = useState<QuantStrategyProfile>('auto');
  const [oosSplitDate, setOosSplitDate] = useState<string>('');
  const [riskFreeRatePct, setRiskFreeRatePct] = useState<number>(2.0);
  const [stopLossPct, setStopLossPct] = useState<string>('');
  const [trailingActivatePct, setTrailingActivatePct] = useState<string>('');
  const [trailingDrawdownPct, setTrailingDrawdownPct] = useState<string>('');
  const [holdPrevLimitUp, setHoldPrevLimitUp] = useState<boolean>(false);
  const [cashParkingMode, setCashParkingMode] = useState<'none' | 'rf_rate' | 'etf'>('none');
  const [cashParkingSymbol, setCashParkingSymbol] = useState<string>('511880.XSHG');
  // Multi-Pod backtest override params (active when selected strategy is multi_pod)
  const [mpStartDate, setMpStartDate] = useState<string>('');
  const [mpEndDate, setMpEndDate] = useState<string>('');
  const [evalTrack, setEvalTrack] = useState<BacktestEvalTrack>('auto');
  const [regimeOptions, setRegimeOptions] = useState<QuantRegimeArchiveItem[]>([]);
  const [subView, setSubView] = useState<'backtest' | 'regime_archive'>('backtest');
  const [focusedRegimeId, setFocusedRegimeId] = useState<string | null>(null);
  const [mpDdEnabled, setMpDdEnabled] = useState<boolean>(true);
  const [mpDdStep1Pct, setMpDdStep1Pct] = useState<number>(8);
  const [mpDdStep1Scale, setMpDdStep1Scale] = useState<number>(0.7);
  const [mpDdStep2Pct, setMpDdStep2Pct] = useState<number>(15);
  const [mpDdStep2Scale, setMpDdStep2Scale] = useState<number>(0.4);
  const [mpRebalanceMode, setMpRebalanceMode] = useState<'causal_monthly' | 'static_full_sample'>('causal_monthly');

  const selectedStrategy = useMemo(
    () => strategies.find((s) => s.strategy_id === strategyId),
    [strategies, strategyId],
  );
  const selectedExecutionMode =
    selectedStrategy?.capabilities?.execution_mode ??
    (selectedStrategy?.strategy_kind === 'multi_pod'
      ? 'multi_pod'
      : selectedStrategy?.asset_scope === 'cn_etf' || selectedStrategy?.strategy_id === 'sys_multi_asset_etf'
        ? 'multi_asset_etf'
        : selectedStrategy?.strategy_kind === 'python_event'
          ? 'python_event'
          : 'declarative_stock');
  const isSelectedMultiPod = selectedExecutionMode === 'multi_pod';
  const isSelectedMultiAssetEtf = selectedExecutionMode === 'multi_asset_etf';
  const canRunSelectedBacktest =
    selectedStrategy?.capabilities?.can_run_backtest ??
    (selectedExecutionMode !== 'python_event' && selectedExecutionMode !== 'futures_hedge');

  const baseGuard = useRequestGuard();
  const regimeGuard = useRequestGuard();
  const detailGuard = useRequestGuard();
  const analyticsGuard = useRequestGuard();

  // Multi-run overlay selection (up to 5 runs)
  const [checkedRunIds, setCheckedRunIds] = useState<string[]>([]);
  const [runDetailsMap, setRunDetailsMap] = useState<Record<string, QuantBacktestRunItem>>({});
  const [curveMetric, setCurveMetric] = useState<'nav' | 'excess_nav' | 'drawdown'>('nav');

  // Active inspection run (first checked run)
  const primaryRunId = checkedRunIds[0] || '';
  const primaryRun = primaryRunId ? runDetailsMap[primaryRunId] || runs.find((r) => r.run_id === primaryRunId) : undefined;

  const [trialLedger, setTrialLedger] = useState<QuantTrialLedgerResponse | null>(null);
  const [brinson, setBrinson] = useState<QuantBrinsonResponse | null>(null);
  const [capacity, setCapacity] = useState<QuantCapacityResponse | null>(null);
  const [detailTab, setDetailTab] = useState<'blocked' | 'trades' | 'positions'>('blocked');
  const [blockedData, setBlockedData] = useState<{ total: number; reason_counts: Record<string, number>; items: QuantBlockedOrderRecord[] }>({
    total: 0,
    reason_counts: {},
    items: [],
  });
  const [tradesData, setTradesData] = useState<{ total: number; items: QuantTradeRecord[] }>({ total: 0, items: [] });
  const [positionsData, setPositionsData] = useState<{ trade_day: string | null; total: number; items: QuantPositionRecord[] }>({
    trade_day: null,
    total: 0,
    items: [],
  });

  const verdict = useMemo(
    () =>
      primaryRun && primaryRun.kpis
        ? evaluateBacktestVerdict(primaryRun, {
            trialLedger,
            capacity,
            blockedTotal: blockedData.total,
            strategyProfile,
            evalTrack,
          })
        : null,
    [primaryRun, trialLedger, capacity, blockedData.total, strategyProfile, evalTrack],
  );

  useEffect(() => {
    if (!initialStrategyId) return;
    setStrategyId(initialStrategyId);
    const matched = runs.find((r) => r.strategy_id === initialStrategyId);
    if (matched) {
      setCheckedRunIds((prev) => [matched.run_id, ...prev.filter((id) => id !== matched.run_id)].slice(0, 5));
    }
  }, [initialStrategyId, runs]);

  const loadBase = useCallback(async () => {
    const token = baseGuard.nextToken();
    setLoading(true);
    try {
      const [sRes, bRes] = await Promise.all([fetchQuantStrategies(), fetchQuantBacktests({ limit: 60 })]);
      if (!baseGuard.isCurrent(token)) return;
      setStrategies(sRes.items);
      setRuns(bRes.items);
      if (sRes.items.length > 0) {
        const firstCurated = sRes.items.find((s) => s.status === 'validated' || s.status === 'production_paper');
        setStrategyId((prev) => prev || (firstCurated ?? sRes.items[0]).strategy_id);
      }
      setCheckedRunIds((prev) => {
        if (prev.length > 0) return prev.filter((id) => bRes.items.some((r) => r.run_id === id));
        if (initialStrategyId) {
          const matchedRun = bRes.items.find((r) => r.strategy_id === initialStrategyId);
          if (matchedRun) {
            const other = bRes.items.find((r) => r.run_id !== matchedRun.run_id);
            return other ? [matchedRun.run_id, other.run_id] : [matchedRun.run_id];
          }
        }
        return bRes.items.slice(0, 2).map((r) => r.run_id);
      });
    } catch (err) {
      if (!baseGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载回测列表失败');
    } finally {
      if (baseGuard.isCurrent(token)) setLoading(false);
    }
  }, [initialStrategyId, baseGuard]);

  useEffect(() => {
    void loadBase();
  }, [loadBase, refreshTick]);

  useEffect(() => {
    const token = regimeGuard.nextToken();
    fetchQuantRegimeArchive(false)
      .then((res) => {
        if (regimeGuard.isCurrent(token)) setRegimeOptions(res.items);
      })
      .catch((err: unknown) => {
        if (regimeGuard.isCurrent(token)) {
          toast.error(err instanceof Error ? err.message : '加载 A 股历史剧本区间列表失败');
        }
      });
  }, [refreshTick, regimeGuard]);

  // Fetch equity curves for all checked runs
  useEffect(() => {
    const missing = checkedRunIds.filter((id) => !runDetailsMap[id]?.equity_curve);
    if (missing.length === 0) return;
    const token = detailGuard.nextToken();
    Promise.all(missing.map((id) => fetchQuantBacktestDetail(id)))
      .then((fetched) => {
        if (!detailGuard.isCurrent(token)) return;
        setRunDetailsMap((prev) => {
          const next = { ...prev };
          for (const item of fetched) next[item.run_id] = item;
          return next;
        });
      })
      .catch((err: unknown) => {
        if (detailGuard.isCurrent(token)) {
          toast.error(err instanceof Error ? err.message : '加载回测净值曲线详情失败');
        }
      });
  }, [checkedRunIds, runDetailsMap, detailGuard]);

  // Fetch deep analytics (Trial Counter, Brinson, Capacity, Blocked Orders, Trades, Positions) for primary run
  const primaryIsComposite = isCompositeOrNonStockRun(primaryRun);
  useEffect(() => {
    const token = analyticsGuard.nextToken();
    if (!primaryRunId || !primaryRun) {
      setTrialLedger(null);
      setBrinson(null);
      setCapacity(null);
      return;
    }
    if (primaryIsComposite) {
      setBrinson(null);
      setCapacity(null);
      setBlockedData({ total: 0, reason_counts: {}, items: [] });
      setTradesData({ total: 0, items: [] });
      setPositionsData({ trade_day: null, total: 0, items: [] });
      fetchQuantTrialLedger(primaryRun.strategy_id, primaryRunId)
        .then((tRes) => {
          if (analyticsGuard.isCurrent(token)) setTrialLedger(tRes);
        })
        .catch((err: unknown) => {
          if (analyticsGuard.isCurrent(token)) {
            toast.error(err instanceof Error ? err.message : '加载多重检验账本失败');
          }
        });
      return;
    }
    Promise.allSettled([
      fetchQuantTrialLedger(primaryRun.strategy_id, primaryRunId),
      fetchQuantBacktestBrinson(primaryRunId),
      fetchQuantBacktestCapacity(primaryRunId),
      fetchQuantBacktestBlockedOrders(primaryRunId, { limit: 100 }),
      fetchQuantBacktestTrades(primaryRunId, { limit: 100 }),
      fetchQuantBacktestPositions(primaryRunId, { limit: 100 }),
    ]).then(([tRes, brRes, capRes, blkRes, trRes, posRes]) => {
      if (!analyticsGuard.isCurrent(token)) return;
      if (tRes.status === 'fulfilled') setTrialLedger(tRes.value);
      if (brRes.status === 'fulfilled') setBrinson(brRes.value);
      if (capRes.status === 'fulfilled') setCapacity(capRes.value);
      if (blkRes.status === 'fulfilled') setBlockedData(blkRes.value);
      if (trRes.status === 'fulfilled') setTradesData(trRes.value);
      if (posRes.status === 'fulfilled') setPositionsData(posRes.value);
    });
  }, [primaryRunId, primaryRun?.strategy_id, primaryIsComposite, analyticsGuard]);

  const handleRunBacktest = async () => {
    if (!strategyId) {
      toast.error('请先在 Tab 3 创建或选择一个策略');
      return;
    }
    if (!canRunSelectedBacktest) {
      toast.error(
        selectedStrategy?.capabilities?.unsupported_reasons?.run_backtest ||
          '当前策略形态暂不支持经统一回测控台直接运行',
      );
      return;
    }
    setRunning(true);
    const taskId = bgTasks.registerTask({
      id: `quant_bt:${strategyId}:${Date.now()}`,
      kind: 'quant_job',
      title: `回测：${strategyId} (${isSelectedMultiPod ? 'Multi-Pod 组合' : isSelectedMultiAssetEtf ? 'ETF 动量轮动' : engineType === 'event_astock' ? '高保真' : '向量化'})`,
      stageText: isSelectedMultiPod
        ? '正在执行 Multi-Pod 组合滚动配权与回撤控仓回测…'
        : isSelectedMultiAssetEtf
          ? '正在执行 ETF 动量轮动零前视回测（0% 印花税）…'
          : '正在执行回测撮合与归因统计…',
      targetView: 'quant',
    });
    try {
      const s1 = Math.max(1, Math.min(80, Math.abs(mpDdStep1Pct) || 8));
      const s2 = Math.max(s1 + 1, Math.min(90, Math.abs(mpDdStep2Pct) || 15));
      const res = await runQuantBacktest({
        strategy_id: strategyId,
        engine_type: engineType,
        benchmark_code: benchmarkCode,
        initial_capital: initialCapital,
        execution_price_mode: priceMode,
        exclude_unlock_30d_ratio_gt: !isSelectedMultiPod && excludeUnlockGt ? Number(excludeUnlockGt) : null,
        strategy_profile: isSelectedMultiPod && strategyProfile === 'auto' ? 'multi_asset' : strategyProfile,
        oos_split_date: oosSplitDate.trim() || null,
        risk_free_rate: Math.max(0, Math.min(0.15, riskFreeRatePct / 100)),
        start_date: mpStartDate.trim() || null,
        end_date: mpEndDate.trim() || null,
        ...(isSelectedMultiPod
          ? {
              mp_dd_control_enabled: mpDdEnabled,
              mp_dd_step1_threshold: -s1 / 100,
              mp_dd_step1_scale: Math.max(0.1, Math.min(1, mpDdStep1Scale)),
              mp_dd_step2_threshold: -s2 / 100,
              mp_dd_step2_scale: Math.max(0.1, Math.min(1, mpDdStep2Scale)),
              mp_rebalance_mode: mpRebalanceMode,
            }
          : {
              stock_stop_loss_pct: stopLossPct.trim() ? Math.max(0.01, Math.min(0.9, Number(stopLossPct) / 100)) : null,
              trailing_stop_activate_pct: trailingActivatePct.trim() ? Math.max(0.01, Number(trailingActivatePct) / 100) : null,
              trailing_stop_drawdown_pct: trailingDrawdownPct.trim() ? Math.max(0.01, Math.min(0.9, Number(trailingDrawdownPct) / 100)) : null,
              hold_prev_limit_up: holdPrevLimitUp,
              cash_parking_mode: cashParkingMode,
              cash_parking_symbol: cashParkingMode === 'etf' ? cashParkingSymbol.trim() || '511880.XSHG' : null,
            }),
      });
      bgTasks.completeTask(taskId, {
        stageText: `回测完成 · 总收益 ${fmtPct(res.kpis.total_return)} · 夏普 ${fmtNum(res.kpis.sharpe_annual)}`,
      });
      toast.success(
        `回测完成 (${getRunTrackLabel(res)}): 总收益 ${fmtPct(res.kpis.total_return)} · 夏普 ${fmtNum(res.kpis.sharpe_annual)}`,
      );
      setRunDetailsMap((prev) => ({ ...prev, [res.run_id]: res }));
      setCheckedRunIds((prev) => [res.run_id, ...prev.filter((id) => id !== res.run_id)].slice(0, 5));
      await loadBase();
    } catch (err) {
      const msg = err instanceof Error ? err.message : '回测执行失败';
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setRunning(false);
    }
  };

  const handleCarryPositionsOrTradesToCompare = () => {
    if (!onCarryToCompare || !primaryRun) return;
    const rawSyms =
      detailTab === 'trades'
        ? tradesData.items.map((t) => t.instrument_id)
        : detailTab === 'blocked'
          ? blockedData.items.map((b) => b.instrument_id)
          : positionsData.items.map((p) => p.instrument_id);
    const unique = Array.from(new Set(rawSyms.filter(Boolean)));
    if (unique.length === 0) {
      toast.info('当前明细表暂无可带入对比的标的');
      return;
    }
    const endD = primaryRun.end_date || undefined;
    let startD: string | undefined;
    if (endD && /^\d{4}-\d{2}-\d{2}$/.test(endD)) {
      const dt = new Date(`${endD}T00:00:00Z`);
      dt.setUTCDate(dt.getUTCDate() - 90);
      startD = dt.toISOString().slice(0, 10);
    }
    onCarryToCompare({
      symbols: unique,
      freq: '1d',
      startDate: startD,
      endDate: endD,
      benchmark: primaryRun.benchmark_code || undefined,
    });
  };

  const toggleRunChecked = (runId: string) => {
    setCheckedRunIds((prev) => {
      if (prev.includes(runId)) return prev.filter((id) => id !== runId);
      if (prev.length >= 5) {
        toast.error('同图最多支持叠加对比 5 次回测运行');
        return prev;
      }
      return [...prev, runId];
    });
  };

  // Theme-aware chart colors
  const isLight = typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light';
  const textColor = isLight ? '#334155' : '#cbd5e1';
  const gridLineColor = isLight ? 'rgba(15,23,42,0.08)' : 'rgba(148,163,184,0.14)';

  // Chart 1: Multi-Run Overlay NAV / Excess / Drawdown (SVG)
  const navOption = useMemo<echarts.EChartsOption>(() => {
    const selectedDetails = checkedRunIds
      .map((id) => runDetailsMap[id])
      .filter((d): d is QuantBacktestRunItem => Boolean(d && d.equity_curve && d.equity_curve.length > 0));
    if (selectedDetails.length === 0) return {};

    const dates = selectedDetails[0].equity_curve!.map((p) => p.trade_day);
    const splitDateStr = selectedDetails[0].kpis?.is_oos_split?.split_date || (oosSplitDate.trim() || null);
    const splitAxisDay = splitDateStr ? dates.find((d) => d >= splitDateStr) : undefined;

    const series: echarts.SeriesOption[] = selectedDetails.map((run, idx) => {
      const byDay = new Map(run.equity_curve!.map((p) => [p.trade_day, p]));
      return {
        name: `${run.strategy_id} (${getRunTrackLabel(run)} · ${run.run_id.slice(-6)})`,
        type: 'line',
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 2, color: CURVE_PALETTE[idx % CURVE_PALETTE.length] },
        itemStyle: { color: CURVE_PALETTE[idx % CURVE_PALETTE.length] },
        ...(idx === 0 && splitAxisDay
          ? {
              markLine: {
                symbol: ['none', 'none'],
                silent: true,
                lineStyle: { type: 'dashed', color: '#f59e0b', width: 1.5 },
                label: {
                  formatter: `IS | OOS (${splitDateStr})`,
                  color: '#f59e0b',
                  fontSize: 10,
                  position: 'insideEndTop',
                },
                data: [{ xAxis: splitAxisDay }],
              },
            }
          : {}),
        data: dates.map((d) => {
          const p = byDay.get(d);
          if (!p) return null;
          if (curveMetric === 'nav') return Number((p.nav ?? 1).toFixed(4));
          if (curveMetric === 'excess_nav') {
            const ex = p.excess_nav ?? (p.nav ?? 1) / Math.max(1e-12, p.benchmark_nav ?? 1);
            return Number(ex.toFixed(4));
          }
          return Number(((p.drawdown ?? 0) * 100).toFixed(2));
        }),
      };
    });

    if (curveMetric === 'nav') {
      series.push({
        name: `基准 (${selectedDetails[0].benchmark_code})`,
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 1.5, type: 'dashed', color: '#94a3b8' },
        itemStyle: { color: '#94a3b8' },
        data: selectedDetails[0].equity_curve!.map((p) => Number((p.benchmark_nav ?? 1).toFixed(4))),
      });
    }

    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: { top: 4, textStyle: { color: textColor, fontSize: 11 } },
      grid: { left: 56, right: 20, top: 44, bottom: 32 },
      xAxis: { type: 'category', data: dates, axisLabel: { color: textColor, fontSize: 10 } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: {
          color: textColor,
          fontSize: 10,
          formatter: curveMetric === 'drawdown' ? '{value}%' : '{value}',
        },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      series,
    };
  }, [checkedRunIds, runDetailsMap, curveMetric, textColor, gridLineColor, oosSplitDate]);

  // Chart 2: Brinson-Fachler Attribution (SVG)
  const brinsonOption = useMemo<echarts.EChartsOption>(() => {
    if (!brinson || brinson.sectors.length === 0) return {};
    const topSectors = brinson.sectors.slice(0, 12);
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      legend: { top: 4, textStyle: { color: textColor, fontSize: 11 } },
      grid: { left: 86, right: 20, top: 38, bottom: 28 },
      xAxis: {
        type: 'value',
        axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      yAxis: {
        type: 'category',
        data: topSectors.map((s) => s.sector_name),
        axisLabel: { color: textColor, fontSize: 10 },
      },
      series: [
        {
          name: '配置效应',
          type: 'bar',
          stack: 'brinson',
          itemStyle: { color: '#3b82f6' },
          data: topSectors.map((s) => Number((s.allocation_effect * 100).toFixed(3))),
        },
        {
          name: '选股效应',
          type: 'bar',
          stack: 'brinson',
          itemStyle: { color: '#10b981' },
          data: topSectors.map((s) => Number((s.selection_effect * 100).toFixed(3))),
        },
        {
          name: '交互效应',
          type: 'bar',
          stack: 'brinson',
          itemStyle: { color: '#f59e0b' },
          data: topSectors.map((s) => Number((s.interaction_effect * 100).toFixed(3))),
        },
      ],
    };
  }, [brinson, textColor, gridLineColor]);

  // Chart 3: 6-Tier Capacity Curve (SVG)
  const capacityOption = useMemo<echarts.EChartsOption>(() => {
    if (!capacity || capacity.tiers.length === 0) return {};
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: { top: 4, textStyle: { color: textColor, fontSize: 11 } },
      grid: { left: 56, right: 56, top: 38, bottom: 30 },
      xAxis: {
        type: 'category',
        data: capacity.tiers.map((t) => t.label),
        axisLabel: { color: textColor, fontSize: 11 },
      },
      yAxis: [
        {
          type: 'value',
          name: '冲击成本(bps)',
          nameTextStyle: { color: textColor, fontSize: 10 },
          axisLabel: { color: textColor, fontSize: 10 },
          splitLine: { lineStyle: { color: gridLineColor } },
        },
        {
          type: 'value',
          name: '净年化超额(%)',
          nameTextStyle: { color: textColor, fontSize: 10 },
          axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '年化冲击成本 (bps)',
          type: 'bar',
          yAxisIndex: 0,
          itemStyle: { color: '#f59e0b' },
          data: capacity.tiers.map((t) => Number(t.annual_impact_cost_bps.toFixed(1))),
        },
        {
          name: '净年化超额 (%)',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          lineStyle: { width: 2.5, color: '#10b981' },
          itemStyle: { color: '#10b981' },
          data: capacity.tiers.map((t) => Number((t.net_annual_excess * 100).toFixed(2))),
        },
      ],
    };
  }, [capacity, textColor, gridLineColor]);

  const kpis = primaryRun?.kpis;
  const trialAudit = kpis?.trial_audit;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="quant-backtest-lab-tab">
      {/* Top Dual Sub-View Switcher (AE4) */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2"
        style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-card, transparent)' }}
        data-testid="quant-bt-subview-bar"
      >
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className={`quant-btn ${subView === 'backtest' ? 'quant-btn-primary' : ''}`}
            onClick={() => setSubView('backtest')}
            data-testid="quant-bt-subview-backtest"
          >
            <span>🔬 策略回测与体检</span>
          </button>
          <button
            type="button"
            className={`quant-btn ${subView === 'regime_archive' ? 'quant-btn-primary' : ''}`}
            onClick={() => setSubView('regime_archive')}
            data-testid="quant-bt-subview-regimes"
          >
            <span>📚 A 股历史剧本库 &amp; 剧本选将</span>
          </button>
        </div>
        <span style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
          {subView === 'backtest'
            ? '正向考场：双轨自适应客观评价 · 9 主周期 + 3 压力窗通关单 · 组合互补雷达'
            : '反向选将：按任意 A 股历史剧本客观指纹排出全库策略实战榜，支持一键定向区间回测'}
        </span>
      </div>

      {subView === 'regime_archive' ? (
        <MarketRegimeArchivePanel
          initialRegimeId={focusedRegimeId}
          onTargetBacktest={(sd, ed, rName) => {
            setMpStartDate(sd);
            setMpEndDate(ed);
            setSubView('backtest');
            toast.success(`已切换至回测控台并填入「${rName}」区间 (${sd} ~ ${ed})`);
          }}
          onOpenRunDetail={(runId, sid) => {
            setStrategyId(sid);
            setCheckedRunIds((prev) => [runId, ...prev.filter((id) => id !== runId)].slice(0, 5));
            setSubView('backtest');
          }}
          onArchiveMutated={() => {
            const token = regimeGuard.nextToken();
            fetchQuantRegimeArchive(false)
              .then((res) => {
                if (regimeGuard.isCurrent(token)) setRegimeOptions(res.items);
              })
              .catch((err: unknown) => {
                if (regimeGuard.isCurrent(token)) {
                  toast.error(err instanceof Error ? err.message : '刷新历史剧本列表失败');
                }
              });
          }}
        />
      ) : (
        <div
          className="sp-workbench-split"
          style={{ '--sp-rail-w': '332px' } as React.CSSProperties}
        >
      {/* Left 332px Sticky Control Rail */}
      <aside
        className="quant-section-card quant-rail-card sp-sticky-rail"
        data-testid="quant-backtest-control-rail"
      >
        <div className="quant-card-header" style={{ marginBottom: 2 }}>
          <div className="quant-card-title" style={{ fontSize: 14 }}>
            <Play size={15} />
            <span>双引擎回测控台</span>
          </div>
          <button type="button" className="quant-btn" onClick={() => void loadBase()} disabled={loading}>
            <RefreshCw size={12} />
            <span>刷新</span>
          </button>
        </div>

        <div className="quant-rail-form">
          <label className="quant-field">
            <span>选择策略</span>
            <select
              className="quant-select"
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              data-testid="quant-bt-strategy-select"
            >
              {strategies.length === 0 && <option value="">请先在 Tab 3 注册策略</option>}
              {(() => {
                const curated = strategies.filter((s) => s.status === 'validated' || s.status === 'production_paper');
                const experimental = strategies.filter((s) => s.status === 'testing' || s.status === 'draft');
                const archived = strategies.filter((s) => s.status === 'deprecated');
                return (
                  <>
                    {curated.length > 0 && (
                      <optgroup label="⭐ 成熟精选策略">
                        {curated.map((s) => (
                          <option key={s.strategy_id} value={s.strategy_id}>
                            ⭐ {s.strategy_kind === 'multi_pod' ? '[Multi-Pod] ' : ''}
                            {s.name} ({s.strategy_id}@{s.active_version || 'v1'})
                          </option>
                        ))}
                      </optgroup>
                    )}
                    {experimental.length > 0 && (
                      <optgroup label="🧪 实验打磨中策略">
                        {experimental.map((s) => (
                          <option key={s.strategy_id} value={s.strategy_id}>
                            {s.strategy_kind === 'multi_pod' ? '[Multi-Pod] ' : ''}
                            {s.name} ({s.strategy_id}@{s.active_version || 'v1'})
                          </option>
                        ))}
                      </optgroup>
                    )}
                    {archived.length > 0 && (
                      <optgroup label="🗄️ 已归档策略">
                        {archived.map((s) => (
                          <option key={s.strategy_id} value={s.strategy_id}>
                            [归档]{s.strategy_kind === 'multi_pod' ? '[Multi-Pod]' : ''} {s.name} ({s.strategy_id})
                          </option>
                        ))}
                      </optgroup>
                    )}
                  </>
                );
              })()}
            </select>
          </label>

          {isSelectedMultiPod ? (
            <>
              <div
                style={{
                  fontSize: 11.5,
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: '1px solid var(--border-subtle)',
                  background: 'var(--bg-subtle, rgba(59,130,246,0.06))',
                  color: 'var(--fg-secondary)',
                  lineHeight: 1.5,
                }}
                data-testid="quant-bt-multipod-mode-hint"
              >
                <strong>Multi-Pod 组合回测模式</strong>：自动按所含子策略曲线做因果资金分配与组合级回撤控仓，结果直接进入历史对比与 Tab 5 CPCV 检验。
              </div>

              <label className="quant-field">
                <span>基准指数</span>
                <select className="quant-select" value={benchmarkCode} onChange={(e) => setBenchmarkCode(e.target.value)}>
                  <option value="000905.XSHG">中证500</option>
                  <option value="000300.XSHG">沪深300</option>
                  <option value="000852.XSHG">中证1000</option>
                </select>
              </label>

              <label className="quant-field">
                <span>协方差重平衡模式</span>
                <select
                  className="quant-select"
                  value={mpRebalanceMode}
                  onChange={(e) => setMpRebalanceMode(e.target.value as typeof mpRebalanceMode)}
                  data-testid="quant-bt-mp-rebal-select"
                >
                  <option value="causal_monthly">因果月末滚动（默认 · 零前视）</option>
                  <option value="static_full_sample">全样本静态权重（仅参考）</option>
                </select>
              </label>

              <details
                open
                className="quant-field"
                style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}
              >
                <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
                  🛡️ 组合级回撤阶梯减仓参数
                </summary>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
                  <label className="flex items-center gap-2 text-xs" style={{ cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={mpDdEnabled}
                      onChange={(e) => setMpDdEnabled(e.target.checked)}
                      data-testid="quant-bt-mp-dd-enabled"
                    />
                    <span>{mpDdEnabled ? '启用组合回撤减仓' : '关闭减仓（原始合成净值）'}</span>
                  </label>
                  {mpDdEnabled && (
                    <>
                      <div className="quant-rail-row-2">
                        <label className="quant-field">
                          <span>一级阈值 (-%)</span>
                          <input
                            type="number"
                            className="quant-input"
                            min={1}
                            max={50}
                            value={mpDdStep1Pct}
                            onChange={(e) => setMpDdStep1Pct(Number(e.target.value) || 8)}
                          />
                        </label>
                        <label className="quant-field">
                          <span>一级仓位</span>
                          <input
                            type="number"
                            className="quant-input"
                            step={0.05}
                            min={0.1}
                            max={1}
                            value={mpDdStep1Scale}
                            onChange={(e) => setMpDdStep1Scale(Number(e.target.value) || 0.7)}
                          />
                        </label>
                      </div>
                      <div className="quant-rail-row-2">
                        <label className="quant-field">
                          <span>二级阈值 (-%)</span>
                          <input
                            type="number"
                            className="quant-input"
                            min={2}
                            max={80}
                            value={mpDdStep2Pct}
                            onChange={(e) => setMpDdStep2Pct(Number(e.target.value) || 15)}
                          />
                        </label>
                        <label className="quant-field">
                          <span>二级仓位</span>
                          <input
                            type="number"
                            className="quant-input"
                            step={0.05}
                            min={0.1}
                            max={1}
                            value={mpDdStep2Scale}
                            onChange={(e) => setMpDdStep2Scale(Number(e.target.value) || 0.4)}
                          />
                        </label>
                      </div>
                    </>
                  )}
                </div>
              </details>
            </>
          ) : isSelectedMultiAssetEtf ? (
            <>
              <div
                style={{
                  fontSize: 11.5,
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: '1px solid rgba(2, 132, 199, 0.35)',
                  background: 'rgba(2, 132, 199, 0.08)',
                  color: 'var(--fg-secondary)',
                  lineHeight: 1.5,
                }}
                data-testid="quant-bt-etf-mode-hint"
              >
                <strong style={{ color: '#0284c7' }}>ETF 动量轮动引擎（零前视 · 0% 印花税）</strong>：已自动绑定原生 ETF 轮动引擎，支持直接套用下方任意历史剧本区间或自定义起止日一键重跑。
              </div>
              <div className="quant-rail-row-2">
                <label className="quant-field">
                  <span>基准指数</span>
                  <select className="quant-select" value={benchmarkCode} onChange={(e) => setBenchmarkCode(e.target.value)}>
                    <option value="000300.XSHG">沪深300</option>
                    <option value="000905.XSHG">中证500</option>
                    <option value="000852.XSHG">中证1000</option>
                  </select>
                </label>
                <label className="quant-field">
                  <span>初始资金（元）</span>
                  <input
                    type="number"
                    className="quant-input"
                    step={100000}
                    value={initialCapital}
                    onChange={(e) => setInitialCapital(Number(e.target.value) || 1_000_000)}
                  />
                </label>
              </div>
            </>
          ) : (
            <>
              <label className="quant-field">
                <span>回测引擎</span>
                <select
                  className="quant-select"
                  value={engineType}
                  onChange={(e) => setEngineType(e.target.value as 'vectorized' | 'event_astock')}
                  data-testid="quant-bt-engine-select"
                >
                  <option value="event_astock">A 股高保真事件撮合 (T+1/涨跌停)</option>
                  <option value="vectorized">极速向量化引擎 (NumPy/Polars)</option>
                </select>
              </label>

              <div className="quant-rail-row-2">
                <label className="quant-field">
                  <span>基准指数</span>
                  <select className="quant-select" value={benchmarkCode} onChange={(e) => setBenchmarkCode(e.target.value)}>
                    <option value="000300.XSHG">沪深300</option>
                    <option value="000905.XSHG">中证500</option>
                    <option value="000852.XSHG">中证1000</option>
                  </select>
                </label>
                <label className="quant-field">
                  <span>撮合价口径</span>
                  <select
                    className="quant-select"
                    value={priceMode}
                    onChange={(e) => setPriceMode(e.target.value as typeof priceMode)}
                  >
                    <option value="next_open">次日开盘</option>
                    <option value="vwap">次日 VWAP</option>
                    <option value="close">次日收盘</option>
                  </select>
                </label>
              </div>

              <label className="quant-field">
                <span>初始资金（元）</span>
                <input
                  type="number"
                  className="quant-input"
                  step={100000}
                  min={50000}
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(Number(e.target.value) || 1_000_000)}
                />
              </label>

              <label className="quant-field">
                <span>解禁排雷过滤（PIT）</span>
                <select
                  className="quant-select"
                  value={excludeUnlockGt}
                  onChange={(e) => setExcludeUnlockGt(e.target.value)}
                  data-testid="quant-bt-unlock-filter-select"
                >
                  <option value="">不过滤未来解禁</option>
                  <option value="3">剔除未来30日解禁 &gt; 3%</option>
                  <option value="5">剔除未来30日解禁 &gt; 5%</option>
                  <option value="10">剔除未来30日解禁 &gt; 10%</option>
                </select>
              </label>
            </>
          )}

          {/* Universal Targeted Regime Range (for ALL strategies & Multi-Pod) */}
          <label className="quant-field">
            <span>快速套用历史剧本区间</span>
            <select
              className="quant-select"
              value=""
              onChange={(e) => {
                const rid = e.target.value;
                if (rid === '__clear__') {
                  setMpStartDate('');
                  setMpEndDate('');
                  return;
                }
                const found = regimeOptions.find((r) => r.regime_id === rid);
                if (found) {
                  setMpStartDate(found.start_date);
                  setMpEndDate(found.end_date);
                  toast.success(`已填入区间：${found.name} (${found.start_date} ~ ${found.end_date})`);
                }
              }}
              data-testid="quant-bt-regime-quick-select"
            >
              <option value="">选择历史剧本自动填入起止日…</option>
              <option value="__clear__">清空区间（回测全量 10 年历史）</option>
              {regimeOptions.map((r) => (
                <option key={r.regime_id} value={r.regime_id}>
                  {r.kind === 'stress_window' ? '[压力窗] ' : r.kind === 'custom' ? '[自定义] ' : ''}
                  {r.name} ({r.start_date} ~ {r.end_date})
                </option>
              ))}
            </select>
          </label>

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>定向起始日（可选）</span>
              <input
                type="date"
                className="quant-input"
                value={mpStartDate}
                onChange={(e) => setMpStartDate(e.target.value)}
                data-testid="quant-bt-start-date"
              />
            </label>
            <label className="quant-field">
              <span>定向结束日（可选）</span>
              <input
                type="date"
                className="quant-input"
                value={mpEndDate}
                onChange={(e) => setMpEndDate(e.target.value)}
                data-testid="quant-bt-end-date"
              />
            </label>
          </div>

          <label className="quant-field">
            <span>评价轨道视角（实时切换不重跑）</span>
            <select
              className="quant-select"
              value={evalTrack}
              onChange={(e) => setEvalTrack(e.target.value as BacktestEvalTrack)}
              data-testid="quant-bt-eval-track-select"
            >
              <option value="auto">自动推荐视角（按策略特征匹配）</option>
              <option value="core">🛡️ 核心压舱石视角（全周期主考）</option>
              <option value="satellite">🎯 卫星战术视角（2019+ 现代窗主考）</option>
            </select>
          </label>

          <label className="quant-field">
            <span>策略定位标尺</span>
            <select
              className="quant-select"
              value={strategyProfile}
              onChange={(e) => setStrategyProfile(e.target.value as QuantStrategyProfile)}
              data-testid="quant-bt-profile-select"
            >
              <option value="auto">自动匹配（推荐）</option>
              <option value="index_enhancement">指数增强（重超额/IR/超额回撤）</option>
              <option value="absolute_return">绝对收益（重夏普/最大回撤）</option>
              <option value="multi_asset">多资产宏观轮动（重回撤与波动）</option>
            </select>
          </label>

          <div className="quant-rail-row-2">
            <label className="quant-field">
              <span>IS | OOS 切割日</span>
              <input
                type="date"
                className="quant-input"
                value={oosSplitDate}
                onChange={(e) => setOosSplitDate(e.target.value)}
                data-testid="quant-bt-oos-split-input"
              />
            </label>
            <label className="quant-field">
              <span>无风险利率 (%)</span>
              <input
                type="number"
                className="quant-input"
                step={0.5}
                min={0}
                max={10}
                value={riskFreeRatePct}
                onChange={(e) => setRiskFreeRatePct(Number(e.target.value) || 0)}
                data-testid="quant-bt-rf-input"
              />
            </label>
          </div>

          {!isSelectedMultiPod && (
          <details className="quant-field" style={{ border: '1px solid var(--border-subtle)', borderRadius: 8, padding: '6px 8px' }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
              🛡️ 执行风控与闲置现金停泊（高保真）
            </summary>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
              <label className="quant-field">
                <span>个股固定止损 (%)</span>
                <input
                  type="number"
                  className="quant-input"
                  placeholder="关闭（如 10）"
                  min={1}
                  max={50}
                  value={stopLossPct}
                  onChange={(e) => setStopLossPct(e.target.value)}
                  data-testid="quant-bt-stoploss-input"
                />
              </label>
              <div className="quant-rail-row-2">
                <label className="quant-field">
                  <span>跟踪止盈激活 (%)</span>
                  <input
                    type="number"
                    className="quant-input"
                    placeholder="如 15"
                    min={1}
                    max={200}
                    value={trailingActivatePct}
                    onChange={(e) => setTrailingActivatePct(e.target.value)}
                  />
                </label>
                <label className="quant-field">
                  <span>高点回落卖出 (%)</span>
                  <input
                    type="number"
                    className="quant-input"
                    placeholder="如 8"
                    min={1}
                    max={50}
                    value={trailingDrawdownPct}
                    onChange={(e) => setTrailingDrawdownPct(e.target.value)}
                  />
                </label>
              </div>
              <label className="flex items-center gap-2 text-xs" style={{ cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={holdPrevLimitUp}
                  onChange={(e) => setHoldPrevLimitUp(e.target.checked)}
                  data-testid="quant-bt-hold-limitup-chk"
                />
                <span>昨日涨停股调仓日顺延续持</span>
              </label>
              <label className="quant-field">
                <span>闲置现金停泊</span>
                <select
                  className="quant-select"
                  value={cashParkingMode}
                  onChange={(e) => setCashParkingMode(e.target.value as typeof cashParkingMode)}
                  data-testid="quant-bt-cash-parking-select"
                >
                  <option value="none">不停泊（0% 收益）</option>
                  <option value="rf_rate">按无风险利率日计息</option>
                  <option value="etf">停泊至货币/国债 ETF</option>
                </select>
              </label>
              {cashParkingMode === 'etf' && (
                <label className="quant-field">
                  <span>停泊 ETF 代码</span>
                  <input
                    className="quant-input"
                    value={cashParkingSymbol}
                    onChange={(e) => setCashParkingSymbol(e.target.value)}
                    placeholder="511880.XSHG"
                  />
                </label>
              )}
            </div>
          </details>
          )}
        </div>

        <div className="quant-rail-actions">
          <button
            type="button"
            className="quant-btn quant-btn-primary quant-btn-block"
            onClick={handleRunBacktest}
            disabled={running || !strategyId}
            data-testid="quant-bt-run-btn"
          >
            <Play size={13} />
            <span>{running ? '回测运行中…' : isSelectedMultiPod ? '发起组合回测' : '发起回测'}</span>
          </button>

          {runs.length > 0 && (
            <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', display: 'flex', justifyContent: 'space-between' }}>
              <span>历史记录：{runs.length} 条</span>
              <span>当前叠加：{checkedRunIds.length} 条</span>
            </div>
          )}
        </div>
      </aside>

      {/* Right Bento Results Canvas */}
      <div className="sp-bento-12" data-testid="quant-backtest-canvas">
        {/* Row 0 (12-col): Deterministic 0-LLM Backtest Verdict Banner */}
        {verdict && primaryRun && (
          <div className="sp-col-12">
            <QuantVerdictBanner
              report={verdict}
              testId="quant-bt-verdict-banner"
              actions={
                onSendRunToAttribution ? (
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary"
                    onClick={() => onSendRunToAttribution(primaryRun.run_id)}
                    data-testid="quant-bt-send-attribution-btn"
                  >
                    <span>送入防过拟合与归因体检</span>
                    <ArrowRight size={13} />
                  </button>
                ) : undefined
              }
            />
            {(() => {
              const dw = primaryRun?.degraded_warnings?.length
                ? primaryRun.degraded_warnings
                : kpis?.degraded_warnings ?? [];
              if (dw.length === 0) return null;
              return (
                <div
                  className="quant-section-card"
                  data-testid="quant-bt-degraded-warnings"
                  style={{
                    marginTop: 8,
                    borderLeft: '3px solid #f59e0b',
                    background: 'rgba(245, 158, 11, 0.08)',
                    padding: '8px 12px',
                    fontSize: 12,
                    color: 'var(--fg-primary)',
                  }}
                >
                  <strong style={{ color: '#d97706' }}>降级透明提示：</strong>
                  {dw.join('；')}
                </div>
              );
            })()}
          </div>
        )}

        {/* Row 1 (12-col): Primary Run KPI Strip */}
        {primaryRun && kpis && (
          <div className="quant-kpi-grid sp-col-12" data-testid="quant-bt-kpi-strip">
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">总收益 / 年化 / 超额</span>
              <strong>{fmtPct(kpis.total_return)} / {fmtPct(kpis.annual_return)}</strong>
              <small style={{ color: 'var(--fg-muted)' }}>年化超额 {fmtPct(kpis.annual_excess_return)}</small>
              <MetricBenchmarkBadge metric={verdict?.metrics.annual_excess_return} />
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">年化夏普 / 信息比率 IR</span>
              <strong>{fmtNum(kpis.sharpe_annual)} / {fmtNum(kpis.information_ratio)}</strong>
              <div className="flex flex-wrap gap-1">
                <MetricBenchmarkBadge metric={verdict?.metrics.sharpe_annual} />
                <MetricBenchmarkBadge metric={verdict?.metrics.information_ratio} compact />
              </div>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">最大回撤 / 卡尔玛比率</span>
              <strong>{fmtPct(kpis.max_drawdown)} / {fmtNum(kpis.calmar_ratio)}</strong>
              <div className="flex flex-wrap gap-1">
                <MetricBenchmarkBadge metric={verdict?.metrics.max_drawdown} />
                <MetricBenchmarkBadge metric={verdict?.metrics.calmar_ratio} compact />
              </div>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">年化换手 / 受阻订单率</span>
              <strong>{fmtPct(kpis.annual_turnover, 0)} / {verdict?.metrics.blocked_rate?.formattedValue ?? '—'}</strong>
              <div className="flex flex-wrap gap-1">
                <MetricBenchmarkBadge metric={verdict?.metrics.annual_turnover} />
                <MetricBenchmarkBadge metric={verdict?.metrics.blocked_rate} compact />
              </div>
            </div>
            <div className="quant-kpi-card">
              <span className="quant-kpi-label">
                <ShieldAlert size={11} style={{ display: 'inline', marginRight: 3 }} />
                不可删试参计数 / DSR
              </span>
              <strong>
                N={trialLedger?.n_trials ?? trialAudit?.n_trials ?? 1} · DSR{' '}
                {fmtPct(trialLedger?.latest_dsr_probability ?? trialAudit?.dsr_probability, 1)}
              </strong>
              <MetricBenchmarkBadge metric={verdict?.metrics.dsr_probability} />
              <span className="quant-badge quant-badge-warn" style={{ marginTop: 3 }}>
                {kpis.sample_adequacy?.badge || '短样本原型验证'}
              </span>
            </div>
          </div>
        )}

        {/* Row 2 (7:5): Multi-Run Overlay NAV Primary Chart + Brinson / Capacity Companion */}
        <div
          className={`quant-section-card ${primaryRun && kpis ? 'sp-col-7' : 'sp-col-12'}`}
          data-testid="quant-bt-nav-card"
        >
          <div className="quant-card-header">
            <div className="quant-card-title" style={{ fontSize: 13.5 }}>
              <LineChart size={15} />
              <span>策略净值叠加对比（已选 {checkedRunIds.length} 条 · SVG）</span>
            </div>
            <div className="quant-toolbar">
              {(['nav', 'excess_nav', 'drawdown'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`quant-btn ${curveMetric === m ? 'quant-btn-primary' : ''}`}
                  onClick={() => setCurveMetric(m)}
                >
                  {m === 'nav' ? '绝对净值' : m === 'excess_nav' ? '相对超额' : '动态回撤'}
                </button>
              ))}
            </div>
          </div>

          {checkedRunIds.length > 0 ? (
            <QuantSvgChart option={navOption} height={320} testId="quant-bt-nav-chart" />
          ) : (
            <div className="quant-empty">暂无回测记录，请在左侧控台点击「发起回测」运行向量化或高保真回测。</div>
          )}
        </div>

        {primaryRun && kpis && !primaryIsComposite && (
          <div className="quant-section-card sp-col-5" data-testid="quant-bt-brinson-card">
            <div className="quant-card-header">
              <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                <BarChart3 size={15} />
                <span>Brinson 申万一级归因</span>
              </div>
              {brinson && (
                <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
                  配置 {fmtPct(brinson.allocation_effect)} · 选股 {fmtPct(brinson.selection_effect)}
                </span>
              )}
            </div>
            <QuantSvgChart option={brinsonOption} height={320} testId="quant-bt-brinson-chart" />
          </div>
        )}

        {primaryRun && kpis && primaryIsComposite && (
          <div className="quant-section-card sp-col-5" data-testid="quant-bt-multipod-summary-card">
            <div className="quant-card-header">
              <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                <BarChart3 size={15} />
                <span>{getRunTrackLabel(primaryRun)} 组合架构与风控摘要</span>
              </div>
              {kpis.lookahead_free && (
                <span className="quant-badge quant-badge-ok">因果零前视 ✓</span>
              )}
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '6px 2px', fontSize: 12 }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div className="quant-kpi-card">
                  <span className="quant-kpi-label">配权方式 / 重平衡</span>
                  <strong style={{ fontSize: 13 }}>
                    {kpis.allocation_method || getRunTrackLabel(primaryRun)} · {kpis.rebalance_mode === 'causal_monthly' ? '因果月末滚动' : '固定/静态'}
                  </strong>
                </div>
                <div className="quant-kpi-card">
                  <span className="quant-kpi-label">平均资金暴露 / 减仓天数</span>
                  <strong style={{ fontSize: 13 }}>
                    {kpis.avg_exposure != null ? `${(kpis.avg_exposure * 100).toFixed(1)}%` : '—'} · {kpis.dd_scaling_days ?? 0} 日
                  </strong>
                </div>
              </div>
              {kpis.dd_control_enabled !== undefined && (
                <div style={{ fontSize: 11.5, color: 'var(--fg-muted)' }}>
                  组合回撤控仓：
                  {kpis.dd_control_enabled
                    ? `已开启（${((kpis.dd_step1_threshold ?? -0.08) * 100).toFixed(0)}% → ${(kpis.dd_step1_scale ?? 0.7).toFixed(2)}×，${((kpis.dd_step2_threshold ?? -0.15) * 100).toFixed(0)}% → ${(kpis.dd_step2_scale ?? 0.4).toFixed(2)}×）`
                    : '已关闭（原始满仓合成净值）'}
                </div>
              )}
              {kpis.weights && Object.keys(kpis.weights).length > 0 && (
                <div>
                  <div style={{ fontWeight: 600, marginBottom: 6 }}>最新子策略权重分配</div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {Object.entries(kpis.weights).map(([rid, w]) => (
                      <div key={rid} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="font-mono" style={{ width: 120, fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {rid}
                        </span>
                        <div style={{ flex: 1, height: 8, borderRadius: 4, background: 'var(--border-subtle)', overflow: 'hidden' }}>
                          <div
                            style={{
                              width: `${Math.min(100, Math.max(0, Number(w) * 100)).toFixed(1)}%`,
                              height: '100%',
                              background: 'var(--accent)',
                            }}
                          />
                        </div>
                        <span className="font-mono" style={{ width: 46, textAlign: 'right', fontSize: 11.5 }}>
                          {(Number(w) * 100).toFixed(1)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div style={{ fontSize: 11.5, color: 'var(--fg-muted)', marginTop: 4 }}>
                提示：组合级 Multi-Pod 跨股票/ETF/期货资产，不适用单股申万行业 Brinson 与单股冲击容量；下方分年度、IS/OOS 与 5 档市场环境切片均已按完整真实净值计算，并可直接送入 Tab 5 跑 CPCV 防过拟合检验。
              </div>
            </div>
          </div>
        )}

        {/* Row 2.5 (Institutional Rigor Panels: Audit, IS/OOS Decay, Regime Slicing, Yearly Breakdown) */}
        {/* Row 3.5 (12-col): Adaptive Objective Evaluation (AE3) + Institutional Rigor Panels */}
        {primaryRun && kpis && (
          <BacktestAdaptiveEvalCard
            kpis={kpis}
            onSelectRegime={(rid) => {
              setFocusedRegimeId(rid);
              setSubView('regime_archive');
            }}
          />
        )}
        {primaryRun && kpis && <BacktestRigorPanels kpis={kpis} />}

        {/* Row 3 (6:6): 6-Tier Capacity Decay + Multi-Run History Table */}
        {primaryRun && kpis && !primaryIsComposite && (
          <div className="quant-section-card sp-col-6" data-testid="quant-bt-capacity-card">
            <div className="quant-card-header">
              <div className="quant-card-title" style={{ fontSize: 13.5 }}>
                <TrendingUp size={15} />
                <span>6 档资金容量衰减（50万 → 5亿）</span>
              </div>
              {capacity && (
                <div className="flex flex-wrap items-center gap-2">
                  <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
                    {capacity.breakeven_capacity_yuan
                      ? `临界规模：${(capacity.breakeven_capacity_yuan / 1e4).toFixed(0)}万`
                      : '5亿内未归零'}
                  </span>
                  <MetricBenchmarkBadge metric={verdict?.metrics.breakeven_capacity} compact />
                </div>
              )}
            </div>
            <QuantSvgChart option={capacityOption} height={270} testId="quant-bt-capacity-chart" />
          </div>
        )}

        <div className={`quant-section-card ${primaryRun && kpis && !primaryIsComposite ? 'sp-col-6' : 'sp-col-12'}`}>
          <div className="quant-card-header">
            <div className="quant-card-title" style={{ fontSize: 13.5 }}>
              <LineChart size={15} />
              <span>历史回测记录（勾选 2–5 条叠加对比）</span>
            </div>
          </div>

          {runs.length === 0 ? (
            <div className="quant-empty">暂无回测记录，请点击左侧「发起回测」运行向量化或高保真回测。</div>
          ) : (
            <div className="quant-table-wrap" style={{ maxHeight: 270, overflowY: 'auto' }}>
              <table className="quant-table">
                <thead>
                  <tr>
                    <th style={{ width: 32 }}>比</th>
                    <th>策略 / 引擎</th>
                    <th>总收益 / 超额</th>
                    <th>夏普 / 回撤</th>
                    <th>成交 / 阻</th>
                    <th>Trial / DSR</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => {
                    const checked = checkedRunIds.includes(r.run_id);
                    return (
                      <tr
                        key={r.run_id}
                        className={checked ? 'quant-row-selected' : ''}
                        onClick={() => toggleRunChecked(r.run_id)}
                      >
                        <td>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleRunChecked(r.run_id)}
                            onClick={(e) => e.stopPropagation()}
                          />
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>
                            {r.strategy_id}@{r.strategy_version}{' '}
                            <span
                              className={`quant-badge ${
                                r.kpis?.pod_track_type === 'multi_pod'
                                  ? 'quant-badge-warn'
                                  : r.engine_type === 'event_astock'
                                    ? 'quant-badge-ok'
                                    : ''
                              }`}
                            >
                              {getRunTrackLabel(r)}
                            </span>
                          </div>
                          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5, color: 'var(--fg-muted)' }}>
                            {r.run_id}
                          </div>
                        </td>
                        <td className="font-mono">
                          {fmtPct(r.kpis.total_return)} / {fmtPct(r.kpis.excess_return)}
                        </td>
                        <td className="font-mono">
                          {fmtNum(r.kpis.sharpe_annual)} / {fmtPct(r.kpis.max_drawdown)}
                        </td>
                        <td className="font-mono">
                          {r.kpis.total_trades} / {r.kpis.blocked_order_count}
                        </td>
                        <td className="font-mono">
                          {r.kpis.trial_audit
                            ? `N=${r.kpis.trial_audit.n_trials} · ${fmtPct(r.kpis.trial_audit.dsr_probability, 1)}`
                            : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Row 4 (12-col): Blocked Orders / Trades / Positions Penetration Table */}
        {primaryRun && kpis && !primaryIsComposite && (
          <div className="quant-section-card sp-col-12" data-testid="quant-bt-penetration-card">
            <div className="quant-card-header">
              <div className="quant-card-title">
                <AlertOctagon size={15} />
                <span>运行穿透审计：{primaryRun.run_id}</span>
              </div>
              <div className="quant-toolbar">
                <button
                  type="button"
                  className={`quant-btn ${detailTab === 'blocked' ? 'quant-btn-primary' : ''}`}
                  onClick={() => setDetailTab('blocked')}
                >
                  受阻委托 ({blockedData.total})
                </button>
                <button
                  type="button"
                  className={`quant-btn ${detailTab === 'trades' ? 'quant-btn-primary' : ''}`}
                  onClick={() => setDetailTab('trades')}
                >
                  逐笔成交 ({tradesData.total})
                </button>
                <button
                  type="button"
                  className={`quant-btn ${detailTab === 'positions' ? 'quant-btn-primary' : ''}`}
                  onClick={() => setDetailTab('positions')}
                >
                  最新持仓 ({positionsData.total})
                </button>
                {onCarryToCompare && (
                  <button
                    type="button"
                    className="quant-btn"
                    onClick={handleCarryPositionsOrTradesToCompare}
                    data-testid="quant-bt-carry-compare-btn"
                    title="将当前表格标的批量送入 04 通用多标的自由对比工作台（支持 ← 返回保活）"
                  >
                    <GitCompareArrows size={12} />
                    <span>批量带入 04 多标的对比 →</span>
                  </button>
                )}
              </div>
            </div>

            {detailTab === 'blocked' && (
              <>
                {Object.keys(blockedData.reason_counts ?? {}).length > 0 && (
                  <div className="flex flex-wrap gap-2 mb-2">
                    {Object.entries(blockedData.reason_counts ?? {}).map(([reason, cnt]) => (
                      <span key={reason} className="quant-badge quant-badge-warn">
                        {reason}: {cnt}
                      </span>
                    ))}
                  </div>
                )}
                {blockedData.items.length === 0 ? (
                  <div className="quant-empty">本次运行无受阻委托记录（向量化引擎或无涨跌停/停牌拦截）。</div>
                ) : (
                  <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
                    <table className="quant-table">
                      <thead>
                        <tr>
                          <th>交易日</th>
                          <th>标的</th>
                          <th>方向</th>
                          <th>请求股数 / 成交股数</th>
                          <th>阻断原因</th>
                          <th>详情</th>
                        </tr>
                      </thead>
                      <tbody>
                        {blockedData.items.map((b, i) => (
                          <tr key={`${b.trade_day}-${b.instrument_id}-${i}`}>
                            <td>{b.trade_day}</td>
                            <td>{b.instrument_id}</td>
                            <td>{b.side}</td>
                            <td>{b.requested_qty} / {b.filled_qty}</td>
                            <td><span className="quant-badge quant-badge-warn">{b.block_reason}</span></td>
                            <td style={{ fontSize: 11.5 }}>{b.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}

            {detailTab === 'trades' && (
              <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
                <table className="quant-table">
                  <thead>
                    <tr>
                      <th>交易日</th>
                      <th>标的</th>
                      <th>方向</th>
                      <th>成交股数</th>
                      <th>成交均价</th>
                      <th>成交额</th>
                      <th>佣金 / 印花税 / 冲击</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tradesData.items.map((t, i) => (
                      <tr key={`${t.trade_day}-${t.instrument_id}-${i}`}>
                        <td>{t.trade_day}</td>
                        <td>
                          {onOpenStock ? (
                            <button
                              type="button"
                              className="inline-flex items-center gap-0.5 font-mono text-left border-0 bg-transparent p-0 cursor-pointer hover:underline"
                              style={{ color: 'var(--accent)' }}
                              onClick={() => onOpenStock(t.instrument_id)}
                            >
                              <span>{t.instrument_id}</span>
                              <ArrowUpRight size={11} />
                            </button>
                          ) : (
                            t.instrument_id
                          )}
                        </td>
                        <td>{t.side}</td>
                        <td>{t.filled_qty}</td>
                        <td>{fmtNum(t.fill_price, 3)}</td>
                        <td>{t.gross_amount.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}</td>
                        <td>
                          {fmtNum(t.commission)} / {fmtNum(t.stamp_duty)} / {fmtNum(t.slippage_cost)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {detailTab === 'positions' && (
              <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
                <table className="quant-table">
                  <thead>
                    <tr>
                      <th>日期</th>
                      <th>标的</th>
                      <th>持股数</th>
                      <th>市值（元）</th>
                      <th>权重</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positionsData.items.map((p, i) => (
                      <tr key={`${p.trade_day}-${p.instrument_id}-${i}`}>
                        <td>{p.trade_day}</td>
                        <td>
                          {onOpenStock ? (
                            <button
                              type="button"
                              className="inline-flex items-center gap-0.5 font-mono text-left border-0 bg-transparent p-0 cursor-pointer hover:underline"
                              style={{ color: 'var(--accent)' }}
                              onClick={() => onOpenStock(p.instrument_id)}
                              data-testid={`quant-bt-pos-stock-${p.instrument_id}`}
                            >
                              <span>{p.instrument_id}</span>
                              <ArrowUpRight size={11} />
                            </button>
                          ) : (
                            p.instrument_id
                          )}
                        </td>
                        <td>{p.shares}</td>
                        <td>{p.market_value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}</td>
                        <td>{fmtPct(p.weight)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        <div className="sp-col-12">
          <HedgeAndAssetPanel runs={runs} selectedRunId={primaryRunId} />
        </div>

        {primaryRunId && (
          <div className="sp-col-12">
            <CopilotPostmortemCard
              runId={primaryRunId}
              extraContext={{
                brinson_summary: brinson
                  ? {
                      allocation: brinson.allocation_effect,
                      selection: brinson.selection_effect,
                      interaction: brinson.interaction_effect,
                    }
                  : undefined,
                capacity_summary: capacity
                  ? { breakeven_capacity_yuan: capacity.breakeven_capacity_yuan }
                  : undefined,
              }}
              onApplyPatchToBuilder={onApplyAiPatchToBuilder}
              testIdPrefix="quant-bt-postmortem"
            />
          </div>
        )}
      </div>
        </div>
      )}
    </div>
  );
}
