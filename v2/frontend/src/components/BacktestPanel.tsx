import { lazy, Suspense, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Cpu, Filter, LineChart, Play, RefreshCw } from 'lucide-react';
import {
  createQuantUniverse,
  resolveBacktestBasket,
  type BacktestAnalytics,
  type BacktestBenchmarkCoverage,
  type BacktestBulkDailyBackfillJob,
  type BacktestIndustryAttribution,
  type BacktestIndustryCurve,
  type BacktestLimitFactCoverage,
  type BacktestOrderFactCollection,
  type BacktestOrderSourceProbe,
  type BacktestReadiness,
  type BacktestRebalanceFrequency,
  type BacktestRun,
  type BacktestRunSummary,
  type HistoricalResearchEventLinkage,
  type HistoricalScoringLinkageReplay,
  type PipelineRun,
  type ResolveBasketResult,
  type UniverseCoverage,
  type UniverseScope,
} from '../api/client';
import { MagicCard, NumberTicker, ShimmerButton, toast } from './ui';
import { ReturnsCalendar } from './backtest/ReturnsCalendar';

const BacktestEquityChart = lazy(() => import('./backtest/BacktestEquityChart'));
const BacktestAnalyticsPanel = lazy(() => import('./BacktestAnalyticsPanel').then((module) => ({ default: module.BacktestAnalyticsPanel })));
const BacktestIndustryAttributionPanel = lazy(() => import('./BacktestIndustryAttributionPanel').then((module) => ({ default: module.BacktestIndustryAttributionPanel })));
const BacktestIndustryCurvePanel = lazy(() => import('./BacktestIndustryCurvePanel').then((module) => ({ default: module.BacktestIndustryCurvePanel })));
const HistoricalLinkageReplayChart = lazy(() => import('./HistoricalLinkageReplayChart').then((module) => ({ default: module.HistoricalLinkageReplayChart })));

function numberValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

function summaryNumber(summary: Record<string, unknown> | undefined, key: string, digits = 2) {
  return numberValue(summary?.[key], digits);
}

function policyLabel(value: unknown, fallback = '-') {
  return typeof value === 'string' && value ? value : fallback;
}

function dateLabel(value: string | null | undefined) {
  return value || '-';
}

