/**
 * ProMarketChart — Unified Professional Market Terminal Component (SOP Wave 2 · Package V4).
 *
 * Shared by both `01 行情深度` (MarketTerminalView) and `04 个股验证` (StockPanel / TradingViewKlineChart):
 * - Wrapped in `<ProChartFrame />` (Fullscreen Reader Modal, Reset View, 2x HD PNG / SVG export).
 * - Multi-pane 60fps Lightweight-Charts v5.4 K-line (`15m/30m/60m/1d/1w/1M`) +
 *   241-min standard symmetric dual-axis ECharts SVG intraday (`1m/5m`).
 * - Keyboard navigation (`←/→` step crosshair + ChipProfileStrip evolution, `↑/↓` zoom,
 *   `Home/End` jump, `Esc` exit tool) without hijacking input elements.
 * - Persistent 3-piece drawings synced with `/api/v2/workspace/chart-drawings` (graceful fallback).
 * - Serendipity proprietary research overlays via `/api/v2/stocks/{symbol}/chart-overlays`.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import {
  fetchStockChartOverlays,
  type ChartOverlayEventItem,
  type StockChartOverlaysData,
} from '../../../api/stocks';
import {
  createChartDrawing,
  deleteChartDrawing,
  fetchChartDrawings,
  updateChartDrawing,
  type ChartDrawingItem,
  type ChartDrawingType,
  type CockpitIntradayData,
} from '../../../api/workspace';
import { useTheme } from '../../../features/theme/ThemeProvider';
import {
  applyPriceAdjustment,
  getAssetPricePrecision,
  type AssetKind,
  type PriceAdjustMode,
} from './chartFormatters';
import { getProChartPalette } from './chartTheme';
import ProChartFrame from './ProChartFrame';
import ProChartToolbarAndDrawings, {
  EventGlassboxPopover,
  RangeMeasureCard,
  type ProChartPeriod,
} from './ProChartToolbarAndDrawings';
import ProIntradayCanvas, {
  type IntradayOverlayMode,
  type IntradaySubMode,
  type IntradayVwapMode,
  type ProIntradayCanvasHandle,
} from './ProIntradayCanvas';
import ProKlineCanvas, {
  type ProActiveTool,
  type ProKlineBar,
  type ProKlineCanvasHandle,
  type ProMainOverlayMode,
  type ProResearchOverlayToggles,
  type ProSubPaneId,
  type RangeMeasureResult,
} from './ProKlineCanvas';
import {
  getDefaultVisibleBars,
  type ProChartRangeKey,
  type ProCustomDateRange,
  type ProIntradayRangeKey,
} from './rangePresets';

export interface ProMarketChartProps {
  symbol: string;
  name?: string;
  assetType?: AssetKind;
  /** Controlled or uncontrolled period */
  period?: ProChartPeriod;
  defaultPeriod?: ProChartPeriod;
  periods?: ProChartPeriod[];
  onPeriodChange?: (p: ProChartPeriod) => void;
  /** K-line bars (sorted ascending) */
  bars: ProKlineBar[];
  /** Adjustment mode of the supplied `bars` (default 'raw' for stock daily, 'qfq' for cockpit bars) */
  barsSourceAdjust?: PriceAdjustMode;
  /** Default display adjustment mode (defaults to 'qfq') */
  defaultAdjustMode?: PriceAdjustMode;
  onAdjustModeChange?: (mode: PriceAdjustMode) => void;
  /** Optional double-click drilldown from daily K-line into that trading day's 1m intraday */
  onDrillIntraday?: (tradeDate: string) => void;
  /** Optional adaptive time range controls (presets + custom date picker) */
  rangeKey?: ProChartRangeKey;
  onRangeKeyChange?: (next: ProChartRangeKey) => void;
  customRange?: ProCustomDateRange | null;
  onCustomRangeChange?: (next: ProCustomDateRange | null) => void;
  rangeTruncated?: boolean;
  /** Initial visible bars count when fitContentOnLoad is false */
  defaultVisibleBars?: number;
  /** When true, fit the entire loaded bar span across the canvas */
  fitContentOnLoad?: boolean;
  /** Intraday data when period is '1m' */
  intradayData?: CockpitIntradayData | null;
  intradayLoading?: boolean;
  intradayError?: string | null;
  /** M3: Multi-day continuous intraday range & overlay symbols */
  intradayRangeKey?: ProIntradayRangeKey;
  onIntradayRangeKeyChange?: (next: ProIntradayRangeKey) => void;
  intradayCustomRange?: ProCustomDateRange | null;
  onIntradayCustomRangeChange?: (next: ProCustomDateRange | null) => void;
  intradayOverlaySymbols?: string[];
  onIntradayOverlaySymbolsChange?: (next: string[]) => void;
  /** Optional external research overlays; if omitted and autoFetchOverlays=true for stock, fetches automatically */
  overlays?: StockChartOverlaysData | null;
  autoFetchOverlays?: boolean;
  /** Default sub-panes (unlimited) */
  defaultSubPanes?: ProSubPaneId[];
  macroOverlayKey?: string;
  macroOverlayLabel?: string;
  onIntradaySubModesChange?: (modes: IntradaySubMode[]) => void;
  /** Normal (non-fullscreen) chart height in px */
  height?: number;
  headerLeft?: ReactNode;
  headerExtra?: ReactNode;
  className?: string;
  testId?: string;
}

