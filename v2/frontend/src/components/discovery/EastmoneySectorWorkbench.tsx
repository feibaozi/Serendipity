import React, { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { flexRender } from '@tanstack/react-table';
import {
  getCoreRowModel,
  getExpandedRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from '@tanstack/react-table/legacy';
import type { SortingState } from '@tanstack/table-core';
import { Group, Panel, Separator } from 'react-resizable-panels';
import { AnimatePresence, motion } from 'motion/react';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronRight,
  Cpu,
  Filter,
  LayoutGrid,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  Table2,
} from 'lucide-react';
import { createQuantUniverse, type PublishedBoardMemberObservation } from '../../api/client';
import { useTheme } from '../../features/theme/ThemeProvider';
import { FluidTabs, MagicCard, ResearchActionBar, toast } from '../ui';
import type { EastmoneyBoardRow } from './SectorTreemapPanel';

const SectorTreemapPanel = lazy(() => import('./SectorTreemapPanel'));
const PeerCompsTable = lazy(() => import('../research/PeerCompsTable'));

interface EastmoneySectorWorkbenchProps {
  tradeDate: string;
  rows: EastmoneyBoardRow[];
  boardSearch: string;
  onBoardSearchChange: (value: string) => void;
  boardDisplayLimit: number;
  onBoardDisplayLimitChange: (updater: (prev: number) => number) => void;
  boardMemberDetails: Record<string, PublishedBoardMemberObservation[]>;
  boardMemberLoading: string | null;
  onLoadBoardMemberDetails: (boardCode: string) => Promise<void> | void;
  selectedForCandidate?: string[];
  onToggleCandidateBoard?: (boardCode: string) => void;
  onCreateCandidateFromBoards?: (boardCodes: string[]) => void;
  creatingCandidate?: boolean;
  externalSelectedBoardCode?: string;
}

type LeftViewMode = 'both' | 'treemap' | 'table';
type ClassificationFilter = 'all' | 'industry' | 'concept';
type PctThreshold = 'all' | 'up1' | 'up3' | 'down1';

function formatPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '缺失';
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function formatAmount(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs >= 1e8) return `${(value / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(value / 1e4).toFixed(1)}万`;
  return value.toFixed(0);
}

