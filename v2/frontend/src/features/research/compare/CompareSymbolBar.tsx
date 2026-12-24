import { useEffect, useMemo, useRef, useState } from 'react';
import { Anchor, Eye, EyeOff, FolderPlus, Plus, Search, X } from 'lucide-react';
import { resolveCompareGroup } from '../../../api/compare';
import {
  searchStockBasic,
  type CompareIndexPack,
  type StockCompareItem,
  type StockSearchItem,
} from '../../../api/stocks';
import { fetchDomainChainHeatmap, fetchDomains, type DomainListItem } from '../../../api/domains';
import { fetchWorkspaceWatchlist } from '../../../api/workspace';
import { toast } from '../../../components/ui';
import {
  assetTypeBadgeColor,
  assetTypeLabel,
  COMPARE_COLORS,
  LOCAL_CORE_INDICES,
  LOCAL_FEATURED_ETFS,
  normalizeCompareSymbol,
  type LocalAssetOption,
} from './compareUtils';

export interface CompareSymbolBarProps {
  symbols: string[];
  assets: StockCompareItem[];
  visibleSet: Set<string>;
  benchmark: string;
  hoveredSymbol: string | null;
  indexPacks: CompareIndexPack[];
  onAddSymbols: (newSyms: string[], replace?: boolean) => void;
  onRemoveSymbol: (sym: string) => void;
  onToggleVisible: (sym: string) => void;
  onSetBenchmark: (sym: string) => void;
  onHoverSymbol: (sym: string | null) => void;
}

type ImportTab = 'index_pack' | 'watchlist' | 'domain_node' | 'eastmoney_board';

const QUICK_BOARDS: readonly { code: string; label: string }[] = [
  { code: 'BK1036', label: '半导体' },
  { code: 'BK0896', label: '白酒' },
  { code: 'BK0473', label: '证券' },
  { code: 'BK1033', label: '电池' },
  { code: 'BK0481', label: '汽车整车' },
  { code: 'BK0428', label: '电力行业' },
];

