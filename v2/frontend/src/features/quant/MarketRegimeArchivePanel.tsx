import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  CalendarPlus,
  Play,
  RefreshCw,
  Save,
  Trash2,
  Trophy,
} from 'lucide-react';
import {
  deleteQuantCustomRegime,
  fetchQuantRegimeArchive,
  fetchQuantRegimeLeaderboard,
  upsertQuantCustomRegime,
  type QuantRegimeArchiveItem,
  type QuantRegimeLeaderboardRow,
} from '../../api/quant';
import { toast } from '../../components/ui';
import { useRequestGuard } from './useLatestAsync';

type SortKey =
  | 'sharpe'
  | 'strategy_return'
  | 'excess_return'
  | 'annual_return'
  | 'max_drawdown'
  | 'drawdown_ratio'
  | 'calmar';

interface MarketRegimeArchivePanelProps {
  initialRegimeId?: string | null;
  onTargetBacktest: (startDate: string, endDate: string, regimeName: string) => void;
  onOpenRunDetail: (runId: string, strategyId: string) => void;
  onArchiveMutated?: () => void;
}

function fmtPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v * 100).toFixed(digits)}%`;
}

function fmtSignedPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${v > 0 ? '+' : ''}${(v * 100).toFixed(digits)}%`;
}

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return v.toFixed(digits);
}

function fmtYiYuan(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—';
  return `${(v / 1e8).toFixed(0)} 亿`;
}

function retColor(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'var(--fg-muted)';
  if (v > 0.0001) return '#ef4444';
  if (v < -0.0001) return '#10b981';
  return 'var(--fg-secondary)';
}

const GRADE_META: Record<
  QuantRegimeLeaderboardRow['grade'],
  { label: string; bg: string; color: string }
> = {
  excel: { label: '🏆 优异', bg: 'rgba(16,185,129,0.14)', color: '#10b981' },
  pass: { label: '✓ 过关', bg: 'rgba(59,130,246,0.12)', color: '#3b82f6' },
  weak: { label: '△ 偏弱', bg: 'rgba(245,158,11,0.14)', color: '#d97706' },
  fail: { label: '✕ 雷区', bg: 'rgba(239,68,68,0.14)', color: '#ef4444' },
};

const ROLE_BADGE: Record<string, string> = {
  core: '🛡️ 核心',
  satellite: '🎯 卫星',
  hedge: '🧯 防盾',
  observe: '🔍 观察',
};

