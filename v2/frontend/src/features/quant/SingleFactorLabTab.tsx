import React, { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, HeatmapChart, LineChart } from 'echarts/charts';
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Check,
  ChevronDown,
  ChevronUp,
  Grid3X3,
  Lock,
  Play,
  Plus,
  RefreshCw,
  Save,
  SlidersHorizontal,
  Trophy,
  Zap,
} from 'lucide-react';
import {
  fetchQuantFactors,
  fetchQuantPreprocessTemplates,
  refreshQuantFactorDossiers,
  runQuantCorrelationMatrix,
  runQuantSingleFactorDiagnostic,
  runQuantSingleFactorEval,
  saveQuantPreprocessTemplate,
  type QuantCorrelationMatrixResponse,
  type QuantFactorListItem,
  type QuantFactorOrthogonalityResponse,
  type QuantPreprocessConfig,
  type QuantPreprocessTemplate,
  type QuantSingleFactorDiagnosticResponse,
  type QuantSingleFactorEvalResponse,
  type QuantUniverseItem,
} from '../../api/quant';
import { useECharts } from '../../components/charts/useECharts';
import type { EChartsCoreOption } from '../../components/charts/chartRuntimeTypes';
import { ProChartFrame } from '../../components/charts/pro';
import { FluidTabs, toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import {
  getDossierVerdictBadge,
  getFactorDisplay,
  getFactorRoleMeta,
  getUniverseShortLabel,
} from './factorDisplay';
import { useTheme } from '../theme/ThemeProvider';
import { EventStudyPanel } from './EventStudyPanel';
import FactorTournamentPanel from './FactorTournamentPanel';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import SingleFactorDiagnosticPanel from './SingleFactorDiagnosticPanel';
import { evaluateSingleFactorVerdict } from './quantVerdictEngine';
import { useRequestGuard } from './useLatestAsync';

const FactorOrthogonalityGlassBoxCard = lazy(() => import('./FactorOrthogonalityGlassBoxCard'));

echarts.use([
  BarChart,
  HeatmapChart,
  LineChart,
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
  SVGRenderer,
]);

interface SingleFactorLabTabProps {
  initialFactorId: string;
  universes: { builtins: QuantUniverseItem[]; customs: QuantUniverseItem[] };
  refreshTick: number;
  onUniversesChanged: () => void;
  onOpenTerminal1m?: (symbol: string, tradeDate: string) => void;
  factorCart?: string[];
  onAddToFactorCart?: (factorId: string) => void;
  onBuildStrategyFromCart?: (ensureFactorId?: string) => void;
}

interface Palette {
  axis: string;
  grid: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  up: string;
  down: string;
  accent: string;
  series: string[];
}

function getPalette(isDark: boolean): Palette {
  return isDark
    ? {
        axis: '#94a3b8',
        grid: 'rgba(148, 163, 184, 0.14)',
        tooltipBg: 'rgba(15, 23, 42, 0.94)',
        tooltipBorder: 'rgba(148, 163, 184, 0.25)',
        tooltipText: '#f1f5f9',
        up: '#fb7185',
        down: '#34d399',
        accent: '#38bdf8',
        series: ['#64748b', '#38bdf8', '#a78bfa', '#f59e0b', '#fb7185', '#34d399', '#f472b6', '#2dd4bf', '#facc15', '#fb923c'],
      }
    : {
        axis: '#526575',
        grid: '#e6eef2',
        tooltipBg: 'rgba(255, 255, 255, 0.96)',
        tooltipBorder: '#cbd5e1',
        tooltipText: '#0f172a',
        up: '#e11d48',
        down: '#059669',
        accent: '#0f766e',
        series: ['#64748b', '#0284c7', '#7c3aed', '#d97706', '#e11d48', '#059669', '#db2777', '#0d9488', '#ca8a04', '#ea580c'],
      };
}

function SvgChartCard({
  title,
  option,
  tall = false,
  headerRight,
  testId,
  className,
}: {
  title: string;
  option: EChartsCoreOption | null;
  tall?: boolean;
  headerRight?: React.ReactNode;
  testId?: string;
  className?: string;
}) {
  const enhancedOption = useMemo<EChartsCoreOption | null>(() => {
    if (!option) return null;
    const rawSeries = (option as { series?: unknown }).series;
    const sList = Array.isArray(rawSeries) ? rawSeries : rawSeries ? [rawSeries] : [];
    const isHeatmap = sList.some((s) => Boolean(s && typeof s === 'object' && (s as { type?: string }).type === 'heatmap'));
    const hasXCategory = Boolean(
      option &&
        typeof option === 'object' &&
        'xAxis' in option &&
        !Array.isArray((option as { xAxis?: unknown }).xAxis) &&
        ((option as { xAxis?: { data?: unknown[] } }).xAxis?.data?.length ?? 0) > 12,
    );
    const shouldZoom = !isHeatmap && hasXCategory && !('dataZoom' in option);
    return {
      ...option,
      ...(shouldZoom
        ? {
            dataZoom: [
              { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
              { type: 'slider', xAxisIndex: [0], height: 14, bottom: 2, start: 0, end: 100 },
            ],
          }
        : {}),
    };
  }, [option]);

  // Strictly SVGRenderer ('svg') to prevent Windows Chromium canvas white-box artifacts
  const ref = useECharts(echarts, enhancedOption, 'svg');
  return (
    <div className={className ? `quant-card ${className}` : 'quant-card'} data-testid={testId}>
      <ProChartFrame
        title={title}
        headerExtra={headerRight}
        exportFilename={testId || 'quant_single_factor'}
        getEChartsInstance={() => {
          const el = ref.current;
          return el ? (echarts.getInstanceByDom(el) as unknown as import('echarts').ECharts | null) : null;
        }}
      >
        {({ isFullscreen }) => (
          <div
            ref={ref}
            className={tall ? 'quant-chart-box-tall' : 'quant-chart-box'}
            style={isFullscreen ? { height: Math.max(520, window.innerHeight - 150) } : undefined}
          />
        )}
      </ProChartFrame>
    </div>
  );
}

const DEFAULT_PP: QuantPreprocessConfig = {
  universe_id: 'ALL_A',
  min_listed_days: 60,
  exclude_st: true,
  exclude_suspended: true,
  exclude_one_word_limit: true,
  exclude_limit_up_down: false,
  liquidity_bottom_pct: 0,
  winsorize_method: 'mad',
  winsorize_n: 3.0,
  winsorize_lower_q: 0.01,
  winsorize_upper_q: 0.99,
  nan_policy: 'keep',
  neutralize_industry: 'sw_l1',
  neutralize_size: true,
  neutralize_styles: [],
  standardize_method: 'zscore',
};

function fmt(v: number | null | undefined, digits = 4): string {
  return v != null && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  return v != null && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—';
}

export function SingleFactorLabTab({
  initialFactorId,
  universes,
  refreshTick,
  onOpenTerminal1m,
  factorCart = [],
  onAddToFactorCart,
  onBuildStrategyFromCart,
}: SingleFactorLabTabProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const palette = useMemo(() => getPalette(isDark), [isDark]);
  const bgTasks = useBackgroundTasks();
  const metaGuard = useRequestGuard();
  const evalGuard = useRequestGuard();
  const diagGuard = useRequestGuard();

  const [labMode, setLabMode] = useState<'diagnostic' | 'tournament' | 'factor' | 'corr_event'>('diagnostic');
  const [factors, setFactors] = useState<QuantFactorListItem[]>([]);
  const [templates, setTemplates] = useState<QuantPreprocessTemplate[]>([]);
  const [factorId, setFactorId] = useState(initialFactorId || 'style_value_bp');
  const [pp, setPp] = useState<QuantPreprocessConfig>(DEFAULT_PP);
  const [primaryHorizon, setPrimaryHorizon] = useState(5);
  const [nQuantiles, setNQuantiles] = useState(5);
  const [navMode, setNavMode] = useState<'equal_weight' | 'cap_weight'>('equal_weight');

  // One-click full-dimension diagnostic state
  const [diagIncludeOrtho, setDiagIncludeOrtho] = useState(true);
  const [diagWindowMode, setDiagWindowMode] = useState<'5y' | 'all'>('5y');
  const [hygieneExpanded, setHygieneExpanded] = useState(false);
  const [diagRunning, setDiagRunning] = useState(false);
  const [diagResult, setDiagResult] = useState<QuantSingleFactorDiagnosticResponse | null>(null);
  const [diagError, setDiagError] = useState<string | null>(null);
  const [refreshingSingleDossier, setRefreshingSingleDossier] = useState(false);

  const selectedFactorItem = useMemo(
    () => factors.find((f) => f.factor_id === factorId) ?? null,
    [factors, factorId],
  );

  const [running, setRunning] = useState(false);
  const [evalResult, setEvalResult] = useState<QuantSingleFactorEvalResponse | null>(null);
  const [orthoResult, setOrthoResult] = useState<QuantFactorOrthogonalityResponse | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);

  const activeFactorMeta = useMemo(
    () => (evalResult ? factors.find((f) => f.factor_id === evalResult.factor_id) ?? null : null),
    [evalResult, factors],
  );

  const verdict = useMemo(
    () => (evalResult ? evaluateSingleFactorVerdict(evalResult, orthoResult, activeFactorMeta) : null),
    [evalResult, orthoResult, activeFactorMeta],
  );

  // Correlation matrix state
  const [corrSelected, setCorrSelected] = useState<string[]>([]);
  const [corrResult, setCorrResult] = useState<QuantCorrelationMatrixResponse | null>(null);
  const [corrLoading, setCorrLoading] = useState(false);

  useEffect(() => {
    if (initialFactorId) {
      setFactorId(initialFactorId);
      setLabMode('diagnostic');
    }
  }, [initialFactorId]);

  const loadMeta = useCallback(async () => {
    const token = metaGuard.nextToken();
    try {
      const [fResp, tResp] = await Promise.all([
        fetchQuantFactors(),
        fetchQuantPreprocessTemplates(),
      ]);
      if (!metaGuard.isCurrent(token)) return;
      const usable = fResp.items.filter((f) => Boolean(f.parquet_rel_path));
      setFactors(usable);
      setTemplates(tResp.items);
      if (usable.length > 0) {
        setFactorId((prev) => (usable.some((u) => u.factor_id === prev) ? prev : usable[0].factor_id));
        setCorrSelected((prev) => (prev.length >= 2 ? prev : usable.slice(0, Math.min(5, usable.length)).map((u) => u.factor_id)));
      }
    } catch (err) {
      if (!metaGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载因子与预处理模板失败');
    }
  }, [metaGuard]);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta, refreshTick]);

  // Invalidate in-flight eval/diagnostic requests when switching factor or sub-mode
  useEffect(() => {
    evalGuard.invalidate();
    diagGuard.invalidate();
  }, [factorId, labMode, evalGuard, diagGuard]);

  const handleRunEval = useCallback(
    async (targetFid?: string) => {
      const fid = targetFid || factorId;
      if (!fid) return;
      const token = evalGuard.nextToken();
      setRunning(true);
      setEvalError(null);
      setOrthoResult(null);
      try {
        const res = await runQuantSingleFactorEval({
          factor_id: fid,
          preprocess_config: pp,
          primary_horizon: primaryHorizon,
          horizons: [1, 3, 5, 10, 20, 60],
          n_quantiles: nQuantiles,
          cost_bps_list: [0, 10, 20, 30],
          persist_run: true,
        });
        if (!evalGuard.isCurrent(token)) return;
        setEvalResult(res);
        toast.success(`单因子检验完成（${res.elapsed_seconds}s · RankIC=${fmt(res.ic_summary.rank_ic_mean, 4)}）`);
      } catch (err) {
        if (!evalGuard.isCurrent(token)) return;
        const msg = err instanceof Error ? err.message : String(err);
        setEvalError(msg);
        toast.error(msg);
      } finally {
        if (evalGuard.isCurrent(token)) setRunning(false);
      }
    },
    [factorId, pp, primaryHorizon, nQuantiles, evalGuard],
  );

  const handleRunDiagnostic = useCallback(
    async (targetFid?: string) => {
      const fid = targetFid || factorId;
      if (!fid) return;
      const token = diagGuard.nextToken();
      setDiagRunning(true);
      setDiagError(null);
      const taskId = bgTasks.registerTask({
        id: `quant_diag:${fid}:${Date.now()}`,
        kind: 'quant_job',
        title: `一键全维度体检（${fid}）`,
        stageText: '正在计算 6 组黄金对照、6 周期寻峰与 183 维正交…',
        targetView: 'quant',
      });
      try {
        const res = await runQuantSingleFactorDiagnostic({
          factor_id: fid,
          auto_peak_horizon: true,
          include_orthogonality: diagIncludeOrtho,
          start_date: diagWindowMode === '5y' ? '2022-01-01' : undefined,
        });
        if (!diagGuard.isCurrent(token)) {
          bgTasks.completeTask(taskId, { stageText: '已切换因子，忽略过期体检结果' });
          return;
        }
        setDiagResult(res);
        bgTasks.completeTask(taskId, {
          stageText: `体检完成（T+${res.best_horizon} · ${res.elapsed_seconds}s）`,
        });
        toast.success(
          `全维度体检完成（${res.elapsed_seconds}s · 峰值 T+${res.best_horizon} · RankIC=${fmt(res.primary_detail.ic_summary.rank_ic_mean, 4)}）`,
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        bgTasks.failTask(taskId, msg);
        if (diagGuard.isCurrent(token)) {
          setDiagError(msg);
          toast.error(msg);
        }
      } finally {
        if (diagGuard.isCurrent(token)) setDiagRunning(false);
      }
    },
    [factorId, diagIncludeOrtho, diagWindowMode, bgTasks, diagGuard],
  );

  const handleDrillDownDiagnostic = useCallback(
    (targetFid: string) => {
      setFactorId(targetFid);
      setLabMode('diagnostic');
      void handleRunDiagnostic(targetFid);
    },
    [handleRunDiagnostic],
  );

  const handleRefreshSingleDossier = useCallback(async (targetFid?: string) => {
    const fid = targetFid || factorId;
    if (!fid) return;
    setRefreshingSingleDossier(true);
    try {
      await refreshQuantFactorDossiers({
        factor_ids: [fid],
        include_orthogonality: diagIncludeOrtho,
        force: true,
      });
      toast.success(`已刷新 ${fid} 的 0-LLM 固化体检档案`);
      await loadMeta();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '刷新固化档案失败');
    } finally {
      setRefreshingSingleDossier(false);
    }
  }, [factorId, diagIncludeOrtho, loadMeta]);

  // Auto-run live diagnostic on first entry ONLY if no persisted intake_dossier is already cached
  useEffect(() => {
    const curItem = factors.find((f) => f.factor_id === factorId);
    if (
      labMode === 'diagnostic' &&
      !diagResult &&
      !diagRunning &&
      !diagError &&
      curItem &&
      !curItem.intake_dossier
    ) {
      void handleRunDiagnostic(factorId);
    }
  }, [labMode, factors, factorId, diagResult, diagRunning, diagError, handleRunDiagnostic]);

  // Auto-run manual single-factor eval only when user enters manual mode without a result
  useEffect(() => {
    if (
      labMode === 'factor' &&
      !evalResult &&
      !running &&
      !evalError &&
      factors.length > 0 &&
      factors.some((f) => f.factor_id === factorId)
    ) {
      void handleRunEval(factorId);
    }
  }, [labMode, factors, factorId, evalResult, running, evalError, handleRunEval]);

  const handleSaveTemplate = async () => {
    const name = `${pp.universe_id}_${pp.neutralize_industry}_${pp.winsorize_method}`;
    try {
      await saveQuantPreprocessTemplate({ name, config: pp, is_default: false });
      toast.success(`已保存预处理模板：${name}`);
      void loadMeta();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '保存预处理模板失败');
    }
  };

  const handleRunCorr = async () => {
    if (corrSelected.length < 2) {
      toast.info('请至少勾选 2 个因子计算相关性矩阵');
      return;
    }
    setCorrLoading(true);
    try {
      const res = await runQuantCorrelationMatrix({ factor_ids: corrSelected });
      setCorrResult(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '相关性矩阵计算失败');
    } finally {
      setCorrLoading(false);
    }
  };

  // --- Chart 1: Daily Rank IC Bar + Cumulative Rank IC Line ---
  const icOption = useMemo<EChartsCoreOption | null>(() => {
    if (!evalResult || !evalResult.ic_series.length) return null;
    const days = evalResult.ic_series.map((d) => d.trade_day);
    const rics = evalResult.ic_series.map((d) => d.rank_ic ?? 0);
    const cums = evalResult.ic_series.map((d) => d.cum_rank_ic);
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 48, right: 52, top: 30, bottom: 28 },
      xAxis: { type: 'category', data: days, axisLabel: { color: palette.axis, fontSize: 10 } },
      yAxis: [
        {
          type: 'value',
          name: 'RankIC',
          axisLabel: { color: palette.axis, fontSize: 10 },
          splitLine: { lineStyle: { color: palette.grid } },
        },
        {
          type: 'value',
          name: '累计',
          axisLabel: { color: palette.axis, fontSize: 10 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '日 RankIC',
          type: 'bar',
          data: rics.map((v) => ({ value: v, itemStyle: { color: v >= 0 ? palette.up : palette.down } })),
        },
        {
          name: '累计 RankIC',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 2, color: palette.accent },
          data: cums,
        },
      ],
    };
  }, [evalResult, palette]);

  // --- Chart 2: Multi-Horizon IC Decay ---
  const horizonOption = useMemo<EChartsCoreOption | null>(() => {
    if (!evalResult || !evalResult.horizon_decay.length) return null;
    const labels = evalResult.horizon_decay.map((h) => `${h.horizon_days}D`);
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 48, right: 20, top: 30, bottom: 28 },
      xAxis: { type: 'category', data: labels, axisLabel: { color: palette.axis, fontSize: 11 } },
      yAxis: {
        type: 'value',
        axisLabel: { color: palette.axis, fontSize: 10 },
        splitLine: { lineStyle: { color: palette.grid } },
      },
      series: [
        {
          name: 'RankIC 均值',
          type: 'bar',
          data: evalResult.horizon_decay.map((h) => h.rank_ic_mean ?? 0),
          itemStyle: { color: palette.accent },
        },
        {
          name: 'Normal IC 均值',
          type: 'bar',
          data: evalResult.horizon_decay.map((h) => h.ic_mean ?? 0),
          itemStyle: { color: palette.up, opacity: 0.75 },
        },
      ],
    };
  }, [evalResult, palette]);

  // --- Chart 3: Stratified Quantile NAV ---
  const quantileOption = useMemo<EChartsCoreOption | null>(() => {
    if (!evalResult) return null;
    const pack = evalResult.quantiles[navMode];
    if (!pack || !pack.series.length) return null;
    const days = pack.series.map((pt) => String(pt.trade_day));
    const nq = evalResult.quantiles.n_quantiles;
    const seriesList: Array<Record<string, unknown>> = [];
    for (let q = 1; q <= nq; q += 1) {
      const key = `Q${q}`;
      seriesList.push({
        name: key,
        type: 'line',
        showSymbol: false,
        lineStyle: { width: q === 1 || q === nq ? 2.2 : 1.4, color: palette.series[(q - 1) % palette.series.length] },
        data: pack.series.map((pt) => Number(pt[key] ?? 1)),
      });
    }
    seriesList.push({
      name: '多空 (Qn-Q1)',
      type: 'line',
      showSymbol: false,
      lineStyle: { width: 2.2, type: 'dashed', color: palette.accent },
      data: pack.series.map((pt) => Number(pt.long_short_nav ?? 1)),
    });
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 10.5 } },
      grid: { left: 48, right: 20, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: days, axisLabel: { color: palette.axis, fontSize: 10 } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: palette.axis, fontSize: 10 },
        splitLine: { lineStyle: { color: palette.grid } },
      },
      series: seriesList,
    };
  }, [evalResult, navMode, palette]);

  // --- Chart 4: Transaction Cost Decay (0-30 bps) ---
  const costOption = useMemo<EChartsCoreOption | null>(() => {
    if (!evalResult || !evalResult.quantiles.cost_decay.length) return null;
    const cd = evalResult.quantiles.cost_decay;
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 52, right: 20, top: 30, bottom: 28 },
      xAxis: { type: 'category', data: cd.map((c) => `${c.cost_bps} bps`), axisLabel: { color: palette.axis, fontSize: 11 } },
      yAxis: {
        type: 'value',
        axisLabel: { color: palette.axis, fontSize: 10, formatter: (v: number) => `${(v * 100).toFixed(0)}%` },
        splitLine: { lineStyle: { color: palette.grid } },
      },
      series: [
        {
          name: 'Top 组年化净收益',
          type: 'line',
          symbolSize: 7,
          lineStyle: { width: 2.2, color: palette.up },
          data: cd.map((c) => c.top_annualized_return ?? 0),
        },
        {
          name: '多空年化净收益',
          type: 'line',
          symbolSize: 7,
          lineStyle: { width: 2.2, color: palette.accent },
          data: cd.map((c) => c.ls_annualized_return ?? 0),
        },
      ],
    };
  }, [evalResult, palette]);

  // --- Chart 5: Serendipity Market Environment Thermometer Regime Slicing ---
  const regimeOption = useMemo<EChartsCoreOption | null>(() => {
    if (!evalResult || !evalResult.regime_slices.length) return null;
    const slices = evalResult.regime_slices;
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 48, right: 20, top: 30, bottom: 28 },
      xAxis: {
        type: 'category',
        data: slices.map((s) => `${s.regime_label}\n(${s.days}日)`),
        axisLabel: { color: palette.axis, fontSize: 10.5 },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: palette.axis, fontSize: 10 },
        splitLine: { lineStyle: { color: palette.grid } },
      },
      series: [
        {
          name: 'RankIC 均值',
          type: 'bar',
          data: slices.map((s) => ({
            value: s.rank_ic_mean ?? 0,
            itemStyle: { color: (s.rank_ic_mean ?? 0) >= 0 ? palette.up : palette.down },
          })),
        },
      ],
    };
  }, [evalResult, palette]);

  // --- Chart 6: Multi-Factor Spearman Correlation Heatmap ---
  const corrOption = useMemo<EChartsCoreOption | null>(() => {
    if (!corrResult || corrResult.factors.length < 2) return null;
    const fids = corrResult.factors;
    const data: Array<[number, number, number]> = [];
    for (let i = 0; i < fids.length; i += 1) {
      for (let j = 0; j < fids.length; j += 1) {
        const val = corrResult.matrix[i]?.[j];
        data.push([j, i, val != null ? Number(val.toFixed(2)) : 0]);
      }
    }
    return {
      tooltip: {
        position: 'top',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      grid: { left: 130, right: 20, top: 14, bottom: 96 },
      xAxis: { type: 'category', data: fids, axisLabel: { color: palette.axis, fontSize: 10, rotate: 24 } },
      yAxis: { type: 'category', data: fids, axisLabel: { color: palette.axis, fontSize: 10 } },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: 'horizontal',
        left: 'center',
        bottom: 0,
        inRange: { color: ['#059669', '#64748b', '#e11d48'] },
        textStyle: { color: palette.axis, fontSize: 10 },
      },
      series: [
        {
          name: 'Spearman 相关性',
          type: 'heatmap',
          data,
          label: { show: true, fontSize: 10, color: '#ffffff' },
        },
      ],
    };
  }, [corrResult, palette]);

  const correlationCard = (
    <section className="quant-card sp-col-12" data-testid="quant-corr-matrix-card">
      <div className="quant-card-header">
        <div className="quant-card-title" style={{ fontSize: 13.5 }}>
          <Grid3X3 size={15} />
          <span>多因子 Spearman 相关性矩阵（SVG 热力图）</span>
        </div>
        <button
          type="button"
          className="quant-btn"
          onClick={handleRunCorr}
          disabled={corrLoading || corrSelected.length < 2}
        >
          <Play size={13} />
          <span>{corrLoading ? '计算中…' : `计算相关性 (${corrSelected.length} 因子)`}</span>
        </button>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
        {factors.slice(0, 28).map((f) => {
          const checked = corrSelected.includes(f.factor_id);
          const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
          return (
            <label
              key={f.factor_id}
              className="quant-op-chip"
              title={`${disp.fullLabel} (${f.factor_id})`}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}
            >
              <input
                type="checkbox"
                checked={checked}
                onChange={() =>
                  setCorrSelected((prev) =>
                    prev.includes(f.factor_id)
                      ? prev.filter((x) => x !== f.factor_id)
                      : [...prev, f.factor_id],
                  )
                }
              />
              <span>{disp.fullLabel}</span>
            </label>
          );
        })}
      </div>

      {corrOption && <SvgChartCard title="因子秩相关性热力图（SVG）" option={corrOption} testId="quant-chart-corr" />}
    </section>
  );

  const showLeftRail = labMode === 'diagnostic' || labMode === 'factor';

  return (
    <div
      className={showLeftRail ? 'sp-workbench-split' : 'quant-canvas-stack'}
      style={showLeftRail ? ({ '--sp-rail-w': '320px' } as React.CSSProperties) : undefined}
      data-testid="quant-single-factor-lab-tab"
    >
      {/* Left Sticky Control Rail (Compact in One-Click Diagnostic mode; Full 8-Knob Rail in Manual mode) */}
      {showLeftRail && (
        <aside
          className="quant-card quant-rail-card sp-sticky-rail"
          data-testid="quant-single-control-rail"
        >
          {labMode === 'diagnostic' ? (
            <>
              <div className="quant-card-header" style={{ marginBottom: 2 }}>
                <div className="quant-card-title" style={{ fontSize: 14 }}>
                  <Zap size={15} />
                  <span>一键全维度体检</span>
                </div>
                <span className="quant-badge quant-badge-neutral">0 LLM</span>
              </div>

              <div className="quant-rail-form">
                <div className="quant-field">
                  <label>待检因子</label>
                  <select
                    className="quant-select"
                    value={factorId}
                    onChange={(e) => setFactorId(e.target.value)}
                    data-testid="quant-eval-factor-select"
                  >
                    {factors.map((f) => {
                      const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                      return (
                        <option key={f.factor_id} value={f.factor_id}>
                          {disp.fullLabel} ({disp.directionTag})
                        </option>
                      );
                    })}
                  </select>
                </div>

                <div className="quant-field">
                  <label>样本区间</label>
                  <select
                    className="quant-select"
                    value={diagWindowMode}
                    onChange={(e) => setDiagWindowMode(e.target.value as '5y' | 'all')}
                    data-testid="quant-diag-window-select"
                  >
                    <option value="5y">近 5 年跨周期 (2022+ · 推荐)</option>
                    <option value="all">全历史 PIT 面板</option>
                  </select>
                </div>

                <div className="quant-field">
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={diagIncludeOrtho}
                      onChange={(e) => setDiagIncludeOrtho(e.target.checked)}
                      data-testid="quant-diag-ortho-checkbox"
                    />
                    <span>同步执行 183 维传统因子防换皮扫描</span>
                  </label>
                </div>

                {diagError && (
                  <div className="quant-badge quant-badge-err" style={{ padding: '6px 10px', borderRadius: 8, whiteSpace: 'normal' }}>
                    {diagError}
                  </div>
                )}

                <div className="quant-rail-actions">
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary quant-btn-block"
                    onClick={() => void handleRunDiagnostic()}
                    disabled={diagRunning || !factorId}
                    data-testid="quant-run-diagnostic-btn"
                  >
                    <Zap size={13} />
                    <span>{diagRunning ? '6 组对照 + 正交计算中…' : '一键运行全维度体检'}</span>
                  </button>
                </div>

                {/* Collapsible Locked Standard Hygiene Defaults */}
                <div
                  className="rounded-lg border p-2.5 space-y-2"
                  style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-subtle)' }}
                  data-testid="quant-diag-hygiene-accordion"
                >
                  <button
                    type="button"
                    className="w-full flex items-center justify-between text-xs font-semibold"
                    style={{ color: 'var(--fg-secondary)' }}
                    onClick={() => setHygieneExpanded((prev) => !prev)}
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Lock size={12} />
                      <span>标准卫生条件（已自动锁定）</span>
                    </span>
                    {hygieneExpanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                  {hygieneExpanded && (
                    <ul className="text-[11px] space-y-1 pl-1" style={{ color: 'var(--fg-muted)' }}>
                      <li>• 去极值：MAD 3×（截尾稳健组用 5%–95%）</li>
                      <li>• 缺失策略：保留 NaN（ADR-02 绝不填 0）</li>
                      <li>• 标准化：Z-Score（对照含 Rank 排序组）</li>
                      <li>• 分层组数：5 组（EW / VW 双口径）</li>
                      <li>• 交易过滤：剔 ST / 停牌 / 一字板 / 上市&lt;60日</li>
                      <li>• 持有期：T+1/3/5/10/20/60 自动寻峰</li>
                    </ul>
                  )}
                </div>

                <button
                  type="button"
                  className="quant-btn quant-btn-block"
                  onClick={() => setLabMode('factor')}
                  data-testid="quant-switch-to-manual-btn"
                >
                  <SlidersHorizontal size={13} />
                  <span>需要微调旋钮？切至高级自定义 →</span>
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="quant-card-header" style={{ marginBottom: 2 }}>
                <div className="quant-card-title" style={{ fontSize: 14 }}>
                  <BarChart3 size={15} />
                  <span>单因子参数控台</span>
                </div>
                <span className="quant-badge quant-badge-neutral">0 LLM</span>
              </div>

              <div className="quant-rail-form">
          <div className="quant-field">
            <label>待检因子</label>
            <select
              className="quant-select"
              value={factorId}
              onChange={(e) => setFactorId(e.target.value)}
              data-testid="quant-eval-factor-select"
            >
              {factors.map((f) => {
                const disp = getFactorDisplay(f.factor_id, f.name, f.category, f.direction);
                return (
                  <option key={f.factor_id} value={f.factor_id}>
                    {disp.fullLabel} ({disp.directionTag})
                  </option>
                );
              })}
            </select>
          </div>

          <div className="quant-field">
            <label>股票池宇宙（含主站导入池）</label>
            <select
              className="quant-select"
              value={pp.universe_id}
              onChange={(e) => setPp((prev) => ({ ...prev, universe_id: e.target.value }))}
              data-testid="quant-eval-universe-select"
            >
              <optgroup label="内置全A与9大宽基（月末前向填充）">
                {(universes.builtins.length > 0
                  ? universes.builtins
                  : [{ universe_id: 'ALL_A', name: '全 A 股' }]
                ).map((u) => (
                  <option key={u.universe_id} value={u.universe_id}>
                    {u.name}
                  </option>
                ))}
              </optgroup>
              {universes.customs.length > 0 && (
                <optgroup label="自定义 / 主站一键导入股票池">
                  {universes.customs.map((u) => (
                    <option key={u.universe_id} value={u.universe_id}>
                      {u.name} ({u.symbol_count ?? 0}只)
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>

          <div className="quant-rail-row-2">
            <div className="quant-field">
              <label>主持有期</label>
              <select
                className="quant-select"
                value={String(primaryHorizon)}
                onChange={(e) => setPrimaryHorizon(Number(e.target.value))}
              >
                <option value="1">T+1</option>
                <option value="3">T+3</option>
                <option value="5">T+5</option>
                <option value="10">T+10</option>
                <option value="20">T+20</option>
              </select>
            </div>
            <div className="quant-field">
              <label>分层组数</label>
              <select
                className="quant-select"
                value={String(nQuantiles)}
                onChange={(e) => setNQuantiles(Number(e.target.value))}
              >
                <option value="5">5 组</option>
                <option value="10">10 组</option>
              </select>
            </div>
          </div>

          <div className="quant-rail-row-2">
            <div className="quant-field">
              <label>去极值</label>
              <select
                className="quant-select"
                value={pp.winsorize_method}
                onChange={(e) => setPp((prev) => ({ ...prev, winsorize_method: e.target.value as QuantPreprocessConfig['winsorize_method'] }))}
              >
                <option value="mad">MAD 3×</option>
                <option value="sigma">3σ</option>
                <option value="quantile">1–99%</option>
                <option value="none">不去极值</option>
              </select>
            </div>
            <div className="quant-field">
              <label>缺失策略</label>
              <select
                className="quant-select"
                value={pp.nan_policy}
                onChange={(e) => setPp((prev) => ({ ...prev, nan_policy: e.target.value as QuantPreprocessConfig['nan_policy'] }))}
              >
                <option value="keep">保留 NaN</option>
                <option value="industry_median">行业中位</option>
                <option value="market_median">全市场中位</option>
              </select>
            </div>
          </div>

          <div className="quant-rail-row-2">
            <div className="quant-field">
              <label>行业中性化</label>
              <select
                className="quant-select"
                value={pp.neutralize_industry}
                onChange={(e) => setPp((prev) => ({ ...prev, neutralize_industry: e.target.value as QuantPreprocessConfig['neutralize_industry'] }))}
              >
                <option value="sw_l1">申万一级 OLS</option>
                <option value="sw_l2">申万二级 OLS</option>
                <option value="none">不中性化</option>
              </select>
            </div>
            <div className="quant-field">
              <label>标准化</label>
              <select
                className="quant-select"
                value={pp.standardize_method}
                onChange={(e) => setPp((prev) => ({ ...prev, standardize_method: e.target.value as QuantPreprocessConfig['standardize_method'] }))}
              >
                <option value="zscore">Z-Score</option>
                <option value="rank">Rank [0,1]</option>
                <option value="rank_gaussian">Rank-Gauss</option>
                <option value="none">不标准化</option>
              </select>
            </div>
          </div>

          <div className="quant-field">
            <label>过滤与市值中性</label>
            <div className="quant-rail-checks">
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <input
                  type="checkbox"
                  checked={pp.neutralize_size}
                  onChange={(e) => setPp((prev) => ({ ...prev, neutralize_size: e.target.checked }))}
                />
                市值中性
              </label>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <input
                  type="checkbox"
                  checked={pp.exclude_st}
                  onChange={(e) => setPp((prev) => ({ ...prev, exclude_st: e.target.checked }))}
                />
                剔除 ST
              </label>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <input
                  type="checkbox"
                  checked={pp.exclude_one_word_limit}
                  onChange={(e) => setPp((prev) => ({ ...prev, exclude_one_word_limit: e.target.checked }))}
                />
                剔一字板
              </label>
            </div>
          </div>

          {templates.length > 0 && (
            <div className="quant-field">
              <label>套用预处理模板</label>
              <select
                className="quant-select"
                defaultValue=""
                onChange={(e) => {
                  const found = templates.find((t) => t.template_id === e.target.value);
                  if (found) setPp(found.config);
                }}
              >
                <option value="">选择已存预处理模板…</option>
                {templates.map((t) => (
                  <option key={t.template_id} value={t.template_id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {evalError && (
          <div className="quant-badge quant-badge-err" style={{ padding: '6px 10px', borderRadius: 8, whiteSpace: 'normal' }}>
            {evalError}
          </div>
        )}

        <div className="quant-rail-actions">
          <button
            type="button"
            className="quant-btn quant-btn-primary quant-btn-block"
            onClick={() => {
              if (labMode !== 'factor') setLabMode('factor');
              void handleRunEval();
            }}
            disabled={running || !factorId}
            data-testid="quant-run-single-eval-btn"
          >
            <Play size={13} />
            <span>{running ? '检验计算中…' : '运行单因子检验'}</span>
          </button>
          <button type="button" className="quant-btn quant-btn-block" onClick={handleSaveTemplate}>
            <Save size={13} />
            <span>存为预处理模板</span>
          </button>
        </div>
            </>
          )}
      </aside>
      )}

      {/* Right Bento Results Canvas */}
      <div className="quant-canvas-stack" data-testid="quant-single-canvas">
        {/* Compact 4-Mode Switcher Strip */}
        <div className="quant-top-strip" data-testid="quant-single-mode-strip">
          <FluidTabs<'diagnostic' | 'tournament' | 'factor' | 'corr_event'>
            options={[
              { id: 'diagnostic', label: '⚡ 一键全维度体检', icon: <Zap size={13} /> },
              { id: 'tournament', label: '🏆 全因子一键赛马', icon: <Trophy size={13} /> },
              { id: 'factor', label: '🎛 高级自定义单因子', icon: <SlidersHorizontal size={13} /> },
              { id: 'corr_event', label: '📊 相关性与事件研究', icon: <Grid3X3 size={13} /> },
            ]}
            value={labMode}
            onChange={setLabMode}
            ariaLabel="单因子检验模式切换"
            layoutId="quant-single-lab-mode"
            size="sm"
          />
          {labMode === 'diagnostic' && diagResult && (
            <span style={{ fontSize: 11.5, color: 'var(--fg-muted)' }} className="font-mono">
              {diagResult.factor_id} · 峰值 T+{diagResult.best_horizon} · {diagResult.start_date} ~ {diagResult.end_date}
            </span>
          )}
          {labMode === 'factor' && evalResult && (
            <span style={{ fontSize: 11.5, color: 'var(--fg-muted)' }} className="font-mono">
              {evalResult.factor_id} · T+{evalResult.primary_horizon} · {evalResult.start_date} ~ {evalResult.end_date}
            </span>
          )}
        </div>

        {labMode === 'diagnostic' ? (
          <div className="quant-canvas-stack">
            {/* Package QF4: Instant Zero-Wait Persisted Dossier + Role + Cached AI Memo Summary Card */}
            {selectedFactorItem?.intake_dossier && (
              <section
                className="quant-card"
                data-testid="quant-tab2-instant-dossier-card"
                style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
              >
                {(() => {
                  const dossier = selectedFactorItem.intake_dossier;
                  const roleMeta = getFactorRoleMeta(selectedFactorItem.usage_role);
                  const verdictBadge = getDossierVerdictBadge(dossier.verdict_level);
                  const disp = getFactorDisplay(
                    selectedFactorItem.factor_id,
                    selectedFactorItem.name,
                    selectedFactorItem.category,
                    selectedFactorItem.direction,
                  );
                  return (
                    <>
                      <div className="quant-card-header" style={{ marginBottom: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                          <strong style={{ fontSize: 14 }}>{disp.fullLabel}</strong>
                          <span
                            style={{
                              fontSize: 11,
                              fontWeight: 700,
                              padding: '2px 8px',
                              borderRadius: 999,
                              background: roleMeta.badgeStyle.bg,
                              color: roleMeta.badgeStyle.fg,
                              border: `1px solid ${roleMeta.badgeStyle.border}`,
                            }}
                          >
                            {roleMeta.label}
                            {selectedFactorItem.usage_role_source === 'manual' ? ' · 人工' : ''}
                          </span>
                          <span
                            style={{
                              fontSize: 11,
                              fontWeight: 700,
                              padding: '2px 8px',
                              borderRadius: 999,
                              color: verdictBadge.color,
                              background: verdictBadge.bg,
                            }}
                          >
                            {verdictBadge.label}
                          </span>
                          {selectedFactorItem.dossier_stale ? (
                            <span
                              className="quant-badge quant-badge-warn"
                              data-testid="quant-tab2-dossier-stale-badge"
                            >
                              PIT 数据已更新 ({selectedFactorItem.pit_watermark}) · 建议刷新
                            </span>
                          ) : (
                            <span
                              className="quant-badge quant-badge-ok"
                              data-testid="quant-tab2-dossier-fresh-badge"
                            >
                              已对齐最新 PIT ({dossier.pit_panel_end_date || '—'})
                            </span>
                          )}
                        </div>
                        <div className="quant-toolbar">
                          <button
                            type="button"
                            className="quant-btn"
                            disabled={refreshingSingleDossier}
                            onClick={() => void handleRefreshSingleDossier(selectedFactorItem.factor_id)}
                            data-testid="quant-tab2-refresh-dossier-btn"
                          >
                            <RefreshCw size={12} className={refreshingSingleDossier ? 'animate-spin' : undefined} />
                            <span>{refreshingSingleDossier ? '刷新中…' : '刷新固化档案'}</span>
                          </button>
                          <button
                            type="button"
                            className="quant-btn quant-btn-primary"
                            disabled={diagRunning}
                            onClick={() => void handleRunDiagnostic(selectedFactorItem.factor_id)}
                            data-testid="quant-tab2-expand-live-charts-btn"
                          >
                            <Zap size={12} />
                            <span>
                              {diagRunning
                                ? '计算完整 6 组交互图表中…'
                                : diagResult?.factor_id === selectedFactorItem.factor_id
                                  ? '重跑实时图表'
                                  : '展开实时 6 组交互图表'}
                            </span>
                          </button>
                        </div>
                      </div>

                      <div style={{ fontSize: 12.5, color: 'var(--fg-secondary)' }}>
                        {dossier.verdict_headline}
                      </div>

                      <div className="quant-kpi-grid">
                        <div className="quant-kpi-card">
                          <span>峰值持有期 / 实测方向</span>
                          <strong>
                            T+{dossier.best_horizon} · {dossier.empirical_direction > 0 ? '正向 (+1)' : '反向 (-1)'}
                          </strong>
                          <small>{dossier.trading_days} 交易日 ({dossier.start_date} ~ {dossier.end_date})</small>
                        </div>
                        <div className="quant-kpi-card">
                          <span>最适用股票池</span>
                          <strong>{getUniverseShortLabel(dossier.best_universe_key)}</strong>
                          <small>覆盖率 {fmtPct(dossier.coverage_ratio, 1)}</small>
                        </div>
                        <div className="quant-kpi-card">
                          <span>基准 RankIC / ICIR</span>
                          <strong>
                            {fmt(dossier.primary_kpis?.rank_ic_mean, 4)} / {fmt(dossier.primary_kpis?.rank_icir, 2)}
                          </strong>
                          <small>
                            单调性 {fmt(dossier.primary_kpis?.monotonicity_score, 2)} · 20bps 多空 {fmtPct(dossier.primary_kpis?.cost_20bps_ls_annualized_return, 1)}
                          </small>
                        </div>
                        <div className="quant-kpi-card">
                          <span>中性化留存 / 正交参考</span>
                          <strong>{fmtPct(dossier.neutralization_retention, 1)}</strong>
                          <small>
                            {dossier.orthogonality_summary?.status === 'ready'
                              ? `183 维留存 ${fmtPct(dossier.orthogonality_summary.ic_retention_ratio, 1)}`
                              : dossier.is_traditional_baseline
                                ? '传统基准（豁免换皮红牌）'
                                : '183 维正交待扫描'}
                          </small>
                        </div>
                      </div>

                      {selectedFactorItem.ai_memo && (
                        <div
                          className="rounded-lg border p-3 space-y-1.5 text-xs"
                          style={{
                            borderColor: 'rgba(99, 102, 241, 0.28)',
                            background: 'var(--bg-subtle)',
                          }}
                          data-testid="quant-tab2-cached-memo-card"
                        >
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                            <span style={{ fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5, color: '#6366f1' }}>
                              <BookOpen size={13} />
                              <span>AI 白话说明书（永久缓存）</span>
                            </span>
                            <span className="font-mono" style={{ fontSize: 10.5, color: 'var(--fg-muted)' }}>
                              {selectedFactorItem.ai_memo.model || 'cached'}
                            </span>
                          </div>
                          <div style={{ lineHeight: 1.6 }}>{selectedFactorItem.ai_memo.plain_summary}</div>
                          {selectedFactorItem.ai_memo.best_scenarios && (
                            <div style={{ color: 'var(--fg-secondary)' }}>
                              <strong>适用场景：</strong>
                              {selectedFactorItem.ai_memo.best_scenarios}
                            </div>
                          )}
                          {selectedFactorItem.ai_memo.pairing_suggestions.length > 0 && (
                            <div style={{ color: 'var(--fg-secondary)' }}>
                              <strong>互补搭配：</strong>
                              {selectedFactorItem.ai_memo.pairing_suggestions.join('；')}
                            </div>
                          )}
                          {selectedFactorItem.ai_memo.pitfalls.length > 0 && (
                            <div style={{ color: '#d97706' }}>
                              <strong>注意陷阱：</strong>
                              {selectedFactorItem.ai_memo.pitfalls.join('；')}
                            </div>
                          )}
                        </div>
                      )}
                    </>
                  );
                })()}
              </section>
            )}

            {diagResult && diagResult.factor_id === factorId ? (
              <SingleFactorDiagnosticPanel
                diagnostic={diagResult}
                factorItem={selectedFactorItem}
                factorCart={factorCart}
                onAddToFactorCart={onAddToFactorCart}
                onBuildStrategyFromCart={onBuildStrategyFromCart}
                onOpenTerminal1m={onOpenTerminal1m}
              />
            ) : !selectedFactorItem?.intake_dossier ? (
              <section className="quant-card sp-col-12">
                <div className="quant-empty">
                  {diagRunning
                    ? '正在共享读取 PIT 面板并一次性计算 6 组黄金对照、6 周期自动寻峰与 183 维正交照妖镜…'
                    : '请在左侧选择待检因子并点击「一键运行全维度体检」。'}
                </div>
              </section>
            ) : null}
          </div>
        ) : labMode === 'tournament' ? (
          <FactorTournamentPanel
            factorCart={factorCart}
            onAddToFactorCart={onAddToFactorCart}
            onBuildStrategyFromCart={onBuildStrategyFromCart}
            onDrillDownDiagnostic={handleDrillDownDiagnostic}
          />
        ) : labMode === 'corr_event' ? (
          <div className="space-y-4">
            <div className="sp-bento-12">{correlationCard}</div>
            <EventStudyPanel />
          </div>
        ) : (
          <div className="sp-bento-12">
            {/* Row 1 (12-col): Compact KPI Strip */}
            {evalResult ? (
              <>
                {verdict && (
                  <div className="sp-col-12">
                    <QuantVerdictBanner
                      report={verdict}
                      testId="quant-single-verdict-banner"
                      actions={
                        <>
                          {onAddToFactorCart && (
                            <button
                              type="button"
                              className="quant-btn"
                              onClick={() => onAddToFactorCart(evalResult.factor_id)}
                              data-testid="quant-single-add-cart-btn"
                            >
                              {factorCart.includes(evalResult.factor_id) ? (
                                <>
                                  <Check size={13} />
                                  <span>已在候选篮</span>
                                </>
                              ) : (
                                <>
                                  <Plus size={13} />
                                  <span>加入策略候选篮</span>
                                </>
                              )}
                            </button>
                          )}
                          {onBuildStrategyFromCart && (
                            <button
                              type="button"
                              className="quant-btn quant-btn-primary"
                              onClick={() => onBuildStrategyFromCart(evalResult.factor_id)}
                              data-testid="quant-single-build-strategy-btn"
                            >
                              <span>
                                {factorCart.length > 0 ? `用候选篮建策略 (${factorCart.length})` : '用此因子建策略'}
                              </span>
                              <ArrowRight size={13} />
                            </button>
                          )}
                        </>
                      }
                    />
                  </div>
                )}

                <section className="quant-kpi-grid sp-col-12" data-testid="quant-eval-kpi-grid">
                  <div className="quant-kpi-card">
                    <span>Rank IC 均值（T+{evalResult.primary_horizon}）</span>
                    <strong>{fmt(evalResult.ic_summary.rank_ic_mean, 4)}</strong>
                    <small>Normal IC {fmt(evalResult.ic_summary.ic_mean, 4)} · 胜率 {fmtPct(evalResult.ic_summary.rank_ic_win_rate, 1)}</small>
                    <div className="flex flex-wrap gap-1">
                      <MetricBenchmarkBadge metric={verdict?.metrics.rank_ic_mean} />
                      <MetricBenchmarkBadge metric={verdict?.metrics.rank_ic_win_rate} compact prefix="胜率" />
                    </div>
                  </div>
                  <div className="quant-kpi-card">
                    <span>Rank ICIR</span>
                    <strong>{fmt(evalResult.ic_summary.rank_icir, 3)}</strong>
                    <small>Newey-West t = {fmt(evalResult.ic_summary.rank_ic_nw_t, 2)} (p={fmt(evalResult.ic_summary.rank_ic_nw_p, 4)})</small>
                    <div className="flex flex-wrap gap-1">
                      <MetricBenchmarkBadge metric={verdict?.metrics.rank_icir} />
                      <MetricBenchmarkBadge metric={verdict?.metrics.rank_ic_nw_t} compact prefix="t值" />
                    </div>
                  </div>
                  <div className="quant-kpi-card">
                    <span>分层单调性 MR</span>
                    <strong>{fmt(evalResult.quantiles.monotonicity.score, 2)}</strong>
                    <small>{evalResult.quantiles.monotonicity.is_strictly_monotonic ? '严格单调' : '非严格单调'}</small>
                    <MetricBenchmarkBadge metric={verdict?.metrics.monotonicity} />
                  </div>
                  <div className="quant-kpi-card">
                    <span>Top 组日均双边换手</span>
                    <strong>{fmtPct(evalResult.quantiles.turnover.top_mean, 2)}</strong>
                    <small>半衰期 {evalResult.autocorrelation.half_life_days != null ? `${evalResult.autocorrelation.half_life_days} 日` : '—'}</small>
                    <MetricBenchmarkBadge metric={verdict?.metrics.top_turnover} />
                  </div>
                  <div className="quant-kpi-card">
                    <span>扣 20bps 费后多空年化</span>
                    <strong>{verdict?.metrics.ls_20bps_ann?.formattedValue ?? '—'}</strong>
                    <small>有效行 {evalResult.preprocessing.valid_output_rows.toLocaleString('zh-CN')} · NaN {fmtPct(evalResult.preprocessing.nan_fill_rate, 2)}</small>
                    <MetricBenchmarkBadge metric={verdict?.metrics.ls_20bps_ann} />
                  </div>
                  <div className="quant-kpi-card">
                    <span>ADR-19 样本门禁</span>
                    <strong style={{ fontSize: 14 }}>{evalResult.sample_adequacy_detail.badge}</strong>
                    <small>{evalResult.trading_days} 有效日 ({evalResult.start_date} ~ {evalResult.end_date})</small>
                  </div>
                </section>

                {/* Row 2 (7:5): Cumulative RankIC Primary Chart + Quantile Stratified NAV */}
                <SvgChartCard
                  className="sp-col-7"
                  title="每日 RankIC 与累计 RankIC 曲线（SVG）"
                  option={icOption}
                  tall
                  testId="quant-chart-ic"
                />
                <SvgChartCard
                  className="sp-col-5"
                  title={`${evalResult.quantiles.n_quantiles} 组分层净值与多空曲线（SVG）`}
                  option={quantileOption}
                  tall
                  testId="quant-chart-quantile"
                  headerRight={
                    <FluidTabs<'equal_weight' | 'cap_weight'>
                      options={[
                        { id: 'equal_weight', label: '等权 EW' },
                        { id: 'cap_weight', label: '市值 VW' },
                      ]}
                      value={navMode}
                      onChange={setNavMode}
                      ariaLabel="分层加权口径"
                      layoutId="quant-nav-weight-mode"
                      size="sm"
                    />
                  }
                />

                {/* Row 3 (7:5 inside card): 183-dim Orthogonality GlassBox (7) + Extreme Samples (5) */}
                <div className="sp-col-12">
                  <Suspense fallback={null}>
                    <FactorOrthogonalityGlassBoxCard
                      factorId={evalResult.factor_id}
                      evalRunId={evalResult.eval_run_id}
                      primaryHorizon={evalResult.primary_horizon}
                      startDate={evalResult.start_date}
                      endDate={evalResult.end_date}
                      extremeSamples={evalResult.extreme_samples}
                      onOpenTerminal1m={onOpenTerminal1m}
                      onResultChange={setOrthoResult}
                      retentionMetric={verdict?.metrics.ortho_retention}
                      r2Metric={verdict?.metrics.ortho_ols_r2}
                    />
                  </Suspense>
                </div>

                {/* Row 4 (6:6 + 6:6): Horizon Decay, Cost Decay, Regime Slicing & Size/Industry RankIC */}
                <SvgChartCard
                  className="sp-col-6"
                  title="多持有期 IC 衰减（1/3/5/10/20/60 日 · SVG）"
                  option={horizonOption}
                  testId="quant-chart-horizon"
                />
                <SvgChartCard
                  className="sp-col-6"
                  title="交易成本衰减曲线（0–30 bps · SVG）"
                  option={costOption}
                  testId="quant-chart-cost"
                />
                <SvgChartCard
                  className="sp-col-6"
                  title="Serendipity 市场环境温度计分状态切片（SVG）"
                  option={regimeOption}
                  testId="quant-chart-regime"
                />
                <div className="quant-card sp-col-6">
                  <div className="quant-card-header" style={{ marginBottom: 8 }}>
                    <h3 className="quant-card-title" style={{ fontSize: 13.5 }}>市值分层 &amp; 申万一级行业 RankIC</h3>
                  </div>
                  <div className="quant-table-wrap" style={{ maxHeight: 295, overflowY: 'auto' }}>
                    <table className="quant-table">
                      <thead>
                        <tr>
                          <th>分层 / 申万行业</th>
                          <th>样本日</th>
                          <th>日均股数</th>
                          <th>RankIC</th>
                          <th>RankICIR</th>
                        </tr>
                      </thead>
                      <tbody>
                        {evalResult.size_ic_heatmap.map((s) => (
                          <tr key={`sz-${s.tier_id}`}>
                            <td style={{ fontWeight: 600 }}>{s.tier_label}</td>
                            <td>{s.days}</td>
                            <td>{s.avg_stocks}</td>
                            <td className="font-mono">{fmt(s.rank_ic_mean, 4)}</td>
                            <td className="font-mono">{fmt(s.rank_icir, 2)}</td>
                          </tr>
                        ))}
                        {evalResult.industry_ic_heatmap.slice(0, 12).map((ind) => (
                          <tr key={`ind-${ind.sw_l1_name}`}>
                            <td>{ind.sw_l1_name}</td>
                            <td>{ind.days}</td>
                            <td>{ind.avg_stocks}</td>
                            <td className="font-mono">{fmt(ind.rank_ic_mean, 4)}</td>
                            <td className="font-mono">{fmt(ind.rank_icir, 2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            ) : (
              <section className="quant-card sp-col-12">
                <div className="quant-empty">
                  {running ? '正在计算横截面 RankIC、分层净值与 183 维正交照妖镜…' : '请在左侧控台选择因子与预处理参数，点击「运行单因子检验」。'}
                </div>
              </section>
            )}

            {/* Multi-Factor Correlation Matrix */}
            {correlationCard}
          </div>
        )}
      </div>
    </div>
  );
}
