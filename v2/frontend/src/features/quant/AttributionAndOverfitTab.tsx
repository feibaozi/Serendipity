import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as echarts from 'echarts';
import {
  Activity,
  AlertTriangle,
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
import { CopilotPostmortemCard } from './CopilotPostmortemCard';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import { evaluateAttributionOverfitVerdict } from './quantVerdictEngine';

interface AttributionAndOverfitTabProps {
  refreshTick: number;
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

export function AttributionAndOverfitTab({ refreshTick }: AttributionAndOverfitTabProps) {
  const [runs, setRuns] = useState<QuantBacktestRunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState('');
  const [loading, setLoading] = useState(false);
  const [barra, setBarra] = useState<QuantBarraAttributionResponse | null>(null);
  const [brinson, setBrinson] = useState<QuantBrinsonResponse | null>(null);
  const [cpcv, setCpcv] = useState<QuantCpcvResponse | null>(null);
  const [stress, setStress] = useState<QuantStressTestResponse | null>(null);
  const [sweep, setSweep] = useState<QuantParamSweepResponse | null>(null);
  const [sweeping, setSweeping] = useState(false);

  const loadRuns = useCallback(async () => {
    try {
      const res = await fetchQuantBacktests({ limit: 40 });
      setRuns(res.items);
      if (res.items.length > 0 && !selectedRunId) {
        setSelectedRunId(res.items[0].run_id);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载回测运行失败');
    }
  }, [selectedRunId]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns, refreshTick]);

  const activeRun = runs.find((r) => r.run_id === selectedRunId);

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
          })
        : null,
    [barra, cpcv, brinson, sweep, activeRun, stress],
  );

  const handleAnalyzeRun = useCallback(async (rid: string, allRuns: QuantBacktestRunItem[]) => {
    if (!rid) return;
    setLoading(true);
    try {
      const target = allRuns.find((r) => r.run_id === rid);
      const siblingIds = target
        ? allRuns
            .filter((r) => r.strategy_id === target.strategy_id)
            .slice(0, 6)
            .map((r) => r.run_id)
        : [rid];
      const [bRes, brRes, cRes, sRes] = await Promise.allSettled([
        fetchQuantBacktestBarra(rid),
        fetchQuantBacktestBrinson(rid),
        runQuantCpcv({ run_ids: siblingIds.length > 0 ? siblingIds : [rid], n_groups: 6, k_test_groups: 2 }),
        fetchQuantBacktestStressTest(rid),
      ]);
      if (bRes.status === 'fulfilled') setBarra(bRes.value);
      if (brRes.status === 'fulfilled') setBrinson(brRes.value);
      if (cRes.status === 'fulfilled') setCpcv(cRes.value);
      if (sRes.status === 'fulfilled') setStress(sRes.value);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedRunId) {
      void handleAnalyzeRun(selectedRunId, runs);
    }
  }, [selectedRunId, runs, handleAnalyzeRun]);

  const handleRunSweep = async () => {
    if (!activeRun) {
      toast.error('请先选择一条已完成的回测运行');
      return;
    }
    setSweeping(true);
    try {
      const res = await runQuantParamSweep({
        strategy_id: activeRun.strategy_id,
        param_x_name: 'top_n',
        param_x_values: [15, 25, 35],
        param_y_name: 'hold_rank_limit',
        param_y_values: [25, 40, 55],
        metric: 'sharpe_annual',
      });
      setSweep(res);
      toast.success(`二维参数扫描完成（已记入不可删账本 +${res.trials_recorded} 次试参）`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '参数扫描失败');
    } finally {
      setSweeping(false);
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
      ...Object.entries(barra.style_effects).map(([k, v]): [string, number] => [k.replace('style_', '风格:'), v * 100]),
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
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.strategy_id} · {r.engine_type === 'event_astock' ? '高保真' : '向量化'} ({r.run_id.slice(-6)})
                </option>
              ))}
            </select>
            <button
              type="button"
              className="quant-btn"
              onClick={() => void handleAnalyzeRun(selectedRunId, runs)}
              disabled={loading || !selectedRunId}
            >
              <RefreshCw size={13} />
              <span>{loading ? '计算中…' : '重算归因/CPCV'}</span>
            </button>
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={handleRunSweep}
              disabled={sweeping || !activeRun}
              data-testid="quant-q3-sweep-btn"
            >
              <Grid3X3 size={13} />
              <span>{sweeping ? '扫描中…' : '运行 3×3 参数热力图'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Deterministic 0-LLM Overfit & Attribution Verdict Banner */}
      {verdict && (
        <div className="sp-col-12">
          <QuantVerdictBanner report={verdict} testId="quant-attr-verdict-banner" />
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
            testIdPrefix="quant-attr-postmortem"
          />
        </div>
      )}
    </div>
  );
}
