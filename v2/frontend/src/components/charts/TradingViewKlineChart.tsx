import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
import { useTheme } from '../../features/theme/ThemeProvider';
import { computeChipDistribution } from '../../utils/chipDistribution';
import { FluidTabs, MagicCard } from '../ui';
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
}

type AdjustMode = 'hfq' | 'raw';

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

export default function TradingViewKlineChart({
  symbol,
  stockName,
  bars,
  suspensions = [],
  stIntervals = [],
}: TradingViewKlineChartProps) {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [adjustMode, setAdjustMode] = useState<AdjustMode>('hfq');
  const [showChipPeak, setShowChipPeak] = useState<boolean>(true);
  const [hovered, setHovered] = useState<NormalizedBar | null>(null);
  const [scaleVersion, setScaleVersion] = useState<number>(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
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

  const barMap = useMemo(() => {
    const map = new Map<string, NormalizedBar>();
    for (const b of normalized) map.set(b.date, b);
    return map;
  }, [normalized]);

  const barIndexMap = useMemo(() => {
    const map = new Map<string, number>();
    for (let i = 0; i < normalized.length; i++) map.set(normalized[i].date, i);
    return map;
  }, [normalized]);

  const activeChipIndex = useMemo(() => {
    if (!normalized.length) return -1;
    if (hovered) {
      const idx = barIndexMap.get(hovered.date);
      if (idx !== undefined) return idx;
    }
    return normalized.length - 1;
  }, [normalized.length, hovered, barIndexMap]);

  const chipDistribution = useMemo(() => {
    if (!showChipPeak || activeChipIndex < 0) return null;
    return computeChipDistribution(normalized, activeChipIndex);
  }, [showChipPeak, normalized, activeChipIndex]);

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
    if (!container || normalized.length === 0) return undefined;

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

    for (let i = 0; i < normalized.length; i++) {
      const b = normalized[i];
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

      const slice5 = normalized.slice(Math.max(0, i - 4), i + 1);
      ma5Data.push({
        time: t,
        value: slice5.reduce((s, x) => s + x.close, 0) / slice5.length,
      });

      if (i >= 19) {
        const slice20 = normalized.slice(i - 19, i + 1);
        ma20Data.push({
          time: t,
          value: slice20.reduce((s, x) => s + x.close, 0) / slice20.length,
        });
      }

      if (b.vwap != null && Number.isFinite(b.vwap)) {
        vwapData.push({ time: t, value: b.vwap });
      }

      if (b.exDividend) {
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
      } else if (inInterval(b.date, stIntervals, 'st_start', 'st_end') && i === normalized.length - 1) {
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
  }, [normalized, barMap, isLight, suspensions, stIntervals]);

  const readout = hovered ?? normalized[normalized.length - 1] ?? null;

  return (
    <MagicCard className="p-4 flex flex-col gap-3 h-full min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-semibold" style={{ color: 'var(--fg-muted)' }}>
            TradingView Lightweight Charts v5 · QDC 原生行情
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

        <div className="flex items-center gap-2">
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
            options={[
              { id: 'hfq', label: '后复权 hfq' },
              { id: 'raw', label: '不复权 raw' },
            ]}
            value={adjustMode}
            onChange={setAdjustMode}
            ariaLabel="K 线复权口径切换"
            layoutId={`kline-adjust-${symbol}`}
          />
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
        {normalized.length > 0 ? (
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
        </div>
        <span className="font-mono text-[11px]">
          滚轮缩放 · 拖拽平移 · 数据源 qdc_market.sqlite（{adjustMode}）
        </span>
      </div>
    </MagicCard>
  );
}
