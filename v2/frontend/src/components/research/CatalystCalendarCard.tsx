import { useCallback, useEffect, useState } from 'react';
import { CalendarDays, Plus, RefreshCw, Trash2 } from 'lucide-react';
import {
  createCustomCatalystEvent,
  deleteCustomCatalystEvent,
  fetchCatalystCalendar,
  type CatalystCalendarData,
  type CatalystEventItem,
} from '../../api/workspace';
import { FluidTabs, MagicCard, toast } from '../ui';

export interface CatalystCalendarCardProps {
  symbol?: string;
  domainId?: string;
  domains?: Array<{ domain_id: string; name: string }>;
  asOfDate?: string;
  compact?: boolean;
  onPickStock?: (code6: string) => void;
}

type ScopeMode = 'all' | 'watchlist' | 'domain';

const COLOR_BADGE: Record<string, { label: string; bg: string; fg: string; dot: string }> = {
  red: { label: '解禁风险', bg: 'rgba(244,63,94,0.14)', fg: '#f43f5e', dot: '#f43f5e' },
  blue: { label: '财报/分红', bg: 'rgba(56,189,248,0.14)', fg: '#38bdf8', dot: '#38bdf8' },
  purple: { label: '宏观政策', bg: 'rgba(168,85,247,0.14)', fg: '#a855f7', dot: '#a855f7' },
  gold: { label: '自定义催化', bg: 'rgba(245,158,11,0.16)', fg: '#f59e0b', dot: '#f59e0b' },
};

function defaultFutureDate(asOf?: string): string {
  const base = asOf ? new Date(`${asOf}T00:00:00Z`) : new Date();
  if (Number.isNaN(base.getTime())) return new Date().toISOString().slice(0, 10);
  base.setUTCDate(base.getUTCDate() + 3);
  return base.toISOString().slice(0, 10);
}

