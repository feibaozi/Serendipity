import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  GitBranch,
  LineChart,
  Network,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Target,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import type {
  ChainOpportunity,
  DomainListItem,
  ResearchAttributionStock,
  ResearchBasketReturn,
  ResearchBasketStock,
  ResearchComparisonData,
  ResearchComparisonMatrixData,
  ResearchConclusionReadiness,
  ResearchCostSensitivity,
  ResearchDecisionChain,
  ResearchDecisionChainCoverage,
  ResearchDomainComparisonData,
  ResearchEventAiReport,
  ResearchEventComparisonData,
  ResearchEventComparisonEvent,
  ResearchEventComparisonGroup,
  ResearchEventConclusionReadiness,
  ResearchEventDetail,
  ResearchEventExplanation,
  ResearchEventSummary,
  ResearchObservationPointsData,
  ResearchProjectChain,
  ResearchRecognitionComparisonData,
  ResearchReturnCurvePoint,
  ResearchReviewSummary,
  ResearchSampleReadiness,
  ResearchSimilarCasesData,
  ResearchStabilitySummary,
  TradeSignalReviewCohort,
} from '../../api/client';
import type { StockResearchContext } from './useStockResearchState';
import { historyDate, numberValue, recordValue, textValue } from '../../utils/display';
import { ChainGraphView } from '../domains/DomainPanels';
import {
  DataState,
  Metric,
  ResearchFilterState,
  basketReasonText,
  compactNumber,
  percentValue,
  researchStatusLabel,
} from '../shell/navigation';

function ReturnStatusChip({ row }: { row: ResearchBasketReturn }) {
  return <span className={`return-status return-status-${row.status}`}>{researchStatusLabel(row.status)}</span>;
}