const DEFAULT_PERIODS: ProChartPeriod[] = ['1m', '1d', '1w', '1M'];

const DEFAULT_OVERLAY_TOGGLES: ProResearchOverlayToggles = {
  showChipAvgCost: false,
  showPeMedian: false,
  showUserAnchors: false,
  eventCategories: {
    earnings: true,
    ex_dividend: true,
    unlock: false,
    inst_survey: false,
    block_trade: false,
    hypothesis: true,
  },
};

export default function ProMarketChart({
  symbol,
  name,
  assetType = 'stock',
  period: controlledPeriod,
  defaultPeriod = '1d',
  periods = DEFAULT_PERIODS,
  onPeriodChange,
  onDrillIntraday,
  rangeKey,
  onRangeKeyChange,
  customRange = null,
  onCustomRangeChange,
  rangeTruncated = false,
  defaultVisibleBars,
  fitContentOnLoad = false,
  bars,
  barsSourceAdjust = 'qfq',
  defaultAdjustMode = 'qfq',
  onAdjustModeChange,
  intradayData = null,
  intradayLoading = false,
  intradayError = null,
  intradayRangeKey = '1D',
  onIntradayRangeKeyChange,
  intradayCustomRange = null,
  onIntradayCustomRangeChange,
  intradayOverlaySymbols = [],
  onIntradayOverlaySymbolsChange,
  overlays: externalOverlays,
  autoFetchOverlays = true,
  defaultSubPanes,
  macroOverlayKey,
  macroOverlayLabel,
  onIntradaySubModesChange,
  height = 520,
  headerLeft,
  headerExtra,
  className = '',
  testId = 'pro-market-chart',
}: ProMarketChartProps) {
  const { theme } = useTheme();
  const isDark = theme !== 'light';
  const pal = getProChartPalette(isDark);

  const [internalPeriod, setInternalPeriod] = useState<ProChartPeriod>(defaultPeriod);
  const period = controlledPeriod ?? internalPeriod;
  const isIntraday = period === '1m';

  const [adjustMode, setAdjustMode] = useState<PriceAdjustMode>(defaultAdjustMode);
  const [mainOverlay, setMainOverlay] = useState<ProMainOverlayMode>('ma');
  const [maPeriods, setMaPeriods] = useState<number[]>([5, 10, 20, 60]);
  const [intradayOverlay, setIntradayOverlay] = useState<IntradayOverlayMode>('avg');
  const [intradayVwapMode, setIntradayVwapMode] = useState<IntradayVwapMode>('daily');
  const [intradaySubModes, setIntradaySubModes] = useState<IntradaySubMode[]>(['volume']);
  const [intradayFlowNotice, setIntradayFlowNotice] = useState<string | null>(null);

  const [subPanes, setSubPanes] = useState<ProSubPaneId[]>(
    () => defaultSubPanes ?? ['volume', 'macd'],
  );
  const [hollowUpCandles, setHollowUpCandles] = useState(false);
  const [logScale, setLogScale] = useState(false);
  const [magnetCrosshair, setMagnetCrosshair] = useState(true);
  const [showChipProfile, setShowChipProfile] = useState(assetType === 'stock');
  const [showMiniTooltip, setShowMiniTooltip] = useState(false);

  const [activeTool, setActiveTool] = useState<ProActiveTool>('none');
  const [rangeMeasure, setRangeMeasure] = useState<RangeMeasureResult | null>(null);
  const [selectedEvent, setSelectedEvent] = useState<ChartOverlayEventItem | null>(null);

  // Persistent drawings state
  const [drawings, setDrawings] = useState<ChartDrawingItem[]>([]);
  const [drawingsTableReady, setDrawingsTableReady] = useState(true);
  const localIdRef = useRef(-1);

  // Research overlays state
  const [fetchedOverlays, setFetchedOverlays] = useState<StockChartOverlaysData | null>(null);
  const [overlayToggles, setOverlayToggles] = useState<ProResearchOverlayToggles>(
    DEFAULT_OVERLAY_TOGGLES,
  );
  const overlays = externalOverlays !== undefined ? externalOverlays : fetchedOverlays;

  const klineRef = useRef<ProKlineCanvasHandle | null>(null);
  const intradayRef = useRef<ProIntradayCanvasHandle | null>(null);

  const precision = useMemo(
    () => getAssetPricePrecision(assetType, symbol),
    [assetType, symbol],
  );

  // Load persisted drawings whenever symbol or period changes
  useEffect(() => {
    if (!symbol || isIntraday) return undefined;
    let alive = true;
    fetchChartDrawings({ symbol, period })
      .then((res) => {
        if (!alive) return;
        if (res.ok && res.data) {
          setDrawings(res.data.items ?? []);
          setDrawingsTableReady(Boolean(res.data.table_ready));
        }
      })
      .catch(() => {
        if (alive) setDrawingsTableReady(false);
      });
    return () => {
      alive = false;
    };
  }, [symbol, period, isIntraday]);

  // Auto-fetch proprietary research overlays for stocks
  useEffect(() => {
    if (externalOverlays !== undefined || !autoFetchOverlays || assetType !== 'stock' || !symbol) {
      return undefined;
    }
    let alive = true;
    const includeEtf = subPanes.includes('etf_flow');
    fetchStockChartOverlays(symbol, { includeEtfFlow: includeEtf })
      .then((res) => {
        if (alive && res.ok && res.data) {
          setFetchedOverlays(res.data);
        }
      })
      .catch(() => {
        if (alive) setFetchedOverlays(null);
      });
    return () => {
      alive = false;
    };
  }, [symbol, assetType, externalOverlays, autoFetchOverlays, subPanes]);

  // Apply lossless price adjustment + merge ETF passive daily flow from overlays if available
  const adjustedBars = useMemo<ProKlineBar[]>(() => {
    if (!bars.length) return [];
    const effAdjust: PriceAdjustMode = assetType === 'stock' ? adjustMode : 'raw';
    const effSrc: PriceAdjustMode = assetType === 'stock' ? barsSourceAdjust : 'raw';
    const adj = applyPriceAdjustment(bars, effAdjust, effSrc);
    const etfMap = overlays?.range_flow_series?.etf_passive_daily;
    if (!etfMap) return adj;
    return adj.map((b) => {
      const d = b.time.slice(0, 10);
      const ep = etfMap[d];
      return ep !== undefined ? { ...b, etf_passive_flow: ep } : b;
    });
  }, [bars, assetType, adjustMode, barsSourceAdjust, overlays]);

  const hasMacroAnchor = useMemo(
    () => bars.some((b) => b.macro_overlay_value != null && Number.isFinite(b.macro_overlay_value)),
    [bars],
  );

  const handlePeriodChange = useCallback(
    (next: ProChartPeriod) => {
      setInternalPeriod(next);
      onPeriodChange?.(next);
      setRangeMeasure(null);
      setSelectedEvent(null);
      setActiveTool('none');
    },
    [onPeriodChange],
  );

  const handleSelectIntradayQuick = useCallback(
    (nextRange: ProIntradayRangeKey) => {
      setInternalPeriod('1m');
      onPeriodChange?.('1m');
      onIntradayRangeKeyChange?.(nextRange);
      setRangeMeasure(null);
      setSelectedEvent(null);
      setActiveTool('none');
    },
    [onPeriodChange, onIntradayRangeKeyChange],
  );

  const handleAutoRemoveFlowSubMode = useCallback((nextModes: IntradaySubMode[], reason: string) => {
    setIntradaySubModes(nextModes);
    setIntradayFlowNotice(reason);
  }, []);

  const handleToggleIntradaySubMode = useCallback((mode: IntradaySubMode) => {
    setIntradaySubModes((prev) =>
      prev.includes(mode) ? prev.filter((x) => x !== mode) : [...prev, mode],
    );
  }, []);

  const intradayOverlayNames = useMemo<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    for (const ov of intradayData?.overlay_series ?? []) {
      map[ov.symbol] = ov.name || ov.symbol;
    }
    return map;
  }, [intradayData?.overlay_series]);

  useEffect(() => {
    if ((intradayData?.days_count ?? 1) <= 5) {
      setIntradayFlowNotice(null);
    }
  }, [intradayData?.days_count]);

  // Notify parent when real intraday sub-panes change (e.g. to show tick-level flow summary strip)
  const onIntradaySubModesChangeRef = useRef(onIntradaySubModesChange);
  onIntradaySubModesChangeRef.current = onIntradaySubModesChange;
  useEffect(() => {
    onIntradaySubModesChangeRef.current?.(intradaySubModes);
  }, [intradaySubModes]);

  // Sync external macro overlay selection into K-line subPanes (auto-show/hide `macro_anchor`)
  const prevMacroKeyRef = useRef<string | undefined>(macroOverlayKey);
  useEffect(() => {
    if (macroOverlayKey === prevMacroKeyRef.current) return;
    prevMacroKeyRef.current = macroOverlayKey;
    if (macroOverlayKey) {
      setSubPanes((prev) => (prev.includes('macro_anchor') ? prev : [...prev, 'macro_anchor']));
    } else if (macroOverlayKey === '') {
      setSubPanes((prev) => prev.filter((x) => x !== 'macro_anchor'));
    }
  }, [macroOverlayKey]);

  const handleAdjustChange = useCallback(
    (m: PriceAdjustMode) => {
      setAdjustMode(m);
      onAdjustModeChange?.(m);
    },
    [onAdjustModeChange],
  );

  const handleToggleMaPeriod = useCallback((p: number) => {
    setMaPeriods((prev) =>
      prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p].sort((a, b) => a - b),
    );
  }, []);

  const handleToggleSubPane = useCallback((id: ProSubPaneId) => {
    setSubPanes((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }, []);

  const handleCreateDrawing = useCallback(
    (type: ChartDrawingType, points: Array<{ time?: string; price: number }>, defaultLabel?: string) => {
      const autoLabel =
        defaultLabel ??
        (type === 'hline'
          ? `支撑/压力 ${points[0]?.price.toFixed(precision)}`
          : type === 'trendline'
            ? '趋势线'
            : `标注 ${points[0]?.price.toFixed(precision)}`);
      const color = type === 'hline' ? pal.warning : type === 'trendline' ? pal.accent : pal.purple;
      const lineStyle = type === 'hline' ? 'dashed' : 'solid';

      const appendLocal = () => {
        const nowIso = new Date().toISOString();
        const item: ChartDrawingItem = {
          drawing_id: localIdRef.current--,
          symbol,
          period,
          drawing_type: type,
          label: autoLabel,
          color,
          line_style: lineStyle,
          points,
          visible: true,
          created_at: nowIso,
          updated_at: nowIso,
        };
        setDrawings((prev) => [...prev, item]);
      };

      if (!drawingsTableReady) {
        appendLocal();
        setActiveTool('none');
        return;
      }

      createChartDrawing({
        symbol,
        period,
        drawing_type: type,
        label: autoLabel,
        color,
        line_style: lineStyle,
        points,
        visible: true,
      })
        .then((res) => {
          if (res.ok && res.data?.item) {
            setDrawings((prev) => [...prev, res.data!.item]);
          } else {
            appendLocal();
          }
        })
        .catch(() => {
          setDrawingsTableReady(false);
          appendLocal();
        })
        .finally(() => {
          setActiveTool('none');
        });
    },
    [symbol, period, precision, pal.warning, pal.accent, pal.purple, drawingsTableReady],
  );

  const handleToggleDrawingVisible = useCallback(
    (drawing: ChartDrawingItem) => {
      const nextVisible = !drawing.visible;
      setDrawings((prev) =>
        prev.map((d) => (d.drawing_id === drawing.drawing_id ? { ...d, visible: nextVisible } : d)),
      );
      if (drawing.drawing_id > 0 && drawingsTableReady) {
        updateChartDrawing(drawing.drawing_id, { visible: nextVisible }).catch(() => {
          // keep optimistic local state
        });
      }
    },
    [drawingsTableReady],
  );

  const handleDeleteDrawing = useCallback(
    (drawingId: number) => {
      setDrawings((prev) => prev.filter((d) => d.drawing_id !== drawingId));
      if (drawingId > 0 && drawingsTableReady) {
        deleteChartDrawing(drawingId).catch(() => {
          // ignore
        });
      }
    },
    [drawingsTableReady],
  );

  const handleClearDrawings = useCallback(() => {
    const toDelete = drawings.filter((d) => d.drawing_id > 0);
    setDrawings([]);
    if (drawingsTableReady) {
      toDelete.forEach((d) => {
        deleteChartDrawing(d.drawing_id).catch(() => {});
      });
    }
  }, [drawings, drawingsTableReady]);

  // Keyboard navigation without hijacking text inputs
  const handleKeyDown = useCallback(
    (e: KeyboardEvent<HTMLDivElement>) => {
      const tag = (e.target as HTMLElement | null)?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (isIntraday) return;

      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        klineRef.current?.stepCrosshair(-1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        klineRef.current?.stepCrosshair(1);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        klineRef.current?.zoomIn();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        klineRef.current?.zoomOut();
      } else if (e.key === 'Home') {
        e.preventDefault();
        klineRef.current?.jumpToEdge('start');
      } else if (e.key === 'End') {
        e.preventDefault();
        klineRef.current?.jumpToEdge('end');
      } else if (e.key === 'Escape') {
        setActiveTool('none');
        setRangeMeasure(null);
        setSelectedEvent(null);
      }
    },
    [isIntraday],
  );

  const exportBaseName = `${symbol.replace(/[^a-zA-Z0-9._-]/g, '_')}_${period}`;

  return (
    <ProChartFrame
      title={name ? `${name} (${symbol})` : symbol}
      subtitle={!isIntraday && assetType === 'stock' ? (adjustMode === 'qfq' ? '前复权' : adjustMode === 'hfq' ? '后复权' : '不复权') : undefined}
      headerLeft={headerLeft}
      headerExtra={headerExtra}
      exportFilename={exportBaseName}
      getEChartsInstance={isIntraday ? () => intradayRef.current?.getEChartsInstance() ?? null : undefined}
      onExportPng={
        !isIntraday ? () => klineRef.current?.takeScreenshotPng(exportBaseName) : undefined
      }
      onResetView={() => {
        if (isIntraday) intradayRef.current?.resetView();
        else klineRef.current?.resetView();
      }}
      className={className}
      testId={testId}
    >
      {({ isFullscreen }) => {
        const baseHeight = isFullscreen
          ? Math.max(560, typeof window !== 'undefined' ? window.innerHeight - 165 : 700)
          : height;
        const activeSubCount = isIntraday ? intradaySubModes.length : subPanes.length;
        const multiDayExtra =
          isIntraday && (intradayData?.days_count ?? 1) > 1 ? 28 : 0;
        const effHeight = Math.max(baseHeight, 360 + activeSubCount * 110 + multiDayExtra);

        return (
          <div
            tabIndex={0}
            onKeyDown={handleKeyDown}
            className="outline-none flex flex-col w-full"
          >
            <ProChartToolbarAndDrawings
              isDark={isDark}
              assetType={assetType}
              isIntraday={isIntraday}
              periods={periods}
              period={period}
              onPeriodChange={handlePeriodChange}
              adjustMode={adjustMode}
              onAdjustModeChange={handleAdjustChange}
              mainOverlay={mainOverlay}
              onMainOverlayChange={setMainOverlay}
              maPeriods={maPeriods}
              onToggleMaPeriod={handleToggleMaPeriod}
              intradayOverlay={intradayOverlay}
              onIntradayOverlayChange={setIntradayOverlay}
              intradaySubModes={intradaySubModes}
              onToggleIntradaySubMode={handleToggleIntradaySubMode}
              hasIntradayFlow={Boolean(intradayData?.intraday_flow?.ready)}
              subPanes={subPanes}
              onToggleSubPane={handleToggleSubPane}
              hasMacroAnchor={hasMacroAnchor}
              macroOverlayLabel={macroOverlayLabel}
              hollowUpCandles={hollowUpCandles}
              onToggleHollowUp={() => setHollowUpCandles((v) => !v)}
              logScale={logScale}
              onToggleLogScale={() => setLogScale((v) => !v)}
              magnetCrosshair={magnetCrosshair}
              onToggleMagnet={() => setMagnetCrosshair((v) => !v)}
              showChipProfile={showChipProfile}
              onToggleChipProfile={() => setShowChipProfile((v) => !v)}
              showMiniTooltip={showMiniTooltip}
              onToggleMiniTooltip={() => setShowMiniTooltip((v) => !v)}
              activeTool={activeTool}
              onSelectTool={setActiveTool}
              drawings={drawings}
              drawingsTableReady={drawingsTableReady}
              onToggleDrawingVisible={handleToggleDrawingVisible}
              onDeleteDrawing={handleDeleteDrawing}
              onClearDrawings={handleClearDrawings}
              overlays={overlays}
              overlayToggles={overlayToggles}
              onOverlayTogglesChange={setOverlayToggles}
              precision={precision}
              rangeKey={rangeKey}
              onRangeKeyChange={onRangeKeyChange}
              customRange={customRange}
              onCustomRangeChange={onCustomRangeChange}
              rangeTruncated={rangeTruncated}
              barStartDate={adjustedBars.length ? adjustedBars[0].time : undefined}
              barEndDate={adjustedBars.length ? adjustedBars[adjustedBars.length - 1].time : undefined}
              barsCount={adjustedBars.length}
              primarySymbol={symbol}
              intradayRangeKey={intradayRangeKey}
              onIntradayRangeKeyChange={onIntradayRangeKeyChange}
              onSelectIntradayQuick={handleSelectIntradayQuick}
              intradayCustomRange={intradayCustomRange}
              onIntradayCustomRangeChange={onIntradayCustomRangeChange}
              intradayDaysCount={intradayData?.days_count ?? (intradayData?.trade_dates?.length || 1)}
              intradayStartDate={intradayData?.start_date ?? intradayData?.trade_date ?? null}
              intradayEndDate={intradayData?.end_date ?? intradayData?.trade_date ?? null}
              intradayPointsCount={intradayData?.points?.length ?? 0}
              intradayAutoDownsampled={Boolean(intradayData?.auto_downsampled)}
              intradayTruncated={Boolean(intradayData?.truncated)}
              intradayVwapMode={intradayVwapMode}
              onIntradayVwapModeChange={setIntradayVwapMode}
              intradayOverlaySymbols={intradayOverlaySymbols}
              intradayOverlayNames={intradayOverlayNames}
              onIntradayOverlaySymbolsChange={onIntradayOverlaySymbolsChange}
              intradayFlowDisabledReason={intradayData?.intraday_flow?.disabled_reason ?? null}
              intradayFlowNotice={intradayFlowNotice}
              onDismissIntradayFlowNotice={() => setIntradayFlowNotice(null)}
            />

            <div className="relative w-full" style={{ minHeight: effHeight }}>
              {isIntraday ? (
                intradayLoading ? (
                  <div
                    className="w-full flex items-center justify-center text-xs"
                    style={{ height: effHeight, color: pal.textMuted }}
                  >
                    正在加载 {intradayRangeKey === '1D' ? '分时' : `${intradayRangeKey} 连续分时`}数据…
                  </div>
                ) : intradayError ? (
                  <div
                    className="w-full flex items-center justify-center text-xs"
                    style={{ height: effHeight, color: pal.warning }}
                  >
                    {intradayError}
                  </div>
                ) : (
                  <ProIntradayCanvas
                    ref={intradayRef}
                    data={intradayData}
                    precision={precision}
                    isDark={isDark}
                    height={effHeight}
                    overlayMode={intradayOverlay}
                    vwapMode={intradayVwapMode}
                    subModes={intradaySubModes}
                    onAutoRemoveFlowSubMode={handleAutoRemoveFlowSubMode}
                  />
                )
              ) : adjustedBars.length === 0 ? (
                <div
                  className="w-full flex items-center justify-center text-xs"
                  style={{ height: effHeight, color: pal.textMuted }}
                >
                  暂无 K 线数据
                </div>
              ) : (
                <ProKlineCanvas
                  ref={klineRef}
                  bars={adjustedBars}
                  assetType={assetType}
                  precision={precision}
                  isDark={isDark}
                  height={effHeight}
                  mainOverlay={mainOverlay}
                  maPeriods={maPeriods}
                  subPanes={subPanes}
                  hollowUpCandles={hollowUpCandles}
                  logScale={logScale}
                  magnetCrosshair={magnetCrosshair}
                  showChipProfile={showChipProfile}
                  showMiniTooltip={showMiniTooltip}
                  activeTool={activeTool}
                  drawings={drawings}
                  overlays={overlays}
                  overlayToggles={overlayToggles}
                  macroOverlayLabel={macroOverlayLabel}
                  defaultVisibleBars={defaultVisibleBars ?? getDefaultVisibleBars(period)}
                  fitContentOnLoad={fitContentOnLoad}
                  onCreateDrawing={handleCreateDrawing}
                  onSelectEvent={(ev) => setSelectedEvent(ev)}
                  onRangeMeasureChange={setRangeMeasure}
                  onBarDoubleClick={
                    period === '1d' && onDrillIntraday
                      ? (bar) => {
                          const day = bar.time.slice(0, 10);
                          if (/^\d{4}-\d{2}-\d{2}$/.test(day)) {
                            onDrillIntraday(day);
                          }
                        }
                      : undefined
                  }
                />
              )}

              {/* Range Measure Card */}
              {rangeMeasure && !isIntraday && (
                <RangeMeasureCard
                  result={rangeMeasure}
                  precision={precision}
                  isDark={isDark}
                  onClose={() => {
                    setRangeMeasure(null);
                    setActiveTool('none');
                  }}
                />
              )}

              {/* Event Glassbox Detail Bubble */}
              {selectedEvent && !isIntraday && (
                <EventGlassboxPopover
                  event={selectedEvent}
                  isDark={isDark}
                  onClose={() => setSelectedEvent(null)}
                />
              )}
            </div>
          </div>
        );
      }}
    </ProChartFrame>
  );
}