function BoardMiniSparkline({ closes, pct }: { closes?: number[]; pct: number | null }) {
  if (!closes || closes.length < 2) {
    return <span className="text-xs font-mono" style={{ color: 'var(--fg-muted)' }}>—</span>;
  }
  const w = 54;
  const h = 18;
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const span = max - min || 1;
  const pts = closes
    .map((v, i) => {
      const x = 2 + (i / (closes.length - 1)) * (w - 4);
      const y = 2 + (1 - (v - min) / span) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  const rising = closes[closes.length - 1] >= closes[0];
  const color = pct != null ? (pct >= 0 ? 'var(--up)' : 'var(--down)') : rising ? 'var(--up)' : 'var(--down)';
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="block overflow-visible" aria-hidden="true">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
}

export function EastmoneySectorWorkbench({
  tradeDate,
  rows,
  boardSearch,
  onBoardSearchChange,
  boardDisplayLimit,
  onBoardDisplayLimitChange,
  boardMemberDetails,
  boardMemberLoading,
  onLoadBoardMemberDetails,
  selectedForCandidate = [],
  onToggleCandidateBoard,
  onCreateCandidateFromBoards,
  creatingCandidate = false,
  externalSelectedBoardCode,
}: EastmoneySectorWorkbenchProps) {
  const { reducedMotion } = useTheme();
  const [isDesktop, setIsDesktop] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true,
  );
  const [leftMode, setLeftMode] = useState<LeftViewMode>('both');
  const [filterOpen, setFilterOpen] = useState(false);
  const [classFilter, setClassFilter] = useState<ClassificationFilter>('all');
  const [pctFilter, setPctFilter] = useState<PctThreshold>('all');
  const [sorting, setSorting] = useState<SortingState>([{ id: 'pct_change', desc: true }]);
  const [selectedBoardCode, setSelectedBoardCode] = useState<string>('');
  const [rightPaneTab, setRightPaneTab] = useState<'capital' | 'peer_comps'>('capital');

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return undefined;
    const mq = window.matchMedia('(min-width: 1024px)');
    const update = () => setIsDesktop(mq.matches);
    update();
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, []);

  const filteredRows = useMemo(() => {
    const q = boardSearch.trim().toLowerCase();
    return rows.filter((row) => {
      if (q) {
        const hit =
          row.board_code.toLowerCase().includes(q) ||
          (row.name || '').toLowerCase().includes(q);
        if (!hit) return false;
      }
      if (classFilter !== 'all') {
        const cls = (row.classification || '').toLowerCase();
        if (classFilter === 'industry' && !cls.includes('industry') && !cls.includes('行业')) {
          return false;
        }
        if (classFilter === 'concept' && !cls.includes('concept') && !cls.includes('概念')) {
          return false;
        }
      }
      if (pctFilter === 'up1' && !(row.pct_change != null && row.pct_change >= 1)) return false;
      if (pctFilter === 'up3' && !(row.pct_change != null && row.pct_change >= 3)) return false;
      if (pctFilter === 'down1' && !(row.pct_change != null && row.pct_change <= -1)) return false;
      return true;
    });
  }, [rows, boardSearch, classFilter, pctFilter]);

  const activeFilterCount =
    (boardSearch.trim() ? 1 : 0) +
    (classFilter !== 'all' ? 1 : 0) +
    (pctFilter !== 'all' ? 1 : 0);

  // Sync when parent focuses a board from rotation heatmap
  useEffect(() => {
    if (!externalSelectedBoardCode) return;
    setSelectedBoardCode(externalSelectedBoardCode);
    void onLoadBoardMemberDetails(externalSelectedBoardCode);
  }, [externalSelectedBoardCode, onLoadBoardMemberDetails]);

  // Auto-select top active board so the right pane is immediately rich and informative
  useEffect(() => {
    if (!filteredRows.length) return;
    if (selectedBoardCode && filteredRows.some((r) => r.board_code === selectedBoardCode)) return;
    const first = filteredRows[0];
    setSelectedBoardCode(first.board_code);
    void onLoadBoardMemberDetails(first.board_code);
  }, [filteredRows, selectedBoardCode, onLoadBoardMemberDetails]);

  const selectedBoard = useMemo(
    () =>
      filteredRows.find((r) => r.board_code === selectedBoardCode) ??
      rows.find((r) => r.board_code === selectedBoardCode) ??
      filteredRows[0] ??
      null,
    [filteredRows, rows, selectedBoardCode],
  );

  const handleSelectBoard = (row: EastmoneyBoardRow) => {
    setSelectedBoardCode(row.board_code);
    void onLoadBoardMemberDetails(row.board_code);
  };

  const maxAbsPct = useMemo(
    () =>
      filteredRows.reduce(
        (acc, r) => Math.max(acc, r.pct_change != null ? Math.abs(r.pct_change) : 0),
        5,
      ),
    [filteredRows],
  );

  const visibleTableData = useMemo(
    () => filteredRows.slice(0, boardSearch.trim() ? 150 : boardDisplayLimit),
    [filteredRows, boardSearch, boardDisplayLimit],
  );

  const columns = useMemo<Array<LegacyColumnDef<EastmoneyBoardRow>>>(
    () => [
      {
        id: 'name',
        accessorFn: (row) => row.name || row.board_code,
        header: '东财板块',
        cell: ({ row }) => {
          const item = row.original;
          const expanded = row.getIsExpanded();
          return (
            <div className="flex items-center gap-1.5 min-w-[140px]">
              <span className="shrink-0" style={{ color: 'var(--fg-muted)' }}>
                {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              </span>
              <div className="min-w-0">
                <div className="font-bold text-xs truncate" style={{ color: 'var(--fg-primary)' }}>
                  {item.name || item.board_code}
                </div>
                <div className="text-[11px] font-mono truncate" style={{ color: 'var(--fg-muted)' }}>
                  {item.board_code} · {item.classification || '板块'}
                </div>
              </div>
            </div>
          );
        },
      },
      {
        id: 'pct_change',
        accessorFn: (row) => row.pct_change ?? -999,
        header: '涨跌幅',
        cell: ({ row }) => {
          const pct = row.original.pct_change;
          const ratio = pct != null ? Math.min(100, (Math.abs(pct) / maxAbsPct) * 100) : 0;
          const color = pct == null ? 'var(--fg-muted)' : pct >= 0 ? 'var(--up)' : 'var(--down)';
          return (
            <div className="space-y-1 min-w-[82px]">
              <div className="text-xs font-black font-mono tabular" style={{ color }}>
                {formatPct(pct)}
              </div>
              <div
                className="h-1.5 w-full rounded-full overflow-hidden"
                style={{ background: 'var(--surface-2-solid)' }}
              >
                <div
                  style={{
                    width: `${ratio.toFixed(0)}%`,
                    height: '100%',
                    background: color,
                    borderRadius: 9999,
                  }}
                />
              </div>
            </div>
          );
        },
      },
      {
        id: 'sparkline',
        enableSorting: false,
        header: '5日走势',
        cell: ({ row }) => (
          <BoardMiniSparkline
            closes={row.original.recent_5d_closes}
            pct={row.original.pct_change}
          />
        ),
      },
      {
        id: 'amount',
        accessorFn: (row) => row.amount ?? -1,
        header: '成交额(元)',
        cell: ({ row }) => (
          <span className="text-xs font-mono tabular" style={{ color: 'var(--fg-secondary)' }}>
            {formatAmount(row.original.amount)}
          </span>
        ),
      },
      {
        id: 'observed_member_count',
        accessorFn: (row) => row.observed_member_count ?? 0,
        header: '观测成员',
        cell: ({ row }) => (
          <div className="text-xs font-mono tabular">
            <strong style={{ color: 'var(--fg-primary)' }}>{row.original.observed_member_count}</strong>
            <div className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
              分母未知
            </div>
          </div>
        ),
      },
    ],
    [maxAbsPct],
  );

  const table = useLegacyTable({
    data: visibleTableData,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getRowId: (row) => `${row.system}-${row.board_code}`,
    getRowCanExpand: () => true,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
  });

  const selectedKey = selectedBoard ? `${tradeDate}:${selectedBoard.board_code}` : '';
  const selectedMembers = selectedKey ? boardMemberDetails[selectedKey] : undefined;
  const isSelectedLoading = Boolean(selectedKey && boardMemberLoading === selectedKey);

  const selectedMainflowSum = useMemo(() => {
    if (selectedBoard?.mainflow_net_amount_sum != null) return selectedBoard.mainflow_net_amount_sum;
    if (!selectedMembers?.length) return null;
    let sum = 0;
    let count = 0;
    for (const m of selectedMembers) {
      if (m.mainflow?.main_net_amount != null && Number.isFinite(m.mainflow.main_net_amount)) {
        sum += m.mainflow.main_net_amount;
        count += 1;
      }
    }
    return count > 0 ? sum : null;
  }, [selectedBoard?.mainflow_net_amount_sum, selectedMembers]);

  const sortedMembers = useMemo(() => {
    if (!selectedMembers?.length) return [];
    return [...selectedMembers].sort((a, b) => {
      const af = a.mainflow?.main_net_amount ?? -Infinity;
      const bf = b.mainflow?.main_net_amount ?? -Infinity;
      if (af !== bf) return bf - af;
      return (b.daily?.amount ?? 0) - (a.daily?.amount ?? 0);
    });
  }, [selectedMembers]);

  const leftPaneContent = (
    <div className="space-y-3 h-full flex flex-col min-w-0">
      {/* Toolbar: View mode FluidTabs + Watermelon Filter Disclosure toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <FluidTabs<LeftViewMode>
          options={[
            { id: 'both', label: '热力图 + 排行', icon: <LayoutGrid size={13} /> },
            { id: 'treemap', label: '仅热力图', icon: <LayoutGrid size={13} /> },
            { id: 'table', label: '仅排行表', icon: <Table2 size={13} /> },
          ]}
          value={leftMode}
          onChange={setLeftMode}
          ariaLabel="东财板块视图切换"
          layoutId="eastmoney-left-mode"
        />

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setFilterOpen((v) => !v)}
            aria-expanded={filterOpen}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold"
          >
            <Filter size={13} style={{ color: 'var(--accent)' }} />
            <span>筛选条件</span>
            {activeFilterCount > 0 && (
              <span
                className="px-1.5 py-0.5 rounded-full text-[11px] font-bold"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                {activeFilterCount}
              </span>
            )}
          </button>

          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={() => {
                onBoardSearchChange('');
                setClassFilter('all');
                setPctFilter('all');
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs"
              title="重置全部筛选"
            >
              <RotateCcw size={12} />
              <span>重置</span>
            </button>
          )}
        </div>
      </div>

      {/* Watermelon Filter Disclosure Drawer */}
      <AnimatePresence initial={false}>
        {filterOpen && (
          <motion.div
            initial={reducedMotion ? false : { opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={reducedMotion ? undefined : { opacity: 0, height: 0 }}
            transition={{ duration: reducedMotion ? 0 : 0.24, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="surface-2-card rounded-xl p-3 grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
              <label className="grid gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>代码 / 名称检索</span>
                <div className="relative flex items-center">
                  <Search
                    size={13}
                    className="absolute left-2.5 pointer-events-none"
                    style={{ color: 'var(--fg-muted)' }}
                  />
                  <input
                    type="search"
                    aria-label="筛选东财板块"
                    placeholder="如 BK0145.DC / 算力 / 半导体"
                    value={boardSearch}
                    onChange={(event) => onBoardSearchChange(event.target.value)}
                    className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs"
                  />
                </div>
              </label>

              <label className="grid gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>板块分类</span>
                <select
                  aria-label="筛选东财板块分类"
                  value={classFilter}
                  onChange={(e) => setClassFilter(e.target.value as ClassificationFilter)}
                  className="w-full px-2.5 py-1.5 rounded-lg border text-xs"
                >
                  <option value="all">全部板块（行业 + 概念）</option>
                  <option value="industry">仅行业板块</option>
                  <option value="concept">仅概念板块</option>
                </select>
              </label>

              <label className="grid gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>涨跌幅阈值</span>
                <select
                  aria-label="筛选涨跌幅阈值"
                  value={pctFilter}
                  onChange={(e) => setPctFilter(e.target.value as PctThreshold)}
                  className="w-full px-2.5 py-1.5 rounded-lg border text-xs"
                >
                  <option value="all">全部涨跌幅</option>
                  <option value="up1">强势上涨（≥ +1%）</option>
                  <option value="up3">大幅领涨（≥ +3%）</option>
                  <option value="down1">显著回落（≤ -1%）</option>
                </select>
              </label>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Inline quick search when filter drawer is collapsed */}
      {!filterOpen && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="relative flex items-center flex-1 min-w-[220px] max-w-sm">
            <Search
              size={13}
              className="absolute left-2.5 pointer-events-none"
              style={{ color: 'var(--fg-muted)' }}
            />
            <input
              type="search"
              aria-label="筛选东财板块"
              placeholder="快速搜索东财板块（如 BK0145.DC / 半导体）"
              value={boardSearch}
              onChange={(event) => onBoardSearchChange(event.target.value)}
              className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs"
            />
          </div>
          <span className="text-xs tabular" style={{ color: 'var(--fg-muted)' }}>
            匹配 <strong style={{ color: 'var(--fg-primary)' }}>{filteredRows.length.toLocaleString('zh-CN')}</strong> / 共 {rows.length.toLocaleString('zh-CN')} 个东财板块
          </span>
        </div>
      )}

      {/* Lazy-Loaded ECharts Treemap */}
      {(leftMode === 'both' || leftMode === 'treemap') && (
        <Suspense
          fallback={
            <div
              className="surface-2-card rounded-xl flex items-center justify-center text-xs"
              style={{ height: 310, color: 'var(--fg-muted)' }}
            >
              正在加载东财板块面积热力图…
            </div>
          }
        >
          <SectorTreemapPanel
            rows={filteredRows}
            selectedBoardCode={selectedBoard?.board_code ?? ''}
            onSelectBoard={handleSelectBoard}
          />
        </Suspense>
      )}

      {/* TanStack High-Density Sector Table */}
      {(leftMode === 'both' || leftMode === 'table') && (
        <div className="space-y-2 flex-1 min-h-0 flex flex-col">
          <div
            className="rounded-xl border overflow-auto"
            style={{
              borderColor: 'var(--border-subtle)',
              maxHeight: leftMode === 'table' ? 560 : 380,
              background: 'var(--surface-1)',
            }}
          >
            <table className="w-full border-collapse text-left text-xs">
              <thead
                className="sticky top-0 z-10"
                style={{
                  background: 'var(--surface-2-solid)',
                  borderBottom: '1px solid var(--border-subtle)',
                }}
              >
                {table.getHeaderGroups().map((headerGroup) => (
                  <tr key={headerGroup.id}>
                    {headerGroup.headers.map((header) => {
                      const canSort = header.column.getCanSort();
                      const sorted = header.column.getIsSorted();
                      return (
                        <th
                          key={header.id}
                          className="px-3 py-2 font-bold whitespace-nowrap select-none"
                          style={{
                            color: 'var(--fg-secondary)',
                            cursor: canSort ? 'pointer' : 'default',
                          }}
                          onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                        >
                          <span className="inline-flex items-center gap-1">
                            {flexRender(header.column.columnDef.header, header.getContext())}
                            {canSort &&
                              (sorted === 'asc' ? (
                                <ArrowUp size={12} style={{ color: 'var(--accent)' }} />
                              ) : sorted === 'desc' ? (
                                <ArrowDown size={12} style={{ color: 'var(--accent)' }} />
                              ) : (
                                <ArrowUpDown size={11} style={{ opacity: 0.45 }} />
                              ))}
                          </span>
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>
              <tbody>
                {table.getRowModel().rows.map((row) => {
                  const item = row.original;
                  const isSelected = selectedBoard?.board_code === item.board_code;
                  const rowKey = `${tradeDate}:${item.board_code}`;
                  const inlineMembers = boardMemberDetails[rowKey];
                  const isRowLoading = boardMemberLoading === rowKey;
                  return (
                    <React.Fragment key={row.id}>
                      <tr
                        onClick={() => {
                          handleSelectBoard(item);
                          row.toggleExpanded();
                        }}
                        className="cursor-pointer transition-colors"
                        style={{
                          background: isSelected ? 'var(--accent-soft)' : 'transparent',
                          borderBottom: '1px solid var(--border-subtle)',
                        }}
                      >
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="px-3 py-2 align-middle">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                      {row.getIsExpanded() && (
                        <tr
                          style={{
                            background: 'var(--surface-2)',
                            borderBottom: '1px solid var(--border-subtle)',
                          }}
                        >
                          <td colSpan={columns.length} className="px-3 py-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] mb-1.5" style={{ color: 'var(--fg-muted)' }}>
                              <span>
                                代表观测成员（{item.board_code} · 历史完整分母未知 · member_ranking_ready=False）
                              </span>
                              <span>目录涨跌 {formatPct(item.directory_pct_change)} · 发布版 {item.publication_id}</span>
                            </div>
                            {isRowLoading ? (
                              <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                                正在只读读取该板块已观测成员…
                              </div>
                            ) : inlineMembers?.length ? (
                              <div className="flex flex-wrap gap-1.5">
                                {inlineMembers.slice(0, 8).map((m) => {
                                  const mf = m.mainflow?.main_net_amount;
                                  return (
                                    <span
                                      key={m.symbol}
                                      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border text-[11px] font-mono tabular"
                                      style={{
                                        background: 'var(--surface-1-solid)',
                                        borderColor: 'var(--border-subtle)',
                                      }}
                                    >
                                      <strong>{m.name || m.symbol}</strong>
                                      <span style={{ color: 'var(--fg-muted)' }}>{m.symbol}</span>
                                      {mf != null && (
                                        <span style={{ color: mf >= 0 ? 'var(--up)' : 'var(--down)' }}>
                                          {mf >= 0 ? '+' : ''}
                                          {formatAmount(mf)}
                                        </span>
                                      )}
                                    </span>
                                  );
                                })}
                                {inlineMembers.length > 8 && (
                                  <span className="text-[11px] self-center" style={{ color: 'var(--fg-muted)' }}>
                                    +{inlineMembers.length - 8} 只见右侧明细栏
                                  </span>
                                )}
                              </div>
                            ) : (
                              <div className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                                当前日期暂无可展开的已观测成员样本。
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
                {!table.getRowModel().rows.length && (
                  <tr>
                    <td colSpan={columns.length} className="px-4 py-8 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
                      当前筛选条件下无匹配东财板块。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {filteredRows.length > visibleTableData.length && (
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="tabular" style={{ color: 'var(--fg-muted)' }}>
                当前显示前 {visibleTableData.length} / 共 {filteredRows.length} 个东财板块
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  className="px-3 py-1 rounded-lg border text-xs font-semibold"
                  onClick={() => onBoardDisplayLimitChange((n) => Math.min(filteredRows.length, n + 100))}
                >
                  加载更多 (+100)
                </button>
                <button
                  type="button"
                  className="px-3 py-1 rounded-lg border text-xs font-semibold"
                  onClick={() => onBoardDisplayLimitChange(() => filteredRows.length)}
                >
                  展开全部 ({filteredRows.length})
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );

  const rightPaneContent = (
    <MagicCard className="p-4 h-full flex flex-col justify-between gap-3 min-w-0">
      {selectedBoard ? (
        <>
          <div className="space-y-3">
            <div
              className="flex items-start justify-between gap-2 pb-3 border-b"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <div className="min-w-0">
                <span className="text-[11px] font-mono uppercase tracking-wide" style={{ color: 'var(--accent)' }}>
                  EASTMONEY BOARD DETAIL
                </span>
                <h3 className="text-base font-black m-0 mt-0.5 truncate" style={{ color: 'var(--fg-primary)' }}>
                  {selectedBoard.name || selectedBoard.board_code}
                </h3>
                <div className="text-xs font-mono tabular mt-0.5" style={{ color: 'var(--fg-muted)' }}>
                  {selectedBoard.board_code} · {selectedBoard.classification || '板块'} · {selectedBoard.trade_date} · pub {selectedBoard.publication_id}
                </div>
              </div>
              <div className="text-right shrink-0">
                <div
                  className="text-xl font-black font-mono tabular"
                  style={{
                    color:
                      selectedBoard.pct_change == null
                        ? 'var(--fg-muted)'
                        : selectedBoard.pct_change >= 0
                          ? 'var(--up)'
                          : 'var(--down)',
                  }}
                >
                  {formatPct(selectedBoard.pct_change)}
                </div>
                <div className="text-[11px] tabular" style={{ color: 'var(--fg-muted)' }}>
                  目录 {formatPct(selectedBoard.directory_pct_change)}
                </div>
              </div>
            </div>

            {/* 4-cell KPI summary */}
            <div className="grid grid-cols-2 gap-2 text-xs tabular">
              <div className="surface-2-card rounded-lg p-2.5">
                <div style={{ color: 'var(--fg-muted)' }}>板块成交额</div>
                <strong className="text-sm font-mono block mt-0.5">{formatAmount(selectedBoard.amount)}</strong>
              </div>
              <div className="surface-2-card rounded-lg p-2.5">
                <div style={{ color: 'var(--fg-muted)' }}>观测成员主力净额</div>
                <strong
                  className="text-sm font-mono block mt-0.5"
                  style={{
                    color:
                      selectedMainflowSum == null
                        ? 'var(--fg-muted)'
                        : selectedMainflowSum >= 0
                          ? 'var(--up)'
                          : 'var(--down)',
                  }}
                >
                  {selectedMainflowSum == null
                    ? isSelectedLoading
                      ? '读取中…'
                      : '—'
                    : `${selectedMainflowSum >= 0 ? '+' : ''}${formatAmount(selectedMainflowSum)}`}
                </strong>
              </div>
              <div className="surface-2-card rounded-lg p-2.5">
                <div style={{ color: 'var(--fg-muted)' }}>已观测 / 匹配日线</div>
                <strong className="text-sm font-mono block mt-0.5">
                  {selectedBoard.observed_member_count} / {selectedBoard.matched_member_count ?? sortedMembers.filter((m) => m.status === 'observed').length}
                </strong>
              </div>
              <div className="surface-2-card rounded-lg p-2.5">
                <div style={{ color: 'var(--fg-muted)' }}>历史完整分母</div>
                <strong className="text-sm font-mono block mt-0.5" style={{ color: 'var(--gold)' }}>
                  {selectedBoard.expected_member_count ?? 'NULL（未知）'}
                </strong>
              </div>
            </div>

            {/* ADR-02 Honesty Banner */}
            <div
              className="rounded-lg px-2.5 py-2 text-[11px] flex items-start gap-1.5 leading-relaxed"
              style={{
                background: 'var(--gold-bg)',
                color: 'var(--gold)',
              }}
            >
              <ShieldAlert size={14} className="shrink-0 mt-0.5" />
              <span>
                ADR-02 诚实口径：<code>expected_member_count=NULL</code>、<code>member_ranking_ready=False</code>，以下为「仅已观测成员统计」，不代表全体历史成分排名。
              </span>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <FluidTabs<'capital' | 'peer_comps'>
                size="sm"
                layoutId="eastmoney-right-pane-tab"
                ariaLabel="板块右侧成员视图切换"
                value={rightPaneTab}
                onChange={setRightPaneTab}
                options={[
                  { id: 'capital', label: '成员资金明细' },
                  { id: 'peer_comps', label: '同行估值与基本面对比' },
                ]}
              />
              <button
                type="button"
                className="quiet-button inline-flex items-center gap-1.5 text-xs"
                data-action="import-board-to-quant"
                onClick={async () => {
                  try {
                    const bName = selectedBoard.name || selectedBoard.board_code;
                    const created = await createQuantUniverse({
                      name: `${bName}（东财板块）`,
                      source_type: 'eastmoney_board',
                      board_code: selectedBoard.board_code,
                      entry_date: tradeDate || undefined,
                    });
                    toast.success(`已将东财板块「${bName}」导入量化工作坊股票池（${created.symbol_count ?? 0} 只）`);
                  } catch (err) {
                    toast.error(err instanceof Error ? err.message : '导入量化股票池失败');
                  }
                }}
              >
                <Cpu size={13} />
                <span>导入量化股票池</span>
              </button>
            </div>

            <ResearchActionBar
              compact
              payload={{
                kind: 'sector',
                title: `${selectedBoard.name || selectedBoard.board_code}（${selectedBoard.board_code}）`,
                sourceSurface: '市场发现 · 东财板块工作台',
                tradeDate,
                boardCode: selectedBoard.board_code,
                symbols: sortedMembers.slice(0, 12).map((m) => m.symbol),
                summary: `东财板块 ${selectedBoard.name || selectedBoard.board_code}，${tradeDate} 涨跌幅 ${formatPct(selectedBoard.pct_change)}，成交额 ${formatAmount(selectedBoard.amount)}，已观测成员 ${selectedBoard.observed_member_count} 只。`,
                facts: [
                  { label: '板块代码', value: selectedBoard.board_code },
                  { label: '涨跌幅', value: formatPct(selectedBoard.pct_change) },
                  { label: '板块成交额', value: formatAmount(selectedBoard.amount) },
                  { label: '观测成员主力净额', value: selectedMainflowSum != null ? formatAmount(selectedMainflowSum) : '—' },
                ],
                citations: [`QDC qdc_market.sqlite · pub ${selectedBoard.publication_id} · ADR-02 expected_member_count=NULL`],
              }}
            />

            {/* Observed Members Capital Table OR Peer Comps Matrix */}
            {rightPaneTab === 'peer_comps' ? (
              <Suspense
                fallback={
                  <div className="p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
                    正在按需加载同行估值与基本面对比表…
                  </div>
                }
              >
                <PeerCompsTable
                  boardCode={selectedBoard.board_code}
                  asOfDate={tradeDate}
                  compact
                />
              </Suspense>
            ) : (
            <div
              className="rounded-xl border overflow-auto"
              style={{
                borderColor: 'var(--border-subtle)',
                maxHeight: 420,
                background: 'var(--surface-1)',
              }}
            >
              {isSelectedLoading ? (
                <div className="p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
                  正在只读加载 {selectedBoard.board_code} 已观测成员行情与主力资金…
                </div>
              ) : sortedMembers.length > 0 ? (
                <table className="w-full border-collapse text-left text-xs tabular">
                  <thead
                    className="sticky top-0 z-10"
                    style={{
                      background: 'var(--surface-2-solid)',
                      borderBottom: '1px solid var(--border-subtle)',
                    }}
                  >
                    <tr>
                      <th className="px-2.5 py-2 font-bold">观测成员</th>
                      <th className="px-2.5 py-2 font-bold text-right">收盘</th>
                      <th className="px-2.5 py-2 font-bold text-right">成交额</th>
                      <th className="px-2.5 py-2 font-bold text-right">主力净额</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedMembers.slice(0, 60).map((member) => {
                      const mf = member.mainflow?.main_net_amount;
                      return (
                        <tr
                          key={`${member.symbol}-${member.trade_date}`}
                          style={{ borderBottom: '1px solid var(--border-subtle)' }}
                        >
                          <td className="px-2.5 py-1.5">
                            <div className="font-semibold truncate max-w-[120px]" style={{ color: 'var(--fg-primary)' }}>
                              {member.name || member.symbol}
                            </div>
                            <div className="text-[10px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                              {member.symbol}
                              {member.missing_fields.length > 0 ? ` · 缺 ${member.missing_fields.join('/')}` : ''}
                            </div>
                          </td>
                          <td className="px-2.5 py-1.5 text-right font-mono">
                            {member.daily?.close != null ? Number(member.daily.close).toFixed(2) : '—'}
                          </td>
                          <td className="px-2.5 py-1.5 text-right font-mono" style={{ color: 'var(--fg-secondary)' }}>
                            {formatAmount(member.daily?.amount)}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono font-bold"
                            style={{
                              color:
                                mf == null
                                  ? 'var(--fg-muted)'
                                  : mf >= 0
                                    ? 'var(--up)'
                                    : 'var(--down)',
                            }}
                          >
                            {mf == null ? '—' : `${mf >= 0 ? '+' : ''}${formatAmount(mf)}`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <div className="p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
                  点击左侧热力块或表格行按需加载已观测成员明细。
                </div>
              )}
            </div>
            )}
          </div>

          <div className="pt-2 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
            {onCreateCandidateFromBoards && (
              <div className="flex flex-wrap items-center justify-between gap-2">
                {onToggleCandidateBoard && (
                  <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={selectedForCandidate.includes(selectedBoard.board_code)}
                      disabled={
                        !selectedForCandidate.includes(selectedBoard.board_code) &&
                        selectedForCandidate.length >= 3
                      }
                      onChange={() => onToggleCandidateBoard(selectedBoard.board_code)}
                    />
                    <span>加入联合候选（已选 {selectedForCandidate.length}/3）</span>
                  </label>
                )}
                <button
                  type="button"
                  className="primary-button compact inline-flex items-center gap-1.5"
                  disabled={creatingCandidate}
                  onClick={() =>
                    onCreateCandidateFromBoards(
                      selectedForCandidate.length > 0
                        ? selectedForCandidate
                        : [selectedBoard.board_code],
                    )
                  }
                >
                  <Sparkles size={13} />
                  {creatingCandidate
                    ? '生成中…'
                    : selectedForCandidate.length > 1
                      ? `生成联合候选 (${selectedForCandidate.length})`
                      : '生成反向发现候选'}
                </button>
              </div>
            )}
            <div
              className="flex items-center justify-between text-[11px] font-mono"
              style={{ color: 'var(--fg-muted)' }}
            >
              <span>共加载 {sortedMembers.length} 条观测成员</span>
              <span>0 外部请求 · QDC 只读</span>
            </div>
          </div>
        </>
      ) : (
        <div className="p-6 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          请选择左侧东财板块查看已观测成员资金与异动明细。
        </div>
      )}
    </MagicCard>
  );

  if (!isDesktop) {
    return (
      <div className="space-y-4">
        {leftPaneContent}
        {rightPaneContent}
      </div>
    );
  }

  return (
    <Group
      orientation="horizontal"
      className="w-full items-stretch"
      id="eastmoney-sector-split-group"
    >
      <Panel defaultSize="62%" minSize="38%" id="eastmoney-sector-left">
        <div className="pr-1">{leftPaneContent}</div>
      </Panel>
      <Separator
        className="split-handle mx-1.5 flex items-center justify-center rounded-full"
        aria-label="左右拖动调整板块热力图与成员明细宽度"
        title="左右拖动调整分栏宽度"
      >
        <span className="split-bar" />
      </Separator>
      <Panel defaultSize="38%" minSize="26%" id="eastmoney-sector-right">
        <div className="pl-1 h-full">{rightPaneContent}</div>
      </Panel>
    </Group>
  );
}
