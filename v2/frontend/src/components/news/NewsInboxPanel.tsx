import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Clock,
  Download,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import {
  fetchNewsInbox,
  triggerManualNavigate,
  triggerQdcNewsImport,
  type NewsBucket,
  type NewsInboxData,
  type NewsInboxItem,
  type NewsInboxStatus,
  type QdcNewsImportResult,
} from '../../api/client';
import { MagicCard, ResearchActionBar, ShimmerButton, toast } from '../ui';
import { useBackgroundTasks } from '../../features/shell/backgroundTasks';
import { NewsDetailBody, NewsDetailDrawer } from './NewsDetailDrawer';

const MAX_SELECT = 50;

const statusBadges: Record<string, { label: string; color: string; bg: string }> = {
  navigated: { label: '已轻导航', color: 'var(--down)', bg: 'rgba(16, 185, 129, 0.14)' },
  pending: { label: '待精选', color: 'var(--accent)', bg: 'var(--accent-soft)' },
  failed: { label: '失败待重试', color: '#ef4444', bg: 'rgba(239, 68, 68, 0.14)' },
  blocked: { label: '缺日期阻断', color: 'var(--gold)', bg: 'var(--gold-bg)' },
};

const BUCKET_META: Array<{ id: NewsBucket; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'direct', label: '直接点名自选与领域' },
  { id: 'graph', label: '间接命中图谱' },
  { id: 'macro', label: '宏观政策海外' },
  { id: 'rest', label: '其余原文' },
];