export default function CatalystCalendarCard({
  symbol,
  domainId,
  domains = [],
  asOfDate,
  compact = false,
  onPickStock,
}: CatalystCalendarCardProps) {
  const [scope, setScope] = useState<ScopeMode>(symbol ? 'all' : 'all');
  const [selectedDomain, setSelectedDomain] = useState<string>(domainId || domains[0]?.domain_id || '');
  const [data, setData] = useState<CatalystCalendarData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Quick-add custom event form state
  const [addOpen, setAddOpen] = useState<boolean>(false);
  const [evDate, setEvDate] = useState<string>(() => defaultFutureDate(asOfDate));
  const [evTitle, setEvTitle] = useState<string>('');
  const [evCategory, setEvCategory] = useState<string>('conference');
  const [evSymbol, setEvSymbol] = useState<string>(symbol || '');
  const [evImportance, setEvImportance] = useState<'high' | 'normal' | 'low'>('normal');
  const [evNote, setEvNote] = useState<string>('');
  const [saving, setSaving] = useState<boolean>(false);

  useEffect(() => {
    if (symbol) setEvSymbol(symbol);
  }, [symbol]);

  useEffect(() => {
    if (domainId) setSelectedDomain(domainId);
    else if (!selectedDomain && domains.length > 0) setSelectedDomain(domains[0].domain_id);
  }, [domainId, domains, selectedDomain]);

  const loadCalendar = useCallback(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchCatalystCalendar({
      scope: symbol ? 'all' : scope,
      domainId: !symbol && scope === 'domain' ? selectedDomain || undefined : undefined,
      symbol: symbol || undefined,
      daysAhead: 30,
      asOfDate: asOfDate || undefined,
    })
      .then((res) => {
        if (!active) return;
        if (!res.ok || !res.data) {
          setError(res.error || '加载未来 30 天催化日历失败');
          setData(null);
          return;
        }
        setData(res.data);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : '加载催化日历失败');
        setData(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [scope, selectedDomain, symbol, asOfDate]);

  useEffect(() => loadCalendar(), [loadCalendar]);

  async function handleCreateCustom(ev: React.FormEvent) {
    ev.preventDefault();
    if (saving || !evTitle.trim()) return;
    setSaving(true);
    try {
      const res = await createCustomCatalystEvent({
        event_date: evDate,
        title: evTitle.trim(),
        category: evCategory,
        symbol: (symbol || evSymbol).trim() || undefined,
        domain_id: !symbol && scope === 'domain' ? selectedDomain || undefined : domainId || undefined,
        importance: evImportance,
        note: evNote.trim(),
      });
      if (!res.ok) throw new Error(res.error || '保存自定义催化失败');
      setEvTitle('');
      setEvNote('');
      setAddOpen(false);
      toast.success('已添加自定义催化事件（已入库 serendipity_app.sqlite）');
      loadCalendar();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '保存自定义催化失败');
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteCustom(eventId: number) {
    try {
      const res = await deleteCustomCatalystEvent(eventId);
      if (!res.ok) throw new Error(res.error || '删除催化事件失败');
      toast.success('已删除自定义催化事件');
      loadCalendar();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '删除失败');
    }
  }

  const groups = data?.grouped_by_date ?? [];

  return (
    <MagicCard
      className={compact ? 'p-3 space-y-2.5' : 'p-4 space-y-3'}
      data-testid={symbol ? 'stock-catalyst-calendar' : 'workspace-catalyst-calendar'}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <CalendarDays size={15} style={{ color: 'var(--accent)' }} />
          <h3 className="text-sm font-extrabold m-0 truncate" style={{ color: 'var(--fg-primary)' }}>
            {symbol ? `未来 30 天单股催化日历 (${symbol})` : '未来 30 天催化剂日历'}
          </h3>
          {loading && <RefreshCw size={12} className="animate-spin" style={{ color: 'var(--accent)' }} />}
          {data && (
            <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
              {data.as_of_date} → {data.end_date}（{data.total_count} 项）
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {!symbol && (
            <FluidTabs<ScopeMode>
              size="sm"
              layoutId="catalyst-scope-tabs"
              ariaLabel="催化日历范围筛选"
              value={scope}
              onChange={setScope}
              options={[
                { id: 'all', label: '全市场' },
                { id: 'watchlist', label: '自选股' },
                { id: 'domain', label: '当前领域' },
              ]}
            />
          )}
          {!symbol && scope === 'domain' && domains.length > 0 && (
            <select
              aria-label="选择催化领域"
              value={selectedDomain}
              onChange={(e) => setSelectedDomain(e.target.value)}
              className="text-xs rounded-lg border px-2 py-1"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
            >
              {domains.map((d) => (
                <option key={d.domain_id} value={d.domain_id}>{d.name}</option>
              ))}
            </select>
          )}
          <button
            type="button"
            className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1"
            onClick={() => setAddOpen((v) => !v)}
            data-action="catalyst-toggle-add"
          >
            <Plus size={12} />
            <span>新增催化</span>
          </button>
        </div>
      </div>

      {/* Category Summary Chips */}
      {data && (
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
          <span className="px-2 py-0.5 rounded-full" style={{ background: COLOR_BADGE.red.bg, color: COLOR_BADGE.red.fg }}>
            解禁 {data.counts_by_category.unlock ?? 0}
          </span>
          <span className="px-2 py-0.5 rounded-full" style={{ background: COLOR_BADGE.blue.bg, color: COLOR_BADGE.blue.fg }}>
            财报/分红 {(data.counts_by_category.earnings ?? 0) + (data.counts_by_category.dividend ?? 0)}
          </span>
          {!symbol && (
            <span className="px-2 py-0.5 rounded-full" style={{ background: COLOR_BADGE.purple.bg, color: COLOR_BADGE.purple.fg }}>
              宏观政策 {data.counts_by_category.macro ?? 0}
            </span>
          )}
          <span className="px-2 py-0.5 rounded-full" style={{ background: COLOR_BADGE.gold.bg, color: COLOR_BADGE.gold.fg }}>
            自定义 {data.counts_by_category.custom ?? 0}
          </span>
        </div>
      )}

      {/* Quick Add Custom Catalyst Form */}
      {addOpen && (
        <form
          onSubmit={(ev) => void handleCreateCustom(ev)}
          className="surface-2-card rounded-xl p-3 border space-y-2 text-xs"
          style={{ borderColor: 'var(--border-strong)' }}
          data-panel="catalyst-add-form"
        >
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
            <input
              type="date"
              required
              aria-label="催化日期"
              value={evDate}
              onChange={(e) => setEvDate(e.target.value)}
              className="rounded-lg border px-2 py-1 text-xs"
              style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
            />
            <input
              type="text"
              required
              maxLength={200}
              placeholder="催化事件标题（如：行业大会 / 客户验证节点）"
              value={evTitle}
              onChange={(e) => setEvTitle(e.target.value)}
              className="sm:col-span-2 rounded-lg border px-2 py-1 text-xs"
              style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              data-testid="catalyst-title-input"
            />
            <select
              aria-label="催化分类"
              value={evCategory}
              onChange={(e) => setEvCategory(e.target.value)}
              className="rounded-lg border px-2 py-1 text-xs"
              style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
            >
              <option value="conference">行业大会</option>
              <option value="survey">机构调研</option>
              <option value="product">新品发布</option>
              <option value="policy">政策窗口</option>
              <option value="custom">自定义</option>
            </select>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {!symbol && (
                <input
                  type="text"
                  maxLength={12}
                  placeholder="关联代码（可选）"
                  value={evSymbol}
                  onChange={(e) => setEvSymbol(e.target.value)}
                  className="rounded-lg border px-2 py-1 text-xs w-28"
                  style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
                />
              )}
              <select
                aria-label="重要度"
                value={evImportance}
                onChange={(e) => setEvImportance(e.target.value as 'high' | 'normal' | 'low')}
                className="rounded-lg border px-2 py-1 text-xs"
                style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              >
                <option value="high">高重要度</option>
                <option value="normal">常规</option>
                <option value="low">低</option>
              </select>
              <input
                type="text"
                maxLength={500}
                placeholder="补充备注（可选）"
                value={evNote}
                onChange={(e) => setEvNote(e.target.value)}
                className="rounded-lg border px-2 py-1 text-xs w-48"
                style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
              />
            </div>
            <div className="flex items-center gap-1.5">
              <button type="button" className="quiet-button px-2.5 py-1 text-xs" onClick={() => setAddOpen(false)}>
                取消
              </button>
              <button
                type="submit"
                disabled={saving}
                className="primary-button px-3 py-1 text-xs"
                data-action="catalyst-submit-custom"
              >
                {saving ? '保存中…' : '保存催化'}
              </button>
            </div>
          </div>
        </form>
      )}

      {error && (
        <div className="text-xs px-3 py-2 rounded-lg" style={{ background: 'rgba(239,68,68,0.1)', color: 'var(--up)' }}>
          {error}
        </div>
      )}

      {/* Date-Grouped Timeline */}
      {groups.length > 0 ? (
        <div
          className="space-y-2.5 overflow-auto pr-1"
          style={{ maxHeight: compact ? 220 : 320 }}
          data-testid="catalyst-timeline-list"
        >
          {groups.slice(0, compact ? 10 : 20).map((grp) => (
            <div key={grp.date} className="space-y-1">
              <div className="text-[11px] font-mono font-bold sticky top-0 py-0.5" style={{ background: 'var(--surface-1)', color: 'var(--fg-muted)' }}>
                {grp.date}（{grp.items.length}）
              </div>
              <div className="space-y-1 pl-2 border-l-2" style={{ borderColor: 'var(--border-subtle)' }}>
                {grp.items.slice(0, compact ? 4 : 8).map((ev: CatalystEventItem) => {
                  const tone = COLOR_BADGE[ev.color] ?? COLOR_BADGE.blue;
                  return (
                    <div
                      key={ev.id}
                      className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs"
                      style={{ background: 'var(--surface-2)' }}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="w-2 h-2 rounded-full shrink-0" style={{ background: tone.dot }} />
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold shrink-0" style={{ background: tone.bg, color: tone.fg }}>
                          {tone.label}
                        </span>
                        {ev.symbol && onPickStock ? (
                          <button
                            type="button"
                            onClick={() => onPickStock(ev.symbol!)}
                            className="bg-transparent border-0 p-0 text-left truncate font-semibold cursor-pointer hover:underline"
                            style={{ color: 'var(--fg-primary)' }}
                          >
                            {ev.title}
                          </button>
                        ) : (
                          <span className="truncate font-semibold" style={{ color: 'var(--fg-primary)' }}>
                            {ev.title}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="text-[10px] truncate max-w-[140px]" style={{ color: 'var(--fg-muted)' }}>
                          {ev.detail}
                        </span>
                        {ev.editable && ev.event_id != null && (
                          <button
                            type="button"
                            aria-label={`删除催化 ${ev.title}`}
                            onClick={() => void handleDeleteCustom(ev.event_id!)}
                            className="bg-transparent border-0 p-0.5 cursor-pointer hover:opacity-80"
                            style={{ color: 'var(--up)' }}
                            data-action="catalyst-delete-custom"
                          >
                            <Trash2 size={12} />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="text-xs py-3 text-center" style={{ color: 'var(--fg-muted)' }}>
          {loading ? '正在汇聚未来 30 天催化时间轴…' : '当前筛选范围内未来 30 天暂无催化事件，可点击「+ 新增催化」手动记录。'}
        </div>
      )}
    </MagicCard>
  );
}
