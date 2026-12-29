import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Layers,
  LineChart as LineChartIcon,
  RefreshCw,
  Search,
  Sparkles,
} from 'lucide-react';
import {
  fetchCockpitBars,
  fetchCockpitInstruments,
  fetchCockpitIntraday,
  fetchCockpitMacroSeries,
  fetchCockpitStatus,
  type CockpitBarsData,
  type CockpitInstrumentCatalog,
  type CockpitInstrumentItem,
  type CockpitIntradayData,
  type CockpitMacroDay,
  type CockpitStatusData,
} from '../../api/workspace';
import {
  ProMarketChart,
  ProMultiKlineCompare,
  fmtPrice,
  getAssetPricePrecision,
  getDefaultRangeKey,
  getDefaultVisibleBars,
  resolveIntradayRangeQuery,
  resolveRangeQuery,
  type ProChartRangeKey,
  type ProCustomDateRange,
  type ProIntradayRangeKey,
  type ProKlineBar,
} from '../../components/charts/pro';
import { FluidTabs, MagicCard } from '../../components/ui';
import { useTheme } from '../theme/ThemeProvider';
import {
  fetchStockCompare,
  type CompareCarryContext,
  type CompareFreq,
  type StockCompareData,
} from '../../api/stocks';
import {
  TerminalOverlayStatsStrip,
  TerminalOverlayToolbar,
} from './TerminalOverlayControls';

const MarketCapitalMatrix = lazy(() => import('./MarketCapitalMatrix'));

export interface MarketTerminalSyncState {
  symbol?: string;
  mode?: ChartMode;
  intradayDate?: string;
  seq: number;
}

export interface MarketTerminalViewProps {
  initialSymbol?: string;
  tradeDate?: string;
  externalSync?: MarketTerminalSyncState;
  onSelectTradeDate?: (nextDate: string) => void;
  onPickStock?: (code: string) => void;
  onCarryToCompare?: (ctx: CompareCarryContext) => void;
  onTerminalStateChange?: (detail: {
    symbol: string;
    mode: ChartMode;
    intradayDate?: string;
    label: string;
  }) => void;
}

type ChartMode = '1d' | '1w' | '1M' | '1m' | '5m' | '15m' | '30m' | '60m';
type MainOverlay = 'ma' | 'boll' | 'none';
type TechPane = 'vol' | 'macd' | 'kdj' | 'rsi';
type IntradayMainOverlay = 'vwap' | 'boll' | 'ma';
type IntradaySubPane = 'vol' | 'macd' | 'kdj' | 'rsi' | 'flow';

function fmtYuan(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  const sign = val > 0 ? '+' : '';
  if (abs >= 1e12) return `${sign}${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${sign}${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}${(val / 1e4).toFixed(1)}万`;
  return `${sign}${val.toFixed(0)}`;
}

function fmtAmountPlain(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '--';
  const abs = Math.abs(val);
  if (abs >= 1e12) return `${(val / 1e12).toFixed(2)}万亿`;
  if (abs >= 1e8) return `${(val / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(val / 1e4).toFixed(1)}万`;
  return val.toFixed(0);
}

