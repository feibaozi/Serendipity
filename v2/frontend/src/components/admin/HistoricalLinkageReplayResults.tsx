import { lazy, Suspense } from 'react';
import {
  type HistoricalResearchEventConfirmation,
  type HistoricalResearchEventLinkage,
  type HistoricalResearchEventPreview,
  type HistoricalScoringLinkageReplay,
} from '../../api/client';
import { textValue } from '../../utils/display';

const HistoricalLinkageReplayChart = lazy(() => import('../HistoricalLinkageReplayChart').then((module) => ({ default: module.HistoricalLinkageReplayChart })));

function numberValue(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '' || value === '-') return '-';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

type HistoricalLinkageReplayResultsProps = {
  replay: HistoricalScoringLinkageReplay;
  researchEventLinkage: HistoricalResearchEventLinkage | null;
  researchEventLinkageError: string | null;
  recognitionDates: Record<string, string>;
  onRecognitionDateChange: (previewId: string, date: string) => void;
  confirmingId: string | null;
  onConfirm: (event: HistoricalResearchEventPreview) => void;
  confirmation: HistoricalResearchEventConfirmation | null;
  confirmationError: string | null;
};

export function HistoricalLinkageReplayResults({
  replay,
  researchEventLinkage,
  researchEventLinkageError,
  recognitionDates,
  onRecognitionDateChange,
  confirmingId,
  onConfirm,
  confirmation,
  confirmationError,
}: HistoricalLinkageReplayResultsProps) {
  return (
    <>
      <div className='historical-decision-recompute-summary'>
        <span>状态 <strong>{replay.status === 'succeeded' ? '完成' : replay.status === 'partial' ? '部分完成' : '阻断'}</strong></span>
        <span>区间 {replay.start_date} → {replay.end_date}</span>
        <span>范围口径 {replay.universe_snapshot_id || 'qdc_native_all_a'}</span>
        <span>交易日 {replay.expected_date_count}</span>
        <span>严格可用 {replay.strict_ready_date_count}</span>
        <span>题材 {replay.theme_count}</span>
        <span>信号 {replay.signal_count}</span>
        <span>阶段变化 {replay.transition_count}</span>
        <span>写入 {replay.writes_performed ? '是' : '否'}</span>
      </div>
      <div className='historical-linkage-version-contract'>
        版本链已对齐 · 题材 {replay.version_contract.theme_score_version} · 阶段 {replay.version_contract.theme_stage_version} · 动作 {replay.version_contract.trade_signal_version}
      </div>
      <div className={`historical-linkage-acceptance ${replay.acceptance.can_materialize_formal ? 'is-ready' : 'is-blocked'}`}>
        <strong>{replay.acceptance.can_materialize_formal ? '回放验收通过，可进入正式物化评估' : '回放验收未通过，暂不进行正式物化'}</strong>
        {!replay.acceptance.can_materialize_formal && <span>缺少：{replay.acceptance.blocking_reasons.join('、') || '未满足完整条件'}</span>}
      </div>
      {replay.blocking_reasons.length > 0 && <p className='quality-domain-gap'>阻断原因：{replay.blocking_reasons.slice(0, 8).join('、')}</p>}
      {researchEventLinkageError && <p className='quality-error'>{researchEventLinkageError}</p>}
      {researchEventLinkage && (
        <div className='historical-research-event-preview'>
          <div className='historical-linkage-replay-lifecycle-heading'>
            <strong>研究事件候选</strong>
            <small>{researchEventLinkage.event_count} 条候选，需逐条确认后写入正式研究事件表</small>
          </div>
          <div className='historical-research-event-preview-summary'>
            <span>状态 {researchEventLinkage.status}</span>
            <span>时间 {researchEventLinkage.start_date} → {researchEventLinkage.end_date}</span>
            <span>写入 {researchEventLinkage.writes_performed ? '是' : '否'}</span>
            <span>未来数据 {researchEventLinkage.future_data_used ? '是' : '否'}</span>
            <span>来源 {researchEventLinkage.source_mode === 'formal_materialized_snapshots' ? '正式物化快照' : '只读回放'}</span>
            <span>物化覆盖 {researchEventLinkage.formal_materialization_confirmed ? '通过' : '阻断'}</span>
          </div>
          {researchEventLinkage.blocking_reasons.length > 0 && <p className='quality-domain-gap'>预览阻断原因：{researchEventLinkage.blocking_reasons.slice(0, 8).join('、')}</p>}
          <div className='historical-research-event-preview-list'>
            {researchEventLinkage.events.slice(0, 50).map((event) => {
              const recognitionDate = recognitionDates[event.preview_id] || event.event_date;
              const confirmationKey = `${event.preview_id}:${recognitionDate}`;
              return (
                <details key={event.preview_id}>
                  <summary>{event.theme_name || event.theme_id} · {event.stock_code} {event.stock_name || ''} · {event.status}</summary>
                  <div className='historical-research-event-preview-detail'>
                    <div className='historical-linkage-replay-lifecycle-stats'>
                      <span>首次 {event.lifecycle.first_signal_date || '-'}</span>
                      <span>最近 {event.lifecycle.last_signal_date || '-'}</span>
                      <span>活跃 {event.lifecycle.active_days} 日</span>
                      <span>连续 {event.lifecycle.current_streak} 日</span>
                      <span>重现 {event.lifecycle.reentry_count} 次</span>
                      <span>当前动作 {event.lifecycle.current_action_label || '-'}</span>
                      <span>峰值动作 {event.lifecycle.peak_action_label || '-'}</span>
                    </div>
                    <div className='historical-research-event-preview-timeline'>
                      {event.timeline.map((point) => (
                        <span key={`${event.preview_id}-${point.trade_date}`}>
                          {point.trade_date} · {point.action_label || '-'} · 题材 {numberValue(point.theme_score, 2)} · 阶段 {point.stage_label || '-'} · 产业链 {numberValue(point.chain_score, 2)}
                        </span>
                      ))}
                    </div>
                    <div className='historical-research-event-preview-actions'>
                      <label className='historical-research-event-date-picker'>
                        <span>识别日</span>
                        <select aria-label={`${event.theme_name || event.theme_id} ${event.stock_code} 历史识别日`} value={recognitionDate} onChange={(change) => onRecognitionDateChange(event.preview_id, change.target.value)}>
                          {event.timeline.map((point) => (
                            <option key={`${event.preview_id}-recognition-${point.trade_date}`} value={point.trade_date}>
                              {point.trade_date} · {point.trade_date === event.event_date ? '首发' : '滞后'} · {point.action_label || '-'}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button type='button' className='quiet-button' disabled={confirmingId === confirmationKey} onClick={() => onConfirm(event)}>
                        {confirmingId === confirmationKey ? '写入中' : `按${recognitionDate === event.event_date ? '首发' : '滞后'}日创建`}
                      </button>
                      {confirmation?.preview_id === event.preview_id && (
                        <small className='quality-success'>
                          {confirmation.already_exists ? '该研究事件已存在，未重复创建：' : '已创建正式研究事件：'}
                          {confirmation.event.research_event_id}
                        </small>
                      )}
                    </div>
                    <small className='muted'>来源：{event.evidence.source_ids.join('、')}；质量：{event.evidence.quality_statuses.join('、') || '-'}；收益待后续结算</small>
                  </div>
                </details>
              );
            })}
          </div>
          {confirmationError && <p className='quality-error'>{confirmationError}</p>}
        </div>
      )}
      <Suspense fallback={<small className='muted'>正在加载联动趋势图…</small>}>
        <HistoricalLinkageReplayChart replay={replay} />
      </Suspense>
      <div className='historical-linkage-replay-lifecycle-summary'>
        <div className='historical-linkage-replay-lifecycle-heading'>
          <strong>信号生命周期</strong>
          <small>阻断日期不计入连续性；真实可用日的无信号会记录为退出。</small>
        </div>
        <div className='historical-linkage-replay-lifecycle-metrics'>
          {replay.daily_signal_activity.map((activity) => (
            <div className='historical-linkage-replay-lifecycle-day' key={activity.trade_date}>
              <strong>{activity.trade_date}</strong>
              <span>新增 {activity.new_signal_count}</span>
              <span>延续 {activity.retained_signal_count}</span>
              <span>退出 {activity.exited_signal_count}</span>
              <span>重现 {activity.reactivated_signal_count}</span>
              <span>升级 {activity.action_upgrade_count} / 降级 {activity.action_downgrade_count}</span>
            </div>
          ))}
        </div>
      </div>
      <div className='historical-linkage-replay-daily-grid'>
        {replay.daily.map((day) => (
          <div className='historical-linkage-replay-day' key={day.trade_date}>
            <strong>{day.trade_date}</strong>
            <span>{day.strict_ready ? '输入通过' : '输入阻断'}</span>
            <span>题材 {day.theme_count ?? 0}</span>
            <span>信号 {day.signal_count ?? 0}</span>
            {(day.blocking_reasons ?? []).length > 0 && <small>{(day.blocking_reasons ?? []).slice(0, 2).join('、')}</small>}
          </div>
        ))}
      </div>
      <div className='historical-linkage-replay-series'>
        {replay.theme_series.map((series) => (
          <details key={series.theme_id}>
            <summary>{series.theme_name || series.theme_id} · {series.point_count} 日 · 信号 {series.signal_days} 日 · 阶段变化 {series.stage_transition_count}</summary>
            <div className='historical-linkage-replay-series-detail'>
              <div className='historical-decision-recompute-detail'>
                <span>评分区间 {numberValue(series.score_min, 2)} - {numberValue(series.score_max, 2)}</span>
                <span>首次信号 {series.first_signal_date || '-'}</span>
              </div>
              <div className='historical-linkage-replay-lifecycle-stats'>
                <span>当前活跃 {series.active_signal_count}</span>
                <span>新增 {series.new_signal_count}</span>
                <span>延续 {series.retained_signal_count}</span>
                <span>退出 {series.exited_signal_count}</span>
                <span>重现 {series.reactivated_signal_count}</span>
                <span>动作升级 {series.action_upgrade_count}</span>
                <span>动作降级 {series.action_downgrade_count}</span>
              </div>
              {series.signal_lifecycle.length > 0 && (
                <details className='historical-linkage-replay-lifecycle-details'>
                  <summary>查看个股信号生命周期（{series.signal_lifecycle.length}）</summary>
                  <div className='historical-linkage-replay-lifecycle-table'>
                    {series.signal_lifecycle.slice(0, 50).map((item) => (
                      <div className='historical-linkage-replay-lifecycle-row' key={`${series.theme_id}-${item.stock_code}`}>
                        <strong>{item.stock_code} {item.stock_name || ''}</strong>
                        <span>{item.status === 'active' ? '当前活跃' : '已退出'}</span>
                        <span>首次 {item.first_signal_date || '-'}</span>
                        <span>最近 {item.last_signal_date || '-'}</span>
                        <span>活跃 {item.active_days} 日</span>
                        <span>连续 {item.current_streak} 日</span>
                        <span>重现 {item.reentry_count} 次</span>
                        <span>动作 {item.current_action_label || '-'}</span>
                        <span>峰值 {item.peak_action_label || '-'}</span>
                      </div>
                    ))}
                  </div>
                </details>
              )}
              {series.stage_transitions.length > 0 && (
                <div className='historical-linkage-replay-transitions'>
                  {series.stage_transitions.map((transition, index) => <span key={`${series.theme_id}-transition-${index}`}>{textValue(transition.trade_date)} · {textValue(transition.from)} → {textValue(transition.to)}</span>)}
                </div>
              )}
              <div className='historical-linkage-replay-points'>
                {series.points.map((point) => (
                  <div className='historical-linkage-replay-point' key={`${series.theme_id}-${point.trade_date}`}>
                    <strong>{point.trade_date}</strong>
                    <span>题材 {numberValue(point.theme_score, 2)}</span>
                    <span>阶段 {point.stage_label || '-'} / {numberValue(point.stage_score, 2)}</span>
                    <span>产业链 {numberValue(point.chain_score, 2)}</span>
                    <span>信号 {point.signal_count ?? 0}</span>
                    <small>{Object.entries(point.action_counts ?? {}).map(([key, value]) => `${key} ${value}`).join('、') || '无动作'} · {point.version_contract?.linkage_status === 'aligned' ? '版本已对齐' : '版本待核验'}</small>
                  </div>
                ))}
              </div>
            </div>
          </details>
        ))}
      </div>
    </>
  );
}
