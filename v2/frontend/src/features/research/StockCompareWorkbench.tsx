import { useCallback, useEffect, useMemo, useState } from 'react';
import { Columns3, RefreshCw } from 'lucide-react';
import {
  createComparePreset,
  deleteComparePreset,
  fetchCompareCatalog,
  listComparePresets,
  updateComparePreset,
} from '../../api/compare';
import {
  fetchStockCompare,
  type CompareAdjust,
  type CompareBuiltinPreset,
  type CompareCatalogData,
  type CompareFreq,
  type ComparePresetItem,
  type ComparePresetWindow,
  type StockCompareData,
} from '../../api/stocks';
import { useTheme } from '../theme/ThemeProvider';
import { MagicCard, toast } from '../../components/ui';
import {
  DEFAULT_CLEAN_METRICS,
  normalizeCompareSymbol,
  type CompareInitialState,
  type CompareMainMode,
} from './compare/compareUtils';
import { CompareSymbolBar } from './compare/CompareSymbolBar';
import { CompareControlStrip } from './compare/CompareControlStrip';
import { CompareMainChart } from './compare/CompareMainChart';
import { CompareMetricPicker } from './compare/CompareMetricPicker';
import { CompareSubChartStack } from './compare/CompareSubChartStack';
import { CompareMatrixTable } from './compare/CompareMatrixTable';
import { ComparePresetBar } from './compare/ComparePresetBar';

export interface StockCompareWorkbenchProps {
  initialSymbols?: string[];
  initialCompareState?: CompareInitialState;
  onPickStock?: (code6: string) => void;
}

const DEFAULT_COMPARE_SYMBOLS = ['600519.XSHG', '000858.XSHE', '002304.XSHE'];

function readInitialFromUrl(): {
  symbols: string[];
  freq?: CompareFreq;
  startDate?: string;
  endDate?: string;
  intradayDate?: string;
  benchmark?: string;
} {
  if (typeof window === 'undefined') return { symbols: [] };
  const sp = new URLSearchParams(window.location.search);
  const raw = sp.get('compare') || '';
  const syms = raw
    .split(',')
    .map((s) => normalizeCompareSymbol(s))
    .filter((s) => /\d{6}/.test(s));
  const freqRaw = sp.get('freq');
  const freq =
    freqRaw && ['1d', '1w', '1M', '1m', '5m', '15m', '30m', '60m'].includes(freqRaw)
      ? (freqRaw as CompareFreq)
      : undefined;
  return {
    symbols: Array.from(new Set(syms)),
    freq,
    startDate: sp.get('start') || undefined,
    endDate: sp.get('end') || undefined,
    intradayDate: sp.get('intraday') || undefined,
    benchmark: sp.get('bench') || undefined,
  };
}

