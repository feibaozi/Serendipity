import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Grid3X3,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import {
  fetchQuantBacktestBarra,
  fetchQuantBacktestBrinson,
  fetchQuantBacktests,
  fetchQuantBacktestStressTest,
  runQuantCpcv,
  runQuantParamSweep,
  type QuantBacktestRunItem,
  type QuantBarraAttributionResponse,
  type QuantBrinsonResponse,
  type QuantCpcvResponse,
  type QuantParamSweepResponse,
  type QuantStressTestResponse,
} from '../../api/quant';
import { QuantProSvgChart } from './QuantProSvgChart';
import { toast } from '../../components/ui';
import { useBackgroundTasks } from '../shell/backgroundTasks';
import { CopilotPostmortemCard, type AiTuningDraftPayload } from './CopilotPostmortemCard';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import { evaluateAttributionOverfitVerdict } from './quantVerdictEngine';
import {
  QUANT_MULTIPOD_SWEEP_AXIS_OPTIONS,
  QUANT_SWEEP_AXIS_OPTIONS,
  QUANT_SWEEP_METRIC_OPTIONS,
} from './quantPresets';
import { useRequestGuard } from './useLatestAsync';

interface AttributionAndOverfitTabProps {
  refreshTick: number;
  initialRunId?: string;
  onDeployStrategyToPaper?: (strategyId: string) => void;
  onApplyAiPatchToBuilder?: (draft: AiTuningDraftPayload) => void;
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function QuantSvgChart({
  option,
  height,
  testId,
}: {
  option: echarts.EChartsOption | null;
  height: number;
  testId: string;
}) {
  return <QuantProSvgChart option={option} height={height} testId={testId} enableZoom={false} />;
}

function isRunMultiPod(r?: QuantBacktestRunItem | null): boolean {
  if (!r) return false;
  if (r.capabilities) return r.capabilities.execution_mode === 'multi_pod';
  return (
    r.universe_id === 'MULTI_POD' ||
    r.kpis?.pod_track_type === 'multi_pod' ||
    r.strategy_id.startsWith('mp_')
  );
}

function isRunNonStockPortfolio(r?: QuantBacktestRunItem | null): boolean {
  if (!r || isRunMultiPod(r)) return false;
  if (r.capabilities) return !r.capabilities.can_param_sweep;
  return (
    r.engine_type === 'multi_asset_etf' ||
    r.engine_type === 'futures_hedge' ||
    r.strategy_id === 'sys_multi_asset_etf' ||
    r.universe_id === 'MULTI_ASSET_ETF' ||
    r.universe_id === 'ETF_POOL' ||
    r.universe_id.startsWith('ETF_')
  );
}

function shouldSkipStockAttribution(r?: QuantBacktestRunItem | null): boolean {
  if (!r) return false;
  if (r.capabilities) return !r.capabilities.can_stock_attribution;
  return isRunMultiPod(r) || isRunNonStockPortfolio(r);
}

export function AttributionAndOverfitTab({
  refreshTick,
  initialRunId,
  onDeployStrategyToPaper,
  onApplyAiPatchToBuilder,
}: AttributionAndOverfitTabProps) {
  const bgTasks = useBackgroundTasks();
  const [runs, setRuns] = useState<QuantBacktestRunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState(initialRunId || '');
  const [loading, setLoading] = useState(false);
  const [barra, setBarra] = useState<QuantBarraAttributionResponse | null>(null);
  const [brinson, setBrinson] = useState<QuantBrinsonResponse | null>(null);
  const [cpcv, setCpcv] = useState<QuantCpcvResponse | null>(null);
  const [stress, setStress] = useState<QuantStressTestResponse | null>(null);
  const [sweep, setSweep] = useState<QuantParamSweepResponse | null>(null);
  const [sweeping, setSweeping] = useState(false);
  const [sweepParamX, setSweepParamX] = useState<string>('top_n');
  const [sweepParamY, setSweepParamY] = useState<string>('hold_rank_limit');
  const [sweepMetric, setSweepMetric] = useState<string>('sharpe_annual');
  const runsGuard = useRequestGuard();
  const analyzeGuard = useRequestGuard();
  const sweepGuard = useRequestGuard();

  useEffect(() => {
    if (initialRunId) {
      setSelectedRunId(initialRunId);
    }
  }, [initialRunId]);

  const loadRuns = useCallback(async () => {
    const token = runsGuard.nextToken();
    try {
      const res = await fetchQuantBacktests({ limit: 40 });
      if (!runsGuard.isCurrent(token)) return;
      setRuns(res.items);
      if (res.items.length > 0) {
        setSelectedRunId((prev) => prev || res.items[0].run_id);
      }
    } catch (err) {
      if (!runsGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载回测运行失败');
    }
  }, [runsGuard]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns, refreshTick]);

  const activeRun = runs.find((r) => r.run_id === selectedRunId);
  const isMultiPodRun = isRunMultiPod(activeRun);
  const isUnsupportedSweepRun = isRunNonStockPortfolio(activeRun);
  const activeAxisOptions =
    (activeRun?.capabilities?.sweep_axis_profile === 'multi_pod' || isMultiPodRun)
      ? QUANT_MULTIPOD_SWEEP_AXIS_OPTIONS
      : QUANT_SWEEP_AXIS_OPTIONS;

  // Keep sweep axes synced with active run type & invalidate any in-flight sweep from previous run
  useEffect(() => {
    sweepGuard.invalidate();
    setSweep(null);
    setSweeping(false);
    const validNames = new Set(activeAxisOptions.map((o) => o.paramName));
    if (!validNames.has(sweepParamX) || !validNames.has(sweepParamY) || sweepParamX === sweepParamY) {
      setSweepParamX(activeAxisOptions[0].paramName);
      setSweepParamY(activeAxisOptions[1].paramName);
    }
  }, [selectedRunId, isMultiPodRun, activeAxisOptions, sweepGuard]);

  const verdict = useMemo(
    () =>
      barra || cpcv || brinson || sweep
        ? evaluateAttributionOverfitVerdict({
            cpcv,
            barra,
            brinson,
            sweep,
            tradingDays: activeRun?.trading_days ?? null,
            sampleAdequacy: cpcv?.sample_adequacy ?? stress?.sample_adequacy ?? activeRun?.sample_adequacy ?? null,
            isPortfolioStrategy: isMultiPodRun || isUnsupportedSweepRun,
            sweepSupported: !isUnsupportedSweepRun,
          })
        : null,
    [barra, cpcv, brinson, sweep, activeRun, stress, isMultiPodRun, isUnsupportedSweepRun],
  );

  const handleAnalyzeRun = useCallback(
    async (rid: string, allRuns: QuantBacktestRunItem[], trackInTray = false) => {
      if (!rid) return;
      const token = analyzeGuard.nextToken();
      setLoading(true);
      const taskId = trackInTray
        ? bgTasks.registerTask({
            id: `quant_cpcv:${rid}:${Date.now()}`,
            kind: 'quant_job',
            title: `归因与 CPCV 体检 (${rid.slice(-6)})`,
            stageText: '正在计算 Barra / Brinson / CPCV 样本外路径…',
            targetView: 'quant',
          })
        : null;
      try {
        const target = allRuns.find((r) => r.run_id === rid);
        const skipStockAttr = shouldSkipStockAttribution(target);
        const siblingIds = target
          ? allRuns
              .filter((r) => r.strategy_id === target.strategy_id)
              .slice(0, 6)
              .map((r) => r.run_id)
          : [rid];
        setBarra(null);
        setBrinson(null);
        setCpcv(null);
        setStress(null);
        const [bRes, brRes, cRes, sRes] = await Promise.allSettled([
          skipStockAttr ? Promise.resolve(null) : fetchQuantBacktestBarra(rid),
          skipStockAttr ? Promise.resolve(null) : fetchQuantBacktestBrinson(rid),
          runQuantCpcv({ run_ids: siblingIds.length > 0 ? siblingIds : [rid], n_groups: 6, k_test_groups: 2 }),
          fetchQuantBacktestStressTest(rid),
        ]);
        // Drop stale responses if user already switched to another run while this request was in flight
        if (!analyzeGuard.isCurrent(token)) {
          if (taskId) bgTasks.completeTask(taskId, { stageText: '已切换至新策略，旧请求结果已忽略' });
          return;
        }
        if (bRes.status === 'fulfilled' && bRes.value) setBarra(bRes.value);
        if (brRes.status === 'fulfilled' && brRes.value) setBrinson(brRes.value);
        if (cRes.status === 'fulfilled') setCpcv(cRes.value);
        if (sRes.status === 'fulfilled') setStress(sRes.value);
        if (taskId) bgTasks.completeTask(taskId, { stageText: '归因与 CPCV 体检完成' });
      } catch (err) {
        if (taskId) bgTasks.failTask(taskId, err instanceof Error ? err.message : '归因计算失败');
      } finally {
        if (analyzeGuard.isCurrent(token)) {
          setLoading(false);
        }
      }
    },
    [bgTasks, analyzeGuard],
  );

  useEffect(() => {
    if (selectedRunId && runs.length > 0) {
      void handleAnalyzeRun(selectedRunId, runs, false);
    }
  }, [selectedRunId, runs, handleAnalyzeRun]);

  const handleRunSweep = async () => {
    if (!activeRun) {
      toast.error('请先选择一条已完成的回测运行');
      return;
    }
    if (sweepParamX === sweepParamY) {
      toast.error('X 轴与 Y 轴参数不能相同');
      return;
    }
    if (isUnsupportedSweepRun) {
      toast.error(
        activeRun.capabilities?.unsupported_reasons?.param_sweep ||
          '当前多资产/对冲策略暂不支持选股 2D 参数热力图扫描',
      );
      return;
    }
    const xOpt = activeAxisOptions.find((a) => a.paramName === sweepParamX) ?? activeAxisOptions[0];
    const yOpt = activeAxisOptions.find((a) => a.paramName === sweepParamY) ?? activeAxisOptions[1];
    const sweepToken = sweepGuard.nextToken();
    setSweeping(true);
    const taskId = bgTasks.registerTask({
      id: `quant_sweep:${activeRun.strategy_id}:${Date.now()}`,
      kind: 'quant_job',
      title: `2D 参数扫描：${xOpt.paramName} × ${yOpt.paramName}`,
      stageText: `正在扫描 ${xOpt.defaultValues.length}×${yOpt.defaultValues.length} 参数网格…`,
      targetView: 'quant',
    });
    try {
      const res = await runQuantParamSweep({
        strategy_id: activeRun.strategy_id,
        param_x_name: xOpt.paramName,
        param_x_values: xOpt.defaultValues,
        param_y_name: yOpt.paramName,
        param_y_values: yOpt.defaultValues,
        metric: sweepMetric,
        benchmark_code: activeRun.benchmark_code,
        start_date: activeRun.start_date,
        end_date: activeRun.end_date,
      });
      if (!sweepGuard.isCurrent(sweepToken)) {
        bgTasks.completeTask(taskId, { stageText: '已切换策略，忽略过期扫描结果' });
        return;
      }
      setSweep(res);
      bgTasks.completeTask(taskId, {
        stageText: `扫描完成 · 参数高原得分 ${res.plateau.plateau_score.toFixed(2)}`,
      });
      toast.success(`二维参数扫描完成（已记入不可删账本 +${res.trials_recorded} 次试参）`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '参数扫描失败';
      bgTasks.failTask(taskId, msg);
      if (sweepGuard.isCurrent(sweepToken)) {
        toast.error(msg);
      }
    } finally {
      if (sweepGuard.isCurrent(sweepToken)) {
        setSweeping(false);
      }
    }
  };

  const isLight = typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light';
  const textColor = isLight ? '#334155' : '#cbd5e1';
  const gridLineColor = isLight ? 'rgba(15,23,42,0.08)' : 'rgba(148,163,184,0.14)';

  // Chart 1: Lite-Barra 8-Style + Industry + Market Beta + Specific Alpha (SVG)
  const barraOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!barra) return null;
    const entries: Array<[string, number]> = [
      ['市场 Beta', barra.market_beta_effect * 100],
      ['申万行业合计', barra.industry_effect * 100],
      ...Object.entries(barra.style_effects ?? {}).map(([k, v]): [string, number] => [k.replace('style_', '风格:'), v * 100]),
      ['特质选股 Alpha', barra.specific_alpha_effect * 100],
    ];
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 108, right: 24, top: 18, bottom: 28 },
      xAxis: {
        type: 'value',
        axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      yAxis: {
        type: 'category',
        data: entries.map(([k]) => k),
        axisLabel: { color: textColor, fontSize: 10.5 },
      },
      series: [
        {
          name: '收益贡献(%)',
          type: 'bar',
          data: entries.map(([, v]) => ({
            value: Number(v.toFixed(3)),
            itemStyle: { color: v >= 0 ? '#10b981' : '#ef4444' },
          })),
        },
      ],
    };
  }, [barra, textColor, gridLineColor]);

  // Chart 1B: Brinson-Fachler SW-L1 Industry Attribution (SVG)
  const brinsonOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!brinson || brinson.sectors.length === 0) return null;
    const rows = brinson.sectors.slice(0, 12);
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      legend: { top: 4, textStyle: { color: textColor, fontSize: 10.5 } },
      grid: { left: 82, right: 18, top: 34, bottom: 26 },
      xAxis: {
        type: 'value',
        axisLabel: { color: textColor, fontSize: 10, formatter: '{value}%' },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      yAxis: {
        type: 'category',
        data: rows.map((r) => r.sector_name),
        axisLabel: { color: textColor, fontSize: 10.5 },
      },
      series: [
        {
          name: '配置效应',
          type: 'bar',
          stack: 'b',
          itemStyle: { color: '#3b82f6' },
          data: rows.map((r) => Number((r.allocation_effect * 100).toFixed(3))),
        },
        {
          name: '选股效应',
          type: 'bar',
          stack: 'b',
          itemStyle: { color: '#10b981' },
          data: rows.map((r) => Number((r.selection_effect * 100).toFixed(3))),
        },
        {
          name: '交互效应',
          type: 'bar',
          stack: 'b',
          itemStyle: { color: '#f59e0b' },
          data: rows.map((r) => Number((r.interaction_effect * 100).toFixed(3))),
        },
      ],
    };
  }, [brinson, textColor, gridLineColor]);

  // Chart 2: CPCV C(N,k) OOS Equity Path Fan (SVG)
  const cpcvOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!cpcv || cpcv.paths.length === 0) return null;
    const maxLen = Math.max(...cpcv.paths.map((p) => p.oos_nav_curve.length));
    const xData = Array.from({ length: maxLen }, (_, i) => `D${i + 1}`);
    return {
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      grid: { left: 48, right: 18, top: 20, bottom: 28 },
      xAxis: { type: 'category', data: xData, axisLabel: { color: textColor, fontSize: 10 } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: textColor, fontSize: 10 },
        splitLine: { lineStyle: { color: gridLineColor } },
      },
      series: cpcv.paths.slice(0, 15).map((p) => ({
        name: `Path #${p.path_id} (SR ${p.oos_sharpe})`,
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 1.5, opacity: 0.72 },
        data: p.oos_nav_curve,
      })),
    };
  }, [cpcv, textColor, gridLineColor]);

  // Chart 3: 2D Parameter Sensitivity Heatmap (SVG)
  const sweepOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!sweep) return null;
    const pts: Array<[number, number, number]> = [];
    let minV = Infinity;
    let maxV = -Infinity;
    sweep.matrix.forEach((row, yi) => {
      row.forEach((val, xi) => {
        pts.push([xi, yi, Number(val.toFixed(3))]);
        if (val < minV) minV = val;
        if (val > maxV) maxV = val;
      });
    });
    return {
      backgroundColor: 'transparent',
      tooltip: { position: 'top' },
      grid: { left: 72, right: 24, top: 20, bottom: 72 },
      xAxis: {
        type: 'category',
        name: sweep.param_x_name,
        data: sweep.param_x_values.map(String),
        axisLabel: { color: textColor, fontSize: 10.5 },
      },
      yAxis: {
        type: 'category',
        name: sweep.param_y_name,
        data: sweep.param_y_values.map(String),
        axisLabel: { color: textColor, fontSize: 10.5 },
      },
      visualMap: {
        min: Number.isFinite(minV) ? minV : -1,
        max: Number.isFinite(maxV) && maxV > minV ? maxV : 1,
        orient: 'horizontal',
        left: 'center',
        bottom: 6,
        textStyle: { color: textColor, fontSize: 10 },
      },
      series: [
        {
          name: sweep.metric,
          type: 'heatmap',
          data: pts,
          label: { show: true, fontSize: 11, color: '#0f172a' },
        },
      ],
    };
  }, [sweep, textColor]);

  return (
    <div className="sp-bento-12" data-testid="quant-attribution-tab">
      {/* Top 12-col: Strategy / Run Selector Bar */}
      <div className="quant-section-card sp-col-12" data-testid="quant-attr-selector-bar">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <ShieldAlert size={15} />
            <span>Lite-Barra × Brinson 归因 · CPCV/PBO × 抗压与参数稳健性</span>
          </div>
          <div className="quant-toolbar">
            <select
              className="quant-select"
              value={selectedRunId}
              onChange={(e) => setSelectedRunId(e.target.value)}
              data-testid="quant-q3-run-select"
            >
              {runs.length === 0 && <option value="">请先在 Tab 4 运行至少一次回测</option>}
              {runs.map((r) => {
                const kindLabel =
                  r.universe_id === 'MULTI_POD' || r.kpis?.pod_track_type === 'multi_pod' || r.strategy_id.startsWith('mp_')
                    ? 'Multi-Pod 组合'
                    : r.engine_type === 'multi_asset_etf'
                      ? 'ETF 轮动'
                      : r.engine_type === 'futures_hedge'
                        ? '期货对冲'
                        : r.engine_type === 'event_astock'
                          ? '高保真'
                          : '向量化';
                return (
                  <option key={r.run_id} value={r.run_id}>
                    {r.strategy_id} · {kindLabel} ({r.run_id.slice(-6)})
                  </option>
                );
              })}
            </select>
            <button
              type="button"
              className="quant-btn"
              onClick={() => void handleAnalyzeRun(selectedRunId, runs, true)}
              disabled={loading || !selectedRunId}
            >
              <RefreshCw size={13} />
              <span>{loading ? '计算中…' : '重算归因/CPCV'}</span>
            </button>
          </div>
        </div>

        {/* 2D Parameter Sweep Self-Selectable Axes & Target Metric Bar */}
        <div
          className="flex flex-wrap items-center gap-2 pt-2.5 mt-2 border-t text-xs"
          style={{ borderColor: 'var(--border-subtle)' }}
          data-testid="quant-q3-sweep-controls"
        >
          <span className="font-semibold" style={{ color: 'var(--fg-muted)' }}>
            2D 参数热力图轴配置{isMultiPodRun ? '（Multi-Pod 组合专属参数）' : ''}：
          </span>
          <label className="inline-flex items-center gap-1">
            <span style={{ color: 'var(--fg-muted)' }}>X 轴</span>
            <select
              className="quant-select"
              value={sweepParamX}
              disabled={isUnsupportedSweepRun}
              onChange={(e) => {
                const nextX = e.target.value;
                setSweepParamX(nextX);
                if (nextX === sweepParamY) {
                  const alt = activeAxisOptions.find((a) => a.paramName !== nextX);
                  if (alt) setSweepParamY(alt.paramName);
                }
              }}
              data-testid="quant-q3-sweep-x-select"
            >
              {activeAxisOptions.map((opt) => (
                <option key={opt.paramName} value={opt.paramName}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-flex items-center gap-1">
            <span style={{ color: 'var(--fg-muted)' }}>Y 轴</span>
            <select
              className="quant-select"
              value={sweepParamY}
              disabled={isUnsupportedSweepRun}
              onChange={(e) => {
                const nextY = e.target.value;
                setSweepParamY(nextY);
                if (nextY === sweepParamX) {
                  const alt = activeAxisOptions.find((a) => a.paramName !== nextY);
                  if (alt) setSweepParamX(alt.paramName);
                }
              }}
              data-testid="quant-q3-sweep-y-select"
            >
              {activeAxisOptions.map((opt) => (
                <option key={opt.paramName} value={opt.paramName} disabled={opt.paramName === sweepParamX}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-flex items-center gap-1">
            <span style={{ color: 'var(--fg-muted)' }}>指标</span>
            <select
              className="quant-select"
              value={sweepMetric}
              disabled={isUnsupportedSweepRun}
              onChange={(e) => setSweepMetric(e.target.value)}
              data-testid="quant-q3-sweep-metric-select"
            >
              {QUANT_SWEEP_METRIC_OPTIONS.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="quant-btn quant-btn-primary"
            onClick={handleRunSweep}
            disabled={sweeping || !activeRun || isUnsupportedSweepRun}
            title={
              isUnsupportedSweepRun
                ? '多资产 ETF / 期货对冲暂不支持选股 2D 参数扫描'
                : isMultiPodRun
                  ? '扫描 Multi-Pod 组合的回撤减仓/协方差/配权 2D 参数高原'
                  : '运行声明式选股策略 2D 参数热力图'
            }
            data-testid="quant-q3-sweep-btn"
          >
            <Grid3X3 size={13} />
            <span>{sweeping ? '扫描中…' : isMultiPodRun ? '运行组合 2D 参数热力图' : '运行 2D 参数热力图'}</span>
          </button>
        </div>
      </div>

      {/* Deterministic 0-LLM Overfit & Attribution Verdict Banner */}
      {verdict && (
        <div className="sp-col-12">
          <QuantVerdictBanner
            report={verdict}
            testId="quant-attr-verdict-banner"
            actions={
              onDeployStrategyToPaper && activeRun ? (
                <button
                  type="button"
                  className="quant-btn quant-btn-primary"
                  onClick={() => onDeployStrategyToPaper(activeRun.strategy_id)}
                  title={
                    verdict.sampleCappedByAdr19
                      ? 'ADR-19 提示：当前有效样本 < 250 日，建议仅作原型观察模拟盘'
                      : '携带当前策略一键进入盘后模拟盘部署'
                  }
                  data-testid="quant-attr-deploy-paper-btn"
                >
                  <span>
                    {verdict.sampleCappedByAdr19 ? '部署观察模拟盘（短样本）' : '部署该策略至盘后模拟盘'}
                  </span>
                  <ArrowRight size={13} />
                </button>
              ) : undefined
            }
          />
        </div>
      )}

      {/* KPI Strip (12-col) */}
      {(barra || cpcv || brinson) && (
        <div className="quant-kpi-grid sp-col-12" data-testid="quant-q3-kpi-strip">
          <div className="quant-kpi-card">
            <span className="quant-kpi-label">PBO 回测过拟合概率</span>
            <strong>{cpcv ? fmtPct(cpcv.pbo_probability, 1) : '—'}</strong>
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
              CPCV {cpcv ? `${cpcv.path_count} 条路径 (0 重叠)` : ''}
            </span>
            <MetricBenchmarkBadge metric={verdict?.metrics.pbo_probability} />
          </div>
          <div className="quant-kpi-card">
            <span className="quant-kpi-label">CPCV 样本外夏普 / 正夏普概率</span>
            <strong>
              {cpcv
                ? `${cpcv.median_oos_sharpe.toFixed(2)} / ${fmtPct(cpcv.block_bootstrap.prob_positive_sharpe, 1)}`
                : '—'}
            </strong>
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
              90% CI {cpcv ? `[${cpcv.block_bootstrap.sharpe_ci.p05.toFixed(2)}, ${cpcv.block_bootstrap.sharpe_ci.p95.toFixed(2)}]` : '—'}
            </span>
            <div className="flex flex-wrap gap-1">
              <MetricBenchmarkBadge metric={verdict?.metrics.median_oos_sharpe} />
              <MetricBenchmarkBadge metric={verdict?.metrics.prob_positive_sharpe} compact />
            </div>
          </div>
          <div className="quant-kpi-card">
            <span className="quant-kpi-label">Lite-Barra 总超额 / 特质 Alpha</span>
            <strong>
              {barra ? `${fmtPct(barra.total_excess_return)} / ${fmtPct(barra.specific_alpha_effect)}` : '—'}
            </strong>
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
              恒等误差 {barra ? barra.identity_error.toExponential(1) : '—'}
            </span>
            <div className="flex flex-wrap gap-1">
              <MetricBenchmarkBadge metric={verdict?.metrics.specific_alpha_ratio} />
              <MetricBenchmarkBadge metric={verdict?.metrics.max_style_dependence} compact />
            </div>
          </div>
          <div className="quant-kpi-card">
            <span className="quant-kpi-label">Brinson 配置 / 选股效应</span>
            <strong>
              {brinson ? `${fmtPct(brinson.allocation_effect)} / ${fmtPct(brinson.selection_effect)}` : '—'}
            </strong>
            <MetricBenchmarkBadge metric={verdict?.metrics.brinson_selection} />
            <span className="quant-badge quant-badge-warn" style={{ marginTop: 4 }}>
              {cpcv?.sample_adequacy.badge || stress?.sample_adequacy.badge || '短样本原型验证'}
            </span>
          </div>
        </div>
      )}

      {/* Row 1 (6:6 Bento): Lite-Barra × Brinson */}
      <div className="quant-section-card sp-col-6" data-testid="quant-q3-barra-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <BarChart3 size={15} />
            <span>Lite-Barra 8 风格 + 行业 + 特质 Alpha 归因</span>
          </div>
        </div>
        {barraOption ? (
          <QuantSvgChart option={barraOption} height={320} testId="quant-q3-barra-chart" />
        ) : (
          <div className="quant-empty">选择回测运行后展示 Lite-Barra 归因分解</div>
        )}
      </div>

      <div className="quant-section-card sp-col-6" data-testid="quant-q3-brinson-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <BarChart3 size={15} />
            <span>Brinson-Fachler 申万一级行业归因</span>
          </div>
          {brinson && (
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
              恒等误差 {brinson.identity_error.toExponential(1)}
            </span>
          )}
        </div>
        {brinsonOption ? (
          <QuantSvgChart option={brinsonOption} height={320} testId="quant-q3-brinson-chart" />
        ) : (
          <div className="quant-empty">选择回测运行后展示 Brinson-Fachler 行业配置/选股分解</div>
        )}
      </div>

      {/* Row 2 (6:6 Bento): CPCV/PBO × Stress & Walk-Forward / Parameter Plateau */}
      <div className="quant-section-card sp-col-6" data-testid="quant-q3-cpcv-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <Activity size={15} />
            <span>CPCV / PBO 样本外净值路径分布（Purge + Embargo）</span>
          </div>
        </div>
        {cpcvOption ? (
          <QuantSvgChart option={cpcvOption} height={320} testId="quant-q3-cpcv-chart" />
        ) : (
          <div className="quant-empty">选择回测运行后展示 CPCV 样本外路径</div>
        )}
      </div>

      <div className="quant-section-card sp-col-6" data-testid="quant-q3-stress-card">
        <div className="quant-card-header">
          <div className="quant-card-title">
            <AlertTriangle size={15} />
            <span>Walk-Forward 样本外危机切片 &amp; 5 状态抗压</span>
          </div>
          <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>
            ADR-19 未覆盖标 <code>data_not_covered</code>
          </span>
        </div>

        {stress ? (
          <>
            <div className="flex flex-wrap gap-1.5">
              {stress.historical_crises.map((c) => (
                <span
                  key={c.window_id}
                  className={`quant-badge ${c.status === 'covered' ? 'quant-badge-ok' : 'quant-badge-warn'}`}
                >
                  {c.name} ({c.start_date.slice(0, 4)}): {c.status === 'covered' ? fmtPct(c.metrics?.cumulative_return) : 'data_not_covered'}
                </span>
              ))}
            </div>

            <div className="quant-table-wrap" style={{ maxHeight: 240, overflowY: 'auto' }}>
              <table className="quant-table">
                <thead>
                  <tr>
                    <th>市场状态</th>
                    <th>日数</th>
                    <th>收益</th>
                    <th>超额</th>
                    <th>回撤</th>
                    <th>胜率</th>
                  </tr>
                </thead>
                <tbody>
                  {stress.regime_stress_slices.map((s) => (
                    <tr key={s.regime_label}>
                      <td><strong>{s.regime_label}</strong></td>
                      <td>{s.days}</td>
                      <td className="font-mono">{fmtPct(s.cumulative_return)}</td>
                      <td className="font-mono">{fmtPct(s.excess_return)}</td>
                      <td className="font-mono">{fmtPct(s.max_drawdown)}</td>
                      <td className="font-mono">{fmtPct(s.daily_win_rate, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div className="quant-empty">选择回测运行后展示样本外危机窗口与市场温度计 5 状态抗压切片</div>
        )}
      </div>

      {/* Optional 2D Parameter Sensitivity Heatmap (12-col when run) */}
      {sweep && sweepOption && (
        <div className="quant-section-card sp-col-12" data-testid="quant-q3-heatmap-card">
          <div className="quant-card-header">
            <div className="quant-card-title">
              <Grid3X3 size={15} />
              <span>二维参数敏感性热力图（{sweep.param_x_name} × {sweep.param_y_name} → {sweep.metric}）</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="quant-badge quant-badge-ok">
                参数高原稳健度：{sweep.plateau.plateau_score.toFixed(2)} · 已记账 +{sweep.trials_recorded} 次
              </span>
              <MetricBenchmarkBadge metric={verdict?.metrics.plateau_score} />
            </div>
          </div>
          <QuantSvgChart option={sweepOption} height={290} testId="quant-q3-heatmap-chart" />
        </div>
      )}

      {selectedRunId && (
        <div className="sp-col-12">
          <CopilotPostmortemCard
            runId={selectedRunId}
            extraContext={{
              barra_exposures: barra?.avg_active_style_exposures,
              cpcv_summary: cpcv
                ? { pbo_probability: cpcv.pbo_probability, median_oos_sharpe: cpcv.median_oos_sharpe }
                : undefined,
            }}
            onApplyPatchToBuilder={onApplyAiPatchToBuilder}
            testIdPrefix="quant-attr-postmortem"
          />
        </div>
      )}
    </div>
  );
}