export function NewsInboxPanel() {
  const bgTasks = useBackgroundTasks();
  const [data, setData] = useState<NewsInboxData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [availableDate, setAvailableDate] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [statusFilter, setStatusFilter] = useState<NewsInboxStatus>('all');
  const [bucketFilter, setBucketFilter] = useState<NewsBucket>('all');
  const [keyword, setKeyword] = useState('');
  const [offset, setOffset] = useState(0);

  // QDC 0-LLM daily import toolbar state
  const [importDate, setImportDate] = useState('');
  const [importing, setImporting] = useState(false);
  const [importReceipt, setImportReceipt] = useState<QdcNewsImportResult | null>(null);

  // Manual navigate, responsive master-detail preview & drawer state
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [drawerNewsId, setDrawerNewsId] = useState<string | null>(null);
  const [previewNewsId, setPreviewNewsId] = useState<string | null>(null);
  const [isWideDesktop, setIsWideDesktop] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1280 : true,
  );

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(min-width: 1280px)');
    const sync = () => setIsWideDesktop(mq.matches);
    sync();
    mq.addEventListener('change', sync);
    return () => mq.removeEventListener('change', sync);
  }, []);

  useEffect(() => {
    const items = data?.items ?? [];
    if (!items.length) {
      setPreviewNewsId(null);
      return;
    }
    setPreviewNewsId((prev) => (prev && items.some((it) => it.news_id === prev) ? prev : items[0].news_id));
  }, [data?.items]);

  function handleOpenNews(newsId: string) {
    if (isWideDesktop) {
      setPreviewNewsId(newsId);
    } else {
      setDrawerNewsId(newsId);
    }
  }

  const loadInbox = (nextOffset = offset) => {
    setLoading(true);
    setError(null);
    fetchNewsInbox({
      available_date: availableDate || undefined,
      source_id: sourceId || undefined,
      status: statusFilter,
      bucket: bucketFilter,
      keyword: keyword.trim() || undefined,
      limit: 25,
      offset: nextOffset,
    })
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '读取新闻收件箱失败');
        setData(res.data);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadInbox(0);
    setOffset(0);
  }, [availableDate, sourceId, statusFilter, bucketFilter]);

  const selectedItems = useMemo<NewsInboxItem[]>(() => {
    const map = new Map((data?.items ?? []).map((i) => [i.news_id, i]));
    return selectedIds.map((id) => map.get(id)).filter((i): i is NewsInboxItem => Boolean(i));
  }, [selectedIds, data?.items]);

  function toggleSelect(newsId: string) {
    setSelectedIds((prev) => {
      if (prev.includes(newsId)) return prev.filter((id) => id !== newsId);
      if (prev.length >= MAX_SELECT) {
        toast.info(`单次手动轻导航最多勾选 ${MAX_SELECT} 篇，以严格控制模型成本`);
        return prev;
      }
      return [...prev, newsId];
    });
  }

  async function handleQdcImport() {
    if (importing) return;
    setImporting(true);
    try {
      const res = await triggerQdcNewsImport({
        target_date: importDate.trim() || null,
        limit: 300,
        apply_noise_filter: true,
      });
      if (!res.ok || !res.data) throw new Error(res.error || 'QDC 按日导入失败');
      setImportReceipt(res.data);
      toast.success(
        `QDC 导入完成（${res.data.target_date} · 0 LLM）：新增 ${res.data.inserted} 篇，复用 ${res.data.reused} 篇，过滤噪音 ${res.data.filtered_noise} 篇`,
      );
      loadInbox(0);
      setOffset(0);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setImporting(false);
    }
  }

  async function handleConfirmNavigate() {
    if (!selectedIds.length || running) return;
    setRunning(true);
    const taskId = bgTasks.registerTask({
      id: `news_nav:${Date.now()}`,
      kind: 'news_navigate',
      title: `新闻精选盘后轻导航（${selectedIds.length} 篇）`,
      stageText: '正在执行多阶段图谱导航…',
      targetView: 'news',
    });
    try {
      const res = await triggerManualNavigate({
        news_ids: selectedIds,
        mode: 'eod_research',
        confirm_paid_llm: true,
      });
      if (!res.ok || !res.data) throw new Error(res.error || '手动盘后轻导航失败');
      bgTasks.completeTask(taskId, {
        stageText: `新执行 ${res.data.executed_ids.length} 篇，复用 ${res.data.reused_ids.length} 篇`,
      });
      toast.success(
        `已完成盘后轻导航：新执行 ${res.data.executed_ids.length} 篇，幂等复用 ${res.data.reused_ids.length} 篇（0 重复调用）`,
      );
      setConfirmOpen(false);
      setSelectedIds([]);
      loadInbox(offset);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setRunning(false);
    }
  }

  const bucketCounts = data?.bucket_counts;

  return (
    <section className="space-y-4" data-panel="news-inbox-panel">
      <MagicCard className="rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold m-0" style={{ color: 'var(--fg-primary)' }}>
              四桶情报收件箱与精选盘后轻导航
            </h3>
            <p className="text-xs mt-1 mb-0" style={{ color: 'var(--fg-muted)' }}>
              0-LLM 自动清洗分桶保留全部有效原文；{isWideDesktop ? '宽屏点选任意新闻即时在右侧粘性轨深读与轻导航' : '点击任意新闻打开右侧一站式深读抽屉'}，勾选 1–50 篇并显式确认后按 <code>mode=&quot;eod_research&quot;</code> 轻导航。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-full"
              style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
            >
              <ShieldAlert size={13} />
              仅日级/盘后研究口径（盘中绝对硬阻断）
            </span>
            <ShimmerButton
              type="button"
              data-action="open-manual-navigate-confirm"
              disabled={selectedIds.length === 0 || running}
              onClick={() => setConfirmOpen(true)}
            >
              <Sparkles size={14} />
              <span>对已选 {selectedIds.length} 篇执行盘后轻导航</span>
            </ShimmerButton>
          </div>
        </div>

        {/* QDC 0-LLM Daily Import Toolbar */}
        <div
          className="rounded-xl border px-3 py-2.5 flex flex-wrap items-center justify-between gap-2.5 text-xs"
          data-panel="qdc-import-toolbar"
          style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex flex-wrap items-center gap-2">
            <strong style={{ color: 'var(--fg-primary)' }}>QDC 按日导入（0 LLM）</strong>
            <input
              type="date"
              aria-label="选择 QDC 导入日期"
              data-control="qdc-import-date"
              value={importDate}
              disabled={importing}
              onChange={(e) => setImportDate(e.target.value)}
              className="rounded-lg border px-2 py-1 text-xs"
              style={{
                background: 'var(--surface-1-solid)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
            />
            <button
              type="button"
              data-action="trigger-qdc-news-import"
              className="quiet-button compact"
              disabled={importing}
              onClick={() => void handleQdcImport()}
            >
              <Download size={13} className={importing ? 'animate-pulse' : ''} />
              <span>{importing ? '清洗导入中…' : '一键清洗导入（0 LLM）'}</span>
            </button>
          </div>

          {importReceipt && (
            <div
              className="inline-flex flex-wrap items-center gap-2 text-[11px] font-mono px-2.5 py-1 rounded-full border"
              data-badge="qdc-import-receipt"
              style={{
                background: 'rgba(16, 185, 129, 0.12)',
                borderColor: 'rgba(16, 185, 129, 0.35)',
                color: '#10b981',
              }}
            >
              <span>{importReceipt.target_date}</span>
              <span>扫描 {importReceipt.total_scanned}</span>
              <span>去转载 {importReceipt.skipped_reposts}</span>
              <span>滤噪音 {importReceipt.filtered_noise}</span>
              <span>新增 {importReceipt.inserted} / 复用 {importReceipt.reused}</span>
              <span>llm_calls=0</span>
            </div>
          )}
        </div>

        {/* Four-Bucket Quick-Switch Pills */}
        <div className="flex flex-wrap items-center gap-2 text-xs" data-panel="news-bucket-pills">
          {BUCKET_META.map((b) => {
            const active = bucketFilter === b.id;
            const count = bucketCounts ? bucketCounts[b.id] : undefined;
            return (
              <button
                key={b.id}
                type="button"
                data-bucket-pill={b.id}
                onClick={() => setBucketFilter(b.id)}
                className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition cursor-pointer"
                style={{
                  background: active ? 'var(--accent-soft)' : 'var(--surface-2)',
                  borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
                  color: active ? 'var(--accent)' : 'var(--fg-secondary)',
                }}
              >
                <span>{b.label}</span>
                {count !== undefined && (
                  <span className="font-mono text-[11px] opacity-85">({count})</span>
                )}
              </button>
            );
          })}
        </div>

        {/* Filter bar */}
        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <select
            aria-label="按日期筛选"
            value={availableDate}
            onChange={(e) => setAvailableDate(e.target.value)}
            className="rounded-lg border px-2.5 py-1.5"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
          >
            <option value="">全部可用日期</option>
            {(data?.available_dates ?? []).map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>

          <select
            aria-label="按来源筛选"
            value={sourceId}
            onChange={(e) => setSourceId(e.target.value)}
            className="rounded-lg border px-2.5 py-1.5"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
          >
            <option value="">全部来源</option>
            {(data?.sources ?? []).map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>

          <select
            aria-label="按处理状态筛选"
            data-control="inbox-status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as NewsInboxStatus)}
            className="rounded-lg border px-2.5 py-1.5"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)', color: 'var(--fg-primary)' }}
          >
            <option value="all">全部状态</option>
            <option value="pending">待精选</option>
            <option value="navigated">已轻导航</option>
            <option value="failed">失败待重试</option>
            <option value="blocked">缺日期阻断</option>
          </select>

          <label
            className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <Search size={13} style={{ color: 'var(--fg-muted)' }} />
            <input
              type="search"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') loadInbox(0);
              }}
              placeholder="搜索标题/关键词…"
              className="border-0 bg-transparent outline-none text-xs w-40"
              style={{ color: 'var(--fg-primary)' }}
            />
          </label>

          <button
            type="button"
            className="quiet-button compact"
            disabled={loading}
            onClick={() => loadInbox(0)}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>查询 / 刷新</span>
          </button>

          <span className="ml-auto tabular" style={{ color: 'var(--fg-muted)' }}>
            共 {data?.total ?? 0} 条 · 已勾选 {selectedIds.length}/{MAX_SELECT}
          </span>
        </div>

        {error && (
          <div className="error-banner text-xs" role="alert">
            <AlertTriangle size={14} />
            <span>{error}</span>
          </div>
        )}

        {/* L5 Master-Detail: >=1280px 7:5 inline sticky preview; <1280px single column + NewsDetailDrawer fallback */}
        <div
          className={isWideDesktop ? 'sp-master-detail' : 'space-y-3'}
          style={isWideDesktop ? ({ '--sp-master-cols': 'minmax(0, 7fr) minmax(0, 5fr)' } as React.CSSProperties) : undefined}
          data-testid="news-inbox-master-detail"
        >
          <div className="min-w-0 space-y-2.5" data-testid="news-inbox-master-col">
            {/* Inbox items list */}
            {!data && loading ? (
              <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>正在读取新闻收件箱…</p>
            ) : data && data.items.length === 0 ? (
              <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>当前筛选条件下暂无已入库新闻。</p>
            ) : (
              <div className="space-y-2">
                {(data?.items ?? []).map((item) => {
                  const checked = selectedIds.includes(item.news_id);
                  const isPreviewed = isWideDesktop && previewNewsId === item.news_id;
                  const badge = statusBadges[item.nav_status] || statusBadges.pending;
                  const disabled = item.nav_status === 'blocked';
                  return (
                    <div
                      key={item.news_id}
                      data-inbox-row={item.news_id}
                      data-nav-status={item.nav_status}
                      data-preview-active={isPreviewed ? 'true' : 'false'}
                      className="rounded-xl border p-3 flex items-start gap-3 transition"
                      style={{
                        background: checked || isPreviewed ? 'var(--accent-soft)' : 'var(--surface-2)',
                        borderColor: checked || isPreviewed ? 'var(--accent)' : 'var(--border-subtle)',
                      }}
                    >
                      <input
                        type="checkbox"
                        aria-label={`选择新闻 ${item.title}`}
                        checked={checked}
                        disabled={disabled}
                        onChange={() => toggleSelect(item.news_id)}
                        className="mt-1 cursor-pointer"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <button
                            type="button"
                            data-action="open-news-detail-drawer"
                            onClick={() => handleOpenNews(item.news_id)}
                            className="text-left border-0 bg-transparent p-0 cursor-pointer hover:underline"
                          >
                            <strong className="text-xs sm:text-sm leading-snug" style={{ color: 'var(--fg-primary)' }}>
                              {item.title}
                            </strong>
                          </button>
                          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                            <span
                              className="text-[11px] font-semibold px-2 py-0.5 rounded-full"
                              style={{ background: badge.bg, color: badge.color }}
                            >
                              {badge.label}
                              {item.nav_status === 'navigated' ? ` · ${item.hit_object_count} 对象` : ''}
                            </span>
                            {(item.repost_count ?? 0) > 0 && (
                              <span
                                className="text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                              >
                                +{item.repost_count} 转载
                              </span>
                            )}
                            {!item.intraday_usable && (
                              <span
                                className="text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                                style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                              >
                                盘后口径
                              </span>
                            )}
                          </div>
                        </div>

                        {item.summary && (
                          <p className="text-xs m-0 leading-relaxed line-clamp-2" style={{ color: 'var(--fg-secondary)' }}>
                            {item.summary}
                          </p>
                        )}

                        {/* Direct stocks + predicted objects + macro tags capsules */}
                        {((item.direct_linked_stocks?.length ?? 0) > 0 ||
                          (item.predicted_objects?.length ?? 0) > 0 ||
                          (item.macro_tags?.length ?? 0) > 0) && (
                          <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                            {(item.direct_linked_stocks ?? []).slice(0, 3).map((st) => (
                              <span
                                key={st.stock_code}
                                className="px-2 py-0.5 rounded-full font-medium border"
                                style={{
                                  background: 'rgba(16, 185, 129, 0.12)',
                                  borderColor: 'rgba(16, 185, 129, 0.35)',
                                  color: '#10b981',
                                }}
                              >
                                {st.stock_name} {st.stock_code}
                              </span>
                            ))}
                            {(item.predicted_objects ?? []).slice(0, 3).map((obj) => (
                              <span
                                key={obj.object_id}
                                className="px-2 py-0.5 rounded-full font-medium border"
                                style={{
                                  background: 'var(--accent-soft)',
                                  borderColor: 'var(--accent)',
                                  color: 'var(--accent)',
                                }}
                              >
                                预命中：{obj.name}
                              </span>
                            ))}
                            {(item.macro_tags ?? []).slice(0, 2).map((tag) => (
                              <span
                                key={tag}
                                className="px-2 py-0.5 rounded-full font-medium border"
                                style={{
                                  background: 'var(--gold-bg)',
                                  borderColor: 'var(--gold)',
                                  color: 'var(--gold)',
                                }}
                              >
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}

                        {item.failure_summary && (
                          <div className="text-[11px]" style={{ color: '#ef4444' }}>
                            失败摘要：{item.failure_summary}
                          </div>
                        )}

                        <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono tabular" style={{ color: 'var(--fg-muted)' }}>
                          <span>来源：{item.source_id}</span>
                          <span className="inline-flex items-center gap-1">
                            <Clock size={11} />
                            available_date: {item.available_date || '缺失'}
                          </span>
                          <span>news_id: {item.news_id.slice(0, 14)}</span>
                        </div>

                        <div className="pt-1 flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            className="quiet-button compact"
                            onClick={() => handleOpenNews(item.news_id)}
                          >
                            {item.nav_status === 'failed' ? <RotateCcw size={12} /> : <BookOpen size={12} />}
                            <span>
                              {item.nav_status === 'failed'
                                ? '诊断与断点重试'
                                : isWideDesktop
                                  ? isPreviewed
                                    ? '右侧预览中'
                                    : '右侧预览'
                                  : '深读抽屉'}
                            </span>
                          </button>
                          <ResearchActionBar
                            compact
                            payload={{
                              kind: 'news',
                              title: item.title,
                              sourceSurface: '新闻情报 · 收件箱',
                              tradeDate: item.available_date || undefined,
                              availableDate: item.available_date || undefined,
                              summary: item.summary || undefined,
                              facts: [
                                { label: '来源', value: item.source_id },
                                { label: 'available_date', value: item.available_date || '缺失' },
                                { label: '盘中可用性', value: item.intraday_usable ? '可用' : '仅盘后研究（intraday_usable=False）' },
                              ],
                              citations: [`${item.source_id} · news_id=${item.news_id} · ${item.time_scope_notice || '盘后研究口径'}`],
                            }}
                          />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {data && data.total > 25 && (
              <div className="flex items-center justify-between pt-2 text-xs">
                <button
                  type="button"
                  className="quiet-button compact"
                  disabled={offset === 0 || loading}
                  onClick={() => {
                    const next = Math.max(0, offset - 25);
                    setOffset(next);
                    loadInbox(next);
                  }}
                >
                  上一页
                </button>
                <span className="tabular" style={{ color: 'var(--fg-muted)' }}>
                  第 {Math.floor(offset / 25) + 1} / {Math.ceil(data.total / 25)} 页
                </span>
                <button
                  type="button"
                  className="quiet-button compact"
                  disabled={offset + 25 >= data.total || loading}
                  onClick={() => {
                    const next = offset + 25;
                    setOffset(next);
                    loadInbox(next);
                  }}
                >
                  下一页
                </button>
              </div>
            )}
          </div>

          {/* Right 5 cols Sticky Embedded Preview Rail (>= 1280px only) */}
          {isWideDesktop && (
            <aside
              className="sp-sticky-rail rounded-xl border p-3.5"
              style={{
                background: 'var(--surface-1)',
                borderColor: 'var(--border-subtle)',
              }}
              data-testid="news-inbox-inline-preview"
            >
              <NewsDetailBody
                newsId={previewNewsId}
                onUpdated={() => loadInbox(offset)}
                embedded
                onExpandDrawer={(id) => setDrawerNewsId(id)}
              />
            </aside>
          )}
        </div>
      </MagicCard>

      {/* One-Stop Right-Side Deep-Read & On-Demand Research Drawer */}
      <NewsDetailDrawer
        newsId={drawerNewsId}
        onClose={() => setDrawerNewsId(null)}
        onUpdated={() => loadInbox(offset)}
      />

      {/* Explicit Paid LLM Confirmation Modal */}
      {confirmOpen && (
        <div
          className="fixed inset-0 z-[95] flex items-center justify-center p-4"
          style={{ background: 'rgba(2, 6, 23, 0.64)', backdropFilter: 'blur(6px)' }}
          role="dialog"
          aria-modal="true"
          aria-label="确认执行盘后轻导航"
          data-panel="manual-navigate-confirm-modal"
          onClick={(e) => {
            if (e.target === e.currentTarget && !running) setConfirmOpen(false);
          }}
        >
          <div
            className="w-full max-w-lg rounded-2xl border p-5 space-y-3 shadow-2xl"
            style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-strong)', color: 'var(--fg-primary)' }}
          >
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-base font-bold m-0 flex items-center gap-2">
                <Sparkles size={16} style={{ color: 'var(--gold)' }} />
                确认执行盘后轻导航（将调用外部模型）
              </h4>
              <button
                type="button"
                aria-label="关闭确认弹窗"
                className="quiet-button compact"
                disabled={running}
                onClick={() => setConfirmOpen(false)}
              >
                <X size={14} />
              </button>
            </div>
            <div
              className="rounded-xl p-3 text-xs space-y-1.5"
              style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
            >
              <div>• 本次勾选：<strong>{selectedIds.length} 篇</strong>（单次上限 5 篇）</div>
              <div>• 时间口径：强制 <code>mode=&quot;eod_research&quot;</code>（<code>intraday_usable=False</code>，盘中严格模式继续 0 泄漏）</div>
              <div>• 费用与幂等：单篇参考费用约 ¥1；已轻导航篇目自动幂等复用（0 重复调用）</div>
            </div>
            <ul className="m-0 pl-4 text-xs space-y-1 max-h-40 overflow-y-auto" style={{ color: 'var(--fg-secondary)' }}>
              {selectedItems.map((it) => (
                <li key={it.news_id}>
                  {it.title} <span className="font-mono opacity-75">({it.available_date || '-'})</span>
                </li>
              ))}
            </ul>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                className="quiet-button"
                disabled={running}
                onClick={() => setConfirmOpen(false)}
              >
                取消
              </button>
              <ShimmerButton
                type="button"
                disabled={running}
                onClick={() => void handleConfirmNavigate()}
              >
                <CheckCircle2 size={14} />
                <span>{running ? '执行中…' : '确认调用外部模型并执行'}</span>
              </ShimmerButton>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
