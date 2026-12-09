import { AlertTriangle, ArrowUpRight, History, ShieldCheck } from 'lucide-react';
import type { ResearchAttributionStock, ThemeReviewContext, ThemeReviewContextAttribution } from '../api/client';

const horizonOrder = [5, 10, 20];

const statusLabels: Record<string, string> = {
  observed: '历史验证可用',
  partial: '部分周期可验证',
  insufficient: '历史验证不足',
  no_history: '暂无历史验证',
  available: '可用',
  unavailable: '不可用',
};

const actionLabels: Record<string, string> = {
  observe: '观察',
  track: '跟踪',
  research: '研究',
  candidate: '候选',
  avoid: '规避',
};

function numberValue(value: unknown, suffix = '') {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `${parsed.toFixed(1)}${suffix}` : '-';
}

function statusClass(status: string) {
  if (status === 'observed' || status === 'available') return 'is-positive';
  if (status === 'partial') return 'is-warning';
  return 'is-muted';
}

function stockLabel(stock: ResearchAttributionStock) {
  return `${stock.stock_code || '未知股票'}${stock.stock_name ? ` ${stock.stock_name}` : ''}`;
}

function actionLabel(value?: string | null) {
  return actionLabels[value || ''] || value || '未记录';
}

function attributionLabel(
  attribution: ThemeReviewContextAttribution | undefined,
  horizon: { status?: string; basket_return_pct?: number | null } | undefined,
) {
  if (attribution?.status === 'available' || attribution?.status === 'partial') {
    return `${numberValue(attribution.coverage_pct, '%')} 归因`;
  }
  if (horizon?.status === 'settled' && horizon.basket_return_pct != null && attribution) {
    return '已结算，归因明细缺失';
  }
  return '归因不足';
}

