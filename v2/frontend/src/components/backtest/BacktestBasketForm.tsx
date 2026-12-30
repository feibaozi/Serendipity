import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bookmark,
  BookOpen,
  Cpu,
  Layers,
  Play,
  RefreshCw,
  Scale,
  X,
} from 'lucide-react';
import {
  createQuantUniverse,
  fetchHypothesisReview,
  fetchWorkspaceWatchlist,
  resolveBacktestBasket,
  type BacktestBenchmarkCoverage,
  type BacktestReadiness,
  type BacktestRebalanceFrequency,
  type BacktestRun,
  type BacktestWeightMode,
  type HypothesisReviewItem,
  type ResolveBasketResult,
} from '../../api/client';
import { ShimmerButton, toast } from '../ui';

const PURITY_TIER_BADGE: Record<string, { label: string; bg: string; color: string }> = {
  core: { label: '核心', bg: 'rgba(16, 185, 129, 0.16)', color: 'var(--up)' },
  partial: { label: '兼营', bg: 'rgba(245, 158, 11, 0.16)', color: 'var(--gold)' },
  concept: { label: '概念', bg: 'rgba(148, 163, 184, 0.16)', color: 'var(--fg-secondary)' },
};

export interface BacktestBasketFormProps {
  entryDate?: string;
  onEntryDateChange?: (value: string) => void;
  endDate: string;
  onEndDateChange: (value: string) => void;
  pricingMode: 'hfq' | 'raw';
  onPricingModeChange?: (value: 'hfq' | 'raw') => void;
  benchmarkCode: string;
  onBenchmarkCodeChange?: (value: string) => void;
  symbolsText: string;
  onSymbolsTextChange?: (value: string) => void;
  rebalanceFrequency: BacktestRebalanceFrequency;
  onRebalanceFrequencyChange?: (value: BacktestRebalanceFrequency) => void;
  weightMode: BacktestWeightMode;
  onWeightModeChange: (value: BacktestWeightMode) => void;
  customWeights: Record<string, number>;
  onCustomWeightsChange: (next: Record<string, number>) => void;
  onApplyScenarioPreset?: (preset: {
    symbols: string[];
    entryDate?: string;
    endDate?: string;
    weights?: Record<string, number> | null;
    weightMode?: BacktestWeightMode;
    stockNames?: Record<string, string>;
  }) => void;
  stockNamesMap?: Record<string, string>;
  costModel: 'zero' | 'simple_bps_v1';
  onCostModelChange: (value: 'zero' | 'simple_bps_v1') => void;
  buyCostBps: number;
  onBuyCostBpsChange: (value: number) => void;
  sellCostBps: number;
  onSellCostBpsChange: (value: number) => void;
  slippageBps: number;
  onSlippageBpsChange: (value: number) => void;
  executionConstraintModel: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
  onExecutionConstraintModelChange: (value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2') => void;
  readiness: BacktestReadiness | null;
  readinessLoading: boolean;
  onRefreshReadiness: () => void;
  benchmarkCoverage: BacktestBenchmarkCoverage | null;
  benchmarkCoverageLoading: boolean;
  benchmarkCoverageError: string | null;
  onRefreshBenchmarkCoverage: () => void;
  loading: boolean;
  error: string | null;
  run: BacktestRun | null;
  onRun: () => void;
  onResolvedContextChange?: (ctx: { domainId: string | null; minExposureWeight: number | null }) => void;
}

type ImportSourceTab = 'watchlist_group' | 'research_event' | 'domain_theme';

export function BacktestBasketForm({
  entryDate,
  onEntryDateChange,
  endDate,
  onEndDateChange,
  pricingMode,
  onPricingModeChange,
  benchmarkCode,
  onBenchmarkCodeChange,
  symbolsText,
  onSymbolsTextChange,
  rebalanceFrequency,
  onRebalanceFrequencyChange,
  weightMode,
  onWeightModeChange,
  customWeights,
  onCustomWeightsChange,
  onApplyScenarioPreset,
  stockNamesMap = {},
  costModel,
  onCostModelChange,
  buyCostBps,
  onBuyCostBpsChange,
  sellCostBps,
  onSellCostBpsChange,
  slippageBps,
  onSlippageBpsChange,
  executionConstraintModel,
  onExecutionConstraintModelChange,
  loading,
  error,
  run,
  onRun,
  onResolvedContextChange,
}: BacktestBasketFormProps) {
  const initialQuery = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const [importSource, setImportSource] = useState<ImportSourceTab>(() => {
    const src = initialQuery?.get('source_type');
    if (src === 'domain_theme' || initialQuery?.get('domain_id')) return 'domain_theme';
    return 'watchlist_group';
  });
  const [watchlistGroups, setWatchlistGroups] = useState<string[]>([]);
  const [selectedWatchlistGroup, setSelectedWatchlistGroup] = useState<string>('全部');
  const [hypotheses, setHypotheses] = useState<HypothesisReviewItem[]>([]);
  const [latestTradeDay, setLatestTradeDay] = useState<string>('');
  const [selectedEventId, setSelectedEventId] = useState<string>('');
  const [basketDomainId, setBasketDomainId] = useState(
    () => initialQuery?.get('domain_id')?.trim() || 'ai_server',
  );
  const [minExposureWeight, setMinExposureWeight] = useState<string>('0.5');
  const [basketMaxSymbols, setBasketMaxSymbols] = useState(15);
  const [basketResolving, setBasketResolving] = useState(false);
  const [basketResult, setBasketResult] = useState<ResolveBasketResult | null>(null);
  const [basketError, setBasketError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchWorkspaceWatchlist()
      .then((res) => {
        if (!active || !res.ok || !res.data) return;
        const groups = Array.from(
          new Set((res.data.items ?? []).map((it) => it.group_name).filter(Boolean)),
        );
        setWatchlistGroups(groups);
      })
      .catch(() => undefined);

    fetchHypothesisReview({ limit: 30 })
      .then((res) => {
        if (!active || !res.ok || !res.data) return;
        const items = res.data.items ?? [];
        setHypotheses(items);
        if (items.length > 0) {
          setSelectedEventId((prev) => prev || items[0].research_event_id);
        }
        const latestDay = res.data.latest_trade_day || '';
        if (latestDay) {
          setLatestTradeDay(latestDay);
          if (!initialQuery?.get('end_date') && endDate > latestDay) {
            onEndDateChange(latestDay);
          }
        }
      })
      .catch(() => undefined);

    return () => {
      active = false;
    };
  }, []);

