import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  TrendingUp,
} from 'lucide-react';
import {
  fetchLlmSlotHealth,
  type LlmSlotHealthData,
  type ResearchBasketReturn,
  type ResearchEventAiReport,
  type ResearchEventDetail,
  type ResearchEventExplanation,
  type ResearchReviewSummary,
} from '../../api/client';
import { SlideOverDrawer } from '../../components/ui';

const ResearchNoteAndSignalsCard = lazy(() => import('../../components/research/ResearchNoteAndSignalsCard'));
import { formatReturnPct, researchSourceBadge, returnColor } from './researchFormatters';
import type { StockResearchContext } from './useStockResearchState';

function ForwardCurveSvg({ row }: { row: ResearchBasketReturn | null }) {
  const points = useMemo(() => {
    const raw = row?.detail?.curve ?? [];
    return raw.filter(
      (pt) => pt && (pt.basket_return_pct != null || pt.benchmark_return_pct != null),
    );
  }, [row]);

  if (points.length < 2) {
    return (
      <p className="text-xs m-0" style={{ color: 'var(--fg-muted)' }}>
        完成 T+5/10/20 结算且具备至少 2 个交易日行情后，将自动绘制组合 vs 基准纯 SVG 收益对比曲线。
      </p>
    );
  }

  const allVals = points.flatMap((pt) => [
    Number(pt.basket_return_pct ?? 0),
    Number(pt.benchmark_return_pct ?? 0),
  ]);
  const minV = Math.min(0, ...allVals);
  const maxV = Math.max(0, ...allVals);
  const span = Math.max(0.5, maxV - minV);

  const width = 560;
  const height = 168;
  const padL = 40;
  const padR = 14;
  const padT = 14;
  const padB = 24;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const toX = (idx: number) => padL + (idx / Math.max(1, points.length - 1)) * plotW;
  const toY = (val: number) => padT + ((maxV - val) / span) * plotH;

  const basketPath = points
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${toX(idx).toFixed(1)} ${toY(Number(pt.basket_return_pct ?? 0)).toFixed(1)}`)
    .join(' ');
  const benchPath = points
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${toX(idx).toFixed(1)} ${toY(Number(pt.benchmark_return_pct ?? 0)).toFixed(1)}`)
    .join(' ');
  const zeroY = toY(0);

  return (
    <div className="space-y-1.5" data-panel="research-drawer-curve-svg">
      <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
        <span>T+{row?.horizon_days ?? '-'} 组合 vs 基准收益曲线（纯 SVG · 0 canvas）</span>
        <span className="inline-flex items-center gap-3">
          <span style={{ color: 'var(--accent)' }}>● 组合篮子</span>
          <span style={{ color: 'var(--fg-muted)' }}>--- 沪深300基准</span>
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-44 rounded-xl border block"
        style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
        role="img"
        aria-label="研究事件组合与基准收益对比曲线"
      >
        <line
          x1={padL}
          x2={width - padR}
          y1={zeroY}
          y2={zeroY}
          stroke="var(--border-strong)"
          strokeDasharray="3 3"
          strokeWidth="1"
        />
        <text x={padL - 5} y={padT + 4} textAnchor="end" fontSize="9" fill="var(--fg-muted)">
          {maxV.toFixed(1)}%
        </text>
        <text x={padL - 5} y={zeroY + 3} textAnchor="end" fontSize="9" fill="var(--fg-muted)">
          0%
        </text>
        <text x={padL - 5} y={height - padB} textAnchor="end" fontSize="9" fill="var(--fg-muted)">
          {minV.toFixed(1)}%
        </text>
        <path d={benchPath} fill="none" stroke="var(--fg-muted)" strokeWidth="1.5" strokeDasharray="4 3" />
        <path d={basketPath} fill="none" stroke="var(--accent)" strokeWidth="2.2" />
        <text x={padL} y={height - 6} fontSize="9" fill="var(--fg-muted)">
          T+0
        </text>
        <text x={width - padR} y={height - 6} textAnchor="end" fontSize="9" fill="var(--fg-muted)">
          T+{points[points.length - 1]?.day_index ?? points.length - 1}
        </text>
      </svg>
    </div>
  );
}

export interface ResearchEventDrawerProps {
  open: boolean;
  onClose: () => void;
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
  onSettle: (eventId: string) => void;
  settlementLoading: boolean;
  settlementError: string | null;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
}

