/**
 * ProMultiKlineCompare — Shared Multi-Asset K-Line Comparison Engine (SOP Wave 2 · Package CK3).
 *
 * Lives in `pro-chart-kit` (lazy-loaded) with 100% ECharts SVGRenderer (`renderer: 'svg'`)
 * and ResizeObserver zero-width protection.
 *
 * Three one-click view modes:
 * 1. `overlay_kline` (default): Same-canvas multi-asset candlestick overlay with
 *    smart normalized % Y-axis (0% shared start) OR independent hidden multi-Y-axis
 *    shape stretch, per-asset anti-clash hollow-up / translucent-down candles,
 *    legend/pill focus dimming, and zero-occlusion real-OHLC top HUD.
 * 2. `grid_kline`: Adaptive 2x2 (2-4 assets) / 3x3 (5-9 assets) / 3-col (>9 assets)
 *    small-multiples K-line grid with classic red/green candles + compact amount bars,
 *    global MA / BOLL switch, and cross-cell synchronized crosshair (vertical date
 *    + horizontal price dashed lines + synced OHLC readout) & dataZoom via `echarts.connect`.
 * 3. `classic_line`: Classic multi-line comparison (pct_return / nav / excess / drawdown / close)
 *    with optional external benchmark, pinned right-axis overlay & macro anchors.
 */
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import type { ECharts, EChartsOption } from 'echarts';
import { Grid2x2, Layers, TrendingUp } from 'lucide-react';
import type {
  CompareMetricMeta,
  StockCompareData,
  StockCompareItem,
} from '../../../api/stocks';
import {
  fmtAmountCompact,
  fmtPrice,
  fmtSignedPct,
  getAssetPricePrecision,
  type AssetKind,
} from './chartFormatters';
import { createProEChartsOption, getProChartPalette, PRO_MONO_FONT } from './chartTheme';
import { calcBoll, calcMaSet } from './indicators';
import ProChartFrame from './ProChartFrame';

export type MultiKlineViewMode = 'overlay_kline' | 'grid_kline' | 'classic_line';
export type MultiKlineOverlayAxisMode = 'normalized_pct' | 'independent_axes';
export type MultiKlineLineMetric = 'pct_return' | 'nav' | 'excess' | 'drawdown' | 'close';
export type MultiKlineGridOverlay = 'none' | 'ma' | 'boll';

export const MULTI_KLINE_PALETTE: readonly string[] = [
  '#38bdf8',
  '#f43f5e',
  '#f59e0b',
  '#10b981',
  '#a855f7',
  '#ec4899',
  '#14b8a6',
  '#fb923c',
  '#6366f1',
  '#84cc16',
  '#06b6d4',
  '#e879f9',
  '#facc15',
  '#4ade80',
  '#f87171',
  '#94a3b8',
];

export interface ProMultiKlineCompareProps {
  data: StockCompareData | null;
  symbols?: string[];
  visibleSet?: Set<string>;
  isDark: boolean;
  defaultViewMode?: MultiKlineViewMode;
  lineMetric?: MultiKlineLineMetric;
  onLineMetricChange?: (m: MultiKlineLineMetric) => void;
  logScale?: boolean;
  hoveredSymbol?: string | null;
  syncGroup?: string;
  pinnedOverlayMetric?: CompareMetricMeta | null;
  activeMacroAnchors?: CompareMetricMeta[];
  title?: string;
  height?: number;
  loading?: boolean;
  testId?: string;
}

const LINE_METRIC_LABELS: ReadonlyArray<{ id: MultiKlineLineMetric; label: string }> = [
  { id: 'pct_return', label: '累计涨跌%' },
  { id: 'nav', label: '归一化100' },
  { id: 'excess', label: '相对超额%' },
  { id: 'drawdown', label: '动态回撤%' },
  { id: 'close', label: '收盘价' },
];

function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return hex;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return hex;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function getAssetKind(asset: StockCompareItem): AssetKind {
  if (asset.asset_type === 'index') return 'index';
  if (asset.asset_type === 'etf') return 'etf';
  return 'stock';
}

function getAssetBasePrice(asset: StockCompareItem): number | null {
  const closes = asset.close_series ?? [];
  for (let i = 0; i < closes.length; i++) {
    const c = closes[i];
    if (c != null && Number.isFinite(c) && c > 0) return c;
  }
  const opens = asset.open_series ?? [];
  for (let i = 0; i < opens.length; i++) {
    const o = opens[i];
    if (o != null && Number.isFinite(o) && o > 0) return o;
  }
  return null;
}

function getLineSeriesData(asset: StockCompareItem, metric: MultiKlineLineMetric): Array<number | null> {
  if (metric === 'pct_return') {
    return (
      asset.pct_return_series ??
      asset.nav_series.map((v) => (v == null ? null : Number((v - 100).toFixed(2))))
    );
  }
  if (metric === 'nav') return asset.nav_series;
  if (metric === 'excess') return asset.excess_series;
  if (metric === 'drawdown') return asset.drawdown_series ?? [];
  return asset.close_series ?? [];
}

