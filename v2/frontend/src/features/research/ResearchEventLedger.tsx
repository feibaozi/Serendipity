import { lazy, Suspense, useMemo, useState } from 'react';
import {
  CalendarClock,
  CheckCircle2,
  Eye,
  PlusCircle,
  RefreshCw,
  Search,
} from 'lucide-react';
import {
  quickCreateResearchEvent,
  type ChainOpportunity,
  type DomainListItem,
  type ResearchComparisonData,
  type ResearchComparisonMatrixData,
  type ResearchDomainComparisonData,
  type ResearchEventAiReport,
  type ResearchEventComparisonData,
  type ResearchEventDetail,
  type ResearchEventExplanation,
  type ResearchEventSummary,
  type ResearchObservationPointsData,
  type ResearchRecognitionComparisonData,
  type ResearchReviewSummary,
  type ResearchSampleReadiness,
  type ResearchSimilarCasesData,
  type ResearchStabilitySummary,
} from '../../api/client';
import { toast } from '../../components/ui';
import type { ResearchFilterState } from '../shell/navigation';
import { ResearchEventDrawer } from './ResearchEventDrawer';
import { formatReturnPct, researchSourceBadge, returnColor } from './researchFormatters';
import type { StockResearchContext } from './useStockResearchState';

const ResearchDeepDiagnostics = lazy(() => import('./ResearchDeepDiagnostics'));

export type ResearchSettlementBatchProgress = {
  total: number;
  completed: number;
  settled: number;
  stillIncomplete: number;
  failed: number;
  activeEventId: string | null;
  running: boolean;
};

export interface ResearchEventLedgerProps {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  readiness?: ResearchSampleReadiness | null;
  readinessLoading?: boolean;
  readinessError?: string | null;
  onRefreshReadiness?: () => void;
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  similarCases?: ResearchSimilarCasesData | null;
  observationPoints?: ResearchObservationPointsData | null;
  filters: ResearchFilterState;
  chainNodes?: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  selectedEventId: string;
  detail: ResearchEventDetail | null;
  explanation: ResearchEventExplanation | null;
  explanationLoading: boolean;
  explanationError: string | null;
  reviewSummary: ResearchReviewSummary | null;
  aiReport: ResearchEventAiReport | null;
  aiReportLoading: boolean;
  aiReportError: string | null;
  aiReportGenerating: boolean;
  onGenerateAiReport: (confirmPaidLlm: boolean) => void;
  aiReportFeedbackSaving: boolean;
  aiReportFeedbackError: string | null;
  onSubmitAiReportFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
  loading: boolean;
  error: string | null;
  onSelect: (eventId: string) => void;
  onRefresh: () => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onSettle: (eventId: string) => void;
  onBatchSettle?: (eventIds: string[]) => void;
  batchSettlementProgress?: ResearchSettlementBatchProgress | null;
  settlementLoading: boolean;
  settlementError: string | null;
  defaultDiagnosticsOpenIds?: string[];
}

