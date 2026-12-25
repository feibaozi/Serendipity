/**
 * TradingViewKlineChart — Thin Backward-Compatible Wrapper over <ProMarketChart /> (SOP Wave 3 · Package V5).
 *
 * Preserves 100% of TradingViewKlineChartProps for StockPanel.tsx while unlocking:
 * - Default QFQ (前复权) with instant HFQ / RAW switching
 * - Multi-pane Lightweight-Charts v5.4 (Volume+MA5/10, MACD, KDJ, RSI, Main Flow, ETF Flow)
 * - 241-min standard symmetric dual-axis 1m intraday
 * - Keyboard ←/→ crosshair stepping driving ChipProfileStrip evolution
 * - Shift+Drag range measurement with Main Flow + ETF Passive Flow + Chip evolution
 * - Persistent 3-piece drawings (/api/v2/workspace/chart-drawings)
 * - Serendipity proprietary research overlays (/api/v2/stocks/{symbol}/chart-overlays)
 */
import { useEffect, useMemo, useState } from 'react';
import type { KlineEventAnchor } from '../../api/stocks';
import {
  fetchCockpitBars,
  fetchCockpitIntraday,
  type CockpitBarPoint,
  type CockpitIntradayData,
} from '../../api/workspace';
import {
  ProMarketChart,
  type ProChartPeriod,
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

function isoWeekKey(dateStr: string): string {
  const parts = dateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return dateStr;
  const d = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  const dayNum = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  const weekNo = Math.ceil(((d.getTime() - yearStart.getTime()) / 86400000 + 1) / 7);
  return `${d.getUTCFullYear()}-W${String(weekNo).padStart(2, '0')}`;
}

function aggregateBars(daily: ProKlineBar[], bucketFn: (dateStr: string) => string): ProKlineBar[] {
  if (!daily.length) return [];
  const out: ProKlineBar[] = [];
  let curKey = '';
  let bucket: ProKlineBar | null = null;
  for (const b of daily) {
    const key = bucketFn(b.time);
    if (key !== curKey || !bucket) {
      if (bucket) out.push(bucket);
      curKey = key;
      bucket = { ...b };
    } else {
      bucket.time = b.time;
      bucket.high = Math.max(bucket.high, b.high);
      bucket.low = Math.min(bucket.low, b.low);
      bucket.close = b.close;
      bucket.raw_close = b.raw_close;
      bucket.hfq_factor = b.hfq_factor;
      bucket.volume += b.volume;
      bucket.amount += b.amount;
      if (b.main_net_amount != null) {
        bucket.main_net_amount = (bucket.main_net_amount ?? 0) + b.main_net_amount;
      }
      if (b.mega_net_amount != null) {
        bucket.mega_net_amount = (bucket.mega_net_amount ?? 0) + b.mega_net_amount;
      }
      if (b.turnover_rate_pct != null) {
        bucket.turnover_rate_pct = (bucket.turnover_rate_pct ?? 0) + b.turnover_rate_pct;
      }
    }
  }
  if (bucket) out.push(bucket);
  return out;
}

export default function TradingViewKlineChart({
  symbol,
  stockName,
  bars,
  suspensions = [],
  stIntervals = [],
}: TradingViewKlineChartProps) {
  const [period, setPeriod] = useState<ProChartPeriod>('1d');
  const [intradayData, setIntradayData] = useState<CockpitIntradayData | null>(null);
  const [intradayLoading, setIntradayLoading] = useState(false);
  const [intradayError, setIntradayError] = useState<string | null>(null);
  const [flowEnrichMap, setFlowEnrichMap] = useState<Map<string, CockpitBarPoint>>(new Map());

  // Lazily enrich daily bars with main_net_amount / mega_net_amount / turnover_rate_pct (0 LLM, read-only)
  useEffect(() => {
    if (!symbol) return undefined;
    let active = true;
    setIntradayData(null);
    setIntradayError(null);

    fetchCockpitBars({
      symbol,
      period: '1d',
      limit: 360,
      assetType: 'stock',
      adjust: 'raw',
      includeFlow: true,
    })
      .then((res) => {
        if (!active || !res.ok || !res.data?.bars?.length) return;
        const m = new Map<string, CockpitBarPoint>();
        for (const pt of res.data.bars) {
          m.set(pt.trade_day.slice(0, 10), pt);
        }
        setFlowEnrichMap(m);
      })
      .catch(() => {
        // graceful: base OHLCV still renders cleanly
      });

    return () => {
      active = false;
    };
  }, [symbol]);

  const dailyBars = useMemo<ProKlineBar[]>(() => {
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
      .map((b) => {
        const d = b.date.slice(0, 10);
        const enrich = flowEnrichMap.get(d);
        const factor =
          b.hfq_factor != null && Number.isFinite(Number(b.hfq_factor)) && Number(b.hfq_factor) > 0
            ? Number(b.hfq_factor)
            : enrich?.hfq_factor ?? 1.0;
        return {
          time: d,
          open: Number(b.open),
          high: Number(b.high),
          low: Number(b.low),
          close: Number(b.close),
          raw_close: Number(b.close),
          hfq_factor: factor,
          volume: Math.max(0, Number(b.volume ?? 0)),
          amount: Math.max(0, Number(b.amount ?? 0)),
          main_net_amount: enrich?.main_net_amount ?? null,
          mega_net_amount: enrich?.mega_net_amount ?? null,
          main_net_ratio: enrich?.main_net_ratio ?? null,
          turnover_rate_pct: enrich?.turnover_rate_pct ?? null,
        };
      });
  }, [bars, flowEnrichMap]);

  const displayBars = useMemo<ProKlineBar[]>(() => {
    if (period === '1w') return aggregateBars(dailyBars, isoWeekKey);
    if (period === '1M') return aggregateBars(dailyBars, (d) => d.slice(0, 7));
    return dailyBars;
  }, [dailyBars, period]);

  // Lazy fetch 1m intraday when user switches to '1m'
  useEffect(() => {
    if (period !== '1m' || !symbol) return undefined;
    let active = true;
    const latestDay = dailyBars.length ? dailyBars[dailyBars.length - 1].time : undefined;
    setIntradayLoading(true);
    setIntradayError(null);
    fetchCockpitIntraday({ symbol, tradeDate: latestDay, freq: '1m', assetType: 'stock' })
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
  }, [period, symbol, dailyBars]);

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
      periods={['1m', '1d', '1w', '1M']}
      onPeriodChange={setPeriod}
      bars={displayBars}
      barsSourceAdjust="raw"
      defaultAdjustMode="qfq"
      intradayData={intradayData}
      intradayLoading={intradayLoading}
      intradayError={intradayError}
      autoFetchOverlays={true}
      defaultSubPanes={['volume', 'macd']}
      height={540}
      headerExtra={
        auditNote ? (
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
        ) : undefined
      }
      testId="tradingview-kline-chart"
    />
  );
}