function fmtCompactRightAxis(v: number, unit: string): string {
  if (!Number.isFinite(v)) return '';
  if (unit === 'yuan' || unit === 'shares') {
    const abs = Math.abs(v);
    if (abs >= 1e8) return `${(v / 1e8).toFixed(1)}亿`;
    if (abs >= 1e4) return `${(v / 1e4).toFixed(0)}万`;
    return v.toFixed(0);
  }
  if (unit === '%') return `${v.toFixed(1)}%`;
  if (unit === 'x') return `${v.toFixed(1)}x`;
  return v.toFixed(1);
}

interface GridKlineCellProps {
  asset: StockCompareItem;
  dates: string[];
  accentColor: string;
  isDark: boolean;
  gridOverlay: MultiKlineGridOverlay;
  syncGroup: string;
  activeIndex: number;
  isGridHovered: boolean;
  isHoveredCell: boolean;
  cellHeight: number;
  onHoverIndex: (sym: string, idx: number) => void;
  onEnterCell: (sym: string) => void;
  onLeaveCell: (sym: string) => void;
}

function GridKlineCell({
  asset,
  dates,
  accentColor,
  isDark,
  gridOverlay,
  syncGroup,
  activeIndex,
  isGridHovered,
  isHoveredCell,
  cellHeight,
  onHoverIndex,
  onEnterCell,
  onLeaveCell,
}: GridKlineCellProps) {
  const pal = useMemo(() => getProChartPalette(isDark), [isDark]);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);
  const kind = getAssetKind(asset);
  const precision = getAssetPricePrecision(kind, asset.symbol);

  const cellSeries = useMemo(() => {
    const n = dates.length;
    const opens = asset.open_series ?? [];
    const highs = asset.high_series ?? [];
    const lows = asset.low_series ?? [];
    const closes = asset.close_series ?? [];
    const amounts = asset.amount_series ?? [];
    const volumes = asset.volume_series ?? [];

    const ohlc: Array<[number, number, number, number] | null> = [];
    const amountBars: Array<{ value: number; itemStyle: { color: string } } | null> = [];
    const denseCloses: number[] = [];
    const denseIndexMap: number[] = [];

    for (let i = 0; i < n; i++) {
      const o = opens[i] ?? closes[i] ?? null;
      const c = closes[i] ?? null;
      const h = highs[i] ?? c ?? null;
      const l = lows[i] ?? c ?? null;
      if (o != null && c != null && h != null && l != null) {
        // ECharts candlestick order: [open, close, lowest, highest]
        ohlc.push([o, c, l, h]);
        denseCloses.push(c);
        denseIndexMap.push(i);
        const amt = amounts[i] ?? volumes[i] ?? null;
        if (amt != null && Number.isFinite(amt)) {
          amountBars.push({
            value: amt,
            itemStyle: { color: c >= o ? pal.upSoft : pal.downSoft },
          });
        } else {
          amountBars.push(null);
        }
      } else {
        ohlc.push(null);
        amountBars.push(null);
      }
    }

    const remap = (arr: Array<number | null>): Array<number | null> => {
      const out: Array<number | null> = new Array(n).fill(null);
      for (let k = 0; k < denseIndexMap.length; k++) {
        out[denseIndexMap[k]] = arr[k] ?? null;
      }
      return out;
    };

    const maSet = calcMaSet(denseCloses, [5, 10, 20]);
    const boll = calcBoll(denseCloses, 20, 2);

    return {
      ohlc,
      amountBars,
      ma5: remap(maSet[5] ?? []),
      ma10: remap(maSet[10] ?? []),
      ma20: remap(maSet[20] ?? []),
      bollMid: remap(boll.mid),
      bollUp: remap(boll.up),
      bollDn: remap(boll.dn),
    };
  }, [asset, dates.length, pal.upSoft, pal.downSoft]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !dates.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    chart.group = syncGroup;
    echarts.connect(syncGroup);
    chartRef.current = chart;

    const series: NonNullable<EChartsOption['series']> = [
      {
        id: 'kline',
        name: asset.name,
        type: 'candlestick',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: cellSeries.ohlc as never,
        itemStyle: {
          color: pal.up,
          color0: pal.down,
          borderColor: pal.up,
          borderColor0: pal.down,
        },
        markLine: {
          silent: true,
          symbol: ['none', 'none'],
          animation: false,
          data: [],
        },
      },
      {
        name: '成交额',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: cellSeries.amountBars as never,
      },
    ];

    if (gridOverlay === 'ma') {
      series.push(
        { name: 'MA5', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.ma5, showSymbol: false, lineStyle: { color: pal.maColors[0], width: 1 } },
        { name: 'MA10', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.ma10, showSymbol: false, lineStyle: { color: pal.maColors[1], width: 1 } },
        { name: 'MA20', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.ma20, showSymbol: false, lineStyle: { color: pal.maColors[2], width: 1 } },
      );
    } else if (gridOverlay === 'boll') {
      series.push(
        { name: 'MID', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.bollMid, showSymbol: false, lineStyle: { color: pal.maColors[0], width: 1 } },
        { name: 'UP', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.bollUp, showSymbol: false, lineStyle: { color: pal.maColors[1], width: 1, type: 'dashed' } },
        { name: 'DN', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: cellSeries.bollDn, showSymbol: false, lineStyle: { color: pal.maColors[2], width: 1, type: 'dashed' } },
      );
    }

    const option = createProEChartsOption(
      {
        animation: false,
        tooltip: {
          trigger: 'axis',
          axisPointer: {
            type: 'cross',
            lineStyle: { color: pal.crosshair, type: 'dashed', width: 1 },
            crossStyle: { color: pal.crosshair, type: 'dashed', width: 1 },
          },
          formatter: () => '',
          backgroundColor: 'transparent',
          borderWidth: 0,
          padding: 0,
          extraCssText: 'box-shadow:none;pointer-events:none;',
        },
        axisPointer: {
          link: [{ xAxisIndex: 'all' }],
          label: {
            backgroundColor: isDark ? '#1e293b' : '#334155',
            color: '#f8fafc',
            fontSize: 9.5,
            fontFamily: PRO_MONO_FONT,
          },
        },
        grid: [
          { left: 48, right: 12, top: 10, height: '64%' },
          { left: 48, right: 12, top: '78%', height: '14%' },
        ],
        dataZoom: [
          { type: 'inside', xAxisIndex: [0, 1], start: 0, end: 100 },
        ],
        xAxis: [
          {
            type: 'category',
            data: dates,
            gridIndex: 0,
            axisLine: { lineStyle: { color: pal.border } },
            axisLabel: { show: false },
            axisTick: { show: false },
          },
          {
            type: 'category',
            data: dates,
            gridIndex: 1,
            axisLine: { lineStyle: { color: pal.border } },
            axisLabel: {
              color: pal.textMuted,
              fontSize: 9.5,
              fontFamily: PRO_MONO_FONT,
              hideOverlap: true,
            },
          },
        ],
        yAxis: [
          {
            type: 'value',
            gridIndex: 0,
            scale: true,
            splitNumber: 3,
            splitLine: { lineStyle: { color: pal.gridLine } },
            axisLabel: {
              color: pal.textMuted,
              fontSize: 9.5,
              fontFamily: PRO_MONO_FONT,
              formatter: (v: number) => fmtPrice(v, precision),
            },
          },
          {
            type: 'value',
            gridIndex: 1,
            splitNumber: 1,
            splitLine: { show: false },
            axisLabel: {
              color: pal.textMuted,
              fontSize: 9,
              fontFamily: PRO_MONO_FONT,
              formatter: (v: number) => fmtAmountCompact(v),
            },
          },
        ],
        series,
      },
      { isDark, showCrosshair: true },
    );

    chart.setOption(option, true);

    chart.on('updateAxisPointer', (evt: unknown) => {
      const e = evt as { axesInfo?: Array<{ value?: number }> };
      const val = e.axesInfo?.[0]?.value;
      if (typeof val === 'number' && Number.isFinite(val)) {
        onHoverIndex(asset.symbol, val);
      }
    });

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0 && !chart.isDisposed()) {
              chart.resize();
            }
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, [asset.symbol, asset.name, dates, cellSeries, gridOverlay, isDark, pal, precision, syncGroup, onHoverIndex]);

  // Sync horizontal dashed price line on all non-hovered sibling cells (preserves dataZoom)
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || chart.isDisposed()) return;
    const closePrice =
      isGridHovered && !isHoveredCell && activeIndex >= 0 && activeIndex < dates.length
        ? asset.close_series?.[activeIndex] ?? null
        : null;
    const hasLine = closePrice != null && Number.isFinite(closePrice);
    chart.setOption(
      {
        series: [
          {
            id: 'kline',
            markLine: {
              silent: true,
              symbol: ['none', 'none'],
              animation: false,
              lineStyle: { color: pal.crosshair, type: 'dashed', width: 1 },
              label: {
                show: hasLine,
                position: 'insideEndTop',
                formatter: () => (hasLine ? fmtPrice(closePrice, precision) : ''),
                backgroundColor: isDark ? '#1e293b' : '#334155',
                color: '#f8fafc',
                fontSize: 9,
                fontFamily: PRO_MONO_FONT,
                padding: [1, 4],
                borderRadius: 2,
              },
              data: hasLine ? [{ yAxis: closePrice }] : [],
            },
          },
        ],
      },
      false,
    );
  }, [activeIndex, isGridHovered, isHoveredCell, dates.length, asset.close_series, pal.crosshair, isDark, precision]);

  const idx = activeIndex >= 0 && activeIndex < dates.length ? activeIndex : dates.length - 1;
  const o = idx >= 0 ? asset.open_series?.[idx] ?? null : null;
  const h = idx >= 0 ? asset.high_series?.[idx] ?? null : null;
  const l = idx >= 0 ? asset.low_series?.[idx] ?? null : null;
  const c = idx >= 0 ? asset.close_series?.[idx] ?? null : null;
  const pct = idx >= 0 ? asset.pct_return_series?.[idx] ?? null : null;
  const isUp = (c ?? 0) >= (o ?? c ?? 0);

  return (
    <div
      className="rounded-lg border overflow-hidden flex flex-col min-w-0"
      style={{ borderColor: pal.border, background: pal.bg }}
      data-testid={`multi-kline-grid-cell-${asset.code6}`}
      onMouseEnter={() => onEnterCell(asset.symbol)}
      onMouseLeave={() => onLeaveCell(asset.symbol)}
    >
      {/* Compact synced OHLC header */}
      <div
        className="px-2 py-1 border-b flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[10.5px]"
        style={{
          borderColor: pal.border,
          background: pal.surface,
          fontFamily: PRO_MONO_FONT,
          fontVariantNumeric: 'tabular-nums',
        }}
      >
        <div className="inline-flex items-center gap-1.5 min-w-0">
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ background: accentColor }}
          />
          <strong className="truncate font-sans text-[11px]" style={{ color: pal.textPrimary }}>
            {asset.name}
          </strong>
          <span className="text-[10px]" style={{ color: pal.textMuted }}>
            {asset.code6}
          </span>
        </div>
        <div
          className="inline-flex flex-wrap items-center gap-x-1.5 text-[10px]"
          data-testid={`multi-kline-grid-ohlc-${asset.code6}`}
        >
          <span style={{ color: pal.textMuted }}>{idx >= 0 ? dates[idx] : '--'}</span>
          <span style={{ color: pal.textPrimary }}>开{fmtPrice(o, precision)}</span>
          <span style={{ color: pal.up }}>高{fmtPrice(h, precision)}</span>
          <span style={{ color: pal.down }}>低{fmtPrice(l, precision)}</span>
          <strong style={{ color: isUp ? pal.up : pal.down }}>收{fmtPrice(c, precision)}</strong>
          <strong style={{ color: (pct ?? 0) >= 0 ? pal.up : pal.down }}>
            {fmtSignedPct(pct)}
          </strong>
        </div>
      </div>

      <div
        ref={hostRef}
        className="w-full"
        style={{ height: cellHeight }}
        data-testid={`multi-kline-grid-svg-${asset.code6}`}
      />
    </div>
  );
}

