import { useEffect, useMemo, useRef } from 'react';
import * as echarts from 'echarts';
import { ArrowDownLeft, Info } from 'lucide-react';
import type { CompareMetricMeta, StockCompareData, StockCompareItem } from '../../../api/stocks';
import { MagicCard } from '../../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../../components/charts/pro';
import {
  COMPARE_COLORS,
  COMPARE_SYNC_GROUP,
  fmtAxisCompact,
  type CompareMainMode,
} from './compareUtils';

export interface CompareMainChartProps {
  data: StockCompareData | null;
  symbols: string[];
  visibleSet: Set<string>;
  mainMode: CompareMainMode;
  logScale: boolean;
  isDark: boolean;
  hoveredSymbol: string | null;
  pinnedOverlayMetric: CompareMetricMeta | null;
  activeMacroAnchors: CompareMetricMeta[];
  onUnpinOverlay: () => void;
  onSelectTop8: () => void;
  onShowAll: () => void;
}

const MODE_TITLES: Record<CompareMainMode, string> = {
  pct_return: '多标的累计涨跌幅走势 (%)',
  nav: '多标的归一化净值走势（起点 = 100）',
  excess: '相对所选基准超额收益曲线 (%)',
  drawdown: '区间动态回撤曲线 (%)',
  close: '多标的收盘价走势',
};

function getSeriesData(asset: StockCompareItem, mode: CompareMainMode): Array<number | null> {
  if (mode === 'pct_return') return asset.pct_return_series ?? asset.nav_series.map((v) => (v == null ? null : Number((v - 100).toFixed(2))));
  if (mode === 'nav') return asset.nav_series;
  if (mode === 'excess') return asset.excess_series;
  if (mode === 'drawdown') return asset.drawdown_series ?? [];
  return asset.close_series ?? [];
}

