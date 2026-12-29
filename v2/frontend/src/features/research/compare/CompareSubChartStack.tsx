import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { ArrowUpRight, BarChart2, ChevronDown, ChevronRight, TrendingUp, X } from 'lucide-react';
import type {
  CompareCorrelationMatrix,
  CompareMetricMeta,
  StockCompareData,
  StockCompareItem,
} from '../../../api/stocks';
import { MagicCard } from '../../../components/ui';
import { ProChartFrame, createProEChartsOption } from '../../../components/charts/pro';
import { COMPARE_COLORS, COMPARE_SYNC_GROUP, fmtAxisCompact } from './compareUtils';

export interface CompareSubChartStackProps {
  data: StockCompareData | null;
  symbols: string[];
  visibleSet: Set<string>;
  activeTimeseriesMetrics: CompareMetricMeta[];
  pinnedOverlayKey: string | null;
  showCorrMatrix: boolean;
  isDark: boolean;
  onPinToMain: (metricKey: string) => void;
  onRemoveMetric: (metricKey: string) => void;
}

interface SubChartCardProps {
  metric: CompareMetricMeta;
  dates: string[];
  visibleAssets: StockCompareItem[];
  colorMap: Map<string, string>;
  seriesMap: Record<string, Array<number | null>>;
  isDark: boolean;
  onPinToMain: () => void;
  onRemove: () => void;
}