  const parsedSymbols = useMemo(() => {
    const raw = (symbolsText || '')
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    return Array.from(new Set(raw));
  }, [symbolsText]);

  // Keep customWeights synchronized whenever user switches to custom mode or adds symbols
  useEffect(() => {
    if (weightMode !== 'custom' || parsedSymbols.length === 0) return;
    const missing = parsedSymbols.some((sym) => customWeights[sym] === undefined);
    const hasExtra = Object.keys(customWeights).some((k) => !parsedSymbols.includes(k));
    if (!missing && !hasExtra) return;
    const eqPct = Number((100 / parsedSymbols.length).toFixed(2));
    const next: Record<string, number> = {};
    parsedSymbols.forEach((sym) => {
      const existing = customWeights[sym];
      next[sym] = existing !== undefined && Number.isFinite(existing) ? existing : eqPct;
    });
    onCustomWeightsChange(next);
  }, [weightMode, parsedSymbols, customWeights, onCustomWeightsChange]);

  const customWeightSum = useMemo(
    () => parsedSymbols.reduce((acc, sym) => acc + (Number(customWeights[sym]) || 0), 0),
    [parsedSymbols, customWeights],
  );
  const weightSumValid = Math.abs(customWeightSum - 100) < 0.15;

  function handleNormalizeWeights() {
    if (!parsedSymbols.length) return;
    const total = parsedSymbols.reduce((acc, s) => acc + Math.max(0, Number(customWeights[s]) || 0), 0);
    const next: Record<string, number> = {};
    if (total <= 0) {
      const eq = Number((100 / parsedSymbols.length).toFixed(2));
      parsedSymbols.forEach((s, idx) => {
        next[s] = idx === parsedSymbols.length - 1
          ? Number((100 - eq * (parsedSymbols.length - 1)).toFixed(2))
          : eq;
      });
    } else {
      let running = 0;
      parsedSymbols.forEach((s, idx) => {
        if (idx === parsedSymbols.length - 1) {
          next[s] = Number(Math.max(0, 100 - running).toFixed(2));
        } else {
          const v = Number((((Math.max(0, Number(customWeights[s]) || 0)) / total) * 100).toFixed(2));
          next[s] = v;
          running += v;
        }
      });
    }
    onCustomWeightsChange(next);
  }

