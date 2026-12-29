/**
 * ProKlineCanvas — Lightweight-Charts v5.4 Native Multi-Pane 60fps Engine (SOP Wave 2 · Package V4).
 *
 * Features:
 * - Pane 0: Candlestick (solid/hollow up, qfq/hfq/raw, linear/log, magnet/normal crosshair),
 *   configurable MA / BOLL / VWAP overlays, visible-range High/Low SVG callout flags,
 *   proprietary research price anchor lines, PIT event markers, persistent drawings (hline /
 *   trendline / price_note), Shift+Drag range measurement box, and pixel-aligned ChipProfileStrip.
 * - Pane 1..N (unlimited simultaneous linked sub-panes): Volume+MA5/10, MACD, KDJ, RSI,
 *   Main/Mega Capital Flow (stocks), ETF Passive Flow (stocks), Macro Reference Anchor.
 * - Zero-occlusion dynamic colored HUD strips pinned to the top-left of every pane.
 */
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  createChart,
  createSeriesMarkers,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type LineData,
  type LogicalRange,
  type SeriesMarker,
  type Time,
} from 'lightweight-charts';
import type { ChartOverlayEventItem, StockChartOverlaysData } from '../../../api/stocks';
import type { ChartDrawingItem, ChartDrawingType } from '../../../api/workspace';
import { computeChipDistribution, type ChipDistributionResult } from '../../../utils/chipDistribution';
import ChipProfileStrip from '../ChipProfileStrip';
import {
  fmtAmountCompact,
  fmtPrice,
  fmtSignedFlow,
  fmtSignedPct,
  fmtTurnoverPct,
  type AssetKind,
} from './chartFormatters';
import { getProChartPalette, PRO_MONO_FONT } from './chartTheme';
import { calcBoll, calcKdj, calcMacd, calcMaSet, calcRsi, calcVolMa, calcVwap } from './indicators';

export type ProMainOverlayMode = 'ma' | 'boll' | 'vwap' | 'none';
export type ProSubPaneId =
  | 'volume'
  | 'macd'
  | 'kdj'
  | 'rsi'
  | 'main_flow'
  | 'etf_flow'
  | 'macro_anchor';
export type ProActiveTool = 'none' | 'measure' | ChartDrawingType;

export interface ProKlineBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  amount: number;
  raw_close?: number | null;
  hfq_factor?: number | null;
  main_net_amount?: number | null;
  mega_net_amount?: number | null;
  main_net_ratio?: number | null;
  turnover_rate_pct?: number | null;
  etf_passive_flow?: number | null;
  macro_overlay_value?: number | null;
}

export interface ProResearchOverlayToggles {
  showChipAvgCost: boolean;
  showPeMedian: boolean;
  showUserAnchors: boolean;
  eventCategories: Record<string, boolean>;
}

export interface RangeMeasureResult {
  startDate: string;
  endDate: string;
  tradingDays: number;
  startClose: number;
  endClose: number;
  pctReturn: number;
  amplitudePct: number;
  highPrice: number;
  lowPrice: number;
  avgPrice: number;
  totalAmountYuan: number;
  totalTurnoverPct: number | null;
  cumMainNetYuan: number | null;
  cumEtfPassiveYuan: number | null;
  chipProfitStartPct: number | null;
  chipProfitEndPct: number | null;
}

export interface ProKlineCanvasHandle {
  resetView: () => void;
  zoomIn: () => void;
  zoomOut: () => void;
  stepCrosshair: (delta: -1 | 1) => void;
  jumpToEdge: (edge: 'start' | 'end') => void;
  takeScreenshotPng: (filename: string) => void;
}

export interface ProKlineCanvasProps {
  bars: ProKlineBar[];
  assetType: AssetKind;
  precision: 2 | 3;
  isDark: boolean;
  height: number;
  mainOverlay: ProMainOverlayMode;
  maPeriods: number[];
  subPanes: ProSubPaneId[];
  hollowUpCandles: boolean;
  logScale: boolean;
  magnetCrosshair: boolean;
  showChipProfile: boolean;
  showMiniTooltip: boolean;
  activeTool: ProActiveTool;
  drawings: ChartDrawingItem[];
  overlays: StockChartOverlaysData | null;
  overlayToggles: ProResearchOverlayToggles;
  macroOverlayLabel?: string;
  /** Number of latest bars shown initially when fitContentOnLoad is false (default 240) */
  defaultVisibleBars?: number;
  /** When true, fit the entire loaded range across the canvas immediately */
  fitContentOnLoad?: boolean;
  onCreateDrawing: (
    type: ChartDrawingType,
    points: Array<{ time?: string; price: number }>,
    defaultLabel?: string,
  ) => void;
  onSelectEvent?: (event: ChartOverlayEventItem, anchorX: number, anchorY: number) => void;
  onRangeMeasureChange?: (result: RangeMeasureResult | null) => void;
  onBarDoubleClick?: (bar: ProKlineBar) => void;
}

interface VisibleExtremum {
  high: { price: number; x: number; y: number } | null;
  low: { price: number; x: number; y: number } | null;
}

interface MeasureDragState {
  startIdx: number;
  endIdx: number;
  startX: number;
  startY: number;
  endX: number;
  endY: number;
}

