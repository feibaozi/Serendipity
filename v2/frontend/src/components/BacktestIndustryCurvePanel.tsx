import { useMemo } from 'react';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import { AlertTriangle, CheckCircle2, LineChart as LineChartIcon, RefreshCw } from 'lucide-react';
import type { EChartsCoreOption } from './charts/chartRuntimeTypes';
import { useECharts } from './charts/useECharts';
import { ProChartFrame } from './charts/pro';
import type { BacktestIndustryCurve } from '../api/client';
import { useTheme } from '../features/theme/ThemeProvider';

echarts.use([LineChart, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

const INDUSTRY_LEVELS = ['l1', 'l2', 'l3'] as const;
const INDUSTRY_COLORS_LIGHT = ['#0f766e', '#0284c7', '#d97706', '#7c3aed', '#e11d48', '#059669'];
const INDUSTRY_COLORS_DARK = ['#2dd4bf', '#38bdf8', '#fbbf24', '#a78bfa', '#fb7185', '#34d399'];

function numberValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

function levelLabel(level: string) {
  return ({ l1: '一级行业', l2: '二级行业', l3: '三级行业' } as Record<string, string>)[level] || level;
}

function CurveChart({ curve }: { curve: BacktestIndustryCurve }) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const option = useMemo<EChartsCoreOption | null>(() => {
    const rows = curve.rows || [];
    const dates = [...new Set(rows.map((row) => row.trade_date))].sort();
    if (!dates.length) return null;

    const latestByIndustry = new Map<string, { name: string; value: number }>();
    rows.forEach((row) => {
      latestByIndustry.set(row.sector_code, {
        name: row.sector_name,
        value: Number(row.industry_nav),
      });
    });
    const selected = [...latestByIndustry.entries()]
      .filter(([code]) => code !== '__unclassified__')
      .sort((left, right) => Math.abs(right[1].value - 1) - Math.abs(left[1].value - 1))
      .slice(0, 5);
    const unclassified = latestByIndustry.get('__unclassified__');
    if (unclassified) selected.push(['__unclassified__', unclassified]);
    const byIndustry = new Map<string, Map<string, number>>();
    rows.forEach((row) => {
      if (!selected.some(([code]) => code === row.sector_code)) return;
      if (!byIndustry.has(row.sector_code)) byIndustry.set(row.sector_code, new Map());
      byIndustry.get(row.sector_code)?.set(row.trade_date, Number(row.industry_nav));
    });

    const axisText = isDark ? '#94a3b8' : '#526575';
    const gridLine = isDark ? 'rgba(148, 163, 184, 0.14)' : '#e6eef2';

    return {
      animation: false,
      color: isDark ? INDUSTRY_COLORS_DARK : INDUSTRY_COLORS_LIGHT,
      grid: { left: 46, right: 18, top: 28, bottom: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'cross' },
        backgroundColor: isDark ? 'rgba(15, 23, 42, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        borderColor: isDark ? 'rgba(148, 163, 184, 0.25)' : '#cbd5e1',
        textStyle: { color: isDark ? '#f1f5f9' : '#0f172a' },
        valueFormatter: (value: unknown) => numberValue(value, 4),
      },
      dataZoom: [
        { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
        { type: 'slider', xAxisIndex: [0], height: 14, bottom: 2, start: 0, end: 100 },
      ],
      legend: {
        type: 'scroll',
        top: 0,
        left: 0,
        right: 0,
        textStyle: { color: axisText, fontSize: 10 },
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        axisLabel: { color: axisText, fontSize: 10, hideOverlap: true },
        axisLine: { lineStyle: { color: gridLine } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: axisText, fontSize: 10 },
        splitLine: { lineStyle: { color: gridLine, type: 'dashed' } },
      },
      series: selected.map(([code, item]) => ({
        name: item.name || code,
        type: 'line',
        data: dates.map((date) => byIndustry.get(code)?.get(date) ?? null),
        connectNulls: false,
        showSymbol: false,
        smooth: 0.16,
        lineStyle: { width: 2 },
      })),
    };
  }, [curve, isDark]);
  const containerRef = useECharts(echarts, option, 'svg');

  if (!option) return <p className="muted">暂无可展示的行业曲线。</p>;
  return (
    <ProChartFrame
      title={`行业日度净值曲线 (${levelLabel(curve.level || 'l3')})`}
      exportFilename={`backtest_industry_${curve.level || 'l3'}`}
      getEChartsInstance={() => {
        const el = containerRef.current;
        return el ? (echarts.getInstanceByDom(el) as unknown as import('echarts').ECharts | null) : null;
      }}
    >
      {({ isFullscreen }) => (
        <div
          ref={containerRef}
          className="backtest-echart backtest-industry-curve-chart"
          style={isFullscreen ? { height: Math.max(480, window.innerHeight - 150) } : undefined}
        />
      )}
    </ProChartFrame>
  );
}

export function BacktestIndustryCurvePanel({
  curve,
  loading,
  error,
  onRefresh,
}: {
  curve: BacktestIndustryCurve | null;
  loading: boolean;
  error: string | null;
  onRefresh: (level: string, mode: string) => void;
}) {
  const level = curve?.level || 'l3';
  const mode = curve?.mode || 'strict';
  const quality = curve?.quality_gate || {};
  const rows = curve?.rows || [];
  const dailySummary = curve?.daily_summary || [];
  const missingSample = quality.missing_pairs_sample || quality.missing_positions_sample || curve?.price_gap_sample || [];
  const latestDate = dailySummary[dailySummary.length - 1]?.trade_date;
  const rankedLatestRows = rows
    .filter((row) => !latestDate || row.trade_date === latestDate)
    .sort((left, right) => Math.abs(right.contribution_pct) - Math.abs(left.contribution_pct))
    .slice(0, 8);
  const unclassifiedLatestRow = rows.find(
    (row) => row.trade_date === latestDate && row.sector_code === '__unclassified__',
  );
  const latestRows = unclassifiedLatestRow && !rankedLatestRows.some((row) => row.sector_code === '__unclassified__')
    ? [...rankedLatestRows, unclassifiedLatestRow]
    : rankedLatestRows;

  return (
    <section className="backtest-industry-curve">
      <div className="backtest-industry-head">
        <div>
          <strong><LineChartIcon size={15} /> 行业日度曲线</strong>
          <small>按历史行业归属和固定目标权重拆解每日行业净值、贡献与现金暴露；这里的模式只控制行业曲线分析。</small>
        </div>
        <div className="backtest-industry-actions">
          <div className="backtest-industry-levels" role="group" aria-label="行业曲线层级">
            {INDUSTRY_LEVELS.map((item) => (
              <button key={item} type="button" className={level === item ? 'active' : ''} aria-pressed={level === item} onClick={() => onRefresh(item, mode)} disabled={loading}>
                {levelLabel(item)}
              </button>
            ))}
          </div>
          <div className="backtest-industry-modes" role="group" aria-label="行业曲线模式">
            <button type="button" className={mode === 'strict' ? 'active' : ''} aria-pressed={mode === 'strict'} onClick={() => onRefresh(level, 'strict')} disabled={loading}>严格</button>
            <button type="button" className={mode === 'partial' ? 'active' : ''} aria-pressed={mode === 'partial'} onClick={() => onRefresh(level, 'partial')} disabled={loading}>部分可用</button>
          </div>
          <button type="button" className="quiet-button" onClick={() => onRefresh(level, mode)} disabled={loading}>
            <RefreshCw size={14} />
            {loading ? '计算中' : curve ? '重新计算' : '加载行业曲线'}
          </button>
        </div>
      </div>

      {error && <p className="quality-error"><AlertTriangle size={14} />{error}</p>}
      {!curve && !loading && !error && <p className="muted">请直接点击上方“部分可用”加载可观察的行业曲线；严格模式会在历史行业证据不足时阻断。</p>}
      {loading && <p className="muted">正在计算 {levelLabel(level)} 行业曲线；缺失历史归属或价格时会阻止结果展示。</p>}

      {curve?.status === 'blocked' && (
        <div className="backtest-industry-blocked">
          <div className="backtest-industry-status"><AlertTriangle size={15} /><strong>行业曲线暂未生成</strong></div>
          <p>{curve.reason || '历史行业归属或行情证据未达到严格门槛。'}</p>
          <div className="backtest-industry-quality-grid">
            <span><small>证据覆盖</small><strong>{numberValue(quality.coverage_pct, 2)}%</strong></span>
            <span><small>应有配对</small><strong>{Number(quality.expected_pair_count || 0).toLocaleString()}</strong></span>
            <span><small>已验证</small><strong>{Number(quality.observed_pair_count || 0).toLocaleString()}</strong></span>
            <span><small>缺失</small><strong>{Number(quality.missing_pair_count || 0).toLocaleString()}</strong></span>
          </div>
          {missingSample.length > 0 && (
            <details className="backtest-industry-evidence-details">
              <summary>查看部分阻断证据（最多 {missingSample.length} 条）</summary>
              <div className="backtest-industry-missing-list">
                {missingSample.slice(0, 8).map((item) => <span key={`${item.stock_code}-${item.trade_date}`}>{item.stock_code} · {item.trade_date}</span>)}
              </div>
            </details>
          )}
          {(quality.missing_stock_summary || []).length > 0 && (
            <details className="backtest-industry-evidence-details">
              <summary>按股票汇总缺口</summary>
              <div className="backtest-industry-missing-list">
                {(quality.missing_stock_summary || []).slice(0, 8).map((item) => (
                  <span key={item.stock_code}>{item.stock_code} · {item.missing_pair_count} 个交易日 · {item.first_missing_date} 至 {item.last_missing_date}</span>
                ))}
              </div>
            </details>
          )}
          <small className="backtest-industry-source">严格门禁开启：不会用当前标签回填历史，也不会修改原始回测结果。</small>
        </div>
      )}

      {curve?.status === 'partial' && (
        <div className="backtest-industry-partial">
          <div className="backtest-industry-status"><AlertTriangle size={15} /><strong>部分可用：缺失行业归属已进入“待归属行业”</strong></div>
          <p>股票行情仍使用真实价格；系统没有为缺口股票补写历史行业标签。该结果适合观察组合和行业贡献趋势，不用于严格行业排名。</p>
          <div className="backtest-industry-quality-grid">
            <span><small>行业证据覆盖</small><strong>{numberValue(quality.coverage_pct, 2)}%</strong></span>
            <span><small>待归属配对</small><strong>{Number(quality.missing_pair_count || 0).toLocaleString()}</strong></span>
            <span><small>待归属股票</small><strong>{new Set(rows.filter((row) => row.sector_code === '__unclassified__').flatMap((row) => row.stock_codes)).size.toLocaleString()}</strong></span>
            <span><small>输出质量</small><strong>partial</strong></span>
          </div>
        </div>
      )}

      {(curve?.status === 'ready' || curve?.status === 'partial') && (
        <>
          <div className="backtest-industry-ready"><CheckCircle2 size={15} /><strong>{curve.status === 'partial' ? '行业曲线已生成（部分）' : '行业曲线可用'}</strong><span>{dailySummary.length} 个交易日 · {levelLabel(level)} · {rows.length} 条行业日记录</span></div>
          <CurveChart curve={curve} />
          <div className="backtest-industry-table-wrap">
            <table className="backtest-industry-table">
              <thead><tr><th>最新行业</th><th>持仓</th><th>权重</th><th>行业日收益</th><th>当日贡献</th><th>行业净值</th></tr></thead>
              <tbody>
                {latestRows.map((row) => (
                  <tr key={`${row.trade_date}-${row.sector_code}`}>
                    <td><strong>{row.sector_name}</strong><small>{row.sector_code}</small></td>
                    <td>{row.position_count}</td>
                    <td>{numberValue(row.weight_pct)}%</td>
                    <td className={Number(row.industry_return_pct) >= 0 ? 'positive' : 'negative'}>{numberValue(row.industry_return_pct)}%</td>
                    <td className={Number(row.contribution_pct) >= 0 ? 'positive' : 'negative'}>{numberValue(row.contribution_pct)}%</td>
                    <td>{numberValue(row.industry_nav, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <details className="backtest-industry-evidence-details">
            <summary>查看行业曲线计算口径</summary>
            <div className="backtest-industry-formula-grid">
              <span><strong>权重</strong>{curve.provenance?.weight_policy || '固定目标权重'}</span>
              <span><strong>行业归属</strong>{curve.provenance?.membership_policy || 'in_date ≤ trade_date < out_date'}</span>
              <span><strong>日收益</strong>{curve.provenance?.daily_return_policy || '首日收盘/开盘，后续收盘/前收盘'}</span>
              <span><strong>数据版本</strong>{curve.curve_version || curve.provenance?.curve_version || '-'}</span>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