export function CompareMainChart({
  data,
  symbols,
  visibleSet,
  mainMode,
  logScale,
  isDark,
  hoveredSymbol,
  pinnedOverlayMetric,
  activeMacroAnchors,
  onUnpinOverlay,
  onSelectTop8,
  onShowAll,
}: CompareMainChartProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  const colorMap = useMemo(() => {
    const m = new Map<string, string>();
    symbols.forEach((s, idx) => m.set(s, COMPARE_COLORS[idx % COMPARE_COLORS.length]));
    return m;
  }, [symbols]);

  const assets = data?.assets ?? data?.stocks ?? [];
  const visibleAssets = useMemo(
    () => assets.filter((a) => visibleSet.has(a.symbol)),
    [assets, visibleSet],
  );

  const hasRightAxis = Boolean(pinnedOverlayMetric) || activeMacroAnchors.length > 0;

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !data || !data.dates.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    chart.group = COMPARE_SYNC_GROUP;
    echarts.connect(COMPARE_SYNC_GROUP);
    chartRef.current = chart;

    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.10)' : 'rgba(15, 23, 42, 0.07)';

    const series: echarts.SeriesOption[] = visibleAssets.map((a) => {
      const color = colorMap.get(a.symbol) || COMPARE_COLORS[0];
      return {
        name: `${a.name} (${a.code6})`,
        type: 'line',
        yAxisIndex: 0,
        data: getSeriesData(a, mainMode),
        showSymbol: false,
        smooth: false,
        emphasis: { focus: 'series', lineStyle: { width: 3.2 } },
        lineStyle: { color, width: 2.1 },
        itemStyle: { color },
      };
    });

    // External benchmark dashed line (when not already plotted as a member and mode is pct_return or nav)
    if (
      data.benchmark !== 'none' &&
      !data.benchmark_is_member &&
      (mainMode === 'pct_return' || mainMode === 'nav')
    ) {
      const benchData =
        mainMode === 'pct_return'
          ? data.benchmark_pct_return ?? data.benchmark_nav.map((v) => (v == null ? null : Number((v - 100).toFixed(2))))
          : data.benchmark_nav;
      if (benchData && benchData.length > 0) {
        series.push({
          name: `基准 (${data.benchmark})`,
          type: 'line',
          yAxisIndex: 0,
          data: benchData,
          showSymbol: false,
          lineStyle: { color: '#94a3b8', width: 1.5, type: 'dashed' },
          itemStyle: { color: '#94a3b8' },
        });
      }
    }

    // Optional pinned sub-chart metric overlaid onto right Y-axis
    if (pinnedOverlayMetric && data.timeseries?.[pinnedOverlayMetric.key]) {
      const tsMap = data.timeseries[pinnedOverlayMetric.key];
      const chartType = pinnedOverlayMetric.default_chart_type === 'bar' ? 'bar' : 'line';
      for (const a of visibleAssets) {
        const vals = tsMap[a.symbol];
        if (!vals || vals.every((v) => v == null)) continue;
        const color = colorMap.get(a.symbol) || '#94a3b8';
        series.push({
          name: `[右轴] ${a.name} · ${pinnedOverlayMetric.label}`,
          type: chartType,
          yAxisIndex: 1,
          data: vals,
          showSymbol: false,
          lineStyle: chartType === 'line' ? { color, width: 1.4, type: 'dotted' } : undefined,
          itemStyle: { color, opacity: chartType === 'bar' ? 0.35 : 0.85 },
        });
      }
    }

    // Optional market-wide macro anchor dashed lines on right Y-axis
    const macroColors = ['#f59e0b', '#10b981', '#ec4899', '#8b5cf6'];
    activeMacroAnchors.forEach((m, idx) => {
      const vals = data.macro_anchors?.[m.key];
      if (!vals || vals.every((v) => v == null)) return;
      const c = macroColors[idx % macroColors.length];
      series.push({
        name: `[宏观锚] ${m.label}`,
        type: 'line',
        yAxisIndex: 1,
        data: vals,
        showSymbol: false,
        lineStyle: { color: c, width: 1.6, type: 'dashed' },
        itemStyle: { color: c },
      });
    });

    const leftFormatter =
      mainMode === 'pct_return' || mainMode === 'excess' || mainMode === 'drawdown'
        ? '{value}%'
        : '{value}';

    const rightUnit = pinnedOverlayMetric?.unit || activeMacroAnchors[0]?.unit || '';

    const yAxes: echarts.YAXisComponentOption[] = [
      {
        type: logScale && (mainMode === 'close' || mainMode === 'nav') ? 'log' : 'value',
        scale: true,
        splitLine: { lineStyle: { color: gridColor } },
        axisLabel: { color: textColor, fontSize: 10, formatter: leftFormatter },
      },
    ];
    if (hasRightAxis) {
      yAxes.push({
        type: 'value',
        scale: true,
        splitLine: { show: false },
        axisLabel: {
          color: textColor,
          fontSize: 10,
          formatter: (val: number) => fmtAxisCompact(val, rightUnit),
        },
      });
    }

    chart.setOption(
      createProEChartsOption(
        {
          legend: {
            type: 'scroll',
            top: 0,
            textStyle: { color: textColor, fontSize: 11 },
          },
          grid: {
            left: 56,
            right: hasRightAxis ? 62 : 24,
            top: 34,
            bottom: 42,
          },
          xAxis: {
            type: 'category',
            data: data.dates,
            axisLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10 },
          },
          yAxis: yAxes,
          series,
        },
        { isDark, enableZoom: true, showCrosshair: true },
      ),
      true,
    );

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0) chart.resize();
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, [
    data,
    visibleAssets,
    colorMap,
    mainMode,
    logScale,
    isDark,
    pinnedOverlayMetric,
    activeMacroAnchors,
    hasRightAxis,
  ]);

  // Programmatic highlight when hovering a symbol capsule
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    if (!hoveredSymbol) {
      chart.dispatchAction({ type: 'downplay' });
      return;
    }
    const matched = visibleAssets.find((a) => a.symbol === hoveredSymbol);
    if (matched) {
      chart.dispatchAction({ type: 'highlight', seriesName: `${matched.name} (${matched.code6})` });
    }
  }, [hoveredSymbol, visibleAssets]);

  return (
    <MagicCard className="p-4 flex flex-col gap-2.5 min-w-0" data-testid="compare-main-chart-card">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <strong style={{ color: 'var(--fg-primary)' }}>{MODE_TITLES[mainMode]}</strong>
          {pinnedOverlayMetric && (
            <span
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold"
              style={{ background: 'rgba(56, 189, 248, 0.16)', color: 'var(--accent)' }}
              data-testid="compare-pinned-overlay-badge"
            >
              <span>右轴叠加：{pinnedOverlayMetric.label}</span>
              <button
                type="button"
                onClick={onUnpinOverlay}
                className="bg-transparent border-0 p-0 cursor-pointer inline-flex items-center text-inherit hover:underline"
                title="移回独立副图"
              >
                <ArrowDownLeft size={12} />
                <span>移回副图</span>
              </button>
            </span>
          )}
        </div>
        <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          {data?.dates?.length
            ? `${data.dates[0]} ~ ${data.dates[data.dates.length - 1]}（${data.dates.length} 根 · ${data.freq || '1d'}）`
            : '—'}
        </span>
      </div>

      {/* Top-8 Smart Guidance Banner when > 8 assets */}
      {assets.length > 8 && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-lg text-[11px] border"
          style={{
            background: 'rgba(56, 189, 248, 0.08)',
            borderColor: 'rgba(56, 189, 248, 0.25)',
            color: 'var(--fg-primary)',
          }}
          data-testid="compare-top8-banner"
        >
          <span className="inline-flex items-center gap-1.5">
            <Info size={13} style={{ color: 'var(--accent)' }} />
            <span>
              图表当前显示 <strong>{visibleAssets.length} / {assets.length}</strong> 只标的（超过 8 只默认展示区间收益 Top 8），可在上方胶囊或下方表格随时勾选切换
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <button type="button" onClick={onSelectTop8} className="quiet-button px-2 py-0.5 text-[11px]">
              仅看 Top 8
            </button>
            <button type="button" onClick={onShowAll} className="quiet-button px-2 py-0.5 text-[11px]">
              全部上图
            </button>
          </span>
        </div>
      )}

      <ProChartFrame
        title={MODE_TITLES[mainMode]}
        exportFilename={`compare_${mainMode}`}
        getEChartsInstance={() => chartRef.current}
        testId="compare-main-pro-frame"
      >
        {({ isFullscreen }) => (
          <div
            ref={hostRef}
            className="w-full"
            style={{ height: isFullscreen ? Math.max(540, window.innerHeight - 140) : 370 }}
            data-testid="compare-nav-svg-chart"
          />
        )}
      </ProChartFrame>
    </MagicCard>
  );
}
