import { lazy, Suspense } from 'react';
import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import type {
  BacktestOrderFactCollection,
  BacktestOrderSourceProbe,
  BacktestRun,
  HistoricalResearchEventLinkage,
  HistoricalScoringLinkageReplay,
  PipelineRun,
} from '../../api/client';
import { numberValue, policyLabel } from './BacktestTypes';

const HistoricalLinkageReplayChart = lazy(() =>
  import('../HistoricalLinkageReplayChart').then((module) => ({
    default: module.HistoricalLinkageReplayChart,
  })),
);

export interface BacktestOrdersTableProps {
  run: BacktestRun | null;
  section: 'run' | 'result' | 'attribution';
  orderFacts: BacktestOrderFactCollection | null;
  orderFactLoading: boolean;
  orderFactError: string | null;
  onRefreshOrderFacts: () => void;
  onEvaluateOrderFacts: () => void;
  orderSourceProbe: BacktestOrderSourceProbe | null;
  orderSourceProbeLoading: boolean;
  orderSourceProbeError: string | null;
  onRefreshOrderSourceProbe: () => void;
  historicalSignalReplayRun: PipelineRun | null;
  historicalScoringLinkageReplay: HistoricalScoringLinkageReplay | null;
  historicalResearchEventLinkage: HistoricalResearchEventLinkage | null;
}