export function ResearchEventDrawer({
  open,
  onClose,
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
  onSettle,
  settlementLoading,
  settlementError,
  onPickStock,
}: ResearchEventDrawerProps) {
  const [confirmPaidLlm, setConfirmPaidLlm] = useState(false);
  const [slotHealth, setSlotHealth] = useState<LlmSlotHealthData | null>(null);
  const [feedbackComment, setFeedbackComment] = useState('');

  const event = detail?.event ?? null;
  const basket = detail?.basket ?? [];
  const returns = detail?.returns ?? [];
  const eventId = event?.research_event_id ?? '';

  useEffect(() => {
    setConfirmPaidLlm(false);
    setFeedbackComment('');
  }, [eventId, open]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    fetchLlmSlotHealth()
      .then((res) => {
        if (active) setSlotHealth(res);
      })
      .catch(() => {
        if (active) setSlotHealth(null);
      });
    return () => {
      active = false;
    };
  }, [open, aiReportGenerating]);

  const primaryReturn = useMemo(() => {
    const withCurve = [...returns].filter((r) => (r.detail?.curve ?? []).length > 1);
    const settled = withCurve.filter((r) => r.status === 'settled').sort((a, b) => b.horizon_days - a.horizon_days);
    if (settled[0]) return settled[0];
    if (withCurve[0]) return withCurve.sort((a, b) => b.horizon_days - a.horizon_days)[0];
    return [...returns].sort((a, b) => b.horizon_days - a.horizon_days)[0] ?? null;
  }, [returns]);

  const meta = (event?.metadata ?? {}) as Record<string, unknown>;
  const eventTitle = String(meta.title || meta.theme_name || event?.theme_id || eventId || '研究假设详情');
  const sourceSurface = typeof meta.source_surface === 'string' ? meta.source_surface : undefined;
  const srcBadge = researchSourceBadge(event?.event_type, sourceSurface);
  const hypothesisNote = String(meta.hypothesis_note || event?.user_note || '').trim();
  const attributionStocks = primaryReturn?.detail?.stocks ?? [];

  const primarySlots = useMemo(
    () => (slotHealth?.slots ?? []).filter((s) => s.configured).slice(0, 3),
    [slotHealth],
  );

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title={eventTitle}
      subtitle={
        event
          ? `${event.research_event_id} · 入场日 ${event.event_time.slice(0, 10)} · 作用域 ${event.universe_snapshot_id || 'qdc_native_all_a'}`
          : '正在加载研究事件详情…'
      }
      widthClassName="w-full max-w-[740px]"
      ariaLabel="研究假设深读与 AI 复盘抽屉"
      headerExtra={
        eventId ? (
          <button
            type="button"
            className="quiet-button"
            data-action="drawer-settle-event"
            disabled={settlementLoading}
            onClick={() => onSettle(eventId)}
          >
            <RefreshCw size={13} className={settlementLoading ? 'animate-spin' : ''} />
            <span>{settlementLoading ? '结算中…' : 'T+5/10/20 结算'}</span>
          </button>
        ) : undefined
      }
    >
      {!event ? (
        <p className="text-xs" style={{ color: 'var(--fg-muted)' }}>
          请选择左侧假设台账中的任意研究事件。
        </p>
      ) : (
        <div className="space-y-4" data-panel="research-event-drawer-body">
          {/* Top metadata & hypothesis note */}
          <div
            className="rounded-xl border p-3 text-xs space-y-2"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="px-2 py-0.5 rounded-full font-medium"
                style={{ background: srcBadge.bg, color: srcBadge.color }}
              >
                {srcBadge.label}
              </span>
              {event.domain_id && (
                <span style={{ color: 'var(--fg-secondary)' }}>领域：{event.domain_id}</span>
              )}
              {event.theme_id && (
                <span style={{ color: 'var(--fg-secondary)' }}>节点：{event.theme_id}</span>
              )}
              <span style={{ color: 'var(--fg-muted)' }}>
                状态：{event.scope_status || 'qdc_native'} · 标的 {basket.length} 只
              </span>
            </div>
            {hypothesisNote && (
              <p className="m-0 leading-relaxed" style={{ color: 'var(--fg-primary)' }}>
                {hypothesisNote}
              </p>
            )}
            {settlementError && <p className="quality-error m-0">{settlementError}</p>}
          </div>

          {eventId && (
            <Suspense fallback={null}>
              <ResearchNoteAndSignalsCard
                subjectType="research_event"
                subjectKey={eventId}
                subjectTitle={eventTitle}
                obsidianKind="theme"
                domainId={event.domain_id || undefined}
                symbols={basket.map((b) => b.stock_code)}
                compact
              />
            </Suspense>
          )}

          {/* T+5 / T+10 / T+20 Horizon Cards */}
          <div className="grid grid-cols-3 gap-2.5">
            {[5, 10, 20].map((horizon) => {
              const row = returns.find((r) => Number(r.horizon_days) === horizon);
              return (
                <div
                  key={horizon}
                  className="rounded-xl border p-3 text-xs space-y-1 tabular"
                  style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
                >
                  <div className="flex items-center justify-between">
                    <strong style={{ color: 'var(--fg-primary)' }}>T+{horizon}</strong>
                    <span className="text-[10px]" style={{ color: 'var(--fg-muted)' }}>
                      {row?.status === 'settled' ? '已结算' : row?.status === 'ongoing' ? '进行中' : '待结算'}
                    </span>
                  </div>
                  <div className="text-base font-bold" style={{ color: returnColor(row?.basket_return_pct) }}>
                    {formatReturnPct(row?.basket_return_pct)}
                  </div>
                  <div className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    超额 <span style={{ color: returnColor(row?.excess_return_pct) }}>{formatReturnPct(row?.excess_return_pct)}</span>
                    {' · '}回撤 {formatReturnPct(row?.max_drawdown_pct)}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Pure SVG return curve */}
          <ForwardCurveSvg row={primaryReturn} />

          {/* Basket & Stock Attribution */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <strong className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                <TrendingUp size={14} />
                持仓篮子与个股归因（{basket.length} 只）
              </strong>
              <span style={{ color: 'var(--fg-muted)' }}>点击个股跳转深度尽调台</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs border-collapse tabular">
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-subtle)', color: 'var(--fg-muted)' }}>
                    <th className="text-left py-1.5 pr-2">标的</th>
                    <th className="text-right py-1.5 pr-2">权重</th>
                    <th className="text-right py-1.5 pr-2">基准价</th>
                    <th className="text-right py-1.5 pr-2">区间收益</th>
                    <th className="text-right py-1.5">贡献度</th>
                  </tr>
                </thead>
                <tbody>
                  {basket.map((item) => {
                    const attr = attributionStocks.find((s) => s.stock_code === item.stock_code);
                    return (
                      <tr key={item.stock_code} style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <td className="py-1.5 pr-2">
                          <button
                            type="button"
                            className="underline font-medium cursor-pointer bg-transparent border-0 p-0"
                            style={{ color: 'var(--accent)' }}
                            onClick={() => {
                              onClose();
                              onPickStock(item.stock_code, {
                                domainId: event.domain_id || undefined,
                                themeId: event.theme_id || undefined,
                                snapshotDate: event.event_time.slice(0, 10),
                              });
                            }}
                          >
                            {item.stock_code} {item.stock_name || ''}
                          </button>
                        </td>
                        <td className="py-1.5 pr-2 text-right" style={{ color: 'var(--fg-secondary)' }}>
                          {(Number(item.weight ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-1.5 pr-2 text-right" style={{ color: 'var(--fg-secondary)' }}>
                          {item.entry_price != null ? Number(item.entry_price).toFixed(2) : '-'}
                        </td>
                        <td className="py-1.5 pr-2 text-right font-medium" style={{ color: returnColor(attr?.return_pct) }}>
                          {formatReturnPct(attr?.return_pct)}
                        </td>
                        <td className="py-1.5 text-right" style={{ color: returnColor(attr?.contribution_pct) }}>
                          {formatReturnPct(attr?.contribution_pct)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Rule Explanation Summary */}
          <div
            className="rounded-xl border p-3 text-xs space-y-1.5"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <strong style={{ color: 'var(--fg-primary)' }}>规则复盘解释与证据摘要</strong>
            {explanationLoading && <p className="m-0" style={{ color: 'var(--fg-muted)' }}>加载规则解释中…</p>}
            {explanationError && <p className="quality-error m-0">{explanationError}</p>}
            {explanation ? (
              <div className="space-y-1">
                <p className="m-0 leading-relaxed" style={{ color: 'var(--fg-secondary)' }}>
                  {explanation.conclusion?.reason || explanation.conclusion?.label || reviewSummary?.conclusion?.reason || reviewSummary?.status_label || '已完成结构化归档。'}
                </p>
                {(explanation.risk_flags ?? []).length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {explanation.risk_flags.slice(0, 5).map((flag, i) => (
                      <span
                        key={`${flag.code ?? i}`}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px]"
                        style={{ background: 'rgba(245, 158, 11, 0.14)', color: 'var(--gold)' }}
                      >
                        <AlertTriangle size={11} />
                        {flag.label || flag.detail}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              !explanationLoading && (
                <p className="m-0" style={{ color: 'var(--fg-muted)' }}>
                  暂无附加规则解释记录，结算收益后可随时查看归因或触发受控 AI 复盘。
                </p>
              )
            )}
          </div>

          {/* Controlled Paid LLM AI Review Report (confirm_paid_llm + sanitized slot_health) */}
          <div
            className="rounded-xl border p-3.5 text-xs space-y-3"
            data-panel="research-ai-report-gate"
            style={{ background: 'var(--surface-2)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="inline-flex items-center gap-1.5" style={{ color: 'var(--fg-primary)' }}>
                <Sparkles size={14} style={{ color: 'var(--accent)' }} />
                AI 事件复盘报告（付费 LLM 确认门禁）
              </strong>
              <div className="flex flex-wrap items-center gap-1.5" data-panel="research-slot-health-badges">
                {primarySlots.length > 0 ? (
                  primarySlots.map((slot) => {
                    const isHealthy = slot.health_status === 'healthy';
                    const isErr = slot.health_status.includes('402') || slot.health_status.includes('403') || slot.health_status.includes('429');
                    return (
                      <span
                        key={`${slot.provider}-${slot.slot_index}`}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] border"
                        style={{
                          borderColor: 'var(--border-subtle)',
                          background: isHealthy
                            ? 'rgba(16, 185, 129, 0.14)'
                            : isErr
                              ? 'rgba(239, 68, 68, 0.14)'
                              : 'var(--surface-1)',
                          color: isHealthy ? 'var(--up)' : isErr ? 'var(--down)' : 'var(--fg-muted)',
                        }}
                      >
                        <Cpu size={10} />
                        {slot.label}: {slot.health_status}
                      </span>
                    );
                  })
                ) : (
                  <span className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                    槽位状态：脱敏只读
                  </span>
                )}
              </div>
            </div>

            <label className="flex items-start gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                data-control="confirm-paid-llm-ai-report"
                checked={confirmPaidLlm}
                onChange={(e) => setConfirmPaidLlm(e.target.checked)}
                className="mt-0.5"
              />
              <span style={{ color: 'var(--fg-secondary)' }}>
                我已明确知晓并确认本次点击将触发付费外部 LLM 调用（<code>confirm_paid_llm=true</code>）；未勾选时按钮保持禁用且后端返回 HTTP 403（0 LLM 费用）。
              </span>
            </label>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="quiet-button"
                data-action="generate-event-ai-report"
                disabled={!confirmPaidLlm || aiReportGenerating}
                onClick={() => {
                  if (!confirmPaidLlm) return;
                  onGenerateAiReport(true);
                }}
                style={
                  confirmPaidLlm
                    ? { background: 'var(--accent)', color: '#ffffff', borderColor: 'var(--accent)' }
                    : undefined
                }
              >
                <Sparkles size={13} />
                <span>{aiReportGenerating ? '生成复盘报告中…' : '确认并生成 AI 复盘报告'}</span>
              </button>
              {!confirmPaidLlm && (
                <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: 'var(--gold)' }}>
                  <ShieldAlert size={12} />
                  未勾选确认门禁，已拦截外发（llm_calls=0）
                </span>
              )}
            </div>

            {aiReportLoading && <p className="m-0" style={{ color: 'var(--fg-muted)' }}>正在读取已保存的 AI 复盘报告…</p>}
            {aiReportError && <p className="quality-error m-0">{aiReportError}</p>}

            {aiReport && (
              <div
                className="rounded-lg border p-3 space-y-2"
                style={{ background: 'var(--surface-1)', borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  <span>{aiReport.caption || `${aiReport.model || 'LLM'} · ${aiReport.persisted_at || ''}`}</span>
                  <span className="inline-flex items-center gap-1" style={{ color: 'var(--up)' }}>
                    <CheckCircle2 size={11} /> 已归档
                  </span>
                </div>
                <div className="whitespace-pre-wrap leading-relaxed" style={{ color: 'var(--fg-primary)' }}>
                  {aiReport.content}
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <input
                    type="text"
                    value={feedbackComment}
                    onChange={(e) => setFeedbackComment(e.target.value)}
                    placeholder="可选反馈备注…"
                    className="rounded border px-2 py-1 text-xs flex-1 min-w-[140px]"
                  />
                  <button
                    type="button"
                    className="quiet-button"
                    disabled={aiReportFeedbackSaving}
                    onClick={() => onSubmitAiReportFeedback('helpful', feedbackComment)}
                  >
                    <ThumbsUp size={12} /> 有帮助
                  </button>
                  <button
                    type="button"
                    className="quiet-button"
                    disabled={aiReportFeedbackSaving}
                    onClick={() => onSubmitAiReportFeedback('needs_revision', feedbackComment)}
                  >
                    <ThumbsDown size={12} /> 待改进
                  </button>
                </div>
                {aiReportFeedbackError && <p className="quality-error m-0">{aiReportFeedbackError}</p>}
              </div>
            )}
          </div>
        </div>
      )}
    </SlideOverDrawer>
  );
}