function fmtPct(val: number | null | undefined, signed = true): string {
  if (val == null || !Number.isFinite(val)) return '--';
  return `${signed && val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

export default function MarketTerminalView({
  initialSymbol = '000001.XSHG',
  tradeDate,
  externalSync,
  onSelectTradeDate,
  onPickStock,
  onCarryToCompare,
  onTerminalStateChange,
}: MarketTerminalViewProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const [symbol, setSymbol] = useState<string>(initialSymbol);
  const [assetType, setAssetType] = useState<'auto' | 'index' | 'etf' | 'stock'>('auto');
  const [mode, setMode] = useState<ChartMode>('1d');
  const [rangeKey, setRangeKey] = useState<ProChartRangeKey>(() => getDefaultRangeKey('1d'));
  const [customRange, setCustomRange] = useState<ProCustomDateRange | null>(null);
  const [fitRangeOnLoad, setFitRangeOnLoad] = useState<boolean>(false);
  const [mainOverlay, setMainOverlay] = useState<MainOverlay>('ma');
  const [showChipPeak, setShowChipPeak] = useState<boolean>(true);
  const [techPane, setTechPane] = useState<TechPane>('macd');
  const [intradayMainOverlay, setIntradayMainOverlay] = useState<IntradayMainOverlay>('vwap');
  const [intradaySubPane, setIntradaySubPane] = useState<IntradaySubPane>('macd');
  const [macroOverlay, setMacroOverlay] = useState<string>('avg_winner_rate');
  const [replayDate, setReplayDate] = useState<string>(tradeDate || '');
  const [intradayDate, setIntradayDate] = useState<string>(tradeDate || '');
  const [drilledFromDaily, setDrilledFromDaily] = useState<boolean>(false);
  const [intradayRangeKey, setIntradayRangeKey] = useState<ProIntradayRangeKey>('1D');
  const [intradayCustomRange, setIntradayCustomRange] = useState<ProCustomDateRange | null>(null);
  const [intradayOverlaySymbols, setIntradayOverlaySymbols] = useState<string[]>([]);

  const [statusData, setStatusData] = useState<CockpitStatusData | null>(null);
  const [catalog, setCatalog] = useState<CockpitInstrumentCatalog | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [barsData, setBarsData] = useState<CockpitBarsData | null>(null);
  const [intradayData, setIntradayData] = useState<CockpitIntradayData | null>(null);
  const [macroRecent, setMacroRecent] = useState<CockpitMacroDay[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // CK4: Multi-asset K-line overlay comparison state (unlimited stocks / indices / ETFs)
  const [overlaySymbols, setOverlaySymbols] = useState<string[]>([]);
  const [overlayData, setOverlayData] = useState<StockCompareData | null>(null);
  const [overlayLoading, setOverlayLoading] = useState<boolean>(false);

  // Sync external initialSymbol changes (e.g. clicking an index card on Overview Cockpit)
  useEffect(() => {
    if (initialSymbol) {
      setSymbol(initialSymbol);
      setAssetType('auto');
    }
  }, [initialSymbol]);

  // Restore terminal state when navigating via Back/Forward history
  useEffect(() => {
    if (!externalSync || externalSync.seq <= 0) return;
    const targetSymbol = externalSync.symbol || initialSymbol;
    if (targetSymbol) {
      setSymbol(targetSymbol);
      setAssetType('auto');
    }
    if (externalSync.mode) {
      setMode(externalSync.mode);
      if (externalSync.mode === '1m') {
        if (externalSync.intradayDate) {
          setIntradayDate(externalSync.intradayDate);
          setDrilledFromDaily(true);
        }
      } else {
        setDrilledFromDaily(false);
      }
    }
  }, [externalSync, initialSymbol]);

  // Sync external tradeDate if changed from top-level brief
  useEffect(() => {
    if (tradeDate && !drilledFromDaily) {
      setReplayDate(tradeDate);
      setIntradayDate(tradeDate);
    }
  }, [tradeDate, drilledFromDaily]);

  // Load status + catalog on mount
  useEffect(() => {
    let active = true;
    fetchCockpitStatus()
      .then((res) => {
        if (!active || !res.data) return;
        setStatusData(res.data);
        if (!replayDate && res.data.latest_trade_day) {
          setReplayDate(res.data.latest_trade_day);
          setIntradayDate(res.data.latest_trade_day);
        }
      })
      .catch(() => {});
    fetchCockpitInstruments()
      .then((res) => {
        if (active && res.data) setCatalog(res.data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Debounced instrument search
  useEffect(() => {
    const timer = window.setTimeout(() => {
      fetchCockpitInstruments(searchQuery || undefined)
        .then((res) => {
          if (res.data) setCatalog(res.data);
        })
        .catch(() => {});
    }, 180);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  // Fetch macro snapshot for active replay date
  useEffect(() => {
    let active = true;
    const effectiveEnd = (mode === '1m' ? intradayDate : replayDate) || undefined;
    fetchCockpitMacroSeries({ endDate: effectiveEnd, limit: 5 })
      .then((res) => {
        if (active && res.data) setMacroRecent(res.data.items);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [replayDate, intradayDate, mode]);

  const handleModeChange = useCallback((next: ChartMode) => {
    setMode(next);
    if (next !== '1m') {
      setDrilledFromDaily(false);
      setRangeKey(getDefaultRangeKey(next));
      setCustomRange(null);
      setFitRangeOnLoad(false);
    }
  }, []);

  // Fetch K-line or Intraday data
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    if (mode === '1m') {
      const iq = resolveIntradayRangeQuery(
        intradayRangeKey,
        intradayCustomRange,
        intradayDate || replayDate || undefined,
      );
      fetchCockpitIntraday({
        symbol,
        tradeDate: iq.tradeDate,
        startDate: iq.startDate,
        endDate: iq.endDate,
        days: iq.days,
        freq: '1m',
        assetType,
        overlaySymbols: intradayOverlaySymbols,
        includeFlow: true,
      })
        .then((res) => {
          if (!active) return;
          if (!res.ok || !res.data) {
            setError(res.error || '分时数据加载失败');
          } else {
            setIntradayData(res.data);
            if (res.data.trade_date && !intradayDate) {
              setIntradayDate(res.data.trade_date);
            }
          }
        })
        .catch((err: Error) => {
          if (active) setError(err.message);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    } else {
      const rq = resolveRangeQuery(mode, rangeKey, customRange, replayDate || undefined);
      fetchCockpitBars({
        symbol,
        period: mode,
        startDate: rq.startDate,
        endDate: rq.endDate,
        limit: rq.limit,
        assetType,
        overlay: macroOverlay || undefined,
        adjust: 'qfq',
        includeFlow: true,
      })
        .then((res) => {
          if (!active) return;
          if (!res.ok || !res.data) {
            setError(res.error || 'K线数据加载失败');
          } else {
            setBarsData(res.data);
          }
        })
        .catch((err: Error) => {
          if (active) setError(err.message);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }
    return () => {
      active = false;
    };
  }, [
    symbol,
    assetType,
    mode,
    rangeKey,
    customRange,
    replayDate,
    intradayDate,
    intradayRangeKey,
    intradayCustomRange,
    intradayOverlaySymbols,
    macroOverlay,
    intradaySubPane,
  ]);

  const isIntraday = mode === '1m';
  const compareFreq: CompareFreq = mode;
  const overlayIntradayDays =
    intradayRangeKey === '5D'
      ? 5
      : intradayRangeKey === '3D'
        ? 3
        : intradayRangeKey === '10D'
          ? 10
          : intradayRangeKey === '20D'
            ? 20
            : 1;

  // Fetch multi-symbol overlay comparison when >= 1 overlay symbol is active (0 LLM, read-only)
  const overlayKey = overlaySymbols.join(',');
  const overlayPresetWindow = useMemo<'6m' | '1y' | '3y' | '5y' | 'all' | null>(() => {
    if (rangeKey === '6M') return '6m';
    if (rangeKey === '1Y') return '1y';
    if (rangeKey === '3Y') return '3y';
    if (rangeKey === '5Y') return '5y';
    if (rangeKey === 'ALL') return 'all';
    if (rangeKey === 'CUSTOM') return null;
    return '1y';
  }, [rangeKey]);
  useEffect(() => {
    if (overlaySymbols.length === 0) {
      setOverlayData(null);
      return undefined;
    }
    let active = true;
    setOverlayLoading(true);
    const allSyms = [symbol, ...overlaySymbols.filter((s) => s !== symbol)];
    const useCustom = compareFreq !== '1m' && rangeKey === 'CUSTOM' && customRange;
    fetchStockCompare({
      symbols: allSyms,
      freq: compareFreq,
      window_days: compareFreq === '1d' ? 250 : 120,
      preset_window: compareFreq !== '1m' && !useCustom ? overlayPresetWindow : null,
      start_date: useCustom ? customRange.startDate : null,
      end_date: useCustom
        ? customRange.endDate
        : compareFreq !== '1m' && replayDate
          ? replayDate
          : null,
      intraday_date: compareFreq === '1m' ? intradayDate || replayDate || null : null,
      intraday_days: compareFreq === '1m' ? overlayIntradayDays : 1,
      benchmark: symbol,
      adjust: 'qfq',
      metrics: ['period_return_pct', 'excess_return_pct', 'max_drawdown_pct', 'amount_yuan'],
      include_radar: false,
    })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setOverlayData(res.data);
        } else {
          setOverlayData(null);
        }
      })
      .catch(() => {
        if (active) setOverlayData(null);
      })
      .finally(() => {
        if (active) setOverlayLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    symbol,
    overlayKey,
    compareFreq,
    overlayIntradayDays,
    overlayPresetWindow,
    rangeKey,
    customRange,
    replayDate,
    intradayDate,
  ]);

  const overlayNames = useMemo(() => {
    const m = new Map<string, string>();
    for (const item of catalog?.indices ?? []) m.set(item.symbol, item.name);
    for (const item of catalog?.featured_etfs ?? []) m.set(item.symbol, item.name);
    for (const item of catalog?.active_etfs ?? []) m.set(item.symbol, item.name);
    for (const a of overlayData?.assets ?? overlayData?.stocks ?? []) m.set(a.symbol, a.name);
    if (barsData?.name) m.set(symbol, barsData.name);
    return m;
  }, [catalog, overlayData, barsData?.name, symbol]);

  const handleToggleOverlaySymbol = useCallback(
    (targetSym: string) => {
      if (targetSym === symbol) return;
      setOverlaySymbols((prev) =>
        prev.includes(targetSym) ? prev.filter((s) => s !== targetSym) : [...prev, targetSym],
      );
    },
    [symbol],
  );

  const handleApplyOverlayPack = useCallback(
    (packSyms: readonly string[]) => {
      setOverlaySymbols((prev) => {
        const next = new Set(prev);
        for (const s of packSyms) {
          if (s !== symbol) next.add(s);
        }
        return Array.from(next);
      });
    },
    [symbol],
  );

  const carryContext = useMemo<CompareCarryContext>(
    () => ({
      symbols: [symbol, ...overlaySymbols.filter((s) => s !== symbol)],
      freq: compareFreq,
      endDate: !isIntraday && replayDate ? replayDate : undefined,
      intradayDate: isIntraday ? intradayDate || replayDate || undefined : undefined,
      benchmark: symbol,
    }),
    [symbol, overlaySymbols, compareFreq, isIntraday, replayDate, intradayDate],
  );

  const recentDates = statusData?.recent_dates ?? [];
  const activeDateIdx = recentDates.indexOf(replayDate);
  const canStepPrevDay = activeDateIdx >= 0 && activeDateIdx + 1 < recentDates.length;
  const canStepNextDay = activeDateIdx > 0;

  const handleStepGlobalDate = (delta: -1 | 1) => {
    if (delta === -1 && canStepPrevDay) {
      const next = recentDates[activeDateIdx + 1];
      setReplayDate(next);
      setIntradayDate(next);
      onSelectTradeDate?.(next);
    } else if (delta === 1 && canStepNextDay) {
      const next = recentDates[activeDateIdx - 1];
      setReplayDate(next);
      setIntradayDate(next);
      onSelectTradeDate?.(next);
    }
  };

  const handleSelectInstrument = (item: CockpitInstrumentItem) => {
    setSymbol(item.symbol);
    setAssetType(item.asset_type);
    onTerminalStateChange?.({
      symbol: item.symbol,
      mode,
      intradayDate: mode === '1m' ? intradayDate : undefined,
      label: `${item.name || item.symbol}${mode === '1m' ? ` · ${intradayDate || ''} 分时` : ''}`,
    });
  };

  const handleDrillIntoIntraday = (clickedDay: string) => {
    if (!clickedDay) return;
    setIntradayDate(clickedDay);
    setIntradayRangeKey('1D');
    setIntradayCustomRange(null);
    setDrilledFromDaily(true);
    setMode('1m');
    onTerminalStateChange?.({
      symbol,
      mode: '1m',
      intradayDate: clickedDay,
      label: `${symbol} · ${clickedDay} 分时`,
    });
  };

  const handleBackToDaily = () => {
    setDrilledFromDaily(false);
    setMode('1d');
    onTerminalStateChange?.({
      symbol,
      mode: '1d',
      label: `${symbol} · 日K`,
    });
  };

  const isOverlayActive = overlaySymbols.length > 0;

  const proSingleBars = useMemo<ProKlineBar[]>(() => {
    const raw = barsData?.bars ?? [];
    const ovMap = new Map<string, number | null>(
      (barsData?.overlay_series ?? []).map((p) => [p.trade_day.slice(0, 10), p.value]),
    );
    const out: ProKlineBar[] = [];
    for (const b of raw) {
      if (b.open == null || b.high == null || b.low == null || b.close == null) continue;
      out.push({
        time: b.trade_day,
        open: Number(b.open),
        high: Number(b.high),
        low: Number(b.low),
        close: Number(b.close),
        raw_close: b.raw_close ?? null,
        hfq_factor: b.hfq_factor ?? 1.0,
        volume: Math.max(0, Number(b.volume ?? 0)),
        amount: Math.max(0, Number(b.amount ?? 0)),
        main_net_amount: b.main_net_amount ?? null,
        mega_net_amount: b.mega_net_amount ?? null,
        main_net_ratio: b.main_net_ratio ?? null,
        turnover_rate_pct: b.turnover_rate_pct ?? null,
        macro_overlay_value: ovMap.get(b.trade_day.slice(0, 10)) ?? null,
      });
    }
    return out;
  }, [barsData]);

  const resolvedAssetKind = barsData?.asset_type ?? intradayData?.asset_type ?? (assetType === 'auto' ? 'index' : assetType);
  const pricePrecision = getAssetPricePrecision(resolvedAssetKind, symbol);

  const headerTitle = isIntraday ? intradayData?.name || symbol : barsData?.name || symbol;
  const latestPrice = isIntraday
    ? intradayData?.points?.[intradayData.points.length - 1]?.close
    : barsData?.latest_bar?.close;
  const latestPct = isIntraday
    ? intradayData?.points?.[intradayData.points.length - 1]?.pct_chg
    : barsData?.latest_bar?.pct_chg;
  const pctStyle =
    latestPct == null
      ? { color: 'var(--fg-muted)' }
      : latestPct >= 0
        ? { color: 'var(--up)' }
        : { color: 'var(--down)' };

  const macroLatest = macroRecent.length ? macroRecent[macroRecent.length - 1] : null;
  const latestMarginDay = [...macroRecent].reverse().find((d) => d.margin_balance != null) ?? null;
  const latestChipsDay = [...macroRecent].reverse().find((d) => d.avg_winner_rate != null) ?? null;

  return (
    <div className="space-y-4" data-panel="market-terminal-view">
      {/* Global Replay Date Timeline Bar */}
      <MagicCard className="p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="inline-flex items-center gap-1.5 text-xs font-bold px-2.5 py-1 rounded-lg"
            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
          >
            <Calendar size={13} />
            全局复盘时空轴
          </span>
          <button
            type="button"
            className="quiet-button px-2 py-1 text-xs"
            disabled={!canStepPrevDay}
            onClick={() => handleStepGlobalDate(-1)}
            title="切换至上一个交易日"
          >
            <ChevronLeft size={14} />
          </button>
          <input
            type="date"
            aria-label="复盘交易日"
            value={replayDate}
            onChange={(e) => {
              const next = e.target.value;
              setReplayDate(next);
              setIntradayDate(next);
              if (next) onSelectTradeDate?.(next);
            }}
            className="px-2.5 py-1 rounded-lg border text-xs font-semibold tabular"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg-primary)',
            }}
          />
          <button
            type="button"
            className="quiet-button px-2 py-1 text-xs"
            disabled={!canStepNextDay}
            onClick={() => handleStepGlobalDate(1)}
            title="切换至下一个交易日"
          >
            <ChevronRight size={14} />
          </button>
          {statusData?.latest_trade_day && replayDate !== statusData.latest_trade_day && (
            <button
              type="button"
              className="quiet-button text-xs px-2.5 py-1"
              onClick={() => {
                const latest = statusData.latest_trade_day || '';
                setReplayDate(latest);
                setIntradayDate(latest);
                setDrilledFromDaily(false);
                if (latest) onSelectTradeDate?.(latest);
              }}
            >
              回到最新 ({statusData.latest_trade_day})
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
          <span>
            派生加速库：
            <strong style={{ color: statusData?.ready ? 'var(--down)' : 'var(--gold)' }}>
              {statusData?.ready
                ? `就绪 (${statusData.first_trade_day} ~ ${statusData.latest_trade_day} · ${statusData.available_dates_count}日)`
                : '待同步（请执行盘后一键更新）'}
            </strong>
          </span>
          <span>分时原卷：DuckDB 零拷贝直读</span>
        </div>
      </MagicCard>

      {/* L2 Hero-Rail: Left Primary Chart Stage (~72%) + Right Sticky Control & Readout Rail (~28%) */}
      <section
        className="sp-hero-rail terminal-hero-rail"
        data-testid="market-terminal-hero-rail"
        style={{ '--sp-aside-w': 'clamp(320px, 28%, 390px)' } as React.CSSProperties}
        aria-label="行情深度主图与粘性控制读数轨"
      >
        {/* Left Main Chart Column */}
        <div className="min-w-0 space-y-3">
          <MagicCard className="p-4 space-y-3" data-panel="market-terminal-chart-stage">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-baseline gap-2.5">
                <LineChartIcon size={16} style={{ color: 'var(--accent)' }} />
                <h3 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
                  {headerTitle}
                </h3>
                <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
                  {symbol}
                </span>
                <strong className="text-lg font-extrabold tabular" style={pctStyle}>
                  {fmtPrice(latestPrice, pricePrecision)}
                </strong>
                <span className="text-sm font-bold tabular" style={pctStyle}>
                  {fmtPct(latestPct)}
                </span>
                {loading && <RefreshCw size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />}
                {onPickStock && barsData?.asset_type === 'stock' && (
                  <button
                    type="button"
                    className="quiet-button px-2.5 py-0.5 text-xs font-semibold"
                    data-action="terminal-jump-stock-research"
                    onClick={() => {
                      const m = symbol.match(/(\d{6})/);
                      onPickStock(m ? m[1] : symbol);
                    }}
                  >
                    进入该股深度尽调 →
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <FluidTabs<ChartMode>
                  size="sm"
                  layoutId="terminal-chart-mode"
                  ariaLabel="行情周期切换"
                  value={mode}
                  onChange={handleModeChange}
                  options={[
                    { id: '1m', label: '分时 1m' },
                    { id: '5m', label: '5m' },
                    { id: '15m', label: '15m' },
                    { id: '30m', label: '30m' },
                    { id: '60m', label: '60m' },
                    { id: '1d', label: '日K' },
                    { id: '1w', label: '周K' },
                    { id: '1M', label: '月K' },
                  ]}
                />
              </div>
            </div>

            {/* Drilldown Banner when viewing historical intraday */}
            {isIntraday && (
              <div
                className="rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs border"
                style={{
                  background: 'var(--accent-soft)',
                  borderColor: 'var(--accent)',
                  color: 'var(--fg-primary)',
                }}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Clock size={14} style={{ color: 'var(--accent)' }} />
                  {(intradayData?.days_count ?? 1) > 1 ? (
                    <span>
                      正在查看 <strong>{intradayData?.start_date} ~ {intradayData?.end_date}</strong> 连续{' '}
                      <strong>{intradayData?.days_count}</strong> 日分时
                      {intradayData?.points?.length
                        ? `（${intradayData.effective_freq ?? '1m'} · ${intradayData.points.length.toLocaleString()} 根 · 成交额 ${fmtAmountPlain(intradayData.total_amount_yuan)}）`
                        : ''}
                    </span>
                  ) : (
                    <span>
                      正在回放 <strong>{intradayData?.trade_date || intradayDate}</strong> 1 分钟分时
                      {intradayData?.points?.length ? `（${intradayData.points.length} 根 · 成交额 ${fmtAmountPlain(intradayData.total_amount_yuan)}）` : ''}
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {(intradayData?.days_count ?? 1) <= 1 && (
                    <>
                      <button
                        type="button"
                        className="quiet-button px-2 py-0.5 text-xs"
                        disabled={!intradayData?.prev_trade_date}
                        onClick={() => intradayData?.prev_trade_date && setIntradayDate(intradayData.prev_trade_date)}
                      >
                        ← 前一日分时
                      </button>
                      <button
                        type="button"
                        className="quiet-button px-2 py-0.5 text-xs"
                        disabled={!intradayData?.next_trade_date}
                        onClick={() => intradayData?.next_trade_date && setIntradayDate(intradayData.next_trade_date)}
                      >
                        后一日分时 →
                      </button>
                    </>
                  )}
                  {intradayData?.trade_date && intradayData.trade_date !== replayDate && (
                    <button
                      type="button"
                      className="quiet-button px-2 py-0.5 text-xs"
                      onClick={() => {
                        if (intradayData.trade_date) {
                          setReplayDate(intradayData.trade_date);
                          onSelectTradeDate?.(intradayData.trade_date);
                        }
                      }}
                    >
                      同步全站复盘日
                    </button>
                  )}
                  <button
                    type="button"
                    className="primary-button px-2.5 py-0.5 text-xs inline-flex items-center gap-1"
                    onClick={handleBackToDaily}
                  >
                    <ArrowLeft size={12} />
                    返回日K
                  </button>
                </div>
              </div>
            )}

            {mode === '1d' && (
              <div className="text-[11px] flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
                <Sparkles size={12} style={{ color: 'var(--accent)' }} />
                <span>交互提示：鼠标移至日 K 线任意一天蜡烛图并<strong>双击</strong>，即可瞬间钻入对应日的 1 分钟历史分时图。</span>
              </div>
            )}

            {error && (
              <div className="text-xs px-3 py-2 rounded-lg" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--up)' }}>
                {error}
              </div>
            )}

            {/* CK4: Multi-Asset K-Line Overlay Toolbar (unlimited stocks / indices / ETFs) */}
            <TerminalOverlayToolbar
              mainSymbol={symbol}
              overlaySymbols={overlaySymbols}
              overlayNames={overlayNames}
              loading={overlayLoading}
              isIntraday={isIntraday}
              rangeKey={rangeKey}
              onRangeKeyChange={(next) => {
                setRangeKey(next);
                if (next !== 'CUSTOM') {
                  setCustomRange(null);
                  setFitRangeOnLoad(true);
                }
              }}
              intradayRangeKey={intradayRangeKey}
              onIntradayRangeKeyChange={(next) => {
                setIntradayRangeKey(next);
                if (next !== 'CUSTOM') setIntradayCustomRange(null);
              }}
              onApplyPack={handleApplyOverlayPack}
              onAddOverlaySymbol={handleToggleOverlaySymbol}
              onRemoveOverlay={(s) => setOverlaySymbols((prev) => prev.filter((x) => x !== s))}
              onClearOverlays={() => setOverlaySymbols([])}
            />

            {/* Unified ProMarketChart (single-asset mode) vs CK4 ProMultiKlineCompare (overlay mode) */}
            {!isOverlayActive ? (
              <ProMarketChart
                symbol={symbol}
                name={headerTitle}
                assetType={resolvedAssetKind}
                period={mode}
                periods={['1m', '5m', '15m', '30m', '60m', '1d', '1w', '1M']}
                onPeriodChange={handleModeChange}
                onDrillIntraday={handleDrillIntoIntraday}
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
                    setRangeKey(getDefaultRangeKey(mode));
                    setFitRangeOnLoad(false);
                  }
                }}
                rangeTruncated={Boolean(barsData?.truncated)}
                defaultVisibleBars={getDefaultVisibleBars(mode)}
                fitContentOnLoad={fitRangeOnLoad}
                bars={proSingleBars}
                barsSourceAdjust={barsData?.adjust ?? 'qfq'}
                defaultAdjustMode="qfq"
                intradayData={intradayData}
                intradayLoading={loading && isIntraday}
                intradayError={isIntraday ? error : null}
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
                autoFetchOverlays={resolvedAssetKind === 'stock'}
                defaultSubPanes={
                  resolvedAssetKind === 'stock'
                    ? ['volume', 'macd', 'main_flow']
                    : macroOverlay
                      ? ['volume', 'macd', 'macro_anchor']
                      : ['volume', 'macd']
                }
                macroOverlayLabel={barsData?.overlay?.label || '市场底盘'}
                height={540}
                testId="market-terminal-pro-chart"
              />
            ) : (
              <ProMultiKlineCompare
                data={overlayData}
                symbols={[symbol, ...overlaySymbols.filter((s) => s !== symbol)]}
                isDark={isDark}
                defaultViewMode="overlay_kline"
                title={`${headerTitle} · 多标的 K 线叠加对比 (${overlaySymbols.length + 1})`}
                height={500}
                loading={overlayLoading}
                testId="market-terminal-overlay-frame"
              />
            )}

            {/* C5: Compact Multi-Index / ETF Comparison Stats Strip + Carry to 04 */}
            {overlaySymbols.length > 0 && (
              <TerminalOverlayStatsStrip
                data={overlayData}
                mainSymbol={symbol}
                carryContext={carryContext}
                onCarryToCompare={onCarryToCompare}
              />
            )}

            {/* Intraday Tick-Level Flow Summary Strip */}
            {isIntraday && intradaySubPane === 'flow' && intradayData?.intraday_flow?.ready && intradayData.intraday_flow.summary && (
              <div
                className="rounded-xl border p-3 space-y-2 text-xs"
                style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                data-panel="intraday-tick-flow-summary"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold" style={{ color: 'var(--fg-primary)' }}>
                    {intradayData.intraday_flow.scope_label}（{intradayData.intraday_flow.tick_count.toLocaleString('zh-CN')} 笔）
                  </span>
                  <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    红线=主力(超大+大) · 橙虚线=超大单 · 蓝点线=小单
                    {intradayData.intraday_flow.summary.broad_etf_net != null ? ' · 绿线=宽基ETF护盘流' : ''}
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 tabular">
                  {[
                    { label: '主力累计净买', val: intradayData.intraday_flow.summary.main_net },
                    { label: '超大单(≥100万)', val: intradayData.intraday_flow.summary.mega_net },
                    { label: '大单(20-100万)', val: intradayData.intraday_flow.summary.large_net },
                    { label: '中单(4-20万)', val: intradayData.intraday_flow.summary.mid_net },
                    { label: '小单(<4万)', val: intradayData.intraday_flow.summary.small_net },
                    intradayData.intraday_flow.summary.broad_etf_net != null
                      ? { label: '核心宽基ETF净买', val: intradayData.intraday_flow.summary.broad_etf_net }
                      : { label: '全量主动净买', val: intradayData.intraday_flow.summary.total_net },
                  ].map((cell) => (
                    <div
                      key={cell.label}
                      className="rounded-lg px-2.5 py-1.5 border"
                      style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
                    >
                      <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>{cell.label}</div>
                      <div
                        className="text-xs font-extrabold mt-0.5"
                        style={{ color: (cell.val ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                      >
                        {fmtYuan(cell.val)}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  {intradayData.intraday_flow.methodology_note}
                </div>
              </div>
            )}
          </MagicCard>
        </div>

        {/* Right Sticky Control & Readout Rail */}
        <aside className="sp-sticky-rail terminal-aside-rail" data-testid="market-terminal-aside-rail" aria-label="标的快切与叠加控制轨">
          {/* 1. Instrument Quick Switcher */}
          <MagicCard className="p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                标的快切器
              </span>
              <span className="text-[10.5px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                {symbol}
              </span>
            </div>
            <div className="relative">
              <Search
                size={13}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                style={{ color: 'var(--fg-muted)' }}
              />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="搜指数 / ETF 代码或名称…"
                className="pl-7 pr-3 py-1 rounded-lg border text-xs w-full"
                style={{
                  background: 'var(--surface-2)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--fg-primary)',
                }}
              />
            </div>

            <div className="space-y-1.5">
              <div className="text-[10.5px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                核心宽基
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(catalog?.indices ?? []).map((item) => {
                  const active = item.symbol === symbol;
                  const overlaid = overlaySymbols.includes(item.symbol);
                  return (
                    <span
                      key={item.symbol}
                      className="inline-flex items-center rounded-lg border overflow-hidden"
                      style={{
                        borderColor: active ? 'var(--accent)' : overlaid ? 'rgba(56,189,248,0.5)' : 'var(--border-subtle)',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => handleSelectInstrument(item)}
                        className="px-2 py-1 text-[11px] font-semibold border-0 cursor-pointer transition-colors"
                        style={{
                          background: active ? 'var(--accent)' : 'var(--surface-2)',
                          color: active ? '#fff' : 'var(--fg-primary)',
                        }}
                      >
                        {item.name}
                      </button>
                      {!active && (
                        <button
                          type="button"
                          onClick={() => handleToggleOverlaySymbol(item.symbol)}
                          title={overlaid ? `取消叠加 ${item.name}` : `叠加 ${item.name}`}
                          className="px-1.5 py-1 text-[10px] font-bold border-0 border-l cursor-pointer"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            background: overlaid ? 'rgba(56,189,248,0.2)' : 'var(--surface-1)',
                            color: overlaid ? 'var(--accent)' : 'var(--fg-muted)',
                          }}
                          data-testid={`terminal-add-overlay-${item.symbol.split('.')[0]}`}
                        >
                          {overlaid ? '✓' : '+'}
                        </button>
                      )}
                    </span>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="text-[10.5px] font-semibold" style={{ color: 'var(--fg-muted)' }}>
                热门 ETF
              </div>
              <div className="flex flex-wrap gap-1">
                {(catalog?.featured_etfs ?? []).concat(searchQuery ? (catalog?.active_etfs ?? []).slice(0, 8) : []).map((item) => {
                  const active = item.symbol === symbol;
                  const overlaid = overlaySymbols.includes(item.symbol);
                  return (
                    <span
                      key={item.symbol}
                      className="inline-flex items-center rounded-md border overflow-hidden"
                      style={{
                        borderColor: active ? 'var(--accent)' : overlaid ? 'rgba(56,189,248,0.5)' : 'var(--border-subtle)',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => handleSelectInstrument(item)}
                        className="px-2 py-0.5 text-[11px] font-medium border-0 cursor-pointer"
                        style={{
                          background: active ? 'var(--accent-soft)' : 'transparent',
                          color: active ? 'var(--accent)' : 'var(--fg-secondary)',
                        }}
                      >
                        {item.name}
                      </button>
                      {!active && (
                        <button
                          type="button"
                          onClick={() => handleToggleOverlaySymbol(item.symbol)}
                          title={overlaid ? `取消叠加 ${item.name}` : `叠加 ${item.name}`}
                          className="px-1.5 py-0.5 text-[10px] font-bold border-0 border-l cursor-pointer"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            background: overlaid ? 'rgba(56,189,248,0.2)' : 'var(--surface-1)',
                            color: overlaid ? 'var(--accent)' : 'var(--fg-muted)',
                          }}
                          data-testid={`terminal-add-overlay-${item.symbol.split('.')[0]}`}
                        >
                          {overlaid ? '✓' : '+'}
                        </button>
                      )}
                    </span>
                  );
                })}
              </div>
            </div>
          </MagicCard>

          {/* 2. Indicator & Macro Overlay Controls */}
          <MagicCard className="p-3.5 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold" style={{ color: 'var(--fg-primary)' }}>
                <Layers size={13} style={{ color: 'var(--accent)' }} />
                {isIntraday ? '分时指标与主动资金' : '主图指标与底盘叠加'}
              </span>
              <span className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                {isIntraday ? (intradaySubPane === 'flow' ? '0 写入分笔' : '65 根预热') : 'SVG 联动'}
              </span>
            </div>

            {isIntraday ? (
              <div className="space-y-2 text-xs">
                <div className="space-y-1">
                  <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>分时主图叠加</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(['vwap', 'boll', 'ma'] as IntradayMainOverlay[]).map((ov) => (
                      <button
                        key={ov}
                        type="button"
                        onClick={() => setIntradayMainOverlay(ov)}
                        className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                        style={{
                          background: intradayMainOverlay === ov ? 'var(--accent-soft)' : 'transparent',
                          color: intradayMainOverlay === ov ? 'var(--accent)' : 'var(--fg-secondary)',
                          borderColor: intradayMainOverlay === ov ? 'var(--accent)' : 'var(--border-subtle)',
                        }}
                      >
                        {ov === 'vwap' ? '均价 VWAP' : ov === 'boll' ? 'BOLL 布林' : 'MA 均线'}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="space-y-1">
                  <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>分时副图</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(['vol', 'macd', 'kdj', 'rsi', 'flow'] as IntradaySubPane[]).map((sp) => (
                      <button
                        key={sp}
                        type="button"
                        onClick={() => setIntradaySubPane(sp)}
                        className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                        style={{
                          background: intradaySubPane === sp ? 'var(--accent-soft)' : 'transparent',
                          color: intradaySubPane === sp ? 'var(--accent)' : 'var(--fg-secondary)',
                          borderColor: intradaySubPane === sp ? 'var(--accent)' : 'var(--border-subtle)',
                        }}
                      >
                        {sp === 'vol'
                          ? '成交额'
                          : sp === 'flow'
                            ? '分时资金流'
                            : `分时 ${sp.toUpperCase()}`}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-2.5 text-xs">
                <div className="space-y-1">
                  <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>主图指标</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(['ma', 'boll', 'none'] as MainOverlay[]).map((ov) => (
                      <button
                        key={ov}
                        type="button"
                        onClick={() => setMainOverlay(ov)}
                        className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                        style={{
                          background: mainOverlay === ov ? 'var(--accent-soft)' : 'transparent',
                          color: mainOverlay === ov ? 'var(--accent)' : 'var(--fg-secondary)',
                          borderColor: mainOverlay === ov ? 'var(--accent)' : 'var(--border-subtle)',
                        }}
                      >
                        {ov === 'ma' ? 'MA 均线' : ov === 'boll' ? 'BOLL 布林' : '裸K'}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => setShowChipPeak((v) => !v)}
                      className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                      style={{
                        background: showChipPeak ? 'var(--accent-soft)' : 'transparent',
                        color: showChipPeak ? 'var(--accent)' : 'var(--fg-secondary)',
                        borderColor: showChipPeak ? 'var(--accent)' : 'var(--border-subtle)',
                      }}
                      data-testid="terminal-chip-peak-toggle"
                      title="开启/关闭右侧移动筹码峰（CYQ）"
                    >
                      筹码峰 {showChipPeak ? '开' : '关'}
                    </button>
                  </div>
                </div>

                <div className="space-y-1">
                  <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>技术副图</div>
                  <div className="flex flex-wrap gap-1.5">
                    {(['vol', 'macd', 'kdj', 'rsi'] as TechPane[]).map((tp) => (
                      <button
                        key={tp}
                        type="button"
                        onClick={() => setTechPane(tp)}
                        className="px-2 py-0.5 rounded-md border text-[11px] font-semibold cursor-pointer"
                        style={{
                          background: techPane === tp ? 'var(--accent-soft)' : 'transparent',
                          color: techPane === tp ? 'var(--accent)' : 'var(--fg-secondary)',
                          borderColor: techPane === tp ? 'var(--accent)' : 'var(--border-subtle)',
                        }}
                      >
                        {tp === 'vol' ? '成交额' : tp.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </div>

                <label className="flex flex-col gap-1">
                  <span className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>叠加市场底盘副图（含 ERP）</span>
                  <select
                    aria-label="叠加全市场底盘指标"
                    value={macroOverlay}
                    onChange={(e) => setMacroOverlay(e.target.value)}
                    className="w-full px-2 py-1 rounded-md border text-xs"
                    style={{
                      background: 'var(--surface-2)',
                      borderColor: 'var(--border-strong)',
                      color: 'var(--fg-primary)',
                    }}
                  >
                    <option value="">不叠加</option>
                    {(catalog?.overlay_options ?? statusData?.overlay_options ?? []).map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            )}
          </MagicCard>

          {/* 3. Selected Replay Day Macro Readouts */}
          {macroLatest && (
            <MagicCard className="p-3.5 space-y-2" data-panel="market-terminal-macro-strip">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
                  底盘读数（{macroLatest.trade_day}）
                </h3>
                <span className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                  0 LLM · ADR-02
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>全市场成交额</div>
                  <div className="text-xs font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {fmtAmountPlain(macroLatest.total_amount_yuan)}
                  </div>
                  <div className="text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
                    涨 {macroLatest.up_count ?? '--'} / 跌 {macroLatest.down_count ?? '--'}
                  </div>
                </div>
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>主力净流入</div>
                  <div
                    className="text-xs font-extrabold tabular mt-0.5"
                    style={{ color: (macroLatest.main_net_inflow ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                  >
                    {fmtYuan(macroLatest.main_net_inflow)}
                  </div>
                  <div className="text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
                    超大 {fmtYuan(macroLatest.mega_net_inflow)}
                  </div>
                </div>
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                    两融余额
                    {latestMarginDay && latestMarginDay.trade_day !== macroLatest.trade_day ? ` (${latestMarginDay.trade_day.slice(5)})` : ''}
                  </div>
                  <div className="text-xs font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {fmtAmountPlain(latestMarginDay?.margin_balance)}
                  </div>
                  <div
                    className="text-[10px] tabular"
                    style={{ color: (latestMarginDay?.margin_net_buy ?? 0) >= 0 ? 'var(--up)' : 'var(--down)' }}
                  >
                    净买 {fmtYuan(latestMarginDay?.margin_net_buy)}
                  </div>
                </div>
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                    筹码获利盘
                    {latestChipsDay && latestChipsDay.trade_day !== macroLatest.trade_day ? ` (${latestChipsDay.trade_day.slice(5)})` : ''}
                  </div>
                  <div className="text-xs font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {latestChipsDay?.avg_winner_rate != null ? `${latestChipsDay.avg_winner_rate.toFixed(1)}%` : '--'}
                  </div>
                  <div className="text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
                    冰点 {latestChipsDay?.chips_low_pct != null ? `${latestChipsDay.chips_low_pct.toFixed(1)}%` : '--'}
                  </div>
                </div>
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>MA20 / MA60 广度</div>
                  <div className="text-xs font-extrabold tabular mt-0.5" style={{ color: 'var(--fg-primary)' }}>
                    {macroLatest.above_ma20_pct != null ? `${macroLatest.above_ma20_pct.toFixed(1)}%` : '--'}
                  </div>
                  <div className="text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
                    MA60 {macroLatest.above_ma60_pct != null ? `${macroLatest.above_ma60_pct.toFixed(1)}%` : '--'}
                  </div>
                </div>
                <div className="surface-2-card rounded-lg p-2">
                  <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>打板高度 / 炸板率</div>
                  <div className="text-xs font-extrabold tabular mt-0.5" style={{ color: 'var(--up)' }}>
                    {macroLatest.max_streak != null ? `${macroLatest.max_streak} 连板` : '--'}
                  </div>
                  <div className="text-[10px] tabular" style={{ color: 'var(--fg-secondary)' }}>
                    涨停 {macroLatest.limit_up_count ?? '--'} · 炸 {macroLatest.broken_board_rate != null ? `${macroLatest.broken_board_rate.toFixed(0)}%` : '--'}
                  </div>
                </div>
              </div>
            </MagicCard>
          )}
        </aside>
      </section>
      {/* Phase 2: 6-Channel Capital Flow & Market Breadth Matrix */}
      <Suspense
        fallback={
          <div className="surface-2-card rounded-xl p-4 text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在加载 6 路大盘资金流向与底盘广度矩阵…
          </div>
        }
      >
        <MarketCapitalMatrix
          tradeDate={replayDate || undefined}
          onPickStock={onPickStock}
          onSelectEtfSymbol={(sym) => {
            setSymbol(sym);
            setAssetType('etf');
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }}
        />
      </Suspense>
    </div>
  );
}
