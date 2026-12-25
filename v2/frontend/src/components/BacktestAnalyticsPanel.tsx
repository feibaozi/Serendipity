import * as echarts from 'echarts/core';
import { BarChart, HeatmapChart, LineChart } from 'echarts/charts';
import { AxisPointerComponent, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import { useECharts } from './charts/useECharts';
import { ProChartFrame } from './charts/pro';
import type { EChartsCoreOption } from './charts/chartRuntimeTypes';
import { Download, FileJson } from 'lucide-react';
import type { BacktestAnalytics, BacktestMetric } from '../api/client';
import { useTheme } from '../features/theme/ThemeProvider';

echarts.use([BarChart, HeatmapChart, LineChart, AxisPointerComponent, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent, SVGRenderer]);

interface ChartPalette {
  axisText: string;
  gridLine: string;
  portfolioColor: string;
  portfolioArea: string;
  benchmarkColor: string;
  upColor: string;
  downColor: string;
  drawdownArea: string;
  warningColor: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  heatmapMid: string;
  heatmapLabel: string;
  splitAreaA: string;
  splitAreaB: string;
}

function getPalette(isDark: boolean): ChartPalette {
  return isDark
    ? {
        axisText: '#94a3b8',
        gridLine: 'rgba(148, 163, 184, 0.14)',
        portfolioColor: '#2dd4bf',
        portfolioArea: 'rgba(45, 212, 191, 0.14)',
        benchmarkColor: '#94a3b8',
        upColor: '#fb7185',
        downColor: '#34d399',
        drawdownArea: 'rgba(251, 113, 133, 0.18)',
        warningColor: '#fbbf24',
        tooltipBg: 'rgba(15, 23, 42, 0.94)',
        tooltipBorder: 'rgba(148, 163, 184, 0.25)',
        tooltipText: '#f1f5f9',
        heatmapMid: '#1e293b',
        heatmapLabel: '#f8fafc',
        splitAreaA: 'rgba(255, 255, 255, 0.02)',
        splitAreaB: 'rgba(255, 255, 255, 0.045)',
      }
    : {
        axisText: '#526575',
        gridLine: '#e6eef2',
        portfolioColor: '#0f766e',
        portfolioArea: 'rgba(15, 118, 110, 0.10)',
        benchmarkColor: '#64748b',
        upColor: '#e11d48',
        downColor: '#059669',
        drawdownArea: 'rgba(225, 29, 72, 0.12)',
        warningColor: '#d97706',
        tooltipBg: 'rgba(255, 255, 255, 0.96)',
        tooltipBorder: '#cbd5e1',
        tooltipText: '#0f172a',
        heatmapMid: '#f8fafc',
        heatmapLabel: '#1e293b',
        splitAreaA: 'rgba(15, 23, 42, 0.01)',
        splitAreaB: 'rgba(15, 23, 42, 0.03)',
      };
}

function metricValue(metric: BacktestMetric | undefined, digits = 2) {
  if (!metric || metric.status !== 'available' || metric.value === null || metric.value === undefined) return '暂无';
  return Number(metric.value).toFixed(digits);
}

function metricTitle(metric: BacktestMetric | undefined) {
  return metric?.status === 'available' ? metric.formula : metric?.reason || '当前样本不足，暂不计算';
}

function metricFormula(metric: BacktestMetric | string | null | undefined) {
  return metric && typeof metric === 'object' ? metric.formula : '-';
}

function Chart({ option, className = '', title }: { option: EChartsCoreOption; className?: string; title?: string }) {
  const containerRef = useECharts(echarts, option, 'svg');
  return (
    <ProChartFrame
      title={title}
      exportFilename="backtest_analytics"
      getEChartsInstance={() => {
        const el = containerRef.current;
        return el ? (echarts.getInstanceByDom(el) as unknown as import('echarts').ECharts | null) : null;
      }}
    >
      {({ isFullscreen }) => (
        <div
          ref={containerRef}
          className={'backtest-echart ' + className}
          style={isFullscreen ? { height: Math.max(500, window.innerHeight - 150) } : undefined}
        />
      )}
    </ProChartFrame>
  );
}

function lineOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const nav = analytics.series.nav;
  const drawdown = analytics.series.drawdown;
  const benchmark = analytics.series.benchmark || [];
  return {
    animation: false,
    grid: [
      { left: 56, right: 20, top: 32, height: '48%' },
      { left: 56, right: 20, top: '68%', bottom: 24 },
    ],
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'cross' },
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText, fontSize: 12 },
      position: (
        point: number[],
        _params: unknown,
        _dom: unknown,
        _rect: unknown,
        size: { contentSize: number[]; viewSize: number[] },
      ) => {
        const [viewWidth] = size.viewSize;
        const [boxWidth] = size.contentSize;
        const x = point[0] < viewWidth / 2
          ? Math.max(60, viewWidth - boxWidth - 24)
          : 60;
        return [x, 8];
      },
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start: 0, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], height: 14, bottom: 2, start: 0, end: 100 },
    ],
    xAxis: [
      { type: 'category', data: nav.map((point) => point.trade_date), boundaryGap: false, axisLabel: { color: p.axisText, hideOverlap: true }, axisLine: { lineStyle: { color: p.gridLine } } },
      { type: 'category', gridIndex: 1, data: drawdown.map((point) => point.trade_date), boundaryGap: false, axisLabel: { show: false }, axisLine: { lineStyle: { color: p.gridLine } } },
    ],
    yAxis: [
      { type: 'value', scale: true, name: '净值', nameTextStyle: { color: p.axisText }, axisLabel: { color: p.axisText }, splitLine: { lineStyle: { color: p.gridLine } } },
      { type: 'value', gridIndex: 1, max: 0, name: '回撤 %', nameTextStyle: { color: p.axisText }, axisLabel: { color: p.axisText, formatter: '{value}%' }, splitLine: { lineStyle: { color: p.gridLine } } },
    ],
    series: [
      { name: '组合净值', type: 'line', data: nav.map((point) => point.portfolio_value), xAxisIndex: 0, yAxisIndex: 0, showSymbol: false, smooth: 0.18, lineStyle: { color: p.portfolioColor, width: 2.4 }, areaStyle: { color: p.portfolioArea } },
      { name: '基准净值', type: 'line', data: nav.map((point) => benchmark.find((row) => row.trade_date === point.trade_date)?.benchmark_value ?? null), xAxisIndex: 0, yAxisIndex: 0, showSymbol: false, connectNulls: false, smooth: 0.12, lineStyle: { color: p.benchmarkColor, width: 1.8, type: 'dashed' } },
      { name: '回撤', type: 'line', data: drawdown.map((point) => point.drawdown_pct), xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, smooth: 0.12, lineStyle: { color: p.upColor, width: 1.6 }, areaStyle: { color: p.drawdownArea } },
    ],
  };
}

function riskOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const rolling = analytics.series.rolling_risk;
  const dailyValues = analytics.series.nav.map((point, index) => ({ date: point.trade_date, value: index === 0 ? 0 : Math.abs((point.daily_return_pct || 0)) }));
  return {
    animation: false,
    grid: { left: 48, right: 16, top: 24, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText },
      valueFormatter: (value: unknown) => `${Number(value).toFixed(2)}%`,
    },
    legend: { top: 0, textStyle: { color: p.axisText } },
    xAxis: { type: 'category', data: rolling.map((row) => row.trade_date), axisLabel: { color: p.axisText, hideOverlap: true }, axisLine: { lineStyle: { color: p.gridLine } } },
    yAxis: { type: 'value', name: '波动率 %', nameTextStyle: { color: p.axisText }, axisLabel: { color: p.axisText }, splitLine: { lineStyle: { color: p.gridLine } } },
    series: [
      { name: '20日波动率', type: 'line', data: rolling.map((row) => row.volatility_20_pct), showSymbol: false, connectNulls: false, smooth: 0.12, lineStyle: { color: p.portfolioColor, width: 2 } },
      { name: '60日波动率', type: 'line', data: rolling.map((row) => row.volatility_60_pct), showSymbol: false, connectNulls: false, smooth: 0.12, lineStyle: { color: p.benchmarkColor, width: 1.6 } },
      { name: '日收益绝对值', type: 'line', data: dailyValues.map((row) => row.value), showSymbol: false, smooth: 0.12, lineStyle: { color: p.warningColor, width: 1.2, type: 'dashed' } },
    ],
  };
}

function monthlyOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const rows = analytics.series.monthly_returns;
  const years = [...new Set(rows.map((row) => row.month.slice(0, 4)))];
  const months = ['01', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12'];
  const data = rows.map((row) => [months.indexOf(row.month.slice(5, 7)), years.indexOf(row.month.slice(0, 4)), row.return_pct ?? 0]);
  return {
    animation: false,
    grid: { left: 48, right: 22, top: 18, bottom: 34 },
    tooltip: {
      position: 'top',
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText },
      formatter: (params: unknown) => `${years[Number((params as { value: number[] }).value[1])] || ''}-${months[Number((params as { value: number[] }).value[0])] || ''}: ${Number((params as { value: number[] }).value[2]).toFixed(2)}%`,
    },
    xAxis: { type: 'category', data: months, axisLabel: { color: p.axisText }, splitArea: { show: true, areaStyle: { color: [p.splitAreaA, p.splitAreaB] } } },
    yAxis: { type: 'category', data: years, axisLabel: { color: p.axisText }, splitArea: { show: true, areaStyle: { color: [p.splitAreaA, p.splitAreaB] } } },
    visualMap: { min: -5, max: 5, calculable: true, orient: 'horizontal', left: 'center', bottom: 0, inRange: { color: [p.downColor, p.heatmapMid, p.upColor] }, textStyle: { color: p.axisText } },
    series: [{ type: 'heatmap', data, label: { show: true, color: p.heatmapLabel, formatter: (params: unknown) => `${Number((params as { value: number[] }).value[2]).toFixed(1)}%` } }],
  };
}

function distributionOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const rows = analytics.series.daily_return_distribution.histogram;
  return {
    animation: false,
    grid: { left: 48, right: 16, top: 24, bottom: 36 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText },
      valueFormatter: (value: unknown) => `${value} 天`,
    },
    xAxis: { type: 'category', data: rows.map((row) => `${row.lower_pct.toFixed(1)}%`), axisLabel: { color: p.axisText, hideOverlap: true }, axisLine: { lineStyle: { color: p.gridLine } } },
    yAxis: { type: 'value', name: '天数', nameTextStyle: { color: p.axisText }, axisLabel: { color: p.axisText }, splitLine: { lineStyle: { color: p.gridLine } } },
    series: [{ type: 'bar', data: rows.map((row) => ({ value: row.count, itemStyle: { color: row.upper_pct <= 0 ? p.downColor : p.upColor } })), barMaxWidth: 24 }],
  };
}

function exposureOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const rows = analytics.series.exposure;
  return {
    animation: false,
    grid: { left: 48, right: 16, top: 24, bottom: 34 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText },
      valueFormatter: (value: unknown) => `${Number(value).toFixed(1)}%`,
    },
    legend: { top: 0, textStyle: { color: p.axisText } },
    xAxis: { type: 'category', data: rows.map((row) => row.trade_date), axisLabel: { color: p.axisText, hideOverlap: true }, axisLine: { lineStyle: { color: p.gridLine } } },
    yAxis: { type: 'value', max: 100, axisLabel: { color: p.axisText, formatter: '{value}%' }, splitLine: { lineStyle: { color: p.gridLine } } },
    series: [
      { name: '投资仓位', type: 'line', stack: 'exposure', areaStyle: { color: p.portfolioArea }, showSymbol: false, lineStyle: { color: p.portfolioColor }, data: rows.map((row) => row.invested_pct) },
      { name: '现金', type: 'line', stack: 'exposure', areaStyle: { color: 'rgba(148,163,184,0.16)' }, showSymbol: false, lineStyle: { color: p.benchmarkColor }, data: rows.map((row) => row.cash_pct) },
    ],
  };
}