  function handleRemoveSymbol(target: string) {
    const nextList = parsedSymbols.filter((s) => s !== target);
    onSymbolsTextChange?.(nextList.join(','));
    if (weightMode === 'custom') {
      const nextW: Record<string, number> = {};
      nextList.forEach((s) => {
        if (customWeights[s] !== undefined) nextW[s] = customWeights[s];
      });
      onCustomWeightsChange(nextW);
    }
  }

  async function handleOneClickImport() {
    setBasketResolving(true);
    setBasketError(null);
    try {
      if (importSource === 'watchlist_group') {
        const resp = await resolveBacktestBasket({
          source_type: 'watchlist_group',
          watchlist_group: selectedWatchlistGroup === '全部' ? null : selectedWatchlistGroup,
          entry_date: latestTradeDay || undefined,
          max_symbols: basketMaxSymbols,
        });
        if (!resp.ok || !resp.data) throw new Error(resp.error || '导入自选池分组失败');
        setBasketResult(resp.data);
        if (!resp.data.symbols.length) {
          toast.info('当前自选池分组暂无可导入标的');
          return;
        }
        const names: Record<string, string> = {};
        (resp.data.selected_items ?? []).forEach((it) => {
          names[it.stock_code] = it.stock_name || it.name || it.stock_code;
        });
        if (onApplyScenarioPreset) {
          onApplyScenarioPreset({
            symbols: resp.data.symbols,
            entryDate: resp.data.suggested_entry_date || undefined,
            endDate: latestTradeDay || (resp.data.entry_date && resp.data.entry_date < endDate ? resp.data.entry_date : undefined),
            weightMode: 'equal',
            stockNames: names,
          });
        } else {
          onSymbolsTextChange?.(resp.data.symbols.join(','));
        }
        toast.success(`已导入自选池「${selectedWatchlistGroup}」共 ${resp.data.symbols.length} 只标的`);
      } else if (importSource === 'research_event') {
        if (!selectedEventId) {
          toast.info('暂无可导入的历史研究假设');
          return;
        }
        const resp = await resolveBacktestBasket({
          source_type: 'research_event',
          research_event_id: selectedEventId,
          max_symbols: basketMaxSymbols,
        });
        if (!resp.ok || !resp.data) throw new Error(resp.error || '导入假设账本失败');
        setBasketResult(resp.data);
        if (!resp.data.symbols.length) {
          toast.info('该历史假设暂无成分标的');
          return;
        }
        const names: Record<string, string> = {};
        (resp.data.selected_items ?? []).forEach((it) => {
          names[it.stock_code] = it.stock_name || it.name || it.stock_code;
        });
        const pctWeights: Record<string, number> = {};
        if (resp.data.weights) {
          Object.entries(resp.data.weights).forEach(([k, v]) => {
            pctWeights[k] = Number((Number(v) * 100).toFixed(2));
          });
        }
        if (onApplyScenarioPreset) {
          onApplyScenarioPreset({
            symbols: resp.data.symbols,
            entryDate: resp.data.entry_date || undefined,
            weights: Object.keys(pctWeights).length ? pctWeights : null,
            weightMode: Object.keys(pctWeights).length ? 'custom' : 'equal',
            stockNames: names,
          });
        } else {
          onSymbolsTextChange?.(resp.data.symbols.join(','));
        }
        toast.success(`已导入假设「${resp.data.title || selectedEventId}」（建仓日 ${resp.data.entry_date}）`);
      } else {
        const parsedMinWeight = minExposureWeight !== '' ? Number(minExposureWeight) : null;
        const resp = await resolveBacktestBasket({
          source_type: 'domain_theme',
          entry_date: entryDate || undefined,
          domain_id: basketDomainId.trim(),
          exclude_st: true,
          min_exposure_weight: parsedMinWeight,
          max_symbols: basketMaxSymbols,
        });
        if (!resp.ok || !resp.data) throw new Error(resp.error || '解析产业链主题龙头失败');
        setBasketResult(resp.data);
        onResolvedContextChange?.({
          domainId: basketDomainId.trim() || null,
          minExposureWeight: parsedMinWeight,
        });
        if (!resp.data.symbols.length) {
          toast.info('当前领域筛选条件下未命中标的，请放宽纯度门槛');
          return;
        }
        const names: Record<string, string> = {};
        (resp.data.selected_items ?? []).forEach((it) => {
          names[it.stock_code] = it.name || it.stock_code;
        });
        if (onApplyScenarioPreset) {
          onApplyScenarioPreset({
            symbols: resp.data.symbols,
            stockNames: names,
          });
        } else {
          onSymbolsTextChange?.(resp.data.symbols.join(','));
        }
        toast.success(`已导入产业链主题「${basketDomainId.trim()}」共 ${resp.data.symbols.length} 只标的`);
      }
    } catch (err) {
      setBasketError(err instanceof Error ? err.message : String(err));
    } finally {
      setBasketResolving(false);
    }
  }