export const MarketRegimeArchivePanel: React.FC<MarketRegimeArchivePanelProps> = ({
  initialRegimeId,
  onTargetBacktest,
  onOpenRunDetail,
  onArchiveMutated,
}) => {
  const [items, setItems] = useState<QuantRegimeArchiveItem[]>([]);
  const [loadingArchive, setLoadingArchive] = useState(false);
  const [selectedId, setSelectedId] = useState<string>(initialRegimeId || 'R02_2018_tradewar_bear');
  const [noteDraft, setNoteDraft] = useState<string>('');
  const [savingNote, setSavingNote] = useState(false);

  // Leaderboard state
  const [sortBy, setSortBy] = useState<SortKey>('sharpe');
  const [lbRows, setLbRows] = useState<QuantRegimeLeaderboardRow[]>([]);
  const [lbTotal, setLbTotal] = useState(0);
  const [loadingLb, setLoadingLb] = useState(false);

  // New custom regime form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newName, setNewName] = useState('');
  const [newStart, setNewStart] = useState('2025-01-02');
  const [newEnd, setNewEnd] = useState('2025-06-30');
  const [newSummary, setNewSummary] = useState('');
  const [newNote, setNewNote] = useState('');
  const [creating, setCreating] = useState(false);
  const archiveGuard = useRequestGuard();
  const lbGuard = useRequestGuard();

  const loadArchive = useCallback(async () => {
    const token = archiveGuard.nextToken();
    setLoadingArchive(true);
    try {
      const res = await fetchQuantRegimeArchive(true);
      if (!archiveGuard.isCurrent(token)) return;
      setItems(res.items);
      setSelectedId((prev) => {
        if (prev && res.items.some((x) => x.regime_id === prev)) return prev;
        return res.items[0]?.regime_id ?? '';
      });
    } catch (err) {
      if (!archiveGuard.isCurrent(token)) return;
      toast.error(err instanceof Error ? err.message : '加载 A 股历史剧本库失败');
    } finally {
      if (archiveGuard.isCurrent(token)) setLoadingArchive(false);
    }
  }, [archiveGuard]);

  useEffect(() => {
    void loadArchive();
  }, [loadArchive]);

  useEffect(() => {
    if (initialRegimeId) {
      setSelectedId(initialRegimeId);
    }
  }, [initialRegimeId]);

  const selected = items.find((x) => x.regime_id === selectedId) ?? items[0] ?? null;

  useEffect(() => {
    setNoteDraft(selected?.user_note ?? '');
  }, [selected?.regime_id, selected?.user_note]);

  const loadLeaderboard = useCallback(
    async (rid: string, sort: SortKey) => {
      if (!rid) return;
      const token = lbGuard.nextToken();
      setLoadingLb(true);
      try {
        const res = await fetchQuantRegimeLeaderboard(rid, { sort_by: sort, limit: 50 });
        if (!lbGuard.isCurrent(token)) return;
        setLbRows(res.items);
        setLbTotal(res.total_matched);
      } catch (err) {
        if (!lbGuard.isCurrent(token)) return;
        toast.error(err instanceof Error ? err.message : '加载剧本选将榜失败');
        setLbRows([]);
        setLbTotal(0);
      } finally {
        if (lbGuard.isCurrent(token)) setLoadingLb(false);
      }
    },
    [lbGuard],
  );

  useEffect(() => {
    if (selected?.regime_id) {
      void loadLeaderboard(selected.regime_id, sortBy);
    }
  }, [selected?.regime_id, sortBy, loadLeaderboard]);

  const handleSaveNote = async () => {
    if (!selected) return;
    setSavingNote(true);
    try {
      const res = await upsertQuantCustomRegime({
        regime_id: selected.regime_id,
        user_note: noteDraft,
      });
      setItems((prev) =>
        prev.map((x) => (x.regime_id === selected.regime_id ? res.regime : x)),
      );
      toast.success('复盘学习笔记已保存');
      onArchiveMutated?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '保存复盘笔记失败');
    } finally {
      setSavingNote(false);
    }
  };

  const handleCreateCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newStart || !newEnd) {
      toast.error('请填写自定义区间名称与起止日期');
      return;
    }
    setCreating(true);
    try {
      const res = await upsertQuantCustomRegime({
        name: newName.trim(),
        start_date: newStart,
        end_date: newEnd,
        macro_policy_summary: newSummary.trim(),
        user_note: newNote.trim(),
      });
      toast.success(`已创建自定义区间：${res.regime.name}`);
      setNewName('');
      setNewSummary('');
      setNewNote('');
      setShowCreateForm(false);
      await loadArchive();
      setSelectedId(res.regime.regime_id);
      onArchiveMutated?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '创建自定义区间失败');
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteCustom = async (rid: string, name: string) => {
    try {
      await deleteQuantCustomRegime(rid);
      toast.success(`已删除自定义区间：${name}`);
      await loadArchive();
      onArchiveMutated?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '删除失败');
    }
  };

  const mainCycles = items.filter((x) => x.kind === 'main_cycle');
  const stressWindows = items.filter((x) => x.kind === 'stress_window');
  const customRegimes = items.filter((x) => x.kind === 'custom');
  const fp = selected?.fingerprint;

  return (
    <div
      className="sp-workbench-split"
      style={{ '--sp-rail-w': '340px' } as React.CSSProperties}
      data-testid="quant-regime-archive-panel"
    >
      {/* Left Rail: Canonical Regimes + Stress Windows + Custom Regimes */}
      <aside
        className="quant-section-card quant-rail-card sp-sticky-rail"
        data-testid="quant-regime-archive-rail"
      >
        <div className="quant-card-header" style={{ marginBottom: 6 }}>
          <div className="quant-card-title" style={{ fontSize: 14 }}>
            <BookOpen size={15} />
            <span>A 股历史剧本档案馆</span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              className="quant-btn quant-btn-primary"
              onClick={() => setShowCreateForm((v) => !v)}
              data-testid="quant-regime-toggle-create-btn"
            >
              <CalendarPlus size={12} />
              <span>新建区间</span>
            </button>
            <button
              type="button"
              className="quant-btn"
              onClick={() => void loadArchive()}
              disabled={loadingArchive}
              title="刷新剧本库"
            >
              <RefreshCw size={12} />
            </button>
          </div>
        </div>

        {showCreateForm && (
          <form
            onSubmit={(e) => void handleCreateCustom(e)}
            className="rounded-lg border p-2.5 mb-2 space-y-2"
            style={{
              borderColor: 'var(--border-subtle)',
              background: 'var(--bg-subtle, rgba(59,130,246,0.06))',
            }}
            data-testid="quant-regime-create-form"
          >
            <div className="text-xs font-semibold">+ 新建自定义关注区间</div>
            <input
              type="text"
              className="quant-input"
              placeholder="区间名称（如 2025 AI 算力主升）"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              data-testid="quant-regime-new-name"
            />
            <div className="quant-rail-row-2">
              <input
                type="date"
                className="quant-input"
                value={newStart}
                onChange={(e) => setNewStart(e.target.value)}
                data-testid="quant-regime-new-start"
              />
              <input
                type="date"
                className="quant-input"
                value={newEnd}
                onChange={(e) => setNewEnd(e.target.value)}
                data-testid="quant-regime-new-end"
              />
            </div>
            <input
              type="text"
              className="quant-input"
              placeholder="宏观/政策背景（可选）"
              value={newSummary}
              onChange={(e) => setNewSummary(e.target.value)}
            />
            <textarea
              className="quant-input"
              rows={2}
              placeholder="复盘学习笔记（可选）"
              value={newNote}
              onChange={(e) => setNewNote(e.target.value)}
              data-testid="quant-regime-new-note"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="quant-btn"
                onClick={() => setShowCreateForm(false)}
              >
                取消
              </button>
              <button
                type="submit"
                className="quant-btn quant-btn-primary"
                disabled={creating}
                data-testid="quant-regime-create-submit"
              >
                {creating ? '保存中…' : '保存区间'}
              </button>
            </div>
          </form>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: '72vh', overflowY: 'auto' }}>
          {/* Group 1: 9 Main Cycles */}
          <div>
            <div className="text-[11px] font-semibold mb-1.5" style={{ color: 'var(--fg-muted)' }}>
              九段连续主周期剧本（{mainCycles.length}）
            </div>
            <div className="space-y-1">
              {mainCycles.map((r) => {
                const active = selected?.regime_id === r.regime_id;
                return (
                  <button
                    key={r.regime_id}
                    type="button"
                    onClick={() => setSelectedId(r.regime_id)}
                    className="w-full rounded-lg border px-2.5 py-2 text-left transition-colors"
                    style={{
                      borderColor: active ? '#3b82f6' : 'var(--border-subtle)',
                      background: active ? 'rgba(59,130,246,0.12)' : 'transparent',
                    }}
                    data-testid={`quant-regime-item-${r.regime_id}`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs font-semibold">
                      <span className="truncate">{r.name}</span>
                      {r.fingerprint?.ret_300 !== undefined && (
                        <span
                          className="tabular-nums shrink-0 text-[11px]"
                          style={{ color: retColor(r.fingerprint.ret_300) }}
                        >
                          300 {fmtSignedPct(r.fingerprint.ret_300, 0)}
                        </span>
                      )}
                    </div>
                    <div className="text-[10.5px] mt-0.5 flex items-center justify-between" style={{ color: 'var(--fg-muted)' }}>
                      <span>{r.start_date} ~ {r.end_date}</span>
                      {r.user_note && <span>📝 有笔记</span>}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Group 2: 3 Stress Windows */}
          <div>
            <div className="text-[11px] font-semibold mb-1.5" style={{ color: '#d97706' }}>
              极端压力 / 脉冲测试窗（{stressWindows.length}）
            </div>
            <div className="space-y-1">
              {stressWindows.map((r) => {
                const active = selected?.regime_id === r.regime_id;
                return (
                  <button
                    key={r.regime_id}
                    type="button"
                    onClick={() => setSelectedId(r.regime_id)}
                    className="w-full rounded-lg border px-2.5 py-2 text-left transition-colors"
                    style={{
                      borderColor: active ? '#f59e0b' : 'var(--border-subtle)',
                      background: active ? 'rgba(245,158,11,0.12)' : 'transparent',
                    }}
                    data-testid={`quant-regime-item-${r.regime_id}`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs font-semibold">
                      <span className="truncate">{r.name}</span>
                      {r.fingerprint?.ret_1000 !== undefined && (
                        <span
                          className="tabular-nums shrink-0 text-[11px]"
                          style={{ color: retColor(r.fingerprint.ret_1000) }}
                        >
                          1000 {fmtSignedPct(r.fingerprint.ret_1000, 0)}
                        </span>
                      )}
                    </div>
                    <div className="text-[10.5px] mt-0.5 flex items-center justify-between" style={{ color: 'var(--fg-muted)' }}>
                      <span>{r.start_date} ~ {r.end_date}</span>
                      {r.user_note && <span>📝 有笔记</span>}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Group 3: Custom Regimes */}
          <div>
            <div className="text-[11px] font-semibold mb-1.5" style={{ color: 'var(--fg-muted)' }}>
              我的自定义关注区间（{customRegimes.length}）
            </div>
            {customRegimes.length === 0 ? (
              <div className="text-[11px] px-1" style={{ color: 'var(--fg-muted)' }}>
                暂无自定义区间，可点击右上角「新建区间」沉淀专属复盘窗口
              </div>
            ) : (
              <div className="space-y-1">
                {customRegimes.map((r) => {
                  const active = selected?.regime_id === r.regime_id;
                  return (
                    <div
                      key={r.regime_id}
                      className="flex items-center gap-1 rounded-lg border px-2 py-1.5"
                      style={{
                        borderColor: active ? '#8b5cf6' : 'var(--border-subtle)',
                        background: active ? 'rgba(139,92,246,0.12)' : 'transparent',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => setSelectedId(r.regime_id)}
                        className="flex-1 text-left min-w-0"
                        data-testid={`quant-regime-item-${r.regime_id}`}
                      >
                        <div className="text-xs font-semibold truncate">{r.name}</div>
                        <div className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                          {r.start_date} ~ {r.end_date}
                        </div>
                      </button>
                      <button
                        type="button"
                        className="quant-btn"
                        onClick={() => void handleDeleteCustom(r.regime_id, r.name)}
                        title="删除自定义区间"
                        data-testid={`quant-regime-delete-${r.regime_id}`}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Right Main Area: Fingerprint + Study Notes + Reverse Leaderboard */}
      <div className="sp-bento-12" data-testid="quant-regime-detail-canvas">
        {selected && (
          <>
            {/* Top Card: Objective QDC Fingerprint + Policy Context + User Study Note + Targeted Backtest CTA */}
            <div className="quant-section-card sp-col-12" data-testid="quant-regime-fingerprint-card">
              <div className="quant-card-header" style={{ marginBottom: 10 }}>
                <div>
                  <div className="quant-card-title" style={{ fontSize: 15 }}>
                    <span>{selected.name}</span>
                    <span className="quant-badge" style={{ marginLeft: 6, fontSize: 11 }}>
                      {selected.start_date} ~ {selected.end_date}
                      {fp?.trading_days ? ` (${fp.trading_days} 交易日)` : ''}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 mt-1.5">
                    {selected.style_tags.map((tag) => (
                      <span key={tag} className="quant-chip" style={{ fontSize: 11 }}>
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
                <button
                  type="button"
                  className="quant-btn quant-btn-primary"
                  onClick={() => onTargetBacktest(selected.start_date, selected.end_date, selected.name)}
                  data-testid="quant-regime-target-backtest-btn"
                >
                  <Play size={13} />
                  <span>用此区间定向回测</span>
                </button>
              </div>

              {selected.macro_policy_summary && (
                <p className="text-xs mb-3 leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {selected.macro_policy_summary}
                </p>
              )}

              {/* 4 Broad Index Fingerprint KPIs */}
              <div className="quant-kpi-grid" style={{ marginBottom: 12 }} data-testid="quant-regime-fp-grid">
                {(
                  [
                    { label: '沪深300 (大盘)', ret: fp?.ret_300, dd: fp?.dd_300 },
                    { label: '中证500 (中盘)', ret: fp?.ret_500, dd: fp?.dd_500 },
                    { label: '中证1000 (小盘)', ret: fp?.ret_1000, dd: fp?.dd_1000 },
                    { label: '创业板指 (成长)', ret: fp?.ret_cyb, dd: fp?.dd_cyb },
                  ] as const
                ).map((idx) => (
                  <div key={idx.label} className="quant-kpi-card">
                    <span className="quant-kpi-label">{idx.label}</span>
                    <strong className="tabular-nums" style={{ color: retColor(idx.ret) }}>
                      {fmtSignedPct(idx.ret, 1)}
                    </strong>
                    <small style={{ color: 'var(--fg-muted)' }}>
                      最大回撤 {fmtPct(idx.dd, 1)}
                    </small>
                  </div>
                ))}
                <div className="quant-kpi-card">
                  <span className="quant-kpi-label">大小盘差 (1000-300) / 300 波动</span>
                  <strong className="tabular-nums" style={{ color: retColor(fp?.small_minus_large) }}>
                    {fmtSignedPct(fp?.small_minus_large, 1)}
                  </strong>
                  <small style={{ color: 'var(--fg-muted)' }}>
                    波动 {fmtPct(fp?.hs300_volatility_annual, 1)} · 均额 {fmtYiYuan(fp?.hs300_avg_daily_amount_yuan)}
                  </small>
                </div>
              </div>

              {/* Editable User Study Note */}
              <div
                className="rounded-lg border p-2.5"
                style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-subtle, rgba(148,163,184,0.04))' }}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-semibold">📝 我的复盘学习笔记（持久化保存，零数据库迁移）</span>
                  <button
                    type="button"
                    className="quant-btn quant-btn-primary"
                    onClick={() => void handleSaveNote()}
                    disabled={savingNote}
                    data-testid="quant-regime-save-note-btn"
                  >
                    <Save size={12} />
                    <span>{savingNote ? '保存中…' : '保存笔记'}</span>
                  </button>
                </div>
                <textarea
                  className="quant-input w-full"
                  rows={2}
                  placeholder="记录本段 A 股历史行情下的主导逻辑、策略踩坑教训或风控心得…"
                  value={noteDraft}
                  onChange={(e) => setNoteDraft(e.target.value)}
                  data-testid="quant-regime-note-input"
                />
              </div>
            </div>

            {/* Bottom Card: Reverse Strategy Leaderboard */}
            <div className="quant-section-card sp-col-12" data-testid="quant-regime-leaderboard-card">
              <div className="quant-card-header" style={{ marginBottom: 10 }}>
                <div className="quant-card-title" style={{ fontSize: 14 }}>
                  <Trophy size={15} />
                  <span>反向「剧本选将」· 全库已测策略实战排行榜（匹配 {lbTotal} 条策略）</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>排序：</span>
                  <select
                    className="quant-select"
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value as SortKey)}
                    style={{ width: 'auto', minWidth: 140 }}
                    data-testid="quant-regime-lb-sort-select"
                  >
                    <option value="sharpe">区间夏普（从高到低）</option>
                    <option value="strategy_return">区间收益（从高到低）</option>
                    <option value="excess_return">相对超额（从高到低）</option>
                    <option value="max_drawdown">最大回撤（从浅到深）</option>
                    <option value="drawdown_ratio">回撤压降比（越小越优）</option>
                    <option value="calmar">卡尔玛比率（从高到低）</option>
                  </select>
                </div>
              </div>

              {loadingLb ? (
                <div className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
                  正在扫描全库策略在「{selected.name}」的实战表现…
                </div>
              ) : lbRows.length === 0 ? (
                <div className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
                  当前暂无覆盖该区间的已完成回测记录；可点击右上角「用此区间定向回测」跑出首条基准成绩。
                </div>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table className="quant-table" data-testid="quant-regime-leaderboard-table">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>策略名称 / 角色</th>
                        <th>通关等级</th>
                        <th>区间收益</th>
                        <th>同期基准</th>
                        <th>超额收益</th>
                        <th>区间夏普</th>
                        <th>最大回撤</th>
                        <th>回撤比</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lbRows.map((row) => {
                        const gm = GRADE_META[row.grade] ?? GRADE_META.weak;
                        return (
                          <tr
                            key={`${row.strategy_id}:${row.run_id}`}
                            data-testid={`quant-regime-lb-row-${row.strategy_id}`}
                          >
                            <td className="tabular-nums font-bold">{row.rank}</td>
                            <td>
                              <div className="font-semibold text-xs">{row.strategy_name}</div>
                              <div className="text-[10.5px] flex items-center gap-1.5" style={{ color: 'var(--fg-muted)' }}>
                                <span>{row.strategy_id}</span>
                                {row.strategy_role && ROLE_BADGE[row.strategy_role] && (
                                  <span className="quant-chip" style={{ fontSize: 10 }}>
                                    {ROLE_BADGE[row.strategy_role]}
                                  </span>
                                )}
                              </div>
                            </td>
                            <td>
                              <span
                                className="rounded px-2 py-0.5 text-[11px] font-bold"
                                style={{ background: gm.bg, color: gm.color }}
                              >
                                {gm.label}
                              </span>
                            </td>
                            <td className="tabular-nums font-semibold" style={{ color: retColor(row.strategy_return) }}>
                              {fmtSignedPct(row.strategy_return, 1)}
                            </td>
                            <td className="tabular-nums" style={{ color: 'var(--fg-muted)' }}>
                              {fmtSignedPct(row.benchmark_return, 1)}
                            </td>
                            <td className="tabular-nums font-semibold" style={{ color: retColor(row.excess_return) }}>
                              {fmtSignedPct(row.excess_return, 1)}
                            </td>
                            <td className="tabular-nums">{fmtNum(row.sharpe, 2)}</td>
                            <td className="tabular-nums" style={{ color: '#10b981' }}>
                              {fmtPct(row.max_drawdown, 1)}
                            </td>
                            <td className="tabular-nums">
                              {row.drawdown_ratio !== null ? `${row.drawdown_ratio.toFixed(2)}×` : '—'}
                            </td>
                            <td>
                              <button
                                type="button"
                                className="quant-btn"
                                onClick={() => onOpenRunDetail(row.run_id, row.strategy_id)}
                                data-testid={`quant-regime-lb-open-${row.strategy_id}`}
                              >
                                查看体检
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
