import React, { lazy, Suspense, useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import {
  ArrowRight,
  Check,
  ChevronDown,
  ChevronUp,
  Layers,
  Plus,
  Sparkles,
} from 'lucide-react';
import type {
  QuantDiagnosticGroupRow,
  QuantFactorListItem,
  QuantFactorOrthogonalityResponse,
  QuantSingleFactorDiagnosticResponse,
} from '../../api/quant';
import { getFactorRoleMeta } from './factorDisplay';
import { useECharts } from '../../components/charts/useECharts';
import type { EChartsCoreOption } from '../../components/charts/chartRuntimeTypes';
import { ProChartFrame } from '../../components/charts/pro';
import { FluidTabs } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';
import { MetricBenchmarkBadge } from './QuantMetricHint';
import QuantVerdictBanner from './QuantVerdictBanner';
import { evaluateDiagnosticVerdict } from './quantVerdictEngine';

const FactorOrthogonalityGlassBoxCard = lazy(() => import('./FactorOrthogonalityGlassBoxCard'));

echarts.use([
  BarChart,
  LineChart,
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  SVGRenderer,
]);

export interface SingleFactorDiagnosticPanelProps {
  diagnostic: QuantSingleFactorDiagnosticResponse;
  factorItem?: QuantFactorListItem | null;
  factorCart: string[];
  onAddToFactorCart?: (factorId: string) => void;
  onBuildStrategyFromCart?: (ensureFactorId?: string) => void;
  onOpenTerminal1m?: (symbol: string, tradeDate: string) => void;
}

const UNIVERSE_LABEL_MAP: Record<string, string> = {
  all_a_neutral: '全 A 双中性',
  all_a_raw: '全 A 原始',
  hs300_neutral: '沪深 300',
  zz500_neutral: '中证 500',
  zz1000_neutral: '中证 1000',
  all_a_rank: '全 A Rank 截尾',
};

function fmt(v: number | null | undefined, digits = 4): string {
  return v != null && Number.isFinite(v) ? v.toFixed(digits) : '—';
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  return v != null && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—';
}

function fmtSignedPct(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return '—';
  const p = v * 100;
  return `${p >= 0 ? '+' : ''}${p.toFixed(digits)}%`;
}

function groupStatusBadge(row: QuantDiagnosticGroupRow): {
  label: string;
  color: string;
  bg: string;
  tip: string;
} {
  const absIc = row.rank_ic_mean != null && Number.isFinite(row.rank_ic_mean) ? Math.abs(row.rank_ic_mean) : null;
  const absIcir = row.rank_icir != null && Number.isFinite(row.rank_icir) ? Math.abs(row.rank_icir) : null;
  const absT = row.rank_ic_nw_t != null && Number.isFinite(row.rank_ic_nw_t) ? Math.abs(row.rank_ic_nw_t) : null;
  if (absIc == null || absIcir == null || row.valid_days < 5) {
    return {
      label: '⚪ 缺失',
      color: 'var(--fg-muted)',
      bg: 'rgba(148, 163, 184, 0.14)',
      tip: '该股票池无足够有效交易日或成分权重缺失（ADR-02 绝不填 0）',
    };
  }
  if (absIc >= 0.03 && absIcir >= 0.5 && (absT == null || absT >= 2.5)) {
    return {
      label: '🟢 达标',
      color: '#10b981',
      bg: 'rgba(16, 185, 129, 0.14)',
      tip: `|RankIC|=${absIc.toFixed(4)} ≥ 0.03 且 |ICIR|=${absIcir.toFixed(2)} ≥ 0.50`,
    };
  }
  if (absIc < 0.015 || absIcir < 0.25 || (absT != null && absT < 1.96)) {
    return {
      label: '🔴 偏弱',
      color: '#ef4444',
      bg: 'rgba(239, 68, 68, 0.14)',
      tip: `该组信号强度或显著性不足（|RankIC|=${absIc.toFixed(4)}, |ICIR|=${absIcir.toFixed(2)}）`,
    };
  }
  return {
    label: '🟡 观察',
    color: '#d97706',
    bg: 'rgba(245, 158, 11, 0.15)',
    tip: `处于临界观察区间（|RankIC|=${absIc.toFixed(4)}, |ICIR|=${absIcir.toFixed(2)}）`,
  };
}

function DiagSvgChart({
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
  const ref = useECharts(echarts, option, 'svg');
  return (
    <div className={className ? `quant-card ${className}` : 'quant-card'} data-testid={testId}>
      <ProChartFrame
        title={title}
        headerExtra={headerRight}
        exportFilename={testId || 'quant_diagnostic_chart'}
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

export default function SingleFactorDiagnosticPanel({
  diagnostic,
  factorItem,
  factorCart,
  onAddToFactorCart,
  onBuildStrategyFromCart,
  onOpenTerminal1m,
}: SingleFactorDiagnosticPanelProps) {
  const roleMeta = factorItem?.usage_role ? getFactorRoleMeta(factorItem.usage_role) : null;
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [weightMode, setWeightMode] = useState<'equal_weight' | 'cap_weight'>('equal_weight');
  const [showDetailCharts, setShowDetailCharts] = useState(true);
  const [liveOrtho, setLiveOrtho] = useState<QuantFactorOrthogonalityResponse | null>(
    diagnostic.orthogonality,
  );

  const effectiveDiag = useMemo<QuantSingleFactorDiagnosticResponse>(
    () => ({ ...diagnostic, orthogonality: liveOrtho ?? diagnostic.orthogonality }),
    [diagnostic, liveOrtho],
  );

  const verdict = useMemo(() => evaluateDiagnosticVerdict(effectiveDiag), [effectiveDiag]);

  const palette = useMemo(
    () =>
      isDark
        ? {
            axis: '#94a3b8',
            grid: 'rgba(148, 163, 184, 0.14)',
            tooltipBg: 'rgba(15, 23, 42, 0.94)',
            tooltipBorder: 'rgba(148, 163, 184, 0.25)',
            tooltipText: '#f1f5f9',
            up: '#fb7185',
            down: '#34d399',
            accent: '#38bdf8',
            peak: '#f59e0b',
            series: ['#64748b', '#38bdf8', '#a78bfa', '#f59e0b', '#fb7185'],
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
            peak: '#d97706',
            series: ['#64748b', '#0284c7', '#7c3aed', '#d97706', '#e11d48'],
          },
    [isDark],
  );

  // 6-Horizon Auto-Peak Bar Chart (SVG)
  const horizonPeakOption = useMemo<EChartsCoreOption | null>(() => {
    if (!diagnostic.horizon_decay.length) return null;
    const labels = diagnostic.horizon_decay.map((h) =>
      h.horizon_days === diagnostic.best_horizon ? `T+${h.horizon_days} ★` : `T+${h.horizon_days}`,
    );
    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 48, right: 48, top: 32, bottom: 28 },
      xAxis: { type: 'category', data: labels, axisLabel: { color: palette.axis, fontSize: 11 } },
      yAxis: [
        {
          type: 'value',
          name: 'RankICIR',
          axisLabel: { color: palette.axis, fontSize: 10 },
          splitLine: { lineStyle: { color: palette.grid } },
        },
        {
          type: 'value',
          name: 'RankIC',
          axisLabel: { color: palette.axis, fontSize: 10 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: 'RankICIR',
          type: 'bar',
          barMaxWidth: 30,
          data: diagnostic.horizon_decay.map((h) => ({
            value: h.rank_icir ?? 0,
            itemStyle: {
              color: h.horizon_days === diagnostic.best_horizon ? palette.peak : palette.accent,
              borderRadius: [4, 4, 0, 0],
            },
          })),
        },
        {
          name: 'RankIC 均值',
          type: 'line',
          yAxisIndex: 1,
          symbolSize: 7,
          lineStyle: { width: 2, color: palette.up },
          itemStyle: { color: palette.up },
          data: diagnostic.horizon_decay.map((h) => h.rank_ic_mean ?? 0),
        },
      ],
    };
  }, [diagnostic.horizon_decay, diagnostic.best_horizon, palette]);

  const detail = diagnostic.primary_detail;

  // Primary Daily & Cumulative RankIC
  const icOption = useMemo<EChartsCoreOption | null>(() => {
    if (!detail.ic_series.length) return null;
    const days = detail.ic_series.map((d) => d.trade_day);
    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: palette.tooltipBg,
        borderColor: palette.tooltipBorder,
        textStyle: { color: palette.tooltipText, fontSize: 12 },
      },
      legend: { top: 0, textStyle: { color: palette.axis, fontSize: 11 } },
      grid: { left: 48, right: 52, top: 30, bottom: 44 },
      dataZoom: [
        { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
        { type: 'slider', xAxisIndex: [0], height: 14, bottom: 4, start: 0, end: 100 },
      ],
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
          data: detail.ic_series.map((d) => {
            const v = d.rank_ic ?? 0;
            return { value: v, itemStyle: { color: v >= 0 ? palette.up : palette.down } };
          }),
        },
        {
          name: '累计 RankIC',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 2, color: palette.accent },
          data: detail.ic_series.map((d) => d.cum_rank_ic),
        },
      ],
    };
  }, [detail.ic_series, palette]);

  // Primary 5-Group Quantile NAV
  const quantileOption = useMemo<EChartsCoreOption | null>(() => {
    const pack = detail.quantiles[weightMode];
    if (!pack || !pack.series.length) return null;
    const days = pack.series.map((pt) => String(pt.trade_day));
    const nq = detail.quantiles.n_quantiles;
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
      name: '多空 (Q5-Q1)',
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
      grid: { left: 48, right: 20, top: 34, bottom: 44 },
      dataZoom: [
        { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
        { type: 'slider', xAxisIndex: [0], height: 14, bottom: 4, start: 0, end: 100 },
      ],
      xAxis: { type: 'category', data: days, axisLabel: { color: palette.axis, fontSize: 10 } },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: palette.axis, fontSize: 10 },
        splitLine: { lineStyle: { color: palette.grid } },
      },
      series: seriesList,
    };
  }, [detail.quantiles, weightMode, palette]);

  // Cost decay chart
  const costOption = useMemo<EChartsCoreOption | null>(() => {
    const cd = detail.quantiles.cost_decay;
    if (!cd.length) return null;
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
          smooth: true,
          lineStyle: { width: 2.2, color: palette.up },
          itemStyle: { color: palette.up },
          data: cd.map((c) => c.top_annualized_return ?? 0),
        },
        {
          name: '多空年化净收益',
          type: 'line',
          smooth: true,
          lineStyle: { width: 2.2, color: palette.accent },
          itemStyle: { color: palette.accent },
          data: cd.map((c) => c.ls_annualized_return ?? 0),
        },
      ],
    };
  }, [detail.quantiles.cost_decay, palette]);

  const bestUniverseRow = useMemo(
    () => diagnostic.groups.find((g) => g.group_key === diagnostic.best_universe_key) ?? diagnostic.groups[0] ?? null,
    [diagnostic.groups, diagnostic.best_universe_key],
  );

  const orthoSummary = useMemo(() => {
    const o = liveOrtho ?? diagnostic.orthogonality;
    if (diagnostic.factor_meta.is_traditional_baseline) {
      return {
        value: '传统基准',
        sub: '内置基础/风格因子 · 豁免换皮红牌',
        badge: verdict.metrics.ortho_retention,
      };
    }
    if (!o || o.status !== 'ready') {
      return {
        value: '未扫描',
        sub: o?.status === 'empty' ? 'cn_factor_daily 无重叠样本' : '可点击下方重跑 183 维扫描',
        badge: verdict.metrics.ortho_retention,
      };
    }
    return {
      value: `留存 ${fmtPct(o.ic_comparison?.ic_retention_ratio, 1)}`,
      sub: `Top 3 OLS R² = ${fmtPct(o.mean_ols_r2, 1)}`,
      badge: verdict.metrics.ortho_retention,
    };
  }, [liveOrtho, diagnostic.orthogonality, diagnostic.factor_meta.is_traditional_baseline, verdict.metrics.ortho_retention]);

  return (
    <div className="sp-bento-12" data-testid="quant-oneclick-diagnostic-panel">
      {/* 1. Unified Red/Yellow/Green Verdict Banner */}
      <div className="sp-col-12">
        <QuantVerdictBanner
          report={verdict}
          testId="quant-diagnostic-verdict-banner"
          actions={
            <>
              {roleMeta && (
                <span
                  style={{
                    fontSize: 11,
                    fontWeight: 700,
                    padding: '3px 8px',
                    borderRadius: 999,
                    background: roleMeta.badgeStyle.bg,
                    color: roleMeta.badgeStyle.fg,
                    border: `1px solid ${roleMeta.badgeStyle.border}`,
                  }}
                >
                  角色：{roleMeta.shortLabel}
                </span>
              )}
              {onAddToFactorCart && (
                <button
                  type="button"
                  className="quant-btn"
                  onClick={() => onAddToFactorCart(diagnostic.factor_id)}
                  data-testid="quant-diag-add-cart-btn"
                >
                  {factorCart.includes(diagnostic.factor_id) ? (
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
                  onClick={() => onBuildStrategyFromCart(diagnostic.factor_id)}
                  data-testid="quant-diag-build-strategy-btn"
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

      {/* 2. Four Executive Insight KPI Cards */}
      <section className="quant-kpi-grid sp-col-12" data-testid="quant-diag-summary-kpis">
        <div className="quant-kpi-card">
          <span>最佳适用股票池</span>
          <strong>
            {diagnostic.best_universe_key
              ? (UNIVERSE_LABEL_MAP[diagnostic.best_universe_key] ?? diagnostic.best_universe_key)
              : '—'}
          </strong>
          <small>
            RankIC {fmt(bestUniverseRow?.rank_ic_mean, 4)} · ICIR {fmt(bestUniverseRow?.rank_icir, 2)}
          </small>
        </div>

        <div className="quant-kpi-card">
          <span>自动寻峰最佳持有期</span>
          <strong>
            T+{diagnostic.best_horizon} · {diagnostic.suggested_direction > 0 ? '正向 (+1)' : '反向 (-1)'}
          </strong>
          <small>
            {diagnostic.trading_days} 有效日 ({diagnostic.start_date} ~ {diagnostic.end_date})
          </small>
        </div>

        <div className="quant-kpi-card">
          <span>行业+市值中性化留存率</span>
          <strong>{fmtPct(diagnostic.neutralization_retention, 1)}</strong>
          <small>双中性 vs 原始未中性 |RankIC| 留存</small>
          <MetricBenchmarkBadge metric={verdict.metrics.neutralization_retention} />
        </div>

        <div className="quant-kpi-card">
          <span>183 维正交独立性</span>
          <strong>{orthoSummary.value}</strong>
          <small>{orthoSummary.sub}</small>
          <div className="flex flex-wrap gap-1">
            <MetricBenchmarkBadge metric={orthoSummary.badge} compact />
            <MetricBenchmarkBadge metric={verdict.metrics.ortho_ols_r2} compact />
          </div>
        </div>
      </section>

      {/* 3. 6-Group Golden Comparison Matrix Table */}
      <div className="quant-card sp-col-12" data-testid="quant-diag-six-group-matrix">
        <div className="quant-card-header" style={{ marginBottom: 10 }}>
          <div className="quant-card-title">
            <Layers size={15} />
            <span>6 组黄金对照矩阵（T+{diagnostic.best_horizon} 统一口径 · 0 LLM）</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
              耗时 {diagnostic.elapsed_seconds}s · 锁定 MAD 3× / 保留 NaN / 5 组
            </span>
            <FluidTabs<'equal_weight' | 'cap_weight'>
              options={[
                { id: 'equal_weight', label: '等权 EW' },
                { id: 'cap_weight', label: '市值 VW' },
              ]}
              value={weightMode}
              onChange={setWeightMode}
              ariaLabel="对照矩阵加权口径"
              layoutId="quant-diag-weight-mode"
              size="sm"
            />
          </div>
        </div>

        <div className="quant-table-wrap">
          <table className="quant-table">
            <thead>
              <tr>
                <th>对照组</th>
                <th>样本日 / 股数</th>
                <th>RankIC</th>
                <th>RankICIR</th>
                <th>NW-t</th>
                <th>胜率</th>
                <th>单调性 MR</th>
                <th>日均换手</th>
                <th>{weightMode === 'equal_weight' ? 'EW 多空年化' : 'VW 多空年化'}</th>
                <th>20bps 费后多空</th>
                <th>判定</th>
              </tr>
            </thead>
            <tbody>
              {diagnostic.groups.map((row) => {
                const st = groupStatusBadge(row);
                const isBest = row.group_key === diagnostic.best_universe_key;
                const lsAnn =
                  weightMode === 'equal_weight'
                    ? row.ew_ls_annualized_return
                    : row.vw_ls_annualized_return;
                return (
                  <tr
                    key={row.group_key}
                    data-testid={`quant-diag-group-${row.group_key}`}
                    style={
                      isBest
                        ? { background: isDark ? 'rgba(56, 189, 248, 0.08)' : 'rgba(15, 118, 110, 0.06)' }
                        : undefined
                    }
                  >
                    <td style={{ fontWeight: 600 }}>
                      <div className="flex items-center gap-1.5">
                        <span>{row.label}</span>
                        {isBest && (
                          <span className="quant-badge quant-badge-ok" style={{ fontSize: 10 }}>
                            最佳池
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="font-mono">
                      {row.valid_days > 0
                        ? `${row.valid_days}d / ${row.avg_stocks != null ? Math.round(row.avg_stocks) : '—'}`
                        : '—'}
                    </td>
                    <td className="font-mono">{fmt(row.rank_ic_mean, 4)}</td>
                    <td className="font-mono" style={{ fontWeight: 600 }}>
                      {fmt(row.rank_icir, 3)}
                    </td>
                    <td className="font-mono">{fmt(row.rank_ic_nw_t, 2)}</td>
                    <td className="font-mono">{fmtPct(row.rank_ic_win_rate, 1)}</td>
                    <td className="font-mono">
                      {fmt(row.monotonicity_score, 2)}
                      {row.is_strictly_monotonic ? ' ★' : ''}
                    </td>
                    <td className="font-mono">{fmtPct(row.top_turnover_mean, 1)}</td>
                    <td className="font-mono">{fmtSignedPct(lsAnn, 1)}</td>
                    <td className="font-mono">{fmtSignedPct(row.cost_20bps_ls_annualized_return, 1)}</td>
                    <td>
                      <span
                        title={st.tip}
                        className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold"
                        style={{ color: st.color, background: st.bg }}
                      >
                        {st.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4. 6-Horizon Auto-Peak Chart (6) + Cost Decay (6) */}
      <DiagSvgChart
        className="sp-col-6"
        title={`6 周期自动寻峰（T+1..T+60 · 峰值 T+${diagnostic.best_horizon} · SVG）`}
        option={horizonPeakOption}
        testId="quant-diag-horizon-peak-chart"
      />
      <DiagSvgChart
        className="sp-col-6"
        title="基准组交易成本衰减曲线（0–30 bps · SVG）"
        option={costOption}
        testId="quant-diag-cost-chart"
      />

      {/* 5. 183-Dim Orthogonality Mirror + Extreme Samples 1m Drilldown */}
      <div className="sp-col-12">
        <Suspense fallback={null}>
          <FactorOrthogonalityGlassBoxCard
            factorId={diagnostic.factor_id}
            evalRunId={detail.eval_run_id}
            primaryHorizon={diagnostic.best_horizon}
            startDate={diagnostic.start_date}
            endDate={diagnostic.end_date}
            extremeSamples={detail.extreme_samples}
            onOpenTerminal1m={onOpenTerminal1m}
            onResultChange={setLiveOrtho}
            retentionMetric={verdict.metrics.ortho_retention}
            r2Metric={verdict.metrics.ortho_ols_r2}
            precomputedResult={diagnostic.orthogonality}
          />
        </Suspense>
      </div>

      {/* 6. Primary Baseline Deep Charts (Daily RankIC + 5-Group NAV + Size/Industry Table) */}
      <div className="sp-col-12">
        <button
          type="button"
          className="quant-btn"
          onClick={() => setShowDetailCharts((prev) => !prev)}
          data-testid="quant-diag-toggle-details-btn"
        >
          <Sparkles size={13} />
          <span>{showDetailCharts ? '收起基准组深度明细曲线' : '展开基准组深度明细曲线（RankIC / 分层净值 / 市值与行业）'}</span>
          {showDetailCharts ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        </button>
      </div>

      {showDetailCharts && (
        <>
          <DiagSvgChart
            className="sp-col-7"
            title={`基准组每日 RankIC 与累计 RankIC（T+${diagnostic.best_horizon} · SVG）`}
            option={icOption}
            tall
            testId="quant-diag-ic-chart"
          />
          <DiagSvgChart
            className="sp-col-5"
            title={`基准组 5 组分层净值与多空曲线（${weightMode === 'equal_weight' ? 'EW' : 'VW'} · SVG）`}
            option={quantileOption}
            tall
            testId="quant-diag-quantile-chart"
          />

          <div className="quant-card sp-col-12">
            <div className="quant-card-header" style={{ marginBottom: 8 }}>
              <h3 className="quant-card-title" style={{ fontSize: 13.5 }}>
                基准组市值分层 &amp; 申万一级行业 RankIC 明细
              </h3>
            </div>
            <div className="quant-table-wrap" style={{ maxHeight: 280, overflowY: 'auto' }}>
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
                  {detail.size_ic_heatmap.map((s) => (
                    <tr key={`diag-sz-${s.tier_id}`}>
                      <td style={{ fontWeight: 600 }}>{s.tier_label}</td>
                      <td className="font-mono">{s.days}</td>
                      <td className="font-mono">{s.avg_stocks}</td>
                      <td className="font-mono">{fmt(s.rank_ic_mean, 4)}</td>
                      <td className="font-mono">{fmt(s.rank_icir, 2)}</td>
                    </tr>
                  ))}
                  {detail.industry_ic_heatmap.slice(0, 12).map((ind) => (
                    <tr key={`diag-ind-${ind.sw_l1_name}`}>
                      <td>{ind.sw_l1_name}</td>
                      <td className="font-mono">{ind.days}</td>
                      <td className="font-mono">{ind.avg_stocks}</td>
                      <td className="font-mono">{fmt(ind.rank_ic_mean, 4)}</td>
                      <td className="font-mono">{fmt(ind.rank_icir, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