function chartNumber(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function chartPath(points: Array<{ x: number; y: number }>) {
  return points.map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`).join(' ');
}

export function chartPathWithGaps(points: Array<{ x: number; y: number | null }>) {
  let path = '';
  let connected = false;
  points.forEach((point) => {
    if (point.y === null) {
      connected = false;
      return;
    }
    path += `${connected ? 'L' : 'M'} ${point.x.toFixed(2)} ${point.y.toFixed(2)} `;
    connected = true;
  });
  return path.trim();
}

export function signedClass(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '';
  return parsed > 0 ? 'positive' : parsed < 0 ? 'negative' : '';
}



function explanationSeverityClass(severity?: string) {
  if (severity === 'positive') return ' positive';
  if (severity === 'negative') return ' negative';
  if (severity === 'warning') return ' warning';
  return '';
}

function ResearchExplanationPanel({ row }: { row: ResearchBasketReturn | null }) {
  const review = row?.detail?.review;
  const structured = review?.structured ?? {};
  const blockKeys = ['conclusion', 'return_diagnosis', 'benchmark_diagnosis', 'contribution_diagnosis', 'risk_diagnosis', 'coverage_diagnosis', 'action_hint'];
  const blocks = blockKeys.map((key) => structured[key]).filter(Boolean);
  const rules = review?.rules ?? [];
  return (
    <div className="research-explanation-panel">
      <div className="research-explanation-head">
        <div>
          <h3>复盘解释</h3>
          <p>{row ? `T+${row.horizon_days} 规则结论与计算证据` : '暂无可用复盘解释'}</p>
        </div>
        <span>{textValue(review?.method, 'equal_weight_basket_vs_hs300_index')}</span>
      </div>
      {blocks.length ? (
        <div className="explanation-grid">
          {blocks.map((block, index) => (
            <div className={`explanation-card${explanationSeverityClass(block?.severity)}`} key={`${block?.code ?? block?.title}-${index}`}>
              <span>{textValue(block?.title)}</span>
              <strong>{textValue(block?.value)}</strong>
              <p>{textValue(block?.detail)}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="review-box">
          <strong>{textValue(review?.verdict, '暂无结论')}</strong>
          <span>{textValue(review?.summary, '等待更多交易日数据后生成复盘解释。')}</span>
        </div>
      )}
      <div className="rule-evidence-panel">
        <div className="rule-evidence-head">
          <strong>规则命中证据</strong>
          <span>展示阈值、观测值和判断原因</span>
        </div>
        {rules.length ? (
          <div className="rule-evidence-list">
            {rules.map((rule) => (
              <div className={rule.status === 'hit' ? 'rule-row hit' : 'rule-row miss'} key={rule.rule_id}>
                <span>{rule.status === 'hit' ? '命中' : '未命中'}</span>
                <strong>{textValue(rule.label)}</strong>
                <small>{textValue(rule.threshold)}</small>
                <em>{textValue(rule.observed)}</em>
                <p>{textValue(rule.rationale)}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted">暂无规则证据。</p>
        )}
      </div>
    </div>
  );
}

function eventExplanationStatusLabel(value?: string | null) {
  return ({
    available: '已保存',
    complete: '完整',
    insufficient: '不足',
    passed: '通过',
    partial: '部分可用',
    insufficient_data: '数据不足',
    unavailable: '暂无数据',
    pending: '待结算',
    settled: '已结算',
  } as Record<string, string>)[value ?? ''] ?? textValue(value, '未记录');
}

function eventExplanationSeverity(value?: string | null) {
  if (value === 'negative') return 'negative';
  if (value === 'warning' || value === 'partial' || value === 'pending' || value === 'insufficient_data') return 'warning';
  if (value === 'positive' || value === 'passed' || value === 'settled') return 'positive';
  return '';
}

function conclusionRobustnessStatusLabel(value?: string | null) {
  return ({
    complete: '全部周期已判定',
    partial: '部分周期已判定',
    insufficient_data: '暂无足够数据',
    robust_positive: '成本后仍为正向',
    robust_negative: '成本后仍为负向',
    cost_sensitive: '对交易摩擦敏感',
    neutral: '毛超额接近持平',
  } as Record<string, string>)[value ?? ''] ?? textValue(value, '未判定');
}

function returnOutcomeLabel(row: ResearchBasketReturn | null) {
  if (!row) return '暂无结算';
  if (row.status !== 'settled') return researchStatusLabel(row.status);
  const excess = chartNumber(row.excess_return_pct);
  if (excess === null) return '缺少基准';
  if (excess > 5) return '显著跑赢';
  if (excess > 0) return '小幅跑赢';
  if (excess < -5) return '显著跑输';
  if (excess < 0) return '小幅跑输';
  return '持平基准';
}

function ResearchCostSensitivityPanel({ sensitivityByHorizon }: { sensitivityByHorizon?: Record<string, ResearchCostSensitivity> }) {
  const horizons = Object.keys(sensitivityByHorizon ?? {})
    .map(Number)
    .filter((value) => Number.isFinite(value))
    .sort((a, b) => a - b);
  const first = horizons.map((horizon) => sensitivityByHorizon?.[String(horizon)]).find(Boolean);
  if (!first || !first.scenarios.length) return null;
  const policy = first.policy;
  return (
    <details className="research-cost-sensitivity">
      <summary>成本 / 滑点敏感性</summary>
      <div className="research-cost-sensitivity-body">
        <p>只读派生结果：保留原始毛收益，按一次买入、一次卖出扣除估算成本；基准收益不扣成本。</p>
        <div className="research-cost-sensitivity-table">
          <div className="research-cost-sensitivity-row header">
            <span>周期</span>
            {first.scenarios.map((scenario) => <span key={scenario.scenario_id}>滑点 {numberValue(scenario.slippage_bps_per_side, 1)} bps/边</span>)}
          </div>
          {horizons.map((horizon) => (
            <div className="research-cost-sensitivity-row" key={horizon}>
              <strong>T+{horizon}</strong>
              {(sensitivityByHorizon?.[String(horizon)]?.scenarios ?? []).map((scenario) => (
                <span key={scenario.scenario_id} className={signedClass(scenario.net_excess_return_pct)}>
                  净超额 {percentValue(scenario.net_excess_return_pct)}
                  <small>净收益 {percentValue(scenario.net_return_pct)}</small>
                </span>
              ))}
            </div>
          ))}
        </div>
        <small className="research-cost-sensitivity-note">
          参数：佣金 {numberValue(policy.commission_bps_per_side, 1)} bps/边 · 卖出印花税 {numberValue(policy.stamp_duty_bps_sell, 1)} bps · 过户费 {numberValue(policy.transfer_fee_bps_per_side, 1)} bps/边 · 来源 {first.formula.source}
        </small>
      </div>
    </details>
  );
}

function ResearchConclusionRobustnessPanel({ robustness }: { robustness?: ResearchReviewSummary['conclusion_robustness'] }) {
  if (!robustness) return null;
  const rows = Object.values(robustness.horizons ?? {}).sort((a, b) => a.horizon_days - b.horizon_days);
  return (
    <details className={`research-conclusion-robustness ${robustness.status}`}>
      <summary>结论稳健性 · {conclusionRobustnessStatusLabel(robustness.status)}</summary>
      <div className="research-conclusion-robustness-body">
        <p>只检查原始毛超额收益在固定成本 / 滑点场景下是否保持方向，不改变原始收益、结论门槛或交易建议。</p>
        <div className="research-conclusion-robustness-summary">
          <div><span>已结算周期</span><strong>{robustness.settled_horizon_count}</strong></div>
          <div><span>已完成判定</span><strong>{robustness.available_horizon_count}</strong></div>
          <div><span>方向保持</span><strong>{robustness.robust_horizon_count}</strong></div>
          <div><span>成本敏感</span><strong>{robustness.sensitive_horizon_count}</strong></div>
        </div>
        <div className="research-conclusion-robustness-list">
          {rows.map((row) => (
            <div className={`research-conclusion-robustness-row ${row.status}`} key={row.horizon_days}>
              <strong>T+{row.horizon_days}</strong>
              <span>{conclusionRobustnessStatusLabel(row.status)}</span>
              <em>{row.gross_direction_label || '不可用'} · {row.same_direction_count}/{row.scenario_count} 场景保持方向</em>
              <p>{row.reason}</p>
            </div>
          ))}
        </div>
        <small>{robustness.reason} {robustness.quality_policy || ''}</small>
      </div>
    </details>
  );
}

function ResearchDecisionSummaryPanel({ event, basket, returns, explanation, reviewSummary, linkedSignalCount, onPickStock, onJumpTo }: {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  explanation: ResearchEventExplanation | null;
  reviewSummary?: ResearchReviewSummary | null;
  linkedSignalCount: number;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onJumpTo: (targetId: string) => void;
}) {
  const settled = returns.filter((row) => row.status === 'settled');
  const summaryHorizons = reviewSummary?.horizons ?? [];
  const comparable = settled.filter((row) => chartNumber(row.excess_return_pct) !== null);
  const best = comparable.length
    ? [...comparable].sort((a, b) => Number(b.excess_return_pct) - Number(a.excess_return_pct))[0]
    : null;
  const worst = comparable.length
    ? [...comparable].sort((a, b) => Number(a.excess_return_pct) - Number(b.excess_return_pct))[0]
    : null;
  const longest = settled.length
    ? [...settled].sort((a, b) => b.horizon_days - a.horizon_days)[0]
    : null;
  const topStock = summaryHorizons
    .map((row) => row.top_contributor)
    .filter((row): row is ResearchAttributionStock => Boolean(row))
    .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? explanation?.return_validation?.horizons
    ?.flatMap((row) => row.detail?.attribution?.top_contributors ?? [])
    .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? returns.flatMap((row) => row.detail?.attribution?.top_contributors ?? [])
      .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? null;
  const maxDrawdown = (summaryHorizons.length ? summaryHorizons : returns)
    .map((row) => chartNumber(row.max_drawdown_pct))
    .filter((value): value is number => value !== null)
    .sort((a, b) => a - b)[0] ?? null;
  const settledText = settled.length
    ? settled.map((row) => `T+${row.horizon_days}`).join(' / ')
    : '暂无';
  const qualityStatus = reviewSummary?.quality_status ?? explanation?.conclusion?.quality_status ?? (returns.some((row) => row.status === 'insufficient_data') ? 'insufficient_data' : event.scope_status);
  const conclusionLabel = reviewSummary?.conclusion?.label ?? explanation?.conclusion?.label ?? returnOutcomeLabel(longest);
  const conclusionReason = reviewSummary?.conclusion?.reason ?? explanation?.conclusion?.reason
    ?? (longest ? `最长已结算周期 T+${longest.horizon_days}，超额收益 ${percentValue(longest.excess_return_pct)}。` : '等待收益结算后形成复盘结论。');
  const riskCount = reviewSummary?.risk_flags?.length ?? explanation?.risk_flags?.length ?? returns.filter((row) => row.status !== 'settled').length;
  const sourceNote = event.event_type === 'historical_signal_confirmed'
    ? '历史信号确认'
    : event.event_type === 'theme_push'
      ? '题材推送'
      : event.event_type;
  const actionContext = reviewSummary?.action_context;
  const hasCurve = returns.some((row) => (row.detail?.curve ?? []).length > 1);

  return (
    <section className="research-decision-summary">
      <div className="decision-summary-main">
        <div>
          <span>复盘结论</span>
          <strong>{conclusionLabel}</strong>
          <p>{conclusionReason}</p>
        </div>
        <div className={`decision-quality ${eventExplanationSeverity(qualityStatus)}`}>
          <small>数据质量</small>
          <b>{eventExplanationStatusLabel(qualityStatus)}</b>
          <em>可信度 {textValue(explanation?.conclusion?.confidence, settled.length >= 2 ? 'medium' : 'low')}</em>
        </div>
      </div>
      <div className="decision-summary-grid">
        <div>
          <span>最佳周期</span>
          <strong>{best ? `T+${best.horizon_days} ${percentValue(best.excess_return_pct)}` : '-'}</strong>
          <small>{returnOutcomeLabel(best)}</small>
        </div>
        <div>
          <span>最弱周期</span>
          <strong>{worst ? `T+${worst.horizon_days} ${percentValue(worst.excess_return_pct)}` : '-'}</strong>
          <small>{returnOutcomeLabel(worst)}</small>
        </div>
        <div>
          <span>最大回撤</span>
          <strong className={signedClass(maxDrawdown)}>{percentValue(maxDrawdown)}</strong>
          <small>取所有已记录周期最深回撤</small>
        </div>
        <div>
          <span>主要贡献</span>
          <strong>{topStock ? `${textValue(topStock.stock_code)} ${textValue(topStock.stock_name, '')}` : '-'}</strong>
          <small>贡献 {percentValue(topStock?.contribution_pct)}</small>
        </div>
        <div>
          <span>结算覆盖</span>
          <strong>{settled.length}/{returns.length || 0}</strong>
          <small>{settledText}</small>
        </div>
        <div>
          <span>篮子规模</span>
          <strong>{basket.length} 只</strong>
          <small>{sourceNote} · {textValue(event.universe_snapshot_id, 'scope_missing')}</small>
        </div>
      </div>
      <div className="decision-action-row">
        <span><ChevronRight size={14} /> 从结论进入证据</span>
        <div>
          <button
            type="button"
            className="decision-action"
            disabled={!topStock?.stock_code}
            onClick={() => topStock?.stock_code && onPickStock(topStock.stock_code, {
              domainId: event.domain_id,
              themeId: event.theme_id,
              snapshotDate: actionContext?.event_date ?? event.event_time.slice(0, 10),
              contributionPctPoints: topStock.contribution_pct,
              forwardReturnPct: topStock.return_pct,
            })}
          >
            <Target size={14} /> 主要贡献股
          </button>
          <button type="button" className="decision-action" disabled={!hasCurve} onClick={() => onJumpTo('research-curve-panel')}>
            <LineChart size={14} /> 收益曲线
          </button>
          <button type="button" className="decision-action" disabled={!explanation} onClick={() => onJumpTo('research-event-explanation-panel')}>
            <ShieldCheck size={14} /> 规则证据
          </button>
          <button
            type="button"
            className={linkedSignalCount ? 'decision-action' : 'decision-action decision-action-empty'}
            title={linkedSignalCount ? '查看当前事件对应的信号日组合' : '当前事件暂无同领域、同题材、同日期的信号组合，点击查看原因'}
            onClick={() => onJumpTo('research-linked-signal')}
          >
            <GitBranch size={14} /> {linkedSignalCount ? '对应信号' : '查看信号区'}
          </button>
        </div>
      </div>
      <ResearchCostSensitivityPanel sensitivityByHorizon={reviewSummary?.cost_sensitivity} />
      <ResearchConclusionRobustnessPanel robustness={reviewSummary?.conclusion_robustness} />
      {riskCount > 0 && (
        <details className="decision-risk-details">
          <summary>查看风险与边界（{riskCount} 项）</summary>
          {explanation?.risk_flags?.length ? (
            explanation.risk_flags.map((flag) => (
              <p key={flag.code}><b>{flag.label}</b>：{flag.detail}</p>
            ))
          ) : (
            returns.filter((row) => row.status !== 'settled').map((row) => (
              <p key={row.horizon_days}><b>T+{row.horizon_days}</b>：{researchStatusLabel(row.status)}</p>
            ))
          )}
          <small>该区域只解释已保存研究事件和收益事实，不生成买卖指令。</small>
        </details>
      )}
    </section>
  );
}

function ResearchStabilityCostSensitivityPanel({ data, horizons }: { data: ResearchStabilitySummary | null; horizons: number[] }) {
  const summary = data?.horizon_summary ?? {};
  const first = horizons.map((horizon) => summary[String(horizon)]?.cost_sensitivity).find(Boolean);
  if (!first || !first.scenarios.length) return null;
  return (
    <section className="research-stability-cost-sensitivity">
      <div className="research-stability-groups-head">
        <strong>成本 / 滑点敏感性</strong>
        <small>对每个已结算事件按统一成本假设重算，观察平均净超额是否仍保持方向；不改变原始统计和稳定性门槛。</small>
      </div>
      <div className="research-stability-cost-table">
        <div className="research-stability-cost-row header">
          <span>场景</span><span>双边成本</span>
          {horizons.map((horizon) => <span key={horizon}>T+{horizon} 平均净超额</span>)}
        </div>
        {first.scenarios.map((scenario) => (
          <div className="research-stability-cost-row" key={scenario.scenario_id}>
            <strong>{numberValue(scenario.slippage_bps_per_side, 1)} bps/边</strong>
            <span>{numberValue(scenario.total_cost_bps, 1)} bps</span>
            {horizons.map((horizon) => {
              const item = summary[String(horizon)]?.cost_sensitivity?.scenarios.find((candidate) => candidate.scenario_id === scenario.scenario_id);
              return <span key={horizon} className={signedClass(item?.average_net_excess_return_pct)}>{percentValue(item?.average_net_excess_return_pct)}</span>;
            })}
          </div>
        ))}
      </div>
      <small className="research-cost-sensitivity-note">该表的成本规则、来源和公式可在任一研究事件详情中展开查看。</small>
    </section>
  );
}

function ResearchTrackingPanel({ tracking }: { tracking?: ResearchReviewSummary['tracking'] }) {
  if (!tracking) return null;
  const statusLabels: Record<string, string> = {
    completed: '已完成',
    partial: '部分完成',
    awaiting_settlement: '等待结算',
    insufficient_data: '数据不足',
    created: '已创建研究',
  };
  const nextAction: Record<string, string> = {
    completed: '三个标准周期均已结算，可查看完整收益归因。',
    partial: '继续补齐未完成周期，未完成周期不进入最终正负结论。',
    awaiting_settlement: '已有收益记录，等待后续交易日或再次显式结算。',
    insufficient_data: '先补齐对应行情覆盖，再重新执行显式结算。',
    created: '研究事件已建立，点击右上角结算按钮生成标准周期结果。',
  };
  const horizons = tracking.standard_horizons ?? [5, 10, 20];
  return (
    <section className={`research-tracking-panel tracking-${tracking.status}`} aria-label="研究跟踪状态">
      <div className="research-tracking-head">
        <div>
          <strong>当前研究跟踪</strong>
          <small>{tracking.reason || '状态由已保存的收益事实派生。'}</small>
        </div>
        <span>{statusLabels[tracking.status || ''] || tracking.label || '待观察'}</span>
      </div>
      <div className="research-tracking-horizons">
        {horizons.map((horizon) => {
          const item = tracking.horizon_status?.[String(horizon)];
          const status = item?.status || 'missing';
          return (
            <div className={`research-tracking-horizon tracking-horizon-${status}`} key={horizon}>
              <strong>T+{horizon}</strong>
              <span>{item?.label || (status === 'missing' ? '未生成' : status)}</span>
              <small>{item?.recorded ? '已有记录' : '等待记录'}</small>
            </div>
          );
        })}
      </div>
      <p className="research-tracking-next">下一步：{nextAction[tracking.status || ''] || '继续查看已保存事实与规则证据。'}</p>
    </section>
  );
}

function ResearchEventConclusionReadinessPanel({ readiness }: { readiness?: ResearchEventConclusionReadiness | null }) {
  if (!readiness) return null;
  const statusLabels: Record<string, string> = {
    ready: '完整结论可用',
    partial: '部分可用',
    insufficient: '暂不可用',
  };
  const decisionStatusLabels: Record<string, string> = {
    complete: '证据齐全',
    partial: '证据不完整',
    insufficient: '暂无证据',
  };
  return (
    <section className={`research-event-conclusion-readiness readiness-${readiness.status}`} aria-label="研究结论可用性">
      <div className="research-event-readiness-head">
        <div>
          <strong>结论可用性</strong>
          <small>只有事件日证据完整且 T+5/T+10/T+20 均有可比收益，才形成完整结论。</small>
        </div>
        <span>{statusLabels[readiness.status] || readiness.label}</span>
      </div>
      <div className="research-event-readiness-facts">
        <div>
          <span>决策证据</span>
          <strong>{readiness.decision_evidence_available_count}/{readiness.decision_evidence_required_count}</strong>
          <small>{decisionStatusLabels[readiness.decision_evidence_status] || readiness.decision_evidence_status}</small>
        </div>
        <div>
          <span>可比结算</span>
          <strong>{readiness.comparable_horizon_count}/{readiness.horizons.length}</strong>
          <small>{readiness.full_horizon_settlement ? '三个周期齐全' : '标准周期未齐全'}</small>
        </div>
        {readiness.horizons.map((horizon) => (
          <div className={`research-event-readiness-horizon ${horizon.comparable ? 'is-ready' : 'is-missing'}`} key={horizon.horizon_days}>
            <span>T+{horizon.horizon_days}</span>
            <strong>{horizon.comparable ? '可比' : horizon.label}</strong>
            <small>{horizon.excess_return_available ? '有超额收益' : '缺少可比收益'}</small>
          </div>
        ))}
      </div>
      {readiness.missing_decision_nodes.length > 0 && (
        <p className="research-event-readiness-gap">缺少证据：{readiness.missing_decision_nodes.join('、')}</p>
      )}
      {readiness.missing_horizons.length > 0 && (
        <p className="research-event-readiness-gap">缺少结算：{readiness.missing_horizons.map((horizon) => `T+${horizon}`).join('、')}</p>
      )}
      <p className="research-event-readiness-reason">{readiness.reason}</p>
      <p className="research-event-readiness-next">下一步：{readiness.next_action}</p>
      <details className="research-event-readiness-policy">
        <summary>查看判定口径</summary>
        <p>{readiness.quality_policy || '该状态只读取已保存的事件日证据和结算事实，不改变收益统计。'}</p>
      </details>
    </section>
  );
}

function ResearchProjectChainPanel({ event, data, loading, error }: {
  event?: ResearchEventSummary;
  data: ResearchProjectChain | null;
  loading: boolean;
  error: string | null;
}) {
  const [selectedNodeId, setSelectedNodeId] = useState('');
  useEffect(() => {
    setSelectedNodeId(data?.source_node_id || data?.nodes[0]?.node_id || '');
  }, [data?.research_event_id, data?.source_node_id, data?.nodes]);

  if (!event) return null;
  const selectedNode = data?.nodes.find((node) => node.node_id === selectedNodeId) ?? data?.nodes[0] ?? null;
  const qualityLabel = data?.quality.status === 'passed'
    ? '完整'
    : data?.quality.status === 'partial'
      ? '部分可用'
      : '存在缺口';
  const mappingRows = (selectedNode?.a_share_tickers ?? []).map((ticker, index) => {
    const name = selectedNode?.a_share_names?.[index];
    return name ? `${ticker} ${name}` : ticker;
  });

  return (
    <section className="research-project-chain-panel" aria-label="研究项目产业链">
      <div className="research-project-chain-head">
        <div>
          <div className="panel-title-inline">
            <Network size={17} />
            <h3>研究项目产业链</h3>
          </div>
          <p>以事件日为锚点，读取事件节点及其上下游结构；不重新生成产业链，也不使用当前数据补造历史评分。</p>
        </div>
        {data && <span className={`state-chip state-${data.quality.status}`}>{qualityLabel}</span>}
      </div>
      <DataState loading={loading} error={error}>
        {!data ? (
          <p className="muted">暂无研究项目产业链数据。</p>
        ) : (
          <>
            <div className="research-project-chain-summary">
              <span>事件日 <strong>{textValue(data.event_date, event.event_time.slice(0, 10))}</strong></span>
              <span>来源节点 <strong>{textValue(data.source_node_path[data.source_node_path.length - 1]?.node_name, '未定位')}</strong></span>
              <span>结构节点 <strong>{data.node_count} 个</strong></span>
              <span>评分覆盖 <strong>{data.scored_node_count}/{data.node_count}</strong></span>
              <span>宇宙作用域 <strong>{textValue(data.universe_snapshot_id, '未记录')}</strong></span>
            </div>
            {data.quality.blocking_reasons.length > 0 && (
              <p className="research-project-chain-quality">
                数据质量：{data.quality.blocking_reasons.join('、')}。这里只提示历史输入缺口，不替换为最新评分。
              </p>
            )}
            {!data.nodes.length ? (
              <p className="muted">事件未能匹配领域产业链节点，暂不绘制推测性结构。</p>
            ) : (
              <div className="research-project-chain-layout">
                <div className="research-project-chain-map">
                  <div className="research-project-chain-path">
                    <span>事件节点路径</span>
                    <strong>{data.source_node_path.map((node) => node.node_name).join(' / ') || '未定位'}</strong>
                  </div>
                  <ChainGraphView
                    opportunities={data.nodes}
                    selectedNodeId={selectedNodeId}
                    onSelect={setSelectedNodeId}
                  />
                </div>
                <div className="research-project-chain-detail">
                  {selectedNode ? (
                    <>
                      <div className="research-project-chain-detail-head">
                        <div>
                          <span>{textValue(selectedNode.layer_name, `第 ${selectedNode.layer ?? 0} 层`)}</span>
                          <h4>{selectedNode.node_name}</h4>
                        </div>
                        <strong>{numberValue(selectedNode.total_score, 1)}</strong>
                      </div>
                      <p className="panel-copy">{textValue(selectedNode.description, '暂无节点说明。')}</p>
                      <div className="research-project-chain-facts">
                        <span>评分状态 <strong>{selectedNode.score_status === 'available' ? '事件日可用' : '事件日缺失'}</strong></span>
                        <span>评分质量 <strong>{textValue(selectedNode.quality_status, 'missing')}</strong></span>
                        <span>节点类型 <strong>{textValue(selectedNode.node_type, '未标注')}</strong></span>
                        <span>映射来源 <strong>{textValue(selectedNode.mapping_source, '未记录')}</strong></span>
                      </div>
                      <div className="research-project-chain-mapping">
                        <span>A 股映射</span>
                        {mappingRows.length ? (
                          <div className="stock-chip-list">
                            {mappingRows.map((item) => <span key={item}>{item}</span>)}
                          </div>
                        ) : <p className="muted">暂无节点 A 股映射。</p>}
                      </div>
                      {selectedNode.missing_items?.length ? (
                        <p className="research-project-chain-quality">缺失因子：{selectedNode.missing_items.join('、')}</p>
                      ) : null}
                      <details className="research-project-chain-policy">
                        <summary>查看数据口径</summary>
                        <p>{textValue(selectedNode.methodology, '读取事件日已保存的产业链机会评分。')}</p>
                        <small>{textValue(selectedNode.formula, '未记录计算式')} · {textValue(selectedNode.snapshot_date, data.event_date || '未记录')}</small>
                      </details>
                    </>
                  ) : <p className="muted">请选择一个产业链节点。</p>}
                </div>
              </div>
            )}
          </>
        )}
      </DataState>
    </section>
  );
}

function ResearchEventExplanationPanel({ explanation, reviewSummary, observationPoints, onSelectRelatedEvent, loading, error }: {
  explanation: ResearchEventExplanation | null;
  reviewSummary?: ResearchReviewSummary | null;
  observationPoints?: ResearchObservationPointsData | null;
  onSelectRelatedEvent?: (researchEventId: string) => void;
  loading: boolean;
  error: string | null;
}) {
  if (loading) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="muted">正在整理事件证据链…</p></section>;
  }
  if (error) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="quality-error">事件解释加载失败：{error}</p></section>;
  }
  if (!explanation) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="muted">暂无事件解释数据。</p></section>;
  }
  const thesis = explanation.thesis ?? {};
  const scoreRange = recordValue(thesis.score_range) ?? {};
  const validation = explanation.return_validation ?? {};
  const timeline = explanation.score_timeline ?? [];
  const evidence = reviewSummary?.evidence;
  const decisionChain = explanation.decision_chain;
  return (
    <section id="research-event-explanation-panel" className="research-event-explanation-panel">
      <div className="research-event-explanation-head">
        <div>
          <h3>事件解释</h3>
          <p>把当时可见的评分、阶段、动作和后续收益放在同一条证据链上。</p>
        </div>
        <span>规则版本 {textValue(explanation.version)}</span>
      </div>
      <div className={`event-conclusion ${eventExplanationSeverity(explanation.conclusion?.quality_status)}`}>
        <div>
          <small>当前结论</small>
          <strong>{textValue(explanation.conclusion?.label, '待观察')}</strong>
        </div>
        <p>{textValue(explanation.conclusion?.reason, '暂无结论原因。')}</p>
        <span>可信度 {textValue(explanation.conclusion?.confidence, 'low')} · 数据质量 {eventExplanationStatusLabel(explanation.conclusion?.quality_status)}</span>
      </div>
      <div className="event-explanation-grid">
        {explanation.evidence_chain.map((item) => (
          <div className={`event-evidence-card ${eventExplanationSeverity(item.status)}`} key={item.key}>
            <span>{item.label}</span>
            <strong>{textValue(item.value, eventExplanationStatusLabel(item.status))}</strong>
            <p>{textValue(item.detail, '没有记录对应证据。')}</p>
          </div>
        ))}
      </div>
      {decisionChain && (
        <section className={`event-decision-chain ${decisionChain.status ?? ''}`} aria-label="评分阶段动作决策链">
          <div className="event-decision-chain-head">
            <div>
              <strong>评分-阶段-动作链</strong>
              <span>把事件日的产业逻辑、市场验证、题材阶段和动作信号逐项对齐。</span>
            </div>
            <em>{eventExplanationStatusLabel(decisionChain.status)} · {decisionChain.available_count ?? 0}/{decisionChain.required_count ?? 4} 项有证据</em>
          </div>
          <div className="event-decision-chain-grid">
            {decisionChain.nodes.map((node) => {
              const nodeStatus = node.status === 'available' ? 'positive' : eventExplanationSeverity(node.status);
              const source = node.source;
              const rule = node.rule;
              const value = node.key === 'theme_stage' || node.key === 'action_signal'
                ? textValue(node.value, eventExplanationStatusLabel(node.status))
                : numberValue(node.value, 2);
              return (
                <article className={`event-decision-node ${nodeStatus}`} key={node.key}>
                  <div className="event-decision-node-head">
                    <strong>{node.label}</strong>
                    <span>{eventExplanationStatusLabel(node.status)}</span>
                  </div>
                  <b>{value}</b>
                  {node.score !== null && node.score !== undefined && (node.key === 'theme_stage' || node.key === 'action_signal') && (
                    <small>评分 {numberValue(node.score)}</small>
                  )}
                  <p>{textValue(node.detail, '事件日没有保存对应事实。')}</p>
                  {source && (
                    <div className="event-decision-source">
                      <span>来源表：{textValue(source.table)}</span>
                      <span>日期：{textValue(source.snapshot_date)}</span>
                      <span>版本：{textValue(source.version)}</span>
                      {source.stock_code && <span>个股：{source.stock_code}</span>}
                    </div>
                  )}
                  {rule && (
                    <details className="event-decision-rule">
                      <summary>查看评分规则</summary>
                      <p>{textValue(rule.formula, '未记录公式。')}</p>
                      <span>{textValue(rule.methodology, '未记录方法说明。')}</span>
                      {rule.weights && Object.keys(rule.weights).length > 0 && (
                        <small>权重：{Object.entries(rule.weights).map(([key, weight]) => `${key} ${Number(weight) * 100}%`).join(' · ')}</small>
                      )}
                    </details>
                  )}
                </article>
              );
            })}
          </div>
          <small className="event-decision-chain-policy">{decisionChain.policy || '只使用事件日已保存证据，不用当前数据补造历史结论。'}</small>
        </section>
      )}
      <div className="event-thesis-grid">
        <div><span>首个信号日</span><strong>{textValue(thesis.first_signal_date)}</strong></div>
        <div><span>最后信号日</span><strong>{textValue(thesis.last_signal_date)}</strong></div>
        <div><span>活跃天数</span><strong>{textValue(thesis.active_days, '0')}</strong></div>
        <div><span>当前动作</span><strong>{textValue(thesis.current_action_label)}</strong></div>
        <div><span>峰值动作</span><strong>{textValue(thesis.peak_action_label)}</strong></div>
        <div><span>评分范围</span><strong>{textValue(scoreRange.theme_score_min, '-')} - {textValue(scoreRange.theme_score_max, '-')}</strong></div>
        <div><span>收益结算</span><strong>{eventExplanationStatusLabel(validation.settlement_status)}</strong></div>
        <div><span>已结算周期</span><strong>{validation.settled_horizons?.length ? validation.settled_horizons.map((horizon) => `T+${horizon}`).join(' / ') : '暂无'}</strong></div>
      </div>
      {explanation.risk_flags.length > 0 && (
        <div className="event-risk-list">
          <strong>需要注意</strong>
          {explanation.risk_flags.map((flag) => (
            <div className={`event-risk-item ${eventExplanationSeverity(flag.severity)}`} key={flag.code}>
              <span>{flag.label}</span>
              <p>{flag.detail}</p>
            </div>
          ))}
        </div>
      )}
      {observationPoints && (
        <section className="event-observation-evidence" aria-label="后续观察证据">
          <div className="event-observation-evidence-head">
            <div>
              <strong>后续观察证据</strong>
              <span>规则化观察点已接入解释层 · 截止 {observationPoints.as_of_date || '未标注'}</span>
            </div>
            <em>{observationPoints.available_horizon_count}/3 个周期达到样本门槛</em>
          </div>
          <div className="event-observation-evidence-grid">
            {observationPoints.points.map((point) => (
              <div className={`event-observation-evidence-card ${point.status}`} key={point.point_id}>
                <div>
                  <strong>T+{point.horizon_days} · {point.label}</strong>
                  <span>样本 {point.observed.settled_case_count} · 超额 {percentValue(point.observed.average_excess_return_pct)} · 胜率 {percentValue(point.observed.win_rate_pct, 1)}</span>
                </div>
                <p>{point.reason}</p>
                <div className="event-observation-source-list">
                  <small>来源事件</small>
                  {point.observed.source_event_ids.length ? point.observed.source_event_ids.map((sourceEventId) => (
                    <button
                      type="button"
                      key={sourceEventId}
                      onClick={() => onSelectRelatedEvent?.(sourceEventId)}
                      disabled={!onSelectRelatedEvent}
                    >
                      {sourceEventId}
                    </button>
                  )) : <span>暂无已结算来源</span>}
                </div>
              </div>
            ))}
          </div>
          <details className="event-observation-policy">
            <summary>查看观察规则与数据边界</summary>
            <p>每周期至少需要 2 条已结算相似案例；平均超额达到 +3% 且胜率不低于 50% 为偏强，平均超额不高于 -3% 且胜率低于 50% 为偏弱，其余不作方向判断。</p>
            <span>{observationPoints.policy.disclaimer || '观察点只用于研究排序和后续核验，不是买卖指令。'}</span>
          </details>
        </section>
      )}
      <details className="event-timeline-details">
        <summary>查看评分时间线与来源（{timeline.length} 个交易日）</summary>
        {timeline.length ? (
          <div className="event-timeline-table">
            <div className="event-timeline-row event-timeline-head"><span>日期</span><span>题材</span><span>阶段</span><span>产业链</span><span>动作</span><span>质量</span></div>
            {timeline.map((point, index) => (
              <div className="event-timeline-row" key={`${textValue(point.trade_date)}-${index}`}>
                <span>{textValue(point.trade_date)}</span>
                <span>{numberValue(point.theme_score)}</span>
                <span>{textValue(point.stage_label)}</span>
                <span>{numberValue(point.chain_score)}</span>
                <span>{textValue(point.action_label)}</span>
                <span>{eventExplanationStatusLabel(textValue(point.quality_status, 'unknown'))}</span>
              </div>
            ))}
          </div>
        ) : <p className="muted">该事件没有保存评分时间线，通常表示它不是历史回放确认事件。</p>}
        <p className="event-source-note">来源：{explanation.sources.length ? explanation.sources.join('、') : '未记录'} · 未来数据引用：{explanation.future_data_used === true ? '是' : explanation.future_data_used === false ? '否' : '未记录'}</p>
        {reviewSummary && (
          <div className="event-source-context">
            <strong>统一结论来源</strong>
            <span>观察日期：{evidence?.observation_dates?.join('、') || '未记录'}</span>
            <span>结算日期：{evidence?.settlement_dates?.join('、') || '未记录'}</span>
            <span>来源表：{evidence?.source_tables?.join('、') || '未记录'}</span>
            <span>版本链：{evidence?.version_chain || '未记录'} · 宇宙作用域：{evidence?.universe_snapshot_id || '未记录'}</span>
          </div>
        )}
      </details>
    </section>
  );
}

function ResearchEventAiReportPanel({ report, loading, error, generating, onGenerate, feedbackSaving, feedbackError, onFeedback }: {
  report: ResearchEventAiReport | null;
  loading: boolean;
  error: string | null;
  generating: boolean;
  onGenerate: () => void;
  feedbackSaving: boolean;
  feedbackError: string | null;
  onFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
}) {
  const [feedbackComment, setFeedbackComment] = useState(report?.feedback?.comment ?? '');
  const sections = report?.sections ?? {};
  const sectionEntries = ['复盘结论', '主要驱动', '贡献个股', '风险与数据缺口', '后续观察']
    .map((title) => ({ title, content: sections[title] ?? '' }))
    .filter((item) => item.content);
  useEffect(() => {
    setFeedbackComment(report?.feedback?.comment ?? '');
  }, [report?.report_id, report?.feedback?.comment]);
  return (
    <section id="research-event-ai-report" className="research-event-ai-report">
      <div className="research-event-ai-report-head">
        <div>
          <h3>AI 复盘报告</h3>
          <p>只基于已保存的事件解释、篮子结算和个股归因生成，不改变系统评分或收益结果。</p>
        </div>
        <button type="button" className="decision-action" onClick={onGenerate} disabled={generating || loading}>
          <RefreshCw size={14} />
          {generating ? '生成中' : report ? '刷新报告' : '生成复盘报告'}
        </button>
      </div>
      {loading && <p className="muted">正在读取已保存报告…</p>}
      {error && <p className="quality-error">复盘报告加载失败：{error}</p>}
      {!loading && !error && !report && <p className="muted">尚未生成报告。点击按钮后才会调用 LLM，生成结果会按事件结算状态保存。</p>}
      {report && (
        <>
          <div className="research-event-ai-report-meta">
            <span>数据质量：{eventExplanationStatusLabel(report.input_quality_status)}</span>
            <span>收益状态：{eventExplanationStatusLabel(report.settlement_status)}</span>
            <span>{report.cache_source === 'database' ? '已从数据库复用' : '本次生成'}</span>
          </div>
          <div className="research-event-ai-report-sections">
            {sectionEntries.length ? sectionEntries.map((section) => (
              <article key={section.title}>
                <h4>{section.title}</h4>
                <p>{section.content}</p>
              </article>
            )) : <p>{report.content}</p>}
          </div>
          <details className="research-event-ai-report-sources">
            <summary>查看报告来源与版本</summary>
            <p>版本 {report.report_version} · 输入签名 {report.input_signature.slice(0, 16)}…</p>
            <p>来源表：{report.source_tables.join('、') || '未记录'}</p>
            <p>来源日期：{report.source_dates.join('、') || '未记录'}</p>
            {(() => {
              const chain = recordValue(report.facts?.decision_chain);
              if (!chain) return null;
              const missing = Array.isArray(chain.missing_nodes) ? chain.missing_nodes.map(String) : [];
              return (
                <p>
                  决策链：{eventExplanationStatusLabel(String(chain.status || ''))} · {numberValue(chain.available_count, 0)}/{numberValue(chain.required_count, 0)} 项有证据
                  {missing.length ? ` · 缺少 ${missing.join('、')}` : ''}
                </p>
              );
            })()}
            <p>{report.caption || '未记录模型路由信息'}</p>
          </details>
          <div className="research-event-ai-report-feedback">
            <div className="research-event-ai-report-feedback-head">
              <div>
                <strong>报告质量反馈</strong>
                <small>只评价这份报告是否有助于复盘，不会改变评分、收益或研究事件。</small>
              </div>
              {report.feedback && <span>{report.feedback.rating === 'helpful' ? '已标记有帮助' : '已标记需修正'}</span>}
            </div>
            <textarea
              value={feedbackComment}
              maxLength={500}
              onChange={(event) => setFeedbackComment(event.target.value)}
              placeholder="可选：补充事实错误、遗漏证据或希望改进的地方"
              rows={2}
              disabled={feedbackSaving}
            />
            <div className="research-event-ai-report-feedback-actions">
              <button type="button" onClick={() => onFeedback('helpful', feedbackComment)} disabled={feedbackSaving}>
                <ThumbsUp size={13} />
                {feedbackSaving ? '提交中' : '有帮助'}
              </button>
              <button type="button" onClick={() => onFeedback('needs_revision', feedbackComment)} disabled={feedbackSaving}>
                <ThumbsDown size={13} />
                {feedbackSaving ? '提交中' : '需修正'}
              </button>
            </div>
            {feedbackError && <p className="quality-error">反馈提交失败：{feedbackError}</p>}
          </div>
        </>
      )}
    </section>
  );
}

function ResearchCurvePanel({ rows }: { rows: ResearchBasketReturn[] }) {
  const curveRows = useMemo(
    () => rows
      .filter((item) => (item.detail?.curve ?? []).length > 1)
      .sort((left, right) => left.horizon_days - right.horizon_days),
    [rows],
  );
  const [selectedHorizon, setSelectedHorizon] = useState<number | null>(null);
  useEffect(() => {
    setSelectedHorizon((current) => {
      if (!curveRows.length) return null;
      return current !== null && curveRows.some((item) => item.horizon_days === current)
        ? current
        : (curveRows.filter((item) => item.status === 'settled').slice(-1)[0] ?? curveRows[curveRows.length - 1]).horizon_days;
    });
  }, [curveRows]);
  const row = curveRows.find((item) => item.horizon_days === selectedHorizon)
    ?? curveRows.filter((item) => item.status === 'settled').slice(-1)[0]
    ?? curveRows[curveRows.length - 1]
    ?? null;
  const curve = row?.detail?.curve ?? [];
  const review = row?.detail?.review;
  const benchmark = row?.detail?.benchmark ?? null;
  const width = 720;
  const height = 260;
  const padding = { top: 18, right: 28, bottom: 32, left: 44 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const values = curve.flatMap((point) => [point.basket_return_pct, point.benchmark_return_pct, point.excess_return_pct].map(chartNumber)).filter((value): value is number => value !== null);
  const minValue = values.length ? Math.min(...values, 0) : -1;
  const maxValue = values.length ? Math.max(...values, 0) : 1;
  const span = Math.max(1, maxValue - minValue);
  const yMin = minValue - span * 0.15;
  const yMax = maxValue + span * 0.15;
  const xFor = (index: number) => padding.left + (curve.length <= 1 ? 0 : (index / (curve.length - 1)) * plotWidth);
  const yFor = (value: number) => padding.top + ((yMax - value) / (yMax - yMin)) * plotHeight;
  const makeSeries = (field: keyof ResearchReturnCurvePoint) => curve
    .map((point, index) => ({ value: chartNumber(point[field]), x: xFor(index) }))
    .filter((point): point is { value: number; x: number } => point.value !== null)
    .map((point) => ({ x: point.x, y: yFor(point.value) }));
  const basketPath = chartPath(makeSeries('basket_return_pct'));
  const benchmarkPath = chartPath(makeSeries('benchmark_return_pct'));
  const excessPath = chartPath(makeSeries('excess_return_pct'));
  const zeroY = yFor(0);
  const firstDate = curve[0]?.trade_date ?? '-';
  const lastDate = curve[curve.length - 1]?.trade_date ?? '-';
  return (
    <div id="research-curve-panel" className="research-curve-panel">
      <div className="research-curve-head">
        <div>
          <h3>收益曲线</h3>
          <p>{row ? `T+${row.horizon_days} · ${firstDate} → ${lastDate}` : '暂无可用曲线'}</p>
        </div>
        <div className="curve-head-tools">
          {curveRows.length > 1 && (
            <div className="curve-horizon-switch" role="tablist" aria-label="收益曲线周期">
              {curveRows.map((item) => (
                <button
                  type="button"
                  role="tab"
                  aria-selected={item.horizon_days === row?.horizon_days}
                  className={item.horizon_days === row?.horizon_days ? 'active' : ''}
                  key={item.horizon_days}
                  onClick={() => setSelectedHorizon(item.horizon_days)}
                >
                  T+{item.horizon_days}
                </button>
              ))}
            </div>
          )}
          <div className="curve-legend">
            <span><i className="legend-basket" />篮子</span>
            <span><i className="legend-benchmark" />{textValue(benchmark?.name, '沪深300')}</span>
            <span><i className="legend-excess" />超额</span>
          </div>
        </div>
      </div>
      {curve.length > 1 ? (
        <svg className="return-curve" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="研究复盘收益曲线">
          <line x1={padding.left} x2={width - padding.right} y1={zeroY} y2={zeroY} className="curve-zero" />
          <line x1={padding.left} x2={padding.left} y1={padding.top} y2={height - padding.bottom} className="curve-axis" />
          <line x1={padding.left} x2={width - padding.right} y1={height - padding.bottom} y2={height - padding.bottom} className="curve-axis" />
          {basketPath && <path d={basketPath} className="curve-line curve-basket" />}
          {benchmarkPath && <path d={benchmarkPath} className="curve-line curve-benchmark" />}
          {excessPath && <path d={excessPath} className="curve-line curve-excess" />}
          <text x={padding.left} y={height - 10}>{firstDate}</text>
          <text x={width - padding.right - 72} y={height - 10}>{lastDate}</text>
          <text x={8} y={zeroY - 4}>0%</text>
          <text x={8} y={padding.top + 8}>{maxValue.toFixed(1)}%</text>
          <text x={8} y={height - padding.bottom}>{minValue.toFixed(1)}%</text>
        </svg>
      ) : (
        <p className="muted">当前复盘没有足够连续行情生成收益曲线。</p>
      )}
      <div className="review-box">
        <strong>{textValue(review?.verdict, '暂无结论')}</strong>
        <span>{textValue(review?.summary, '等待更多交易日数据后生成复盘解释。')}</span>
      </div>
    </div>
  );
}


function ResearchAttributionPanel({ row, context, onPickStock }: { row: ResearchBasketReturn | null; context: StockResearchContext; onPickStock: (symbol: string, context?: StockResearchContext) => void }) {
  const stocks = (row?.detail?.attribution?.stocks ?? []) as ResearchAttributionStock[];
  const concentration = row?.detail?.attribution?.top1_abs_concentration_pct;
  return (
    <div id="research-attribution-panel" className="attribution-panel">
      <div className="attribution-head">
        <div>
          <h3>个股贡献归因</h3>
          <p>{row ? `T+${row.horizon_days} ? 贡献值 = 个股收益率 ? 篮子权重` : '暂无可用归因'}</p>
        </div>
        <span>最大单票贡献集中度 {percentValue(concentration)}</span>
      </div>
      {stocks.length ? (
        <div className="attribution-table">
          <div className="attribution-table-head">
            <span>股票</span>
            <span>权重</span>
            <span>个股收益</span>
            <span>贡献值</span>
            <span>最大回撤</span>
            <span>区间</span>
            <span>操作</span>
          </div>
          {stocks.map((stock) => (
            <div className="attribution-table-row" key={`${row?.horizon_days}-${stock.stock_code}`}>
              <strong>{textValue(stock.stock_code)} {textValue(stock.stock_name, '')}</strong>
              <span>{percentValue(Number(stock.weight) * 100, 2)}</span>
              <span className={signedClass(stock.return_pct)}>{percentValue(stock.return_pct)}</span>
              <span className={signedClass(stock.contribution_pct)}>{percentValue(stock.contribution_pct)}</span>
              <span className={signedClass(stock.max_drawdown_pct)}>{percentValue(stock.max_drawdown_pct)}</span>
              <small>{textValue(stock.entry_trade_date)} / {textValue(stock.exit_trade_date)}</small>
              <button
                type="button"
                onClick={() => stock.stock_code && onPickStock(stock.stock_code, {
                  ...context,
                  contributionPctPoints: stock.contribution_pct,
                  forwardReturnPct: stock.return_pct,
                })}
              >
                查看个股
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">当前复盘还没有可用的个股贡献归因。</p>
      )}
    </div>
  );
}


function researchEventComparisonQualityLabel(value?: string | null) {
  return ({ passed: '完整', partial: '部分可用', insufficient: '数据不足' } as Record<string, string>)[value ?? ''] ?? '未记录';
}

function researchPhaseDirectionLabel(value?: string | null) {
  return ({ rising: '评分上升', falling: '评分下降', flat: '评分持平', not_recorded: '评分未记录' } as Record<string, string>)[value ?? ''] ?? '未记录';
}

function ResearchEventComparisonSection({ data, selectedEventId, onSelect }: { data: ResearchEventComparisonData | null; selectedEventId: string; onSelect: (eventId: string) => void }) {
  if (!data) return null;
  const renderHorizon = (event: ResearchEventComparisonEvent, horizon: number) => {
    const row = event.horizons[String(horizon)];
    if (!row) return <span className="event-comparison-return muted">-</span>;
    return (
      <span className={`event-comparison-return ${signedClass(row.excess_return_pct)}`}>
        <strong>{row.status === 'settled' ? percentValue(row.excess_return_pct) : researchStatusLabel(row.status)}</strong>
        {row.status === 'settled' && <small>篮子 {percentValue(row.basket_return_pct)}</small>}
      </span>
    );
  };
  return (
    <section className="research-event-comparison-section">
      <div className="research-event-comparison-head">
        <div>
          <strong>同题材事件对比</strong>
          <small>逐条比较同一题材的研究事件，判断是否可重复、是否由单票驱动；不改变原收益口径。</small>
        </div>
        <span>{data.group_count} 个题材 · {data.event_count} 个事件</span>
      </div>
      <div className="research-event-comparison-groups">
        {data.groups.map((group: ResearchEventComparisonGroup) => {
          const primary = group.horizon_summary['5'] ?? group.horizon_summary['10'] ?? group.horizon_summary['20'];
          return (
            <details className="research-event-comparison-group" key={group.key} open={group.event_count > 1}>
              <summary>
                <strong>{group.theme_name}</strong>
                <span>{group.event_count} 次事件 · {group.repeatability.label} · {group.driver_pattern.label}</span>
              </summary>
              <div className="research-event-comparison-summary">
                <div><span>可比事件</span><strong>{group.repeatability.observed_event_count ?? 0}</strong></div>
                <div><span>T+5 覆盖</span><strong>{percentValue(primary?.coverage_pct)}</strong></div>
                <div><span>平均超额</span><strong className={signedClass(primary?.average_excess_return_pct)}>{percentValue(primary?.average_excess_return_pct)}</strong></div>
                <div><span>胜率</span><strong>{percentValue(primary?.win_rate_pct)}</strong></div>
                <div><span>可重复性</span><strong>{group.repeatability.label}</strong><small>{group.repeatability.reason}</small></div>
                <div><span>驱动形态</span><strong>{group.driver_pattern.label}</strong><small>{group.driver_pattern.reason}</small></div>
              </div>
              <div className="research-phase-analysis">
                <div className="research-phase-analysis-head">
                  <div>
                    <strong>阶段变化与评分趋势</strong>
                    <small>{group.phase_summary.reason}</small>
                  </div>
                  <span>{researchEventComparisonQualityLabel(group.phase_summary.quality_status)}</span>
                </div>
                <div className="research-phase-summary">
                  <div><span>阶段路径</span><strong>{group.phase_summary.stage_path.length ? group.phase_summary.stage_path.join(' → ') : '未记录'}</strong></div>
                  <div><span>评分变化</span><strong className={signedClass(group.phase_summary.score_delta)}>{numberValue(group.phase_summary.score_start)} → {numberValue(group.phase_summary.score_end)}</strong><small>{researchPhaseDirectionLabel(group.phase_summary.score_direction)} · {group.phase_summary.transition_count} 次阶段变化</small></div>
                  <div><span>变化后收益覆盖</span><strong>{percentValue(group.phase_summary.post_transition_outcome.coverage_pct)}</strong><small>{group.phase_summary.post_transition_outcome.settled_event_count}/{group.phase_summary.post_transition_outcome.event_count} 个阶段变化事件</small></div>
                  <div><span>变化后平均超额</span><strong className={signedClass(group.phase_summary.post_transition_outcome.average_excess_return_pct)}>{percentValue(group.phase_summary.post_transition_outcome.average_excess_return_pct)}</strong><small>胜率 {percentValue(group.phase_summary.post_transition_outcome.win_rate_pct)}</small></div>
                </div>
                <div className="research-phase-timeline">
                  <div className="research-phase-timeline-row header">
                    <span>事件日期</span><span>阶段变化</span><span>评分变化</span><span>间隔</span><span>变化后收益</span>
                  </div>
                  {group.phase_timeline.map((point) => {
                    const outcome = point.post_transition_outcome;
                    return (
                      <button
                        type="button"
                        className={selectedEventId === point.research_event_id ? 'research-phase-timeline-row active' : 'research-phase-timeline-row'}
                        key={point.research_event_id}
                        onClick={() => onSelect(point.research_event_id)}
                      >
                        <span><strong>{point.event_date}</strong><small>{textValue(point.theme_stage, '阶段未记录')}</small></span>
                        <span>{point.stage_transition_label}</span>
                        <span className={signedClass(point.score_delta)}><strong>{point.score_delta == null ? '-' : `${point.score_delta > 0 ? '+' : ''}${point.score_delta.toFixed(2)}`}</strong><small>{researchPhaseDirectionLabel(point.score_direction)}</small></span>
                        <span>{point.days_since_previous == null ? '-' : `${point.days_since_previous} 天`}</span>
                        <span className={signedClass(outcome?.excess_return_pct)}>{outcome?.status === 'settled' ? percentValue(outcome.excess_return_pct) : outcome ? researchStatusLabel(outcome.status || '') : '-'}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="research-event-comparison-table">
                <div className="research-event-comparison-row header">
                  <span>事件日期</span><span>评分 / 阶段</span><span>篮子</span><span>T+5</span><span>T+10</span><span>T+20</span><span>主要贡献</span><span>质量</span>
                </div>
                {group.events.map((event) => {
                  const top = event.preferred_outcome?.top_contributor;
                  return (
                    <button
                      type="button"
                      className={selectedEventId === event.research_event_id ? 'research-event-comparison-row active' : 'research-event-comparison-row'}
                      key={event.research_event_id}
                      onClick={() => onSelect(event.research_event_id)}
                    >
                      <span><strong>{event.event_date}</strong><small>{event.event_type || '-'}</small></span>
                      <span><strong>{numberValue(event.theme_score)}</strong><small>{textValue(event.theme_stage, '阶段未记录')}</small></span>
                      <span>{event.basket_size} 只</span>
                      {data.horizons.map((horizon) => <React.Fragment key={horizon}>{renderHorizon(event, horizon)}</React.Fragment>)}
                      <span><strong>{textValue(top?.stock_code, '-')}</strong><small>{textValue(top?.stock_name, '')}</small></span>
                      <span>{researchEventComparisonQualityLabel(event.input_quality_status)}</span>
                    </button>
                  );
                })}
              </div>
            </details>
          );
        })}
        {!data.groups.length && <p className="muted">当前筛选条件下没有可对比的研究事件。</p>}
      </div>
      <small className="comparison-note">可重复性至少需要两个有可比收益的事件；阶段、评分和贡献只读取事件当时已保存的数据。</small>
    </section>
  );
}

function ResearchDomainComparisonSection({ data, domains }: { data: ResearchDomainComparisonData | null; domains: DomainListItem[] }) {
  const status = data?.conclusion?.quality_status ?? 'insufficient';
  const domainNames = useMemo(() => new Map(domains.map((domain) => [domain.domain_id, domain.name])), [domains]);
  return (
    <section className={`research-domain-comparison ${status}`}>
      <div className="research-domain-comparison-head">
        <div>
          <strong>领域横向比较 · T+{data?.horizon_days ?? 5}</strong>
          <small>跨全部已保存领域汇总研究事件；只使用已结算篮子收益，不把样本不足的领域纳入结论。</small>
        </div>
        <span>{data?.domain_count ?? 0} 个领域 · 可比较 {data?.comparable_domain_count ?? 0} 个</span>
      </div>
      {data?.conclusion && (
        <div className={`research-domain-conclusion ${status}`}>
          <span>{data.conclusion.label}</span>
          <p>{data.conclusion.reason}</p>
        </div>
      )}
      <div className="research-domain-comparison-table">
        <div className="research-domain-comparison-row header">
          <span>领域</span><span>事件 / 题材</span><span>结算覆盖</span><span>平均收益</span><span>平均超额</span><span>基准胜率</span><span>代表题材</span><span>质量</span>
        </div>
        {data?.rows.map((row) => {
          const metrics = row.metrics;
          const bestTheme = row.best_theme;
          return (
            <div className="research-domain-comparison-row" key={row.domain_id}>
              <strong title={row.domain_id}>{domainNames.get(row.domain_id) || row.domain_name}</strong>
              <span>{metrics.settled_event_count ?? 0}/{metrics.event_count ?? 0} · {row.theme_count} 个</span>
              <span>{percentValue(metrics.settlement_coverage_pct)}</span>
              <span className={signedClass(metrics.average_basket_return_pct)}>{percentValue(metrics.average_basket_return_pct)}</span>
              <span className={signedClass(metrics.average_excess_return_pct)}>{percentValue(metrics.average_excess_return_pct)}</span>
              <span>{percentValue(metrics.benchmark_win_rate_pct)}</span>
              <span title={bestTheme?.theme_id || undefined}>{bestTheme ? `${bestTheme.theme_name} · ${percentValue(bestTheme.average_excess_return_pct)}` : '-'}</span>
              <small>{metrics.status === 'passed' ? '完整' : metrics.status === 'partial' ? '部分' : '数据不足'}</small>
            </div>
          );
        })}
        {!data && <p className="muted">正在读取领域横向比较…</p>}
        {data && !data.rows.length && <p className="muted">当前筛选条件下没有跨领域研究结算样本。</p>}
      </div>
      <small className="comparison-note">“可比较”要求单个领域至少有 2 条已结算事件；领域排名只作复盘统计，不代表交易建议。</small>
    </section>
  );
}

function ResearchRecognitionComparisonSection({ data }: { data: ResearchRecognitionComparisonData | null }) {
  if (!data) return null;
  const modes = ['first_signal', 'lagged', 'unclassified'];
  const modeRows = modes
    .map((mode) => data.modes.find((item) => item.mode === mode))
    .filter((item): item is ResearchRecognitionComparisonData['modes'][number] => Boolean(item));
  return (
    <section className="research-recognition-comparison">
      <div className="research-recognition-comparison-head">
        <div>
          <strong>首发识别 vs 滞后识别</strong>
          <small>只比较历史回填事件；收益读取已保存结算事实，不重新计算评分或行情。</small>
        </div>
        <span>{data.historical_backfill_event_count} 条已标记样本 · 未标记 {data.unclassified_event_count} 条</span>
      </div>
      <div className="research-recognition-comparison-gate">
        <strong>比较口径</strong>
        <span>每个识别模式至少 {data.minimum_settled_events_per_mode} 条已结算事件，才升级为强比较。</span>
        <span>当前只展示可观察差异，不代表统计结论。</span>
      </div>
      <div className="research-recognition-comparison-table">
        <div className="research-recognition-comparison-row header">
          <span>识别模式</span><span>事件数</span><span>平均滞后</span><span>T+5</span><span>T+10</span><span>T+20</span>
        </div>
        {modeRows.map((mode) => (
          <div className="research-recognition-comparison-row" key={mode.mode}>
            <strong>{mode.label}</strong>
            <span>{mode.event_count}</span>
            <span>{mode.average_lag_days == null ? '-' : `${numberValue(mode.average_lag_days, 1)} 天`}</span>
            {[5, 10, 20].map((horizon) => {
              const metrics = mode.horizons[String(horizon)];
              return (
                <span key={horizon} className={signedClass(metrics?.average_excess_return_pct)}>
                  <strong>{metrics?.settled_event_count ?? 0}/{metrics?.event_count ?? 0}</strong>
                  <small>{metrics?.average_excess_return_pct == null ? researchStatusLabel(metrics?.status || '') : `超额 ${percentValue(metrics.average_excess_return_pct)}`}</small>
                </span>
              );
            })}
          </div>
        ))}
      </div>
      <div className="research-recognition-comparison-conclusions">
        {[5, 10, 20].map((horizon) => {
          const conclusion = data.conclusions[String(horizon)];
          return (
            <div key={horizon} className={`research-recognition-comparison-conclusion ${conclusion?.quality_status || 'insufficient'}`}>
              <strong>T+{horizon} · {conclusion?.label || '样本不足'}</strong>
              <span>{conclusion?.reason || '暂无可比较的首发与滞后结算样本。'}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ResearchSimilarCasesPanel({ data, loading, error, onSelect }: {
  data: ResearchSimilarCasesData | null;
  loading: boolean;
  error: string | null;
  onSelect: (researchEventId: string) => void;
}) {
  if (loading) return <section className="research-similar-cases"><p className="muted">正在查找结构化历史相似案例…</p></section>;
  if (error) return <section className="research-similar-cases"><p className="quality-error">历史相似案例读取失败：{error}</p></section>;
  if (!data) return null;
  return (
    <section className="research-similar-cases">
      <div className="research-similar-cases-head">
        <div>
          <strong>历史相似案例</strong>
          <small>按领域、题材、产业链节点、事件类型和篮子重合度匹配；不调用当前行情，也不构成交易建议。</small>
        </div>
        <span>{data.cases.length} 条 · 门槛 {numberValue(data.minimum_similarity_score, 0)} 分</span>
      </div>
      {data.cases.length ? (
        <div className="research-similar-cases-list">
          {data.cases.map((item) => (
            <button
              type="button"
              className="research-similar-case"
              key={item.research_event_id}
              onClick={() => onSelect(item.research_event_id)}
            >
              <span className="research-similar-case-title">
                <strong>{textValue(item.theme_name, item.theme_id)}</strong>
                <em>{numberValue(item.similarity_score, 0)} 分</em>
              </span>
              <span className="research-similar-case-meta">
                {item.domain_id} · {item.event_date} · {item.recognition_mode === 'first_signal' ? '首发识别' : item.recognition_mode === 'lagged' ? '滞后识别' : '未标记'}
              </span>
              <span className="research-similar-case-reasons">
                {item.match_reasons.map((reason) => (
                  <small key={reason.code}>{reason.label} +{numberValue(reason.points, 0)}</small>
                ))}
              </span>
              <span className="research-similar-case-horizons">
                {[5, 10, 20].map((horizon) => {
                  const cell = item.horizon_summary[String(horizon)];
                  return (
                    <small key={horizon} className={signedClass(cell?.excess_return_pct)}>
                      T+{horizon} {cell?.status === 'settled' ? percentValue(cell.excess_return_pct) : researchStatusLabel(cell?.status || 'missing')}
                    </small>
                  );
                })}
              </span>
            </button>
          ))}
        </div>
      ) : (
        <p className="muted">当前没有达到结构化相似度门槛的历史事件。</p>
      )}
      <details className="research-similar-cases-policy">
        <summary>查看相似度规则</summary>
        <p>同领域 30 分；同题材 35 分；同产业链节点 20 分；同事件类型 5 分；同识别模式 5 分；篮子重合度按 Jaccard 比例计 0–10 分。只展示总分不低于门槛的案例。</p>
      </details>
    </section>
  );
}

function ResearchObservationPointsPanel({ data, loading, error }: {
  data: ResearchObservationPointsData | null;
  loading: boolean;
  error: string | null;
}) {
  if (loading) return <section className="research-observation-points"><p className="muted">正在整理相似案例观察点…</p></section>;
  if (error) return <section className="research-observation-points"><p className="quality-error">观察点读取失败：{error}</p></section>;
  if (!data) return null;
  const statusLabels: Record<string, string> = {
    positive: '偏强',
    negative: '偏弱',
    neutral: '无明确方向',
    insufficient: '样本不足',
  };
  return (
    <section className="research-observation-points">
      <div className="research-observation-points-head">
        <div>
          <strong>规则化观察点</strong>
          <small>由历史相似案例的已结算结果派生，只作为后续核验提示。</small>
        </div>
        <span>{data.available_horizon_count}/3 个周期达到样本门槛</span>
      </div>
      <div className="research-observation-point-grid">
        {data.points.map((point) => (
          <article className={`research-observation-point ${point.status}`} key={point.point_id}>
            <div className="research-observation-point-title">
              <strong>T+{point.horizon_days} · {point.label}</strong>
              <span>{statusLabels[point.status] || point.status}</span>
            </div>
            <div className="research-observation-point-metrics">
              <span>样本 <b>{point.observed.settled_case_count}</b></span>
              <span>平均超额 <b>{percentValue(point.observed.average_excess_return_pct)}</b></span>
              <span>胜率 <b>{percentValue(point.observed.win_rate_pct, 1)}</b></span>
            </div>
            <p>{point.reason}</p>
            <small>来源事件 {point.observed.source_event_ids.length ? point.observed.source_event_ids.join('、') : '暂无'}</small>
          </article>
        ))}
      </div>
      <small className="research-observation-points-note">{data.policy.disclaimer || '观察点只用于研究排序和后续核验，不是买卖指令。'}</small>
    </section>
  );
}

function stabilityStatusLabel(status?: string) {
  return ({ strong: '达到参考门槛', observation: '初步观察', insufficient: '样本不足' } as Record<string, string>)[status ?? ''] ?? '待计算';
}

function uncertaintyStatusLabel(status?: string) {
  return ({ reference: '参考样本', observation: '初步观察', insufficient: '样本不足' } as Record<string, string>)[status ?? ''] ?? '待计算';
}

function statisticalInferenceLabel(status?: string) {
  return ({
    significant_positive: '观察到正向统计差异',
    significant_negative: '观察到负向统计差异',
    not_significant: '校正后证据不足',
    insufficient: '样本不足，未检验',
    exploratory: '探索性检验',
    reference: '参考性检验',
  } as Record<string, string>)[status ?? ''] ?? '未执行';
}

function statisticalOriginLabel(origin?: string) {
  return ({
    historical_reconstructed: '历史重构样本',
    live_observed: '实际观察样本',
    mixed: '历史重构与实际观察混合',
    unknown: '来源未标记',
  } as Record<string, string>)[origin ?? ''] ?? '来源未标记';
}

function statisticalPValue(value?: number | null) {
  if (value === null || value === undefined) return '-';
  if (value < 0.0001) return '<0.0001';
  return numberValue(value, 4);
}

function decisionChainSummaryLabel(chain?: ResearchDecisionChain | null) {
  if (!chain) return '未读取';
  return `${eventExplanationStatusLabel(chain.status)} ${chain.available_count ?? 0}/${chain.required_count ?? 4}`;
}

function ResearchDecisionChainCoveragePanel({ coverage }: { coverage?: ResearchDecisionChainCoverage | null }) {
  if (!coverage) return null;
  return (
    <section className={`research-stability-decision-coverage ${coverage.status}`}>
      <div className="research-stability-decision-coverage-head">
        <div>
          <strong>决策证据覆盖</strong>
          <small>只判断当前事件样本的产业逻辑、市场验证、题材阶段和动作信号是否有保存证据。</small>
        </div>
        <span>{eventExplanationStatusLabel(coverage.status)} · 完整 {coverage.complete_event_count}/{coverage.event_count}</span>
      </div>
      <div className="research-stability-decision-coverage-grid">
        <div>
          <span>四项齐全</span>
          <strong>{coverage.complete_event_count}/{coverage.event_count}</strong>
          <small>{percentValue(coverage.complete_coverage_pct)} 覆盖</small>
        </div>
        {coverage.nodes.map((node) => (
          <div key={node.key}>
            <span>{node.label}</span>
            <strong>{node.available_event_count}/{node.event_count}</strong>
            <small>{percentValue(node.coverage_pct)} 覆盖</small>
          </div>
        ))}
      </div>
      <small className="research-stability-decision-coverage-note">{coverage.quality_policy || '该指标只用于判断证据完整度，不改变收益统计或稳定性门槛。'}</small>
    </section>
  );
}

function ResearchConclusionReadinessPanel({ readiness }: { readiness?: ResearchConclusionReadiness | null }) {
  if (!readiness) return null;
  const statusLabels: Record<string, string> = {
    ready: '可形成完整结论',
    partial: '部分可用',
    insufficient: '暂不可用',
  };
  return (
    <section className={`research-conclusion-readiness ${readiness.status}`}>
      <div className="research-conclusion-readiness-head">
        <div>
          <strong>结论可用性</strong>
          <small>同时检查事件日决策证据和 T+5/T+10/T+20 的可比收益，不把单一已结算周期当作完整结论。</small>
        </div>
        <span>{statusLabels[readiness.status] || '未判定'} · {readiness.ready_event_count}/{readiness.event_count}</span>
      </div>
      <div className="research-conclusion-readiness-grid">
        <div>
          <span>完整结论</span>
          <strong>{readiness.ready_event_count}/{readiness.event_count}</strong>
          <small>{percentValue(readiness.ready_coverage_pct)} 覆盖</small>
        </div>
        <div>
          <span>决策证据</span>
          <strong>{readiness.decision_chain_complete_event_count}/{readiness.event_count}</strong>
          <small>四项齐全</small>
        </div>
        <div>
          <span>三周期结算</span>
          <strong>{readiness.full_horizon_settled_event_count}/{readiness.event_count}</strong>
          <small>T+5/T+10/T+20</small>
        </div>
        {readiness.horizons.map((horizon) => (
          <div key={horizon.horizon_days}>
            <span>T+{horizon.horizon_days} 可用</span>
            <strong>{horizon.ready_event_count}/{horizon.event_count}</strong>
            <small>{percentValue(horizon.ready_coverage_pct)} 覆盖</small>
          </div>
        ))}
      </div>
      <small className="research-conclusion-readiness-note">{readiness.reason} {readiness.quality_policy || ''}</small>
    </section>
  );
}

function ResearchStabilityPanel({ data, filters, chainNodes, onChangeFilters, onSelect }: { data: ResearchStabilitySummary | null; filters: ResearchFilterState; chainNodes: ChainOpportunity[]; onChangeFilters: (patch: Partial<ResearchFilterState>) => void; onSelect: (eventId: string) => void }) {
  const summary = data?.horizon_summary ?? {};
  const status = data?.status ?? 'insufficient';
  const groups = data?.groups ?? [];
  const highlightButton = (highlight?: { research_event_id?: string | null; event_date?: string | null } | null) => {
    if (!highlight?.research_event_id) return null;
    return (
      <button type="button" className="research-stability-event-link" onClick={() => onSelect(String(highlight.research_event_id))}>
        {highlight.event_date || '查看事件'} <ChevronRight size={13} />
      </button>
    );
  };
  return (
    <section className={`research-stability-section ${status}`}>
      <div className="research-stability-head">
        <div>
          <strong>多事件稳定性汇总</strong>
          <small>将同一筛选范围内的研究事件放在一起观察，平均值、分位数、波动和基准胜率均只使用已结算结果。</small>
          <small>正式统计只包含用户实际确认的研究事件；开发阶段历史重构样本仅用于验收和回看{data?.sample_policy?.excluded_event_count ? `，本次已排除 ${data.sample_policy.excluded_event_count} 条` : ''}。</small>
        </div>
        <span className={`research-stability-status ${status}`}>{stabilityStatusLabel(data?.status)}</span>
      </div>
      <div className="research-stability-filters">
        <span className="research-stability-filter-context">
          当前范围：{filters.domainId || '全部领域'} · {filters.themeId || '全部题材'} · {filters.actionLabel || '全部动作'}
        </span>
        <label>
          <span>产业链节点</span>
          <select value={filters.chainNodeId} onChange={(event) => onChangeFilters({ chainNodeId: event.target.value })}>
            <option value="">全部节点</option>
            {chainNodes.map((node) => <option key={node.node_id} value={node.node_id}>{node.node_name}</option>)}
          </select>
        </label>
        <label>
          <span>识别模式</span>
          <select value={filters.recognitionMode} onChange={(event) => onChangeFilters({ recognitionMode: event.target.value })}>
            <option value="">全部模式</option>
            <option value="first_signal">首发识别</option>
            <option value="lagged">滞后识别</option>
            <option value="unclassified">未标记</option>
          </select>
        </label>
        <label>
          <span>决策证据</span>
          <select value={filters.decisionChainStatus} onChange={(event) => onChangeFilters({ decisionChainStatus: event.target.value })}>
            <option value="">全部证据</option>
            <option value="complete">完整 4/4</option>
            <option value="partial">部分可用</option>
            <option value="insufficient">不足</option>
          </select>
        </label>
        <label>
          <span>起始日期</span>
          <input type="date" value={filters.startDate} onChange={(event) => onChangeFilters({ startDate: event.target.value })} />
        </label>
        <label>
          <span>结束日期</span>
          <input type="date" value={filters.endDate} onChange={(event) => onChangeFilters({ endDate: event.target.value })} />
        </label>
        <label>
          <span>统计截止日</span>
          <input type="date" value={filters.asOfDate} onChange={(event) => onChangeFilters({ asOfDate: event.target.value })} />
        </label>
        {(filters.chainNodeId || filters.recognitionMode || filters.decisionChainStatus || filters.startDate || filters.endDate || filters.asOfDate) && (
          <button type="button" className="quiet-button" onClick={() => onChangeFilters({ chainNodeId: '', recognitionMode: '', decisionChainStatus: '', startDate: '', endDate: '', asOfDate: '' })}>清空范围</button>
        )}
      </div>
      {data ? (
        <>
          <div className="research-stability-summary">
            <div><span>事件样本</span><strong>{data.event_count}</strong></div>
            <div><span>三周期完整</span><strong>{data.complete_event_count}</strong></div>
            <div><span>题材分组</span><strong>{data.group_count}</strong></div>
            <div><span>判断边界</span><strong>{data.reason}</strong></div>
          </div>
          <ResearchDecisionChainCoveragePanel coverage={data.decision_chain_coverage} />
          <ResearchConclusionReadinessPanel readiness={data.conclusion_readiness} />
          <div className="research-stability-horizons">
            {data.horizons.map((horizon) => {
              const item = summary[String(horizon)];
              const inference = data.statistical_inference?.horizons[String(horizon)];
              return (
                <article className={`research-stability-horizon ${item?.status ?? 'insufficient'}`} key={horizon}>
                  <div className="research-stability-horizon-head">
                    <strong>T+{horizon}</strong>
                    <span>{stabilityStatusLabel(item?.status)}</span>
                  </div>
                  <div className="research-stability-metrics">
                    <span>已结算 <b>{item?.settled_event_count ?? 0}/{item?.event_count ?? 0}</b></span>
                    <span>平均收益 <b className={signedClass(item?.average_basket_return_pct)}>{percentValue(item?.average_basket_return_pct)}</b></span>
                    <span>中位收益 <b className={signedClass(item?.median_basket_return_pct)}>{percentValue(item?.median_basket_return_pct)}</b></span>
                    <span>平均超额 <b className={signedClass(item?.average_excess_return_pct)}>{percentValue(item?.average_excess_return_pct)}</b></span>
                    <span>基准胜率 <b>{percentValue(item?.benchmark_win_rate_pct)}</b></span>
                    <span>收益波动 <b>{percentValue(item?.return_stddev_pct)}</b></span>
                    <span>平均回撤 <b className={signedClass(item?.average_max_drawdown_pct)}>{percentValue(item?.average_max_drawdown_pct)}</b></span>
                    <span title="已结算事件中，成本场景仍保持原始超额方向的比例">成本后保持 <b>{item?.conclusion_robustness?.robust_rate_pct == null ? '-' : `${numberValue(item.conclusion_robustness.robust_rate_pct, 1)}%`}</b></span>
                  </div>
                  <div className="research-stability-range">
                    <span>超额范围 {percentValue(item?.min_excess_return_pct)} → {percentValue(item?.max_excess_return_pct)}</span>
                    <span>{item?.label ?? '样本不足'}</span>
                  </div>
                  <div className={`research-stability-uncertainty ${item?.uncertainty_summary?.status ?? 'insufficient'}`}>
                    <div className="research-stability-uncertainty-head">
                      <span>收益不确定性观察</span>
                      <b>{uncertaintyStatusLabel(item?.uncertainty_summary?.status)}</b>
                    </div>
                    <div className="research-stability-uncertainty-metrics">
                      <span>可比样本 <b>{item?.uncertainty_summary?.sample_count ?? 0}</b></span>
                      <span>均值 <b className={signedClass(item?.uncertainty_summary?.mean_excess_return_pct)}>{percentValue(item?.uncertainty_summary?.mean_excess_return_pct)}</b></span>
                      <span>95%近似区间 <b>{item?.uncertainty_summary?.interval_lower_pct == null || item?.uncertainty_summary?.interval_upper_pct == null ? '-' : `${percentValue(item.uncertainty_summary.interval_lower_pct)} → ${percentValue(item.uncertainty_summary.interval_upper_pct)}`}</b></span>
                      <span>区间跨零 <b>{item?.uncertainty_summary?.interval_crosses_zero == null ? '-' : item.uncertainty_summary.interval_crosses_zero ? '是' : '否'}</b></span>
                    </div>
                    <small>{item?.uncertainty_summary?.reason || '暂无可比较的已结算超额收益。'}</small>
                  </div>
                  <details className={`research-stability-inference ${inference?.status ?? 'insufficient'}`}>
                    <summary>
                      <span>统计检验（探索性）</span>
                      <b>{statisticalInferenceLabel(inference?.significance_status)}</b>
                    </summary>
                    <div className="research-stability-inference-metrics">
                      <span>检验样本 <b>{inference?.sample_count ?? 0}</b></span>
                      <span>均值 <b className={signedClass(inference?.mean_excess_return_pct)}>{percentValue(inference?.mean_excess_return_pct)}</b></span>
                      <span>t 值 <b>{numberValue(inference?.t_statistic, 4)}</b></span>
                      <span>Holm p 值 <b>{statisticalPValue(inference?.p_value_holm)}</b></span>
                      <span>95% 区间 <b>{inference?.confidence_interval_lower_pct == null || inference?.confidence_interval_upper_pct == null ? '-' : `${percentValue(inference.confidence_interval_lower_pct)} → ${percentValue(inference.confidence_interval_upper_pct)}`}</b></span>
                      <span>样本来源 <b>{statisticalOriginLabel(inference?.sample_origin)}</b></span>
                    </div>
                    <small>{inference?.reason || '当前没有达到统计检验的最低样本门槛。'}</small>
                    <small>截止 {data.statistical_inference?.as_of_date || filters.asOfDate || '今天'} · 双侧单样本 t 检验 · Holm 校正 · 结果不改变评分或动作信号</small>
                  </details>
                  <div className="research-stability-highlights">
                    <span>最佳 {highlightButton(item?.best_event) || '暂无'}</span>
                    <span>最差 {highlightButton(item?.worst_event) || '暂无'}</span>
                  </div>
                  <div className="research-stability-distribution">
                    <div className="research-stability-distribution-head"><span>超额收益分布</span><small>按已结算事件</small></div>
                    {(item?.excess_return_distribution ?? []).map((bucket) => (
                      <div className="research-stability-distribution-row" key={bucket.label}>
                        <span>{bucket.label}</span>
                        <div className="research-stability-distribution-track"><i style={{ width: `${bucket.share_pct}%` }} /></div>
                        <b>{bucket.count}</b>
                      </div>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>
          <ResearchStabilityCostSensitivityPanel data={data} horizons={data.horizons} />
          <div className="research-stability-groups">
            <div className="research-stability-groups-head">
              <strong>题材分组</strong>
              <small>每组单独计算门槛，避免总体样本掩盖某个题材的数据不足。</small>
            </div>
            <div className="research-stability-group-table">
              <div className="research-stability-group-row header">
                <span>题材</span><span>事件</span><span>T+5 超额</span><span>T+10 超额</span><span>T+20 超额</span><span>状态</span>
              </div>
              {groups.map((group) => (
                <div className="research-stability-group-row" key={group.key}>
                  <strong title={`${group.domain_id} / ${group.theme_id}`}>{group.theme_name}</strong>
                  <span>{group.event_count}</span>
                  {[5, 10, 20].map((horizon) => {
                    const item = group.horizons[String(horizon)];
                    return <span key={horizon} className={signedClass(item?.average_excess_return_pct)}>{percentValue(item?.average_excess_return_pct)}</span>;
                  })}
                  <small>{stabilityStatusLabel(group.status)}</small>
                </div>
              ))}
              {!groups.length && <p className="muted">当前筛选条件下暂无研究事件。</p>}
            </div>
          </div>
          <div className="research-stability-events">
            <div className="research-stability-groups-head">
              <strong>事件明细</strong>
              <small>点击事件可回到已有研究详情；收益列显示基准超额，未结算周期保留状态。</small>
            </div>
            <div className="research-stability-event-table">
              <div className="research-stability-event-row header"><span>事件日期 / 题材</span><span>识别模式</span><span>决策链</span><span>T+5</span><span>T+10</span><span>T+20</span><span>状态</span></div>
              {groups.flatMap((group) => group.events ?? []).slice(0, 40).map((event) => (
                <button type="button" className="research-stability-event-row" key={event.research_event_id} onClick={() => onSelect(event.research_event_id)}>
                  <span><strong>{event.event_date}</strong> · {event.theme_name || event.theme_id}</span>
                  <span>{event.recognition_mode === 'first_signal' ? '首发识别' : event.recognition_mode === 'lagged' ? '滞后识别' : '未标记'}</span>
                  <span
                    className={`research-stability-decision-chain ${event.decision_chain?.status ?? 'missing'}`}
                    title={event.decision_chain?.missing_nodes?.length ? `缺少：${event.decision_chain.missing_nodes.join('、')}` : '产业逻辑、市场验证、题材阶段、动作信号均有事件日证据'}
                  >
                    {decisionChainSummaryLabel(event.decision_chain)}
                  </span>
                  {[5, 10, 20].map((horizon) => {
                    const outcome = event.horizons[String(horizon)];
                    const value = outcome?.status === 'settled' ? percentValue(outcome.excess_return_pct) : outcome?.status === 'ongoing' ? '进行中' : outcome?.status === 'insufficient_data' ? '数据不足' : '未生成';
                    return <span key={horizon} className={outcome?.status === 'settled' ? signedClass(outcome.excess_return_pct) : ''}>{value}</span>;
                  })}
                  <small>{event.input_quality_status === 'passed' ? '输入完整' : event.input_quality_status === 'partial' ? '输入部分' : '输入不足'}</small>
                </button>
              ))}
              {!groups.some((group) => group.events?.length) && <p className="muted">当前筛选条件下暂无事件明细。</p>}
            </div>
          </div>
          <small className="comparison-note">门槛：每个周期至少 2 条已结算事件才进入初步观察，至少 5 条才达到参考门槛；这里不生成买卖建议，也不改变原有评分和收益结算。</small>
        </>
      ) : <p className="muted">正在读取多事件稳定性汇总…</p>}
    </section>
  );
}

export function ResearchComparisonPanel({ events, domains, comparison, domainComparison, recognitionComparison, matrix, eventComparison, stability, filters, chainNodes, onChangeFilters, selectedEventId, onSelect }: { events: ResearchEventSummary[]; domains: DomainListItem[]; comparison: ResearchComparisonData | null; domainComparison: ResearchDomainComparisonData | null; recognitionComparison: ResearchRecognitionComparisonData | null; matrix: ResearchComparisonMatrixData | null; eventComparison: ResearchEventComparisonData | null; stability: ResearchStabilitySummary | null; filters: ResearchFilterState; chainNodes: ChainOpportunity[]; onChangeFilters: (patch: Partial<ResearchFilterState>) => void; selectedEventId: string; onSelect: (eventId: string) => void }) {
  const rows = comparison?.rows ?? [];
  return (
    <div className="comparison-panel">
      <div className="comparison-head">
        <div>
          <h3>题材横向比较 · T+{comparison?.horizon_days ?? 5}</h3>
          <p>并排查看研究篮子与同题材动作信号；主统计只使用已结算样本，动作筛选只作用于信号侧。</p>
        </div>
        <span className="comparison-sample-meta">
          研究事件 {comparison?.event_count ?? 0} · 信号复盘 {comparison?.signal_review_count ?? 0}
        </span>
      </div>
      {comparison?.overall && (
        <div className="comparison-summary-metrics">
          <div><span>研究结算覆盖</span><strong>{percentValue(comparison.overall.research?.settlement_coverage_pct)}</strong></div>
          <div><span>研究平均收益</span><strong className={signedClass(comparison.overall.research?.average_basket_return_pct)}>{percentValue(comparison.overall.research?.average_basket_return_pct)}</strong></div>
          <div><span>研究平均超额</span><strong className={signedClass(comparison.overall.research?.average_excess_return_pct)}>{percentValue(comparison.overall.research?.average_excess_return_pct)}</strong></div>
          <div><span>信号结算覆盖</span><strong>{percentValue(comparison.overall.signal?.coverage_pct)}</strong></div>
          <div><span>信号平均收益</span><strong className={signedClass(comparison.overall.signal?.average_forward_return_pct)}>{percentValue(comparison.overall.signal?.average_forward_return_pct)}</strong></div>
          <div><span>信号平均超额</span><strong className={signedClass(comparison.overall.signal?.average_excess_return_pct)}>{percentValue(comparison.overall.signal?.average_excess_return_pct)}</strong></div>
        </div>
      )}
      <ResearchStabilityPanel data={stability} filters={filters} chainNodes={chainNodes} onChangeFilters={onChangeFilters} onSelect={onSelect} />
      <div className="comparison-table">
        <div className="comparison-table-head">
          <span>题材</span>
          <span>研究事件</span>
          <span>研究收益</span>
          <span>研究超额</span>
          <span>信号复盘</span>
          <span>信号收益</span>
          <span>状态</span>
        </div>
        {rows.map((row) => {
          const research = row.research;
          const signal = row.signal;
          const event = events.find((item) => research?.event_ids?.includes(item.research_event_id));
          return (
            <button
              className={event && selectedEventId === event.research_event_id ? 'comparison-row active' : 'comparison-row'}
              type="button"
              key={row.key}
              onClick={() => event && onSelect(event.research_event_id)}
              disabled={!event}
            >
              <strong title={`${row.domain_id} / ${row.theme_id}`}>{row.theme_name}</strong>
              <span>{research ? `${research.settled_event_count ?? 0}/${research.event_count ?? 0}` : '-'}</span>
              <span className={signedClass(research?.average_basket_return_pct)}>{percentValue(research?.average_basket_return_pct)}</span>
              <span className={signedClass(research?.average_excess_return_pct)}>{percentValue(research?.average_excess_return_pct)}</span>
              <span>{signal ? `${signal.settled_count ?? 0}/${signal.review_count ?? 0}` : '-'}</span>
              <span className={signedClass(signal?.average_forward_return_pct)}>{percentValue(signal?.average_forward_return_pct)}</span>
              <small>{row.status === 'passed' ? '完整' : row.status === 'partial' ? '部分' : '数据不足'}</small>
            </button>
          );
        })}
        {!comparison && <p className="muted">正在读取横向比较…</p>}
        {comparison && !rows.length && <p className="muted">当前筛选条件下暂无可比较数据。</p>}
      </div>
      {matrix && (
        <section className="comparison-matrix-section">
          <div className="comparison-matrix-head">
            <div>
              <strong>多周期稳定性</strong>
              <small>同一题材同时比较 T+5、T+10、T+20；缺少周期时只标记部分，不自动判定为稳定趋势。</small>
            </div>
            <span>{matrix.rows.length} 个题材</span>
          </div>
          <div className="comparison-matrix-table">
            <div className="comparison-matrix-row header">
              <span>题材</span>
              <span>T+5</span>
              <span>T+10</span>
              <span>T+20</span>
              <span>综合判断</span>
            </div>
            {matrix.rows.map((row) => {
              const event = events.find((item) => Object.values(row.horizons).some((cell) => cell?.research?.event_ids?.includes(item.research_event_id)));
              const horizonCell = (horizon: number) => {
                const cell = row.horizons[String(horizon)];
                const researchExcess = cell?.research?.average_excess_return_pct;
                const signalExcess = cell?.signal?.average_excess_return_pct;
                const primaryExcess = researchExcess ?? signalExcess;
                const sourceLabel = researchExcess != null && signalExcess != null
                  ? `研究 ${percentValue(researchExcess)} · 信号 ${percentValue(signalExcess)}`
                  : researchExcess != null
                    ? `研究 ${percentValue(researchExcess)}`
                    : signalExcess != null
                      ? `信号 ${percentValue(signalExcess)}`
                      : '暂无已结算超额收益';
                return (
                  <span className={signedClass(primaryExcess)} title={sourceLabel}>
                    <strong>{percentValue(primaryExcess)}</strong>
                    <small>{cell ? sourceLabel : '该周期暂无记录'}</small>
                  </span>
                );
              };
              const active = event && selectedEventId === event.research_event_id;
              return (
                <button
                  className={active ? 'comparison-matrix-row active' : 'comparison-matrix-row'}
                  type="button"
                  key={row.key}
                  onClick={() => event && onSelect(event.research_event_id)}
                  disabled={!event}
                >
                  <strong title={`${row.domain_id ?? '-'} / ${row.theme_id ?? '-'}`}>{row.theme_name || row.theme_id || '-'}</strong>
                  {matrix.horizons.map((horizon) => <React.Fragment key={horizon}>{horizonCell(horizon)}</React.Fragment>)}
                  <span title={row.combined_pattern.reason}>
                    <strong>{row.combined_pattern.label}</strong>
                    <small>{row.combined_pattern.quality_status === 'passed' ? '完整周期' : row.combined_pattern.quality_status === 'partial' ? '部分周期' : '数据不足'}</small>
                  </span>
                </button>
              );
            })}
            {!matrix.rows.length && <p className="muted">当前筛选条件下暂无多周期数据。</p>}
          </div>
          <small className="comparison-note">周期形态只用于研究排序与复盘解释，不代表交易建议；收益优先展示研究篮子，信号口径作为辅助对照。</small>
        </section>
      )}
      <ResearchDomainComparisonSection data={domainComparison} domains={domains} />
      <ResearchRecognitionComparisonSection data={recognitionComparison} />
      <ResearchEventComparisonSection data={eventComparison} selectedEventId={selectedEventId} onSelect={onSelect} />
      <small className="comparison-note">进行中和数据不足样本保留在分母与状态中，不进入平均收益、超额收益和胜率。</small>
    </div>
  );
}

function sampleReadinessStatusLabel(status?: string) {
  return ({ ready: '可以评估', partial: '部分积累', blocked: '尚无样本' } as Record<string, string>)[status ?? ''] ?? '待观察';
}

function sampleRuleStatusLabel(status?: string) {
  return ({ hit: '已满足', partial: '部分满足', blocked: '未满足' } as Record<string, string>)[status ?? ''] ?? '待检查';
}

const RESEARCH_SETTLEMENT_HORIZONS = [5, 10, 20] as const;

function researchConclusionReadinessLabel(status?: string) {
  return ({
    ready: '完整结论可用',
    partial: '部分可用',
    insufficient: '暂不可用',
  } as Record<string, string>)[status ?? ''] ?? '未生成';
}

function researchEvidenceCoverageLabel(readiness?: ResearchEventConclusionReadiness | null) {
  if (!readiness) return '未读取';
  return `${readiness.decision_evidence_available_count}/${readiness.decision_evidence_required_count} 项证据`;
}

function ResearchSampleLedger({ events, domains, onSelectEvent }: {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  onSelectEvent: (eventId: string) => void;
}) {
  const eligibleEvents = events
    .filter((event) => ['theme_push', 'historical_signal_confirmed'].includes(event.event_type))
    .slice()
    .sort((left, right) => right.event_time.localeCompare(left.event_time));
  const [expanded, setExpanded] = useState(false);
  if (!eligibleEvents.length) return null;

  return (
    <details className="research-sample-ledger" open={expanded} onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>
        <span>研究样本台账</span>
        <small>{eligibleEvents.length} 条已加载事件 · 证据、结算与结论状态</small>
      </summary>
      <div className="research-sample-ledger-note">
        只读展示当前已加载的研究事件；结论必须同时满足事件日决策证据和 T+5/T+10/T+20 可比结算，不会因部分完成而改变收益或评分。
      </div>
      <div className="research-sample-ledger-table" role="table" aria-label="研究样本台账">
        <div className="research-sample-ledger-row header" role="row">
          <span>事件</span>
          <span>事件日证据</span>
          <span>T+5</span>
          <span>T+10</span>
          <span>T+20</span>
          <span>结论</span>
          <span>查看</span>
        </div>
        {eligibleEvents.map((event) => {
          const summary = event.review_summary;
          const readiness = summary?.conclusion_readiness;
          const domainName = domains.find((domain) => domain.domain_id === event.domain_id)?.name || event.domain_id;
          const horizonCell = (horizonDays: number) => {
            const horizon = summary?.horizons?.find((item) => item.horizon_days === horizonDays);
            const status = horizon?.status || 'missing';
            const label = horizon?.label || ({ settled: '已结算', ongoing: '进行中', insufficient_data: '数据不足', missing: '未生成' } as Record<string, string>)[status] || '未记录';
            const settlementDate = horizon?.settlement_date ? ` · ${horizon.settlement_date}` : '';
            return <span className={`sample-ledger-horizon ${status}`} title={`${label}${settlementDate}`}>{label}{settlementDate}</span>;
          };
          return (
            <div className="research-sample-ledger-row" role="row" key={event.research_event_id}>
              <div className="sample-ledger-event">
                <strong>{textValue(event.metadata?.theme_name, event.theme_id)}</strong>
                <small>{domainName} · {event.event_time.slice(0, 10)}</small>
              </div>
              <span className={`sample-ledger-evidence ${readiness?.decision_evidence_ready ? 'ready' : 'partial'}`}>
                {researchEvidenceCoverageLabel(readiness)}
              </span>
              {horizonCell(5)}
              {horizonCell(10)}
              {horizonCell(20)}
              <span className={`sample-ledger-conclusion ${readiness?.status || 'missing'}`}>
                {researchConclusionReadinessLabel(readiness?.status)}
              </span>
              <button type="button" className="sample-settlement-link" onClick={() => onSelectEvent(event.research_event_id)}>
                查看事件 <ChevronRight size={14} />
              </button>
            </div>
          );
        })}
      </div>
      <small className="research-sample-ledger-footnote">已加载事件可能受列表上限影响；顶部领域汇总仍以服务端全量样本准入结果为准。</small>
    </details>
  );
}

export type ResearchSettlementBatchProgress = {
  total: number;
  completed: number;
  settled: number;
  stillIncomplete: number;
  failed: number;
  activeEventId: string | null;
  running: boolean;
};

function researchSettlementHorizonMeta(event: ResearchEventSummary, horizon: number) {
  const status = event.review_summary?.horizons?.find((item) => item.horizon_days === horizon)?.status;
  const labels: Record<string, string> = {
    settled: '已结算',
    insufficient_data: '数据不足',
    ongoing: '进行中',
    missing: '未生成',
  };
  const normalizedStatus = status && labels[status] ? status : 'missing';
  return { status: normalizedStatus, label: labels[normalizedStatus] };
}

function researchSettlementTodoMeta(event: ResearchEventSummary) {
  const horizons = RESEARCH_SETTLEMENT_HORIZONS.map((horizon) => researchSettlementHorizonMeta(event, horizon));
  const unresolved = horizons.filter((item) => item.status !== 'settled');
  if (!unresolved.length) {
    return {
      status: 'complete' as const,
      label: '已完成',
      detail: 'T+5、T+10、T+20 均已结算。',
      horizons,
    };
  }
  const recalculable = unresolved.filter((item) => item.status === 'missing' || item.status === 'insufficient_data');
  if (recalculable.length) {
    return {
      status: 'recalculate' as const,
      label: '可重新结算',
      detail: `${recalculable.length} 个周期可用当前已保存行情重新计算。`,
      horizons,
    };
  }
  return {
    status: 'waiting' as const,
    label: '等待行情成熟',
    detail: '已有前向行情记录，但仍有周期未完整到位。',
    horizons,
  };
}

export function ResearchSampleReadinessPanel({ readiness, domains, events, loading, error, onRefresh, onSelectEvent, onOpenDomain, onBatchSettle, batchSettlementProgress, settlementLoading }: {
  readiness: ResearchSampleReadiness | null;
  domains: DomainListItem[];
  events: ResearchEventSummary[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onSelectEvent: (eventId: string) => void;
  onOpenDomain: (domainId: string) => void;
  onBatchSettle: (eventIds: string[]) => void;
  batchSettlementProgress: ResearchSettlementBatchProgress | null;
  settlementLoading: boolean;
}) {
  const status = readiness?.status ?? 'blocked';
  const [showAllPendingEvents, setShowAllPendingEvents] = useState(false);
  const eligibleEvents = events.filter((event) => ['theme_push', 'historical_signal_confirmed'].includes(event.event_type));
  const settlementEvents = eligibleEvents.map((event) => ({ event, todo: researchSettlementTodoMeta(event) }));
  const completedEvents = settlementEvents.filter((item) => item.todo.status === 'complete');
  const recalculableEvents = settlementEvents.filter((item) => item.todo.status === 'recalculate');
  const waitingEvents = settlementEvents.filter((item) => item.todo.status === 'waiting');
  const pendingEvents = [...recalculableEvents, ...waitingEvents];
  const visiblePendingEvents = showAllPendingEvents ? pendingEvents : pendingEvents.slice(0, 6);
  return (
    <section className={`panel research-sample-readiness ${status}`}>
      <div className="research-sample-head">
        <div>
          <div className="panel-kicker">Phase D 前置观察</div>
          <h2>真实结算样本</h2>
          <p>只读取已保存的研究事件和收益记录，用于判断是否具备交易成本、成交约束等升级条件。</p>
        </div>
        <div className="action-row">
          <span className={`sample-readiness-status ${status}`}>{sampleReadinessStatusLabel(status)}</span>
          <button type="button" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} />
            {loading ? '读取中' : '刷新观察'}
          </button>
        </div>
      </div>
      {error && <p className="quality-error">{error}</p>}
      {loading && !readiness ? (
        <p className="muted">正在读取研究事件样本…</p>
      ) : readiness ? (
        <>
          <div className="research-sample-metrics">
            <Metric label="研究事件" value={String(readiness.event_count)} />
            <Metric label="题材数" value={String(readiness.theme_count)} />
            <Metric label="事件跨度" value={`${readiness.span_days} 天`} />
            <Metric label="事件日期" value={`${textValue(readiness.earliest_event_date)} → ${textValue(readiness.latest_event_date)}`} />
            <Metric label="最近结算" value={textValue(readiness.latest_settlement_date)} />
          </div>
          <div className="research-sample-horizons">
            {readiness.horizons.map((horizon) => (
              <div className="research-sample-horizon" key={horizon.horizon_days}>
                <strong>T+{horizon.horizon_days}</strong>
                <span>已记录 {horizon.recorded_event_count} 条</span>
                <span>已结算 {horizon.settled_event_count} 条</span>
                <span>基准覆盖 {percentValue(horizon.benchmark_coverage_pct, 1)}</span>
                <span>归因覆盖 {percentValue(horizon.attribution_coverage_pct, 1)}</span>
              </div>
            ))}
          </div>
          <div className="research-sample-todo-summary">
            <div className="research-sample-todo-intro">
              <strong>结算处理台</strong>
              <small>
                {readiness.event_count > events.length
                  ? `当前按已加载的最近 ${events.length} 条事件统计；总事件数 ${readiness.event_count}。`
                  : '只根据已保存的周期状态分流，不用今天的数据补造历史结果。'}
              </small>
            </div>
            <div className="research-sample-todo-stat recalculate">
              <span>可重新结算</span>
              <strong>{recalculableEvents.length}</strong>
            </div>
            <div className="research-sample-todo-stat waiting">
              <span>等待行情成熟</span>
              <strong>{waitingEvents.length}</strong>
            </div>
            <div className="research-sample-todo-stat complete">
              <span>已完成</span>
              <strong>{completedEvents.length}</strong>
            </div>
          </div>
          {recalculableEvents.length > 0 && (
            <div className="research-sample-batch-action">
              <div>
                <strong>批量处理可重算事件</strong>
                <small>按当前加载列表逐条调用已有结算接口，仍然不足的周期不会被补造。</small>
              </div>
              <button
                type="button"
                onClick={() => onBatchSettle(recalculableEvents.map((item) => item.event.research_event_id))}
                disabled={Boolean(batchSettlementProgress?.running) || settlementLoading}
              >
                <RefreshCw size={15} />
                {batchSettlementProgress?.running ? '批量结算中' : `批量重新结算 ${recalculableEvents.length} 条`}
              </button>
            </div>
          )}
          {batchSettlementProgress && (
            <div className={`research-sample-batch-progress ${batchSettlementProgress.running ? 'running' : 'finished'}`}>
              <div className="research-sample-batch-progress-head">
                <strong>{batchSettlementProgress.running ? '批量结算进行中' : '批量结算已结束'}</strong>
                <span>{batchSettlementProgress.completed}/{batchSettlementProgress.total}</span>
              </div>
              <div className="research-sample-progress-track" aria-label="批量结算进度">
                <span style={{ width: `${batchSettlementProgress.total ? (batchSettlementProgress.completed / batchSettlementProgress.total) * 100 : 0}%` }} />
              </div>
              <small>
                已完成 {batchSettlementProgress.settled} · 仍然不足 {batchSettlementProgress.stillIncomplete} · 失败 {batchSettlementProgress.failed}
                {batchSettlementProgress.activeEventId ? ` · 当前 ${batchSettlementProgress.activeEventId}` : ''}
              </small>
            </div>
          )}
          <div className={`research-sample-comparison-gate ${readiness.comparison_gate.status}`}>
            <div>
              <strong>{readiness.comparison_gate.label}</strong>
              <span>{readiness.comparison_gate.reason}</span>
            </div>
            <small>
              可观察领域 {readiness.comparison_gate.observed_domain_count} · 强比较领域 {readiness.comparison_gate.qualifying_domain_count}/{readiness.comparison_gate.minimum_domains}
            </small>
          </div>
          {readiness.domain_readiness.length > 0 && (
            <div className="research-sample-domains">
              {readiness.domain_readiness.map((domain) => (
                <article className={`research-sample-domain ${domain.status}`} key={domain.domain_id}>
                  <div className="research-sample-domain-head">
                    <div>
                      <strong>{domains.find((item) => item.domain_id === domain.domain_id)?.name || domain.domain_id}</strong>
                      <small>{domain.domain_id}</small>
                    </div>
                    <span>{domain.strong_comparison_ready ? '强比较可用' : domain.observation_ready ? '可观察样本' : '样本积累中'}</span>
                  </div>
                  <div className="research-sample-domain-meta">
                    <span>事件 {domain.event_count}/{readiness.comparison_gate.minimum_events_per_domain}</span>
                    <span>待办 {settlementEvents.filter((item) => item.event.domain_id === domain.domain_id && item.todo.status !== 'complete').length}</span>
                    {domain.horizons.map((horizon) => (
                      <span key={horizon.horizon_days}>T+{horizon.horizon_days} {horizon.settled_event_count}/{readiness.comparison_gate.minimum_settled_per_horizon}</span>
                    ))}
                  </div>
                  <div className="research-sample-domain-footer">
                    <p>{domain.next_action}</p>
                    <button type="button" className="sample-settlement-link" onClick={() => onOpenDomain(domain.domain_id)}>
                      进入领域简报 <ChevronRight size={14} />
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
          {pendingEvents.length > 0 && (
            <div className="research-sample-pending">
              <div className="research-sample-pending-head">
                <div>
                  <strong>结算待办</strong>
                  <small>“可重新结算”进入事件详情手动重算；“等待行情成熟”暂不下结论。</small>
                </div>
                <div className="research-sample-pending-head-actions">
                  <span>{pendingEvents.length} 条</span>
                  {pendingEvents.length > 6 && (
                    <button
                      type="button"
                      className="sample-settlement-link sample-expand-action"
                      onClick={() => setShowAllPendingEvents((previous) => !previous)}
                      aria-expanded={showAllPendingEvents}
                    >
                      {showAllPendingEvents ? '收起' : `展开全部 ${pendingEvents.length} 条`}
                      <ChevronRight size={14} className={showAllPendingEvents ? 'sample-expand-icon expanded' : 'sample-expand-icon'} />
                    </button>
                  )}
                </div>
              </div>
              <div className="research-sample-pending-list">
                {visiblePendingEvents.map((item) => (
                  <div className="research-sample-pending-row" key={item.event.research_event_id}>
                    <div className="research-sample-pending-title">
                      <strong>{textValue(item.event.metadata?.theme_name, item.event.theme_id)}</strong>
                      <small>{item.event.domain_id} · {item.event.event_time.slice(0, 10)} · {item.todo.detail}</small>
                    </div>
                    <span className={`settlement-todo-badge ${item.todo.status}`}>{item.todo.label}</span>
                    <div className="research-sample-pending-horizons">
                      {RESEARCH_SETTLEMENT_HORIZONS.map((horizon, index) => (
                        <span className={item.todo.horizons[index].status === 'settled' ? 'settlement-chip settled' : `settlement-chip ${item.todo.horizons[index].status}`} key={horizon}>
                          T+{horizon} {item.todo.horizons[index].label}
                        </span>
                      ))}
                    </div>
                    <button type="button" className="sample-settlement-link" onClick={() => onSelectEvent(item.event.research_event_id)}>
                      {item.todo.status === 'recalculate' ? '查看并重算' : '查看事件'} <ChevronRight size={14} />
                    </button>
                  </div>
                ))}
              </div>
              {pendingEvents.length > 6 && !showAllPendingEvents && <small className="research-sample-pending-more">默认仅展示前 6 条；批量按钮会处理全部当前加载的待办事件。</small>}
            </div>
          )}
          <ResearchSampleLedger events={events} domains={domains} onSelectEvent={onSelectEvent} />
          <details className="research-sample-rules" open={status !== 'ready'}>
            <summary>{readiness.phase_d_label}</summary>
            <div className="research-sample-rule-list">
              {readiness.rule_checks.map((rule) => (
                <div className={`research-sample-rule ${rule.status}`} key={rule.rule_id}>
                  <span>{sampleRuleStatusLabel(rule.status)}</span>
                  <strong>{rule.label}</strong>
                  <small>{rule.threshold}</small>
                  <em>{rule.observed}</em>
                  <p>{rule.rationale}</p>
                </div>
              ))}
            </div>
          </details>
          <p className="research-sample-note">范围：{readiness.sample_scope} · 写入：{readiness.writes_performed ? '是' : '否'} · 未来数据：{readiness.future_data_used ? '是' : '否'}</p>
        </>
      ) : (
        <p className="muted">暂无研究样本。</p>
      )}
    </section>
  );
}


export function ResearchPanel({ events, domains, comparison, domainComparison, recognitionComparison, matrix, eventComparison, stability, filters, chainNodes, onChangeFilters, selectedEventId, detail, explanation, reviewSummary, reviewSummaryLoading, reviewSummaryError, similarCases, similarCasesLoading, similarCasesError, observationPoints, observationPointsLoading, observationPointsError, explanationLoading, explanationError, aiReport, aiReportLoading, aiReportError, aiReportGenerating, onGenerateAiReport, aiReportFeedbackSaving, aiReportFeedbackError, onSubmitAiReportFeedback, signalCohorts, projectChain, projectChainLoading, projectChainError, loading, error, onSelect, onRefresh, onPickStock, onSettle, settlementLoading, settlementError, showComparison }: {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  filters: ResearchFilterState;
  chainNodes: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  selectedEventId: string;
  detail: ResearchEventDetail | null;
  explanation: ResearchEventExplanation | null;
  reviewSummary: ResearchReviewSummary | null;
  reviewSummaryLoading: boolean;
  reviewSummaryError: string | null;
  similarCases: ResearchSimilarCasesData | null;
  similarCasesLoading: boolean;
  similarCasesError: string | null;
  observationPoints: ResearchObservationPointsData | null;
  observationPointsLoading: boolean;
  observationPointsError: string | null;
  projectChain: ResearchProjectChain | null;
  projectChainLoading: boolean;
  projectChainError: string | null;
  explanationLoading: boolean;
  explanationError: string | null;
  aiReport: ResearchEventAiReport | null;
  aiReportLoading: boolean;
  aiReportError: string | null;
  aiReportGenerating: boolean;
  onGenerateAiReport: () => void;
  aiReportFeedbackSaving: boolean;
  aiReportFeedbackError: string | null;
  onSubmitAiReportFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
  signalCohorts: TradeSignalReviewCohort[];
  loading: boolean;
  error: string | null;
  onSelect: (eventId: string) => void;
  onRefresh: () => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onSettle: (eventId: string) => void;
  settlementLoading: boolean;
  settlementError: string | null;
  showComparison: boolean;
}) {
  const event = detail?.event;
  const basket = detail?.basket ?? [];
  const returns = detail?.returns ?? [];
  const sourceContext = recordValue(event?.metadata?.source_context);
  const sourceType = textValue(sourceContext?.source_type || event?.event_type, '未记录');
  const sourceLabel = sourceType === 'daily_brief'
    ? '每日投研决策简报'
    : event?.event_type === 'historical_signal_confirmed'
      ? '历史信号回放确认'
      : event?.event_type === 'theme_push'
        ? '题材详情推送'
        : sourceType;
  const actionContext = reviewSummary?.action_context;
  const eventDate = actionContext?.event_date ?? event?.event_time.slice(0, 10) ?? '';
  const signalFilter = actionContext?.signal_filter;
  const settledHorizons = returns
    .filter((row) => row.status === 'settled')
    .map((row) => `T+${row.horizon_days}`)
    .join('、');
  const linkedSignalCohorts = useMemo(() => {
    if (!event) return [];
    const snapshotDate = eventDate;
    return signalCohorts
      .filter((cohort) => cohort.domain_id === event.domain_id && cohort.theme_id === event.theme_id && cohort.snapshot_date === snapshotDate)
      .sort((a, b) => a.horizon_days - b.horizon_days);
  }, [event, eventDate, signalCohorts]);
  const historicalSignalPreview = useMemo(() => {
    if (!event || event.event_type !== 'historical_signal_confirmed') return null;
    const metadata = event.metadata ?? {};
    const timeline = Array.isArray(metadata.timeline) ? metadata.timeline : [];
    const snapshotDate = eventDate;
    const point = timeline
      .map((item) => recordValue(item))
      .find((item) => item?.trade_date === snapshotDate);
    if (!point) return null;
    const stock = basket[0];
    const stockCode = textValue(metadata.stock_code, stock?.stock_code || '');
    if (!stockCode) return null;
    return {
      stockCode,
      stockName: textValue(metadata.stock_name, stock?.stock_name || stockCode),
      actionLabel: textValue(point.action_label, '-'),
      actionScore: point.action_score,
      qualityStatus: textValue(point.quality_status, textValue(point.status, 'unknown')),
      missingComponents: Array.isArray(point.missing_components) ? point.missing_components : [],
      proxyFactorIds: Array.isArray(point.proxy_factor_ids) ? point.proxy_factor_ids : [],
      snapshotDate,
    };
  }, [event, eventDate, basket]);
  const hasLinkedSignalEvidence = linkedSignalCohorts.length > 0 || Boolean(historicalSignalPreview);
  const relatedSignalDates = useMemo(() => {
    if (!event) return [];
    return Array.from(new Set(
      signalCohorts
        .filter((cohort) => cohort.domain_id === event.domain_id && cohort.theme_id === event.theme_id)
        .map((cohort) => cohort.snapshot_date)
        .filter((date): date is string => Boolean(date)),
    )).sort((a, b) => b.localeCompare(a)).slice(0, 5);
  }, [event, signalCohorts]);
  const curveReturn = useMemo(() => {
    const withCurves = [...returns].filter((row) => (row.detail?.curve ?? []).length > 1);
    return withCurves.filter((row) => row.status === 'settled').sort((a, b) => b.horizon_days - a.horizon_days)[0]
      ?? withCurves.sort((a, b) => b.horizon_days - a.horizon_days)[0]
      ?? null;
  }, [returns]);
  const jumpToResearchSection = (targetId: string) => {
    window.requestAnimationFrame(() => {
      const target = document.getElementById(targetId);
      const fold = target?.closest('details');
      if (fold instanceof HTMLDetailsElement) fold.open = true;
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  };
  return (
    <section className="research-layout">
      <article className="panel research-list-panel">
        <div className="panel-title split">
          <span>
            <CalendarClock size={18} />
            <h2>研究事件</h2>
          </span>
          <div className="action-row">
            <button type="button" onClick={onRefresh}>
              <RefreshCw size={15} />
              刷新
            </button>
          </div>
        </div>
        {showComparison && <ResearchComparisonPanel events={events} domains={domains} comparison={comparison} domainComparison={domainComparison} recognitionComparison={recognitionComparison} matrix={matrix} eventComparison={eventComparison} stability={stability} filters={filters} chainNodes={chainNodes} onChangeFilters={onChangeFilters} selectedEventId={selectedEventId} onSelect={onSelect} />}
        <div className="research-event-list">
          {events.map((item) => (
            <button
              className={selectedEventId === item.research_event_id ? 'research-event-row active' : 'research-event-row'}
              key={item.research_event_id}
              type="button"
              onClick={() => onSelect(item.research_event_id)}
            >
              <strong>{textValue(item.metadata?.theme_name, item.theme_id)}</strong>
              <span>{item.domain_id} / {item.theme_id}</span>
              <small>{item.event_time} · {item.basket_size} 只股票</small>
            </button>
          ))}
          {!events.length && <p className="muted">暂无研究事件。可在题材详情中点击“推送研究”创建。</p>}
        </div>
      </article>

      <DataState loading={loading} error={error}>
        <article className="panel research-detail-panel" id="research-detail-panel">
          <div className="panel-title split">
            <span>
              <BarChart3 size={18} />
              <h2>收益复盘</h2>
            </span>
            {event && ['theme_push', 'historical_signal_confirmed'].includes(event.event_type) && (
              <div className="action-row">
                <button
                  type="button"
                  onClick={() => onSettle(event.research_event_id)}
                  disabled={settlementLoading}
                  title="只使用当前已保存行情重新计算；后续交易日不足时仍显示数据不足"
                >
                  <RefreshCw size={15} />
                  {settlementLoading ? '结算中' : returns.some((row) => [5, 10, 20].includes(row.horizon_days)) ? '重新结算 T+5/T+10/T+20' : '结算 T+5/T+10/T+20'}
                </button>
              </div>
            )}
          </div>
          {!event ? (
            <p className="muted">请选择一条研究事件</p>
          ) : (
            <>
              <section className="research-origin-card" aria-label="研究事件来源">
                <div>
                  <span>事件来源</span>
                  <strong>{sourceLabel}</strong>
                  <small>{event.research_event_id}</small>
                </div>
                <div>
                  <span>决策日期</span>
                  <strong>{textValue(sourceContext?.brief_date, event.event_time.slice(0, 10))}</strong>
                  <small>{textValue(sourceContext?.entry_point, event.event_type)}</small>
                </div>
                <div>
                  <span>题材线索</span>
                  <strong>{textValue(event.metadata?.theme_name, event.theme_id)}</strong>
                  <small>评分 {numberValue(sourceContext?.theme_score, 1)} · 阶段 {textValue(sourceContext?.theme_stage, '-')}</small>
                </div>
                <div>
                  <span>篮子与结算</span>
                  <strong>{basket.length} 只股票</strong>
                  <small>{settledHorizons || '暂无已结算周期'}</small>
                </div>
              </section>
              <ResearchTrackingPanel tracking={reviewSummary?.tracking} />
              <ResearchEventConclusionReadinessPanel readiness={reviewSummary?.conclusion_readiness} />
              <ResearchProjectChainPanel
                event={event}
                data={projectChain}
                loading={projectChainLoading}
                error={projectChainError}
              />
              <div className="research-header-grid">
                <Metric label="题材" value={textValue(event.metadata?.theme_name, event.theme_id)} />
                <Metric label="领域" value={event.domain_id} />
                <Metric label="事件时间" value={event.event_time.slice(0, 10)} />
                <Metric label={'\u5b87\u5b99\u4f5c\u7528\u57df'} value={event.universe_snapshot_id ?? 'scope_missing'} />
                <Metric label="状态" value={researchStatusLabel(event.status)} />
              </div>
              {settlementError && <p className="quality-error">{settlementError}</p>}
              {event.event_type === 'historical_signal_confirmed' && !returns.length && (
                <p className="panel-copy">这是历史信号确认事件，收益不会在打开详情时自动请求；点击上方按钮后才会按交易日计算 T+5、T+10、T+20。</p>
              )}
              {event.user_note && <p className="panel-copy">备注：{event.user_note}</p>}
              <ResearchDecisionSummaryPanel
                event={event}
                basket={basket}
                returns={returns}
                explanation={explanation}
                reviewSummary={reviewSummary}
                linkedSignalCount={hasLinkedSignalEvidence ? 1 : 0}
                onPickStock={onPickStock}
                onJumpTo={jumpToResearchSection}
              />
              <details className="research-secondary-fold">
                <summary>
                  <span>深入复盘证据</span>
                  <small>相似案例 · 观察点 · 评分解释 · AI 报告 · 对应信号日组合</small>
                </summary>
                <div className="research-secondary-fold-body">
                  <ResearchSimilarCasesPanel
                    data={similarCases}
                    loading={similarCasesLoading}
                    error={similarCasesError}
                    onSelect={onSelect}
                  />
                  <ResearchObservationPointsPanel
                    data={observationPoints}
                    loading={observationPointsLoading}
                    error={observationPointsError}
                  />
                  <ResearchEventExplanationPanel
                    explanation={explanation}
                    reviewSummary={reviewSummary}
                    observationPoints={observationPoints}
                    onSelectRelatedEvent={onSelect}
                    loading={explanationLoading}
                    error={explanationError}
                  />
                  {reviewSummaryLoading && <p className="panel-copy">正在读取统一复盘结论…</p>}
                  {reviewSummaryError && <p className="quality-error">统一复盘结论读取失败：{reviewSummaryError}</p>}
                  <ResearchEventAiReportPanel
                    report={aiReport}
                    loading={aiReportLoading}
                    error={aiReportError}
                    generating={aiReportGenerating}
                    onGenerate={onGenerateAiReport}
                    feedbackSaving={aiReportFeedbackSaving}
                    feedbackError={aiReportFeedbackError}
                    onFeedback={onSubmitAiReportFeedback}
                  />
                  <section id="research-linked-signal" className="research-linked-signal">
                    <div className="research-linked-signal-head">
                      <strong>对应信号日组合</strong>
                      <small>
                        按领域、题材和事件日期精确匹配：{signalFilter?.domain_id || event.domain_id} · {signalFilter?.theme_id || event.theme_id} · {signalFilter?.snapshot_date || eventDate}
                        {signalFilter?.action_label ? ` · 动作 ${signalFilter.action_label}` : ''}
                      </small>
                    </div>
                    {linkedSignalCohorts.length ? (
                      <div className="research-linked-signal-list">
                        {linkedSignalCohorts.map((cohort) => {
                          const top = cohort.top_contributors[0];
                          return (
                            <div className="research-linked-signal-row" key={cohort.cohort_key}>
                              <span>T+{cohort.horizon_days} · {textValue(cohort.action_label)} · {cohort.settled_count}/{cohort.member_count} 已结算</span>
                              <span className={signedClass(cohort.portfolio_return_pct)}>组合 {percentValue(cohort.portfolio_return_pct)}</span>
                              {top ? (
                                <button
                                  type="button"
                                  className="text-action"
                                  onClick={() => onPickStock(top.stock_code, {
                                    domainId: cohort.domain_id ?? event.domain_id,
                                    themeId: cohort.theme_id ?? event.theme_id,
                                    snapshotDate: cohort.snapshot_date ?? eventDate,
                                    actionLabel: cohort.action_label ?? undefined,
                                    cohortKey: cohort.cohort_key,
                                    contributionPctPoints: top.contribution_pct_points,
                                    forwardReturnPct: top.forward_return_pct,
                                  })}
                                >
                                  主要贡献 {top.stock_code} {textValue(top.stock_name, '')}
                                </button>
                              ) : <small className="muted">暂无贡献个股</small>}
                            </div>
                          );
                        })}
                      </div>
                    ) : historicalSignalPreview ? (
                      <div className="research-linked-signal-list">
                        <div className="research-linked-signal-row historical-signal-preview-row">
                          <span>
                            历史联动信号 · {historicalSignalPreview.snapshotDate} · {historicalSignalPreview.actionLabel} · {numberValue(historicalSignalPreview.actionScore, 2)}
                          </span>
                          <span>质量 {historicalSignalPreview.qualityStatus}</span>
                          <button
                            type="button"
                            className="text-action"
                            onClick={() => onPickStock(historicalSignalPreview.stockCode, {
                              domainId: event.domain_id,
                              themeId: event.theme_id,
                              snapshotDate: historicalSignalPreview.snapshotDate,
                              actionLabel: historicalSignalPreview.actionLabel,
                            })}
                          >
                            查看 {historicalSignalPreview.stockCode} {historicalSignalPreview.stockName}
                          </button>
                        </div>
                        <small className="research-linked-signal-preview-note">
                          来源为历史评分联动预览随事件保存的证据；它尚未进入正式动作信号复盘队列，不参与信号复盘统计。
                          {historicalSignalPreview.missingComponents.length ? ` 缺失：${historicalSignalPreview.missingComponents.join('、')}。` : ''}
                          {historicalSignalPreview.proxyFactorIds.length ? ` 代理因子：${historicalSignalPreview.proxyFactorIds.join('、')}。` : ''}
                        </small>
                      </div>
                    ) : (
                      <div className="research-linked-signal-empty">
                        <strong>未找到同领域、同题材、同信号日的动作组合</strong>
                        <span>研究事件日期为 {eventDate}，当前没有该日期的动作信号记录；这不代表研究事件本身失败。</span>
                        {relatedSignalDates.length ? (
                          <span>该题材已有其他信号日：{relatedSignalDates.join('、')}。这些日期不会自动替代事件日组合。</span>
                        ) : (
                          <span>当前还没有可用的同领域、同题材动作信号记录。</span>
                        )}
                      </div>
                    )}
                  </section>
                </div>
              </details>
              <div className="return-grid">
                {returns.map((row) => (
                  <div className="return-card" key={row.horizon_days}>
                    <span>T+{row.horizon_days}</span>
                    <strong>{percentValue(row.excess_return_pct)}</strong>
                    <div className="return-metrics">
                      <small>篮子 {percentValue(row.basket_return_pct)}</small>
                      <small>基准 {percentValue(row.benchmark_return_pct)}</small>
                      <small>超额 {percentValue(row.excess_return_pct)}</small>
                    </div>
                    <ReturnStatusChip row={row} />
                    <small>{textValue(row.detail?.settled_count, '0')} / {textValue(row.detail?.stock_count, String(basket.length))} 已结算</small>
                  </div>
                ))}
                {!returns.length && <p className="muted">暂无收益复盘数据</p>}
              </div>
              <ResearchExplanationPanel row={curveReturn} />
              <ResearchCurvePanel rows={returns} />
              <ResearchAttributionPanel
                row={curveReturn}
                context={{ domainId: event.domain_id, themeId: event.theme_id, snapshotDate: eventDate }}
                onPickStock={onPickStock}
              />
              <div className="research-table">
                <div className="research-table-head">
                  <span>股票</span>
                  <span>权重</span>
                  <span>入场日</span>
                  <span>入场价</span>
                  <span>入选原因</span>
                  <span>操作</span>
                </div>
                {basket.map((stock) => (
                  <div className="research-table-row" key={`${event.research_event_id}-${stock.stock_code}`}>
                    <strong>{stock.stock_code} {stock.stock_name ?? ''}</strong>
                    <span>{percentValue(Number(stock.weight) * 100, 2)}</span>
                    <span>{stock.entry_trade_date}</span>
                    <span>{numberValue(stock.entry_price, 2)}</span>
                    <small className="basket-reason" title={basketReasonText(stock.selection_reason)}>{basketReasonText(stock.selection_reason)}</small>
                    <button type="button" onClick={() => onPickStock(stock.stock_code, { domainId: event.domain_id, themeId: event.theme_id, snapshotDate: eventDate })}>查看个股</button>
                  </div>
                ))}
              </div>
            </>
          )}
        </article>
      </DataState>
    </section>
  );
}