export function BacktestPanel({
  coverage,
  scope,
  readiness,
  benchmarkCoverage,
  benchmarkCoverageLoading,
  benchmarkCoverageError,
  limitFactCoverage,
  limitFactLoading,
  limitFactError,
  orderFacts,
  orderFactLoading,
  orderFactError,
  orderSourceProbe,
  orderSourceProbeLoading,
  orderSourceProbeError,
  run,
  historicalSignalReplayRun,
  historicalScoringLinkageReplay,
  historicalResearchEventLinkage,
  analytics,
  analyticsLoading,
  analyticsError,
  industryAttribution,
  industryAttributionLoading,
  industryAttributionError,
  industryCurve,
  industryCurveLoading,
  industryCurveError,
  historicalRuns,
  selectedRunId,
  historicalRunsLoading,
  historicalRunsError,
  onRefreshHistoricalRuns,
  bulkBackfillJob,
  bulkBackfillLoading,
  bulkBackfillError,
  onStartBulkBackfill,
  onCostModelChange,
  onBuyCostBpsChange,
  onSellCostBpsChange,
  onSlippageBpsChange,
  onExecutionConstraintModelChange,
  entryDate,
  onEntryDateChange,
  pricingMode = 'hfq',
  onPricingModeChange,
  onQuickSwitchPricingMode,
  benchmarkCode = '000300.XSHG',
  onBenchmarkCodeChange,
  symbolsText = '',
  onSymbolsTextChange,
  rebalanceFrequency = 'buy_and_hold',
  onRebalanceFrequencyChange,
  endDate,
  costModel,
  buyCostBps,
  sellCostBps,
  slippageBps,
  executionConstraintModel,
  loading,
  readinessLoading,
  error,
  onEndDateChange,
  onSelectSnapshot,
  onRefreshReadiness,
  onRefreshBenchmarkCoverage,
  onRefreshLimitFacts,
  onRefreshOrderFacts,
  onEvaluateOrderFacts,
  onRefreshOrderSourceProbe,
  onRefreshIndustryAttribution,
  onRefreshIndustryCurve,
  onSelectHistoricalRun,
  onRun,
  section,
}: {
  coverage: UniverseCoverage | null;
  scope: UniverseScope | null;
  readiness: BacktestReadiness | null;
  benchmarkCoverage: BacktestBenchmarkCoverage | null;
  benchmarkCoverageLoading: boolean;
  benchmarkCoverageError: string | null;
  limitFactCoverage: BacktestLimitFactCoverage | null;
  limitFactLoading: boolean;
  limitFactError: string | null;
  orderFacts: BacktestOrderFactCollection | null;
  orderFactLoading: boolean;
  orderFactError: string | null;
  orderSourceProbe: BacktestOrderSourceProbe | null;
  orderSourceProbeLoading: boolean;
  orderSourceProbeError: string | null;
  run: BacktestRun | null;
  historicalSignalReplayRun: PipelineRun | null;
  historicalScoringLinkageReplay: HistoricalScoringLinkageReplay | null;
  historicalResearchEventLinkage: HistoricalResearchEventLinkage | null;
  analytics: BacktestAnalytics | null;
  analyticsLoading: boolean;
  analyticsError: string | null;
  industryAttribution: BacktestIndustryAttribution | null;
  industryAttributionLoading: boolean;
  industryAttributionError: string | null;
  industryCurve: BacktestIndustryCurve | null;
  industryCurveLoading: boolean;
  industryCurveError: string | null;
  historicalRuns: BacktestRunSummary[];
  selectedRunId: string;
  historicalRunsLoading: boolean;
  historicalRunsError: string | null;
  onRefreshHistoricalRuns: () => void;
  bulkBackfillJob: BacktestBulkDailyBackfillJob | null;
  bulkBackfillLoading: boolean;
  bulkBackfillError: string | null;
  onStartBulkBackfill: () => void;
  entryDate?: string;
  onEntryDateChange?: (value: string) => void;
  pricingMode?: 'hfq' | 'raw';
  onPricingModeChange?: (value: 'hfq' | 'raw') => void;
  onQuickSwitchPricingMode?: (value: 'hfq' | 'raw') => void;
  benchmarkCode?: string;
  onBenchmarkCodeChange?: (value: string) => void;
  symbolsText?: string;
  onSymbolsTextChange?: (value: string) => void;
  rebalanceFrequency?: BacktestRebalanceFrequency;
  onRebalanceFrequencyChange?: (value: BacktestRebalanceFrequency) => void;
  endDate: string;
  costModel: 'zero' | 'simple_bps_v1';
  buyCostBps: number;
  sellCostBps: number;
  slippageBps: number;
  executionConstraintModel: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2';
  loading: boolean;
  readinessLoading: boolean;
  error: string | null;
  onEndDateChange: (value: string) => void;
  onSelectSnapshot: (snapshotId: string) => void;
  onRefreshReadiness: () => void;
  onRefreshBenchmarkCoverage: () => void;
  onRefreshLimitFacts: () => void;
  onRefreshOrderFacts: () => void;
  onEvaluateOrderFacts: () => void;
  onRefreshOrderSourceProbe: () => void;
  onRefreshIndustryAttribution: (level: string) => void;
  onRefreshIndustryCurve: (level: string, mode: string) => void;
  onSelectHistoricalRun: (runId: string) => void;
  onCostModelChange: (value: 'zero' | 'simple_bps_v1') => void;
  onBuyCostBpsChange: (value: number) => void;
  onSellCostBpsChange: (value: number) => void;
  onSlippageBpsChange: (value: number) => void;
  onExecutionConstraintModelChange: (value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2') => void;
  onRun: () => void;
  section: 'run' | 'result' | 'attribution';
}) {
  const [basketSourceType, setBasketSourceType] = useState<'eastmoney_board' | 'domain_theme'>('eastmoney_board');
  const [basketBoardCode, setBasketBoardCode] = useState(() => {
    if (typeof window === 'undefined') return 'BK0145.DC';
    return new URLSearchParams(window.location.search).get('board_code')?.trim() || 'BK0145.DC';
  });
  const [basketDomainId, setBasketDomainId] = useState('ai_server');
  const [basketExcludeSt, setBasketExcludeSt] = useState(true);
  const [basketPeMax, setBasketPeMax] = useState('');
  const [basketRoeMin, setBasketRoeMin] = useState('');
  const [basketMaxSymbols, setBasketMaxSymbols] = useState(15);
  const [basketResolving, setBasketResolving] = useState(false);
  const [basketResult, setBasketResult] = useState<ResolveBasketResult | null>(null);
  const [basketError, setBasketError] = useState<string | null>(null);

  async function handleResolveBasket() {
    setBasketResolving(true);
    setBasketError(null);
    try {
      const resp = await resolveBacktestBasket({
        source_type: basketSourceType,
        entry_date: entryDate || undefined,
        board_code: basketSourceType === 'eastmoney_board' ? basketBoardCode.trim() : undefined,
        domain_id: basketSourceType === 'domain_theme' ? basketDomainId.trim() : undefined,
        exclude_st: basketExcludeSt,
        pe_ttm_max: basketPeMax.trim() ? Number(basketPeMax) : undefined,
        roe_min: basketRoeMin.trim() ? Number(basketRoeMin) : undefined,
        max_symbols: basketMaxSymbols,
      });
      if (!resp.ok || !resp.data) {
        throw new Error(resp.error || '篮子解析失败');
      }
      setBasketResult(resp.data);
      if (resp.data.symbols.length && onSymbolsTextChange) {
        onSymbolsTextChange(resp.data.symbols.join(','));
        toast.success(`已从 QDC 导入 ${resp.data.symbols.length} 只标的至回测篮子`);
      } else {
        toast.info('当前筛选条件下未命中标的，请适当放宽条件');
      }
    } catch (err) {
      setBasketError(err instanceof Error ? err.message : String(err));
    } finally {
      setBasketResolving(false);
    }
  }

  const snapshotId = scope?.universe_snapshot_id || (entryDate ? `qdc_universe:${entryDate}` : '');
  const snapshotDate = String(scope?.snapshot?.as_of_date ?? entryDate ?? '');
  const snapshotOptions = [...(coverage?.backtest_snapshots ?? coverage?.snapshots ?? [])]
    .filter((snapshot) => snapshot.rule_id === 'BACKTEST_A')
    .sort((left, right) => {
      const leftStrict = left.quality_status === 'verified' && left.state_quality_status === 'verified' ? 1 : 0;
      const rightStrict = right.quality_status === 'verified' && right.state_quality_status === 'verified' ? 1 : 0;
      return rightStrict - leftStrict || String(right.as_of_date ?? '').localeCompare(String(left.as_of_date ?? ''));
    });
  const ready = readiness?.strict_ready === true;
  const summary = run?.summary;
  const blocked = readiness && !ready;
  // A persisted run remains viewable even if a later snapshot/readiness refresh
  // clears the selector value. Execution readiness must not relabel that result.
  const viewingHistoricalRun = Boolean(run && !loading && !ready);
  const readinessTitle = ready
    ? '新回测准入通过，可以执行'
    : viewingHistoricalRun
      ? '历史结果可查看；新回测暂不可执行'
      : '准入未通过，暂不执行';
  const readinessDetail = ready
    ? '使用显式快照和停牌估值规则。'
    : viewingHistoricalRun
      ? `${readiness?.blocking_reasons.join(' / ') || '当前数据覆盖不足'}。这不影响已保存结果和行业曲线分析。`
      : (readiness?.blocking_reasons.join(' / ') || '请展开数据源页面查看具体原因。');
  const visibleHistoricalRuns = useMemo(() => historicalRuns, [historicalRuns]);
  const costSummary = (summary?.cost_summary ?? {}) as Record<string, unknown>;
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
  const grossReturn = summary?.gross_return_pct;
  const netReturn = summary?.net_return_pct ?? grossReturn;
  const historicalSignalReplaySummary = historicalSignalReplayRun?.config?.profile === 'historical_replay'
    && historicalSignalReplayRun.summary?.historical_signal_replay
    && typeof historicalSignalReplayRun.summary.historical_signal_replay === 'object'
    ? historicalSignalReplayRun.summary.historical_signal_replay as Record<string, unknown>
    : null;
  const historicalSignalReplayRows = Array.isArray(historicalSignalReplaySummary?.results)
    ? historicalSignalReplaySummary.results.filter((row): row is Record<string, unknown> => Boolean(row && typeof row === 'object'))
    : [];
  const historicalSignalReplayStatus = historicalSignalReplayRun?.status ?? 'unknown';
  const historicalSignalReplayStatusClass = historicalSignalReplayStatus === 'succeeded'
    ? 'passed'
    : ['queued', 'running'].includes(historicalSignalReplayStatus)
      ? 'pending'
      : historicalSignalReplayStatus === 'partial'
        ? 'partial'
        : 'blocked';
  const historicalSignalReplayStatusLabel = historicalSignalReplayStatus === 'succeeded'
    ? '完成'
    : ['queued', 'running'].includes(historicalSignalReplayStatus)
      ? '进行中'
      : historicalSignalReplayStatus === 'partial'
        ? '部分完成'
        : '阻断';

  return (
    <section className="panel backtest-panel" data-section={section}>
      <div className="panel-title split">
        <span>
          <LineChart size={18} />
          <h2>回测复盘</h2>
        </span>
        <span className={'coverage-status coverage-status-' + (run ? (run.equity_curve.some((point) => point.quality_status === 'partial') ? 'warning' : 'passed') : 'pending_calendar')}>
          {run ? (run.equity_curve.some((point) => point.quality_status === 'partial') ? '估值部分缺口' : '结果可用') : '等待执行'}
        </span>
      </div>

      <div className="backtest-scope-strip">
        <label className="backtest-snapshot-selector">
          <strong>回测快照</strong>
          <select value={snapshotId || ''} onChange={(event) => onSelectSnapshot(event.target.value)}>
            <option value="">请选择 BACKTEST_A 快照</option>
            {snapshotOptions.map((snapshot) => {
              const strict = snapshot.quality_status === 'verified' && snapshot.state_quality_status === 'verified';
              return (
                <option key={String(snapshot.snapshot_id)} value={String(snapshot.snapshot_id)}>
                  {String(snapshot.as_of_date ?? '-')} · {strict ? '可回测' : '未通过严格校验'} · {String(snapshot.snapshot_id)}
                </option>
              );
            })}
          </select>
        </label>
        <div className="backtest-history-selector">
          <label className="backtest-snapshot-selector">
            <strong>历史回测结果（{visibleHistoricalRuns.length}）</strong>
            <select
              value={selectedRunId}
              onChange={(event) => onSelectHistoricalRun(event.target.value)}
              disabled={historicalRunsLoading}
            >
              <option value="">{historicalRunsLoading ? '正在读取历史回测…' : '请选择已保存的回测'}</option>
              {visibleHistoricalRuns.map((historyRun) => {
                const grossReturn = Number(historyRun.summary?.gross_return_pct);
                const returnLabel = Number.isFinite(grossReturn) ? ` · ${grossReturn.toFixed(2)}%` : '';
                return (
                  <option key={historyRun.run_id} value={historyRun.run_id}>
                    {historyRun.entry_date} → {historyRun.exit_date} · {historyRun.position_count.toLocaleString()} 只{returnLabel} · {historyRun.run_id}
                  </option>
                );
              })}
            </select>
          </label>
          <button
            type="button"
            className="quiet-button backtest-history-refresh"
            aria-label="刷新历史回测列表"
            title="刷新历史回测列表"
            onClick={onRefreshHistoricalRuns}
            disabled={historicalRunsLoading}
          >
            <RefreshCw size={14} />
          </button>
        </div>
        <span><strong>宇宙快照</strong> {snapshotId || '未选择'}</span>
        <span><strong>入口日</strong> {dateLabel(snapshotDate)}</span>
        <span><strong>估值口径</strong> carry_forward_last_close</span>
      </div>
      {historicalRunsError && <p className="quality-coverage-note"><AlertTriangle size={14} />历史回测列表读取失败：{historicalRunsError}</p>}

      {section === 'result' && <section className="historical-linkage-replay" aria-label="历史评分联动回放结果">
        <div className="historical-decision-recompute-head">
          <div>
            <strong>历史评分联动回放结果</strong>
            <small>用户侧只读查看。回放执行、严格输入检查和正式物化仍由系统管理负责。</small>
          </div>
          {historicalScoringLinkageReplay && <span className={`coverage-status coverage-status-${historicalScoringLinkageReplay.status === 'succeeded' ? 'passed' : historicalScoringLinkageReplay.status === 'partial' ? 'partial' : 'blocked'}`}>
            {historicalScoringLinkageReplay.status === 'succeeded' ? '完成' : historicalScoringLinkageReplay.status === 'partial' ? '部分完成' : '阻断'}
          </span>}
        </div>
        {!historicalScoringLinkageReplay && <p className="muted">暂无已生成的历史评分联动回放结果。请先在系统管理完成一次回放。</p>}
        {historicalScoringLinkageReplay && <>
          <div className="historical-replay-summary-grid">
            <span>区间 <strong>{historicalScoringLinkageReplay.start_date} → {historicalScoringLinkageReplay.end_date}</strong></span>
            <span>领域 <strong>{historicalScoringLinkageReplay.domain_id}</strong></span>
            <span>宇宙快照 <strong>{historicalScoringLinkageReplay.universe_snapshot_id}</strong></span>
            <span>严格可用 <strong>{historicalScoringLinkageReplay.strict_ready_date_count} / {historicalScoringLinkageReplay.expected_date_count}</strong></span>
            <span>题材 <strong>{historicalScoringLinkageReplay.theme_count}</strong></span>
            <span>动作信号 <strong>{historicalScoringLinkageReplay.signal_count}</strong></span>
          </div>
          <div className={`historical-linkage-acceptance ${historicalScoringLinkageReplay.acceptance.can_materialize_formal ? 'is-ready' : 'is-blocked'}`}>
            <strong>{historicalScoringLinkageReplay.acceptance.can_materialize_formal ? '回放验收通过' : '回放验收未通过'}</strong>
            <span>{historicalScoringLinkageReplay.acceptance.blocking_reasons.join('、') || '版本链和评分结果可供查看'}</span>
          </div>
          {historicalScoringLinkageReplay.blocking_reasons.length > 0 && <p className="quality-domain-gap">阻断原因：{historicalScoringLinkageReplay.blocking_reasons.slice(0, 8).join('、')}</p>}
          <Suspense fallback={<p className="muted">正在加载联动趋势图…</p>}>
            <HistoricalLinkageReplayChart replay={historicalScoringLinkageReplay} />
          </Suspense>
          <details className="backtest-readiness-details">
            <summary>查看每日回放状态</summary>
            <div className="historical-linkage-replay-daily-grid">
              {historicalScoringLinkageReplay.daily.map((day) => <div className="historical-linkage-replay-day" key={day.trade_date}>
                <strong>{day.trade_date}</strong>
                <span>{day.status || '-'} · 题材 {day.theme_count ?? 0} · 信号 {day.signal_count ?? 0}</span>
                {day.blocking_reasons && day.blocking_reasons.length > 0 && <small>{day.blocking_reasons.slice(0, 3).join('、')}</small>}
              </div>)}
            </div>
          </details>
        </>}
      </section>}

      {section === 'result' && historicalResearchEventLinkage && <section className="historical-research-event-preview backtest-historical-preview" aria-label="历史研究事件预览结果">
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
          <span>宇宙快照 <strong>{historicalResearchEventLinkage.universe_snapshot_id}</strong></span>
          <span>来源 <strong>{historicalResearchEventLinkage.source_mode === 'formal_materialized_snapshots' ? '正式物化快照' : '只读回放'}</strong></span>
          <span>未来数据 <strong>{historicalResearchEventLinkage.future_data_used ? '是' : '否'}</strong></span>
        </div>
        {historicalResearchEventLinkage.blocking_reasons.length > 0 && (
          <p className="quality-domain-gap">预览阻断原因：{historicalResearchEventLinkage.blocking_reasons.slice(0, 8).join('、')}</p>
        )}
        <details className="backtest-readiness-details">
          <summary>查看候选事件摘要（前 20 条）</summary>
          <div className="historical-research-event-preview-list">
            {historicalResearchEventLinkage.events.slice(0, 20).map((event) => (
              <details key={event.preview_id}>
                <summary>{event.theme_name || event.theme_id} · {event.stock_code} {event.stock_name || ''} · {event.status}</summary>
                <div className="historical-research-event-preview-detail">
                  <div className="historical-linkage-replay-lifecycle-stats">
                    <span>首次 {event.lifecycle.first_signal_date || '-'}</span>
                    <span>最近 {event.lifecycle.last_signal_date || '-'}</span>
                    <span>活跃 {event.lifecycle.active_days} 日</span>
                    <span>连续 {event.lifecycle.current_streak} 日</span>
                    <span>当前动作 {event.lifecycle.current_action_label || '-'}</span>
                  </div>
                </div>
              </details>
            ))}
            {!historicalResearchEventLinkage.events.length && <span className="muted">当前区间没有候选研究事件。</span>}
          </div>
          {historicalResearchEventLinkage.event_count > 20 && <small className="muted">仅展示前 20 条，完整预览仍保留在系统管理的历史回放结果中。</small>}
        </details>
      </section>}

      {section === 'result' && historicalSignalReplaySummary && <section className="pipeline-subtask-progress backtest-historical-preview" aria-label="历史信号回放结果">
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
          <span>部分日期 <strong>{numberValue(historicalSignalReplaySummary.partial_date_count, 0)}</strong></span>
          <span>缺失日期 <strong>{numberValue(historicalSignalReplaySummary.blocked_date_count, 0)}</strong></span>
          <span>结果 ID <strong>{historicalSignalReplayRun?.run_id ?? '-'}</strong></span>
        </div>
        <details className="backtest-readiness-details">
          <summary>查看逐日信号回放状态（前 30 条）</summary>
          <div className="pipeline-analysis-detail-list">
            {historicalSignalReplayRows.slice(0, 30).map((row, index) => {
              const status = String(row.status ?? 'unknown');
              const statusClass = status === 'succeeded' ? 'passed' : status === 'blocked' ? 'failed' : 'pending';
              return <div className="pipeline-analysis-stock-row" key={`${String(row.replay_date ?? index)}-${String(row.domain_id ?? index)}`}>
                <span><strong>{String(row.replay_date ?? '-')}</strong><small>{String(row.domain_id ?? '-')}</small></span>
                <em>{numberValue(row.signal_count, 0)} 个信号 / {numberValue(row.settled_count, 0)} 个已结算</em>
                <span className={`coverage-status coverage-status-${statusClass}`}>{status === 'succeeded' ? '完成' : status === 'blocked' ? '阻断' : '部分'}</span>
              </div>;
            })}
            {!historicalSignalReplayRows.length && <span className="muted">当前回放没有逐日结果明细。</span>}
          </div>
          {historicalSignalReplayRows.length > 30 && <small className="muted">仅展示前 30 条，完整任务明细仍保留在系统管理。</small>}
        </details>
      </section>}

      {section === 'run' && <>
      <div className="backtest-controls">
        {onEntryDateChange && (
          <label>
            <span>开始日</span>
            <input type="date" aria-label="回测开始日" value={entryDate || ''} onChange={(event) => onEntryDateChange(event.target.value)} />
          </label>
        )}
        <label>
          <span>结束日</span>
          <input type="date" aria-label="回测结束日" min={snapshotDate || undefined} value={endDate} onChange={(event) => onEndDateChange(event.target.value)} />
        </label>
        {onPricingModeChange && (
          <label>
            <span>复权口径</span>
            <select aria-label="复权口径" value={pricingMode} onChange={(event) => onPricingModeChange(event.target.value as 'hfq' | 'raw')}>
              <option value="hfq">后复权 (hfq)</option>
              <option value="raw">原始价 (raw)</option>
            </select>
          </label>
        )}
        {onBenchmarkCodeChange && (
          <label>
            <span>基准指数</span>
            <select aria-label="基准指数" value={benchmarkCode} onChange={(event) => onBenchmarkCodeChange(event.target.value)}>
              <option value="000300.XSHG">000300.XSHG 沪深300</option>
              <option value="000001.XSHG">000001.XSHG 上证指数</option>
              <option value="399006.XSHE">399006.XSHE 创业板指</option>
            </select>
          </label>
        )}
        <label>
          <span>成本模型</span>
          <select value={costModel} onChange={(event) => onCostModelChange(event.target.value as 'zero' | 'simple_bps_v1')}>
            <option value="zero">零成本模型</option>
            <option value="simple_bps_v1">简单 BPS 成本</option>
          </select>
        </label>
        <label>
          <span>执行约束</span>
          <select aria-label="执行约束" value={executionConstraintModel === 'a_share_fact_check_v1' ? 'a_share_fact_check_v2' : executionConstraintModel} onChange={(event) => onExecutionConstraintModelChange(event.target.value as 'valuation_only' | 'a_share_fact_check_v2')}>
            <option value="a_share_fact_check_v2">A 股约束检查 v2 (QDC真实事实)</option>
            <option value="valuation_only">估值口径</option>
          </select>
        </label>
        {onRebalanceFrequencyChange && (
          <label>
            <span>调仓频率</span>
            <select
              aria-label="调仓频率"
              value={rebalanceFrequency}
              onChange={(event) => onRebalanceFrequencyChange(event.target.value as BacktestRebalanceFrequency)}
            >
              <option value="buy_and_hold">买入持有（默认）</option>
              <option value="weekly">每周等权再平衡</option>
              <option value="monthly">每月等权再平衡</option>
            </select>
          </label>
        )}
        {onSymbolsTextChange && (
          <label>
            <span>组合标的（逗号分隔，留空全市场）</span>
            <input
              type="text"
              aria-label="组合标的"
              placeholder="如 600519,000001"
              value={symbolsText}
              onChange={(event) => onSymbolsTextChange(event.target.value)}
            />
          </label>
        )}
        <button type="button" className="quiet-button" disabled={!(snapshotId || entryDate) || readinessLoading} onClick={onRefreshReadiness}>
          <RefreshCw size={14} />
          {readinessLoading ? '检查中' : '检查准入'}
        </button>
        <ShimmerButton type="button" disabled={!(snapshotId || entryDate) || !ready || loading} onClick={onRun}>
          <Play size={14} />
          {loading ? '执行中' : '执行新回测'}
        </ShimmerButton>
        <button
          type="button"
          className="quiet-button"
          data-action="import-basket-to-quant"
          onClick={async () => {
            const parsedSymbols = (symbolsText || '')
              .split(/[\s,，;；]+/)
              .map((s) => s.trim())
              .filter(Boolean);
            const fallbackSymbols = (run?.positions ?? [])
              .map((p) => String(p.stock_code || '').trim())
              .filter(Boolean);
            const targetSymbols = parsedSymbols.length ? parsedSymbols : fallbackSymbols;
            if (!targetSymbols.length) {
              toast.info('请先填写组合标的或解析板块/领域篮子后再导入量化工作坊');
              return;
            }
            try {
              const created = await createQuantUniverse({
                name: `题材快检导入池 (${entryDate || '最新'})`,
                source_type: 'custom_list',
                symbols: targetSymbols,
                source_ref: { from: 'backtest_quick_check', entry_date: entryDate || null },
              });
              toast.success(`已导入量化工作坊股票池「${created.name}」（${created.symbol_count ?? targetSymbols.length} 只 A 股）`);
            } catch (err) {
              toast.error(err instanceof Error ? err.message : '导入量化股票池失败');
            }
          }}
          title="将当前题材快检篮子一键导入量化工作坊自定义股票池（0 LLM / 0 外部抓取）"
        >
          <Cpu size={14} />
          <span>导入量化股票池</span>
        </button>
      </div>

      {/* Package P2: Quick QDC Basket Resolver (Eastmoney board / Domain theme + rule filters) */}
      <details className="surface-2-card rounded-xl p-3" data-panel="backtest-basket-resolver">
        <summary className="cursor-pointer text-xs font-semibold flex items-center gap-1.5" style={{ color: 'var(--accent)' }}>
          <Filter size={13} />
          快速导入篮子（按东财板块 / 领域题材 + 可选 QDC 规则过滤，只读 0 外部抓取）
        </summary>
        <div className="mt-3 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-end gap-2.5">
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>篮子来源</span>
              <select
                value={basketSourceType}
                onChange={(e) => setBasketSourceType(e.target.value as 'eastmoney_board' | 'domain_theme')}
                className="rounded-lg border px-2 py-1"
              >
                <option value="eastmoney_board">东财板块（qdc_market）</option>
                <option value="domain_theme">领域配置成分</option>
              </select>
            </label>
            {basketSourceType === 'eastmoney_board' ? (
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>东财板块代码</span>
                <input
                  type="text"
                  value={basketBoardCode}
                  onChange={(e) => setBasketBoardCode(e.target.value)}
                  placeholder="如 BK0145.DC"
                  className="rounded-lg border px-2 py-1 w-32"
                />
              </label>
            ) : (
              <label className="flex flex-col gap-1">
                <span style={{ color: 'var(--fg-muted)' }}>领域 ID</span>
                <input
                  type="text"
                  value={basketDomainId}
                  onChange={(e) => setBasketDomainId(e.target.value)}
                  placeholder="如 ai_server"
                  className="rounded-lg border px-2 py-1 w-36"
                />
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>PE_TTM 上限</span>
              <input
                type="number"
                min="1"
                step="1"
                value={basketPeMax}
                onChange={(e) => setBasketPeMax(e.target.value)}
                placeholder="不限"
                className="rounded-lg border px-2 py-1 w-24"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>ROE 下限 (%)</span>
              <input
                type="number"
                step="1"
                value={basketRoeMin}
                onChange={(e) => setBasketRoeMin(e.target.value)}
                placeholder="不限"
                className="rounded-lg border px-2 py-1 w-24"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span style={{ color: 'var(--fg-muted)' }}>最多标的数</span>
              <input
                type="number"
                min="1"
                max="100"
                value={basketMaxSymbols}
                onChange={(e) => setBasketMaxSymbols(Number(e.target.value) || 15)}
                className="rounded-lg border px-2 py-1 w-20"
              />
            </label>
            <label className="inline-flex items-center gap-1.5 pb-1 cursor-pointer">
              <input
                type="checkbox"
                checked={basketExcludeSt}
                onChange={(e) => setBasketExcludeSt(e.target.checked)}
              />
              <span>剔除 ST</span>
            </label>
            <button
              type="button"
              className="quiet-button"
              data-action="resolve-basket"
              disabled={basketResolving}
              onClick={() => void handleResolveBasket()}
            >
              <RefreshCw size={13} className={basketResolving ? 'animate-spin' : ''} />
              <span>{basketResolving ? '解析中…' : '解析并填入标的'}</span>
            </button>
          </div>
          {basketError && <p className="quality-error m-0">{basketError}</p>}
          {basketResult && (
            <p className="m-0 tabular" style={{ color: 'var(--fg-secondary)' }}>
              候选 {basketResult.candidate_count} 只 → 入选 <strong>{basketResult.selected_count}</strong> 只（剔除 {basketResult.excluded_count} 只）· {basketResult.revision_boundary}
            </p>
          )}
        </div>
      </details>

      {costModel === 'simple_bps_v1' ? (
        <div className="backtest-cost-controls">
          <label>
            <span>买入成本（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={buyCostBps} onChange={(event) => onBuyCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>卖出成本（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={sellCostBps} onChange={(event) => onSellCostBpsChange(Number(event.target.value))} />
          </label>
          <label>
            <span>滑点（BPS）</span>
            <input type="number" min="0" max="1000" step="0.1" value={slippageBps} onChange={(event) => onSlippageBpsChange(Number(event.target.value))} />
          </label>
          <small>BPS 为万分之一；这是可调假设模型，不代表法定费率。参数只影响新执行的回测。</small>
        </div>
      ) : (
        <p className="backtest-cost-note">当前为零成本口径；不会扣除交易费用或滑点。</p>
      )}

      {viewingHistoricalRun && (
        <div className="backtest-history-note">
          <strong>当前正在查看已保存的历史回测</strong>
          <small>下方“部分可用”只用于行业日度曲线分析，不会放宽新回测的准入规则，也不会重新写入这条历史结果。</small>
        </div>
      )}

      {error && <p className="quality-error">{error}</p>}
      {readiness && (
        <div className={'backtest-entry-gate ' + (ready ? 'backtest-entry-gate-ready' : 'backtest-entry-gate-blocked')}>
          {ready ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
          <div>
            <strong>{readinessTitle}</strong>
            <small>{readinessDetail}</small>
          </div>
        </div>
      )}

      <div className={'backtest-benchmark-gate ' + (benchmarkCoverage?.strict_ready ? 'backtest-benchmark-ready' : 'backtest-benchmark-pending')}>
        <div>
          <strong>Benchmark coverage</strong>
          <small>
            {benchmarkCoverage
              ? `${benchmarkCoverage.benchmark_code}: ${numberValue(benchmarkCoverage.coverage_pct)}% strict coverage, ${benchmarkCoverage.missing_date_count} missing trading dates`
              : 'Not checked for the selected backtest interval.'}
          </small>
        </div>
        <button type="button" className="quiet-button" disabled={!snapshotId || benchmarkCoverageLoading} onClick={onRefreshBenchmarkCoverage}>
          <RefreshCw size={14} />
          {benchmarkCoverageLoading ? 'Checking' : 'Check benchmark'}
        </button>
      </div>
      {benchmarkCoverageError && <p className="quality-coverage-note"><AlertTriangle size={14} />{benchmarkCoverageError}</p>}
      </>}

      {run && (
        <>
          {section !== 'attribution' && (
            <div className="backtest-result-grid">
              <MagicCard className="rounded-2xl p-3.5">
                <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>
                  {run.cost_model === 'simple_bps_v1' ? '组合净收益' : '组合毛收益'}
                </span>
                <strong
                  className="text-xl font-bold block mt-1 tabular"
                  style={{
                    color:
                      Number(netReturn) > 0
                        ? 'var(--up)'
                        : Number(netReturn) < 0
                          ? 'var(--down)'
                          : 'var(--fg-primary)',
                  }}
                >
                  {Number.isFinite(Number(netReturn)) ? (
                    <NumberTicker
                      value={Number(netReturn)}
                      decimals={2}
                      prefix={Number(netReturn) > 0 ? '+' : ''}
                      suffix="%"
                    />
                  ) : '-'}
                </strong>
                <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>
                  {run.cost_model === 'simple_bps_v1' ? `毛收益 ${numberValue(grossReturn)}%` : `${run.entry_date} ~ ${run.exit_date}`}
                </small>
              </MagicCard>
              <MagicCard className="rounded-2xl p-3.5">
                <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>最终净值</span>
                <strong className="text-xl font-bold block mt-1 tabular" style={{ color: 'var(--fg-primary)' }}>
                  {Number.isFinite(Number(summary?.final_portfolio_value)) ? (
                    <NumberTicker value={Number(summary?.final_portfolio_value)} decimals={4} />
                  ) : summaryNumber(summary, 'final_portfolio_value', 4)}
                </strong>
                <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>初始资金 = 1.0000</small>
              </MagicCard>
              <MagicCard className="rounded-2xl p-3.5">
                <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>可执行成员</span>
                <strong className="text-xl font-bold block mt-1 tabular" style={{ color: 'var(--fg-primary)' }}>
                  <NumberTicker value={run.position_count} decimals={0} />
                </strong>
                <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>等权固定目标权重</small>
              </MagicCard>
              <MagicCard className="rounded-2xl p-3.5">
                <span className="text-xs block" style={{ color: 'var(--fg-muted)' }}>停牌沿用前收</span>
                <strong className="text-xl font-bold block mt-1 tabular" style={{ color: Number(summary?.stale_mark_position_count) > 0 ? 'var(--gold)' : 'var(--fg-primary)' }}>
                  {summaryNumber(summary, 'stale_mark_position_count', 0)}
                </strong>
                <small className="text-[11px]" style={{ color: 'var(--fg-muted)' }}>相关日期质量为 partial</small>
              </MagicCard>
            </div>
          )}
          {section !== 'attribution' && (
            <>
              <Suspense fallback={<div className="magic-card rounded-2xl p-6 text-xs text-center" style={{ minHeight: 320, color: 'var(--fg-muted)' }}>正在加载 lightweight-charts 三合一交互净值图…</div>}>
                <BacktestEquityChart
                  points={run.equity_curve ?? []}
                  benchmarkPoints={(analytics?.series as Record<string, unknown> | undefined)?.benchmark_curve as Array<{ trade_date: string; benchmark_value?: number | null; benchmark_nav?: number | null; close?: number | null }> | undefined}
                  benchmarkLabel={String(summary?.benchmark_code || benchmarkCode || '000300.XSHG')}
                  pricingMode={String(summary?.pricing_mode || pricingMode || 'hfq')}
                  rebalanceFrequency={String(summary?.rebalance_frequency || rebalanceFrequency || 'buy_and_hold')}
                />
              </Suspense>
              {Boolean((summary as Record<string, unknown> | undefined)?.rebalance_summary) && (() => {
                const rb = (summary as Record<string, unknown>).rebalance_summary as Record<string, unknown>;
                return (
                  <div className="surface-2-card rounded-xl px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-4 tabular" data-panel="backtest-rebalance-summary">
                    <strong>定期再平衡摘要（{String(rb.rebalance_frequency)}）</strong>
                    <span>调仓次数 {Number(rb.rebalance_date_count ?? 0)}</span>
                    <span>累计换手 {((Number(rb.total_turnover ?? 0)) * 100).toFixed(2)}%</span>
                    <span>受阻订单 {Number(rb.blocked_order_count ?? 0)} 笔</span>
                    <span style={{ color: 'var(--fg-muted)' }}>0 未来数据 · 真实涨跌停/停牌拦截</span>
                  </div>
                );
              })()}
              <ReturnsCalendar
                run={run}
                analytics={analytics}
                activePricingMode={pricingMode}
                onPricingModeSelect={onQuickSwitchPricingMode || onPricingModeChange}
                switchingPricingMode={loading}
              />
            </>
          )}
          {section !== 'attribution' && analytics && <Suspense fallback={<p className="muted">正在加载量化分析图表…</p>}><BacktestAnalyticsPanel analytics={analytics} /></Suspense>}
          {section === 'attribution' && <Suspense fallback={null}>
            <BacktestIndustryAttributionPanel
              attribution={industryAttribution}
              loading={industryAttributionLoading}
              error={industryAttributionError}
              onRefresh={onRefreshIndustryAttribution}
            />
          </Suspense>}
          {section === 'attribution' && <Suspense fallback={null}>
            <BacktestIndustryCurvePanel
              curve={industryCurve}
              loading={industryCurveLoading}
              error={industryCurveError}
              onRefresh={onRefreshIndustryCurve}
            />
          </Suspense>}
          {section !== 'attribution' && !analytics && analyticsLoading && <p className="muted">正在加载量化分析指标…</p>}
          {section !== 'attribution' && !analytics && analyticsError && <p className="quality-coverage-note"><AlertTriangle size={14} />分析层暂不可用，已保留交互净值图：{analyticsError}</p>}
          {section !== 'attribution' && <details className="backtest-readiness-details" open={run.execution_constraint_model === 'a_share_fact_check_v2'}>
            <summary>查看执行口径与质量说明</summary>
            <div className="backtest-policy-grid">
              <span>入场：{policyLabel(run.entry_policy, 'first_valid_open')}</span>
              <span>权重：{policyLabel(run.weight_policy, 'equal_weight_fixed_target')}</span>
              <span>价格：{policyLabel(run.pricing_mode, 'hfq')}</span>
              <span>基准：{policyLabel((summary as Record<string, unknown> | undefined)?.benchmark_code ?? (run.provenance as Record<string, unknown> | undefined)?.benchmark_code, '000300.XSHG')}</span>
              <span>成本：{policyLabel(run.cost_model, 'zero')}</span>
              {run.cost_model === 'simple_bps_v1' && <span>参数：买 {numberValue(costSummary.buy_cost_bps, 1)} / 卖 {numberValue(costSummary.sell_cost_bps, 1)} / 滑点 {numberValue(costSummary.slippage_bps, 1)} BPS</span>}
              <span>执行约束：{policyLabel(run.execution_constraint_model, 'valuation_only')}</span>
              <span>结果 ID：{run.run_id}</span>
            </div>
          </details>}
          {run.execution_constraint_model === 'a_share_fact_check_v2' && (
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
          {section === 'attribution' && run.execution_constraint_model === 'a_share_fact_check_v1' && (
            <>
            <div className={'backtest-constraint-summary ' + (constraintSummary.status === 'passed' ? 'backtest-constraint-summary-passed' : 'backtest-constraint-summary-partial')}>
              <strong>A 股执行约束检查：{policyLabel(constraintSummary.status, '未记录')}</strong>
              <span>T+1：{policyLabel(tPlusOneSummary.status, '未记录')}，阻断退出 {numberValue(tPlusOneSummary.blocked_position_count, 0)} 个</span>
              <span>潜在涨停/跌停提示：{numberValue(limitSummary.possible_up_count, 0)} / {numberValue(limitSummary.possible_down_count, 0)}</span>
              <span>规则审计：通过 {numberValue(limitRuleStatusCounts.passed, 0)} / warning {numberValue(limitRuleStatusCounts.warning, 0)} / 潜在限制 {numberValue(limitRuleStatusCounts.blocked, 0)} / 未知 {numberValue(limitRuleStatusCounts.unknown, 0)}</span>
              <span>订单观察：入场通过 {numberValue(entryObservationCounts.passed, 0)} / 潜在限制 {numberValue(entryObservationCounts.blocked_observation, 0)} / 未知 {numberValue(entryObservationCounts.unknown, 0)}；退出通过 {numberValue(exitObservationCounts.passed, 0)} / 潜在限制 {numberValue(exitObservationCounts.blocked_observation, 0)} / 未知 {numberValue(exitObservationCounts.unknown, 0)}</span>
              <span>逐笔总体：通过 {numberValue(orderObservationCounts.passed, 0)} / warning {numberValue(orderObservationCounts.warning, 0)} / 潜在限制 {numberValue(orderObservationCounts.blocked_observation, 0)} / 未知 {numberValue(orderObservationCounts.unknown, 0)}</span>
              <span>执行重放：可观察执行 {numberValue(orderReplayCounts.eligible_observed, 0)} / 待复核 {numberValue(orderReplayCounts.review_required, 0)} / 未知 {numberValue(orderReplayCounts.unknown, 0)}</span>
              <span>订单事实：{policyLabel(orderFillFacts.status, '未提供')}，完整成交 {numberValue(orderFillCounts.filled, 0)} / 部分成交 {numberValue(orderFillCounts.partial, 0)} / 拒单 {numberValue(orderFillCounts.rejected, 0)} / 未知 {numberValue(orderFillCounts.unknown, 0)}</span>
              <span>硬阻断闸门：{policyLabel(hardBlockGate.status, '未记录')}，缺失 {hardBlockMissingFields}</span>
              <small>规则审计会检查板块、ST、上市日期和封板观察；“潜在限制”不是订单硬阻断，当前仍固定 hard_block_applied=false。</small>
              <small>订单观察把实际入场/退出日与事实覆盖关联；没有抓到该日事实时显示未知，不把未知当成可成交。</small>
              <small>执行重放口径：开盘入场、收盘退出；排队和部分成交尚未建模，待复核不等于已拒单。</small>
              <small>硬阻断闸门只检查是否具备订单级事实，当前不会启用硬阻断；显示 blocked 代表缺口存在，不代表本次回测被拒绝。</small>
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
                <div className="backtest-order-fact-coverage">
                  {orderFacts.coverage.length ? orderFacts.coverage.map((coverage) => (
                    <span key={`${coverage.run_id}-${coverage.source_id}`}>
                      {coverage.source_id} · {coverage.fetch_status} · {coverage.row_count} 条
                      {coverage.missing_fields_json && coverage.missing_fields_json !== '[]' ? ` · 缺少 ${coverage.missing_fields_json}` : ''}
                    </span>
                  )) : <span>暂无来源覆盖记录。</span>}
                </div>
                <div className="backtest-order-fact-list">
                  {orderFactRows.length ? orderFactRows.slice(0, 20).map((fact) => (
                    <div key={`${fact.run_id}-${fact.order_id}-${fact.source_id}`}>
                      <span>{fact.trade_date} · {fact.stock_code} · {fact.order_side}</span>
                      <strong>{fact.order_status}</strong>
                      <small>{fact.order_id} · {fact.source_id} · 成交 {fact.filled_quantity ?? '-'} / 委托 {fact.order_quantity ?? '-'}</small>
                    </div>
                  )) : <span>暂无订单事实；请先由受控来源显式写入。</span>}
                </div>
                {orderFactRows.length > 20 && <small className="muted">仅展示前 20 条，完整记录仍保存在事实表中。</small>}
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
            {orderSourceProbe && (
              <details className="backtest-order-source-details">
                <summary>查看订单源字段能力与阻断原因</summary>
                <p>{orderSourceProbe.next_step}</p>
                {orderSourceProbe.results.map((source) => (
                  <div key={source.source_id}>
                    <strong>{source.label} · {source.status}</strong>
                    <span>支持：{source.supported_fields.join('、') || '无'}</span>
                    <span>缺少：{source.missing_required_fields.join('、') || '无'}</span>
                    <small>{source.notes}</small>
                  </div>
                ))}
                <small>只读能力探针：网络请求 {orderSourceProbe.network_requests_performed ? '有' : '无'}，写入 {orderSourceProbe.writes_performed ? '有' : '无'}，未来数据 {orderSourceProbe.future_data_used ? '有' : '无'}。</small>
              </details>
            )}
            </>
          )}
          {section !== 'attribution' && <div className="backtest-top-positions">
            <strong>收益靠前持仓</strong>
            {run.positions.slice(0, 5).map((position) => (
              <div key={position.stock_code}>
                <span>{position.stock_code} {position.canonical_name || ''}</span>
                <em>{numberValue(position.return_pct)}%</em>
              </div>
            ))}
          </div>}
        </>
      )}
      {!run && !blocked && !loading && snapshotId && <p className="muted">通过准入检查后，点击“执行新回测”生成可审计结果。</p>}
    </section>
  );
}
