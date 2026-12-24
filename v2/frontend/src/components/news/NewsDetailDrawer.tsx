import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  Layers,
  MessageSquare,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import {
  askNavigationResearch,
  fetchLlmSlotHealth,
  fetchNewsInboxDetail,
  readResearchRoutes,
  researchRouteNames,
  retryFailedNews,
  type LlmSlotHealthData,
  type NewsInboxDetailData,
  type ResearchRoute,
  type ResearchRoutes,
} from '../../api/client';
import { ResearchActionBar, SlideOverDrawer, toast } from '../ui';
import { useBackgroundTasks } from '../../features/shell/backgroundTasks';
import { EdgeRoleBadges } from './EdgeRoleBadges';

const DIRECTION_META: Record<
  'positive' | 'negative' | 'neutral' | 'uncertain',
  { label: string; color: string; bg: string }
> = {
  positive: { label: '正向传导', color: '#10b981', bg: 'rgba(16, 185, 129, 0.14)' },
  negative: { label: '负向传导', color: '#ef4444', bg: 'rgba(239, 68, 68, 0.14)' },
  neutral: { label: '中性传导', color: 'var(--fg-secondary)', bg: 'var(--surface-2)' },
  uncertain: { label: '方向未明', color: 'var(--gold)', bg: 'var(--gold-bg)' },
};

const SLOT_STATUS_LABEL: Record<string, { text: string; color: string }> = {
  healthy: { text: '正常', color: '#10b981' },
  quota_exhausted_402: { text: '余额不足(402)', color: '#ef4444' },
  auth_forbidden_403: { text: '鉴权拒绝(403)', color: '#ef4444' },
  rate_limited_429: { text: '限流(429)', color: '#f59e0b' },
  error: { text: '异常', color: '#ef4444' },
  unverified: { text: '待核实', color: 'var(--fg-muted)' },
};

export interface NewsDetailBodyProps {
  newsId: string | null;
  onUpdated?: () => void;
  embedded?: boolean;
  onExpandDrawer?: (newsId: string) => void;
  onHeaderMetaChange?: (meta: { title: string; subtitle: string }) => void;
}

export interface NewsDetailDrawerProps {
  newsId: string | null;
  onClose: () => void;
  onUpdated?: () => void;
}