export default function StockCompareWorkbench({
  initialSymbols,
  initialCompareState,
  onPickStock,
}: StockCompareWorkbenchProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const urlInit = useMemo(() => readInitialFromUrl(), []);

  const [symbols, setSymbols] = useState<string[]>(() => {
    if (initialCompareState?.symbols && initialCompareState.symbols.length > 0) {
      return Array.from(new Set(initialCompareState.symbols.map(normalizeCompareSymbol).filter(Boolean)));
    }
    if (urlInit.symbols.length > 0) return urlInit.symbols;
    if (initialSymbols && initialSymbols.length > 0) {
      return Array.from(new Set(initialSymbols.map(normalizeCompareSymbol).filter(Boolean)));
    }
    return DEFAULT_COMPARE_SYMBOLS;
  });

  const [windowDays, setWindowDays] = useState<number>(initialCompareState?.windowDays ?? 120);
  const [presetWindow, setPresetWindow] = useState<ComparePresetWindow | null>(
    initialCompareState?.presetWindow !== undefined ? initialCompareState.presetWindow : '6m',
  );
  const [startDate, setStartDate] = useState<string>(
    initialCompareState?.startDate ?? urlInit.startDate ?? '',
  );
  const [endDate, setEndDate] = useState<string>(
    initialCompareState?.endDate ?? urlInit.endDate ?? '',
  );
  const [freq, setFreq] = useState<CompareFreq>(
    initialCompareState?.freq ?? urlInit.freq ?? '1d',
  );
  const [intradayDate, setIntradayDate] = useState<string>(
    initialCompareState?.intradayDate ?? urlInit.intradayDate ?? '',
  );
  const [intradayDays, setIntradayDays] = useState<number>(
    initialCompareState?.intradayDays ?? 1,
  );
  const [mainMode, setMainMode] = useState<CompareMainMode>(
    initialCompareState?.mainMode ?? 'pct_return',
  );
  const [logScale, setLogScale] = useState<boolean>(false);
  const [benchmark, setBenchmark] = useState<string>(
    initialCompareState?.benchmark ?? urlInit.benchmark ?? '000300.XSHG',
  );
  const [adjust, setAdjust] = useState<CompareAdjust>('qfq');
  const [selectedMetrics, setSelectedMetrics] = useState<string[]>(() =>
    initialCompareState?.metrics ? [...initialCompareState.metrics] : [...DEFAULT_CLEAN_METRICS],
  );
  const [pinnedOverlayKey, setPinnedOverlayKey] = useState<string | null>(null);
  const [hoveredSymbol, setHoveredSymbol] = useState<string | null>(null);
  const [visibleSymbols, setVisibleSymbols] = useState<string[] | null>(null);

  const [catalog, setCatalog] = useState<CompareCatalogData | null>(null);
  const [savedPresets, setSavedPresets] = useState<ComparePresetItem[]>([]);
  const [presetsTableReady, setPresetsTableReady] = useState<boolean>(true);
  const [activePresetId, setActivePresetId] = useState<string | number | null>('default_clean');

  const [data, setData] = useState<StockCompareData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Sync external initialCompareState when carried over from MarketTerminalView
  useEffect(() => {
    if (!initialCompareState) return;
    if (initialCompareState.symbols && initialCompareState.symbols.length > 0) {
      setSymbols(Array.from(new Set(initialCompareState.symbols.map(normalizeCompareSymbol).filter(Boolean))));
      setVisibleSymbols(null);
    }
    if (initialCompareState.freq) setFreq(initialCompareState.freq);
    if (initialCompareState.startDate !== undefined) setStartDate(initialCompareState.startDate || '');
    if (initialCompareState.endDate !== undefined) setEndDate(initialCompareState.endDate || '');
    if (initialCompareState.intradayDate !== undefined) setIntradayDate(initialCompareState.intradayDate || '');
    if (initialCompareState.intradayDays !== undefined) setIntradayDays(initialCompareState.intradayDays);
    if (initialCompareState.benchmark) setBenchmark(initialCompareState.benchmark);
    if (initialCompareState.mainMode) setMainMode(initialCompareState.mainMode);
  }, [initialCompareState]);

  // Load metric catalog & saved user presets on mount
  const reloadPresets = useCallback(async () => {
    try {
      const res = await listComparePresets();
      if (res.ok && res.data) {
        setSavedPresets(res.data.items || []);
        setPresetsTableReady(res.data.table_ready);
      }
    } catch {
      // Keep UI functional even if presets table not yet migrated
    }
  }, []);

  useEffect(() => {
    fetchCompareCatalog()
      .then((res) => {
        if (res.ok && res.data) setCatalog(res.data);
      })
      .catch(() => undefined);
    void reloadPresets();
  }, [reloadPresets]);

  // Sync key state into URL search params (non-destructive)
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const url = new URL(window.location.href);
    url.searchParams.set('compare', symbols.join(','));
    if (freq !== '1d') url.searchParams.set('freq', freq);
    else url.searchParams.delete('freq');
    if (startDate) url.searchParams.set('start', startDate);
    else url.searchParams.delete('start');
    if (endDate) url.searchParams.set('end', endDate);
    else url.searchParams.delete('end');
    if (intradayDate && (freq === '1m' || freq === '5m')) url.searchParams.set('intraday', intradayDate);
    else url.searchParams.delete('intraday');
    window.history.replaceState({}, '', url.toString());
  }, [symbols, freq, startDate, endDate, intradayDate]);

  const symbolsKey = symbols.join(',');
  const metricsKey = selectedMetrics.join(',');

  // Fetch comparison data from universal engine
  useEffect(() => {
    if (symbols.length === 0) return undefined;
    let active = true;
    setLoading(true);
    setError(null);
    fetchStockCompare({
      symbols,
      window_days: windowDays,
      preset_window: !startDate && !endDate ? presetWindow : null,
      start_date: startDate || null,
      end_date: endDate || null,
      freq,
      intraday_date: freq === '1m' && intradayDate ? intradayDate : null,
      intraday_days: freq === '1m' ? intradayDays : 1,
      benchmark,
      adjust,
      metrics: selectedMetrics,
      include_radar: symbols.length <= 8,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setError(res.error || '加载多标的对比数据失败');
          setData(null);
          return;
        }
        setData(res.data);
        if (freq === '1m' && !intradayDate && res.data.intraday_date) {
          setIntradayDate(res.data.intraday_date);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载多标的对比失败');
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [symbolsKey, windowDays, presetWindow, startDate, endDate, freq, intradayDate, intradayDays, benchmark, adjust, metricsKey]);

  const assets = data?.assets ?? data?.stocks ?? [];

  // Smart Top-8 default visibility when > 8 assets and user hasn't explicitly toggled
  const visibleSet = useMemo(() => {
    if (visibleSymbols !== null) {
      return new Set(visibleSymbols.filter((s) => symbols.includes(s)));
    }
    if (symbols.length <= 8) return new Set(symbols);
    if (assets.length > 0) {
      const top8 = [...assets]
        .sort((a, b) => (b.risk.period_return_pct ?? -9999) - (a.risk.period_return_pct ?? -9999))
        .slice(0, 8)
        .map((a) => a.symbol);
      return new Set(top8);
    }
    return new Set(symbols.slice(0, 8));
  }, [visibleSymbols, symbols, assets]);

  // Metric metadata routing by `kind`
  const catalogMetrics = catalog?.metrics ?? [];
  const metricByKey = useMemo(() => new Map(catalogMetrics.map((m) => [m.key, m])), [catalogMetrics]);

  // In default_clean mode, hide empty stock-only main_net_cum for pure index/ETF sets
  const hasAnyStock = useMemo(() => assets.some((a) => a.asset_type === 'stock'), [assets]);

  const activeTimeseriesMetrics = useMemo(() => {
    const out = selectedMetrics
      .map((k) => metricByKey.get(k))
      .filter((m): m is NonNullable<typeof m> => Boolean(m && m.kind === 'timeseries'));
    if (activePresetId === 'default_clean') {
      return out.filter((m) => (hasAnyStock ? m.key === 'main_net_cum' : m.key === 'amount_yuan'));
    }
    return out;
  }, [selectedMetrics, metricByKey, activePresetId, hasAnyStock]);

  const activeMacroAnchors = useMemo(
    () =>
      selectedMetrics
        .map((k) => metricByKey.get(k))
        .filter((m): m is NonNullable<typeof m> => Boolean(m && m.kind === 'macro_anchor')),
    [selectedMetrics, metricByKey],
  );

  const pinnedOverlayMetric = pinnedOverlayKey ? metricByKey.get(pinnedOverlayKey) ?? null : null;
  const showCorrMatrix = selectedMetrics.includes('return_corr_matrix');

  // Handlers
  function handleAddSymbols(newSyms: string[], replace = false) {
    const normalized = newSyms.map(normalizeCompareSymbol).filter(Boolean);
    if (normalized.length === 0) return;
    setSymbols((prev) => {
      const next = replace ? Array.from(new Set(normalized)) : Array.from(new Set([...prev, ...normalized]));
      return next;
    });
    setVisibleSymbols(null);
  }

  function handleRemoveSymbol(sym: string) {
    if (symbols.length <= 1) {
      toast.info('至少保留 1 只对比标的');
      return;
    }
    setSymbols((prev) => prev.filter((s) => s !== sym));
    if (benchmark === sym) setBenchmark('000300.XSHG');
  }

  function handleToggleVisible(sym: string) {
    const current = new Set(visibleSet);
    if (current.has(sym)) {
      current.delete(sym);
    } else {
      current.add(sym);
    }
    setVisibleSymbols(Array.from(current));
  }

  function handleSelectTop8() {
    const top8 = [...assets]
      .sort((a, b) => (b.risk.period_return_pct ?? -9999) - (a.risk.period_return_pct ?? -9999))
      .slice(0, 8)
      .map((a) => a.symbol);
    setVisibleSymbols(top8);
  }

  function handleShowAll() {
    setVisibleSymbols([...symbols]);
  }

  function handleApplyBuiltin(preset: CompareBuiltinPreset) {
    setActivePresetId(preset.id);
    setMainMode(preset.main_mode);
    setBenchmark(preset.benchmark);
    setSelectedMetrics([...preset.metrics]);
    setPinnedOverlayKey(null);
    toast.success(`已切换场景预设：${preset.name}`);
  }

  function handleApplySaved(preset: ComparePresetItem) {
    setActivePresetId(preset.preset_id);
    const syms = preset.symbols
      .map((s) => (typeof s === 'string' ? normalizeCompareSymbol(s) : normalizeCompareSymbol(s.symbol)))
      .filter(Boolean);
    if (syms.length > 0) {
      setSymbols(Array.from(new Set(syms)));
      setVisibleSymbols(null);
    }
    if (preset.metrics.length > 0) setSelectedMetrics([...preset.metrics]);
    const cfg = preset.config || {};
    if (typeof cfg.main_mode === 'string') setMainMode(cfg.main_mode as CompareMainMode);
    if (typeof cfg.benchmark === 'string') setBenchmark(cfg.benchmark);
    if (typeof cfg.freq === 'string') setFreq(cfg.freq as CompareFreq);
    if (typeof cfg.window_days === 'number') setWindowDays(cfg.window_days);
    if (typeof cfg.adjust === 'string' && (cfg.adjust === 'qfq' || cfg.adjust === 'hfq' || cfg.adjust === 'raw')) {
      setAdjust(cfg.adjust);
    }
    setPinnedOverlayKey(null);
    toast.success(`已加载个人方案：${preset.name}`);
  }

  async function handleSaveNewPreset(name: string, description: string) {
    const res = await createComparePreset({
      name,
      description,
      symbols,
      metrics: selectedMetrics,
      config: {
        main_mode: mainMode,
        benchmark,
        freq,
        window_days: windowDays,
        preset_window: presetWindow,
        start_date: startDate || null,
        end_date: endDate || null,
        adjust,
      },
    });
    if (!res.ok || !res.data) {
      toast.error(res.error || '保存方案失败');
      return;
    }
    toast.success(`已保存方案：${res.data.name}`);
    setActivePresetId(res.data.preset_id);
    await reloadPresets();
  }

  async function handleUpdateSavedPreset(presetId: number) {
    const res = await updateComparePreset(presetId, {
      symbols,
      metrics: selectedMetrics,
      config: {
        main_mode: mainMode,
        benchmark,
        freq,
        window_days: windowDays,
        preset_window: presetWindow,
        start_date: startDate || null,
        end_date: endDate || null,
        adjust,
      },
    });
    if (!res.ok || !res.data) {
      toast.error(res.error || '更新方案失败');
      return;
    }
    toast.success(`已更新方案：${res.data.name}`);
    await reloadPresets();
  }

  async function handleDeleteSavedPreset(presetId: number) {
    const res = await deleteComparePreset(presetId);
    if (!res.ok) {
      toast.error(res.error || '删除方案失败');
      return;
    }
    if (activePresetId === presetId) setActivePresetId(null);
    toast.success('已删除个人方案');
    await reloadPresets();
  }

  return (
    <section className="space-y-4" data-testid="stock-compare-workbench">
      {/* Top Unified Control & Symbol Pool Card */}
      <MagicCard className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Columns3 size={17} style={{ color: 'var(--accent)' }} />
            <h2 className="text-base font-extrabold m-0" style={{ color: 'var(--fg-primary)' }}>
              通用多标的自由对比工作台
            </h2>
            <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
              A股 / 指数 / ETF 无上限混排 · 7大指标池 · 0 LLM
            </span>
            {loading && <RefreshCw size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />}
          </div>
        </div>

        {/* Builtin & Saved Presets Bar */}
        <ComparePresetBar
          builtinPresets={catalog?.builtin_presets ?? []}
          savedPresets={savedPresets}
          activePresetId={activePresetId}
          tableReady={presetsTableReady}
          onApplyBuiltin={handleApplyBuiltin}
          onApplySaved={handleApplySaved}
          onSaveNew={handleSaveNewPreset}
          onUpdateSaved={handleUpdateSavedPreset}
          onDeleteSaved={handleDeleteSavedPreset}
        />

        {/* Unlimited Mixed Symbol Pool + 4-Tab Batch Import */}
        <CompareSymbolBar
          symbols={symbols}
          assets={assets}
          visibleSet={visibleSet}
          benchmark={benchmark}
          hoveredSymbol={hoveredSymbol}
          indexPacks={catalog?.index_packs ?? []}
          onAddSymbols={handleAddSymbols}
          onRemoveSymbol={handleRemoveSymbol}
          onToggleVisible={handleToggleVisible}
          onSetBenchmark={setBenchmark}
          onHoverSymbol={setHoveredSymbol}
        />

        {/* Full-Timeframe, Custom Date Range, Adjust & Benchmark Strip */}
        <CompareControlStrip
          windowDays={windowDays}
          presetWindow={presetWindow}
          startDate={startDate}
          endDate={endDate}
          freq={freq}
          intradayDate={intradayDate}
          intradayDays={intradayDays}
          mainMode={mainMode}
          logScale={logScale}
          benchmark={benchmark}
          adjust={adjust}
          assets={assets}
          onSelectWindow={(w) => {
            setStartDate('');
            setEndDate('');
            setPresetWindow(null);
            setWindowDays(w);
          }}
          onSelectPresetWindow={(pw) => {
            setStartDate('');
            setEndDate('');
            setPresetWindow(pw);
          }}
          onChangeDateRange={(s, e) => {
            setPresetWindow(null);
            setStartDate(s);
            setEndDate(e);
          }}
          onChangeFreq={(nextFreq) => {
            setFreq(nextFreq);
            if (nextFreq !== '1m') setIntradayDays(1);
          }}
          onSelectIntradayQuick={(days) => {
            setFreq('1m');
            setIntradayDays(days);
          }}
          onChangeIntradayDate={setIntradayDate}
          onChangeMainMode={setMainMode}
          onToggleLogScale={() => setLogScale((v) => !v)}
          onChangeBenchmark={setBenchmark}
          onChangeAdjust={setAdjust}
        />

        {/* 7-Module On-Demand Metric Picker */}
        <CompareMetricPicker
          groups={catalog?.groups ?? []}
          catalogMetrics={catalogMetrics}
          selectedMetrics={selectedMetrics}
          onChangeMetrics={(next) => {
            setActivePresetId(null);
            setSelectedMetrics(next);
            if (pinnedOverlayKey && !next.includes(pinnedOverlayKey)) {
              setPinnedOverlayKey(null);
            }
          }}
          onResetDefault={() => {
            setActivePresetId('default_clean');
            setSelectedMetrics([...DEFAULT_CLEAN_METRICS]);
            setPinnedOverlayKey(null);
          }}
        />
      </MagicCard>

      {error && (
        <div
          className="p-3 rounded-xl border text-xs"
          style={{
            borderColor: 'rgba(239,68,68,0.35)',
            background: 'rgba(239,68,68,0.08)',
            color: 'var(--up)',
          }}
        >
          {error}
        </div>
      )}

      {/* Main Synced K-Line / Grid / Classic Chart */}
      <CompareMainChart
        data={data}
        symbols={symbols}
        visibleSet={visibleSet}
        mainMode={mainMode}
        onChangeMainMode={setMainMode}
        logScale={logScale}
        isDark={isDark}
        loading={loading}
        hoveredSymbol={hoveredSymbol}
        pinnedOverlayMetric={pinnedOverlayMetric}
        activeMacroAnchors={activeMacroAnchors}
        onUnpinOverlay={() => setPinnedOverlayKey(null)}
        onSelectTop8={handleSelectTop8}
        onShowAll={handleShowAll}
      />

      {/* Synced Sub-Chart Stack + Correlation Heatmap + Optional 6D Radar */}
      <CompareSubChartStack
        data={data}
        symbols={symbols}
        visibleSet={visibleSet}
        activeTimeseriesMetrics={activeTimeseriesMetrics}
        pinnedOverlayKey={pinnedOverlayKey}
        showCorrMatrix={showCorrMatrix}
        isDark={isDark}
        onPinToMain={setPinnedOverlayKey}
        onRemoveMetric={(key) => {
          setActivePresetId(null);
          setSelectedMetrics((prev) => prev.filter((k) => k !== key));
        }}
      />

      {/* Full-Pool Smart-Transposing Sortable Matrix Table */}
      <CompareMatrixTable
        data={data}
        symbols={symbols}
        visibleSet={visibleSet}
        groups={catalog?.groups ?? []}
        selectedMetrics={selectedMetrics}
        catalogMetrics={catalogMetrics}
        onToggleVisible={handleToggleVisible}
        onPickStock={onPickStock}
      />
    </section>
  );
}