function SubChartCard({
  metric,
  dates,
  visibleAssets,
  colorMap,
  seriesMap,
  isDark,
  onPinToMain,
  onRemove,
}: SubChartCardProps) {
  const [chartType, setChartType] = useState<'line' | 'bar'>(
    metric.default_chart_type === 'bar' ? 'bar' : 'line',
  );
  const [collapsed, setCollapsed] = useState(false);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);

  const hasAnyData = useMemo(
    () =>
      visibleAssets.some((a) => {
        const arr = seriesMap[a.symbol];
        return Boolean(arr && arr.some((v) => v != null));
      }),
    [visibleAssets, seriesMap],
  );

  useEffect(() => {
    const host = hostRef.current;
    if (collapsed || !host || !dates.length || !hasAnyData) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    chart.group = COMPARE_SYNC_GROUP;
    echarts.connect(COMPARE_SYNC_GROUP);
    chartInstRef.current = chart;

    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.10)' : 'rgba(15, 23, 42, 0.07)';
    const isRank = metric.unit === 'rank';

    const series: echarts.SeriesOption[] = [];
    for (const a of visibleAssets) {
      const vals = seriesMap[a.symbol];
      if (!vals || vals.every((v) => v == null)) continue;
      const color = colorMap.get(a.symbol) || COMPARE_COLORS[0];
      series.push({
        name: `${a.name} (${a.code6})`,
        type: chartType,
        data: vals,
        showSymbol: false,
        emphasis: { focus: 'series' },
        lineStyle: chartType === 'line' ? { color, width: 1.8 } : undefined,
        itemStyle: { color, opacity: chartType === 'bar' ? 0.78 : 1 },
      });
    }

    chart.setOption(
      createProEChartsOption(
        {
          grid: { left: 56, right: 24, top: 14, bottom: 24 },
          dataZoom: [
            { type: 'inside', xAxisIndex: [0], start: 0, end: 100 },
          ],
          xAxis: {
            type: 'category',
            data: dates,
            axisLine: { lineStyle: { color: gridColor } },
            axisLabel: { color: textColor, fontSize: 10 },
          },
          yAxis: {
            type: 'value',
            scale: true,
            inverse: isRank,
            splitLine: { lineStyle: { color: gridColor } },
            axisLabel: {
              color: textColor,
              fontSize: 10,
              formatter: (val: number) => fmtAxisCompact(val, metric.unit),
            },
          },
          series,
        },
        { isDark, showCrosshair: true },
      ),
      true,
    );

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0 && !chart.isDisposed()) {
              chart.resize({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
            }
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      chartInstRef.current = null;
    };
  }, [collapsed, dates, visibleAssets, colorMap, seriesMap, chartType, isDark, metric.unit, hasAnyData]);

  return (
    <MagicCard className="p-3 space-y-2 min-w-0" data-testid={`compare-subchart-${metric.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            className="bg-transparent border-0 p-0 cursor-pointer inline-flex items-center"
            style={{ color: 'var(--fg-muted)' }}
            aria-label={collapsed ? '展开副图' : '折叠副图'}
          >
            {collapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
          </button>
          <strong style={{ color: 'var(--fg-primary)' }}>{metric.label}</strong>
          <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            ({metric.unit})
          </span>
        </div>

        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={onPinToMain}
            className="quiet-button px-2 py-0.5 text-[11px] inline-flex items-center gap-1"
            title="叠入主图右轴对比"
            data-testid={`compare-pin-main-${metric.key}`}
          >
            <ArrowUpRight size={11} />
            <span>叠入主图右轴</span>
          </button>
          <button
            type="button"
            onClick={() => setChartType((t) => (t === 'line' ? 'bar' : 'line'))}
            className="quiet-button px-2 py-0.5 text-[11px] inline-flex items-center gap-1"
            title="切换折线/柱状"
          >
            {chartType === 'line' ? <BarChart2 size={11} /> : <TrendingUp size={11} />}
            <span>{chartType === 'line' ? '柱状' : '折线'}</span>
          </button>
          <button
            type="button"
            onClick={onRemove}
            className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
            style={{ color: 'var(--fg-muted)' }}
            title="移除该指标"
            aria-label={`移除 ${metric.label}`}
          >
            <X size={13} />
          </button>
        </div>
      </div>

      {!collapsed &&
        (hasAnyData ? (
          <ProChartFrame
            key="echarts-host"
            exportFilename={`compare_sub_${metric.key}`}
            getEChartsInstance={() => chartInstRef.current}
          >
            {({ isFullscreen }) => (
              <div
                ref={hostRef}
                className="w-full"
                style={{ height: isFullscreen ? Math.max(460, window.innerHeight - 140) : 195 }}
                data-testid={`compare-subchart-svg-${metric.key}`}
              />
            )}
          </ProChartFrame>
        ) : (
          <div
            key="echarts-empty"
            className="py-5 text-center text-xs"
            style={{ color: 'var(--fg-muted)' }}
          >
            当前所选标的在该周期下暂无「{metric.label}」有效数据（ADR-02 保留空值不填 0）
          </div>
        ))}
    </MagicCard>
  );
}

function CorrelationHeatmapCard({
  corr,
  assets,
  isDark,
  onRemove,
}: {
  corr: CompareCorrelationMatrix;
  assets: StockCompareItem[];
  isDark: boolean;
  onRemove: () => void;
}) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const chartInstRef = useRef<echarts.ECharts | null>(null);
  const nameMap = useMemo(() => new Map(assets.map((a) => [a.symbol, a.name || a.code6])), [assets]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !corr.symbols.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    chartInstRef.current = chart;
    const textColor = isDark ? '#cbd5e1' : '#334155';
    const labels = corr.symbols.map((s) => nameMap.get(s) || s.split('.')[0]);

    const heatData: Array<[number, number, number | string]> = [];
    corr.matrix.forEach((row, i) => {
      row.forEach((val, j) => {
        heatData.push([j, i, val == null ? '-' : Number(val.toFixed(2))]);
      });
    });

    chart.setOption({
      animation: false,
      tooltip: {
        position: 'top',
        backgroundColor: isDark ? 'rgba(15, 23, 36, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        textStyle: { color: isDark ? '#e2e8f0' : '#0f172a', fontSize: 11 },
      },
      grid: { left: 86, right: 48, top: 18, bottom: 56 },
      xAxis: {
        type: 'category',
        data: labels,
        axisLabel: { color: textColor, fontSize: 10, rotate: 28 },
      },
      yAxis: {
        type: 'category',
        data: labels,
        axisLabel: { color: textColor, fontSize: 10 },
      },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: 'vertical',
        right: 4,
        top: 'center',
        itemHeight: 140,
        textStyle: { color: textColor, fontSize: 10 },
        inRange: {
          color: isDark
            ? ['#1d4ed8', '#1e293b', '#dc2626']
            : ['#3b82f6', '#f8fafc', '#ef4444'],
        },
      },
      series: [
        {
          name: '相关系数',
          type: 'heatmap',
          data: heatData,
          label: { show: corr.symbols.length <= 10, color: textColor, fontSize: 10 },
        },
      ],
    });

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0 && !chart.isDisposed()) {
              chart.resize({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
            }
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      chartInstRef.current = null;
    };
  }, [corr, nameMap, isDark]);

  return (
    <MagicCard className="p-3.5 space-y-2 min-w-0" data-testid="compare-corr-heatmap-card">
      <div className="flex items-center justify-between text-xs">
        <strong style={{ color: 'var(--fg-primary)' }}>区间收益率两两相关性热力矩阵（Pearson）</strong>
        <button
          type="button"
          onClick={onRemove}
          className="bg-transparent border-0 p-0.5 cursor-pointer"
          style={{ color: 'var(--fg-muted)' }}
          aria-label="移除相关性矩阵"
        >
          <X size={13} />
        </button>
      </div>
      <ProChartFrame
        exportFilename="compare_correlation_matrix"
        getEChartsInstance={() => chartInstRef.current}
      >
        {({ isFullscreen }) => (
          <div
            ref={hostRef}
            className="w-full"
            style={{
              height: isFullscreen
                ? Math.max(480, window.innerHeight - 140)
                : Math.max(240, Math.min(420, corr.symbols.length * 34 + 90)),
            }}
            data-testid="compare-corr-svg-chart"
          />
        )}
      </ProChartFrame>
    </MagicCard>
  );
}

function CollapsibleRadarCard({
  assets,
  colorMap,
  isDark,
}: {
  assets: StockCompareItem[];
  colorMap: Map<string, string>;
  isDark: boolean;
}) {
  const stockWithRadar = useMemo(
    () => assets.filter((a) => a.asset_type !== 'index' && a.asset_type !== 'etf' && a.radar != null),
    [assets],
  );
  const [expanded, setExpanded] = useState(false);
  const hostRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!expanded || !host || !stockWithRadar.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    const textColor = isDark ? '#94a3b8' : '#475569';
    const splitLineColor = isDark ? 'rgba(148, 163, 184, 0.16)' : 'rgba(15, 23, 42, 0.10)';

    chart.setOption({
      animation: false,
      tooltip: {
        trigger: 'item',
        backgroundColor: isDark ? 'rgba(15, 23, 36, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        textStyle: { color: isDark ? '#e2e8f0' : '#0f172a', fontSize: 11 },
      },
      legend: { bottom: 0, textStyle: { color: textColor, fontSize: 10 } },
      radar: {
        radius: '62%',
        center: ['50%', '45%'],
        indicator: [
          { name: '估值便宜度', max: 100 },
          { name: '成长性', max: 100 },
          { name: '盈利质量', max: 100 },
          { name: '动量趋势', max: 100 },
          { name: '资金强度', max: 100 },
          { name: '筹码获利盘', max: 100 },
        ],
        axisName: { color: textColor, fontSize: 10 },
        splitArea: { show: false },
        splitLine: { lineStyle: { color: splitLineColor } },
        axisLine: { lineStyle: { color: splitLineColor } },
      },
      series: [
        {
          type: 'radar',
          data: stockWithRadar.slice(0, 8).map((s) => {
            const c = colorMap.get(s.symbol) || COMPARE_COLORS[0];
            const r = s.radar!;
            return {
              name: s.name,
              value: [
                r.valuation_cheapness,
                r.growth,
                r.profitability,
                r.momentum,
                r.capital_flow,
                r.chip_profit,
              ],
              lineStyle: { color: c, width: 2 },
              itemStyle: { color: c },
              areaStyle: { color: c, opacity: 0.12 },
            };
          }),
        },
      ],
    });

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0 && !chart.isDisposed()) {
              chart.resize({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
            }
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
    };
  }, [expanded, stockWithRadar, colorMap, isDark]);

  if (stockWithRadar.length === 0) return null;

  return (
    <MagicCard className="p-3 space-y-2 min-w-0">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full flex items-center justify-between bg-transparent border-0 p-0 cursor-pointer text-xs"
        style={{ color: 'var(--fg-primary)' }}
      >
        <span className="inline-flex items-center gap-1.5 font-bold">
          {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          <span>6 维基本面/资金/筹码叠图雷达（可选折叠卡 · {Math.min(stockWithRadar.length, 8)} 只个股）</span>
        </span>
        <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
          {expanded ? '收起' : '展开查看'}
        </span>
      </button>
      {expanded && (
        <div
          ref={hostRef}
          className="w-full"
          style={{ height: 280 }}
          data-testid="compare-radar-svg-chart"
        />
      )}
    </MagicCard>
  );
}

export function CompareSubChartStack({
  data,
  symbols,
  visibleSet,
  activeTimeseriesMetrics,
  pinnedOverlayKey,
  showCorrMatrix,
  isDark,
  onPinToMain,
  onRemoveMetric,
}: CompareSubChartStackProps) {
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

  const subMetrics = useMemo(
    () => activeTimeseriesMetrics.filter((m) => m.key !== pinnedOverlayKey),
    [activeTimeseriesMetrics, pinnedOverlayKey],
  );

  if (!data || !data.dates.length) return null;

  return (
    <div className="space-y-3" data-testid="compare-subchart-stack">
      {subMetrics.length > 0 && (
        <div
          className="grid grid-cols-1 min-[1100px]:grid-cols-2 gap-3 compare-sub-grid"
          data-testid="compare-subchart-grid"
        >
          {subMetrics.map((metric) => (
            <SubChartCard
              key={metric.key}
              metric={metric}
              dates={data.dates}
              visibleAssets={visibleAssets}
              colorMap={colorMap}
              seriesMap={data.timeseries?.[metric.key] || {}}
              isDark={isDark}
              onPinToMain={() => onPinToMain(metric.key)}
              onRemove={() => onRemoveMetric(metric.key)}
            />
          ))}
        </div>
      )}

      {showCorrMatrix && data.correlation_matrix && (
        <CorrelationHeatmapCard
          corr={data.correlation_matrix}
          assets={assets}
          isDark={isDark}
          onRemove={() => onRemoveMetric('return_corr_matrix')}
        />
      )}

      <CollapsibleRadarCard assets={assets} colorMap={colorMap} isDark={isDark} />
    </div>
  );
}