export function BacktestOrdersTable({
  run,
  section,
  orderFacts,
  orderFactLoading,
  orderFactError,
  onRefreshOrderFacts,
  onEvaluateOrderFacts,
  orderSourceProbe,
  orderSourceProbeLoading,
  orderSourceProbeError,
  onRefreshOrderSourceProbe,
  historicalSignalReplayRun,
  historicalScoringLinkageReplay,
  historicalResearchEventLinkage,
}: BacktestOrdersTableProps) {
  const summary = run?.summary;
  const constraintSummary = (summary?.execution_constraint_summary ?? {}) as Record<string, unknown>;
  const tPlusOneSummary = (constraintSummary.t_plus_one ?? {}) as Record<string, unknown>;
  const limitSummary = (constraintSummary.limit_events ?? {}) as Record<string, unknown>;
  const limitRuleAudit = (limitSummary.limit_rule_audit ?? {}) as Record<string, unknown>;
  const limitRuleStatusCounts = (limitRuleAudit.status_counts ?? {}) as Record<string, unknown>;
  const orderObservations = (limitSummary.order_observations ?? {}) as Record<string, unknown>;
  const orderObservationCounts = (orderObservations.status_counts ?? {}) as Record<string, unknown>;
  const entryObservationCounts = (orderObservations.entry_status_counts ?? {}) as Record<string, unknown>;
  const exitObservationCounts = (orderObservations.exit_status_counts ?? {}) as Record<string, unknown>;
  const orderExecutionReplay = (limitSummary.order_execution_replay ?? {}) as Record<string, unknown>;
  const orderReplayCounts = (orderExecutionReplay.status_counts ?? {}) as Record<string, unknown>;
  const hardBlockGate = (limitSummary.hard_block_gate ?? {}) as Record<string, unknown>;
  const hardBlockMissingFields = Array.isArray(hardBlockGate.missing_fact_fields)
    ? hardBlockGate.missing_fact_fields.join('、')
    : '未记录';
  const orderFillFacts = (limitSummary.order_fill_facts ?? {}) as Record<string, unknown>;
  const orderFillCounts = (orderFillFacts.status_counts ?? {}) as Record<string, unknown>;
  const orderFactRows = orderFacts?.facts ?? [];

  const historicalSignalReplaySummary =
    historicalSignalReplayRun?.config?.profile === 'historical_replay' &&
    historicalSignalReplayRun.summary?.historical_signal_replay &&
    typeof historicalSignalReplayRun.summary.historical_signal_replay === 'object'
      ? (historicalSignalReplayRun.summary.historical_signal_replay as Record<string, unknown>)
      : null;
  const historicalSignalReplayRows = Array.isArray(historicalSignalReplaySummary?.results)
    ? historicalSignalReplaySummary.results.filter(
        (row): row is Record<string, unknown> => Boolean(row && typeof row === 'object'),
      )
    : [];
  const historicalSignalReplayStatus = historicalSignalReplayRun?.status ?? 'unknown';
  const historicalSignalReplayStatusClass =
    historicalSignalReplayStatus === 'succeeded'
      ? 'passed'
      : ['queued', 'running'].includes(historicalSignalReplayStatus)
        ? 'pending'
        : historicalSignalReplayStatus === 'partial'
          ? 'partial'
          : 'blocked';
  const historicalSignalReplayStatusLabel =
    historicalSignalReplayStatus === 'succeeded'
      ? '完成'
      : ['queued', 'running'].includes(historicalSignalReplayStatus)
        ? '进行中'
        : historicalSignalReplayStatus === 'partial'
          ? '部分完成'
          : '阻断';

  return (
    <div className="space-y-4" data-panel="backtest-orders-table">
      {section === 'result' && (
        <section className="historical-linkage-replay" aria-label="历史评分联动回放结果">
          <div className="historical-decision-recompute-head">
            <div>
              <strong>历史评分联动回放结果</strong>
              <small>用户侧只读查看。回放执行、严格输入检查和正式物化仍由系统管理负责。</small>
            </div>
            {historicalScoringLinkageReplay && (
              <span
                className={`coverage-status coverage-status-${historicalScoringLinkageReplay.status === 'succeeded' ? 'passed' : historicalScoringLinkageReplay.status === 'partial' ? 'partial' : 'blocked'}`}
              >
                {historicalScoringLinkageReplay.status === 'succeeded'
                  ? '完成'
                  : historicalScoringLinkageReplay.status === 'partial'
                    ? '部分完成'
                    : '阻断'}
              </span>
            )}
          </div>
          {!historicalScoringLinkageReplay && (
            <p className="muted">暂无已生成的历史评分联动回放结果。请先在系统管理完成一次回放。</p>
          )}
          {historicalScoringLinkageReplay && (
            <>
              <div className="historical-replay-summary-grid">
                <span>区间 <strong>{historicalScoringLinkageReplay.start_date} → {historicalScoringLinkageReplay.end_date}</strong></span>
                <span>领域 <strong>{historicalScoringLinkageReplay.domain_id}</strong></span>
                <span>宇宙快照 <strong>{historicalScoringLinkageReplay.universe_snapshot_id}</strong></span>
                <span>严格可用 <strong>{historicalScoringLinkageReplay.strict_ready_date_count} / {historicalScoringLinkageReplay.expected_date_count}</strong></span>
                <span>题材 <strong>{historicalScoringLinkageReplay.theme_count}</strong></span>
                <span>动作信号 <strong>{historicalScoringLinkageReplay.signal_count}</strong></span>
              </div>
              <Suspense fallback={<p className="muted">正在加载联动趋势图…</p>}>
                <HistoricalLinkageReplayChart replay={historicalScoringLinkageReplay} />
              </Suspense>
            </>
          )}
        </section>
      )}

      {section === 'result' && historicalResearchEventLinkage && (
        <section className="historical-research-event-preview backtest-historical-preview" aria-label="历史研究事件预览结果">
          <div className="historical-linkage-replay-lifecycle-heading">
            <div>
              <strong>历史研究事件预览</strong>
              <small>只读查看系统管理生成的候选，不在回测页执行确认或写入。</small>
            </div>
            <span className={`coverage-status coverage-status-${historicalResearchEventLinkage.status === 'succeeded' ? 'passed' : historicalResearchEventLinkage.status === 'partial' ? 'partial' : 'blocked'}`}>
              {historicalResearchEventLinkage.status === 'succeeded' ? '完成' : historicalResearchEventLinkage.status === 'partial' ? '部分完成' : '阻断'}
            </span>
          </div>
          <div className="historical-research-event-preview-summary">
            <span>候选 <strong>{historicalResearchEventLinkage.event_count}</strong></span>
            <span>领域 <strong>{historicalResearchEventLinkage.domain_id}</strong></span>
            <span>时间 <strong>{historicalResearchEventLinkage.start_date} → {historicalResearchEventLinkage.end_date}</strong></span>
          </div>
        </section>
      )}

      {section === 'result' && historicalSignalReplaySummary && (
        <section className="pipeline-subtask-progress backtest-historical-preview" aria-label="历史信号回放结果">
          <div className="pipeline-subtask-head">
            <div>
              <strong>历史信号回放结果</strong>
              <small>读取已保存的动作信号并查看后续收益结算；回放任务仍由系统管理负责。</small>
            </div>
            <span className={`coverage-status coverage-status-${historicalSignalReplayStatusClass}`}>
              {historicalSignalReplayStatusLabel}
            </span>
          </div>
          <div className="historical-replay-summary-grid">
            <span>区间 <strong>{String(historicalSignalReplaySummary.start_date ?? '-')} → {String(historicalSignalReplaySummary.end_date ?? '-')}</strong></span>
            <span>信号 <strong>{numberValue(historicalSignalReplaySummary.signal_snapshot_count, 0)}</strong></span>
            <span>成功日期 <strong>{numberValue(historicalSignalReplaySummary.succeeded_date_count, 0)}</strong></span>
          </div>
          {historicalSignalReplayRows.length > 0 && (
            <details className="backtest-readiness-details">
              <summary>查看逐日信号回放状态（前 30 条）</summary>
              <div className="pipeline-analysis-detail-list">
                {historicalSignalReplayRows.slice(0, 30).map((row, index) => {
                  const status = String(row.status ?? 'unknown');
                  const statusClass = status === 'succeeded' ? 'passed' : status === 'blocked' ? 'failed' : 'pending';
                  return (
                    <div className="pipeline-analysis-stock-row" key={`${String(row.replay_date ?? index)}-${String(row.domain_id ?? index)}`}>
                      <span><strong>{String(row.replay_date ?? '-')}</strong><small>{String(row.domain_id ?? '-')}</small></span>
                      <em>{numberValue(row.signal_count, 0)} 个信号 / {numberValue(row.settled_count, 0)} 个已结算</em>
                      <span className={`coverage-status coverage-status-${statusClass}`}>{status === 'succeeded' ? '完成' : status === 'blocked' ? '阻断' : '部分'}</span>
                    </div>
                  );
                })}
              </div>
            </details>
          )}
        </section>
      )}

      {run && run.execution_constraint_model === 'a_share_fact_check_v2' && (
        <div className={'backtest-constraint-summary ' + (constraintSummary.status === 'passed' ? 'backtest-constraint-summary-passed' : 'backtest-constraint-summary-partial')}>
          <strong>A 股执行约束检查 v2（QDC 真实事实）：{policyLabel(constraintSummary.status, '未记录')}</strong>
          <span>真实涨停/跌停/炸板日：{numberValue(limitSummary.real_limit_up_days, 0)} / {numberValue(limitSummary.real_limit_down_days, 0)} / {numberValue(limitSummary.broken_board_days, 0)}</span>
          <span>真实停牌日 / ST 持仓：{numberValue((constraintSummary.suspension as Record<string, unknown> | undefined)?.suspended_day_count, 0)} / {numberValue((constraintSummary.st_risk as Record<string, unknown> | undefined)?.st_position_count, 0)}</span>
          <span>T+1 阻断 / 入场受限 / 退出受限：{numberValue(tPlusOneSummary.blocked_position_count, 0)} / {numberValue(limitSummary.entry_constrained_count, 0)} / {numberValue(limitSummary.exit_constrained_count, 0)}</span>
          <span>审计事件：{numberValue(constraintSummary.audit_event_count, 0)} 条 · 9.8%粗略代理：未使用 · 未来数据：未使用</span>
          {Array.isArray(constraintSummary.audit_events) && constraintSummary.audit_events.length > 0 && (
            <details>
              <summary>查看约束审计明细（前 20 条）</summary>
              <div>
                {(constraintSummary.audit_events as Array<Record<string, unknown>>).slice(0, 20).map((ev, idx) => (
                  <small key={`${String(ev.trade_date)}-${String(ev.stock_code)}-${idx}`} style={{ display: 'block' }}>
                    {String(ev.trade_date)} · {String(ev.stock_code)} · {String(ev.side)} · {String(ev.constraint_type)} — {String(ev.detail)}
                  </small>
                ))}
              </div>
            </details>
          )}
        </div>
      )}

      {run && section === 'attribution' && run.execution_constraint_model === 'a_share_fact_check_v1' && (
        <>
          <div className={'backtest-constraint-summary ' + (constraintSummary.status === 'passed' ? 'backtest-constraint-summary-passed' : 'backtest-constraint-summary-partial')}>
            <strong>A 股执行约束检查：{policyLabel(constraintSummary.status, '未记录')}</strong>
            <span>T+1：{policyLabel(tPlusOneSummary.status, '未记录')}，阻断退出 {numberValue(tPlusOneSummary.blocked_position_count, 0)} 个</span>
            <span>规则审计：通过 {numberValue(limitRuleStatusCounts.passed, 0)} / warning {numberValue(limitRuleStatusCounts.warning, 0)} / 潜在限制 {numberValue(limitRuleStatusCounts.blocked, 0)} / 未知 {numberValue(limitRuleStatusCounts.unknown, 0)}</span>
            <span>订单观察：入场通过 {numberValue(entryObservationCounts.passed, 0)} / 退出通过 {numberValue(exitObservationCounts.passed, 0)} / 总体通过 {numberValue(orderObservationCounts.passed, 0)}</span>
            <span>执行重放：可观察执行 {numberValue(orderReplayCounts.eligible_observed, 0)} / 待复核 {numberValue(orderReplayCounts.review_required, 0)}</span>
            <span>订单事实：{policyLabel(orderFillFacts.status, '未提供')}，完整成交 {numberValue(orderFillCounts.filled, 0)}</span>
            <span>硬阻断闸门：{policyLabel(hardBlockGate.status, '未记录')}，缺失 {hardBlockMissingFields}</span>
          </div>
          <div className="backtest-order-fact-panel">
            <div>
              <strong>订单事实证据</strong>
              <small>
                {orderFacts
                  ? `${orderFacts.fact_count} 条事实 · ${orderFacts.coverage_count} 个来源覆盖`
                  : '仅查看已经显式写入的订单事实，不自动抓取或生成。'}
              </small>
            </div>
            <div className="backtest-order-fact-actions">
              <button type="button" className="quiet-button" disabled={orderFactLoading} onClick={onRefreshOrderFacts}>
                <RefreshCw size={14} />
                {orderFactLoading ? '读取中' : '读取事实'}
              </button>
              <button type="button" className="quiet-button" disabled={orderFactLoading || !orderFacts} onClick={onEvaluateOrderFacts}>
                <CheckCircle2 size={14} />
                {orderFactLoading ? '评估中' : '显式评估'}
              </button>
            </div>
          </div>
          {orderFactError && <p className="quality-coverage-note"><AlertTriangle size={14} />{orderFactError}</p>}
          {orderFacts && (
            <details className="backtest-order-fact-details">
              <summary>查看来源覆盖与逐笔订单事实</summary>
              <div className="backtest-order-fact-list">
                {orderFactRows.length ? orderFactRows.slice(0, 20).map((fact) => (
                  <div key={`${fact.run_id}-${fact.order_id}-${fact.source_id}`}>
                    <span>{fact.trade_date} · {fact.stock_code} · {fact.order_side}</span>
                    <strong>{fact.order_status}</strong>
                    <small>{fact.order_id} · {fact.source_id} · 成交 {fact.filled_quantity ?? '-'} / 委托 {fact.order_quantity ?? '-'}</small>
                  </div>
                )) : <span>暂无订单事实；请先由受控来源显式写入。</span>}
              </div>
            </details>
          )}
          <div className="backtest-order-source-panel">
            <div>
              <strong>订单数据源能力</strong>
              <small>
                {orderSourceProbe
                  ? `${policyLabel(orderSourceProbe.status, '未检查')} · 可用于订单重放 ${orderSourceProbe.usable_candidate_count} 个`
                  : '检查现有数据源是否具备订单时点、成交数量和撮合证据。'}
              </small>
            </div>
            <button type="button" className="quiet-button" disabled={orderSourceProbeLoading} onClick={onRefreshOrderSourceProbe}>
              <RefreshCw size={14} />
              {orderSourceProbeLoading ? '检查中' : '检查订单源'}
            </button>
          </div>
          {orderSourceProbeError && <p className="quality-coverage-note"><AlertTriangle size={14} />{orderSourceProbeError}</p>}
        </>
      )}
    </div>
  );
}