export function ResearchEventLedger({
  events,
  domains,
  readiness,
  readinessLoading,
  readinessError,
  onRefreshReadiness,
  comparison,
  domainComparison,
  recognitionComparison,
  matrix,
  eventComparison,
  stability,
  similarCases,
  observationPoints,
  filters,
  chainNodes,
  onChangeFilters,
  selectedEventId,
  detail,
  explanation,
  explanationLoading,
  explanationError,
  reviewSummary,
  aiReport,
  aiReportLoading,
  aiReportError,
  aiReportGenerating,
  onGenerateAiReport,
  aiReportFeedbackSaving,
  aiReportFeedbackError,
  onSubmitAiReportFeedback,
  loading,
  error,
  onSelect,
  onRefresh,
  onPickStock,
  onSettle,
  onBatchSettle,
  batchSettlementProgress,
  settlementLoading,
  settlementError,
  defaultDiagnosticsOpenIds = [],
}: ResearchEventLedgerProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [searchText, setSearchText] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'settled' | 'pending'>('all');

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newSymbolsText, setNewSymbolsText] = useState('');
  const [newNote, setNewNote] = useState('');
  const [newDomainId, setNewDomainId] = useState('');
  const [newEntryDate, setNewEntryDate] = useState('');
  const [creating, setCreating] = useState(false);

  const enrichedEvents = useMemo(() => {
    return events.map((ev) => {
      const meta = (ev.metadata ?? {}) as Record<string, unknown>;
      const title = String(meta.title || meta.theme_name || ev.theme_id || ev.research_event_id);
      const sourceSurface = typeof meta.source_surface === 'string' ? meta.source_surface : undefined;
      const settlementStatus = String(
        meta.settlement_status || ev.review_summary?.status || 'pending',
      );
      const isSettled = settlementStatus === 'settled';
      return { ev, meta, title, sourceSurface, settlementStatus, isSettled };
    });
  }, [events]);

  const filteredEvents = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return enrichedEvents.filter((row) => {
      if (statusFilter === 'settled' && !row.isSettled) return false;
      if (statusFilter === 'pending' && row.isSettled) return false;
      if (!q) return true;
      return (
        row.title.toLowerCase().includes(q) ||
        row.ev.research_event_id.toLowerCase().includes(q) ||
        String(row.ev.domain_id || '').toLowerCase().includes(q) ||
        String(row.ev.user_note || '').toLowerCase().includes(q)
      );
    });
  }, [enrichedEvents, searchText, statusFilter]);

  const settledCount = enrichedEvents.filter((r) => r.isSettled).length;
  const pendingIds = enrichedEvents.filter((r) => !r.isSettled).map((r) => r.ev.research_event_id);

  async function handleQuickCreate(e: React.FormEvent) {
    e.preventDefault();
    if (creating) return;
    const symbols = newSymbolsText
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!newTitle.trim() || !symbols.length) {
      toast.info('请填写假设标题并输入至少 1 只 A 股代码');
      return;
    }
    setCreating(true);
    try {
      const res = await quickCreateResearchEvent({
        title: newTitle.trim(),
        symbols,
        hypothesis_note: newNote.trim(),
        source_surface: 'manual',
        domain_id: newDomainId.trim() || null,
        entry_date: newEntryDate.trim() || null,
      });
      if (!res.ok || !res.data) {
        throw new Error(res.error || '新建研究假设失败');
      }
      const eid = res.data.event.research_event_id;
      toast.success(
        res.data.already_exists
          ? `同条件研究假设已存在（${eid}）`
          : `已新建研究假设「${newTitle.trim()}」（0 LLM）`,
      );
      setCreateOpen(false);
      setNewTitle('');
      setNewSymbolsText('');
      setNewNote('');
      onRefresh();
      onSelect(eid);
      setDrawerOpen(true);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '新建研究假设失败');
    } finally {
      setCreating(false);
    }
  }

  return (
    <section className="space-y-4" data-panel="research-event-ledger">
      {/* First-Screen Clean Hypothesis Ledger Card */}
      <article className="panel space-y-3">
        <div className="panel-title split">
          <span className="inline-flex items-center gap-2">
            <CalendarClock size={18} />
            <h2>投资假设验证账本（T+5 / T+10 / T+20）</h2>
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="quiet-button"
              data-action="open-quick-create-hypothesis"
              onClick={() => setCreateOpen((prev) => !prev)}
              style={{ background: 'var(--accent)', color: '#ffffff', borderColor: 'var(--accent)' }}
            >
              <PlusCircle size={14} />
              <span>+ 新建研究假设</span>
            </button>
            {onBatchSettle && pendingIds.length > 0 && (
              <button
                type="button"
                className="quiet-button"
                data-action="batch-settle-hypotheses"
                disabled={settlementLoading || Boolean(batchSettlementProgress?.running)}
                onClick={() => onBatchSettle(pendingIds.slice(0, 20))}
              >
                <RefreshCw size={14} className={batchSettlementProgress?.running ? 'animate-spin' : ''} />
                <span>
                  {batchSettlementProgress?.running
                    ? `批量结算 ${batchSettlementProgress.completed}/${batchSettlementProgress.total}`
                    : `批量结算待验证 (${pendingIds.length})`}
                </span>
              </button>
            )}
            <button type="button" className="quiet-button" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
              <span>刷新</span>
            </button>
          </div>
        </div>

        {/* Summary KPI Strip & Search Filters */}
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3 tabular" style={{ color: 'var(--fg-secondary)' }}>
            <span>累计假设 <strong style={{ color: 'var(--fg-primary)' }}>{events.length}</strong> 笔</span>
            <span>已完成结算 <strong style={{ color: 'var(--up)' }}>{settledCount}</strong> 笔</span>
            <span>待验证 <strong style={{ color: 'var(--gold)' }}>{pendingIds.length}</strong> 笔</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative inline-flex items-center">
              <Search size={13} className="absolute left-2.5" style={{ color: 'var(--fg-muted)' }} />
              <input
                type="text"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="筛选标题 / 领域 / ID…"
                className="rounded-lg border pl-7 pr-2.5 py-1 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'settled' | 'pending')}
              className="rounded-lg border px-2 py-1 text-xs"
            >
              <option value="all">全部状态</option>
              <option value="pending">待结算</option>
              <option value="settled">已结算</option>
            </select>
          </div>
        </div>

        {/* Inline Quick-Create Modal Form */}
        {createOpen && (
          <form
            onSubmit={(ev) => void handleQuickCreate(ev)}
            data-panel="research-quick-create-form"
            className="rounded-xl border p-3.5 space-y-3 text-xs"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex items-center justify-between">
              <strong style={{ color: 'var(--fg-primary)' }}>
                新建研究假设（0 LLM · 基准价只读自 qdc_market.sqlite，建档后即可 T+5/10/20 结算）
              </strong>
              <button type="button" className="quiet-button" onClick={() => setCreateOpen(false)}>
                取消
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
              <label className="flex flex-col gap-1 lg:col-span-2">
                <span style={{ color: 'var(--fg-muted)' }}>假设标题 *</span>
                <input
                  type="text"
                  required
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="如：国产算力龙头业绩兑现跟踪"
                  className="rounded-lg border px-2.5 py-1.5"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>标的列表（逗号分隔）*</span>
                <input
                  type="text"
                  required
                  value={newSymbolsText}
                  onChange={(e) => setNewSymbolsText(e.target.value)}
                  placeholder="如 688256,600519"
                  className="rounded-lg border px-2.5 py-1.5"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>入场基准日（留空取最新交易日）</span>
                <input
                  type="date"
                  value={newEntryDate}
                  onChange={(e) => setNewEntryDate(e.target.value)}
                  className="rounded-lg border px-2.5 py-1.5"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>所属领域（可选）</span>
                <select
                  value={newDomainId}
                  onChange={(e) => setNewDomainId(e.target.value)}
                  className="rounded-lg border px-2.5 py-1.5"
                >
                  <option value="">不限领域</option>
                  {domains.map((d) => (
                    <option key={d.domain_id} value={d.domain_id}>
                      {d.name || d.domain_id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 lg:col-span-3">
                <span style={{ color: 'var(--fg-muted)' }}>研究逻辑与证伪条件（可选）</span>
                <input
                  type="text"
                  value={newNote}
                  onChange={(e) => setNewNote(e.target.value)}
                  placeholder="记录核心驱动逻辑与后续观察点…"
                  className="rounded-lg border px-2.5 py-1.5"
                />
              </label>
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                className="quiet-button"
                data-action="submit-quick-create-hypothesis"
                disabled={creating}
                style={{ background: 'var(--accent)', color: '#ffffff', borderColor: 'var(--accent)' }}
              >
                <CheckCircle2 size={14} />
                <span>{creating ? '保存中…' : '确认建档'}</span>
              </button>
            </div>
          </form>
        )}

        {error && <p className="quality-error text-xs m-0">{error}</p>}
        {settlementError && <p className="quality-error text-xs m-0">{settlementError}</p>}

        {/* Clean Ledger List */}
        {filteredEvents.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                  <th className="text-left py-2 pr-2">假设标题 / 来源</th>
                  <th className="text-left py-2 pr-2">入场日</th>
                  <th className="text-right py-2 pr-2">标的数</th>
                  <th className="text-left py-2 pr-2">结算进度</th>
                  <th className="text-right py-2">操作</th>
                </tr>
              </thead>
              <tbody>
                {filteredEvents.map(({ ev, title, sourceSurface, settlementStatus, isSettled }) => {
                  const badge = researchSourceBadge(ev.event_type, sourceSurface);
                  const isSelected = ev.research_event_id === selectedEventId;
                  const horizonsSummary = ev.review_summary?.conclusion?.label || ev.review_summary?.status_label;
                  return (
                    <tr
                      key={ev.research_event_id}
                      data-research-event-id={ev.research_event_id}
                      onClick={() => {
                        onSelect(ev.research_event_id);
                        setDrawerOpen(true);
                      }}
                      className="cursor-pointer transition"
                      style={{
                        borderBottom: '1px solid var(--border-subtle)',
                        background: isSelected ? 'var(--accent-soft)' : 'transparent',
                      }}
                    >
                      <td className="py-2.5 pr-2">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span
                            className="px-2 py-0.5 rounded-full text-[10px] font-medium shrink-0"
                            style={{ background: badge.bg, color: badge.color }}
                          >
                            {badge.label}
                          </span>
                          <strong style={{ color: 'var(--fg-primary)' }}>{title}</strong>
                        </div>
                        {ev.user_note && ev.user_note !== title && (
                          <div className="text-[11px] mt-0.5 truncate max-w-[380px]" style={{ color: 'var(--fg-muted)' }}>
                            {ev.user_note}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-2 tabular whitespace-nowrap" style={{ color: 'var(--fg-secondary)' }}>
                        {ev.event_time.slice(0, 10)}
                      </td>
                      <td className="py-2.5 pr-2 text-right tabular" style={{ color: 'var(--fg-secondary)' }}>
                        {ev.basket_size ?? '-'}
                      </td>
                      <td className="py-2.5 pr-2">
                        <span
                          className="px-2 py-0.5 rounded-full text-[11px] font-medium"
                          style={{
                            background: isSettled ? 'rgba(16, 185, 129, 0.14)' : 'rgba(245, 158, 11, 0.14)',
                            color: isSettled ? 'var(--up)' : 'var(--gold)',
                          }}
                        >
                          {isSettled ? '已结算' : settlementStatus === 'partial' ? '部分结算' : '待结算'}
                        </span>
                        {horizonsSummary && (
                          <div className="text-[11px] mt-0.5 max-w-[260px] truncate" style={{ color: 'var(--fg-muted)' }}>
                            {horizonsSummary}
                          </div>
                        )}
                      </td>
                      <td
                        className="py-2.5 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            className="quiet-button"
                            data-action="ledger-settle-event"
                            disabled={settlementLoading}
                            onClick={() => onSettle(ev.research_event_id)}
                          >
                            <RefreshCw size={12} />
                            <span>T+5/10/20 结算</span>
                          </button>
                          <button
                            type="button"
                            className="quiet-button"
                            data-action="ledger-open-drawer"
                            onClick={() => {
                              onSelect(ev.research_event_id);
                              setDrawerOpen(true);
                            }}
                          >
                            <Eye size={12} />
                            <span>深读 / AI 复盘</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div
            className="rounded-xl border p-6 text-center space-y-2 text-xs"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <p className="m-0 font-medium" style={{ color: 'var(--fg-primary)' }}>
              当前尚无符合条件的研究假设事件
            </p>
            <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
              点击右上角「+ 新建研究假设」，或从「个股研究 / 题材快检 / 领域作战图」一键记录，即可开启 T+5/10/20 后复权跟踪。
            </p>
          </div>
        )}
      </article>

      {/* Lazy-Loaded Academic Deep Diagnostics Accordion (Collapsed by default) */}
      <Suspense
        fallback={
          <div className="panel text-xs" style={{ color: 'var(--fg-muted)' }}>
            正在按需加载学术深度诊断手风琴…
          </div>
        }
      >
        <ResearchDeepDiagnostics
          readiness={readiness}
          readinessLoading={readinessLoading}
          readinessError={readinessError}
          onRefreshReadiness={onRefreshReadiness}
          events={events}
          domains={domains}
          comparison={comparison}
          domainComparison={domainComparison}
          recognitionComparison={recognitionComparison}
          matrix={matrix}
          eventComparison={eventComparison}
          stability={stability}
          similarCases={similarCases}
          observationPoints={observationPoints}
          filters={filters}
          chainNodes={chainNodes}
          onChangeFilters={onChangeFilters}
          onSelectEvent={(eid) => {
            onSelect(eid);
            setDrawerOpen(true);
          }}
          defaultOpenIds={defaultDiagnosticsOpenIds}
        />
      </Suspense>

      {/* Slide-Over Deep Read & Controlled AI Report Drawer */}
      <ResearchEventDrawer
        open={drawerOpen && Boolean(selectedEventId)}
        onClose={() => setDrawerOpen(false)}
        detail={detail}
        explanation={explanation}
        explanationLoading={explanationLoading}
        explanationError={explanationError}
        reviewSummary={reviewSummary}
        aiReport={aiReport}
        aiReportLoading={aiReportLoading}
        aiReportError={aiReportError}
        aiReportGenerating={aiReportGenerating}
        onGenerateAiReport={onGenerateAiReport}
        aiReportFeedbackSaving={aiReportFeedbackSaving}
        aiReportFeedbackError={aiReportFeedbackError}
        onSubmitAiReportFeedback={onSubmitAiReportFeedback}
        onSettle={onSettle}
        settlementLoading={settlementLoading}
        settlementError={settlementError}
        onPickStock={onPickStock}
      />
    </section>
  );
}
