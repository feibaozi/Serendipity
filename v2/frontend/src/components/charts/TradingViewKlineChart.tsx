/**
 * TradingViewKlineChart — Thin Backward-Compatible Wrapper over <ProMarketChart /> (SOP Wave 3 · Package V5).
 *
 * Preserves 100% of TradingViewKlineChartProps for StockPanel.tsx while unlocking:
 * - Unified wide-history backend bars across 5m / 15m / 30m / 60m / 1d / 1w / 1M (up to 10Y daily/weekly/monthly)
 * - Adaptive per-period time range presets + custom start/end date picker (hard-capped at 4,000 bars)
 * - Double-click daily candle to drill directly into that trading day's 241-min 1m intraday chart
 * - Default QFQ (前复权) with instant HFQ / RAW switching
 * - Multi-pane Lightweight-Charts v5.4 (Volume+MA5/10, MACD, KDJ, RSI, Main Flow, ETF Flow)
 * - Keyboard ←/→ crosshair stepping driving ChipProfileStrip evolution
 * - Shift+Drag range measurement with Main Flow + ETF Passive Flow + Chip evolution
 * - Persistent 3-piece drawings (/api/v2/workspace/chart-drawings)
 * - Serendipity proprietary research overlays (/api/v2/stocks/{symbol}/chart-overlays)
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { KlineEventAnchor } from '../../api/stocks';
import {
  fetchCockpitBars,
  fetchCockpitIntraday,
  type CockpitBarPoint,
  type CockpitIntradayData,
} from '../../api/workspace';
import {
  getDefaultRangeKey,
  getDefaultVisibleBars,
  ProMarketChart,
  resolveIntradayRangeQuery,
  resolveRangeQuery,
  type ProChartPeriod,
  type ProChartRangeKey,
  type ProCustomDateRange,
  type ProIntradayRangeKey,
  type ProKlineBar,
} from './pro';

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

const ALL_STOCK_PERIODS: ProChartPeriod[] = ['1m', '5m', '15m', '30m', '60m', '1d', '1w', '1M'];

function mapCockpitPoints(points: CockpitBarPoint[]): ProKlineBar[] {
  return points
    .filter((pt) => pt.open != null && pt.high != null && pt.low != null && pt.close != null)
    .map((pt) => ({
      time: pt.trade_day,
      open: Number(pt.open),
      high: Number(pt.high),
      low: Number(pt.low),
      close: Number(pt.close),
      raw_close: pt.raw_close ?? Number(pt.close),
      hfq_factor: pt.hfq_factor ?? 1.0,
      volume: Math.max(0, Number(pt.volume ?? 0)),
      amount: Math.max(0, Number(pt.amount ?? 0)),
      main_net_amount: pt.main_net_amount ?? null,
      mega_net_amount: pt.mega_net_amount ?? null,
      main_net_ratio: pt.main_net_ratio ?? null,
      turnover_rate_pct: pt.turnover_rate_pct ?? null,
    }));
}

export default function TradingViewKlineChart({
  symbol,
  stockName,
  bars,
  suspensions = [],
  stIntervals = [],
}: TradingViewKlineChartProps) {
  const [period, setPeriod] = useState<ProChartPeriod>('1d');
  const [rangeKey, setRangeKey] = useState<ProChartRangeKey>(() => getDefaultRangeKey('1d'));
  const [customRange, setCustomRange] = useState<ProCustomDateRange | null>(null);
  const [fitRangeOnLoad, setFitRangeOnLoad] = useState<boolean>(false);

  const [intradayDate, setIntradayDate] = useState<string | null>(null);
  const [drilledFromDaily, setDrilledFromDaily] = useState(false);
  const [intradayRangeKey, setIntradayRangeKey] = useState<ProIntradayRangeKey>('1D');
  const [intradayCustomRange, setIntradayCustomRange] = useState<ProCustomDateRange | null>(null);
  const [intradayOverlaySymbols, setIntradayOverlaySymbols] = useState<string[]>([]);
  const [intradayData, setIntradayData] = useState<CockpitIntradayData | null>(null);
  const [intradayLoading, setIntradayLoading] = useState(false);
  const [intradayError, setIntradayError] = useState<string | null>(null);

  const [fetchedBars, setFetchedBars] = useState<ProKlineBar[] | null>(null);
  const [fetchedAdjust, setFetchedAdjust] = useState<'qfq' | 'hfq' | 'raw'>('qfq');
  const [rangeTruncated, setRangeTruncated] = useState(false);

  // Reset per-symbol transient state cleanly when switching stock
  useEffect(() => {
    setIntradayData(null);
    setIntradayError(null);
    setIntradayDate(null);
    setIntradayCustomRange(null);
    setDrilledFromDaily(false);
    setFetchedBars(null);
    setRangeTruncated(false);
  }, [symbol]);

  // Instant zero-flash fallback daily bars supplied by StockPanel before backend wide bars resolve
  const fallbackDailyBars = useMemo<ProKlineBar[]>(() => {
    return [...bars]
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
      .sort((a, b) => a.date.localeCompare(b.date))
      .map((b) => ({
        time: b.date.slice(0, 10),
        open: Number(b.open),
        high: Number(b.high),
        low: Number(b.low),
        close: Number(b.close),
        raw_close: Number(b.close),
        hfq_factor:
          b.hfq_factor != null && Number.isFinite(Number(b.hfq_factor)) && Number(b.hfq_factor) > 0
            ? Number(b.hfq_factor)
            : 1.0,
        volume: Math.max(0, Number(b.volume ?? 0)),
        amount: Math.max(0, Number(b.amount ?? 0)),
      }));
  }, [bars]);

  // Unified wide-history backend fetch for all candlestick periods (5m/15m/30m/60m/1d/1w/1M)
  useEffect(() => {
    if (period === '1m' || !symbol) return undefined;
    let active = true;
    const rq = resolveRangeQuery(period, rangeKey, customRange);
    fetchCockpitBars({
      symbol,
      period,
      startDate: rq.startDate,
      endDate: rq.endDate,
      limit: rq.limit,
      assetType: 'stock',
      adjust: 'qfq',
      includeFlow: period === '1d' || period === '1w' || period === '1M',
    })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data?.bars) {
          setFetchedBars(mapCockpitPoints(res.data.bars));
          setFetchedAdjust(res.data.adjust ?? 'qfq');
          setRangeTruncated(Boolean(res.data.truncated));
        } else {
          setFetchedBars(null);
          setRangeTruncated(false);
        }
      })
      .catch(() => {
        if (active) {
          setFetchedBars(null);
          setRangeTruncated(false);
        }
      });
    return () => {
      active = false;
    };
  }, [symbol, period, rangeKey, customRange]);

  // Lazy fetch 1m/multi-day intraday when user switches to '1m' (supports double-clicked historical date)
  useEffect(() => {
    if (period !== '1m' || !symbol) return undefined;
    let active = true;
    const latestDay =
      (fetchedBars && fetchedBars.length ? fetchedBars[fetchedBars.length - 1].time.slice(0, 10) : undefined) ||
      (fallbackDailyBars.length ? fallbackDailyBars[fallbackDailyBars.length - 1].time : undefined);
    const targetDay = intradayDate || latestDay;
    const iq = resolveIntradayRangeQuery(intradayRangeKey, intradayCustomRange, targetDay);
    setIntradayLoading(true);
    setIntradayError(null);
    fetchCockpitIntraday({
      symbol,
      tradeDate: iq.tradeDate,
      startDate: iq.startDate,
      endDate: iq.endDate,
      days: iq.days,
      freq: '1m',
      assetType: 'stock',
      overlaySymbols: intradayOverlaySymbols,
      includeFlow: true,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setIntradayError(res.error || '分时数据暂不可用');
          setIntradayData(null);
          return;
        }
        setIntradayData(res.data);
      })
      .catch((err) => {
        if (!active) return;
        setIntradayError(err instanceof Error ? err.message : '加载分时失败');
        setIntradayData(null);
      })
      .finally(() => {
        if (active) setIntradayLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    period,
    symbol,
    intradayDate,
    intradayRangeKey,
    intradayCustomRange,
    intradayOverlaySymbols,
    fallbackDailyBars,
    fetchedBars,
  ]);

  const handlePeriodChange = useCallback(
    (next: ProChartPeriod) => {
      setPeriod(next);
      if (next !== '1m') {
        setDrilledFromDaily(false);
        setRangeKey(getDefaultRangeKey(next));
        setCustomRange(null);
        setFitRangeOnLoad(false);
        setFetchedBars(null);
        setRangeTruncated(false);
      } else if (!drilledFromDaily) {
        setIntradayDate(null);
      }
    },
    [drilledFromDaily],
  );

  const displayBars = useMemo<ProKlineBar[]>(() => {
    if (fetchedBars !== null) return fetchedBars;
    if (period === '1d') return fallbackDailyBars;
    return [];
  }, [fetchedBars, period, fallbackDailyBars]);

  const displaySourceAdjust = fetchedBars !== null ? fetchedAdjust : 'raw';

  const auditNote = useMemo(() => {
    const flags: string[] = [];
    if (suspensions.length > 0) flags.push(`停牌${suspensions.length}`);
    if (stIntervals.length > 0) flags.push(`ST${stIntervals.length}`);
    return flags.join(' · ');
  }, [suspensions.length, stIntervals.length]);

  return (
    <ProMarketChart
      symbol={symbol}
      name={stockName}
      assetType="stock"
      period={period}
      periods={ALL_STOCK_PERIODS}
      onPeriodChange={handlePeriodChange}
      onDrillIntraday={(clickedDay) => {
        setIntradayDate(clickedDay);
        setIntradayRangeKey('1D');
        setIntradayCustomRange(null);
        setDrilledFromDaily(true);
        setPeriod('1m');
      }}
      rangeKey={rangeKey}
      onRangeKeyChange={(next) => {
        setRangeKey(next);
        if (next !== 'CUSTOM') {
          setCustomRange(null);
          setFitRangeOnLoad(true);
        }
      }}
      customRange={customRange}
      onCustomRangeChange={(next) => {
        setCustomRange(next);
        if (next) {
          setRangeKey('CUSTOM');
          setFitRangeOnLoad(true);
        } else {
          setRangeKey(getDefaultRangeKey(period));
          setFitRangeOnLoad(false);
        }
      }}
      rangeTruncated={rangeTruncated}
      defaultVisibleBars={getDefaultVisibleBars(period)}
      fitContentOnLoad={fitRangeOnLoad}
      bars={displayBars}
      barsSourceAdjust={displaySourceAdjust}
      defaultAdjustMode="qfq"
      intradayData={intradayData}
      intradayLoading={intradayLoading}
      intradayError={intradayError}
      intradayRangeKey={intradayRangeKey}
      onIntradayRangeKeyChange={(next) => {
        setIntradayRangeKey(next);
        if (next !== 'CUSTOM') setIntradayCustomRange(null);
      }}
      intradayCustomRange={intradayCustomRange}
      onIntradayCustomRangeChange={(next) => {
        setIntradayCustomRange(next);
        setIntradayRangeKey(next ? 'CUSTOM' : '1D');
      }}
      intradayOverlaySymbols={intradayOverlaySymbols}
      onIntradayOverlaySymbolsChange={setIntradayOverlaySymbols}
      autoFetchOverlays={true}
      defaultSubPanes={['volume', 'macd']}
      height={540}
      headerExtra={
        <div className="flex flex-wrap items-center gap-1.5">
          {period === '1m' && drilledFromDaily && (
            <button
              type="button"
              className="quiet-button px-2 py-0.5 text-[11px] font-semibold"
              onClick={() => {
                setDrilledFromDaily(false);
                setIntradayDate(null);
                setPeriod('1d');
              }}
              data-testid="stock-kline-back-to-daily"
            >
              ← 返回日K（{intradayData?.trade_date || intradayDate}）
            </button>
          )}
          {period === '1d' && (
            <span className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
              双击蜡烛进当日分时
            </span>
          )}
          {auditNote && (
            <span
              className="px-2 py-0.5 rounded text-[10.5px] font-semibold border"
              style={{
                background: 'rgba(245, 158, 11, 0.14)',
                borderColor: 'rgba(245, 158, 11, 0.4)',
                color: 'var(--gold)',
              }}
            >
              {auditNote}
            </span>
          )}
        </div>
      }
      testId="tradingview-kline-chart"
    />
  );
}
