import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type LineData,
  type SeriesMarker,
  type Time,
} from 'lightweight-charts';
import type { KlineEventAnchor } from '../../api/stocks';
import { fetchCockpitIntraday, type CockpitIntradayData } from '../../api/workspace';
import { useTheme } from '../../features/theme/ThemeProvider';
import { computeChipDistribution } from '../../utils/chipDistribution';
import { DataAuditBadge, FluidTabs, MagicCard } from '../ui';
import ChipProfileStrip from './ChipProfileStrip';

export interface StockDailyBarInput {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  amount: number | null;
  hfq_factor?: number | null;
  close_hfq?: number | null;
}

export interface TradingViewKlineChartProps {
  symbol: string;
  stockName?: string;
  bars: StockDailyBarInput[];
  suspensions?: Array<Record<string, unknown>>;
  stIntervals?: Array<Record<string, unknown>>;
  eventAnchors?: KlineEventAnchor[];
}

type AdjustMode = 'hfq' | 'raw';
type PeriodMode = '1d' | '1w' | '1m';

interface NormalizedBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  amount: number;
  vwap: number | null;
  hfqFactor: number;
  exDividend: boolean;
  pctChange: number | null;
}

function formatAmountYuan(amount: number): string {
  if (!Number.isFinite(amount) || amount <= 0) return '-';
  if (amount >= 1e8) return `${(amount / 1e8).toFixed(2)} 亿`;
  if (amount >= 1e4) return `${(amount / 1e4).toFixed(1)} 万`;
  return `${amount.toFixed(0)} 元`;
}

function inInterval(day: string, list: Array<Record<string, unknown>>, startKey: string, endKey: string): boolean {
  for (const item of list) {
    const start = String(item[startKey] ?? '').slice(0, 10);
    const end = String(item[endKey] ?? '').slice(0, 10);
    if (!start) continue;
    if (day === start) return true;
    if (end && day >= start && day <= end) return true;
  }
  return false;
}

function isoWeekKey(dateStr: string): string {
  const parts = dateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return dateStr;
  const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  const dayNum = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  const weekNo = Math.ceil((((d.getTime() - yearStart.getTime()) / 86400000) + 1) / 7);
  return `${d.getUTCFullYear()}-W${String(weekNo).padStart(2, '0')}`;
}

function aggregateWeeklyBars(dailyBars: NormalizedBar[]): NormalizedBar[] {
  if (!dailyBars.length) return [];
  const out: NormalizedBar[] = [];
  const vwapWeightedSums: number[] = [];
  const vwapVolSums: number[] = [];
  let curKey = '';
  let bucket: NormalizedBar | null = null;
  let wSum = 0;
  let vSum = 0;
  for (const b of dailyBars) {
    const wk = isoWeekKey(b.date);
    const barVwap = b.vwap != null && Number.isFinite(b.vwap) ? b.vwap : b.close;
    if (wk !== curKey || !bucket) {
      if (bucket) {
        out.push(bucket);
        vwapWeightedSums.push(wSum);
        vwapVolSums.push(vSum);
      }
      curKey = wk;
      bucket = {
        ...b,
        exDividend: b.exDividend,
      };
      wSum = barVwap * b.volume;
      vSum = b.volume;
    } else {
      bucket.date = b.date;
      bucket.high = Math.max(bucket.high, b.high);
      bucket.low = Math.min(bucket.low, b.low);
      bucket.close = b.close;
      bucket.volume += b.volume;
      bucket.amount += b.amount;
      bucket.hfqFactor = b.hfqFactor;
      bucket.exDividend = bucket.exDividend || b.exDividend;
      wSum += barVwap * b.volume;
      vSum += b.volume;
    }
  }
  if (bucket) {
    out.push(bucket);
    vwapWeightedSums.push(wSum);
    vwapVolSums.push(vSum);
  }
  for (let i = 0; i < out.length; i++) {
    const item = out[i];
    item.vwap = vwapVolSums[i] > 0 ? vwapWeightedSums[i] / vwapVolSums[i] : null;
    const prevClose = i > 0 ? out[i - 1].close : item.open;
    item.pctChange = prevClose > 0 ? ((item.close - prevClose) / prevClose) * 100 : null;
  }
  return out;
}