function contributionOption(analytics: BacktestAnalytics, p: ChartPalette): EChartsCoreOption {
  const rows = analytics.series.contributions.slice(0, 10).reverse();
  return {
    animation: false,
    grid: { left: 86, right: 26, top: 16, bottom: 18 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: p.tooltipBg,
      borderColor: p.tooltipBorder,
      textStyle: { color: p.tooltipText },
      valueFormatter: (value: unknown) => `${Number(value).toFixed(2)}%`,
    },
    xAxis: { type: 'value', axisLabel: { color: p.axisText, formatter: '{value}%' }, splitLine: { lineStyle: { color: p.gridLine } } },
    yAxis: { type: 'category', data: rows.map((row) => `${row.stock_code} ${row.canonical_name || ''}`), axisLabel: { color: p.axisText, width: 100, overflow: 'truncate' } },
    series: [{ type: 'bar', data: rows.map((row) => ({ value: row.contribution_pct, itemStyle: { color: row.contribution_pct >= 0 ? p.upColor : p.downColor } })), barMaxWidth: 18 }],
  };
}

function MetricTile({ label, metric, suffix = '', digits = 2 }: { label: string; metric?: BacktestMetric; suffix?: string; digits?: number }) {
  return (
    <div className="backtest-analytics-metric" title={metricTitle(metric)}>
      <span>{label}</span>
      <strong>{metricValue(metric, digits)}{metric?.status === 'available' ? suffix : ''}</strong>
      <small>{metric?.status === 'available' ? `样本 ${metric.sample_size}` : '样本不足'}</small>
    </div>
  );
}