export default function ProMultiKlineCompare({
  data,
  symbols,
  visibleSet,
  isDark,
  defaultViewMode = 'overlay_kline',
  lineMetric: controlledLineMetric,
  onLineMetricChange,
  logScale = false,
  hoveredSymbol = null,
  syncGroup,
  pinnedOverlayMetric = null,
  activeMacroAnchors = [],
  title,
  height = 420,
  loading = false,
  testId = 'pro-multi-kline-compare',
}: ProMultiKlineCompareProps) {
  const pal = useMemo(() => getProChartPalette(isDark), [isDark]);
  const reactId = useId();
  const effectiveSyncGroup = syncGroup || `pro-multi-kline-${reactId}`;

  const [viewMode, setViewMode] = useState<MultiKlineViewMode>(defaultViewMode);
  const [overlayAxisMode, setOverlayAxisMode] =
    useState<MultiKlineOverlayAxisMode>('normalized_pct');
  const [internalLineMetric, setInternalLineMetric] =
    useState<MultiKlineLineMetric>('pct_return');
  const [gridOverlay, setGridOverlay] = useState<MultiKlineGridOverlay>('ma');
  const [focusedSymbol, setFocusedSymbol] = useState<string | null>(null);
  const [hoverIndex, setHoverIndex] = useState<number>(-1);
  const [hoveredGridSymbol, setHoveredGridSymbol] = useState<string | null>(null);

  const handleGridHoverIndex = useCallback((sym: string, idx: number) => {
    setHoverIndex(idx);
    setHoveredGridSymbol((prev) => prev ?? sym);
  }, []);

  const handleGridEnterCell = useCallback((sym: string) => {
    setHoveredGridSymbol(sym);
  }, []);

  const handleGridLeaveCell = useCallback((sym: string) => {
    setHoveredGridSymbol((prev) => (prev === sym ? null : prev));
  }, []);

  const lineMetric = controlledLineMetric ?? internalLineMetric;
  const setLineMetric = useCallback(
    (next: MultiKlineLineMetric) => {
      setInternalLineMetric(next);
      onLineMetricChange?.(next);
    },
    [onLineMetricChange],
  );

  const singleHostRef = useRef<HTMLDivElement | null>(null);
  const singleChartRef = useRef<ECharts | null>(null);

  const allAssets = data?.assets ?? data?.stocks ?? [];
  const visibleAssets = useMemo(() => {
    if (!visibleSet) return allAssets;
    return allAssets.filter((a) => visibleSet.has(a.symbol));
  }, [allAssets, visibleSet]);

  const colorMap = useMemo(() => {
    const map = new Map<string, string>();
    const ordered = symbols && symbols.length > 0 ? symbols : allAssets.map((a) => a.symbol);
    ordered.forEach((sym, idx) => {
      map.set(sym, MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length]);
    });
    allAssets.forEach((a, idx) => {
      if (!map.has(a.symbol)) {
        map.set(a.symbol, MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length]);
      }
    });
    return map;
  }, [symbols, allAssets]);

  const dates = data?.dates ?? [];
  const effectiveFocus = hoveredSymbol || focusedSymbol;

  useEffect(() => {
    setHoverIndex(-1);
  }, [dates.length, data?.freq, data?.start_date, data?.end_date]);

  const activeIndex = hoverIndex >= 0 && hoverIndex < dates.length ? hoverIndex : dates.length - 1;

  const hasRightAxis =
    viewMode === 'classic_line' &&
    (Boolean(pinnedOverlayMetric) || activeMacroAnchors.length > 0);

  // Render Mode A (overlay_kline) or Mode C (classic_line) on single ECharts SVG instance
  useEffect(() => {
    const host = singleHostRef.current;
    if (viewMode === 'grid_kline' || !host || !data || !dates.length || !visibleAssets.length) {
      return undefined;
    }

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    chart.group = effectiveSyncGroup;
    echarts.connect(effectiveSyncGroup);
    singleChartRef.current = chart;

    const series: NonNullable<EChartsOption['series']> = [];
    const yAxes: NonNullable<EChartsOption['yAxis']> = [];

    if (viewMode === 'overlay_kline') {
      if (overlayAxisMode === 'normalized_pct') {
        yAxes.push({
          type: 'value',
          scale: true,
          splitLine: { lineStyle: { color: pal.gridLine } },
          axisLabel: {
            color: pal.textMuted,
            fontSize: 10,
            fontFamily: PRO_MONO_FONT,
            formatter: '{value}%',
          },
        });
      } else {
        // Independent hidden multi-Y-axis shape stretch
        visibleAssets.forEach((a, idx) => {
          yAxes.push({
            type: 'value',
            scale: true,
            show: idx === 0,
            splitLine: { show: idx === 0, lineStyle: { color: pal.gridLine } },
            axisLabel:
              idx === 0
                ? {
                    color: pal.textMuted,
                    fontSize: 10,
                    fontFamily: PRO_MONO_FONT,
                    formatter: (v: number) =>
                      fmtPrice(v, getAssetPricePrecision(getAssetKind(a), a.symbol)),
                  }
                : { show: false },
          });
        });
      }

      visibleAssets.forEach((a, idx) => {
        const baseColor = colorMap.get(a.symbol) || MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length];
        const isDimmed = Boolean(effectiveFocus && effectiveFocus !== a.symbol);
        const isHighlighted = Boolean(effectiveFocus && effectiveFocus === a.symbol);
        const basePx = getAssetBasePrice(a);
        const opens = a.open_series ?? [];
        const highs = a.high_series ?? [];
        const lows = a.low_series ?? [];
        const closes = a.close_series ?? [];

        const candleData: Array<[number, number, number, number] | null> = dates.map((_d, i) => {
          const o = opens[i] ?? closes[i] ?? null;
          const c = closes[i] ?? null;
          const h = highs[i] ?? c ?? null;
          const l = lows[i] ?? c ?? null;
          if (o == null || c == null || h == null || l == null) return null;
          if (overlayAxisMode === 'normalized_pct') {
            if (!basePx || basePx <= 0) return null;
            return [
              Number((((o / basePx) - 1) * 100).toFixed(2)),
              Number((((c / basePx) - 1) * 100).toFixed(2)),
              Number((((l / basePx) - 1) * 100).toFixed(2)),
              Number((((h / basePx) - 1) * 100).toFixed(2)),
            ];
          }
          return [o, c, l, h];
        });

        series.push({
          name: `${a.name} (${a.code6})`,
          type: 'candlestick',
          yAxisIndex: overlayAxisMode === 'normalized_pct' ? 0 : idx,
          data: candleData as never,
          barMaxWidth: Math.max(4, Math.min(12, Math.floor(28 / Math.max(1, visibleAssets.length)))),
          itemStyle: {
            // Anti-clash: hollow bright border for up candles, translucent solid fill for down candles
            color: 'transparent',
            color0: hexToRgba(baseColor, isDimmed ? 0.12 : isHighlighted ? 0.72 : 0.54),
            borderColor: hexToRgba(baseColor, isDimmed ? 0.18 : 1),
            borderColor0: hexToRgba(baseColor, isDimmed ? 0.2 : 0.95),
            borderWidth: isHighlighted ? 2.1 : 1.35,
          },
          markLine:
            idx === 0 && overlayAxisMode === 'normalized_pct'
              ? {
                  silent: true,
                  symbol: ['none', 'none'],
                  data: [
                    {
                      yAxis: 0,
                      lineStyle: { color: pal.zeroLine, type: 'dashed', width: 1 },
                      label: {
                        show: true,
                        position: 'insideStartTop',
                        formatter: '0.00% 起跑线',
                        color: pal.textMuted,
                        fontSize: 9.5,
                        fontFamily: PRO_MONO_FONT,
                      },
                    },
                  ],
                }
              : undefined,
        });
      });
    } else {
      // Mode C: Classic Multi-Line
      const leftFormatter =
        lineMetric === 'pct_return' || lineMetric === 'excess' || lineMetric === 'drawdown'
          ? '{value}%'
          : '{value}';

      yAxes.push({
        type: logScale && (lineMetric === 'close' || lineMetric === 'nav') ? 'log' : 'value',
        scale: true,
        splitLine: { lineStyle: { color: pal.gridLine } },
        axisLabel: {
          color: pal.textMuted,
          fontSize: 10,
          fontFamily: PRO_MONO_FONT,
          formatter: leftFormatter,
        },
      });

      if (hasRightAxis) {
        const rightUnit = pinnedOverlayMetric?.unit || activeMacroAnchors[0]?.unit || '';
        yAxes.push({
          type: 'value',
          scale: true,
          splitLine: { show: false },
          axisLabel: {
            color: pal.textMuted,
            fontSize: 10,
            fontFamily: PRO_MONO_FONT,
            formatter: (val: number) => fmtCompactRightAxis(val, rightUnit),
          },
        });
      }

      visibleAssets.forEach((a, idx) => {
        const color = colorMap.get(a.symbol) || MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length];
        const isDimmed = Boolean(effectiveFocus && effectiveFocus !== a.symbol);
        const isHighlighted = Boolean(effectiveFocus && effectiveFocus === a.symbol);
        series.push({
          name: `${a.name} (${a.code6})`,
          type: 'line',
          yAxisIndex: 0,
          data: getLineSeriesData(a, lineMetric),
          showSymbol: false,
          smooth: false,
          lineStyle: {
            color: hexToRgba(color, isDimmed ? 0.2 : 1),
            width: isHighlighted ? 3 : 2,
          },
          itemStyle: { color },
        });
      });

      if (
        data.benchmark !== 'none' &&
        !data.benchmark_is_member &&
        (lineMetric === 'pct_return' || lineMetric === 'nav')
      ) {
        const benchData =
          lineMetric === 'pct_return'
            ? data.benchmark_pct_return ??
              data.benchmark_nav.map((v) => (v == null ? null : Number((v - 100).toFixed(2))))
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
    }

    const option = createProEChartsOption(
      {
        animation: false,
        tooltip:
          viewMode === 'overlay_kline'
            ? {
                trigger: 'axis',
                axisPointer: {
                  type: 'cross',
                  lineStyle: { color: pal.crosshair, type: 'dashed', width: 1 },
                  crossStyle: { color: pal.crosshair, type: 'dashed', width: 1 },
                },
                formatter: () => '', // Zero-occlusion: top HUD shows real OHLC + %
                backgroundColor: 'transparent',
                borderWidth: 0,
                padding: 0,
                extraCssText: 'box-shadow:none;pointer-events:none;',
              }
            : undefined,
        grid: {
          left: 56,
          right: hasRightAxis ? 62 : 22,
          top: 18,
          bottom: 42,
        },
        xAxis: {
          type: 'category',
          data: dates,
          axisLine: { lineStyle: { color: pal.border } },
          axisLabel: { color: pal.textMuted, fontSize: 10, fontFamily: PRO_MONO_FONT },
        },
        yAxis: yAxes,
        series,
      },
      { isDark, enableZoom: true, showCrosshair: true },
    );

    chart.setOption(option, true);

    chart.on('updateAxisPointer', (evt: unknown) => {
      const e = evt as { axesInfo?: Array<{ value?: number }> };
      const val = e.axesInfo?.[0]?.value;
      if (typeof val === 'number' && Number.isFinite(val)) {
        setHoverIndex(val);
      }
    });

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0 && !chart.isDisposed()) {
              chart.resize();
            }
          });
    ro?.observe(host);

    return () => {
      ro?.disconnect();
      chart.dispose();
      singleChartRef.current = null;
    };
  }, [
    viewMode,
    overlayAxisMode,
    lineMetric,
    logScale,
    data,
    dates,
    visibleAssets,
    colorMap,
    effectiveFocus,
    effectiveSyncGroup,
    isDark,
    pal,
    hasRightAxis,
    pinnedOverlayMetric,
    activeMacroAnchors,
  ]);

  const gridColsClass =
    visibleAssets.length <= 4
      ? 'grid-cols-1 md:grid-cols-2'
      : 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3';
  const gridCellHeight = visibleAssets.length <= 4 ? 230 : 190;

  const pillCls =
    'px-2 py-0.5 rounded text-[11px] font-semibold transition-colors cursor-pointer select-none border inline-flex items-center gap-1';

  const pillStyle = (active: boolean) => ({
    background: active
      ? isDark
        ? 'rgba(56, 189, 248, 0.22)'
        : 'rgba(2, 132, 199, 0.14)'
      : 'transparent',
    borderColor: active ? pal.accent : 'transparent',
    color: active ? pal.accent : pal.textMuted,
  });

  const resolvedTitle =
    title ||
    (viewMode === 'overlay_kline'
      ? `同屏叠加 K 线（${overlayAxisMode === 'normalized_pct' ? '起点归一化 %' : '独立轴形态拉伸'} · ${visibleAssets.length} 标的）`
      : viewMode === 'grid_kline'
        ? `多宫格同步 K 线（${visibleAssets.length <= 4 ? '2×2 四宫格' : '3×3 九宫格'} · ${visibleAssets.length} 标的）`
        : `经典多线对比（${LINE_METRIC_LABELS.find((m) => m.id === lineMetric)?.label ?? '累计涨跌%'}）`);

  return (
    <ProChartFrame
      title={resolvedTitle}
      subtitle={
        dates.length > 0
          ? `${dates[0]} ~ ${dates[dates.length - 1]} · ${dates.length} 根 · ${data?.freq || '1d'}`
          : undefined
      }
      exportFilename={`multi_kline_${viewMode}`}
      getEChartsInstance={viewMode !== 'grid_kline' ? () => singleChartRef.current : undefined}
      onResetView={() => {
        const inst = singleChartRef.current;
        if (inst && !inst.isDisposed()) {
          inst.dispatchAction({ type: 'dataZoom', start: 0, end: 100 });
        }
      }}
      testId={testId}
    >
      {({ isFullscreen }) => {
        const effHeight = isFullscreen
          ? Math.max(540, typeof window !== 'undefined' ? window.innerHeight - 170 : 660)
          : height;

        return (
          <div className="flex flex-col w-full" style={{ background: pal.bg }}>
            {/* Top Toolbar: 3 View Modes + Sub-controls */}
            <div
              className="px-2.5 py-1.5 border-b flex flex-wrap items-center justify-between gap-2"
              style={{ borderColor: pal.border, background: pal.surface }}
              data-testid="multi-kline-toolbar"
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <div
                  className="inline-flex items-center rounded-md p-0.5 border"
                  style={{ borderColor: pal.border, background: pal.bg }}
                  role="group"
                  aria-label="多标的视图模式"
                >
                  <button
                    type="button"
                    onClick={() => setViewMode('overlay_kline')}
                    className={pillCls}
                    style={pillStyle(viewMode === 'overlay_kline')}
                    data-testid="multi-kline-mode-overlay"
                  >
                    <Layers className="w-3 h-3" />
                    <span>同屏叠加 K 线</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('grid_kline')}
                    className={pillCls}
                    style={pillStyle(viewMode === 'grid_kline')}
                    data-testid="multi-kline-mode-grid"
                  >
                    <Grid2x2 className="w-3 h-3" />
                    <span>多宫格 K 线</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('classic_line')}
                    className={pillCls}
                    style={pillStyle(viewMode === 'classic_line')}
                    data-testid="multi-kline-mode-line"
                  >
                    <TrendingUp className="w-3 h-3" />
                    <span>经典折线</span>
                  </button>
                </div>

                {/* Mode A sub-toggle: Smart Normalized % vs Independent Multi-Axis */}
                {viewMode === 'overlay_kline' && (
                  <div
                    className="inline-flex items-center rounded-md p-0.5 border"
                    style={{ borderColor: pal.border, background: pal.bg }}
                    role="group"
                    aria-label="叠加K线Y轴模式"
                  >
                    <button
                      type="button"
                      onClick={() => setOverlayAxisMode('normalized_pct')}
                      className={pillCls}
                      style={pillStyle(overlayAxisMode === 'normalized_pct')}
                      data-testid="multi-kline-axis-normalized"
                    >
                      起点归一化 %
                    </button>
                    <button
                      type="button"
                      onClick={() => setOverlayAxisMode('independent_axes')}
                      className={pillCls}
                      style={pillStyle(overlayAxisMode === 'independent_axes')}
                      data-testid="multi-kline-axis-independent"
                    >
                      独立轴形态拉伸
                    </button>
                  </div>
                )}

                {/* Mode B sub-toggle: Global MA / BOLL / None */}
                {viewMode === 'grid_kline' && (
                  <div
                    className="inline-flex items-center rounded-md p-0.5 border"
                    style={{ borderColor: pal.border, background: pal.bg }}
                    role="group"
                    aria-label="多宫格均线开关"
                  >
                    {(
                      [
                        { id: 'ma', label: 'MA(5/10/20)' },
                        { id: 'boll', label: 'BOLL' },
                        { id: 'none', label: '裸K' },
                      ] as const
                    ).map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setGridOverlay(opt.id)}
                        className={pillCls}
                        style={pillStyle(gridOverlay === opt.id)}
                        data-testid={`multi-kline-grid-overlay-${opt.id}`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                )}

                {/* Mode C sub-toggle: Classic Line Metric */}
                {viewMode === 'classic_line' && (
                  <div
                    className="inline-flex flex-wrap items-center rounded-md p-0.5 border"
                    style={{ borderColor: pal.border, background: pal.bg }}
                    role="group"
                    aria-label="经典折线口径"
                  >
                    {LINE_METRIC_LABELS.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setLineMetric(m.id)}
                        className={pillCls}
                        style={pillStyle(lineMetric === m.id)}
                        data-testid={`multi-kline-line-${m.id}`}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {viewMode === 'overlay_kline' && (
                <span className="text-[10.5px]" style={{ color: pal.textMuted }}>
                  阳线空心亮边 / 阴线实心半透明 · 点击或悬停标的聚焦高亮
                </span>
              )}
              {viewMode === 'grid_kline' && (
                <span className="text-[10.5px]" style={{ color: pal.textMuted }}>
                  全宫格十字准星 &amp; 缩放实时联动 · 当前日期：{activeIndex >= 0 ? dates[activeIndex] : '--'}
                </span>
              )}
            </div>

            {/* Interactive Focus Legend + Zero-Occlusion Real OHLC HUD (Mode A & Mode C) */}
            {viewMode !== 'grid_kline' && visibleAssets.length > 0 && dates.length > 0 && (
              <div
                className="px-2.5 py-1.5 border-b flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[10.5px]"
                style={{
                  borderColor: pal.border,
                  background: pal.bg,
                  fontFamily: PRO_MONO_FONT,
                  fontVariantNumeric: 'tabular-nums',
                }}
                data-testid="multi-kline-hud"
              >
                <span className="font-semibold" style={{ color: pal.textMuted }}>
                  {activeIndex >= 0 ? dates[activeIndex] : '--'}
                </span>
                {visibleAssets.map((a, idx) => {
                  const color =
                    colorMap.get(a.symbol) || MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length];
                  const prec = getAssetPricePrecision(getAssetKind(a), a.symbol);
                  const o = activeIndex >= 0 ? a.open_series?.[activeIndex] ?? null : null;
                  const h = activeIndex >= 0 ? a.high_series?.[activeIndex] ?? null : null;
                  const l = activeIndex >= 0 ? a.low_series?.[activeIndex] ?? null : null;
                  const c = activeIndex >= 0 ? a.close_series?.[activeIndex] ?? null : null;
                  const pct = activeIndex >= 0 ? a.pct_return_series?.[activeIndex] ?? null : null;
                  const isFocused = focusedSymbol === a.symbol;
                  const isDimmed = Boolean(effectiveFocus && effectiveFocus !== a.symbol);
                  return (
                    <button
                      key={a.symbol}
                      type="button"
                      onClick={() =>
                        setFocusedSymbol((prev) => (prev === a.symbol ? null : a.symbol))
                      }
                      onMouseEnter={() => setFocusedSymbol(a.symbol)}
                      onMouseLeave={() => setFocusedSymbol(null)}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border cursor-pointer transition-opacity"
                      style={{
                        borderColor: isFocused ? color : pal.border,
                        background: isFocused ? hexToRgba(color, 0.14) : 'transparent',
                        opacity: isDimmed ? 0.45 : 1,
                      }}
                      data-testid={`multi-kline-hud-item-${a.code6}`}
                    >
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{ background: color }}
                      />
                      <span className="font-sans font-semibold" style={{ color: pal.textPrimary }}>
                        {a.name}
                      </span>
                      {viewMode === 'overlay_kline' && (
                        <span style={{ color: pal.textMuted }}>
                          O{fmtPrice(o, prec)} H{fmtPrice(h, prec)} L{fmtPrice(l, prec)} C
                          {fmtPrice(c, prec)}
                        </span>
                      )}
                      <strong style={{ color: (pct ?? 0) >= 0 ? pal.up : pal.down }}>
                        {fmtSignedPct(pct)}
                      </strong>
                    </button>
                  );
                })}
              </div>
            )}

            {/* Main Canvas Area (distinct keys prevent React from reusing ECharts host DOM across mode switches) */}
            {loading && !dates.length ? (
              <div
                key="multi-kline-loading"
                className="w-full flex items-center justify-center text-xs"
                style={{ height: effHeight, color: pal.textMuted }}
              >
                正在加载多标的 K 线对比数据…
              </div>
            ) : !dates.length || !visibleAssets.length ? (
              <div
                key="multi-kline-empty"
                className="w-full flex items-center justify-center text-xs"
                style={{ height: effHeight, color: pal.textMuted }}
              >
                暂无可对比的 K 线数据
              </div>
            ) : viewMode === 'grid_kline' ? (
              <div
                key="multi-kline-grid"
                className={`p-2.5 grid gap-2.5 ${gridColsClass}`}
                data-testid="multi-kline-grid-container"
                onMouseLeave={() => setHoveredGridSymbol(null)}
              >
                {visibleAssets.map((a, idx) => (
                  <GridKlineCell
                    key={a.symbol}
                    asset={a}
                    dates={dates}
                    accentColor={
                      colorMap.get(a.symbol) || MULTI_KLINE_PALETTE[idx % MULTI_KLINE_PALETTE.length]
                    }
                    isDark={isDark}
                    gridOverlay={gridOverlay}
                    syncGroup={effectiveSyncGroup}
                    activeIndex={activeIndex}
                    isGridHovered={hoveredGridSymbol !== null}
                    isHoveredCell={hoveredGridSymbol === a.symbol}
                    cellHeight={isFullscreen ? Math.max(240, gridCellHeight + 40) : gridCellHeight}
                    onHoverIndex={handleGridHoverIndex}
                    onEnterCell={handleGridEnterCell}
                    onLeaveCell={handleGridLeaveCell}
                  />
                ))}
              </div>
            ) : (
              <div
                key="multi-kline-single"
                ref={singleHostRef}
                className="w-full"
                style={{ height: effHeight }}
                data-testid="multi-kline-svg-chart"
              />
            )}
          </div>
        );
      }}
    </ProChartFrame>
  );
}