export function CompareSymbolBar({
  symbols,
  assets,
  visibleSet,
  benchmark,
  hoveredSymbol,
  indexPacks,
  onAddSymbols,
  onRemoveSymbol,
  onToggleVisible,
  onSetBenchmark,
  onHoverSymbol,
}: CompareSymbolBarProps) {
  const [query, setQuery] = useState('');
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [remoteHits, setRemoteHits] = useState<StockSearchItem[]>([]);
  const [searching, setSearching] = useState(false);

  // Batch Import Popover state
  const [importOpen, setImportOpen] = useState(false);
  const [importTab, setImportTab] = useState<ImportTab>('index_pack');
  const [replaceMode, setReplaceMode] = useState(false);
  const [importing, setImporting] = useState(false);

  // Lazy-loaded options for batch import tabs
  const [watchlistGroups, setWatchlistGroups] = useState<string[]>([]);
  const [domains, setDomains] = useState<DomainListItem[]>([]);
  const [selectedDomain, setSelectedDomain] = useState('');
  const [domainNodes, setDomainNodes] = useState<Array<{ node_id: string; name: string }>>([]);
  const [boardInput, setBoardInput] = useState('');

  const searchBoxRef = useRef<HTMLDivElement | null>(null);

  const assetBySym = useMemo(() => {
    const m = new Map<string, StockCompareItem>();
    for (const a of assets) m.set(a.symbol, a);
    return m;
  }, [assets]);

  // Debounced backend stock search
  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setRemoteHits([]);
      return undefined;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      setSearching(true);
      searchStockBasic(q, 10)
        .then((res) => {
          if (active && res.ok && res.data) {
            setRemoteHits(res.data.items || []);
          }
        })
        .catch(() => {
          if (active) setRemoteHits([]);
        })
        .finally(() => {
          if (active) setSearching(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  // Close search dropdown on outside click
  useEffect(() => {
    function onDocClick(ev: MouseEvent) {
      if (searchBoxRef.current && !searchBoxRef.current.contains(ev.target as Node)) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  // Load watchlist groups or domains when batch import tab opens
  useEffect(() => {
    if (!importOpen) return;
    if (importTab === 'watchlist' && watchlistGroups.length === 0) {
      fetchWorkspaceWatchlist()
        .then((res) => {
          if (res.ok && res.data) {
            const groups = Array.isArray(res.data.groups)
              ? res.data.groups.map((g) => g.group_name)
              : [];
            setWatchlistGroups(groups);
          }
        })
        .catch(() => undefined);
    }
    if (importTab === 'domain_node' && domains.length === 0) {
      fetchDomains()
        .then((res) => {
          if (res.ok && Array.isArray(res.data)) {
            setDomains(res.data);
            if (res.data.length > 0 && !selectedDomain) {
              setSelectedDomain(res.data[0].domain_id);
            }
          }
        })
        .catch(() => undefined);
    }
  }, [importOpen, importTab, watchlistGroups.length, domains.length, selectedDomain]);

  useEffect(() => {
    if (!importOpen || importTab !== 'domain_node' || !selectedDomain) return;
    fetchDomainChainHeatmap(selectedDomain)
      .then((res) => {
        if (res.ok && res.data && Array.isArray(res.data.nodes)) {
          setDomainNodes(
            res.data.nodes.map((n) => ({
              node_id: n.node_id,
              name: n.node_name || n.node_id,
            })),
          );
        } else {
          setDomainNodes([]);
        }
      })
      .catch(() => setDomainNodes([]));
  }, [importOpen, importTab, selectedDomain]);

  const suggestions = useMemo<LocalAssetOption[]>(() => {
    const q = query.trim().toLowerCase();
    const localPool = [...LOCAL_CORE_INDICES, ...LOCAL_FEATURED_ETFS];
    const matchedLocal = q
      ? localPool.filter(
          (item) =>
            item.code6.includes(q) ||
            item.symbol.toLowerCase().includes(q) ||
            item.name.toLowerCase().includes(q),
        )
      : localPool.slice(0, 8);

    const out: LocalAssetOption[] = [...matchedLocal];
    const seen = new Set(out.map((x) => x.symbol));
    for (const hit of remoteHits) {
      const sym = normalizeCompareSymbol(hit.ts_code || hit.stock_code);
      if (!sym || seen.has(sym)) continue;
      seen.add(sym);
      out.push({
        symbol: sym,
        code6: hit.stock_code.slice(0, 6),
        name: hit.stock_name || hit.stock_code,
        asset_type: 'stock',
      });
    }
    return out.slice(0, 14);
  }, [query, remoteHits]);

  function handleDirectSubmit(ev: React.FormEvent) {
    ev.preventDefault();
    const raw = query.trim();
    if (!raw) return;
    if (suggestions.length > 0 && !/^\d{6}/.test(raw)) {
      onAddSymbols([suggestions[0].symbol], false);
      setQuery('');
      setDropdownOpen(false);
      return;
    }
    const norm = normalizeCompareSymbol(raw);
    if (!/\d{6}/.test(norm)) {
      toast.info('请输入有效的 6 位代码或从下拉列表选择标的');
      return;
    }
    onAddSymbols([norm], false);
    setQuery('');
    setDropdownOpen(false);
  }

  async function handleBatchResolve(
    payload: Parameters<typeof resolveCompareGroup>[0],
  ) {
    setImporting(true);
    try {
      const res = await resolveCompareGroup(payload);
      if (!res.ok || !res.data || res.data.items.length === 0) {
        toast.info(res.error || '该分组暂无可导入标的');
        return;
      }
      const resolvedSyms = res.data.items.map((x) => x.symbol);
      onAddSymbols(resolvedSyms, replaceMode);
      toast.success(`已${replaceMode ? '替换导入' : '追加导入'} ${res.data.label}（${resolvedSyms.length} 只）`);
      setImportOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '批量导入失败');
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="space-y-2.5" data-testid="compare-symbol-bar">
      {/* Unified Search + Batch Import Trigger */}
      <div className="flex flex-wrap items-center gap-2">
        <div ref={searchBoxRef} className="relative flex-1 min-w-[240px] max-w-md">
          <form onSubmit={handleDirectSubmit} className="flex items-center gap-1.5">
            <div className="relative flex-1">
              <Search
                size={13}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                style={{ color: 'var(--fg-muted)' }}
              />
              <input
                type="text"
                value={query}
                onFocus={() => setDropdownOpen(true)}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setDropdownOpen(true);
                }}
                placeholder="搜索或输入 A股 / 指数 / ETF（不限数量）…"
                className="w-full text-xs pl-7 pr-2.5 py-1.5 rounded-lg border"
                style={{
                  background: 'var(--surface-1)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--fg-primary)',
                }}
                data-testid="compare-symbol-search-input"
              />
            </div>
            <button
              type="submit"
              className="quiet-button px-2.5 py-1.5 text-xs inline-flex items-center gap-1 shrink-0"
              data-testid="compare-symbol-add-btn"
            >
              <Plus size={13} />
              <span>添加</span>
            </button>
          </form>

          {dropdownOpen && (
            <div
              className="absolute left-0 right-0 mt-1 rounded-xl border shadow-xl z-40 max-h-72 overflow-y-auto py-1"
              style={{
                background: 'var(--surface-2-solid)',
                borderColor: 'var(--border-subtle)',
              }}
              data-testid="compare-symbol-suggestions"
            >
              {searching && (
                <div className="px-3 py-1.5 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  检索中…
                </div>
              )}
              {suggestions.length === 0 && !searching && (
                <div className="px-3 py-2 text-xs" style={{ color: 'var(--fg-muted)' }}>
                  无匹配标的，可直接输入 6 位代码回车添加
                </div>
              )}
              {suggestions.map((opt) => {
                const added = symbols.includes(opt.symbol);
                return (
                  <button
                    key={opt.symbol}
                    type="button"
                    disabled={added}
                    onClick={() => {
                      onAddSymbols([opt.symbol], false);
                      setQuery('');
                      setDropdownOpen(false);
                    }}
                    className="w-full px-3 py-1.5 text-left text-xs flex items-center justify-between gap-2 bg-transparent border-0 cursor-pointer hover:opacity-90 disabled:opacity-45"
                    style={{ color: 'var(--fg-primary)' }}
                  >
                    <span className="inline-flex items-center gap-1.5 min-w-0">
                      <span
                        className="px-1.5 py-0.5 rounded text-[10px] font-bold shrink-0"
                        style={{
                          background: `${assetTypeBadgeColor(opt.asset_type)}22`,
                          color: assetTypeBadgeColor(opt.asset_type),
                        }}
                      >
                        {assetTypeLabel(opt.asset_type)}
                      </span>
                      <span className="font-semibold truncate">{opt.name}</span>
                      <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        {opt.symbol}
                      </span>
                    </span>
                    <span className="text-[11px] shrink-0" style={{ color: 'var(--fg-muted)' }}>
                      {added ? '已添加' : '+ 加入'}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => setImportOpen((v) => !v)}
          className="quiet-button px-2.5 py-1.5 text-xs inline-flex items-center gap-1.5"
          data-testid="compare-batch-import-btn"
        >
          <FolderPlus size={13} />
          <span>批量导入（指数包 / 自选 / 产业链 / 板块）</span>
        </button>

        <span className="text-[11px] font-mono ml-auto" style={{ color: 'var(--fg-muted)' }}>
          共 <strong style={{ color: 'var(--fg-primary)' }}>{symbols.length}</strong> 只 · 上图{' '}
          <strong style={{ color: 'var(--accent)' }}>{visibleSet.size}</strong> 只
        </span>
      </div>

      {/* 4-Tab Batch Import Panel */}
      {importOpen && (
        <div
          className="rounded-xl border p-3 space-y-3"
          style={{
            background: 'var(--surface-2-solid)',
            borderColor: 'var(--border-subtle)',
          }}
          data-testid="compare-batch-import-popover"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: 'index_pack', label: '宽基/行业指数包' },
                  { id: 'watchlist', label: '我的自选分组' },
                  { id: 'domain_node', label: '领域产业链节点' },
                  { id: 'eastmoney_board', label: '东财板块成分' },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setImportTab(t.id)}
                  className="px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
                  style={{
                    background: importTab === t.id ? 'var(--accent)' : 'var(--surface-1)',
                    color: importTab === t.id ? '#fff' : 'var(--fg-primary)',
                    borderColor: importTab === t.id ? 'var(--accent)' : 'var(--border-subtle)',
                  }}
                  data-testid={`compare-import-tab-${t.id}`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-3">
              <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: 'var(--fg-muted)' }}>
                <input
                  type="checkbox"
                  checked={replaceMode}
                  onChange={(e) => setReplaceMode(e.target.checked)}
                />
                <span>替换当前列表</span>
              </label>
              <button
                type="button"
                onClick={() => setImportOpen(false)}
                className="bg-transparent border-0 p-1 cursor-pointer"
                style={{ color: 'var(--fg-muted)' }}
                aria-label="关闭批量导入"
              >
                <X size={14} />
              </button>
            </div>
          </div>

          {importTab === 'index_pack' && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
              {indexPacks.map((pack) => (
                <button
                  key={pack.pack_id}
                  type="button"
                  disabled={importing}
                  onClick={() => handleBatchResolve({ source_type: 'index_pack', pack_id: pack.pack_id })}
                  className="text-left p-2.5 rounded-lg border cursor-pointer hover:opacity-90 space-y-1"
                  style={{
                    background: 'var(--surface-1)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                  data-testid={`compare-import-pack-${pack.pack_id}`}
                >
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span>{pack.name}</span>
                    <span className="font-mono text-[11px]" style={{ color: 'var(--accent)' }}>
                      {pack.symbols.length} 只
                    </span>
                  </div>
                  <div className="text-[11px] line-clamp-2" style={{ color: 'var(--fg-muted)' }}>
                    {pack.description}
                  </div>
                </button>
              ))}
            </div>
          )}

          {importTab === 'watchlist' && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={importing}
                onClick={() => handleBatchResolve({ source_type: 'watchlist_group' })}
                className="quiet-button px-2.5 py-1.5 text-xs"
              >
                导入全部自选股
              </button>
              {watchlistGroups.map((g) => (
                <button
                  key={g}
                  type="button"
                  disabled={importing}
                  onClick={() => handleBatchResolve({ source_type: 'watchlist_group', group_name: g })}
                  className="quiet-button px-2.5 py-1.5 text-xs"
                >
                  {g}
                </button>
              ))}
              {watchlistGroups.length === 0 && (
                <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                  暂无自定义自选分组，可直接点击「导入全部自选股」
                </span>
              )}
            </div>
          )}

          {importTab === 'domain_node' && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={selectedDomain}
                  onChange={(e) => setSelectedDomain(e.target.value)}
                  className="text-xs px-2.5 py-1.5 rounded-lg border"
                  style={{
                    background: 'var(--surface-1)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                >
                  {domains.map((d) => (
                    <option key={d.domain_id} value={d.domain_id}>
                      {d.name || d.domain_id}
                    </option>
                  ))}
                </select>
                <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  点击下方产业链节点批量导入成分股：
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto">
                {domainNodes.map((n) => (
                  <button
                    key={n.node_id}
                    type="button"
                    disabled={importing}
                    onClick={() =>
                      handleBatchResolve({
                        source_type: 'domain_node',
                        domain_id: selectedDomain,
                        node_id: n.node_id,
                      })
                    }
                    className="quiet-button px-2 py-1 text-xs"
                  >
                    {n.name}
                  </button>
                ))}
                {domainNodes.length === 0 && (
                  <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                    当前领域暂无产业链节点
                  </span>
                )}
              </div>
            </div>
          )}

          {importTab === 'eastmoney_board' && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {QUICK_BOARDS.map((b) => (
                  <button
                    key={b.code}
                    type="button"
                    disabled={importing}
                    onClick={() => handleBatchResolve({ source_type: 'eastmoney_board', board_code: b.code })}
                    className="quiet-button px-2.5 py-1 text-xs"
                  >
                    {b.label} ({b.code})
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={boardInput}
                  onChange={(e) => setBoardInput(e.target.value)}
                  placeholder="输入东财板块代码（如 BK1036）…"
                  className="text-xs px-2.5 py-1 rounded-lg border w-56"
                  style={{
                    background: 'var(--surface-1)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--fg-primary)',
                  }}
                />
                <button
                  type="button"
                  disabled={importing || !boardInput.trim()}
                  onClick={() =>
                    handleBatchResolve({ source_type: 'eastmoney_board', board_code: boardInput.trim().toUpperCase() })
                  }
                  className="quiet-button px-2.5 py-1 text-xs"
                >
                  解析导入
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Symbol Capsules Strip */}
      <div className="flex flex-wrap items-center gap-1.5" data-testid="compare-symbol-capsules">
        {symbols.map((sym, idx) => {
          const matched = assetBySym.get(sym);
          const color = COMPARE_COLORS[idx % COMPARE_COLORS.length];
          const isVisible = visibleSet.has(sym);
          const isBench = benchmark === sym;
          const isHovered = hoveredSymbol === sym;
          const atype = matched?.asset_type;
          const code6 = matched?.code6 || sym.split('.')[0];
          return (
            <span
              key={sym}
              onMouseEnter={() => onHoverSymbol(sym)}
              onMouseLeave={() => onHoverSymbol(null)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border transition-opacity"
              style={{
                background: isHovered ? 'var(--surface-1)' : 'var(--surface-2)',
                borderColor: isBench ? 'var(--accent)' : isHovered ? color : 'var(--border-subtle)',
                color: 'var(--fg-primary)',
                opacity: isVisible ? 1 : 0.55,
              }}
              data-testid={`compare-capsule-${code6}`}
            >
              <span
                className="w-2.5 h-2.5 rounded-full inline-block shrink-0"
                style={{ background: color }}
              />
              <span
                className="px-1 rounded text-[10px] font-bold"
                style={{
                  background: `${assetTypeBadgeColor(atype)}22`,
                  color: assetTypeBadgeColor(atype),
                }}
              >
                {assetTypeLabel(atype)}
              </span>
              <span>{matched?.name || code6}</span>
              <span className="font-mono text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                {code6}
              </span>
              <button
                type="button"
                title={isVisible ? '从图表隐藏该曲线' : '在图表显示该曲线'}
                aria-label={isVisible ? `隐藏 ${code6}` : `显示 ${code6}`}
                onClick={() => onToggleVisible(sym)}
                className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
                style={{ color: isVisible ? 'var(--fg-primary)' : 'var(--fg-muted)' }}
                data-testid={`compare-eye-${code6}`}
              >
                {isVisible ? <Eye size={12} /> : <EyeOff size={12} />}
              </button>
              <button
                type="button"
                title={isBench ? '当前对比基准（点击恢复沪深300）' : '设为当前对比基准（Pair Alpha）'}
                aria-label={`设为基准 ${code6}`}
                onClick={() => onSetBenchmark(isBench ? '000300.XSHG' : sym)}
                className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
                style={{ color: isBench ? 'var(--accent)' : 'var(--fg-muted)' }}
                data-testid={`compare-anchor-${code6}`}
              >
                <Anchor size={12} />
              </button>
              {symbols.length > 1 && (
                <button
                  type="button"
                  title="移除该标的"
                  aria-label={`移除 ${code6}`}
                  onClick={() => onRemoveSymbol(sym)}
                  className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
                  style={{ color: 'var(--fg-muted)' }}
                >
                  <X size={12} />
                </button>
              )}
            </span>
          );
        })}
      </div>
    </div>
  );
}