export default function TradingViewKlineChart({
  symbol,
  stockName,
  bars,
  suspensions = [],
  stIntervals = [],
  eventAnchors = [],
}: TradingViewKlineChartProps) {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [periodMode, setPeriodMode] = useState<PeriodMode>('1d');
  const [adjustMode, setAdjustMode] = useState<AdjustMode>('hfq');
  const [showChipPeak, setShowChipPeak] = useState<boolean>(true);
  const [hovered, setHovered] = useState<NormalizedBar | null>(null);
  const [scaleVersion, setScaleVersion] = useState<number>(0);
  const [intradayData, setIntradayData] = useState<CockpitIntradayData | null>(null);
  const [intradayLoading, setIntradayLoading] = useState<boolean>(false);
  const [intradayError, setIntradayError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const intradayHostRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);

  const normalized = useMemo<NormalizedBar[]>(() => {
    const valid = [...bars]
      .filter(
        (b) =>
          Boolean(b.date) &&
          b.open != null &&
          b.high != null &&
          b.low != null &&
          b.close != null &&
          Number.isFinite(Number(b.open)) &&
          Number.isFinite(Number(b.close)),
      )
      .sort((a, b) => a.date.localeCompare(b.date));

    const result: NormalizedBar[] = [];
    for (let i = 0; i < valid.length; i++) {
      const b = valid[i];
      const factor = b.hfq_factor != null && Number.isFinite(Number(b.hfq_factor)) && Number(b.hfq_factor) > 0
        ? Number(b.hfq_factor)
        : 1;
      const mult = adjustMode === 'hfq' ? factor : 1;
      const open = Number(b.open) * mult;
      const high = Number(b.high) * mult;
      const low = Number(b.low) * mult;
      const close = Number(b.close) * mult;
      const volume = Math.max(0, Number(b.volume ?? 0));
      const amount = Math.max(0, Number(b.amount ?? 0));
      const rawVwap = volume > 0 && amount > 0 ? amount / volume : null;
      const vwap = rawVwap != null ? rawVwap * mult : null;
      const prevFactor = i > 0 ? result[i - 1].hfqFactor : factor;
      const exDividend = i > 0 && Math.abs(factor - prevFactor) > 1e-6;
      const prevClose = i > 0 ? result[i - 1].close : open;
      const pctChange = prevClose > 0 ? ((close - prevClose) / prevClose) * 100 : null;
      result.push({
        date: b.date.slice(0, 10),
        open,
        high,
        low,
        close,
        volume,
        amount,
        vwap,
        hfqFactor: factor,
        exDividend,
        pctChange,
      });
    }
    return result;
  }, [bars, adjustMode]);

  const displayBars = useMemo<NormalizedBar[]>(
    () => (periodMode === '1w' ? aggregateWeeklyBars(normalized) : normalized),
    [normalized, periodMode],
  );

  const barMap = useMemo(() => {
    const map = new Map<string, NormalizedBar>();
    for (const b of displayBars) map.set(b.date, b);
    return map;
  }, [displayBars]);

  const barIndexMap = useMemo(() => {
    const map = new Map<string, number>();
    for (let i = 0; i < displayBars.length; i++) map.set(displayBars[i].date, i);
    return map;
  }, [displayBars]);

  const activeChipIndex = useMemo(() => {
    if (!displayBars.length) return -1;
    if (hovered) {
      const idx = barIndexMap.get(hovered.date);
      if (idx !== undefined) return idx;
    }
    return displayBars.length - 1;
  }, [displayBars.length, hovered, barIndexMap]);

  const chipDistribution = useMemo(() => {
    if (!showChipPeak || periodMode === '1m' || activeChipIndex < 0) return null;
    return computeChipDistribution(displayBars, activeChipIndex);
  }, [showChipPeak, periodMode, displayBars, activeChipIndex]);

  // Reset intraday cache when symbol changes
  useEffect(() => {
    setIntradayData(null);
    setIntradayError(null);
  }, [symbol]);

  // On-demand lazy fetch for 1m intraday when user switches to '1m'
  useEffect(() => {
    if (periodMode !== '1m' || !symbol) return undefined;
    let active = true;
    const latestDay = normalized.length ? normalized[normalized.length - 1].date : undefined;
    setIntradayLoading(true);
    setIntradayError(null);
    fetchCockpitIntraday({ symbol, tradeDate: latestDay, freq: '1m' })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setIntradayError(res.error || '当日 1m 分时数据暂不可用');
          setIntradayData(null);
          return;
        }
        setIntradayData(res.data);
      })
      .catch((err) => {
        if (!active) return;
        setIntradayError(err instanceof Error ? err.message : '加载 1m 分时失败');
        setIntradayData(null);
      })
      .finally(() => {
        if (active) setIntradayLoading(false);
      });
    return () => {
      active = false;
    };
  }, [periodMode, symbol, normalized]);

  // Render ECharts SVGRenderer for 1m intraday mode
  useEffect(() => {
    if (periodMode !== '1m') return undefined;
    const host = intradayHostRef.current;
    const pts = intradayData?.points ?? [];
    if (!host || !pts.length) return undefined;

    const chart = echarts.init(host, undefined, { renderer: 'svg' });
    const times = pts.map((p) => p.time);
    const closes = pts.map((p) => p.close);
    const vwaps = pts.map((p) => p.avg_price ?? null);
    const vols = pts.map((p, idx) => {
      const prev = idx > 0 ? (pts[idx - 1].close ?? p.close ?? 0) : (intradayData?.pre_close ?? p.open ?? p.close ?? 0);
      const curClose = p.close ?? prev;
      const isUp = curClose >= prev;
      return {
        value: p.volume,
        itemStyle: {
          color: isUp
            ? isLight ? 'rgba(220,38,38,0.45)' : 'rgba(251,113,133,0.45)'
            : isLight ? 'rgba(22,163,74,0.45)' : 'rgba(52,211,153,0.45)',
        },
      };
    });

    const textColor = isLight ? '#475569' : '#94a3b8';
    const gridColor = isLight ? 'rgba(15, 23, 42, 0.06)' : 'rgba(148, 163, 184, 0.10)';

    chart.setOption({
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: isLight ? 'rgba(255,255,255,0.96)' : 'rgba(15,23,36,0.94)',
        borderColor: isLight ? 'rgba(15,23,42,0.12)' : 'rgba(148,163,184,0.25)',
        textStyle: { color: isLight ? '#0f172a' : '#e2e8f0', fontSize: 11 },
      },
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: [
        { left: 54, right: 20, top: 20, height: '62%' },
        { left: 54, right: 20, top: '76%', height: '18%' },
      ],
      xAxis: [
        { type: 'category', data: times, gridIndex: 0, axisLine: { lineStyle: { color: gridColor } }, axisLabel: { show: false } },
        { type: 'category', data: times, gridIndex: 1, axisLine: { lineStyle: { color: gridColor } }, axisLabel: { color: textColor, fontSize: 10 } },
      ],
      yAxis: [
        { type: 'value', scale: true, gridIndex: 0, splitLine: { lineStyle: { color: gridColor } }, axisLabel: { color: textColor, fontSize: 10 } },
        { type: 'value', gridIndex: 1, splitNumber: 2, splitLine: { show: false }, axisLabel: { show: false } },
      ],
      series: [
        {
          name: '分时价',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: closes,
          showSymbol: false,
          lineStyle: { color: '#38bdf8', width: 2 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: 'rgba(56,189,248,0.20)' },
              { offset: 1, color: 'rgba(56,189,248,0.01)' },
            ]),
          },
          markLine: intradayData?.pre_close
            ? {
                silent: true,
                symbol: ['none', 'none'],
                data: [{ yAxis: intradayData.pre_close, lineStyle: { color: '#94a3b8', type: 'dashed' }, label: { formatter: `昨收 ${intradayData.pre_close.toFixed(2)}`, color: textColor } }],
              }
            : undefined,
        },
        {
          name: '分时均价',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: vwaps,
          showSymbol: false,
          lineStyle: { color: '#f59e0b', width: 1.5, type: 'dashed' },
        },
        {
          name: '成交量',
          type: 'bar',
          xAxisIndex: 1,
          yAxisIndex: 1,
          data: vols,
        },
      ],
    });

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
    };
  }, [periodMode, intradayData, isLight]);

  const priceToY = useCallback(
    (price: number): number | null => {
      // Touch scaleVersion so React re-evaluates coordinates on zoom/pan
      void scaleVersion;
      const series = candleSeriesRef.current;
      if (!series) return null;
      const coord = series.priceToCoordinate(price);
      return coord == null ? null : Number(coord);
    },
    [scaleVersion],
  );

  const exDividendCount = useMemo(
    () => normalized.filter((b) => b.exDividend).length,
    [normalized],
  );

  useEffect(() => {
    const container = containerRef.current;
    if (periodMode === '1m' || !container || displayBars.length === 0) return undefined;

    const upColor = isLight ? '#dc2626' : '#fb7185';
    const downColor = isLight ? '#16a34a' : '#34d399';
    const bgColor = isLight ? '#ffffff' : '#0f1724';
    const textColor = isLight ? '#475569' : '#94a3b8';
    const gridColor = isLight ? 'rgba(15, 23, 42, 0.06)' : 'rgba(148, 163, 184, 0.08)';
    const borderColor = isLight ? 'rgba(15, 23, 42, 0.12)' : 'rgba(148, 163, 184, 0.18)';

    const chart = createChart(container, {
      width: Math.max(260, container.clientWidth),
      height: 500,
      layout: {
        background: { type: ColorType.Solid, color: bgColor },
        textColor,
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor,
        scaleMargins: { top: 0.08, bottom: 0.26 },
      },
      timeScale: {
        borderColor,
        timeVisible: false,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor,
      downColor,
      borderUpColor: upColor,
      borderDownColor: downColor,
      wickUpColor: upColor,
      wickDownColor: downColor,
    });
    candleSeriesRef.current = candleSeries;

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.78, bottom: 0 },
    });

    const ma5Series = chart.addSeries(LineSeries, {
      color: '#f59e0b',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const ma20Series = chart.addSeries(LineSeries, {
      color: '#a855f7',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const vwapSeries = chart.addSeries(LineSeries, {
      color: '#38bdf8',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const candleData: CandlestickData<Time>[] = [];
    const volData: HistogramData<Time>[] = [];
    const ma5Data: LineData<Time>[] = [];
    const ma20Data: LineData<Time>[] = [];
    const vwapData: LineData<Time>[] = [];
    const markers: SeriesMarker<Time>[] = [];

    const anchorByDate = new Map<string, KlineEventAnchor>();
    if (periodMode === '1d') {
      for (const a of eventAnchors) {
        if (a.date) anchorByDate.set(a.date.slice(0, 10), a);
      }
    }

    for (let i = 0; i < displayBars.length; i++) {
      const b = displayBars[i];
      const t = b.date as Time;
      candleData.push({
        time: t,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      });
      volData.push({
        time: t,
        value: b.volume,
        color:
          b.close >= b.open
            ? isLight
              ? 'rgba(220, 38, 38, 0.34)'
              : 'rgba(251, 113, 133, 0.36)'
            : isLight
              ? 'rgba(22, 163, 74, 0.34)'
              : 'rgba(52, 211, 153, 0.36)',
      });

      const slice5 = displayBars.slice(Math.max(0, i - 4), i + 1);
      ma5Data.push({
        time: t,
        value: slice5.reduce((s, x) => s + x.close, 0) / slice5.length,
      });

      if (i >= 19) {
        const slice20 = displayBars.slice(i - 19, i + 1);
        ma20Data.push({
          time: t,
          value: slice20.reduce((s, x) => s + x.close, 0) / slice20.length,
        });
      }

      if (b.vwap != null && Number.isFinite(b.vwap)) {
        vwapData.push({ time: t, value: b.vwap });
      }

      const anchor = anchorByDate.get(b.date);
      if (anchor) {
        markers.push({
          time: t,
          position: anchor.kind === 'unlock' ? 'aboveBar' : 'belowBar',
          color: anchor.kind === 'unlock' ? '#f43f5e' : '#38bdf8',
          shape: anchor.kind === 'unlock' ? 'arrowDown' : 'circle',
          text: anchor.kind === 'unlock' ? '解禁' : '财报',
        });
      } else if (b.exDividend) {
        markers.push({
          time: t,
          position: 'belowBar',
          color: '#a855f7',
          shape: 'circle',
          text: '除权',
        });
      } else if (inInterval(b.date, suspensions, 'suspend_date', 'resume_date')) {
        markers.push({
          time: t,
          position: 'aboveBar',
          color: '#f59e0b',
          shape: 'square',
          text: '停牌',
        });
      } else if (inInterval(b.date, stIntervals, 'st_start', 'st_end') && i === displayBars.length - 1) {
        markers.push({
          time: t,
          position: 'aboveBar',
          color: '#ef4444',
          shape: 'arrowDown',
          text: 'ST',
        });
      }
    }

    candleSeries.setData(candleData);
    volumeSeries.setData(volData);
    ma5Series.setData(ma5Data);
    ma20Series.setData(ma20Data);
    if (vwapData.length > 0) vwapSeries.setData(vwapData);
    if (markers.length > 0) {
      createSeriesMarkers(candleSeries, markers);
    }

    chart.timeScale().fitContent();

    let rafId: number | null = null;
    const bumpScale = () => {
      if (rafId != null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        setScaleVersion((v) => v + 1);
      });
    };
    bumpScale();

    chart.timeScale().subscribeVisibleLogicalRangeChange(bumpScale);

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHovered(null);
        return;
      }
      const key = String(param.time);
      setHovered(barMap.get(key) ?? null);
    });

    const observer =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            if (rect && rect.width > 0) {
              chart.applyOptions({ width: Math.floor(rect.width) });
              bumpScale();
            }
          });
    const onWindowResize = () => {
      if (container.clientWidth > 0) {
        chart.applyOptions({ width: Math.floor(container.clientWidth) });
        bumpScale();
      }
    };
    window.addEventListener('resize', onWindowResize, { passive: true });
    observer?.observe(container);

    return () => {
      if (rafId != null) window.cancelAnimationFrame(rafId);
      window.removeEventListener('resize', onWindowResize);
      observer?.disconnect();
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(bumpScale);
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [displayBars, barMap, isLight, suspensions, stIntervals, periodMode, eventAnchors]);

  const readout = hovered ?? displayBars[displayBars.length - 1] ?? null;

  return (
    <MagicCard className="p-4 flex flex-col gap-3 h-full min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-semibold flex items-center gap-2" style={{ color: 'var(--fg-muted)' }}>
            <span>多周期 K 线与移动筹码分布</span>
            <DataAuditBadge
              source="qdc_market.sqlite stock_daily / stock_adj_factor (?mode=ro) + 分时 DuckDB 零拷贝"
              timeMode="交易日历对齐；财报/解禁锚点按披露日与解禁日标注"
              missingPolicy="缺观测日不插值不补零；VWAP 按成交额(元)/成交量(股)实算"
              notes={[`当前复权口径：${adjustMode}`, '渲染引擎：Lightweight Charts v5 + SVG 移动筹码峰']}
            />
          </div>
          <div className="text-sm font-black mt-0.5 flex items-center gap-2">
            <span>{symbol} {stockName || ''}</span>
            <span
              className="text-[11px] font-mono px-2 py-0.5 rounded-md"
              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {normalized.length} 交易日{exDividendCount > 0 ? ` · ${exDividendCount} 处除权` : ''}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <FluidTabs<PeriodMode>
            size="sm"
            options={[
              { id: '1d', label: '日 K' },
              { id: '1w', label: '周 K' },
              { id: '1m', label: '当日 1m' },
            ]}
            value={periodMode}
            onChange={setPeriodMode}
            ariaLabel="K 线周期切换"
            layoutId={`kline-period-${symbol}`}
          />

          {periodMode !== '1m' && (
            <>
              <button
                type="button"
                onClick={() => setShowChipPeak((v) => !v)}
                className="px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer transition-colors"
                style={{
                  background: showChipPeak ? 'var(--accent-soft)' : 'var(--surface-2)',
                  color: showChipPeak ? 'var(--accent)' : 'var(--fg-muted)',
                  borderColor: showChipPeak ? 'var(--accent)' : 'var(--border-subtle)',
                }}
                data-testid="kline-chip-peak-toggle"
                title="开启/关闭右侧移动筹码峰（CYQ）"
              >
                筹码峰 {showChipPeak ? '开' : '关'}
              </button>

              <FluidTabs<AdjustMode>
                size="sm"
                options={[
                  { id: 'hfq', label: '后复权 hfq' },
                  { id: 'raw', label: '不复权 raw' },
                ]}
                value={adjustMode}
                onChange={setAdjustMode}
                ariaLabel="K 线复权口径切换"
                layoutId={`kline-adjust-${symbol}`}
              />
            </>
          )}
        </div>
      </div>

      {/* Live Crosshair OHLCV Readout Strip */}
      <div
        className="surface-2-card rounded-xl px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-xs font-mono tabular"
        style={{ color: 'var(--fg-muted)' }}
        aria-label="K 线十字光标读数"
      >
        {readout ? (
          <>
            <span>
              <strong style={{ color: 'var(--fg-primary)' }}>{readout.date}</strong>
              {readout.exDividend && (
                <span className="ml-1.5 px-1.5 py-0.5 rounded text-[10px]" style={{ background: 'rgba(168,85,247,0.18)', color: '#c084fc' }}>
                  除权日
                </span>
              )}
            </span>
            <span>开 <strong style={{ color: 'var(--fg-primary)' }}>{readout.open.toFixed(2)}</strong></span>
            <span>高 <strong style={{ color: 'var(--up)' }}>{readout.high.toFixed(2)}</strong></span>
            <span>低 <strong style={{ color: 'var(--down)' }}>{readout.low.toFixed(2)}</strong></span>
            <span>
              收{' '}
              <strong
                style={{
                  color:
                    readout.pctChange == null
                      ? 'var(--fg-primary)'
                      : readout.pctChange >= 0
                        ? 'var(--up)'
                        : 'var(--down)',
                }}
              >
                {readout.close.toFixed(2)}
                {readout.pctChange != null ? ` (${readout.pctChange >= 0 ? '+' : ''}${readout.pctChange.toFixed(2)}%)` : ''}
              </strong>
            </span>
            <span>VWAP <strong style={{ color: '#38bdf8' }}>{readout.vwap != null ? readout.vwap.toFixed(2) : '-'}</strong></span>
            <span>成交额 <strong style={{ color: 'var(--fg-primary)' }}>{formatAmountYuan(readout.amount)}</strong></span>
          </>
        ) : (
          <span>暂无可用的 QDC 个股日线序列</span>
        )}
      </div>

      {/* TradingView Canvas Container + Right Moving Chip Peak Strip */}
      <div
        className="rounded-xl overflow-hidden border relative flex-1"
        style={{
          borderColor: 'var(--border-subtle)',
          background: isLight ? '#ffffff' : '#0f1724',
          minHeight: 500,
        }}
      >
        {periodMode === '1m' ? (
          intradayLoading ? (
            <div className="h-[500px] flex items-center justify-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              正在只读加载当日 1 分钟分时序列…
            </div>
          ) : intradayError ? (
            <div className="h-[500px] flex items-center justify-center text-xs px-4 text-center" style={{ color: 'var(--fg-muted)' }}>
              {intradayError}
            </div>
          ) : (intradayData?.points?.length ?? 0) > 0 ? (
            <div className="w-full h-[500px] flex flex-col">
              <div className="px-3 py-1.5 text-[11px] font-mono flex items-center justify-between border-b" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fg-muted)' }}>
                <span>交易日 {intradayData?.trade_date} · 1m 分时（{intradayData?.points.length} 根）</span>
                <span>成交额 {formatAmountYuan(intradayData?.total_amount_yuan ?? 0)}</span>
              </div>
              <div ref={intradayHostRef} className="w-full flex-1" data-testid="kline-intraday-svg-chart" />
            </div>
          ) : (
            <div className="h-[500px] flex items-center justify-center text-xs" style={{ color: 'var(--fg-muted)' }}>
              暂无当日 1m 分时观测数据。
            </div>
          )
        ) : displayBars.length > 0 ? (
          <div className="flex w-full h-[500px] min-w-0">
            <div ref={containerRef} className="flex-1 min-w-0 h-[500px]" aria-label="交互式 K 线图画布" />
            {showChipPeak && (
              <ChipProfileStrip
                distribution={chipDistribution}
                priceToY={priceToY}
                height={500}
                plotTop={18}
                plotBottom={386}
                isDark={!isLight}
                width={148}
              />
            )}
          </div>
        ) : (
          <div className="h-[500px] flex items-center justify-center text-xs" style={{ color: 'var(--fg-muted)' }}>
            当前观察日区间内无可用 QDC K 线行情数据。
          </div>
        )}
      </div>

      {/* Legend & Source Contract */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs" style={{ color: 'var(--fg-muted)' }}>
        <div className="flex flex-wrap items-center gap-3.5">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-0.5 inline-block" style={{ background: '#f59e0b' }} />
            MA5
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-0.5 inline-block" style={{ background: '#a855f7' }} />
            MA20
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-0.5 inline-block" style={{ background: '#38bdf8' }} />
            VWAP（元口径实算）
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full inline-block" style={{ background: '#a855f7' }} />
            除权标记
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full inline-block" style={{ background: '#38bdf8' }} />
            财报披露
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full inline-block" style={{ background: '#f43f5e' }} />
            解禁锚点
          </span>
        </div>
        <span className="font-mono text-[11px]">
          滚轮缩放 · 拖拽平移 · 数据源 qdc_market.sqlite（{adjustMode}）
        </span>
      </div>
    </MagicCard>
  );
}