  const weightModeOptions: Array<{ id: BacktestWeightMode; label: string; hint: string }> = [
    { id: 'equal', label: '等权', hint: '每只标的平均分配初始仓位' },
    { id: 'market_cap', label: '流通市值加权', hint: '按建仓日 QDC 流通市值自动加权' },
    { id: 'custom', label: '自定义权重', hint: '逐票手动设定仓位比例（%）' },
  ];

  return (
    <div className="space-y-3" data-panel="backtest-basket-form">
      {/* 1. One-Click 3-Source Import Bar */}
      <div
        className="surface-2-card rounded-xl p-3 space-y-2.5"
        data-panel="scenario-import-bar"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex flex-wrap items-center gap-1.5" role="group" aria-label="一键导入来源">
            <span className="text-xs font-bold mr-1" style={{ color: 'var(--fg-primary)' }}>
              一键导入标的
            </span>
            <button
              type="button"
              data-import-source="watchlist_group"
              onClick={() => setImportSource('watchlist_group')}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
              style={{
                background: importSource === 'watchlist_group' ? 'var(--accent-soft)' : 'var(--surface-1)',
                borderColor: importSource === 'watchlist_group' ? 'var(--accent)' : 'var(--border-subtle)',
                color: importSource === 'watchlist_group' ? 'var(--accent)' : 'var(--fg-secondary)',
              }}
            >
              <Bookmark size={12} />
              <span>自选池分组</span>
            </button>
            <button
              type="button"
              data-import-source="research_event"
              onClick={() => setImportSource('research_event')}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
              style={{
                background: importSource === 'research_event' ? 'var(--accent-soft)' : 'var(--surface-1)',
                borderColor: importSource === 'research_event' ? 'var(--accent)' : 'var(--border-subtle)',
                color: importSource === 'research_event' ? 'var(--accent)' : 'var(--fg-secondary)',
              }}
            >
              <BookOpen size={12} />
              <span>历史假设账本</span>
            </button>
            <button
              type="button"
              data-import-source="domain_theme"
              onClick={() => setImportSource('domain_theme')}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
              style={{
                background: importSource === 'domain_theme' ? 'var(--accent-soft)' : 'var(--surface-1)',
                borderColor: importSource === 'domain_theme' ? 'var(--accent)' : 'var(--border-subtle)',
                color: importSource === 'domain_theme' ? 'var(--accent)' : 'var(--fg-secondary)',
              }}
            >
              <Layers size={12} />
              <span>产业链主题龙头</span>
            </button>
          </div>
          <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
            纯本地只读 · 0 LLM · 0 外部抓取
          </span>
        </div>

        <div className="flex flex-wrap items-end gap-2.5 text-xs">
          {importSource === 'watchlist_group' && (
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>选择自选池分组</span>
              <select
                data-control="watchlist-group-select"
                value={selectedWatchlistGroup}
                onChange={(e) => setSelectedWatchlistGroup(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5 min-w-[160px]"
              >
                <option value="全部">全部自选股</option>
                {watchlistGroups.map((g) => (
                  <option key={g} value={g}>{g}</option>
                ))}
              </select>
            </label>
          )}

          {importSource === 'research_event' && (
            <label className="flex flex-col gap-1 flex-1 min-w-[240px]">
              <span style={{ color: 'var(--fg-muted)' }}>选择历史研究假设（自动带入原建仓日与权重）</span>
              <select
                data-control="research-event-select"
                value={selectedEventId}
                onChange={(e) => setSelectedEventId(e.target.value)}
                className="rounded-lg border px-2.5 py-1.5"
              >
                {hypotheses.length === 0 ? (
                  <option value="">暂无已保存的研究假设</option>
                ) : (
                  hypotheses.map((ev) => (
                    <option key={ev.research_event_id} value={ev.research_event_id}>
                      {ev.entry_date} · {ev.title}（{ev.symbols.length} 只）
                    </option>
                  ))
                )}
              </select>
            </label>
          )}

          {importSource === 'domain_theme' && (
            <>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>产业链领域 ID</span>
                <input
                  type="text"
                  data-control="basket-domain-id"
                  value={basketDomainId}
                  onChange={(e) => setBasketDomainId(e.target.value)}
                  placeholder="如 ai_server"
                  className="rounded-lg border px-2.5 py-1.5 w-36"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>纯度门槛</span>
                <select
                  data-control="min-exposure-weight"
                  value={minExposureWeight}
                  onChange={(e) => setMinExposureWeight(e.target.value)}
                  className="rounded-lg border px-2.5 py-1.5"
                >
                  <option value="">全部成分</option>
                  <option value="0.5">兼营及以上 (≥0.50)</option>
                  <option value="0.8">仅核心龙头 (≥0.80)</option>
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>上限只数</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={basketMaxSymbols}
                  onChange={(e) => setBasketMaxSymbols(Number(e.target.value) || 15)}
                  className="rounded-lg border px-2 py-1.5 w-20"
                />
              </label>
            </>
          )}

          <button
            type="button"
            className="quiet-button"
            data-action="resolve-basket"
            disabled={basketResolving}
            onClick={() => void handleOneClickImport()}
            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
          >
            <RefreshCw size={13} className={basketResolving ? 'animate-spin' : ''} />
            <span>{basketResolving ? '导入中…' : '一键填入组合'}</span>
          </button>
        </div>

        {basketError && <p className="quality-error m-0 text-xs">{basketError}</p>}
        {basketResult && basketResult.selected_items.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1" data-panel="basket-resolved-badges">
            {basketResult.selected_items.slice(0, 20).map((item) => {
              const tierMeta = item.exposure_tier ? PURITY_TIER_BADGE[item.exposure_tier] : null;
              return (
                <span
                  key={item.stock_code}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] tabular"
                  style={{
                    background: 'var(--surface-1)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  <span>{item.stock_code} {item.stock_name || item.name}</span>
                  {tierMeta && item.exposure_weight != null && (
                    <span
                      className="px-1.5 rounded-full text-[10px] font-semibold"
                      style={{ background: tierMeta.bg, color: tierMeta.color }}
                    >
                      {tierMeta.label} {(item.exposure_weight * 100).toFixed(0)}%
                    </span>
                  )}
                </span>
              );
            })}
          </div>
        )}
      </div>

      {/* 2. Core Scenario Controls */}
      <div className="backtest-controls">
        {onEntryDateChange && (
          <label>
            <span>建仓日期</span>
            <input
              type="date"
              aria-label="回测开始日"
              value={entryDate || ''}
              onChange={(event) => onEntryDateChange(event.target.value)}
            />
          </label>
        )}
        <label>
          <span>截止日期</span>
          <input
            type="date"
            aria-label="回测结束日"
            min={entryDate || undefined}
            value={endDate}
            onChange={(event) => onEndDateChange(event.target.value)}
          />
        </label>
        {onBenchmarkCodeChange && (
          <label>
            <span>对比基准</span>
            <select
              aria-label="基准指数"
              value={benchmarkCode}
              onChange={(event) => onBenchmarkCodeChange(event.target.value)}
            >
              <option value="000300.XSHG">沪深300 (000300)</option>
              <option value="000001.XSHG">上证指数 (000001)</option>
              <option value="399006.XSHE">创业板指 (399006)</option>
            </select>
          </label>
        )}
        {onPricingModeChange && (
          <label>
            <span>复权方式</span>
            <select
              aria-label="复权口径"
              value={pricingMode}
              onChange={(event) => onPricingModeChange(event.target.value as 'hfq' | 'raw')}
            >
              <option value="hfq">后复权（推荐）</option>
              <option value="raw">原始收盘价</option>
            </select>
          </label>
        )}
        {onRebalanceFrequencyChange && (
          <label>
            <span>持仓方式</span>
            <select
              aria-label="调仓频率"
              value={rebalanceFrequency}
              onChange={(event) => onRebalanceFrequencyChange(event.target.value as BacktestRebalanceFrequency)}
            >
              <option value="buy_and_hold">买入持有（默认）</option>
              <option value="weekly">每周再平衡</option>
              <option value="monthly">每月再平衡</option>
            </select>
          </label>
        )}
        <label>
          <span>交易成本</span>
          <select
            value={costModel}
            onChange={(event) => onCostModelChange(event.target.value as 'zero' | 'simple_bps_v1')}
          >
            <option value="zero">零费用（纯净检验）</option>
            <option value="simple_bps_v1">自定义费率 / 滑点</option>
          </select>
        </label>
        <label>
          <span>A 股撮合约束</span>
          <select
            aria-label="执行约束"
            value={executionConstraintModel === 'a_share_fact_check_v1' ? 'a_share_fact_check_v2' : executionConstraintModel}
            onChange={(event) =>
              onExecutionConstraintModelChange(event.target.value as 'valuation_only' | 'a_share_fact_check_v2')
            }
          >
            <option value="a_share_fact_check_v2">真实涨跌停与停牌核查</option>
            <option value="valuation_only">仅净值估值</option>
          </select>
        </label>
        {onSymbolsTextChange && (
          <label className="min-w-[220px] flex-1">
            <span>组合标的（逗号分隔 6 位代码）</span>
            <input
              type="text"
              aria-label="组合标的"
              placeholder="如 600519,300308,000001"
              value={symbolsText}
              onChange={(event) => onSymbolsTextChange(event.target.value)}
            />
          </label>
        )}
        <ShimmerButton
          type="button"
          data-action="execute-static-backtest"
          disabled={!entryDate || parsedSymbols.length === 0 || loading}
          onClick={onRun}
        >
          <Play size={14} />
          {loading ? '验算中…' : '运行情景验算'}
        </ShimmerButton>
        <button
          type="button"
          className="quiet-button"
          data-action="import-basket-to-quant"
          onClick={async () => {
            const fallbackSymbols = (run?.positions ?? [])
              .map((p) => String(p.stock_code || '').trim())
              .filter(Boolean);
            const targetSymbols = parsedSymbols.length ? parsedSymbols : fallbackSymbols;
            if (!targetSymbols.length) {
              toast.info('请先填写或导入组合标的');
              return;
            }
            try {
              const created = await createQuantUniverse({
                name: `投资检验导入池 (${entryDate || '最新'})`,
                source_type: 'custom_list',
                symbols: targetSymbols,
                source_ref: { from: 'investment_validation', entry_date: entryDate || null },
              });
              toast.success(`已导入量化工作坊股票池「${created.name}」（${created.symbol_count ?? targetSymbols.length} 只 A 股）`);
            } catch (err) {
              toast.error(err instanceof Error ? err.message : '导入量化股票池失败');
            }
          }}
          title="将当前标的池一键导入 05 量化工作坊自定义股票池（0 LLM）"
        >
          <Cpu size={14} />
          <span>送入量化股票池</span>
        </button>
      </div>

      {/* 3. Position Weight Mode & Custom Weight Editor */}
      <div
        className="surface-2-card rounded-xl p-3 space-y-2.5"
        data-panel="scenario-weight-editor"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex flex-wrap items-center gap-1.5" role="group" aria-label="仓位权重模式">
            <Scale size={14} style={{ color: 'var(--accent)' }} />
            <span className="text-xs font-bold mr-1" style={{ color: 'var(--fg-primary)' }}>
              仓位权重
            </span>
            {weightModeOptions.map((opt) => {
              const active = weightMode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  data-weight-mode={opt.id}
                  title={opt.hint}
                  onClick={() => onWeightModeChange(opt.id)}
                  className="px-2.5 py-1 rounded-full text-xs font-semibold border cursor-pointer transition-colors"
                  style={{
                    background: active ? 'var(--accent)' : 'var(--surface-1)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                    color: active ? '#ffffff' : 'var(--fg-secondary)',
                  }}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          {weightMode === 'custom' && parsedSymbols.length > 0 && (
            <div className="flex items-center gap-2 text-xs tabular">
              <span
                data-testid="custom-weight-sum-badge"
                className="font-semibold"
                style={{ color: weightSumValid ? 'var(--up)' : 'var(--gold)' }}
              >
                合计 {customWeightSum.toFixed(1)}%
                {weightSumValid ? '（已对齐 100%）' : '（提交时将自动归一化或点右侧一键对齐）'}
              </span>
              <button
                type="button"
                className="quiet-button compact"
                data-action="normalize-custom-weights"
                onClick={handleNormalizeWeights}
              >
                一键归一化 100%
              </button>
            </div>
          )}
        </div>

        {weightMode === 'custom' && parsedSymbols.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2" data-panel="custom-weight-inputs">
            {parsedSymbols.map((sym) => {
              const code6 = sym.split('.')[0];
              const displayName = stockNamesMap[code6] || stockNamesMap[sym] || '';
              return (
                <div
                  key={sym}
                  className="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                  style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
                >
                  <div className="min-w-0 truncate">
                    <strong className="font-mono">{code6}</strong>
                    {displayName && displayName !== code6 && (
                      <span className="ml-1.5" style={{ color: 'var(--fg-secondary)' }}>{displayName}</span>
                    )}
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={1}
                      aria-label={`${code6} 权重百分比`}
                      data-weight-input={code6}
                      value={customWeights[sym] ?? 0}
                      onChange={(e) => {
                        const val = Number(e.target.value);
                        onCustomWeightsChange({
                          ...customWeights,
                          [sym]: Number.isFinite(val) && val >= 0 ? val : 0,
                        });
                      }}
                      className="w-16 rounded border px-1.5 py-0.5 text-right font-mono tabular"
                    />
                    <span style={{ color: 'var(--fg-muted)' }}>%</span>
                    <button
                      type="button"
                      className="p-0.5 rounded hover:opacity-80 cursor-pointer"
                      style={{ color: 'var(--fg-muted)' }}
                      title={`移除 ${code6}`}
                      onClick={() => handleRemoveSymbol(sym)}
                    >
                      <X size={12} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {costModel === 'simple_bps_v1' && (
        <div className="backtest-cost-controls">
          <label>
            <span>买入费率（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={buyCostBps} onChange={(event) => onBuyCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>卖出费率（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={sellCostBps} onChange={(event) => onSellCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>滑点假设（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={slippageBps} onChange={(event) => onSlippageBpsChange(Number(event.target.value))} />
          </label>
          <small>1 BPS = 0.01%；仅作假设成本敏感性检验。</small>
        </div>
      )}

      {error && (
        <div className="error-banner">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
}