export function ThemeReviewContextPanel({
  context,
  compact = false,
  onOpenResearchEvent,
  onPickStock,
}: {
  context?: ThemeReviewContext | null;
  compact?: boolean;
  onOpenResearchEvent: (researchEventId: string, context?: {
    domainId?: string;
    themeId?: string;
    snapshotDate?: string;
  }) => void;
  onPickStock?: (stockCode: string, context?: {
    domainId?: string;
    themeId?: string;
    snapshotDate?: string;
    actionLabel?: string;
    contributionPctPoints?: number | null;
    forwardReturnPct?: number | null;
  }) => void;
}) {
  if (!context) return null;
  const range = context.source_date_range;
  return (
    <section className={`theme-review-context${compact ? ' compact' : ''}`} aria-label="题材历史验证">
      <div className="theme-review-context-head">
        <div>
          <span className="theme-review-context-title"><History size={15} />历史验证</span>
          <small>
            截至 {context.before_trade_date} · 事件 {context.event_count} 个
            {range?.min_event_date && range?.max_event_date ? ` · ${range.min_event_date} 至 ${range.max_event_date}` : ''}
          </small>
        </div>
        <strong className={statusClass(context.status)}>{statusLabels[context.status] || context.label}</strong>
      </div>
      <div className="theme-review-context-grid">
        {horizonOrder.map((horizon) => {
          const row = context.horizons?.[String(horizon)];
          const robustness = row?.conclusion_robustness;
          return (
            <div className="theme-review-context-card" key={horizon}>
              <div>
                <strong>T+{horizon}</strong>
                <span className={statusClass(row?.status || 'insufficient')}>{statusLabels[row?.status || 'insufficient'] || '不可用'}</span>
              </div>
              <small>结算 {row?.settled_event_count ?? 0}/{row?.event_count ?? context.event_count} · 覆盖 {numberValue(row?.coverage_pct, '%')}</small>
              <p>超额 {numberValue(row?.average_excess_return_pct, '%')} · 胜率 {numberValue(row?.benchmark_win_rate_pct, '%')}</p>
              <em>
                成本后 {robustness?.robust_rate_pct == null ? '-' : `${numberValue(robustness.robust_rate_pct)}% 保持方向`}
              </em>
            </div>
          );
        })}
      </div>
      <details className="theme-review-context-details">
        <summary><ShieldCheck size={14} />查看验证口径与来源</summary>
        <p>{context.reason}</p>
        <p>{context.policy?.disclaimer || '历史验证只作为参考，不改变当前评分和动作信号。'}</p>
        <div className="theme-review-context-policy">
          <span><ShieldCheck size={13} />只读派生</span>
          <span>{context.policy?.future_data_used === false ? '不使用未来数据' : '未来数据状态未标注'}</span>
          <span>{context.policy?.unsettled_excluded_from_metrics ? '未结算不计入指标' : '结算过滤未标注'}</span>
        </div>
        {context.events.length > 0 ? (
          <div className="theme-review-context-events">
            <span className="theme-review-context-events-title">历史研究事件</span>
            {context.events.slice(0, compact ? 3 : 8).map((event) => (
              <div className="theme-review-context-event" key={event.research_event_id}>
                <div>
                  <strong>{event.event_date || '日期未标注'} · {event.theme_name || context.theme_id}</strong>
                  <small>{event.research_event_id}</small>
                  <span>
                    {horizonOrder.map((horizon) => `T+${horizon} ${event.horizons?.[String(horizon)]?.status || 'missing'}`).join(' · ')}
                  </span>
                  <div className="theme-review-context-event-signal">
                    <span>
                      事件日信号 {event.action_signal?.matched_stock_count ?? 0}/{event.action_signal?.basket_stock_count ?? 0}
                      {event.action_signal?.coverage_pct != null ? ` · ${numberValue(event.action_signal.coverage_pct, '%')}` : ''}
                    </span>
                    <span>
                      {Object.entries(event.action_signal?.action_label_counts || {})
                        .map(([label, count]) => `${actionLabel(label)} ${count}`)
                        .join(' · ') || '动作未记录'}
                    </span>
                  </div>
                  <details className="theme-review-context-event-attribution">
                    <summary>查看个股归因与动作信号</summary>
                    <div className="theme-review-context-event-signal-detail">
                      <span>信号来源：{event.action_signal?.source_table || '未记录'}</span>
                      <span>动作覆盖：{event.action_signal?.coverage_pct == null ? '-' : numberValue(event.action_signal.coverage_pct, '%')}</span>
                    </div>
                    {!!event.action_signal?.signals?.length && (
                      <div className="theme-review-context-signal-list">
                        {event.action_signal.signals.map((signal) => (
                          <div key={signal.source_snapshot_id || `${event.research_event_id}-${signal.stock_code}`}>
                            <span>{signal.stock_code} {signal.stock_name || ''}</span>
                            <strong>{actionLabel(signal.action_label)}</strong>
                            <small>评分 {numberValue(signal.total_score)} · {signal.scope_status || '范围未标注'}</small>
                          </div>
                        ))}
                      </div>
                    )}
                    <div className="theme-review-context-attribution-grid">
                      {horizonOrder.map((horizon) => {
                        const outcome = event.horizons?.[String(horizon)];
                        const attribution = outcome?.attribution;
                        const rows = [
                          ...(attribution?.top_contributors || []).map((stock) => ({ stock, kind: '贡献' })),
                          ...(attribution?.top_drags || []).map((stock) => ({ stock, kind: '拖累' })),
                        ];
                        return (
                          <div className="theme-review-context-attribution" key={horizon}>
                            <div>
                              <strong>T+{horizon}</strong>
                              <span className={statusClass(attribution?.status || 'insufficient')}>
                                {attributionLabel(attribution, outcome)}
                              </span>
                            </div>
                            {outcome?.settlement_trade_date && (
                              <small>实际结算日 {outcome.settlement_trade_date}</small>
                            )}
                            {rows.length ? rows.slice(0, compact ? 3 : 6).map(({ stock, kind }) => (
                              onPickStock && stock.stock_code ? (
                                <button
                                  type="button"
                                  className={`theme-review-context-stock-link ${kind === '拖累' ? 'is-drag' : ''}`}
                                  key={`${kind}-${stock.stock_code}`}
                                  onClick={() => onPickStock(stock.stock_code as string, {
                                    domainId: event.domain_id || context.domain_id,
                                    themeId: event.theme_id || context.theme_id,
                                    snapshotDate: event.event_date,
                                    actionLabel: event.action_signal?.signals?.find((signal) => signal.stock_code === stock.stock_code)?.action_label || undefined,
                                    contributionPctPoints: stock.contribution_pct,
                                    forwardReturnPct: stock.return_pct,
                                  })}
                                >
                                  <span>{kind} · {stockLabel(stock)}</span>
                                  <strong>{numberValue(stock.contribution_pct, '%')}</strong>
                                </button>
                              ) : (
                                <div className={`theme-review-context-stock-row ${kind === '拖累' ? 'is-drag' : ''}`} key={`${kind}-${stock.stock_code}`}>
                                  <span>{kind} · {stockLabel(stock)}</span>
                                  <strong>{numberValue(stock.contribution_pct, '%')}</strong>
                                </div>
                              )
                            )) : <small>暂无个股归因</small>}
                            {attribution?.top1_abs_concentration_pct != null && (
                              <small>单票集中度 {numberValue(attribution.top1_abs_concentration_pct, '%')}</small>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </details>
                </div>
                <button
                  type="button"
                  className="theme-review-context-event-link"
                  onClick={() => onOpenResearchEvent(event.research_event_id, {
                    domainId: event.domain_id || context.domain_id,
                    themeId: event.theme_id || context.theme_id,
                    snapshotDate: event.event_date,
                  })}
                >
                  <ArrowUpRight size={13} />查看事件
                </button>
              </div>
            ))}
            {context.events.length > (compact ? 3 : 8) && <small>其余 {context.events.length - (compact ? 3 : 8)} 个事件可在题材详情中查看。</small>}
          </div>
        ) : (
          <small><AlertTriangle size={13} />暂无来源事件</small>
        )}
      </details>
    </section>
  );
}