function downloadText(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function exportAnalyticsCsv(analytics: BacktestAnalytics) {
  const exposure = new Map(analytics.series.exposure.map((row) => [row.trade_date, row]));
  const drawdown = new Map(analytics.series.drawdown.map((row) => [row.trade_date, row]));
  const benchmark = new Map((analytics.series.benchmark || []).map((row) => [row.trade_date, row]));
  const rows = analytics.series.nav.map((row) => {
    const exposureRow = exposure.get(row.trade_date);
    const drawdownRow = drawdown.get(row.trade_date);
    const benchmarkRow = benchmark.get(row.trade_date);
    return [
      row.trade_date,
      row.portfolio_value,
      row.daily_return_pct,
      benchmarkRow?.benchmark_value ?? '',
      benchmarkRow?.benchmark_return_pct ?? '',
      benchmarkRow?.excess_return_pct ?? '',
      drawdownRow?.drawdown_pct ?? '',
      exposureRow?.cash_pct ?? '',
      exposureRow?.invested_pct ?? '',
      exposureRow?.stale_mark_pct ?? '',
    ].join(',');
  });
  downloadText(
    `backtest-${analytics.run_id || 'analytics'}.csv`,
    ['trade_date,portfolio_value,daily_return_pct,benchmark_value,benchmark_return_pct,excess_return_pct,drawdown_pct,cash_pct,invested_pct,stale_mark_pct', ...rows].join('\n'),
    'text/csv;charset=utf-8',
  );
}

export function BacktestAnalyticsPanel({ analytics }: { analytics: BacktestAnalytics }) {
  const { theme } = useTheme();
  const palette = getPalette(theme === 'dark');
  const returns = analytics.metrics.returns;
  const risk = analytics.metrics.risk;
  const exposure = analytics.metrics.exposure;
  const benchmark = analytics.metrics.benchmark;
  return (
    <div className="backtest-analytics-panel">
      <div className="backtest-analytics-head">
        <div><strong>量化分析</strong><small>分析版本 {analytics.analytics_version} · 年化因子 {String(analytics.provenance.annualization_factor ?? 252)}</small></div>
        <div className="backtest-analytics-actions">
          <button type="button" className="analytics-export-button" onClick={() => exportAnalyticsCsv(analytics)} title="导出净值、回撤和资金暴露序列"><Download size={13} />CSV</button>
          <button type="button" className="analytics-export-button" onClick={() => downloadText(`backtest-${analytics.run_id || 'analytics'}.json`, JSON.stringify(analytics, null, 2), 'application/json;charset=utf-8')} title="导出完整分析结果"><FileJson size={13} />JSON</button>
          <span className={analytics.quality.status === 'partial' ? 'analytics-quality-warning' : 'analytics-quality-passed'}>{analytics.quality.status === 'partial' ? '含部分估值' : '数据完整'}</span>
        </div>
      </div>
      <div className="backtest-analytics-metric-grid">
        <MetricTile label="累计收益" metric={returns.cumulative_return_pct} suffix="%" />
        <MetricTile label="年化收益" metric={returns.annualized_return_pct} suffix="%" />
        <MetricTile label="最大回撤" metric={risk.max_drawdown_pct as BacktestMetric} suffix="%" />
        <MetricTile label="年化波动" metric={risk.annualized_volatility_pct as BacktestMetric} suffix="%" />
        <MetricTile label="夏普比率" metric={risk.sharpe as BacktestMetric} />
        <MetricTile label="Sortino" metric={risk.sortino as BacktestMetric} />
        <MetricTile label="基准收益" metric={benchmark.benchmark_cumulative_return_pct} suffix="%" />
        <MetricTile label="超额收益" metric={benchmark.excess_return_pct} suffix="%" />
        <MetricTile label="Beta" metric={benchmark.beta} />
        <MetricTile label="盈利持仓占比" metric={analytics.metrics.positions.win_rate_pct} suffix="%" />
        <MetricTile label="实际行情占比" metric={exposure.actual_mark_pct} suffix="%" />
      </div>
      <div className="backtest-chart-block backtest-chart-main"><div className="backtest-chart-title"><strong>组合净值、基准与回撤</strong><span>基准覆盖不足时保留空线，不生成伪造基准收益</span></div><Chart option={lineOption(analytics, palette)} className="backtest-chart-tall" /></div>
      <div className="backtest-chart-grid two-columns">
        <div className="backtest-chart-block"><div className="backtest-chart-title"><strong>滚动风险</strong><span>20/60 日波动率；短窗口同时显示日收益幅度</span></div><Chart option={riskOption(analytics, palette)} /></div>
        <div className="backtest-chart-block"><div className="backtest-chart-title"><strong>收益分布</strong><span>正收益 {analytics.series.daily_return_distribution.positive_count} 天 · 负收益 {analytics.series.daily_return_distribution.negative_count} 天</span></div><Chart option={distributionOption(analytics, palette)} /></div>
      </div>
      <div className="backtest-chart-grid two-columns">
        <div className="backtest-chart-block"><div className="backtest-chart-title"><strong>月度收益</strong><span>按月份查看收益节奏</span></div><Chart option={monthlyOption(analytics, palette)} /></div>
        <div className="backtest-chart-block"><div className="backtest-chart-title"><strong>资金暴露</strong><span>投资仓位与现金</span></div><Chart option={exposureOption(analytics, palette)} /></div>
      </div>
      <div className="backtest-chart-block"><div className="backtest-chart-title"><strong>个股收益贡献</strong><span>前十名，贡献值为组合收益百分点</span></div><Chart option={contributionOption(analytics, palette)} className="backtest-chart-contribution" /></div>
      <details className="backtest-analytics-method-details">
        <summary>查看计算依据与样本口径</summary>
        <div className="backtest-analytics-method-grid">
          <span><strong>累计收益</strong>{returns.cumulative_return_pct.formula}</span>
          <span><strong>最大回撤</strong>{metricFormula(risk.max_drawdown_pct)}</span>
          <span><strong>夏普</strong>{metricFormula(risk.sharpe)}</span>
          <span><strong>滚动波动率</strong>最近窗口标准差 × √252；不足窗口不补值</span>
          <span><strong>价格口径</strong>{String(analytics.provenance.price_mode || '继承回测执行口径')}</span>
          <span><strong>风险利率</strong>{String(analytics.provenance.risk_free_rate ?? 0)}；无基准时不计算 Alpha/Beta</span>
          <span><strong>基准状态</strong>{String(analytics.provenance.benchmark_status ?? 'not_configured')}；存在缺失日期时不计算超额和归因指标</span>
        </div>
      </details>
      {analytics.quality.warnings.length > 0 && <div className="backtest-analytics-warning">{analytics.quality.warnings.join('；')}。实际行情 {analytics.quality.actual_price_count} 条，沿用估值 {analytics.quality.stale_mark_count} 条。</div>}
    </div>
  );
}
