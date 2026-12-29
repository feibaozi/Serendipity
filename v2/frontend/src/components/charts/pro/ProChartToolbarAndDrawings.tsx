/**
 * ProChartToolbarAndDrawings — Pro Chart Controls, Drawings Manager,
 * Research Overlays Menu, Range Measure Card & Event Glassbox Popover (SOP Wave 2 · Package V4).
 */
import { useEffect, useState } from 'react';
import {
  Calendar,
  Crosshair,
  Eye,
  EyeOff,
  Layers,
  Magnet,
  Minus,
  Pencil,
  Plus,
  Ruler,
  Search,
  SlidersHorizontal,
  Sparkles,
  StickyNote,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react';
import type { ChartOverlayEventItem, StockChartOverlaysData } from '../../../api/stocks';
import {
  fetchCockpitInstruments,
  fetchGlobalSearch,
  type ChartDrawingItem,
} from '../../../api/workspace';
import {
  fmtAmountCompact,
  fmtPrice,
  fmtSignedFlow,
  fmtSignedPct,
  fmtTurnoverPct,
  type AssetKind,
  type PriceAdjustMode,
} from './chartFormatters';
import { getProChartPalette, PRO_MONO_FONT } from './chartTheme';
import {
  INTRADAY_OVERLAY_PALETTE,
  type IntradayOverlayMode,
  type IntradaySubMode,
  type IntradayVwapMode,
} from './ProIntradayCanvas';
import {
  getDefaultRangeKey,
  getRangePresetsForPeriod,
  PRO_INTRADAY_1M_MAX_DAYS,
  PRO_INTRADAY_HARD_MAX_DAYS,
  PRO_INTRADAY_RANGE_PRESETS,
  PRO_MAX_BARS_HARD_CAP,
  type ProChartRangeKey,
  type ProCustomDateRange,
  type ProIntradayRangeKey,
} from './rangePresets';
import type {
  ProActiveTool,
  ProMainOverlayMode,
  ProResearchOverlayToggles,
  ProSubPaneId,
  RangeMeasureResult,
} from './ProKlineCanvas';

export type ProChartPeriod = '1m' | '5m' | '15m' | '30m' | '60m' | '1d' | '1w' | '1M';

const PERIOD_LABELS: Record<ProChartPeriod, string> = {
  '1m': '分时',
  '5m': '5分',
  '15m': '15分',
  '30m': '30分',
  '60m': '60分',
  '1d': '日K',
  '1w': '周K',
  '1M': '月K',
};

const MA_CANDIDATE_PERIODS = [5, 10, 20, 60, 120, 250] as const;

const BROAD_INDEX_QUICK_OVERLAYS: ReadonlyArray<{
  symbol: string;
  name: string;
  assetType: 'index';
}> = [
  { symbol: '000001.XSHG', name: '上证指数', assetType: 'index' },
  { symbol: '000300.XSHG', name: '沪深300', assetType: 'index' },
  { symbol: '399001.XSHE', name: '深证成指', assetType: 'index' },
  { symbol: '399006.XSHE', name: '创业板指', assetType: 'index' },
  { symbol: '000688.XSHG', name: '科创50', assetType: 'index' },
  { symbol: '000852.XSHG', name: '中证1000', assetType: 'index' },
];

interface OverlaySearchCandidate {
  symbol: string;
  name: string;
  assetType: 'index' | 'etf' | 'stock';
  badge: string;
}

function normalizeCandidateSymbol(raw: string): string {
  const s = raw.trim().toUpperCase();
  if (!s) return '';
  if (s.includes('.')) {
    const [base, suf] = s.split('.', 2);
    if (suf === 'SH' || suf === 'XSHG') return `${base}.XSHG`;
    if (suf === 'SZ' || suf === 'XSHE') return `${base}.XSHE`;
    if (suf === 'BJ' || suf === 'XBSE') return `${base}.XBSE`;
    return s;
  }
  const code = s.padStart(6, '0');
  if (['000001', '000300', '000688', '000905', '000852', '000016'].includes(code)) {
    return `${code}.XSHG`;
  }
  if (code.startsWith('5') || code.startsWith('6') || code.startsWith('9')) {
    return `${code}.XSHG`;
  }
  return `${code}.XSHE`;
}

const EVENT_CAT_LABELS: Array<{ key: string; label: string }> = [
  { key: 'earnings', label: '财报/预告' },
  { key: 'ex_dividend', label: '除权除息' },
  { key: 'unlock', label: '限售解禁' },
  { key: 'inst_survey', label: '机构调研' },
  { key: 'block_trade', label: '大宗交易' },
  { key: 'hypothesis', label: '研究假设(T+5/10/20)' },
];

export interface ProChartToolbarProps {
  isDark: boolean;
  assetType: AssetKind;
  isIntraday: boolean;
  periods: ProChartPeriod[];
  period: ProChartPeriod;
  onPeriodChange: (p: ProChartPeriod) => void;
  adjustMode: PriceAdjustMode;
  onAdjustModeChange: (m: PriceAdjustMode) => void;
  mainOverlay: ProMainOverlayMode;
  onMainOverlayChange: (m: ProMainOverlayMode) => void;
  maPeriods: number[];
  onToggleMaPeriod: (p: number) => void;
  intradayOverlay: IntradayOverlayMode;
  onIntradayOverlayChange: (m: IntradayOverlayMode) => void;
  intradaySub?: IntradaySubMode;
  onIntradaySubChange?: (m: IntradaySubMode) => void;
  intradaySubModes?: IntradaySubMode[];
  onToggleIntradaySubMode?: (m: IntradaySubMode) => void;
  hasIntradayFlow: boolean;
  subPanes: ProSubPaneId[];
  onToggleSubPane: (id: ProSubPaneId) => void;
  hasMacroAnchor: boolean;
  macroOverlayLabel?: string;
  hollowUpCandles: boolean;
  onToggleHollowUp: () => void;
  logScale: boolean;
  onToggleLogScale: () => void;
  magnetCrosshair: boolean;
  onToggleMagnet: () => void;
  showChipProfile: boolean;
  onToggleChipProfile: () => void;
  showMiniTooltip: boolean;
  onToggleMiniTooltip: () => void;
  activeTool: ProActiveTool;
  onSelectTool: (t: ProActiveTool) => void;
  drawings: ChartDrawingItem[];
  drawingsTableReady: boolean;
  onToggleDrawingVisible: (drawing: ChartDrawingItem) => void;
  onDeleteDrawing: (drawingId: number) => void;
  onClearDrawings: () => void;
  overlays: StockChartOverlaysData | null;
  overlayToggles: ProResearchOverlayToggles;
  onOverlayTogglesChange: (next: ProResearchOverlayToggles) => void;
  precision: 2 | 3;
  rangeKey?: ProChartRangeKey;
  onRangeKeyChange?: (next: ProChartRangeKey) => void;
  customRange?: ProCustomDateRange | null;
  onCustomRangeChange?: (next: ProCustomDateRange | null) => void;
  rangeTruncated?: boolean;
  barStartDate?: string;
  barEndDate?: string;
  barsCount?: number;
  // M3: Multi-day continuous intraday & overlay symbols
  primarySymbol?: string;
  intradayRangeKey?: ProIntradayRangeKey;
  onIntradayRangeKeyChange?: (next: ProIntradayRangeKey) => void;
  onSelectIntradayQuick?: (rangeKey: ProIntradayRangeKey) => void;
  intradayCustomRange?: ProCustomDateRange | null;
  onIntradayCustomRangeChange?: (next: ProCustomDateRange | null) => void;
  intradayDaysCount?: number;
  intradayStartDate?: string | null;
  intradayEndDate?: string | null;
  intradayPointsCount?: number;
  intradayAutoDownsampled?: boolean;
  intradayTruncated?: boolean;
  intradayVwapMode?: IntradayVwapMode;
  onIntradayVwapModeChange?: (next: IntradayVwapMode) => void;
  intradayOverlaySymbols?: string[];
  intradayOverlayNames?: Record<string, string>;
  onIntradayOverlaySymbolsChange?: (next: string[]) => void;
  intradayFlowDisabledReason?: string | null;
  intradayFlowNotice?: string | null;
  onDismissIntradayFlowNotice?: () => void;
}

export default function ProChartToolbarAndDrawings({
  isDark,
  assetType,
  isIntraday,
  periods,
  period,
  onPeriodChange,
  adjustMode,
  onAdjustModeChange,
  mainOverlay,
  onMainOverlayChange,
  maPeriods,
  onToggleMaPeriod,
  intradayOverlay,
  onIntradayOverlayChange,
  intradaySub,
  onIntradaySubChange,
  intradaySubModes,
  onToggleIntradaySubMode,
  hasIntradayFlow,
  subPanes,
  onToggleSubPane,
  hasMacroAnchor,
  macroOverlayLabel = '宏观锚',
  hollowUpCandles,
  onToggleHollowUp,
  logScale,
  onToggleLogScale,
  magnetCrosshair,
  onToggleMagnet,
  showChipProfile,
  onToggleChipProfile,
  showMiniTooltip,
  onToggleMiniTooltip,
  activeTool,
  onSelectTool,
  drawings,
  drawingsTableReady,
  onToggleDrawingVisible,
  onDeleteDrawing,
  onClearDrawings,
  overlays,
  overlayToggles,
  onOverlayTogglesChange,
  precision,
  rangeKey,
  onRangeKeyChange,
  customRange = null,
  onCustomRangeChange,
  rangeTruncated = false,
  barStartDate,
  barEndDate,
  barsCount = 0,
  primarySymbol = '',
  intradayRangeKey = '1D',
  onIntradayRangeKeyChange,
  onSelectIntradayQuick,
  intradayCustomRange = null,
  onIntradayCustomRangeChange,
  intradayDaysCount = 1,
  intradayStartDate = null,
  intradayEndDate = null,
  intradayPointsCount = 0,
  intradayAutoDownsampled = false,
  intradayTruncated = false,
  intradayVwapMode = 'daily',
  onIntradayVwapModeChange,
  intradayOverlaySymbols = [],
  intradayOverlayNames = {},
  onIntradayOverlaySymbolsChange,
  intradayFlowDisabledReason = null,
  intradayFlowNotice = null,
  onDismissIntradayFlowNotice,
}: ProChartToolbarProps) {
  const pal = getProChartPalette(isDark);
  const [openMenu, setOpenMenu] = useState<
    'none' | 'ma' | 'drawings' | 'overlays' | 'customRange' | 'intradayCustomRange' | 'intradayOverlay'
  >('none');
  const [draftStart, setDraftStart] = useState<string>(customRange?.startDate ?? '');
  const [draftEnd, setDraftEnd] = useState<string>(customRange?.endDate ?? '');
  const [intradayDraftStart, setIntradayDraftStart] = useState<string>(intradayCustomRange?.startDate ?? '');
  const [intradayDraftEnd, setIntradayDraftEnd] = useState<string>(intradayCustomRange?.endDate ?? '');
  const [overlayQuery, setOverlayQuery] = useState<string>('');
  const [overlayResults, setOverlayResults] = useState<OverlaySearchCandidate[]>([]);
  const [overlaySearching, setOverlaySearching] = useState<boolean>(false);

  const normalizedPrimary = normalizeCandidateSymbol(primarySymbol);
  const isMultiDayIntraday = intradayDaysCount > 1;

  // Debounced full-market search for intraday overlay picker (stocks + indices + ETFs)
  useEffect(() => {
    if (openMenu !== 'intradayOverlay') return undefined;
    const q = overlayQuery.trim();
    if (!q) {
      setOverlayResults([]);
      setOverlaySearching(false);
      return undefined;
    }
    let alive = true;
    setOverlaySearching(true);
    const timer = window.setTimeout(() => {
      Promise.all([
        fetchGlobalSearch(q, 12).catch(() => null),
        fetchCockpitInstruments(q).catch(() => null),
      ]).then(([globalRes, instRes]) => {
        if (!alive) return;
        const map = new Map<string, OverlaySearchCandidate>();
        const pushItem = (cand: OverlaySearchCandidate) => {
          if (!cand.symbol || cand.symbol === normalizedPrimary || map.has(cand.symbol)) return;
          map.set(cand.symbol, cand);
        };
        if (instRes?.ok && instRes.data) {
          for (const idx of instRes.data.indices ?? []) {
            pushItem({
              symbol: normalizeCandidateSymbol(idx.symbol),
              name: idx.name,
              assetType: 'index',
              badge: '指数',
            });
          }
          for (const etf of instRes.data.featured_etfs ?? []) {
            pushItem({
              symbol: normalizeCandidateSymbol(etf.symbol),
              name: etf.name,
              assetType: 'etf',
              badge: 'ETF',
            });
          }
          for (const etf of instRes.data.active_etfs ?? []) {
            pushItem({
              symbol: normalizeCandidateSymbol(etf.symbol),
              name: etf.name,
              assetType: 'etf',
              badge: 'ETF',
            });
          }
        }
        if (globalRes?.ok && globalRes.data) {
          const stocks = globalRes.data.groups?.stocks ?? [];
          for (const s of stocks) {
            const sym = normalizeCandidateSymbol(s.id);
            pushItem({
              symbol: sym,
              name: s.title || sym,
              assetType: 'stock',
              badge: 'A股',
            });
          }
        }
        setOverlayResults(Array.from(map.values()).slice(0, 14));
        setOverlaySearching(false);
      });
    }, 220);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [openMenu, overlayQuery, normalizedPrimary]);

  const toggleOverlaySymbol = (rawSym: string) => {
    if (!onIntradayOverlaySymbolsChange) return;
    const norm = normalizeCandidateSymbol(rawSym);
    if (!norm || norm === normalizedPrimary) return;
    if (intradayOverlaySymbols.includes(norm)) {
      onIntradayOverlaySymbolsChange(intradayOverlaySymbols.filter((s) => s !== norm));
    } else {
      onIntradayOverlaySymbolsChange([...intradayOverlaySymbols, norm]);
    }
  };

  const rangePresets = getRangePresetsForPeriod(period);
  const effectiveRangeKey = rangeKey ?? getDefaultRangeKey(period);

  const isStock = assetType === 'stock';

  const pillCls =
    'px-2 py-0.5 rounded text-[11px] font-medium transition-colors cursor-pointer select-none border';

  const pillStyle = (active: boolean) => ({
    background: active
      ? isDark
        ? 'rgba(56, 189, 248, 0.20)'
        : 'rgba(2, 132, 199, 0.14)'
      : 'transparent',
    borderColor: active ? pal.accent : 'transparent',
    color: active ? pal.accent : pal.textMuted,
  });

  const subPaneOptions: Array<{ id: ProSubPaneId; label: string; show: boolean }> = [
    { id: 'volume', label: '成交额', show: true },
    { id: 'macd', label: 'MACD', show: true },
    { id: 'kdj', label: 'KDJ', show: true },
    { id: 'rsi', label: 'RSI', show: true },
    { id: 'main_flow', label: '主力流', show: isStock },
    { id: 'etf_flow', label: 'ETF流', show: isStock },
    { id: 'macro_anchor', label: macroOverlayLabel, show: hasMacroAnchor },
  ];

  const activeResearchCount =
    (overlayToggles.showChipAvgCost ? 1 : 0) +
    (overlayToggles.showPeMedian ? 1 : 0) +
    (overlayToggles.showUserAnchors ? 1 : 0) +
    Object.values(overlayToggles.eventCategories ?? {}).filter(Boolean).length;

  return (
    <div
      className="border-b px-2.5 py-1.5 flex flex-col gap-1.5 relative z-30"
      style={{ borderColor: pal.border, background: pal.surface }}
      data-testid="pro-chart-toolbar"
    >
      {/* Row 1: Period + Adjust + Main Overlay + Style toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1">
          {/* Period buttons */}
          <div
            className="inline-flex items-center rounded-md p-0.5 border"
            style={{ borderColor: pal.border, background: pal.bg }}
          >
            {periods.map((p) => {
              if (p === '1m') {
                const isSingleOrOtherIntraday = period === '1m' && intradayRangeKey !== '5D';
                const isFiveDayActive = period === '1m' && intradayRangeKey === '5D';
                return (
                  <span key="1m-group" className="inline-flex items-center">
                    <button
                      type="button"
                      onClick={() => {
                        if (onSelectIntradayQuick) {
                          onSelectIntradayQuick('1D');
                        } else {
                          onPeriodChange('1m');
                          onIntradayRangeKeyChange?.('1D');
                        }
                      }}
                      className={pillCls}
                      style={pillStyle(isSingleOrOtherIntraday)}
                      data-testid="pro-period-1m"
                    >
                      {PERIOD_LABELS['1m']}
                    </button>
                    {onIntradayRangeKeyChange && (
                      <button
                        type="button"
                        onClick={() => {
                          if (onSelectIntradayQuick) {
                            onSelectIntradayQuick('5D');
                          } else {
                            onPeriodChange('1m');
                            onIntradayRangeKeyChange('5D');
                          }
                        }}
                        className={pillCls}
                        style={pillStyle(isFiveDayActive)}
                        title="近 5 个交易日连续 1m 分时"
                        data-testid="pro-period-5d-intraday"
                      >
                        五日
                      </button>
                    )}
                  </span>
                );
              }
              return (
                <button
                  key={p}
                  type="button"
                  onClick={() => onPeriodChange(p)}
                  className={pillCls}
                  style={pillStyle(period === p)}
                  data-testid={`pro-period-${p}`}
                >
                  {PERIOD_LABELS[p]}
                </button>
              );
            })}
          </div>

          {/* QFQ / HFQ / RAW adjustment toggle (stock K-line only) */}
          {isStock && !isIntraday && (
            <div
              className="inline-flex items-center rounded-md p-0.5 border"
              style={{ borderColor: pal.border, background: pal.bg }}
              data-testid="pro-adjust-group"
            >
              {(
                [
                  { id: 'qfq', label: '前复权' },
                  { id: 'hfq', label: '后复权' },
                  { id: 'raw', label: '不复权' },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => onAdjustModeChange(m.id)}
                  className={pillCls}
                  style={pillStyle(adjustMode === m.id)}
                  data-testid={`pro-adjust-${m.id}`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          )}

          {/* Main overlay controls */}
          {!isIntraday ? (
            <div
              className="inline-flex items-center rounded-md p-0.5 border relative"
              style={{ borderColor: pal.border, background: pal.bg }}
            >
              {(
                [
                  { id: 'ma', label: 'MA' },
                  { id: 'boll', label: 'BOLL' },
                  { id: 'vwap', label: 'VWAP' },
                  { id: 'none', label: '裸K' },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => onMainOverlayChange(m.id)}
                  className={pillCls}
                  style={pillStyle(mainOverlay === m.id)}
                >
                  {m.label}
                </button>
              ))}
              {mainOverlay === 'ma' && (
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === 'ma' ? 'none' : 'ma'))}
                  title="配置均线周期"
                  className="px-1 py-0.5 rounded hover:opacity-80 cursor-pointer"
                  style={{ color: pal.textMuted }}
                >
                  <SlidersHorizontal className="w-3 h-3" />
                </button>
              )}

              {openMenu === 'ma' && (
                <div
                  className="absolute top-full left-0 mt-1 p-2 rounded-lg border shadow-xl z-40 w-52"
                  style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                >
                  <div className="flex items-center justify-between text-[11px] font-semibold mb-1.5" style={{ color: pal.textPrimary }}>
                    <span>均线周期配置</span>
                    <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                      <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {MA_CANDIDATE_PERIODS.map((p, idx) => {
                      const on = maPeriods.includes(p);
                      return (
                        <button
                          key={p}
                          type="button"
                          onClick={() => onToggleMaPeriod(p)}
                          className="px-2 py-0.5 rounded text-[11px] border cursor-pointer"
                          style={{
                            borderColor: on ? pal.maColors[idx % pal.maColors.length] : pal.border,
                            color: on ? pal.maColors[idx % pal.maColors.length] : pal.textMuted,
                            background: on ? 'rgba(255,255,255,0.04)' : 'transparent',
                          }}
                        >
                          MA{p}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-1">
              <div
                className="inline-flex items-center rounded-md p-0.5 border"
                style={{ borderColor: pal.border, background: pal.bg }}
              >
                {(
                  [
                    { id: 'avg', label: '均价线' },
                    { id: 'ma', label: 'MA' },
                    { id: 'boll', label: 'BOLL' },
                    { id: 'none', label: '纯净' },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => onIntradayOverlayChange(m.id)}
                    className={pillCls}
                    style={pillStyle(intradayOverlay === m.id)}
                  >
                    {m.label}
                  </button>
                ))}
              </div>

              {isMultiDayIntraday && intradayOverlay === 'avg' && onIntradayVwapModeChange && (
                <div
                  className="inline-flex items-center rounded-md p-0.5 border"
                  style={{ borderColor: pal.border, background: pal.bg }}
                  data-testid="pro-intraday-vwap-group"
                >
                  <button
                    type="button"
                    onClick={() => onIntradayVwapModeChange('daily')}
                    className={pillCls}
                    style={pillStyle(intradayVwapMode === 'daily')}
                    title="每日开盘重置 VWAP 均价线"
                    data-testid="pro-intraday-vwap-daily"
                  >
                    当日均价
                  </button>
                  <button
                    type="button"
                    onClick={() => onIntradayVwapModeChange('continuous')}
                    className={pillCls}
                    style={pillStyle(intradayVwapMode === 'continuous')}
                    title="跨多日连续累计 VWAP 均价线"
                    data-testid="pro-intraday-vwap-continuous"
                  >
                    连续均价
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right: Intraday multi-symbol overlay picker */}
        {isIntraday && onIntradayOverlaySymbolsChange && (
          <div className="relative flex items-center gap-1">
            <button
              type="button"
              onClick={() =>
                setOpenMenu((m) => (m === 'intradayOverlay' ? 'none' : 'intradayOverlay'))
              }
              className={`${pillCls} inline-flex items-center gap-1`}
              style={{
                background:
                  intradayOverlaySymbols.length > 0
                    ? isDark
                      ? 'rgba(245, 158, 11, 0.18)'
                      : 'rgba(217, 119, 6, 0.12)'
                    : 'transparent',
                borderColor: intradayOverlaySymbols.length > 0 ? pal.warning : pal.border,
                color: intradayOverlaySymbols.length > 0 ? pal.warning : pal.textPrimary,
              }}
              title="在单日/多日分时图右轴叠加任意指数、ETF 或个股累计涨跌%（不限数量）"
              data-testid="pro-intraday-overlay-btn"
            >
              <Plus className="w-3 h-3" />
              <span>
                叠加标的
                {intradayOverlaySymbols.length > 0 ? ` (${intradayOverlaySymbols.length})` : ''}
              </span>
            </button>

            {openMenu === 'intradayOverlay' && (
              <div
                className="absolute left-0 top-full mt-1 p-3 rounded-lg border shadow-xl z-50 w-80 max-w-[calc(100vw-240px)] space-y-2.5 text-[11px]"
                style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                data-testid="pro-intraday-overlay-popover"
              >
                <div className="flex items-center justify-between font-semibold" style={{ color: pal.textPrimary }}>
                  <span>分时多标的叠加（不限数量）</span>
                  <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                    <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                  </button>
                </div>

                <div className="space-y-1">
                  <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: pal.textMuted }}>
                    宽基快捷叠加
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {BROAD_INDEX_QUICK_OVERLAYS.filter((q) => q.symbol !== normalizedPrimary).map(
                      (q) => {
                        const active = intradayOverlaySymbols.includes(q.symbol);
                        return (
                          <button
                            key={q.symbol}
                            type="button"
                            onClick={() => toggleOverlaySymbol(q.symbol)}
                            className="px-2 py-0.5 rounded border text-[11px] cursor-pointer transition-colors"
                            style={{
                              borderColor: active ? pal.warning : pal.border,
                              background: active
                                ? isDark
                                  ? 'rgba(245, 158, 11, 0.2)'
                                  : 'rgba(217, 119, 6, 0.14)'
                                : 'transparent',
                              color: active ? pal.warning : pal.textPrimary,
                            }}
                            data-testid={`pro-intraday-quick-${q.symbol}`}
                          >
                            {active ? '✓ ' : '+ '}
                            {q.name}
                          </button>
                        );
                      },
                    )}
                  </div>
                </div>

                <div className="space-y-1.5 pt-1 border-t" style={{ borderColor: pal.border }}>
                  <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: pal.textMuted }}>
                    全市场搜索（A股 / ETF / 指数）
                  </div>
                  <div className="relative">
                    <Search
                      className="w-3.5 h-3.5 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none"
                      style={{ color: pal.textMuted }}
                    />
                    <input
                      type="text"
                      value={overlayQuery}
                      onChange={(e) => setOverlayQuery(e.target.value)}
                      placeholder="输入代码或名称，如 600519 / 510300 / 五粮液"
                      className="w-full pl-7 pr-2 py-1 rounded border text-[11px] outline-none"
                      style={{
                        background: pal.bg,
                        borderColor: pal.border,
                        color: pal.textPrimary,
                      }}
                      data-testid="pro-intraday-overlay-search"
                    />
                  </div>
                  {overlaySearching && (
                    <div className="text-[10.5px] py-1" style={{ color: pal.textMuted }}>
                      搜索中…
                    </div>
                  )}
                  {!overlaySearching && overlayResults.length > 0 && (
                    <div className="max-h-40 overflow-y-auto space-y-1">
                      {overlayResults.map((cand) => {
                        const active = intradayOverlaySymbols.includes(cand.symbol);
                        return (
                          <button
                            key={cand.symbol}
                            type="button"
                            onClick={() => toggleOverlaySymbol(cand.symbol)}
                            className="w-full flex items-center justify-between gap-2 px-2 py-1 rounded border text-left cursor-pointer hover:opacity-90"
                            style={{
                              borderColor: active ? pal.warning : pal.border,
                              background: active ? 'rgba(245, 158, 11, 0.12)' : 'transparent',
                            }}
                            data-testid={`pro-intraday-search-item-${cand.symbol}`}
                          >
                            <span className="truncate font-medium" style={{ color: pal.textPrimary }}>
                              {cand.name}{' '}
                              <span className="font-mono text-[10px]" style={{ color: pal.textMuted }}>
                                {cand.symbol}
                              </span>
                            </span>
                            <span
                              className="px-1.5 py-0.2 rounded text-[9.5px] shrink-0 border"
                              style={{
                                borderColor: active ? pal.warning : pal.border,
                                color: active ? pal.warning : pal.textMuted,
                              }}
                            >
                              {active ? '已叠加' : cand.badge}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {!overlaySearching && overlayQuery.trim() && overlayResults.length === 0 && (
                    <div className="text-[10.5px] py-1" style={{ color: pal.textMuted }}>
                      未找到匹配标的
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Right: Candle & Pro visual toggles + Research Overlays menu */}
        {!isIntraday && (
          <div className="flex flex-wrap items-center gap-1">
            <button
              type="button"
              onClick={onToggleHollowUp}
              className={pillCls}
              style={pillStyle(hollowUpCandles)}
              title="切换实心阳线 / 空心阳线"
            >
              {hollowUpCandles ? '空心阳线' : '实心阳线'}
            </button>
            <button
              type="button"
              onClick={onToggleLogScale}
              className={pillCls}
              style={pillStyle(logScale)}
              title="切换线性坐标 / 对数坐标"
            >
              {logScale ? '对数轴' : '线性轴'}
            </button>
            <button
              type="button"
              onClick={onToggleMagnet}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(magnetCrosshair)}
              title="切换磁吸十字准星 / 自由准星"
            >
              {magnetCrosshair ? <Magnet className="w-3 h-3" /> : <Crosshair className="w-3 h-3" />}
              <span>{magnetCrosshair ? '磁吸' : '自由'}</span>
            </button>
            {isStock && (
              <button
                type="button"
                onClick={onToggleChipProfile}
                className={`${pillCls} inline-flex items-center gap-1`}
                style={pillStyle(showChipProfile)}
                title="开关右侧移动筹码峰 (支持 ←/→ 逐日演化)"
              >
                <Layers className="w-3 h-3" />
                <span>筹码峰</span>
              </button>
            )}
            <button
              type="button"
              onClick={onToggleMiniTooltip}
              className={pillCls}
              style={pillStyle(showMiniTooltip)}
              title="可选悬浮迷你详情框（默认关闭以免遮挡K线）"
            >
              浮窗
            </button>

            {/* Serendipity Proprietary Research Overlays Popover */}
            {isStock && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === 'overlays' ? 'none' : 'overlays'))}
                  className={`${pillCls} inline-flex items-center gap-1`}
                  style={{
                    background:
                      activeResearchCount > 0
                        ? isDark
                          ? 'rgba(167, 139, 250, 0.20)'
                          : 'rgba(124, 58, 237, 0.12)'
                        : 'transparent',
                    borderColor: activeResearchCount > 0 ? pal.purple : pal.border,
                    color: activeResearchCount > 0 ? pal.purple : pal.textMuted,
                  }}
                  data-testid="pro-research-overlays-btn"
                >
                  <Sparkles className="w-3 h-3" />
                  <span>投研叠层{activeResearchCount > 0 ? ` (${activeResearchCount})` : ''}</span>
                </button>

                {openMenu === 'overlays' && (
                  <div
                    className="absolute right-0 top-full mt-1 p-3 rounded-lg border shadow-xl z-40 w-72 space-y-2.5 text-[11px]"
                    style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                    data-testid="pro-research-overlays-menu"
                  >
                    <div className="flex items-center justify-between font-semibold" style={{ color: pal.textPrimary }}>
                      <span>Serendipity 独门投研叠层</span>
                      <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                        <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                      </button>
                    </div>

                    <div className="space-y-1">
                      <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: pal.textMuted }}>
                        价格参考锚线
                      </div>
                      <label className="flex items-center justify-between py-0.5 cursor-pointer">
                        <span style={{ color: pal.textPrimary }}>移动筹码平均成本线</span>
                        <input
                          type="checkbox"
                          checked={overlayToggles.showChipAvgCost}
                          onChange={(e) =>
                            onOverlayTogglesChange({
                              ...overlayToggles,
                              showChipAvgCost: e.target.checked,
                            })
                          }
                        />
                      </label>
                      <label className="flex items-center justify-between py-0.5 cursor-pointer">
                        <span style={{ color: pal.textPrimary }}>
                          3Y PE中枢隐含价{' '}
                          <span className="font-mono opacity-75">
                            ({fmtPrice(overlays?.price_anchors?.pe_3y_median_price, precision)})
                          </span>
                        </span>
                        <input
                          type="checkbox"
                          checked={overlayToggles.showPeMedian}
                          onChange={(e) =>
                            onOverlayTogglesChange({
                              ...overlayToggles,
                              showPeMedian: e.target.checked,
                            })
                          }
                        />
                      </label>
                      <label className="flex items-center justify-between py-0.5 cursor-pointer">
                        <span style={{ color: pal.textPrimary }}>我的目标价 / 证伪红线</span>
                        <input
                          type="checkbox"
                          checked={overlayToggles.showUserAnchors}
                          onChange={(e) =>
                            onOverlayTogglesChange({
                              ...overlayToggles,
                              showUserAnchors: e.target.checked,
                            })
                          }
                        />
                      </label>
                    </div>

                    <div className="space-y-1 pt-1 border-t" style={{ borderColor: pal.border }}>
                      <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: pal.textMuted }}>
                        PIT 多源事件旗标（点击旗标看详情）
                      </div>
                      <div className="grid grid-cols-2 gap-1">
                        {EVENT_CAT_LABELS.map((cat) => {
                          const cnt =
                            overlays?.events?.filter((ev) => ev.category === cat.key).length ?? 0;
                          return (
                            <label
                              key={cat.key}
                              className="flex items-center gap-1.5 py-0.5 cursor-pointer"
                              style={{ color: pal.textPrimary }}
                            >
                              <input
                                type="checkbox"
                                checked={Boolean(overlayToggles.eventCategories[cat.key])}
                                onChange={(e) =>
                                  onOverlayTogglesChange({
                                    ...overlayToggles,
                                    eventCategories: {
                                      ...overlayToggles.eventCategories,
                                      [cat.key]: e.target.checked,
                                    },
                                  })
                                }
                              />
                              <span className="truncate">
                                {cat.label}
                                {cnt > 0 ? ` (${cnt})` : ''}
                              </span>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Row 1.5: Adaptive Time Range Bar + Custom Date Picker */}
      {!isIntraday && onRangeKeyChange && rangePresets.length > 0 && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t"
          style={{ borderColor: pal.border }}
          data-testid="pro-range-bar"
        >
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-[10.5px] mr-0.5" style={{ color: pal.textMuted }}>
              范围:
            </span>
            <div
              className="inline-flex items-center rounded-md p-0.5 border"
              style={{ borderColor: pal.border, background: pal.bg }}
              data-testid="pro-range-group"
            >
              {rangePresets.map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  title={opt.title}
                  onClick={() => {
                    onRangeKeyChange(opt.key);
                    setOpenMenu('none');
                  }}
                  className={pillCls}
                  style={pillStyle(effectiveRangeKey === opt.key)}
                  data-testid={`pro-range-${opt.key}`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {onCustomRangeChange && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    if (openMenu !== 'customRange') {
                      setDraftStart(customRange?.startDate || (barStartDate ? barStartDate.slice(0, 10) : ''));
                      setDraftEnd(customRange?.endDate || (barEndDate ? barEndDate.slice(0, 10) : ''));
                      setOpenMenu('customRange');
                    } else {
                      setOpenMenu('none');
                    }
                  }}
                  className={`${pillCls} inline-flex items-center gap-1`}
                  style={pillStyle(effectiveRangeKey === 'CUSTOM')}
                  title="自定义起止日期（自动保留 MA60 预热期，单次上限 4,000 根）"
                  data-testid="pro-range-custom-btn"
                >
                  <Calendar className="w-3 h-3" />
                  <span>
                    {effectiveRangeKey === 'CUSTOM' && customRange
                      ? `${customRange.startDate || '起'} ~ ${customRange.endDate || '今'}`
                      : '自定义'}
                  </span>
                </button>

                {openMenu === 'customRange' && (
                  <div
                    className="absolute left-0 top-full mt-1 p-3 rounded-lg border shadow-xl z-40 w-72 space-y-2.5 text-[11px]"
                    style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                    data-testid="pro-range-custom-popover"
                  >
                    <div className="flex items-center justify-between font-semibold" style={{ color: pal.textPrimary }}>
                      <span>自定义时间范围（上限 {PRO_MAX_BARS_HARD_CAP.toLocaleString()} 根）</span>
                      <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                        <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="block text-[10px]" style={{ color: pal.textMuted }}>
                          开始日期
                        </span>
                        <input
                          type="date"
                          value={draftStart}
                          onChange={(e) => setDraftStart(e.target.value)}
                          className="w-full px-1.5 py-1 rounded border text-[11px] font-mono"
                          style={{
                            background: pal.bg,
                            borderColor: pal.border,
                            color: pal.textPrimary,
                          }}
                          data-testid="pro-range-start-input"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="block text-[10px]" style={{ color: pal.textMuted }}>
                          结束日期
                        </span>
                        <input
                          type="date"
                          value={draftEnd}
                          onChange={(e) => setDraftEnd(e.target.value)}
                          className="w-full px-1.5 py-1 rounded border text-[11px] font-mono"
                          style={{
                            background: pal.bg,
                            borderColor: pal.border,
                            color: pal.textPrimary,
                          }}
                          data-testid="pro-range-end-input"
                        />
                      </label>
                    </div>
                    {draftStart && draftEnd && draftStart > draftEnd && (
                      <div className="text-[10.5px]" style={{ color: pal.up }}>
                        开始日期不能晚于结束日期
                      </div>
                    )}
                    <div className="flex items-center justify-between pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          onCustomRangeChange(null);
                          setOpenMenu('none');
                        }}
                        className="px-2 py-1 rounded border text-[11px] cursor-pointer"
                        style={{ borderColor: pal.border, color: pal.textMuted }}
                      >
                        恢复默认最大
                      </button>
                      <button
                        type="button"
                        disabled={Boolean((!draftStart && !draftEnd) || (draftStart && draftEnd && draftStart > draftEnd))}
                        onClick={() => {
                          onCustomRangeChange({
                            startDate: draftStart.trim(),
                            endDate: draftEnd.trim(),
                          });
                          setOpenMenu('none');
                        }}
                        className="px-2.5 py-1 rounded text-[11px] font-semibold cursor-pointer disabled:opacity-40"
                        style={{ background: pal.accent, color: '#fff' }}
                        data-testid="pro-range-custom-apply"
                      >
                        应用区间
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10.5px] font-mono" style={{ color: pal.textMuted }}>
            {barsCount > 0 && barStartDate && barEndDate && (
              <span data-testid="pro-range-span-readout">
                已加载 {barStartDate.slice(0, 10)} ~ {barEndDate.slice(0, 10)} · {barsCount.toLocaleString()} 根
              </span>
            )}
            {rangeTruncated && (
              <span
                className="px-1.5 py-0.5 rounded border text-[10px] font-sans"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.45)',
                  background: 'rgba(245, 158, 11, 0.14)',
                  color: pal.warning,
                }}
                title={`当前周期单次最多加载 ${PRO_MAX_BARS_HARD_CAP.toLocaleString()} 根，已保留区间内最近 ${PRO_MAX_BARS_HARD_CAP.toLocaleString()} 根；如需更长跨度可切换更高周期`}
                data-testid="pro-range-truncated-badge"
              >
                已封顶 {PRO_MAX_BARS_HARD_CAP.toLocaleString()} 根（可切大周期）
              </span>
            )}
          </div>
        </div>
      )}

      {/* Row 1.5b: Multi-Day Intraday Range Bar + Custom Date Picker + Overlay Chips */}
      {isIntraday && onIntradayRangeKeyChange && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t"
          style={{ borderColor: pal.border }}
          data-testid="pro-intraday-range-bar"
        >
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-[10.5px] mr-0.5" style={{ color: pal.textMuted }}>
              分时范围:
            </span>
            <div
              className="inline-flex items-center rounded-md p-0.5 border"
              style={{ borderColor: pal.border, background: pal.bg }}
              data-testid="pro-intraday-range-group"
            >
              {PRO_INTRADAY_RANGE_PRESETS.map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  title={opt.title}
                  onClick={() => {
                    onIntradayRangeKeyChange(opt.key);
                    setOpenMenu('none');
                  }}
                  className={pillCls}
                  style={pillStyle(intradayRangeKey === opt.key)}
                  data-testid={`pro-intraday-range-${opt.key}`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {onIntradayCustomRangeChange && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    if (openMenu !== 'intradayCustomRange') {
                      setIntradayDraftStart(
                        intradayCustomRange?.startDate || (intradayStartDate ? intradayStartDate.slice(0, 10) : ''),
                      );
                      setIntradayDraftEnd(
                        intradayCustomRange?.endDate || (intradayEndDate ? intradayEndDate.slice(0, 10) : ''),
                      );
                      setOpenMenu('intradayCustomRange');
                    } else {
                      setOpenMenu('none');
                    }
                  }}
                  className={`${pillCls} inline-flex items-center gap-1`}
                  style={pillStyle(intradayRangeKey === 'CUSTOM')}
                  title={`自定义分时起止日期（≤${PRO_INTRADAY_1M_MAX_DAYS}日保持1m，21–${PRO_INTRADAY_HARD_MAX_DAYS}日自动降采样5m）`}
                  data-testid="pro-intraday-range-custom-btn"
                >
                  <Calendar className="w-3 h-3" />
                  <span>
                    {intradayRangeKey === 'CUSTOM' && intradayCustomRange
                      ? `${intradayCustomRange.startDate || '起'} ~ ${intradayCustomRange.endDate || '今'}`
                      : '自定义'}
                  </span>
                </button>

                {openMenu === 'intradayCustomRange' && (
                  <div
                    className="absolute left-0 top-full mt-1 p-3 rounded-lg border shadow-xl z-40 w-72 space-y-2.5 text-[11px]"
                    style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                    data-testid="pro-intraday-range-custom-popover"
                  >
                    <div className="flex items-center justify-between font-semibold" style={{ color: pal.textPrimary }}>
                      <span>自定义分时区间（上限 {PRO_INTRADAY_HARD_MAX_DAYS} 交易日）</span>
                      <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                        <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <label className="space-y-1">
                        <span className="block text-[10px]" style={{ color: pal.textMuted }}>
                          开始日期
                        </span>
                        <input
                          type="date"
                          value={intradayDraftStart}
                          onChange={(e) => setIntradayDraftStart(e.target.value)}
                          className="w-full px-1.5 py-1 rounded border text-[11px] font-mono"
                          style={{
                            background: pal.bg,
                            borderColor: pal.border,
                            color: pal.textPrimary,
                          }}
                          data-testid="pro-intraday-range-start-input"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="block text-[10px]" style={{ color: pal.textMuted }}>
                          结束日期
                        </span>
                        <input
                          type="date"
                          value={intradayDraftEnd}
                          onChange={(e) => setIntradayDraftEnd(e.target.value)}
                          className="w-full px-1.5 py-1 rounded border text-[11px] font-mono"
                          style={{
                            background: pal.bg,
                            borderColor: pal.border,
                            color: pal.textPrimary,
                          }}
                          data-testid="pro-intraday-range-end-input"
                        />
                      </label>
                    </div>
                    {intradayDraftStart && intradayDraftEnd && intradayDraftStart > intradayDraftEnd && (
                      <div className="text-[10.5px]" style={{ color: pal.up }}>
                        开始日期不能晚于结束日期
                      </div>
                    )}
                    <div className="flex items-center justify-between pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          onIntradayCustomRangeChange(null);
                          setOpenMenu('none');
                        }}
                        className="px-2 py-1 rounded border text-[11px] cursor-pointer"
                        style={{ borderColor: pal.border, color: pal.textMuted }}
                      >
                        恢复 1 日
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(
                          (!intradayDraftStart && !intradayDraftEnd) ||
                            (intradayDraftStart &&
                              intradayDraftEnd &&
                              intradayDraftStart > intradayDraftEnd),
                        )}
                        onClick={() => {
                          onIntradayCustomRangeChange({
                            startDate: intradayDraftStart.trim(),
                            endDate: intradayDraftEnd.trim(),
                          });
                          setOpenMenu('none');
                        }}
                        className="px-2.5 py-1 rounded text-[11px] font-semibold cursor-pointer disabled:opacity-40"
                        style={{ background: pal.accent, color: '#fff' }}
                        data-testid="pro-intraday-range-custom-apply"
                      >
                        应用区间
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10.5px] font-mono" style={{ color: pal.textMuted }}>
            {intradayPointsCount > 0 && intradayStartDate && intradayEndDate && (
              <span data-testid="pro-intraday-span-readout">
                已加载 {intradayStartDate.slice(0, 10)} ~ {intradayEndDate.slice(0, 10)} · {intradayDaysCount}日 · {intradayPointsCount.toLocaleString()}点
              </span>
            )}
            {intradayAutoDownsampled && (
              <span
                className="px-1.5 py-0.5 rounded border text-[10px] font-sans"
                style={{
                  borderColor: 'rgba(56, 189, 248, 0.45)',
                  background: 'rgba(56, 189, 248, 0.14)',
                  color: pal.accent,
                }}
                title="自定义区间超过 20 个交易日，已自动切换为 5m 连续分时折线以保证流畅度"
                data-testid="pro-intraday-downsampled-badge"
              >
                超20日已自动降采样 5m
              </span>
            )}
            {intradayTruncated && (
              <span
                className="px-1.5 py-0.5 rounded border text-[10px] font-sans"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.45)',
                  background: 'rgba(245, 158, 11, 0.14)',
                  color: pal.warning,
                }}
                title="单次连续分时最多支持 60 个交易日，已保留区间内最近 60 个交易日"
                data-testid="pro-intraday-truncated-badge"
              >
                已封顶 {PRO_INTRADAY_HARD_MAX_DAYS} 交易日
              </span>
            )}
          </div>
        </div>
      )}

      {/* Row 1.6: Active Intraday Overlay Chips */}
      {isIntraday && intradayOverlaySymbols.length > 0 && onIntradayOverlaySymbolsChange && (
        <div
          className="flex flex-wrap items-center gap-1.5 pt-1 border-t text-[11px]"
          style={{ borderColor: pal.border }}
          data-testid="pro-intraday-overlay-chips"
        >
          <span className="text-[10.5px]" style={{ color: pal.textMuted }}>
            已叠加({intradayOverlaySymbols.length}):
          </span>
          {intradayOverlaySymbols.map((ovSym, idx) => {
            const color = INTRADAY_OVERLAY_PALETTE[idx % INTRADAY_OVERLAY_PALETTE.length];
            const label =
              intradayOverlayNames[ovSym] ||
              BROAD_INDEX_QUICK_OVERLAYS.find((b) => b.symbol === ovSym)?.name ||
              ovSym;
            return (
              <span
                key={ovSym}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10.5px]"
                style={{
                  borderColor: pal.border,
                  background: pal.bg,
                  color: pal.textPrimary,
                }}
                data-testid={`pro-intraday-chip-${ovSym}`}
              >
                <span
                  className="inline-block w-2 h-2 rounded-full shrink-0"
                  style={{ background: color }}
                />
                <span>{label}</span>
                <button
                  type="button"
                  onClick={() =>
                    onIntradayOverlaySymbolsChange(
                      intradayOverlaySymbols.filter((s) => s !== ovSym),
                    )
                  }
                  className="hover:opacity-75 cursor-pointer"
                  title={`移除 ${label}`}
                >
                  <X className="w-3 h-3" style={{ color: pal.textMuted }} />
                </button>
              </span>
            );
          })}
          <button
            type="button"
            onClick={() => onIntradayOverlaySymbolsChange([])}
            className="text-[10.5px] hover:underline cursor-pointer ml-1"
            style={{ color: pal.textMuted }}
            data-testid="pro-intraday-overlay-clear"
          >
            清空全部
          </button>
        </div>
      )}

      {/* Row 2: Sub-pane multi-selector + Measure & 3-Piece Drawing Toolbox */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* Sub-pane selector (unlimited multi-select for both K-line and Intraday) */}
        <div className="flex flex-wrap items-center gap-1">
          {(() => {
            const activeIntradaySubs: IntradaySubMode[] =
              intradaySubModes ?? (intradaySub ? [intradaySub] : []);
            return (
              <>
                <span
                  className="text-[10.5px] mr-0.5"
                  style={{ color: pal.textMuted }}
                  data-testid="pro-subpane-count-label"
                >
                  {isIntraday
                    ? `分时副图(已选${activeIntradaySubs.length}):`
                    : `副图(已选${subPanes.length}):`}
                </span>
                {isIntraday ? (
                  <>
                    {(
                      [
                        { id: 'volume', label: '成交额', show: true, disabled: false },
                        {
                          id: 'intraday_flow',
                          label: '主力/ETF流',
                          show:
                            hasIntradayFlow ||
                            intradayFlowDisabledReason === 'flow_days_limit_exceeded',
                          disabled: intradayFlowDisabledReason === 'flow_days_limit_exceeded',
                        },
                        { id: 'macd', label: 'MACD', show: true, disabled: false },
                        { id: 'kdj', label: 'KDJ', show: true, disabled: false },
                        { id: 'rsi', label: 'RSI', show: true, disabled: false },
                      ] as const
                    )
                      .filter((o) => o.show)
                      .map((o) => {
                        const active = activeIntradaySubs.includes(o.id) && !o.disabled;
                        return (
                          <button
                            key={o.id}
                            type="button"
                            disabled={o.disabled}
                            onClick={() => {
                              if (onToggleIntradaySubMode) {
                                onToggleIntradaySubMode(o.id);
                              } else {
                                onIntradaySubChange?.(o.id);
                              }
                            }}
                            title={
                              o.disabled
                                ? '逐笔主动资金流仅支持 ≤5 个交易日，超过 5 日已自动移出主力流并保留其余副图'
                                : undefined
                            }
                            className={`${pillCls} disabled:opacity-45 disabled:cursor-not-allowed`}
                            style={pillStyle(active)}
                            data-testid={`pro-intraday-sub-${o.id}`}
                          >
                            {o.label}
                          </button>
                        );
                      })}
                    {(intradayFlowNotice ||
                      intradayFlowDisabledReason === 'flow_days_limit_exceeded') && (
                      <span
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px]"
                        style={{
                          borderColor: 'rgba(245, 158, 11, 0.4)',
                          background: 'rgba(245, 158, 11, 0.10)',
                          color: pal.warning,
                        }}
                        data-testid="pro-intraday-flow-notice"
                      >
                        <span>
                          {intradayFlowNotice ||
                            '逐笔资金流仅支持 ≤5 交易日，超 5 日已自动移出主力流'}
                        </span>
                        {onDismissIntradayFlowNotice && intradayFlowNotice && (
                          <button
                            type="button"
                            onClick={onDismissIntradayFlowNotice}
                            className="cursor-pointer hover:opacity-75"
                          >
                            <X className="w-2.5 h-2.5" />
                          </button>
                        )}
                      </span>
                    )}
                  </>
                ) : (
                  subPaneOptions
                    .filter((o) => o.show)
                    .map((o) => {
                      const active = subPanes.includes(o.id);
                      return (
                        <button
                          key={o.id}
                          type="button"
                          onClick={() => onToggleSubPane(o.id)}
                          className={pillCls}
                          style={pillStyle(active)}
                          data-testid={`pro-subpane-${o.id}`}
                        >
                          {o.label}
                        </button>
                      );
                    })
                )}
              </>
            );
          })()}
        </div>

        {/* Right: Measure + 3-piece drawings + Drawings Manager */}
        {!isIntraday && (
          <div className="flex flex-wrap items-center gap-1 relative">
            <button
              type="button"
              onClick={() => onSelectTool(activeTool === 'measure' ? 'none' : 'measure')}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(activeTool === 'measure')}
              title="区间测距统计（也可直接按住 Shift + 拖拽）"
              data-testid="pro-tool-measure"
            >
              <Ruler className="w-3 h-3" />
              <span>测距</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectTool(activeTool === 'hline' ? 'none' : 'hline')}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(activeTool === 'hline')}
              title="点击主图画水平支撑/压力线"
              data-testid="pro-tool-hline"
            >
              <Minus className="w-3 h-3" />
              <span>水平线</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectTool(activeTool === 'trendline' ? 'none' : 'trendline')}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(activeTool === 'trendline')}
              title="依次点击两点画趋势线"
              data-testid="pro-tool-trendline"
            >
              <TrendingUp className="w-3 h-3" />
              <span>趋势线</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectTool(activeTool === 'price_note' ? 'none' : 'price_note')}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(activeTool === 'price_note')}
              title="点击主图放置价格文字标注"
              data-testid="pro-tool-price-note"
            >
              <StickyNote className="w-3 h-3" />
              <span>标注</span>
            </button>

            <button
              type="button"
              onClick={() => setOpenMenu((m) => (m === 'drawings' ? 'none' : 'drawings'))}
              className={`${pillCls} inline-flex items-center gap-1`}
              style={pillStyle(openMenu === 'drawings' || drawings.length > 0)}
              data-testid="pro-drawings-manager-btn"
            >
              <Pencil className="w-3 h-3" />
              <span>画线 ({drawings.length})</span>
            </button>

            {openMenu === 'drawings' && (
              <div
                className="absolute right-0 top-full mt-1 p-2.5 rounded-lg border shadow-xl z-40 w-72 space-y-2 text-[11px]"
                style={{ background: pal.tooltipBg, borderColor: pal.tooltipBorder }}
                data-testid="pro-drawings-manager"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold" style={{ color: pal.textPrimary }}>
                    我的画线标注 ({drawings.length})
                  </span>
                  <div className="flex items-center gap-1.5">
                    {drawings.length > 0 && (
                      <button
                        type="button"
                        onClick={onClearDrawings}
                        className="text-[10px] hover:underline cursor-pointer"
                        style={{ color: pal.up }}
                      >
                        清空
                      </button>
                    )}
                    <button type="button" onClick={() => setOpenMenu('none')} className="cursor-pointer">
                      <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
                    </button>
                  </div>
                </div>

                {!drawingsTableReady && (
                  <div
                    className="px-2 py-1 rounded text-[10px] border"
                    style={{
                      borderColor: pal.warning,
                      color: pal.warning,
                      background: 'rgba(245, 158, 11, 0.08)',
                    }}
                  >
                    画线表尚未迁移，当前为会话内存态（刷新不持久）。
                  </div>
                )}

                {drawings.length === 0 ? (
                  <div className="py-3 text-center text-[11px]" style={{ color: pal.textMuted }}>
                    暂无画线，选择上方工具后点击主图即可添加。
                  </div>
                ) : (
                  <div className="max-h-48 overflow-y-auto space-y-1">
                    {drawings.map((dr) => (
                      <div
                        key={dr.drawing_id}
                        className="flex items-center justify-between gap-2 px-2 py-1 rounded border"
                        style={{ borderColor: pal.border }}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-medium" style={{ color: pal.textPrimary }}>
                            {dr.label || dr.drawing_type}
                          </div>
                          <div className="text-[10px] font-mono" style={{ color: pal.textMuted }}>
                            {dr.drawing_type} · {dr.points.map((pt) => fmtPrice(pt.price, precision)).join(' → ')}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => onToggleDrawingVisible(dr)}
                          title={dr.visible ? '隐藏' : '显示'}
                          className="p-1 rounded hover:opacity-80 cursor-pointer"
                          style={{ color: pal.textMuted }}
                        >
                          {dr.visible ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => onDeleteDrawing(dr.drawing_id)}
                          title="删除"
                          className="p-1 rounded hover:opacity-80 cursor-pointer"
                          style={{ color: pal.up }}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------- Range Measurement Floating Card ---------- */

export function RangeMeasureCard({
  result,
  precision,
  isDark,
  onClose,
}: {
  result: RangeMeasureResult;
  precision: 2 | 3;
  isDark: boolean;
  onClose: () => void;
}) {
  const pal = getProChartPalette(isDark);
  const isUp = result.pctReturn >= 0;

  return (
    <div
      className="absolute bottom-3 left-3 z-30 rounded-lg border p-2.5 shadow-xl text-[11px] max-w-sm"
      style={{
        background: pal.tooltipBg,
        borderColor: pal.accent,
        color: pal.textPrimary,
        fontFamily: PRO_MONO_FONT,
        fontVariantNumeric: 'tabular-nums',
      }}
      data-testid="pro-range-measure-card"
    >
      <div className="flex items-center justify-between gap-3 mb-1.5 pb-1 border-b" style={{ borderColor: pal.border }}>
        <span className="font-semibold">
          区间测距 · {result.startDate} ~ {result.endDate} ({result.tradingDays}日)
        </span>
        <button type="button" onClick={onClose} className="cursor-pointer" aria-label="关闭测距卡">
          <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
        </button>
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-1">
        <div>
          <span style={{ color: pal.textMuted }}>区间涨跌: </span>
          <strong style={{ color: isUp ? pal.up : pal.down }}>{fmtSignedPct(result.pctReturn)}</strong>
        </div>
        <div>
          <span style={{ color: pal.textMuted }}>区间振幅: </span>
          <strong>{result.amplitudePct.toFixed(2)}%</strong>
        </div>
        <div>
          <span style={{ color: pal.textMuted }}>最高/最低: </span>
          <span>
            {fmtPrice(result.highPrice, precision)} / {fmtPrice(result.lowPrice, precision)}
          </span>
        </div>
        <div>
          <span style={{ color: pal.textMuted }}>区间均价: </span>
          <span>{fmtPrice(result.avgPrice, precision)}</span>
        </div>
        <div>
          <span style={{ color: pal.textMuted }}>累计成交: </span>
          <span>{fmtAmountCompact(result.totalAmountYuan)}</span>
        </div>
        {result.totalTurnoverPct != null && (
          <div>
            <span style={{ color: pal.textMuted }}>累计换手: </span>
            <span>{fmtTurnoverPct(result.totalTurnoverPct)}</span>
          </div>
        )}
        {result.cumMainNetYuan != null && (
          <div>
            <span style={{ color: pal.textMuted }}>主力净流: </span>
            <strong style={{ color: result.cumMainNetYuan >= 0 ? pal.up : pal.down }}>
              {fmtSignedFlow(result.cumMainNetYuan)}
            </strong>
          </div>
        )}
        {result.cumEtfPassiveYuan != null && (
          <div>
            <span style={{ color: pal.textMuted }}>ETF被动流: </span>
            <strong style={{ color: result.cumEtfPassiveYuan >= 0 ? pal.up : pal.down }}>
              {fmtSignedFlow(result.cumEtfPassiveYuan)}
            </strong>
          </div>
        )}
        {result.chipProfitStartPct != null && result.chipProfitEndPct != null && (
          <div className="col-span-2 pt-0.5 border-t" style={{ borderColor: pal.border }}>
            <span style={{ color: pal.textMuted }}>筹码获利盘演变: </span>
            <strong>
              {result.chipProfitStartPct.toFixed(1)}% → {result.chipProfitEndPct.toFixed(1)}%
            </strong>
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------- Event Glassbox Detail Bubble ---------- */

export function EventGlassboxPopover({
  event,
  isDark,
  onClose,
}: {
  event: ChartOverlayEventItem;
  isDark: boolean;
  onClose: () => void;
}) {
  const pal = getProChartPalette(isDark);
  return (
    <div
      className="absolute top-12 right-4 z-30 rounded-lg border p-3 shadow-xl text-xs w-72 space-y-1.5"
      style={{ background: pal.tooltipBg, borderColor: pal.purple, color: pal.textPrimary }}
      data-testid="pro-event-glassbox"
    >
      <div className="flex items-center justify-between gap-2">
        <span
          className="px-1.5 py-0.5 rounded text-[10px] font-semibold"
          style={{ background: 'rgba(167, 139, 250, 0.18)', color: pal.purple }}
        >
          {event.badge} · {event.date}
        </span>
        <button type="button" onClick={onClose} className="cursor-pointer" aria-label="关闭事件详情">
          <X className="w-3.5 h-3.5" style={{ color: pal.textMuted }} />
        </button>
      </div>
      <div className="font-semibold leading-snug">{event.title}</div>
      <div className="text-[11px] leading-relaxed" style={{ color: pal.textMuted }}>
        {event.detail}
      </div>
    </div>
  );
}