export function NewsDetailBody({
  newsId,
  onUpdated,
  embedded = false,
  onExpandDrawer,
  onHeaderMetaChange,
}: NewsDetailBodyProps) {
  const bgTasks = useBackgroundTasks();
  const [detail, setDetail] = useState<NewsInboxDetailData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Retry failed state (strict confirm_paid_llm gate)
  const [retryConfirm, setRetryConfirm] = useState(false);
  const [retrying, setRetrying] = useState(false);

  // Embedded on-demand research Q&A state
  const [routes, setRoutes] = useState<ResearchRoutes | null>(null);
  const [slotHealth, setSlotHealth] = useState<LlmSlotHealthData | null>(null);
  const [selectedObjectId, setSelectedObjectId] = useState('');
  const [selectedRoute, setSelectedRoute] = useState<ResearchRoute>('qwen');
  const [parentId, setParentId] = useState<string | null>(null);
  const [question, setQuestion] = useState('');
  const [askConfirm, setAskConfirm] = useState(false);
  const [asking, setAsking] = useState(false);

  const loadDetail = (id: string) => {
    setLoading(true);
    setError(null);
    fetchNewsInboxDetail(id)
      .then((res) => {
        if (!res.ok || !res.data) throw new Error(res.error || '读取新闻详情失败');
        setDetail(res.data);
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!newsId) {
      setDetail(null);
      setError(null);
      return;
    }
    setRetryConfirm(false);
    setAskConfirm(false);
    setQuestion('');
    setParentId(null);
    loadDetail(newsId);

    readResearchRoutes()
      .then((r) => {
        setRoutes(r);
        setSelectedRoute(r.default_route || 'qwen');
      })
      .catch(() => null);
    fetchLlmSlotHealth()
      .then((h) => setSlotHealth(h))
      .catch(() => null);
  }, [newsId]);

  const navigableObjects = useMemo(() => {
    if (!detail) return [];
    const seen = new Map<string, string>();
    for (const g of detail.navigation.groups) {
      for (const obj of g.objects) {
        if (!seen.has(obj.object_id)) seen.set(obj.object_id, obj.object_name);
      }
    }
    for (const u of detail.navigation.unknown) {
      if (!seen.has(u.object_id)) seen.set(u.object_id, u.object_name);
    }
    return Array.from(seen.entries()).map(([object_id, object_name]) => ({ object_id, object_name }));
  }, [detail]);

  useEffect(() => {
    if (navigableObjects.length > 0 && !navigableObjects.some((o) => o.object_id === selectedObjectId)) {
      setSelectedObjectId(navigableObjects[0].object_id);
    } else if (navigableObjects.length === 0) {
      setSelectedObjectId('');
    }
  }, [navigableObjects, selectedObjectId]);

  const activeSlotBadge = useMemo(() => {
    if (!slotHealth) return null;
    const targetProvider = selectedRoute === 'qwen' ? 'qwen' : 'deepseek';
    return slotHealth.slots.find((s) => s.provider === targetProvider && s.slot_index === 1) ?? null;
  }, [slotHealth, selectedRoute]);

  async function handleRetryFailed() {
    if (!newsId || !retryConfirm || retrying) return;
    setRetrying(true);
    const taskId = bgTasks.registerTask({
      id: `news_retry:${newsId}:${Date.now()}`,
      kind: 'news_retry',
      title: '单篇新闻断点重试',
      stageText: `正在续跑 ${newsId.slice(0, 12)}…`,
      targetView: 'news',
    });
    try {
      const res = await retryFailedNews({
        news_id: newsId,
        mode: 'eod_research',
        confirm_paid_llm: true,
      });
      if (!res.ok || !res.data) throw new Error(res.error || '单篇断点重试失败');
      bgTasks.completeTask(taskId, {
        stageText: res.data.reused ? '幂等复用（0 次模型调用）' : '断点续跑完成',
      });
      if (res.data.reused) {
        toast.info('该篇已完成全部阶段，已幂等复用（0 次模型调用）');
      } else {
        toast.success(`已完成断点续跑（复用：${res.data.reused_stages.join(' / ') || '无'}）`);
      }
      setRetryConfirm(false);
      loadDetail(newsId);
      onUpdated?.();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      bgTasks.failTask(taskId, msg);
      toast.error(msg);
    } finally {
      setRetrying(false);
    }
  }

  async function handleAskResearch(event: React.FormEvent) {
    event.preventDefault();
    if (!newsId || !selectedObjectId || !question.trim() || !askConfirm || asking) return;
    setAsking(true);
    try {
      const res = await askNavigationResearch(
        newsId,
        selectedObjectId,
        question.trim(),
        parentId,
        parentId ? null : selectedRoute,
        true,
      );
      if (res.status !== 'succeeded') {
        throw new Error('按需精读未成功完成，请稍后重试。');
      }
      toast.success('已完成按需精读问答');
      setQuestion('');
      setParentId(res.research_id);
      setAskConfirm(false);
      loadDetail(newsId);
      fetchLlmSlotHealth().then((h) => setSlotHealth(h)).catch(() => null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err));
    } finally {
      setAsking(false);
    }
  }

  const news = detail?.news;

  useEffect(() => {
    if (!onHeaderMetaChange) return;
    if (news) {
      onHeaderMetaChange({
        title: news.title || '新闻深读抽屉',
        subtitle: `${news.source} · available_date: ${news.available_date || '缺失'} · ${
          news.intraday_usable ? '盘中精确时间' : '仅日级/盘后研究口径'
        }`,
      });
    } else {
      onHeaderMetaChange({
        title: '新闻深读抽屉',
        subtitle: '正在加载详情…',
      });
    }
  }, [news, onHeaderMetaChange]);

  if (!newsId) {
    return (
      <div className="py-10 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
        请在左侧四桶情报流点击任意文章，右侧将即时展示全文、图谱影响与按需精读。
      </div>
    );
  }

  return (
    <div className="space-y-3.5" data-panel={embedded ? 'news-detail-inline' : 'news-detail-drawer'}>
      {embedded && news && (
        <div className="flex items-start justify-between gap-2 pb-2 border-b" style={{ borderColor: 'var(--border-subtle)' }}>
          <div className="min-w-0">
            <h4 className="text-sm font-bold m-0 leading-snug" style={{ color: 'var(--fg-primary)' }}>
              {news.title}
            </h4>
            <p className="text-[11px] mt-1 mb-0 font-mono" style={{ color: 'var(--fg-muted)' }}>
              {news.source} · available_date: {news.available_date || '缺失'} ·{' '}
              {news.intraday_usable ? '盘中精确时间' : '仅日级/盘后研究口径'}
            </p>
          </div>
          {onExpandDrawer && (
            <button
              type="button"
              className="quiet-button compact shrink-0"
              onClick={() => onExpandDrawer(news.news_id)}
              title="以宽幅滑出抽屉展开"
            >
              <ExternalLink size={12} />
              <span>抽屉展开</span>
            </button>
          )}
        </div>
      )}
      {loading && !detail && (
        <p className="text-xs py-6 text-center" style={{ color: 'var(--fg-muted)' }}>
          正在聚合原文、冻结轻导航与按需精读记录…
        </p>
      )}

        {error && (
          <div className="error-banner text-xs" role="alert">
            <AlertTriangle size={14} />
            <span>{error}</span>
          </div>
        )}

        {detail && news && (
          <>
            {/* 1. Original Article & ADR-14 Time Scope */}
            <section
              className="rounded-xl border p-3.5 space-y-2"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex flex-wrap items-center gap-2 font-mono" style={{ color: 'var(--fg-muted)' }}>
                  <span className="inline-flex items-center gap-1">
                    <Clock size={12} />
                    {news.published_at || news.available_date || '无发布时间'}
                  </span>
                  <span>来源：{news.source_id}</span>
                  {news.repost_count > 0 && (
                    <span
                      className="px-2 py-0.5 rounded-full font-semibold"
                      style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                    >
                      +{news.repost_count} 转载
                    </span>
                  )}
                </div>
                {news.url && (
                  <a
                    href={news.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] font-medium"
                    style={{ color: 'var(--accent)' }}
                  >
                    原文链接 <ExternalLink size={11} />
                  </a>
                )}
              </div>

              {!news.intraday_usable && (
                <div
                  className="rounded-lg px-2.5 py-1.5 text-[11px] flex items-center gap-1.5"
                  style={{ background: 'var(--gold-bg)', color: 'var(--gold)' }}
                >
                  <ShieldAlert size={13} />
                  <span>{news.time_scope_notice || '仅日级/盘后研究口径，不用于盘中时序'}</span>
                </div>
              )}

              <div
                className="text-xs leading-relaxed whitespace-pre-wrap max-h-60 overflow-y-auto pr-1"
                style={{ color: 'var(--fg-primary)' }}
              >
                {news.content || news.summary || '暂无正文内容'}
              </div>
            </section>

            {/* 2. Zero-LLM Pre-Triage Capsules */}
            <section
              className="rounded-xl border p-3.5 space-y-2"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-xs font-bold m-0 flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                  <Layers size={13} style={{ color: 'var(--accent)' }} />
                  0-LLM 预命中（分桶：{detail.triage.bucket}）
                </h4>
                {detail.triage.degraded_security_links && (
                  <span className="text-[10.5px]" style={{ color: 'var(--fg-muted)' }}>
                    证券关联降级：标题/正文匹配
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5 text-[11px]">
                {detail.triage.direct_linked_stocks.map((st) => (
                  <span
                    key={st.stock_code}
                    className="px-2 py-0.5 rounded-full font-medium border"
                    style={{
                      background: 'rgba(16, 185, 129, 0.12)',
                      borderColor: 'rgba(16, 185, 129, 0.35)',
                      color: '#10b981',
                    }}
                  >
                    {st.stock_name} ({st.stock_code}) · {st.rel_tier}
                  </span>
                ))}
                {detail.triage.predicted_objects.map((obj) => (
                  <span
                    key={obj.object_id}
                    className="px-2 py-0.5 rounded-full font-medium border"
                    style={{
                      background: 'var(--accent-soft)',
                      borderColor: 'var(--accent)',
                      color: 'var(--accent)',
                    }}
                  >
                    图谱预命中：{obj.name}
                  </span>
                ))}
                {detail.triage.macro_tags.map((tag) => (
                  <span
                    key={tag}
                    className="px-2 py-0.5 rounded-full font-medium border"
                    style={{
                      background: 'var(--gold-bg)',
                      borderColor: 'var(--gold)',
                      color: 'var(--gold)',
                    }}
                  >
                    宏观：{tag}
                  </span>
                ))}
                {detail.triage.direct_linked_stocks.length === 0 &&
                  detail.triage.predicted_objects.length === 0 &&
                  detail.triage.macro_tags.length === 0 && (
                    <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>
                      其余有效财经原文（无直接自选/图谱/宏观预命中）
                    </span>
                  )}
              </div>
            </section>

            {/* 3. Frozen Light-Navigation Groups (with rev=4 EdgeRoleBadges) + Shared Impacts */}
            <section
              className="rounded-xl border p-3.5 space-y-2.5"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-xs font-bold m-0 flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                  <Sparkles size={13} style={{ color: 'var(--accent)' }} />
                  冻结轻导航机制分组（含 rev=4 边角色）
                </h4>
                <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                  {detail.navigation.groups.length} 组 · 待研究 {detail.navigation.unknown.length} · 排除 {detail.navigation.excluded_count}
                </span>
              </div>

              {detail.navigation.groups.length === 0 ? (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                  当前新闻暂无已冻结轻导航分组。
                </p>
              ) : (
                <div className="space-y-2">
                  {detail.navigation.groups.map((grp, idx) => {
                    const meta = DIRECTION_META[grp.direction] || DIRECTION_META.uncertain;
                    return (
                      <div
                        key={`${grp.direction}-${idx}`}
                        className="rounded-lg border p-2.5 space-y-1.5"
                        style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)' }}
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className="text-[11px] font-bold px-2 py-0.5 rounded-full"
                            style={{ background: meta.bg, color: meta.color }}
                          >
                            {meta.label}
                          </span>
                          <span className="text-xs font-medium" style={{ color: 'var(--fg-primary)' }}>
                            {grp.path}
                          </span>
                        </div>
                        {grp.condition && (
                          <p className="text-[11px] m-0" style={{ color: 'var(--fg-muted)' }}>
                            适用条件：{grp.condition}
                          </p>
                        )}
                        <div className="flex flex-wrap items-center gap-1.5">
                          {grp.objects.map((o) => (
                            <span
                              key={o.object_id}
                              className="text-[11px] px-2 py-0.5 rounded-md border"
                              style={{
                                background: 'var(--surface-2)',
                                borderColor: 'var(--border-subtle)',
                                color: 'var(--fg-primary)',
                              }}
                            >
                              {o.object_name}
                            </span>
                          ))}
                        </div>
                        {grp.edge_roles.length > 0 && (
                          <div className="pt-0.5">
                            <EdgeRoleBadges edgeRoles={grp.edge_roles} maxItems={5} />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {detail.shared_impacts.length > 0 && (
                <div className="pt-2 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                  <div className="text-[11px] font-bold" style={{ color: 'var(--fg-secondary)' }}>
                    宏观共享解释
                  </div>
                  {detail.shared_impacts.map((sh) => (
                    <div
                      key={sh.impact_id}
                      className="rounded-lg p-2 text-xs"
                      style={{ background: 'var(--surface-1-solid)', color: 'var(--fg-secondary)' }}
                    >
                      <strong>{sh.driver_name}</strong>（{sh.direction || '中性'}）：{sh.summary || sh.channel}
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* 4. Failure Diagnostics & Checkpoint Retry (strict confirm_paid_llm gate) */}
            {detail.checkpoint.has_failure && (
              <section
                className="rounded-xl border p-3.5 space-y-2.5"
                data-panel="news-retry-failed-card"
                style={{
                  background: 'rgba(239, 68, 68, 0.08)',
                  borderColor: 'rgba(239, 68, 68, 0.35)',
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-xs font-bold m-0 flex items-center gap-1.5" style={{ color: '#ef4444' }}>
                    <AlertTriangle size={14} />
                    失败任务诊断与单篇断点重试
                  </h4>
                  <span className="text-[11px] font-mono" style={{ color: 'var(--fg-muted)' }}>
                    source_low: {detail.checkpoint.source_low_succeeded ? '已完成' : '待补跑'} · screening:{' '}
                    {detail.checkpoint.screening_complete ? '已完成' : '待补跑'}
                  </span>
                </div>
                <p className="text-xs m-0" style={{ color: 'var(--fg-secondary)' }}>
                  失败摘要：{detail.checkpoint.failure_summary || '轻导航或筛选未完成'}
                </p>
                <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--fg-primary)' }}>
                  <input
                    type="checkbox"
                    data-control="retry-confirm-paid-llm"
                    checked={retryConfirm}
                    disabled={retrying}
                    onChange={(e) => setRetryConfirm(e.target.checked)}
                  />
                  <span>确认调用外部付费模型补跑失败环节（confirm_paid_llm=true，自动复用已完成阶段）</span>
                </label>
                <div>
                  <button
                    type="button"
                    data-action="submit-retry-failed"
                    className="quiet-button compact"
                    disabled={!retryConfirm || retrying}
                    onClick={() => void handleRetryFailed()}
                  >
                    <RotateCcw size={13} className={retrying ? 'animate-spin' : ''} />
                    <span>{retrying ? '正在断点续跑…' : '执行单篇断点重试'}</span>
                  </button>
                </div>
              </section>
            )}

            {/* 5. Embedded Multi-Turn On-Demand Deep Research Q&A */}
            <section
              className="rounded-xl border p-3.5 space-y-3"
              data-panel="drawer-on-demand-research"
              style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-bold m-0 flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                  <MessageSquare size={13} style={{ color: 'var(--accent)' }} />
                  内嵌按需精读问答（默认 Qwen，可切换 DeepSeek）
                </h4>
                {activeSlotBadge && (
                  <span
                    className="text-[11px] font-medium px-2 py-0.5 rounded-full border"
                    data-badge="drawer-slot-health"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      background: 'var(--surface-1-solid)',
                      color: (SLOT_STATUS_LABEL[activeSlotBadge.health_status] || SLOT_STATUS_LABEL.unverified).color,
                    }}
                  >
                    {activeSlotBadge.label}：
                    {(SLOT_STATUS_LABEL[activeSlotBadge.health_status] || SLOT_STATUS_LABEL.unverified).text}
                  </span>
                )}
              </div>

              {detail.research_answers.length > 0 && (
                <div className="space-y-2">
                  {detail.research_answers.map((ans) => (
                    <details
                      key={ans.research_id}
                      open={ans.research_id === parentId}
                      className="rounded-lg border p-2.5 text-xs"
                      style={{ background: 'var(--surface-1-solid)', borderColor: 'var(--border-subtle)' }}
                    >
                      <summary className="cursor-pointer font-semibold" style={{ color: 'var(--fg-primary)' }}>
                        [{ans.object_name}] {ans.question}
                      </summary>
                      <p className="mt-2 mb-1.5 whitespace-pre-wrap leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                        {ans.answer}
                      </p>
                      <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                        <span>模型：{ans.model || (ans.route ? researchRouteNames[ans.route] : '未记录')}</span>
                        {ans.route && (
                          <button
                            type="button"
                            className="quiet-button compact"
                            onClick={() => {
                              setSelectedObjectId(ans.object_id);
                              setParentId(ans.research_id);
                              setSelectedRoute(ans.route || 'qwen');
                            }}
                          >
                            继续此轮追问
                          </button>
                        )}
                      </div>
                    </details>
                  ))}
                </div>
              )}

              {navigableObjects.length === 0 ? (
                <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
                  请先对该新闻执行盘后轻导航，产生命中标准对象后即可发起按需精读追问。
                </p>
              ) : (
                <form className="space-y-2.5" onSubmit={(e) => void handleAskResearch(e)}>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <label className="inline-flex items-center gap-1.5">
                      <span style={{ color: 'var(--fg-muted)' }}>目标对象</span>
                      <select
                        aria-label="选择精读目标对象"
                        value={selectedObjectId}
                        disabled={asking || Boolean(parentId)}
                        onChange={(e) => setSelectedObjectId(e.target.value)}
                        className="rounded-lg border px-2 py-1 text-xs"
                        style={{
                          background: 'var(--surface-1-solid)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--fg-primary)',
                        }}
                      >
                        {navigableObjects.map((o) => (
                          <option key={o.object_id} value={o.object_id}>
                            {o.object_name}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="inline-flex items-center gap-1.5">
                      <span style={{ color: 'var(--fg-muted)' }}>精读模型</span>
                      <select
                        aria-label="选择按需精读模型路由"
                        data-control="drawer-research-route"
                        value={selectedRoute}
                        disabled={asking || Boolean(parentId)}
                        onChange={(e) => setSelectedRoute(e.target.value as ResearchRoute)}
                        className="rounded-lg border px-2 py-1 text-xs"
                        style={{
                          background: 'var(--surface-1-solid)',
                          borderColor: 'var(--border-subtle)',
                          color: 'var(--fg-primary)',
                        }}
                      >
                        {(routes?.routes ?? [
                          { id: 'qwen' as ResearchRoute, model: 'qwen3.7-flash', configured: true },
                          { id: 'deepseek' as ResearchRoute, model: 'deepseek-flash', configured: true },
                        ]).map((r) => (
                          <option key={r.id} value={r.id}>
                            {researchRouteNames[r.id]}
                            {r.id === (routes?.default_route || 'qwen') ? '（默认）' : ''}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>

                  <textarea
                    rows={2}
                    maxLength={32000}
                    data-control="drawer-research-question"
                    value={question}
                    disabled={asking}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder={parentId ? '输入针对本轮回答的追问…' : '输入针对选定对象的按需精读问题（仅基于原文与对象画像）…'}
                    className="w-full rounded-lg border p-2 text-xs outline-none"
                    style={{
                      background: 'var(--surface-1-solid)',
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--fg-primary)',
                    }}
                  />

                  <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--fg-primary)' }}>
                    <input
                      type="checkbox"
                      data-control="drawer-ask-confirm-paid-llm"
                      checked={askConfirm}
                      disabled={asking}
                      onChange={(e) => setAskConfirm(e.target.checked)}
                    />
                    <span>确认调用外部付费模型执行按需精读（confirm_paid_llm=true）</span>
                  </label>

                  <div className="flex items-center gap-2">
                    <button
                      type="submit"
                      data-action="submit-drawer-research-ask"
                      className="quiet-button compact"
                      disabled={asking || !askConfirm || !question.trim() || !selectedObjectId}
                    >
                      <Send size={13} />
                      <span>{asking ? '生成中…' : '发送按需精读'}</span>
                    </button>
                    {parentId && (
                      <button
                        type="button"
                        className="quiet-button compact"
                        disabled={asking}
                        onClick={() => setParentId(null)}
                      >
                        <CheckCircle2 size={13} />
                        <span>开启新对话</span>
                      </button>
                    )}
                  </div>
                </form>
              )}
            </section>

            {/* 6. Bottom ResearchActionBar & Clipboard-only Obsidian Card */}
            <div className="pt-1">
              <ResearchActionBar
                payload={{
                  kind: 'news',
                  title: news.title,
                  sourceSurface: '新闻情报 · 深读抽屉',
                  tradeDate: news.available_date || undefined,
                  availableDate: news.available_date || undefined,
                  summary: news.summary || news.content.slice(0, 200),
                  facts: [
                    { label: '来源', value: news.source_id },
                    { label: '分桶', value: detail.triage.bucket },
                    { label: 'available_date', value: news.available_date || '缺失' },
                    { label: '轻导航分组数', value: String(detail.navigation.groups.length) },
                  ],
                  citations: [
                    `${news.source_id} · news_id=${news.news_id} · ${news.time_scope_notice || '盘后研究口径'}`,
                  ],
                }}
              />
            </div>
          </>
        )}
    </div>
  );
}

export function NewsDetailDrawer({ newsId, onClose, onUpdated }: NewsDetailDrawerProps) {
  const [headerMeta, setHeaderMeta] = useState({
    title: '新闻深读抽屉',
    subtitle: '正在加载详情…',
  });

  return (
    <SlideOverDrawer
      open={Boolean(newsId)}
      onClose={onClose}
      widthClassName="w-full max-w-[760px]"
      title={headerMeta.title}
      subtitle={headerMeta.subtitle}
      ariaLabel="新闻深读与按需精读抽屉"
    >
      <NewsDetailBody
        newsId={newsId}
        onUpdated={onUpdated}
        onHeaderMetaChange={setHeaderMeta}
      />
    </SlideOverDrawer>
  );
}