function toChartTime(t: string): Time {
  if (/^\d{4}-\d{2}-\d{2}$/.test(t)) {
    return t as Time;
  }
  const iso = t.includes('T') ? t : t.replace(' ', 'T');
  const ms = Date.parse(iso.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}+08:00`);
  return Math.floor((Number.isFinite(ms) ? ms : Date.now()) / 1000) as Time;
}

function toLineStyle(style?: string): LineStyle {
  if (style === 'dashed') return LineStyle.Dashed;
  if (style === 'dotted') return LineStyle.Dotted;
  return LineStyle.Solid;
}

const KLINE_SUB_PANE_TARGET_PX = 110;
const KLINE_MAIN_MIN_PX = 240;

function calcPaneHeights(totalHeight: number, subCount: number): number[] {
  if (subCount <= 0) return [totalHeight];
  const idealSubTotal = subCount * KLINE_SUB_PANE_TARGET_PX;
  let mainH: number;
  let eachSub: number;
  if (totalHeight - idealSubTotal >= KLINE_MAIN_MIN_PX) {
    mainH = totalHeight - idealSubTotal;
    eachSub = KLINE_SUB_PANE_TARGET_PX;
  } else {
    mainH = Math.max(180, Math.round(totalHeight * 0.48));
    eachSub = Math.max(60, Math.floor((totalHeight - mainH) / subCount));
  }
  const heights = [mainH];
  for (let i = 0; i < subCount; i++) {
    heights.push(
      i === subCount - 1 ? Math.max(60, totalHeight - mainH - eachSub * (subCount - 1)) : eachSub,
    );
  }
  return heights;
}

const ProKlineCanvas = forwardRef<ProKlineCanvasHandle, ProKlineCanvasProps>(function ProKlineCanvas(
  {
    bars,
    assetType,
    precision,
    isDark,
    height,
    mainOverlay,
    maPeriods,
    subPanes,
    hollowUpCandles,
    logScale,
    magnetCrosshair,
    showChipProfile,
    showMiniTooltip,
    activeTool,
    drawings,
    overlays,
    overlayToggles,
    macroOverlayLabel = '宏观锚',
    defaultVisibleBars = 240,
    fitContentOnLoad = false,
    onCreateDrawing,
    onSelectEvent,
    onRangeMeasureChange,
    onBarDoubleClick,
  },
  ref,
) {
  const pal = useMemo(() => getProChartPalette(isDark), [isDark]);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);

  const [activeIndex, setActiveIndex] = useState<number>(-1);
  const [scaleVersion, setScaleVersion] = useState<number>(0);
  const [paneHeights, setPaneHeights] = useState<number[]>(() =>
    calcPaneHeights(height, subPanes.length),
  );
  const [extrema, setExtrema] = useState<VisibleExtremum>({ high: null, low: null });
  const [hoverPoint, setHoverPoint] = useState<{ x: number; y: number } | null>(null);
  const [trendFirstPt, setTrendFirstPt] = useState<{ time: string; price: number } | null>(null);
  const [measureDrag, setMeasureDrag] = useState<MeasureDragState | null>(null);
  const isDraggingMeasureRef = useRef(false);

  const effectiveSubPanes = useMemo(() => Array.from(new Set(subPanes)), [subPanes]);

  useEffect(() => {
    setPaneHeights(calcPaneHeights(height, effectiveSubPanes.length));
  }, [height, effectiveSubPanes.length]);

  // Pre-compute technical indicators deterministically
  const indicators = useMemo(() => {
    const closes = bars.map((b) => b.close);
    const highs = bars.map((b) => b.high);
    const lows = bars.map((b) => b.low);
    const amounts = bars.map((b) => (b.amount > 0 ? b.amount : b.volume));
    return {
      ma: calcMaSet(closes, maPeriods),
      boll: calcBoll(closes, 20, 2),
      vwap: calcVwap(bars),
      volMa: calcVolMa(amounts, [5, 10]),
      macd: calcMacd(closes, 12, 26, 9),
      kdj: calcKdj(highs, lows, closes, 9, 3, 3),
      rsi: calcRsi(closes, [6, 12, 24]),
    };
  }, [bars, maPeriods]);

  const timeToIndex = useMemo(() => {
    const map = new Map<string, number>();
    bars.forEach((b, idx) => {
      map.set(String(toChartTime(b.time)), idx);
      map.set(b.time, idx);
    });
    return map;
  }, [bars]);

  const effectiveIndex = useMemo(() => {
    if (!bars.length) return -1;
    if (activeIndex >= 0 && activeIndex < bars.length) return activeIndex;
    return bars.length - 1;
  }, [bars.length, activeIndex]);

  const activeBar = effectiveIndex >= 0 ? bars[effectiveIndex] : null;
  const prevBar = effectiveIndex > 0 ? bars[effectiveIndex - 1] : null;

  // Chip distribution for current activeIndex (daily/weekly/monthly stock bars)
  const chipInputBars = useMemo(
    () =>
      bars.map((b) => ({
        date: b.time.slice(0, 10),
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: b.volume,
        amount: b.amount,
      })),
    [bars],
  );

  const chipDistribution: ChipDistributionResult | null = useMemo(() => {
    if (!showChipProfile || assetType !== 'stock' || effectiveIndex < 0 || !chipInputBars.length) {
      return null;
    }
    return computeChipDistribution(chipInputBars, effectiveIndex);
  }, [showChipProfile, assetType, effectiveIndex, chipInputBars]);

  // Visible-range High/Low calculation
  const recomputeOverlayGeometry = useCallback(() => {
    const chart = chartRef.current;
    const series = candleSeriesRef.current;
    if (!chart || !series || !bars.length) {
      setExtrema({ high: null, low: null });
      return;
    }
    const panes = chart.panes();
    if (panes.length > 0) {
      const hs = panes.map((p) => p.getHeight());
      if (hs.every((h) => h > 0)) {
        setPaneHeights(hs);
      }
    }

    const range: LogicalRange | null = chart.timeScale().getVisibleLogicalRange();
    if (!range) {
      setExtrema({ high: null, low: null });
      return;
    }
    const fromIdx = Math.max(0, Math.floor(range.from));
    const toIdx = Math.min(bars.length - 1, Math.ceil(range.to));
    if (fromIdx > toIdx) {
      setExtrema({ high: null, low: null });
      return;
    }

    let hiIdx = fromIdx;
    let loIdx = fromIdx;
    for (let i = fromIdx + 1; i <= toIdx; i++) {
      if (bars[i].high > bars[hiIdx].high) hiIdx = i;
      if (bars[i].low < bars[loIdx].low) loIdx = i;
    }

    const hiX = chart.timeScale().timeToCoordinate(toChartTime(bars[hiIdx].time));
    const hiY = series.priceToCoordinate(bars[hiIdx].high);
    const loX = chart.timeScale().timeToCoordinate(toChartTime(bars[loIdx].time));
    const loY = series.priceToCoordinate(bars[loIdx].low);

    setExtrema({
      high:
        hiX != null && hiY != null
          ? { price: bars[hiIdx].high, x: Number(hiX), y: Number(hiY) }
          : null,
      low:
        loX != null && loY != null
          ? { price: bars[loIdx].low, x: Number(loX), y: Number(loY) }
          : null,
    });
    setScaleVersion((v) => v + 1);
  }, [bars]);

  // Build & manage Lightweight-Charts v5.4 multi-pane instance
  useEffect(() => {
    const container = containerRef.current;
    if (!container || bars.length === 0) return undefined;

    const minMove = precision === 3 ? 0.001 : 0.01;
    const isIntradayBar = bars[0].time.length > 10;

    const chart = createChart(container, {
      width: Math.max(260, container.clientWidth),
      height,
      layout: {
        background: { type: ColorType.Solid, color: pal.bg },
        textColor: pal.textMuted,
        fontFamily: PRO_MONO_FONT,
        fontSize: 11,
        panes: {
          separatorColor: pal.border,
          separatorHoverColor: pal.accent,
          enableResize: true,
        },
      },
      grid: {
        vertLines: { color: pal.gridLine },
        horzLines: { color: pal.gridLine },
      },
      crosshair: {
        mode: magnetCrosshair ? CrosshairMode.Magnet : CrosshairMode.Normal,
        vertLine: { color: pal.crosshair, width: 1, style: LineStyle.Dashed },
        horzLine: { color: pal.crosshair, width: 1, style: LineStyle.Dashed },
      },
      rightPriceScale: {
        borderColor: pal.border,
        mode: logScale ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
        scaleMargins: { top: 0.12, bottom: 0.10 },
      },
      timeScale: {
        borderColor: pal.border,
        timeVisible: isIntradayBar,
        secondsVisible: false,
        rightOffset: 6,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: activeTool === 'none',
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      handleScale: {
        mouseWheel: true,
        pinch: true,
        axisPressedMouseMove: true,
        axisDoubleClickReset: true,
      },
    });
    chartRef.current = chart;

    // Pane 0: Candlestick series
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: hollowUpCandles ? 'transparent' : pal.up,
      downColor: pal.down,
      borderUpColor: pal.up,
      borderDownColor: pal.down,
      wickUpColor: pal.up,
      wickDownColor: pal.down,
      priceFormat: { type: 'price', precision, minMove },
      lastValueVisible: true,
      priceLineVisible: true,
    });
    candleSeriesRef.current = candleSeries;

    const candleData: CandlestickData<Time>[] = bars.map((b) => ({
      time: toChartTime(b.time),
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    }));
    candleSeries.setData(candleData);

    // Main overlays on Pane 0
    const addMainLine = (vals: Array<number | null>, color: string, lineWidth: 1 | 2 = 1, dashed = false) => {
      const s = chart.addSeries(LineSeries, {
        color,
        lineWidth,
        lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      const pts: LineData<Time>[] = [];
      for (let i = 0; i < bars.length; i++) {
        const v = vals[i];
        if (v != null && Number.isFinite(v)) {
          pts.push({ time: toChartTime(bars[i].time), value: v });
        }
      }
      s.setData(pts);
    };

    if (mainOverlay === 'ma') {
      maPeriods.forEach((p, idx) => {
        const seriesVals = indicators.ma[p];
        if (seriesVals) {
          addMainLine(seriesVals, pal.maColors[idx % pal.maColors.length], 1);
        }
      });
    } else if (mainOverlay === 'boll') {
      addMainLine(indicators.boll.mid, pal.maColors[0], 1);
      addMainLine(indicators.boll.up, pal.maColors[1], 1, true);
      addMainLine(indicators.boll.dn, pal.maColors[2], 1, true);
    } else if (mainOverlay === 'vwap') {
      addMainLine(indicators.vwap, pal.warning, 2);
    }

    // Sub-panes (Pane 1..N, unlimited linked panes with locked-main stretch ratio)
    const targetHeights = calcPaneHeights(height, effectiveSubPanes.length);
    const totalTargetH = targetHeights.reduce((acc, v) => acc + v, 0) || 1;
    const pane0 = chart.panes()[0];
    if (pane0) pane0.setStretchFactor(targetHeights[0] / totalTargetH);

    effectiveSubPanes.forEach((subId, subIdx) => {
      const pane = chart.addPane();
      pane.setStretchFactor((targetHeights[subIdx + 1] ?? KLINE_SUB_PANE_TARGET_PX) / totalTargetH);

      if (subId === 'volume') {
        const volSeries = pane.addSeries(HistogramSeries, {
          priceFormat: { type: 'volume' },
          priceLineVisible: false,
          lastValueVisible: false,
        });
        const vData: HistogramData<Time>[] = bars.map((b) => ({
          time: toChartTime(b.time),
          value: b.amount > 0 ? b.amount : b.volume,
          color: b.close >= b.open ? pal.upSoft : pal.downSoft,
        }));
        volSeries.setData(vData);

        [5, 10].forEach((p, mIdx) => {
          const arr = indicators.volMa[p];
          if (!arr) return;
          const ls = pane.addSeries(LineSeries, {
            color: pal.maColors[mIdx],
            lineWidth: 1,
            priceLineVisible: false,
            lastValueVisible: false,
            crosshairMarkerVisible: false,
          });
          const pts: LineData<Time>[] = [];
          for (let i = 0; i < bars.length; i++) {
            const v = arr[i];
            if (v != null && Number.isFinite(v)) pts.push({ time: toChartTime(bars[i].time), value: v });
          }
          ls.setData(pts);
        });
      } else if (subId === 'macd') {
        const histSeries = pane.addSeries(HistogramSeries, {
          priceLineVisible: false,
          lastValueVisible: false,
        });
        const hData: HistogramData<Time>[] = [];
        const difData: LineData<Time>[] = [];
        const deaData: LineData<Time>[] = [];
        for (let i = 0; i < bars.length; i++) {
          const t = toChartTime(bars[i].time);
          const h = indicators.macd.hist[i];
          const d = indicators.macd.dif[i];
          const e = indicators.macd.dea[i];
          if (h != null) hData.push({ time: t, value: h, color: h >= 0 ? pal.upSoft : pal.downSoft });
          if (d != null) difData.push({ time: t, value: d });
          if (e != null) deaData.push({ time: t, value: e });
        }
        histSeries.setData(hData);
        const difS = pane.addSeries(LineSeries, { color: pal.warning, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        const deaS = pane.addSeries(LineSeries, { color: pal.accent, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        difS.setData(difData);
        deaS.setData(deaData);
      } else if (subId === 'kdj') {
        const mkLine = (arr: Array<number | null>, color: string) => {
          const s = pane.addSeries(LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
          const pts: LineData<Time>[] = [];
          for (let i = 0; i < bars.length; i++) {
            if (arr[i] != null) pts.push({ time: toChartTime(bars[i].time), value: arr[i] as number });
          }
          s.setData(pts);
        };
        mkLine(indicators.kdj.k, pal.warning);
        mkLine(indicators.kdj.d, pal.accent);
        mkLine(indicators.kdj.j, pal.purple);
      } else if (subId === 'rsi') {
        [6, 12, 24].forEach((p, rIdx) => {
          const arr = indicators.rsi[p];
          if (!arr) return;
          const s = pane.addSeries(LineSeries, {
            color: pal.maColors[rIdx],
            lineWidth: 1,
            priceLineVisible: false,
            lastValueVisible: false,
            crosshairMarkerVisible: false,
          });
          const pts: LineData<Time>[] = [];
          for (let i = 0; i < bars.length; i++) {
            if (arr[i] != null) pts.push({ time: toChartTime(bars[i].time), value: arr[i] as number });
          }
          s.setData(pts);
        });
      } else if (subId === 'main_flow') {
        const hs = pane.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false });
        const ms = pane.addSeries(LineSeries, { color: pal.warning, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        const hData: HistogramData<Time>[] = [];
        const mData: LineData<Time>[] = [];
        for (let i = 0; i < bars.length; i++) {
          const t = toChartTime(bars[i].time);
          const v = bars[i].main_net_amount;
          const mv = bars[i].mega_net_amount;
          if (v != null && Number.isFinite(v)) hData.push({ time: t, value: v, color: v >= 0 ? pal.upSoft : pal.downSoft });
          if (mv != null && Number.isFinite(mv)) mData.push({ time: t, value: mv });
        }
        hs.setData(hData);
        ms.setData(mData);
      } else if (subId === 'etf_flow') {
        const hs = pane.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false });
        const hData: HistogramData<Time>[] = [];
        for (let i = 0; i < bars.length; i++) {
          const v = bars[i].etf_passive_flow;
          if (v != null && Number.isFinite(v)) {
            hData.push({ time: toChartTime(bars[i].time), value: v, color: v >= 0 ? pal.upSoft : pal.downSoft });
          }
        }
        hs.setData(hData);
      } else if (subId === 'macro_anchor') {
        const ls = pane.addSeries(LineSeries, { color: pal.accent, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false });
        const pts: LineData<Time>[] = [];
        for (let i = 0; i < bars.length; i++) {
          const v = bars[i].macro_overlay_value;
          if (v != null && Number.isFinite(v)) pts.push({ time: toChartTime(bars[i].time), value: v });
        }
        ls.setData(pts);
      }
    });

    // Event markers on Pane 0
    if (overlays?.events?.length) {
      const barDateSet = new Set(bars.map((b) => b.time.slice(0, 10)));
      const markers: SeriesMarker<Time>[] = [];
      for (const ev of overlays.events) {
        if (!overlayToggles.eventCategories[ev.category]) continue;
        if (!barDateSet.has(ev.date)) continue;
        const toneColor =
          ev.tone === 'positive'
            ? pal.up
            : ev.tone === 'warning'
              ? pal.warning
              : ev.tone === 'accent'
                ? pal.purple
                : pal.accent;
        markers.push({
          time: toChartTime(ev.date),
          position: ev.category === 'unlock' ? 'aboveBar' : 'belowBar',
          color: toneColor,
          shape: ev.category === 'hypothesis' ? 'arrowUp' : 'circle',
          text: ev.badge,
        });
      }
      if (markers.length > 0) {
        createSeriesMarkers(candleSeries, markers);
      }
    }

    // Default visible range: fit full requested range when explicitly selected,
    // otherwise show wide readable default window while keeping full loaded history pan-able
    if (!fitContentOnLoad && bars.length > defaultVisibleBars) {
      chart.timeScale().setVisibleLogicalRange({
        from: bars.length - defaultVisibleBars,
        to: bars.length + 4,
      });
    } else {
      chart.timeScale().fitContent();
    }

    // Crosshair tracking
    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.point) {
        setHoverPoint(null);
        return;
      }
      const idx = timeToIndex.get(String(param.time));
      if (idx !== undefined) {
        setActiveIndex(idx);
      }
      setHoverPoint({ x: param.point.x, y: param.point.y });
    });

    // Click on chart for event bubble inspection
    chart.subscribeClick((param) => {
      if (!param.time || !param.point || !overlays?.events?.length || !onSelectEvent) return;
      const idx = timeToIndex.get(String(param.time));
      if (idx === undefined) return;
      const d = bars[idx].time.slice(0, 10);
      const hit = overlays.events.find(
        (ev) => ev.date === d && overlayToggles.eventCategories[ev.category],
      );
      if (hit) {
        onSelectEvent(hit, param.point.x, param.point.y);
      }
    });

    chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
      recomputeOverlayGeometry();
    });

    const initTimer = window.setTimeout(recomputeOverlayGeometry, 40);

    const ro =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0) {
              chart.applyOptions({ width: Math.floor(rect.width) });
              recomputeOverlayGeometry();
            }
          });
    ro?.observe(container);

    return () => {
      window.clearTimeout(initTimer);
      ro?.disconnect();
      priceLinesRef.current = [];
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [
    bars,
    precision,
    height,
    pal,
    mainOverlay,
    maPeriods,
    effectiveSubPanes,
    hollowUpCandles,
    logScale,
    magnetCrosshair,
    activeTool,
    indicators,
    overlays,
    overlayToggles.eventCategories,
    defaultVisibleBars,
    fitContentOnLoad,
    timeToIndex,
    recomputeOverlayGeometry,
    onSelectEvent,
  ]);

  // Manage dynamic price lines (research anchors + user hline drawings) without rebuilding chart
  useEffect(() => {
    const series = candleSeriesRef.current;
    if (!series) return;

    for (const pl of priceLinesRef.current) {
      try {
        series.removePriceLine(pl);
      } catch {
        // ignore if already removed
      }
    }
    priceLinesRef.current = [];

    const addLine = (price: number, title: string, color: string, style: LineStyle) => {
      if (!Number.isFinite(price) || price <= 0) return;
      const pl = series.createPriceLine({
        price,
        color,
        lineWidth: 1,
        lineStyle: style,
        axisLabelVisible: true,
        title,
      });
      priceLinesRef.current.push(pl);
    };

    if (overlayToggles.showChipAvgCost && chipDistribution && chipDistribution.avgCost > 0) {
      addLine(chipDistribution.avgCost, '筹码均价', pal.warning, LineStyle.Dashed);
    }
    if (overlayToggles.showPeMedian && overlays?.price_anchors?.pe_3y_median_price) {
      addLine(
        overlays.price_anchors.pe_3y_median_price,
        `3Y PE中枢 (${overlays.price_anchors.pe_3y_median ?? '--'}x)`,
        pal.accent,
        LineStyle.Dashed,
      );
    }
    if (overlayToggles.showUserAnchors && overlays?.price_anchors) {
      if (overlays.price_anchors.user_target_price) {
        addLine(overlays.price_anchors.user_target_price, '目标价', pal.up, LineStyle.Dotted);
      }
      if (overlays.price_anchors.user_kill_price) {
        addLine(overlays.price_anchors.user_kill_price, '证伪红线', pal.down, LineStyle.Dotted);
      }
    }

    for (const dr of drawings) {
      if (!dr.visible || dr.drawing_type !== 'hline' || !dr.points.length) continue;
      addLine(
        dr.points[0].price,
        dr.label || `支撑/压力 ${fmtPrice(dr.points[0].price, precision)}`,
        dr.color || pal.warning,
        toLineStyle(dr.line_style),
      );
    }
  }, [
    drawings,
    overlays,
    overlayToggles.showChipAvgCost,
    overlayToggles.showPeMedian,
    overlayToggles.showUserAnchors,
    chipDistribution,
    pal,
    precision,
  ]);

  // Imperative API for parent keyboard control & ProChartFrame export/reset
  useImperativeHandle(
    ref,
    () => ({
      resetView: () => {
        const chart = chartRef.current;
        if (!chart) return;
        chart.timeScale().fitContent();
        chart.priceScale('right').applyOptions({ autoScale: true });
        recomputeOverlayGeometry();
      },
      zoomIn: () => {
        const chart = chartRef.current;
        if (!chart) return;
        const r = chart.timeScale().getVisibleLogicalRange();
        if (!r) return;
        const span = r.to - r.from;
        const nextSpan = Math.max(15, span * 0.78);
        chart.timeScale().setVisibleLogicalRange({ from: r.to - nextSpan, to: r.to });
      },
      zoomOut: () => {
        const chart = chartRef.current;
        if (!chart) return;
        const r = chart.timeScale().getVisibleLogicalRange();
        if (!r) return;
        const span = r.to - r.from;
        const nextSpan = Math.min(bars.length + 12, span * 1.28);
        chart.timeScale().setVisibleLogicalRange({ from: r.to - nextSpan, to: r.to });
      },
      stepCrosshair: (delta: -1 | 1) => {
        if (!bars.length) return;
        const nextIdx = Math.max(0, Math.min(bars.length - 1, effectiveIndex + delta));
        setActiveIndex(nextIdx);
        const chart = chartRef.current;
        const series = candleSeriesRef.current;
        if (chart && series) {
          const b = bars[nextIdx];
          chart.setCrosshairPosition(b.close, toChartTime(b.time), series);
        }
      },
      jumpToEdge: (edge: 'start' | 'end') => {
        if (!bars.length) return;
        const idx = edge === 'start' ? 0 : bars.length - 1;
        setActiveIndex(idx);
        const chart = chartRef.current;
        if (chart) {
          if (edge === 'end') chart.timeScale().scrollToRealTime();
          else chart.timeScale().setVisibleLogicalRange({ from: 0, to: Math.min(bars.length, 90) });
        }
      },
      takeScreenshotPng: (filename: string) => {
        const chart = chartRef.current;
        if (!chart) return;
        const canvas = chart.takeScreenshot(true, false);
        const link = document.createElement('a');
        link.href = canvas.toDataURL('image/png');
        link.download = `${filename}.png`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
      },
    }),
    [bars, effectiveIndex, recomputeOverlayGeometry],
  );

  // Coordinate helper for ChipProfileStrip & SVG drawings
  const priceToY = useCallback(
    (price: number): number | null => {
      void scaleVersion;
      const series = candleSeriesRef.current;
      if (!series) return null;
      const c = series.priceToCoordinate(price);
      return c == null ? null : Number(c);
    },
    [scaleVersion],
  );

  const timeToX = useCallback(
    (timeStr: string): number | null => {
      void scaleVersion;
      const chart = chartRef.current;
      if (!chart) return null;
      const c = chart.timeScale().timeToCoordinate(toChartTime(timeStr));
      return c == null ? null : Number(c);
    },
    [scaleVersion],
  );

  // Compute range measurement stats between two bar indices
  const computeRangeStats = useCallback(
    (idxA: number, idxB: number): RangeMeasureResult | null => {
      if (!bars.length) return null;
      const lo = Math.max(0, Math.min(idxA, idxB));
      const hi = Math.min(bars.length - 1, Math.max(idxA, idxB));
      const slice = bars.slice(lo, hi + 1);
      if (!slice.length) return null;

      const startClose = slice[0].close;
      const endClose = slice[slice.length - 1].close;
      let highPrice = -Infinity;
      let lowPrice = Infinity;
      let sumClose = 0;
      let totalAmt = 0;
      let sumTurn = 0;
      let hasTurn = false;
      let sumMain = 0;
      let hasMain = false;
      let sumEtf = 0;
      let hasEtf = false;

      for (const b of slice) {
        if (b.high > highPrice) highPrice = b.high;
        if (b.low < lowPrice) lowPrice = b.low;
        sumClose += b.close;
        totalAmt += b.amount;
        if (b.turnover_rate_pct != null && Number.isFinite(b.turnover_rate_pct)) {
          sumTurn += b.turnover_rate_pct;
          hasTurn = true;
        }
        if (b.main_net_amount != null && Number.isFinite(b.main_net_amount)) {
          sumMain += b.main_net_amount;
          hasMain = true;
        }
        if (b.etf_passive_flow != null && Number.isFinite(b.etf_passive_flow)) {
          sumEtf += b.etf_passive_flow;
          hasEtf = true;
        }
      }

      const pctReturn = startClose > 0 ? ((endClose - startClose) / startClose) * 100 : 0;
      const amplitudePct = lowPrice > 0 ? ((highPrice - lowPrice) / lowPrice) * 100 : 0;

      let chipStart: number | null = null;
      let chipEnd: number | null = null;
      if (assetType === 'stock' && chipInputBars.length > hi) {
        const c0 = computeChipDistribution(chipInputBars, lo);
        const c1 = computeChipDistribution(chipInputBars, hi);
        chipStart = c0?.profitRatioPct ?? null;
        chipEnd = c1?.profitRatioPct ?? null;
      }

      return {
        startDate: slice[0].time.slice(0, 10),
        endDate: slice[slice.length - 1].time.slice(0, 10),
        tradingDays: slice.length,
        startClose,
        endClose,
        pctReturn,
        amplitudePct,
        highPrice,
        lowPrice,
        avgPrice: sumClose / slice.length,
        totalAmountYuan: totalAmt,
        totalTurnoverPct: hasTurn ? sumTurn : null,
        cumMainNetYuan: hasMain ? sumMain : null,
        cumEtfPassiveYuan: hasEtf ? sumEtf : null,
        chipProfitStartPct: chipStart,
        chipProfitEndPct: chipEnd,
      };
    },
    [bars, assetType, chipInputBars],
  );

  // Mouse handlers on Pane 0 for Shift+Drag Measure & Drawing tools
  const resolvePointerCoord = useCallback(
    (e: ReactMouseEvent<HTMLDivElement>) => {
      const host = containerRef.current;
      const chart = chartRef.current;
      const series = candleSeriesRef.current;
      if (!host || !chart || !series) return null;
      const rect = host.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const y = e.clientY - rect.top;
      const price = series.coordinateToPrice(y);
      const logical = chart.timeScale().coordinateToLogical(x);
      const idx =
        logical == null ? effectiveIndex : Math.max(0, Math.min(bars.length - 1, Math.round(logical)));
      return { x, y, price: price == null ? null : Number(price), idx };
    },
    [bars.length, effectiveIndex],
  );

  const handleOverlayMouseDown = (e: ReactMouseEvent<HTMLDivElement>) => {
    const pt = resolvePointerCoord(e);
    if (!pt || pt.price == null) return;

    if (e.shiftKey || activeTool === 'measure') {
      isDraggingMeasureRef.current = true;
      setMeasureDrag({
        startIdx: pt.idx,
        endIdx: pt.idx,
        startX: pt.x,
        startY: pt.y,
        endX: pt.x,
        endY: pt.y,
      });
      onRangeMeasureChange?.(computeRangeStats(pt.idx, pt.idx));
      return;
    }

    if (activeTool === 'hline') {
      onCreateDrawing('hline', [{ price: Number(pt.price.toFixed(precision)) }]);
      return;
    }

    if (activeTool === 'price_note') {
      const time = bars[pt.idx]?.time ?? '';
      onCreateDrawing('price_note', [{ time, price: Number(pt.price.toFixed(precision)) }]);
      return;
    }

    if (activeTool === 'trendline') {
      const time = bars[pt.idx]?.time ?? '';
      if (!trendFirstPt) {
        setTrendFirstPt({ time, price: Number(pt.price.toFixed(precision)) });
      } else {
        onCreateDrawing('trendline', [
          trendFirstPt,
          { time, price: Number(pt.price.toFixed(precision)) },
        ]);
        setTrendFirstPt(null);
      }
    }
  };

  const handleOverlayMouseMove = (e: ReactMouseEvent<HTMLDivElement>) => {
    if (!isDraggingMeasureRef.current || !measureDrag) return;
    const pt = resolvePointerCoord(e);
    if (!pt) return;
    const nextDrag: MeasureDragState = {
      ...measureDrag,
      endIdx: pt.idx,
      endX: pt.x,
      endY: pt.y,
    };
    setMeasureDrag(nextDrag);
    onRangeMeasureChange?.(computeRangeStats(nextDrag.startIdx, nextDrag.endIdx));
  };

  const handleOverlayMouseUp = () => {
    if (isDraggingMeasureRef.current) {
      isDraggingMeasureRef.current = false;
    }
  };

  const pane0H = paneHeights[0] ?? Math.round(height * 0.65);

  const handleOverlayDoubleClick = (e: ReactMouseEvent<HTMLDivElement>) => {
    if (!onBarDoubleClick || activeTool !== 'none' || e.shiftKey || !bars.length) return;
    const host = containerRef.current;
    const chart = chartRef.current;
    if (!host || !chart) return;
    const rect = host.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    // Ignore double-clicks on the right price axis or below the main candle pane
    if (x < 0 || x > rect.width - 68 || y < 0 || y > pane0H) return;
    const logical = chart.timeScale().coordinateToLogical(x);
    if (logical == null || logical < -0.5 || logical > bars.length - 0.5) return;
    const idx = Math.max(0, Math.min(bars.length - 1, Math.round(logical)));
    const targetBar = bars[idx];
    if (targetBar) {
      onBarDoubleClick(targetBar);
    }
  };

  // Compute top offsets for each sub-pane HUD
  const subPaneTops = useMemo(() => {
    const tops: number[] = [];
    let acc = pane0H;
    for (let i = 0; i < effectiveSubPanes.length; i++) {
      tops.push(acc + 4);
      acc += paneHeights[i + 1] ?? 90;
    }
    return tops;
  }, [pane0H, paneHeights, effectiveSubPanes.length]);

  const pctChg = useMemo(() => {
    if (!activeBar) return null;
    const base = prevBar ? prevBar.close : activeBar.open;
    return base > 0 ? ((activeBar.close - base) / base) * 100 : null;
  }, [activeBar, prevBar]);

  const ampPct = useMemo(() => {
    if (!activeBar) return null;
    const base = prevBar ? prevBar.close : activeBar.open;
    return base > 0 ? ((activeBar.high - activeBar.low) / base) * 100 : null;
  }, [activeBar, prevBar]);

  const isUp = (pctChg ?? 0) >= 0;

  return (
    <div className="flex w-full relative select-none" style={{ height }}>
      {/* Left: Lightweight-Charts multi-pane canvas + HUD + SVG overlay */}
      <div
        className="flex-1 min-w-0 relative overflow-hidden"
        style={{ height }}
        onMouseDown={handleOverlayMouseDown}
        onMouseMove={handleOverlayMouseMove}
        onMouseUp={handleOverlayMouseUp}
        onMouseLeave={handleOverlayMouseUp}
        onDoubleClick={handleOverlayDoubleClick}
      >
        <div ref={containerRef} className="w-full h-full" data-testid="pro-kline-canvas" />

        {/* Pane 0: Zero-occlusion dynamic colored HUD */}
        {activeBar && (
          <div
            className="absolute top-1.5 left-2 right-16 pointer-events-none z-20 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] leading-tight"
            style={{ fontFamily: PRO_MONO_FONT, fontVariantNumeric: 'tabular-nums' }}
            data-testid="pro-kline-hud-main"
          >
            <span style={{ color: pal.textMuted }}>{activeBar.time}</span>
            <span>
              <span style={{ color: pal.textMuted }}>开</span>{' '}
              <strong style={{ color: pal.textPrimary }}>{fmtPrice(activeBar.open, precision)}</strong>
            </span>
            <span>
              <span style={{ color: pal.textMuted }}>高</span>{' '}
              <strong style={{ color: pal.up }}>{fmtPrice(activeBar.high, precision)}</strong>
            </span>
            <span>
              <span style={{ color: pal.textMuted }}>低</span>{' '}
              <strong style={{ color: pal.down }}>{fmtPrice(activeBar.low, precision)}</strong>
            </span>
            <span>
              <span style={{ color: pal.textMuted }}>收</span>{' '}
              <strong style={{ color: isUp ? pal.up : pal.down }}>
                {fmtPrice(activeBar.close, precision)}
              </strong>
            </span>
            <strong style={{ color: isUp ? pal.up : pal.down }}>{fmtSignedPct(pctChg)}</strong>
            <span style={{ color: pal.textMuted }}>振 {ampPct != null ? `${ampPct.toFixed(2)}%` : '—'}</span>
            {activeBar.turnover_rate_pct != null && (
              <span style={{ color: pal.textMuted }}>
                换 {fmtTurnoverPct(activeBar.turnover_rate_pct)}
              </span>
            )}
            <span style={{ color: pal.textMuted }}>额 {fmtAmountCompact(activeBar.amount)}</span>

            {/* Main overlay live values */}
            {mainOverlay === 'ma' &&
              maPeriods.map((p, idx) => {
                const v = effectiveIndex >= 0 ? indicators.ma[p]?.[effectiveIndex] : null;
                return (
                  <span key={p} style={{ color: pal.maColors[idx % pal.maColors.length] }}>
                    MA{p} {fmtPrice(v, precision)}
                  </span>
                );
              })}
            {mainOverlay === 'boll' && effectiveIndex >= 0 && (
              <>
                <span style={{ color: pal.maColors[0] }}>
                  MID {fmtPrice(indicators.boll.mid[effectiveIndex], precision)}
                </span>
                <span style={{ color: pal.maColors[1] }}>
                  UP {fmtPrice(indicators.boll.up[effectiveIndex], precision)}
                </span>
                <span style={{ color: pal.maColors[2] }}>
                  DN {fmtPrice(indicators.boll.dn[effectiveIndex], precision)}
                </span>
              </>
            )}
            {mainOverlay === 'vwap' && effectiveIndex >= 0 && (
              <span style={{ color: pal.warning }}>
                VWAP {fmtPrice(indicators.vwap[effectiveIndex], precision)}
              </span>
            )}
          </div>
        )}

        {/* Sub-pane dynamic HUDs (Pane 1..N) */}
        {effectiveSubPanes.map((subId, idx) => {
          const topPx = subPaneTops[idx] ?? pane0H + 4;
          return (
            <div
              key={`${subId}-${idx}`}
              className="absolute left-2 right-16 pointer-events-none z-20 flex items-center gap-2.5 text-[10.5px]"
              style={{
                top: topPx,
                fontFamily: PRO_MONO_FONT,
                fontVariantNumeric: 'tabular-nums',
              }}
              data-testid={`pro-kline-hud-${subId}`}
            >
              {subId === 'volume' && activeBar && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>VOL</span>
                  <span style={{ color: isUp ? pal.up : pal.down }}>{fmtAmountCompact(activeBar.amount)}</span>
                  <span style={{ color: pal.maColors[0] }}>
                    MA5 {fmtAmountCompact(indicators.volMa[5]?.[effectiveIndex])}
                  </span>
                  <span style={{ color: pal.maColors[1] }}>
                    MA10 {fmtAmountCompact(indicators.volMa[10]?.[effectiveIndex])}
                  </span>
                </>
              )}
              {subId === 'macd' && effectiveIndex >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>MACD(12,26,9)</span>
                  <span style={{ color: pal.warning }}>
                    DIF {fmtPrice(indicators.macd.dif[effectiveIndex], 3)}
                  </span>
                  <span style={{ color: pal.accent }}>
                    DEA {fmtPrice(indicators.macd.dea[effectiveIndex], 3)}
                  </span>
                  <span
                    style={{
                      color: (indicators.macd.hist[effectiveIndex] ?? 0) >= 0 ? pal.up : pal.down,
                    }}
                  >
                    MACD {fmtPrice(indicators.macd.hist[effectiveIndex], 3)}
                  </span>
                </>
              )}
              {subId === 'kdj' && effectiveIndex >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>KDJ(9,3,3)</span>
                  <span style={{ color: pal.warning }}>K {fmtPrice(indicators.kdj.k[effectiveIndex], 1)}</span>
                  <span style={{ color: pal.accent }}>D {fmtPrice(indicators.kdj.d[effectiveIndex], 1)}</span>
                  <span style={{ color: pal.purple }}>J {fmtPrice(indicators.kdj.j[effectiveIndex], 1)}</span>
                </>
              )}
              {subId === 'rsi' && effectiveIndex >= 0 && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>RSI</span>
                  <span style={{ color: pal.maColors[0] }}>
                    6: {fmtPrice(indicators.rsi[6]?.[effectiveIndex], 1)}
                  </span>
                  <span style={{ color: pal.maColors[1] }}>
                    12: {fmtPrice(indicators.rsi[12]?.[effectiveIndex], 1)}
                  </span>
                  <span style={{ color: pal.maColors[2] }}>
                    24: {fmtPrice(indicators.rsi[24]?.[effectiveIndex], 1)}
                  </span>
                </>
              )}
              {subId === 'main_flow' && activeBar && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>主力资金</span>
                  <span
                    style={{
                      color: (activeBar.main_net_amount ?? 0) >= 0 ? pal.up : pal.down,
                    }}
                  >
                    净流 {fmtSignedFlow(activeBar.main_net_amount)}
                  </span>
                  <span style={{ color: pal.warning }}>
                    超大单 {fmtSignedFlow(activeBar.mega_net_amount)}
                  </span>
                  {activeBar.main_net_ratio != null && (
                    <span style={{ color: pal.textMuted }}>
                      占比 {fmtSignedPct(activeBar.main_net_ratio, 1)}
                    </span>
                  )}
                </>
              )}
              {subId === 'etf_flow' && activeBar && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>ETF被动流</span>
                  <span
                    style={{
                      color: (activeBar.etf_passive_flow ?? 0) >= 0 ? pal.up : pal.down,
                    }}
                  >
                    {fmtSignedFlow(activeBar.etf_passive_flow)}
                  </span>
                </>
              )}
              {subId === 'macro_anchor' && activeBar && (
                <>
                  <span className="font-semibold" style={{ color: pal.textMuted }}>{macroOverlayLabel}</span>
                  <span style={{ color: pal.accent }}>
                    {fmtPrice(activeBar.macro_overlay_value, 2)}
                  </span>
                </>
              )}
            </div>
          );
        })}

        {/* Optional mini floating detail card (off by default to keep K-line occlusion-free) */}
        {showMiniTooltip && activeBar && hoverPoint && (
          <div
            className="absolute pointer-events-none z-30 rounded-lg border px-2.5 py-1.5 text-[11px] shadow-lg"
            style={{
              left: Math.min(Math.max(12, hoverPoint.x + 14), 480),
              top: Math.max(28, Math.min(pane0H - 110, hoverPoint.y + 12)),
              background: pal.tooltipBg,
              borderColor: pal.tooltipBorder,
              color: pal.textPrimary,
              fontFamily: PRO_MONO_FONT,
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            <div className="font-semibold mb-0.5">{activeBar.time}</div>
            <div>开/收: {fmtPrice(activeBar.open, precision)} / {fmtPrice(activeBar.close, precision)}</div>
            <div>高/低: {fmtPrice(activeBar.high, precision)} / {fmtPrice(activeBar.low, precision)}</div>
            <div>涨跌: {fmtSignedPct(pctChg)} · 额 {fmtAmountCompact(activeBar.amount)}</div>
          </div>
        )}

        {/* Coordinate-synchronized SVG layer: High/Low pointers + Trendlines + Price Notes + Measure Box */}
        <svg
          className="absolute inset-0 pointer-events-none z-10 w-full"
          style={{ height: pane0H }}
        >
          {/* Visible-range High pointer */}
          {extrema.high && extrema.high.y > 14 && extrema.high.y < pane0H - 10 && (
            <g>
              <line
                x1={extrema.high.x}
                y1={extrema.high.y}
                x2={extrema.high.x + 14}
                y2={extrema.high.y - 6}
                stroke={pal.up}
                strokeWidth={1.1}
              />
              <text
                x={extrema.high.x + 16}
                y={extrema.high.y - 3}
                fill={pal.up}
                fontSize={10}
                fontFamily={PRO_MONO_FONT}
                fontWeight={600}
              >
                {fmtPrice(extrema.high.price, precision)}
              </text>
            </g>
          )}

          {/* Visible-range Low pointer */}
          {extrema.low && extrema.low.y > 14 && extrema.low.y < pane0H - 6 && (
            <g>
              <line
                x1={extrema.low.x}
                y1={extrema.low.y}
                x2={extrema.low.x + 14}
                y2={extrema.low.y + 6}
                stroke={pal.down}
                strokeWidth={1.1}
              />
              <text
                x={extrema.low.x + 16}
                y={extrema.low.y + 10}
                fill={pal.down}
                fontSize={10}
                fontFamily={PRO_MONO_FONT}
                fontWeight={600}
              >
                {fmtPrice(extrema.low.price, precision)}
              </text>
            </g>
          )}

          {/* Persistent Trendlines & Price Notes */}
          {drawings
            .filter((d) => d.visible && (d.drawing_type === 'trendline' || d.drawing_type === 'price_note'))
            .map((dr) => {
              if (dr.drawing_type === 'trendline' && dr.points.length >= 2) {
                const x1 = dr.points[0].time ? timeToX(dr.points[0].time) : null;
                const y1 = priceToY(dr.points[0].price);
                const x2 = dr.points[1].time ? timeToX(dr.points[1].time) : null;
                const y2 = priceToY(dr.points[1].price);
                if (x1 == null || y1 == null || x2 == null || y2 == null) return null;
                const dash =
                  dr.line_style === 'dashed' ? '5 3' : dr.line_style === 'dotted' ? '2 2' : undefined;
                return (
                  <g key={dr.drawing_id}>
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke={dr.color || pal.accent}
                      strokeWidth={1.6}
                      strokeDasharray={dash}
                    />
                    <circle cx={x1} cy={y1} r={3} fill={dr.color || pal.accent} />
                    <circle cx={x2} cy={y2} r={3} fill={dr.color || pal.accent} />
                    {dr.label && (
                      <text
                        x={(x1 + x2) / 2}
                        y={(y1 + y2) / 2 - 6}
                        fill={dr.color || pal.accent}
                        fontSize={10}
                        fontFamily={PRO_MONO_FONT}
                      >
                        {dr.label}
                      </text>
                    )}
                  </g>
                );
              }
              if (dr.drawing_type === 'price_note' && dr.points.length >= 1) {
                const x = dr.points[0].time ? timeToX(dr.points[0].time) : null;
                const y = priceToY(dr.points[0].price);
                if (x == null || y == null) return null;
                return (
                  <g key={dr.drawing_id}>
                    <circle cx={x} cy={y} r={3.5} fill={dr.color || pal.warning} />
                    <rect
                      x={x + 6}
                      y={y - 12}
                      width={Math.max(48, (dr.label || '标注').length * 10 + 14)}
                      height={18}
                      rx={4}
                      fill={pal.tooltipBg}
                      stroke={dr.color || pal.warning}
                      strokeWidth={1}
                    />
                    <text
                      x={x + 12}
                      y={y}
                      fill={dr.color || pal.warning}
                      fontSize={10}
                      fontFamily={PRO_MONO_FONT}
                    >
                      {dr.label || fmtPrice(dr.points[0].price, precision)}
                    </text>
                  </g>
                );
              }
              return null;
            })}

          {/* Pending first anchor for trendline drawing */}
          {trendFirstPt && (() => {
            const x1 = timeToX(trendFirstPt.time);
            const y1 = priceToY(trendFirstPt.price);
            if (x1 == null || y1 == null) return null;
            return (
              <g>
                <circle cx={x1} cy={y1} r={4} fill={pal.accent} />
                {hoverPoint && (
                  <line
                    x1={x1}
                    y1={y1}
                    x2={hoverPoint.x}
                    y2={Math.min(pane0H, hoverPoint.y)}
                    stroke={pal.accent}
                    strokeWidth={1.2}
                    strokeDasharray="4 3"
                  />
                )}
              </g>
            );
          })()}

          {/* Shift+Drag / Measure Tool rectangle */}
          {measureDrag && (
            <g>
              <rect
                x={Math.min(measureDrag.startX, measureDrag.endX)}
                y={Math.min(measureDrag.startY, measureDrag.endY)}
                width={Math.max(2, Math.abs(measureDrag.endX - measureDrag.startX))}
                height={Math.max(2, Math.abs(measureDrag.endY - measureDrag.startY))}
                fill={isDark ? 'rgba(56, 189, 248, 0.14)' : 'rgba(2, 132, 199, 0.12)'}
                stroke={pal.accent}
                strokeWidth={1}
                strokeDasharray="4 2"
              />
              <line
                x1={measureDrag.startX}
                y1={measureDrag.startY}
                x2={measureDrag.endX}
                y2={measureDrag.endY}
                stroke={pal.accent}
                strokeWidth={1.3}
              />
            </g>
          )}
        </svg>
      </div>

      {/* Right: Pixel-aligned ChipProfileStrip synced with Pane 0 */}
      {showChipProfile && assetType === 'stock' && (
        <ChipProfileStrip
          distribution={chipDistribution}
          priceToY={priceToY}
          height={height}
          plotTop={12}
          plotBottom={Math.max(120, pane0H - 12)}
          isDark={isDark}
        />
      )}
    </div>
  );
});

export default ProKlineCanvas;
