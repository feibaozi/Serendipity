import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Eye,
  LineChart,
  Newspaper,
  Pencil,
  Pin,
  Plus,
  Search,
  Star,
  Trash2,
  X,
} from 'lucide-react';
import {
  searchStockBasic,
  type StockSearchItem,
  type WatchlistData,
  type WatchlistItem,
  type WatchlistUpsertPayload,
} from '../../api/client';
import { MagicCard, toast } from '../../components/ui';
import { buildBacktestBasketUrl } from '../shell/researchActionBus';
import { compactNumber } from '../shell/navigation';

export interface PersonalWatchlistCardProps {
  data: WatchlistData | null;
  loading: boolean;
  error: string | null;
  mutating: boolean;
  mutationError: string | null;
  tradeDate?: string;
  onUpsert: (payload: WatchlistUpsertPayload) => Promise<boolean>;
  onRemove: (itemId: string) => Promise<boolean>;
  onPickStock: (stockCode: string) => void;
  onQuickInspectStock?: (item: WatchlistItem) => void;
}

const DEFAULT_GROUPS = ['核心关注', '观察池'];

function fmtSignedPct(value: number | null, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '--';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

function pctColor(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return 'var(--fg-muted)';
  if (value > 0) return 'var(--up)';
  if (value < 0) return 'var(--down)';
  return 'var(--fg-secondary)';
}

function ratingColor(rating: string | null): { bg: string; color: string } {
  if (rating === 'A') return { bg: 'var(--up-bg)', color: 'var(--up)' };
  if (rating === 'B') return { bg: 'var(--accent-soft)', color: 'var(--accent)' };
  if (rating === 'C') return { bg: 'var(--gold-bg)', color: 'var(--gold)' };
  return { bg: 'var(--surface-2)', color: 'var(--fg-muted)' };
}

export function PersonalWatchlistCard({
  data,
  loading,
  error,
  mutating,
  mutationError,
  tradeDate,
  onUpsert,
  onRemove,
  onPickStock,
  onQuickInspectStock,
}: PersonalWatchlistCardProps) {
  const [selectedGroup, setSelectedGroup] = useState<string>('ALL');
  const [targetGroup, setTargetGroup] = useState<string>('核心关注');
  const [customGroupDraft, setCustomGroupDraft] = useState<string>('');
  const [query, setQuery] = useState<string>('');
  const [candidates, setCandidates] = useState<StockSearchItem[]>([]);
  const [searching, setSearching] = useState<boolean>(false);
  const [editingItemId, setEditingItemId] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState<string>('');
  const searchSeq = useRef(0);

  const allItems = data?.items ?? [];
  const allGroups = useMemo<string[]>(() => {
    const names = new Set<string>(DEFAULT_GROUPS);
    for (const g of data?.groups ?? []) {
      if (g.group_name) names.add(g.group_name);
    }
    return Array.from(names);
  }, [data?.groups]);

  const visibleItems = useMemo<WatchlistItem[]>(() => {
    if (selectedGroup === 'ALL') return allItems;
    return allItems.filter((item) => item.group_name === selectedGroup);
  }, [allItems, selectedGroup]);

  useEffect(() => {
    const cleaned = query.trim();
    if (!cleaned) {
      setCandidates([]);
      setSearching(false);
      return;
    }
    const seq = ++searchSeq.current;
    setSearching(true);
    const timer = window.setTimeout(() => {
      searchStockBasic(cleaned, 8)
        .then((res) => {
          if (seq !== searchSeq.current) return;
          setCandidates(res.ok && res.data ? res.data.items : []);
        })
        .catch(() => {
          if (seq === searchSeq.current) setCandidates([]);
        })
        .finally(() => {
          if (seq === searchSeq.current) setSearching(false);
        });
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query]);

  const effectiveAddGroup = customGroupDraft.trim() || targetGroup || '核心关注';

  async function handleAddStock(code: string, name?: string | null) {
    const clean = code.trim();
    if (!clean) return;
    const ok = await onUpsert({
      stock_code: clean,
      stock_name: name ?? undefined,
      group_name: effectiveAddGroup,
    });
    if (ok) {
      setQuery('');
      setCandidates([]);
      if (customGroupDraft.trim()) {
        setTargetGroup(customGroupDraft.trim());
        setCustomGroupDraft('');
      }
      toast.success(`已加入「${effectiveAddGroup}」：${name ? `${name} (${clean})` : clean}`);
    }
  }

  async function handleTogglePin(item: WatchlistItem) {
    const ok = await onUpsert({
      stock_code: item.stock_code,
      group_name: item.group_name,
      stock_name: item.stock_name,
      note: item.note,
      pinned: !item.pinned,
      sort_order: item.sort_order,
    });
    if (ok) {
      toast.success(item.pinned ? `已取消置顶 ${item.stock_code}` : `已置顶 ${item.stock_code}`);
    }
  }

  async function handleSaveNote(item: WatchlistItem) {
    const ok = await onUpsert({
      stock_code: item.stock_code,
      group_name: item.group_name,
      stock_name: item.stock_name,
      note: noteDraft.trim(),
      pinned: item.pinned,
      sort_order: item.sort_order,
    });
    if (ok) {
      setEditingItemId(null);
      setNoteDraft('');
      toast.success(`已更新备注：${item.stock_name || item.stock_code}`);
    }
  }

  async function handleDelete(item: WatchlistItem) {
    const ok = await onRemove(item.item_id);
    if (ok) {
      toast.success(`已移出自选池：${item.stock_name || item.stock_code}`);
    }
  }

  const backtestSymbols = useMemo(
    () => Array.from(new Set(visibleItems.map((i) => i.stock_code))).slice(0, 30),
    [visibleItems],
  );
  const backtestUrl = backtestSymbols.length
    ? buildBacktestBasketUrl({
        kind: 'stock',
        title: `自选分组：${selectedGroup === 'ALL' ? '全部自选' : selectedGroup}`,
        sourceSurface: '今日工作台 · 个人自选池',
        tradeDate: tradeDate || data?.trade_date || undefined,
        symbols: backtestSymbols,
      })
    : '';

  return (
    <MagicCard
      className="p-4 h-full min-w-0 flex flex-col gap-3"
      aria-label="个人自选跟踪池"
      data-panel="personal-watchlist-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Star size={15} style={{ color: 'var(--gold)' }} />
          <h3 className="text-sm font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
            个人自选跟踪池
          </h3>
          <span
            className="text-[11px] font-bold px-2 py-0.5 rounded-full tabular"
            style={{ background: 'var(--surface-2)', color: 'var(--fg-secondary)' }}
          >
            {visibleItems.length} / {data?.total_count ?? 0}
          </span>
        </div>

        {backtestUrl && (
          <a
            href={backtestUrl}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition hover:border-accent"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
              textDecoration: 'none',
            }}
            title="将当前分组标的送入题材快检（回测篮子）"
          >
            <LineChart size={12} style={{ color: 'var(--up)' }} />
            <span>分组导入题材快检</span>
          </a>
        )}
      </div>

      {/* Group Tabs */}
      <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="自选分组筛选">
        <button
          type="button"
          role="tab"
          aria-selected={selectedGroup === 'ALL'}
          onClick={() => setSelectedGroup('ALL')}
          className="px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer"
          style={{
            background: selectedGroup === 'ALL' ? 'var(--accent-soft)' : 'var(--surface-2)',
            borderColor: selectedGroup === 'ALL' ? 'var(--accent)' : 'var(--border-subtle)',
            color: selectedGroup === 'ALL' ? 'var(--accent)' : 'var(--fg-secondary)',
          }}
        >
          全部 ({allItems.length})
        </button>
        {allGroups.map((gName) => {
          const cnt = allItems.filter((i) => i.group_name === gName).length;
          const active = selectedGroup === gName;
          return (
            <button
              key={gName}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                setSelectedGroup(gName);
                setTargetGroup(gName);
              }}
              className="px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer"
              style={{
                background: active ? 'var(--accent-soft)' : 'var(--surface-2)',
                borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                color: active ? 'var(--accent)' : 'var(--fg-secondary)',
              }}
            >
              {gName} ({cnt})
            </button>
          );
        })}
      </div>

      {/* Search + Add Bar */}
      <div className="relative">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[180px]">
            <Search
              size={13}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--fg-muted)' }}
            />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && query.trim()) {
                  e.preventDefault();
                  const first = candidates[0];
                  if (first) {
                    void handleAddStock(first.stock_code, first.stock_name);
                  } else if (/^\d{6}/.test(query.trim())) {
                    void handleAddStock(query.trim());
                  }
                }
              }}
              placeholder="搜索代码或名称加入自选（如 600519 / 茅台）"
              aria-label="搜索标的加入自选池"
              data-input="watchlist-search"
              className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs"
              style={{
                background: 'var(--surface-2)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            />
          </div>

          <select
            aria-label="选择目标分组"
            value={targetGroup}
            onChange={(e) => setTargetGroup(e.target.value)}
            className="px-2 py-1.5 rounded-lg border text-xs"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          >
            {allGroups.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>

          <input
            type="text"
            value={customGroupDraft}
            onChange={(e) => setCustomGroupDraft(e.target.value)}
            placeholder="或新分组"
            aria-label="自定义新分组名"
            maxLength={24}
            className="w-24 px-2 py-1.5 rounded-lg border text-xs"
            style={{
              background: 'var(--surface-2)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          />

          <button
            type="button"
            disabled={mutating || !query.trim()}
            onClick={() => {
              const first = candidates[0];
              if (first) {
                void handleAddStock(first.stock_code, first.stock_name);
              } else {
                void handleAddStock(query.trim());
              }
            }}
            data-action="watchlist-add-submit"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer disabled:opacity-50"
            style={{
              background: 'var(--accent-soft)',
              borderColor: 'var(--border-strong)',
              color: 'var(--accent)',
            }}
          >
            <Plus size={13} />
            <span>添加</span>
          </button>
        </div>

        {/* Autocomplete dropdown */}
        {(candidates.length > 0 || searching) && query.trim() && (
          <div
            className="absolute left-0 right-0 top-full mt-1 z-30 rounded-xl border p-1.5 shadow-xl max-h-52 overflow-y-auto"
            style={{
              background: 'var(--surface-1-solid)',
              borderColor: 'var(--border-strong)',
            }}
            role="listbox"
            aria-label="标的搜索候选"
          >
            {searching && candidates.length === 0 ? (
              <div className="px-2.5 py-2 text-xs" style={{ color: 'var(--fg-muted)' }}>
                正在检索 QDC 证券主表…
              </div>
            ) : (
              candidates.map((cand) => (
                <button
                  key={`${cand.stock_code}-${cand.ts_code ?? ''}`}
                  type="button"
                  onClick={() => void handleAddStock(cand.stock_code, cand.stock_name)}
                  data-watchlist-candidate={cand.stock_code}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs transition hover:bg-[var(--accent-soft)] cursor-pointer border-0 bg-transparent"
                  style={{ color: 'var(--fg-primary)' }}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <strong className="font-mono tabular">{cand.stock_code}</strong>
                    <span className="truncate">{cand.stock_name || '--'}</span>
                  </span>
                  <span className="text-[11px] shrink-0" style={{ color: 'var(--fg-muted)' }}>
                    {cand.industry || cand.market || ''}
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </div>

      {(error || mutationError) && (
        <div className="text-xs px-2.5 py-1.5 rounded-lg" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
          {mutationError || error}
        </div>
      )}

      {/* Watchlist Items */}
      {visibleItems.length > 0 ? (
        <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-0.5">
          {visibleItems.map((item) => {
            const isEditing = editingItemId === item.item_id;
            const rStyle = ratingColor(item.fact_rating);
            return (
              <div
                key={item.item_id}
                data-watchlist-row={item.stock_code}
                data-pinned={item.pinned ? 'true' : 'false'}
                className="surface-2-card rounded-xl px-3 py-2 flex flex-col gap-1.5"
                style={{
                  borderColor: item.pinned ? 'var(--border-strong)' : 'var(--border-subtle)',
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <button
                      type="button"
                      disabled={mutating}
                      onClick={() => void handleTogglePin(item)}
                      title={item.pinned ? '取消置顶' : '置顶'}
                      aria-label={item.pinned ? `取消置顶 ${item.stock_code}` : `置顶 ${item.stock_code}`}
                      data-action={`watchlist-pin-${item.stock_code}`}
                      className="inline-flex items-center justify-center w-6 h-6 rounded-md border-0 bg-transparent cursor-pointer"
                      style={{ color: item.pinned ? 'var(--gold)' : 'var(--fg-muted)' }}
                    >
                      <Pin size={13} />
                    </button>
                    <button
                      type="button"
                      onClick={() => onPickStock(item.stock_code)}
                      className="text-left border-0 bg-transparent p-0 cursor-pointer min-w-0"
                      title="跳转到个股 K 线与 QDC 5 域评价"
                    >
                      <strong className="text-xs font-bold mr-1.5" style={{ color: 'var(--fg-primary)' }}>
                        {item.stock_name || item.stock_code}
                      </strong>
                      <span className="text-[11px] font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                        {item.stock_code}
                      </span>
                    </button>
                    {selectedGroup === 'ALL' && (
                      <span
                        className="text-[10px] px-1.5 py-0.5 rounded font-semibold"
                        style={{ background: 'var(--surface-1)', color: 'var(--fg-muted)' }}
                      >
                        {item.group_name}
                      </span>
                    )}
                    {item.news_hit_count_7d > 0 && (
                      <span
                        className="inline-flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded"
                        style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                        title={item.latest_news_title ? `近 7 日冻结新闻：${item.latest_news_title}` : '近 7 日冻结新闻命中'}
                      >
                        <Newspaper size={10} />
                        {item.news_hit_count_7d}
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 text-xs tabular">
                    <span className="font-semibold" style={{ color: 'var(--fg-primary)' }}>
                      {item.close != null ? item.close.toFixed(2) : '--'}
                    </span>
                    <span className="font-bold min-w-[52px] text-right" style={{ color: pctColor(item.pct_1d) }}>
                      {fmtSignedPct(item.pct_1d)}
                    </span>
                    <span className="text-[11px] hidden sm:inline" style={{ color: 'var(--fg-muted)' }}>
                      5D <strong style={{ color: pctColor(item.pct_5d) }}>{fmtSignedPct(item.pct_5d, 1)}</strong>
                    </span>
                    <span
                      className="text-[11px] font-bold px-1.5 py-0.5 rounded"
                      style={{ background: rStyle.bg, color: rStyle.color }}
                      title="QDC 5 域 stock_fact_rule_v3 评分与评级（缺失不填 0）"
                    >
                      {item.fact_score != null ? `${item.fact_score.toFixed(1)} · ${item.fact_rating || '-'}` : 'v3 --'}
                    </span>
                    <span className="text-[11px] hidden md:inline" style={{ color: 'var(--fg-muted)' }} title="当日主力净流入">
                      主力{' '}
                      <strong style={{ color: pctColor(item.main_net_amount) }}>
                        {item.main_net_amount != null
                          ? `${item.main_net_amount > 0 ? '+' : ''}${compactNumber(item.main_net_amount)}`
                          : '--'}
                      </strong>
                    </span>

                    <div className="flex items-center gap-1">
                      {onQuickInspectStock && (
                        <button
                          type="button"
                          onClick={() => onQuickInspectStock(item)}
                          title="右侧抽屉快查事实与新闻"
                          aria-label={`快查 ${item.stock_code}`}
                          data-action={`watchlist-inspect-${item.stock_code}`}
                          className="inline-flex items-center justify-center w-6 h-6 rounded-md border cursor-pointer"
                          style={{
                            background: 'var(--surface-1)',
                            borderColor: 'var(--border-subtle)',
                            color: 'var(--accent)',
                          }}
                        >
                          <Eye size={12} />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setEditingItemId(item.item_id);
                          setNoteDraft(item.note);
                        }}
                        title="编辑跟踪备注"
                        aria-label={`编辑备注 ${item.stock_code}`}
                        data-action={`watchlist-edit-note-${item.stock_code}`}
                        className="inline-flex items-center justify-center w-6 h-6 rounded-md border cursor-pointer"
                        style={{
                          background: 'var(--surface-1)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--fg-secondary)',
                        }}
                      >
                        <Pencil size={12} />
                      </button>
                      <button
                        type="button"
                        disabled={mutating}
                        onClick={() => void handleDelete(item)}
                        title="移出自选池"
                        aria-label={`删除 ${item.stock_code}`}
                        data-action={`watchlist-delete-${item.stock_code}`}
                        className="inline-flex items-center justify-center w-6 h-6 rounded-md border cursor-pointer"
                        style={{
                          background: 'var(--surface-1)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--up)',
                        }}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                </div>

                {isEditing ? (
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      value={noteDraft}
                      onChange={(e) => setNoteDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          void handleSaveNote(item);
                        } else if (e.key === 'Escape') {
                          setEditingItemId(null);
                        }
                      }}
                      placeholder="输入简短跟踪备注（最多 200 字）"
                      aria-label="跟踪备注输入"
                      data-input={`watchlist-note-${item.stock_code}`}
                      maxLength={200}
                      className="flex-1 px-2 py-1 rounded-md border text-xs"
                      style={{
                        background: 'var(--surface-1-solid)',
                        borderColor: 'var(--border-strong)',
                        color: 'var(--fg-primary)',
                      }}
                    />
                    <button
                      type="button"
                      disabled={mutating}
                      onClick={() => void handleSaveNote(item)}
                      data-action={`watchlist-save-note-${item.stock_code}`}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-md border text-xs font-semibold cursor-pointer"
                      style={{
                        background: 'var(--accent-soft)',
                        borderColor: 'var(--accent)',
                        color: 'var(--accent)',
                      }}
                    >
                      <Check size={12} />
                      保存
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingItemId(null)}
                      className="inline-flex items-center justify-center w-6 h-6 rounded-md border cursor-pointer"
                      style={{
                        background: 'var(--surface-1)',
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--fg-muted)',
                      }}
                    >
                      <X size={12} />
                    </button>
                  </div>
                ) : item.note ? (
                  <div className="text-[11px] pl-7 truncate" style={{ color: 'var(--fg-muted)' }}>
                    备注：{item.note}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : (
        <div
          className="surface-2-card rounded-xl p-4 text-xs text-center"
          style={{ color: 'var(--fg-muted)' }}
        >
          {loading
            ? '正在加载个人自选池并实时富集 QDC 5 域事实…'
            : '当前分组暂无自选标的。可在上方搜索 6 位代码或简称添加（仅存业务库 user_watchlist_item_v1，0 LLM）。'}
        </div>
      )}
    </MagicCard>
  );
}
