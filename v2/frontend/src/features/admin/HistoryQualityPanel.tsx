import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, CalendarClock, CheckCircle2, Database, Network, RefreshCw, ShieldCheck, Target } from 'lucide-react';
import {
  confirmHistoricalResearchPreview,
  createHistoricalThemeV2DailyRefill,
  createHistoricalThemeV2FinancialRefill,
  fetchCoverageGapJobs,
  fetchHistoricalChainOpportunityRecompute,
  fetchHistoricalDecisionRecompute,
  fetchHistoricalResearchEventLinkage,
  fetchHistoricalScoringLinkageAudit,
  fetchHistoricalScoringLinkageRecompute,
  fetchHistoricalScoringLinkageReplay,
  fetchHistoricalThemeScoreReadiness,
  fetchHistoricalThemeScoreRecompute,
  fetchHistoricalThemeStageRecompute,
  fetchHistoricalThemeV2Readiness,
  fetchStockDailyJob,
  fetchStockDailyJobs,
  materializeHistoricalScoringLinkage,
  materializeHistoricalThemeV2Scores,
  runCoverageGapJob,
  runStockDailyJob,
  retryStockDailyJob,
  type BacktestReadiness,
  type CoverageGapJob,
  type DomainListItem,
  type FinancialCoverageSummary,
  type HistoricalChainOpportunityRecompute,
  type HistoricalDecisionRecompute,
  type HistoricalJob,
  type HistoricalReplayReadiness,
  type HistoricalResearchEventConfirmation,
  type HistoricalResearchEventLinkage,
  type HistoricalResearchEventPreview,
  type HistoricalScoringCalculationExplanation,
  type HistoricalScoringLinkageAudit,
  type HistoricalScoringLinkageMaterialization,
  type HistoricalScoringLinkageRecompute,
  type HistoricalScoringLinkageReplay,
  type HistoricalTableQuality,
  type HistoricalThemeScoreReadiness,
  type HistoricalThemeScoreRecompute,
  type HistoricalThemeStageRecompute,
  type HistoricalThemeV2MaterializationResult,
  type HistoryQualityCoverage,
  type HistoryQualityOverview,
  type MarketContextAuditJob,
  type MarketContextQuality,
  type MarketContextRepairJob,
  type PipelineRun,
  type QualityDomainStatus,
  type SchedulerRuntime,
  type UniverseBackfillJob,
  type UniverseCoverage,
  type UniverseMarketMetric,
  type UniverseScope,
} from '../../api/client';
function universeCoverageStatusLabel(status: string | undefined) {
  if (status === 'ready' || status === 'passed') return '正常';
  if (status === 'pending_snapshots') return '待回填';
  if (status === 'calendar_missing') return '待交易日历';
  if (status === 'warning') return '有缺口';
  if (status === 'failed') return '异常';
  return status || '-';
}

function universeScopeStatusLabel(status: string | undefined) {
  if (status === 'scope_missing') return '\u672a\u7ed1\u5b9a';
  if (status === 'scope_not_found') return '\u5feb\u7167\u4e0d\u5b58\u5728';
  if (status === 'scope_not_completed') return '\u5feb\u7167\u672a\u5b8c\u6210';
  if (status === 'resolved') return '\u5df2\u89e3\u6790';
  return status || '-';
}

function UniverseScopePanel({ scope }: {
  scope: UniverseScope | null;
}) {
  const status = scope?.status ?? 'scope_missing';
  const statusClass = status === 'resolved'
    ? (scope?.is_strict ? 'passed' : 'warning')
    : status === 'scope_missing'
      ? 'pending_calendar'
      : 'failed';
  const snapshot = scope?.snapshot;
  const snapshotValue = (key: string) => String(snapshot?.[key] ?? '-');

  return (
    <section className='universe-scope-panel'>
      <div className='panel-title split'>
        <span>
          <Target size={17} />
          <h3>{'\u5f53\u524d\u5b87\u5b99\u4f5c\u7528\u57df'}</h3>
        </span>
        <span className={'coverage-status coverage-status-' + statusClass}>{universeScopeStatusLabel(status)}</span>
      </div>
      <div className='universe-scope-meta'>
        <span><strong>{'\u5feb\u7167 ID'}</strong> {scope?.universe_snapshot_id ?? '-'}</span>
        <span><strong>{'\u89c4\u5219'}</strong> {snapshotValue('rule_id')} / {snapshotValue('rule_version')}</span>
        <span><strong>{'\u4e1a\u52a1\u65e5'}</strong> {snapshotValue('as_of_date')}</span>
        <span><strong>{'\u4e25\u683c\u4f5c\u7528\u57df'}</strong> {scope?.is_strict ? '\u662f' : '\u5426'}</span>
      </div>
      {status === 'scope_missing' && (
        <p className='quality-coverage-note'>
          <AlertTriangle size={14} />
          {'\u5f53\u524d\u53ea\u662f\u8986\u76d6\u67e5\u770b\uff0c\u672a\u7ed1\u5b9a\u5b87\u5b99\u5feb\u7167\uff1b\u8bc4\u5206\u3001\u7814\u7a76\u548c\u590d\u76d8\u4e0d\u5e94\u5c06\u6b64\u72b6\u6001\u5f53\u4f5c\u4e25\u683c\u5386\u53f2\u7ed3\u8bba\u3002'}
        </p>
      )}
      {status === 'resolved' && !scope?.is_strict && (
        <p className='quality-coverage-note'>
          <AlertTriangle size={14} />
          {'\u5feb\u7167\u5df2\u89e3\u6790\uff0c\u4f46\u8d28\u91cf\u6216\u5386\u53f2\u72b6\u6001\u4ecd\u672a\u8fbe\u5230 verified\uff0c\u4e0d\u80fd\u4f5c\u4e3a\u4e25\u683c\u56de\u6d4b\u53e3\u5f84\u3002'}
        </p>
      )}
    </section>
  );
}

function UniverseDerivedMetricPanel({ scope, metric, loading, saving, onBuild }: {
  scope: UniverseScope | null;
  metric: UniverseMarketMetric | null;
  loading: boolean;
  saving: boolean;
  onBuild: () => void;
}) {
  const scopeReady = scope?.status === 'resolved' && Boolean(scope?.universe_snapshot_id);
  const dailyQualityRaw = metric?.source_quality?.stock_daily;
  const dailyQuality = dailyQualityRaw && typeof dailyQualityRaw === 'object' && !Array.isArray(dailyQualityRaw)
    ? dailyQualityRaw as Record<string, unknown>
    : null;
  const qualityCountsRaw = dailyQuality?.quality_counts;
  const qualityCounts = qualityCountsRaw && typeof qualityCountsRaw === 'object' && !Array.isArray(qualityCountsRaw)
    ? qualityCountsRaw as Record<string, unknown>
    : null;
  const sourceIds = Array.isArray(dailyQuality?.source_ids)
    ? dailyQuality.source_ids.map(String)
    : [];
  const qualityText = Object.entries(qualityCounts ?? {})
    .map(([key, value]) => `${key} ${textValue(value, '0')}`)
    .join(' / ');
  const metricStatus = metric?.quality_status ?? 'pending_calendar';
  const statusClass = metricStatus === 'passed' ? 'passed' : metricStatus === 'failed' ? 'failed' : 'warning';

  return (
    <div className='universe-derived-metric-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>{'\u5b87\u5b99\u5185\u5e02\u573a\u6307\u6807'}</strong>
          <small className='muted'>{'\u53ea\u4f7f\u7528\u5f53\u524d\u5feb\u7167\u5df2\u7eb3\u5165\u6210\u5458\u7684\u540c\u65e5\u884c\u60c5\uff1b\u5168\u5e02\u573a\u65e5\u5feb\u7167\u4e0d\u4f1a\u88ab\u8986\u76d6\u3002'}</small>
        </div>
        <div className='quality-matrix-actions'>
          {metric && <span className={'coverage-status coverage-status-' + statusClass}>{metric.quality_status}</span>}
          <button type='button' className='quiet-button' disabled={!scopeReady || saving} onClick={onBuild}>
            <RefreshCw size={14} />
            {saving ? '\u8ba1\u7b97\u4e2d' : '\u8ba1\u7b97\u6307\u6807'}
          </button>
        </div>
      </div>
      {loading ? (
        <p className='muted'>{'\u6b63\u5728\u8bfb\u53d6\u5f53\u524d\u4f5c\u7528\u57df\u7684\u6d3e\u751f\u6307\u6807\u2026'}</p>
      ) : metric ? (
        <>
          <div className='universe-derived-metric-grid'>
            <div><span>{'\u6210\u5458\u8986\u76d6'}</span><strong>{metric.observed_count} / {metric.member_count}</strong><small>{percentValue(metric.coverage_pct, 2)}</small></div>
            <div><span>{'\u6da8 / \u8dcc / \u5e73'}</span><strong>{metric.up_count ?? '-'} / {metric.down_count ?? '-'} / {metric.flat_count ?? '-'}</strong><small>{'\u7f3a\u5931'} {metric.missing_count}</small></div>
            <div><span>{'\u6da8\u505c\u4ee3\u7406'}</span><strong>{metric.limit_up_proxy_count ?? '-'}</strong><small>{'\u8dcc\u505c\u4ee3\u7406'} {metric.limit_down_proxy_count ?? '-'}</small></div>
            <div><span>{'\u5e73\u5747\u6da8\u8dcc'}</span><strong>{numberValue(metric.avg_pct_change, 2)}%</strong><small>{'\u4e2d\u4f4d'} {numberValue(metric.median_pct_change, 2)}%</small></div>
            <div><span>{'\u5408\u8ba1\u6210\u4ea4\u989d'}</span><strong>{numberValue(metric.total_amount, 2)}</strong><small>{metric.as_of_date}</small></div>
          </div>
          <div className='universe-derived-metric-meta'>
            <span>{'\u53e3\u5f84'} {metric.metric_version}</span>
            <span>{'\u884c\u60c5\u6e90'} {textValue(sourceIds.join(' / '), '-')}</span>
            <span>{'\u884c\u60c5\u8d28\u91cf'} {qualityText || '-'}</span>
            <span>{'\u4e25\u683c\u4f5c\u7528\u57df'} {metric.universe_scope?.is_strict ? '\u662f' : '\u5426'}</span>
          </div>
          <small className='coverage-gap-list muted'>
            {'\u6da8\u8dcc\u548c\u6da8\u505c/\u8dcc\u505c\u4ee3\u7406\u90fd\u6765\u81ea pct_change\uff1b\u4ee3\u7406\u9608\u503c\u4e3a \u00b19.8%\uff0c\u4e0d\u4ee3\u66ff\u677f\u5757\u6216 ST \u7684\u6da8\u8dcc\u505c\u89c4\u5219\u6821\u9a8c\u3002'}
          </small>
        </>
      ) : (
        <p className='quality-coverage-note'>
          <AlertTriangle size={14} />
          {scopeReady
            ? '\u8fd9\u4e2a\u5feb\u7167\u8fd8\u6ca1\u6709\u6d3e\u751f\u5e02\u573a\u6307\u6807\uff0c\u53ef\u70b9\u51fb\u201c\u8ba1\u7b97\u6307\u6807\u201d\u751f\u6210\u3002'
            : '\u8bf7\u5148\u9009\u62e9\u5df2\u5b8c\u6210\u7684\u5b87\u5b99\u5feb\u7167\uff1b\u7cfb\u7edf\u4e0d\u4f1a\u9ed8\u8ba4\u4f7f\u7528\u6700\u65b0\u5feb\u7167\u3002'}
        </p>
      )}
    </div>
  );
}

function BacktestReadinessPanel({ scope, readiness, loading, onRefresh }: {
  scope: UniverseScope | null;
  readiness: BacktestReadiness | null;
  loading: boolean;
  onRefresh: () => void;
}) {
  const scopeReady = scope?.status === 'resolved' && Boolean(scope?.universe_snapshot_id);
  const ready = Boolean(readiness?.strict_ready);
  const statusClass = ready ? 'passed' : 'warning';

  return (
    <div className='backtest-readiness-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>{'\u4e25\u683c\u56de\u6d4b\u51c6\u5165'}</strong>
          <small className='muted'>{'\u53ea\u68c0\u67e5\u4e25\u683c\u5386\u53f2\u6761\u4ef6\uff0c\u4e0d\u521b\u5efa\u56de\u6d4b\u4efb\u52a1\u3001\u4e0d\u4f7f\u7528\u65e7\u7248\u6216\u5b9e\u65f6\u6570\u636e\u56de\u9000\u3002'}</small>
        </div>
        <div className='quality-matrix-actions'>
          {readiness && <span className={'coverage-status coverage-status-' + statusClass}>{ready ? '\u53ef\u653e\u884c' : '\u5df2\u963b\u65ad'}</span>}
          <button type='button' className='quiet-button' disabled={!scopeReady || loading} onClick={onRefresh}>
            <RefreshCw size={14} />
            {loading ? '\u68c0\u67e5\u4e2d' : '\u91cd\u65b0\u68c0\u67e5'}
          </button>
        </div>
      </div>
      {loading ? (
        <p className='muted'>{'\u6b63\u5728\u6838\u5bf9\u5b87\u5b99\u3001\u5386\u53f2\u72b6\u6001\u4e0e V2 \u884c\u60c5\u8986\u76d6\u2026'}</p>
      ) : readiness ? (
        <>
          <div className='backtest-readiness-summary'>
            <span>{'\u5165\u573a\u65e5'} <strong>{readiness.entry_date ?? '-'}</strong></span>
            <span>{'\u68c0\u67e5\u8303\u56f4'} <strong>{readiness.entry_date ?? '-'} ~ {readiness.end_date ?? '-'}</strong></span>
            <span>{'\u6267\u884c\u7b56\u7565'} <strong>{readiness.execution_policy}</strong></span>
          </div>
          <details className='backtest-readiness-details' open={!ready}>
            <summary>{'\u67e5\u770b\u51c6\u5165\u4f9d\u636e'} {readiness.checks.filter((item) => item.status === 'passed').length} / {readiness.checks.length}</summary>
            <div className='backtest-check-list'>
              {readiness.checks.map((check) => (
                <div className={'backtest-check-row backtest-check-' + check.status} key={check.check_id}>
                  {check.status === 'passed' ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
                  <div>
                    <strong>{check.label}</strong>
                    <small>{check.detail}</small>
                  </div>
                </div>
              ))}
            </div>
          </details>
          {!ready && readiness.blocking_reasons.length > 0 && (
            <small className='coverage-gap-list'>{'\u963b\u65ad\u539f\u56e0\uff1a'} {readiness.blocking_reasons.join(' / ')}</small>
          )}
        </>
      ) : (
        <p className='quality-coverage-note'>
          <AlertTriangle size={14} />
          {scopeReady
            ? '\u8fd9\u4e2a\u5feb\u7167\u8fd8\u672a\u6267\u884c\u56de\u6d4b\u51c6\u5165\u68c0\u67e5\u3002'
            : '\u8bf7\u5148\u9009\u62e9\u4e00\u4e2a\u5df2\u5b8c\u6210\u7684 BACKTEST_A \u5feb\u7167\u3002'}
        </p>
      )}
    </div>
  );
}





import { FinancialCoveragePanel } from '../../components/admin/FinancialCoveragePanel';
import { HistoricalLinkageReplayResults } from '../../components/admin/HistoricalLinkageReplayResults';
import { HistoryCoverageMatrix } from '../../components/admin/HistoryCoverageMatrix';
import { MarketContextQualityPanel } from '../../components/admin/MarketContextQualityPanels';
import { AdminQualityContextBar } from '../../components/admin/AdminQualityContextBar';
import type { QualityWorkspacePage } from '../../components/admin/QualityWorkspaceNav';
import { HistoricalSeedPanel } from '../../components/HistoricalSeedPanel';
import { historyDate, historyJobStatusLabel, numberValue, pipelineStatusLabel, recordValue, textValue } from '../../utils/display';

function todayDateValue() {
  return new Date().toISOString().slice(0, 10);
}

function percentValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `${parsed.toFixed(digits)}%` : '-';
}

function HistoricalLinkageExplanationBlock({
  label,
  explanation,
  factors = [],
}: {
  label: string;
  explanation?: HistoricalScoringCalculationExplanation;
  factors?: Array<Record<string, unknown>>;
}) {
  if (!explanation) return null;
  const missing = explanation.missing_components ?? [];
  const proxies = explanation.proxy_factor_ids ?? [];
  const rules = explanation.rule_checks ?? [];
  const evidence = explanation.evidence_refs ?? [];
  const sourceQuality = explanation.source_quality ?? {};
  const sourceIds = Array.isArray(sourceQuality.source_ids) ? sourceQuality.source_ids.map(String) : [];
  return (
    <div className='historical-linkage-explanation-block'>
      <div className='historical-linkage-explanation-title'>
        <strong>{label}</strong>
        <span>{textValue(explanation.score_version, '规则未标注')}</span>
      </div>
      {explanation.formula && <p><b>计算式：</b>{explanation.formula}</p>}
      {explanation.methodology && <p><b>方法：</b>{explanation.methodology}</p>}
      {factors.length > 0 && (
        <div className='historical-linkage-factor-table'>
          {factors.map((factor, index) => {
            const factorEvidence = Array.isArray(factor.evidence) ? factor.evidence as Array<Record<string, unknown>> : [];
            return (
              <div className='historical-linkage-factor-row' key={`${label}-${String(factor.factor_id ?? index)}`}>
                <span>{textValue(factor.label, textValue(factor.factor_id, `因子 ${index + 1}`))}</span>
                <span>分 {numberValue(factor.score, 2)}</span>
                <span>权重 {numberValue(factor.weight, 3)}</span>
                <span>贡献 {numberValue(factor.contribution, 2)}</span>
                <span className={factor.missing ? 'historical-linkage-missing' : ''}>{factor.missing ? '缺失' : textValue(factor.source_field, '已提供')}</span>
                {factorEvidence.length > 0 && (
                  <small>{factorEvidence.slice(0, 2).map((item) => textValue(item.source_id ?? item.type, '证据')).join('、')}</small>
                )}
              </div>
            );
          })}
        </div>
      )}
      {rules.length > 0 && (
        <div className='historical-linkage-rule-list'>
          <b>规则判定：</b>
          {rules.slice(0, 8).map((rule, index) => (
            <span key={`${label}-rule-${String(rule.rule_id ?? index)}`} className={rule.status === 'hit' ? 'is-hit' : ''}>
              {textValue(rule.label, textValue(rule.rule_id, `规则 ${index + 1}`))} · {textValue(rule.status, '未判定')} · {textValue(rule.threshold, '')}
            </span>
          ))}
        </div>
      )}
      <div className='historical-linkage-explanation-meta'>
        {missing.length > 0 && <span className='historical-linkage-missing'>缺失：{missing.join('、')}</span>}
        {proxies.length > 0 && <span>代理因子：{proxies.join('、')}</span>}
        {sourceIds.length > 0 && <span>来源：{sourceIds.slice(0, 6).join('、')}</span>}
        <span>证据 {evidence.length} 条</span>
      </div>
      {explanation.disclaimer && <small className='historical-linkage-disclaimer'>{explanation.disclaimer}</small>}
    </div>
  );
}


function historyQualityLabel(status: string) {
  if (status === 'passed') return '\u6b63\u5e38';
  if (status === 'degraded') return '\u964d\u7ea7';
  if (status === 'failed') return '\u5f02\u5e38';
  return status || '-';
}

const pipelineTaskLabels: Record<string, string> = {
  domain_object_identity_initialize: '标准对象身份初始化',
  domain_object_profile_build: '标准对象画像构建',
  domain_object_graph_complete: '新闻匹配网络发布与索引',
  source_audit_fast: '\u6765\u6e90\u5feb\u901f\u5ba1\u8ba1',
  stock_basic_update: '\u80a1\u7968\u57fa\u7840\u4fe1\u606f',
  market_universe_daily_update: '\u5e02\u573a\u5b87\u5b99\u65e5\u66f4\u65b0',
  market_universe_quality_scan: '\u5e02\u573a\u5b87\u5b99\u8d28\u91cf\u626b\u63cf',
  market_breadth_formal_update: '\u5e02\u573a\u5bbd\u5ea6\uff08\u6b63\u5f0f\u5199\u5165\uff09',
  market_breadth_update: '\u5e02\u573a\u5bbd\u5ea6',
  news_policy_update: '\u65b0\u95fb\u653f\u7b56',
  datahubco_news_import: 'Datahubco 新闻历史导入',
  datahubco_news_daily_update: '多来源增量新闻',
  news_deterministic_linkage_update: '新闻规则关联',
  standard_news_daily_update: '新闻标准对象处理',
  stock_daily_update: '\u4e2a\u80a1\u65e5\u884c\u60c5',
  stock_fact_update: '个股评分源事实',
  financial_update: '\u8d22\u52a1\u6570\u636e',
  market_snapshot_update: '\u5e02\u573a\u5feb\u7167',
  market_environment_inputs_backfill: '市场环境输入回填',
  market_environment_update: '\u5e02\u573a\u73af\u5883\u8bc4\u5206',
  overseas_fact_update: '海外事实更新',
  overseas_fact_metrics_update: '海外事实派生指标',
  overseas_fact_context_linkage_update: '海外领域上下文',
  theme_score_snapshot_update: '\u9898\u6750\u8bc4\u5206\u5feb\u7167',
  materialize_theme_score_history: '题材评分历史暖机',
  theme_stage_snapshot_update: '题材阶段快照',
  chain_opportunity_snapshot_update: '\u4ea7\u4e1a\u94fe\u673a\u4f1a\u8bc4\u5206',
  trade_signal_snapshot_update: '动作信号快照',
  historical_signal_replay: '历史信号回放',
  quality_summary: '\u7edf\u4e00\u8d28\u91cf\u6458\u8981',
  quality_gap_review: '缺口复核',
  daily_brief_update: '每日投研简报',
};

function pipelineTaskLabel(taskName: string) {
  return pipelineTaskLabels[taskName] || taskName;
}

const pipelineDetailLabels: Record<string, string> = {
  status: '状态',
  quality_status: '质量状态',
  quality_state: '质量状态',
  error_code: '错误代码',
  error: '错误说明',
  error_message: '错误说明',
  message: '说明',
  target_date: '目标日',
  trade_date: '交易日',
  source_id: '数据源',
  source: '来源',
  row_count: '数据行数',
  rows_written: '写入行数',
  processed_count: '已处理',
  total_count: '总数',
  success_count: '成功数',
  succeeded_count: '成功数',
  failed_count: '失败数',
  partial_count: '部分数',
  missing_count: '缺失数',
  coverage_pct: '覆盖率',
  candidate_count: '候选数',
  stock_count: '个股数',
  alpha_stock_count: 'Alpha 个股数',
  alpha_stock_snapshot_count: 'Alpha 快照数',
  trade_signal_count: '动作信号数',
  quality_score: '质量分',
};

const pipelineDetailArrayLabels: Record<string, string> = {
  missing_items: '缺失项',
  missing_fields: '缺失字段',
  errors: '错误明细',
  warnings: '警告',
  quality_flags: '质量标记',
  failed_items: '失败项',
  blocked_reasons: '阻断原因',
  unresolved_items: '未解决项',
  input_diagnostics: '输入诊断',
};

function pipelineDetailValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (typeof value === 'number') return Number.isFinite(value) ? value.toLocaleString() : String(value);
  return String(value);
}

function PipelineStageDetail({ taskResult }: { taskResult: Record<string, unknown> | null }) {
  const scalarEntries = taskResult
    ? Object.entries(taskResult)
      .filter(([key, value]) => key !== 'status' && typeof value !== 'object' && value !== null)
      .slice(0, 24)
    : [];
  const arrayEntries = taskResult
    ? Object.entries(taskResult)
      .filter(([key, value]) => Array.isArray(value) && value.length > 0 && key in pipelineDetailArrayLabels)
      .slice(0, 8)
    : [];
  const hasDetails = Boolean(taskResult && (scalarEntries.length > 0 || arrayEntries.length > 0));

  return (
    <div className='pipeline-stage-detail-body'>
      {!taskResult && <small className='muted'>该阶段尚未返回任务结果。</small>}
      {taskResult && !hasDetails && <small className='muted'>该阶段已返回状态，但没有更多可展示的明细。</small>}
      {scalarEntries.length > 0 && (
        <div className='pipeline-stage-detail-grid'>
          {scalarEntries.map(([key, value]) => (
            <div className='pipeline-stage-detail-field' key={key}>
              <small>{pipelineDetailLabels[key] || key}</small>
              <strong>{pipelineDetailValue(value)}</strong>
            </div>
          ))}
        </div>
      )}
      {arrayEntries.map(([key, value]) => (
        <div className='pipeline-stage-detail-list' key={key}>
          <strong>{pipelineDetailArrayLabels[key]}</strong>
          <div>
            {(value as unknown[]).slice(0, 20).map((item, index) => (
              <span key={`${key}-${index}`}>
                {typeof item === 'object' && item !== null ? JSON.stringify(item) : pipelineDetailValue(item)}
              </span>
            ))}
            {(value as unknown[]).length > 20 && <span>另有 {(value as unknown[]).length - 20} 项未展开</span>}
          </div>
        </div>
      ))}
    </div>
  );
}

function readPipelineProgress(run: PipelineRun | null) {
  if (!run) return null;
  const raw = run.summary?.pipeline_progress;
  if (!raw || typeof raw !== 'object') return null;
  const progress = raw as Record<string, unknown>;
  return {
    status: textValue(progress.status, run.status),
    totalTasks: Number(progress.total_tasks) || run.task_names.length,
    completedCount: Number(progress.completed_count) || 0,
    completedTasks: Array.isArray(progress.completed_tasks)
      ? progress.completed_tasks.map((item) => String(item))
      : [],
    currentTask: typeof progress.current_task === 'string' ? progress.current_task : '',
    currentStartedAt: typeof progress.current_started_at === 'string' ? progress.current_started_at : null,
    updatedAt: typeof progress.updated_at === 'string' ? progress.updated_at : null,
    errorMessage: typeof progress.error_message === 'string' ? progress.error_message : '',
  };
}

function PipelineProgressPanel({ run, financialJob, financialCoverage, onRetry, retryBusy, onRepairAction }: { run: PipelineRun | null; financialJob?: CoverageGapJob | null; financialCoverage?: FinancialCoverageSummary | null; onRetry?: () => void; retryBusy?: boolean; onRepairAction?: (actionId: string) => void }) {
  if (!run) {
    return (
      <div className='pipeline-progress-empty'>
        <Activity size={15} />
        <span>{'\u70b9\u51fb\u201c\u5f00\u59cb\u4e00\u8f6e\u5168\u5e02\u573a\u66f4\u65b0\u201d\u540e\uff0c\u8fd9\u91cc\u4f1a\u663e\u793a\u5f53\u524d\u9636\u6bb5\u548c\u5b8c\u6210\u8fdb\u5ea6\u3002'}</span>
      </div>
    );
  }

  const progress = readPipelineProgress(run);
  const totalTasks = progress?.totalTasks || run.task_names.length;
  const isTerminal = !['queued', 'running'].includes(run.status);
  const repairSourceId = textValue(run.config?.repair_of_run_id, '');
  const repairActionId = textValue(run.config?.repair_action_id, '');
  const repairAttempt = Number(run.config?.repair_attempt ?? 0);
  const repairOutcome = recordValue(run.summary?.repair_outcome);
  const repairOutcomeStatus = textValue(repairOutcome?.status, isTerminal ? 'unknown' : 'running');
  const repairOutcomeLabel = repairOutcomeStatus === 'resolved'
    ? '已解决'
    : repairOutcomeStatus === 'partial'
      ? '仍部分完成'
      : repairOutcomeStatus === 'blocked'
        ? '再次阻断'
        : isTerminal ? '待复核' : '执行中';
  const repairResolvedCauses = Array.isArray(repairOutcome?.resolved_root_cause_codes)
    ? repairOutcome.resolved_root_cause_codes.map(String)
    : [];
  const repairRemainingCauses = Array.isArray(repairOutcome?.remaining_root_cause_codes)
    ? repairOutcome.remaining_root_cause_codes.map(String)
    : [];
  const completedCount = progress
    ? Math.min(totalTasks, progress.completedCount)
    : isTerminal ? totalTasks : 0;
  const percent = totalTasks > 0 ? Math.round((completedCount / totalTasks) * 100) : 0;
  const completedTasks = new Set(progress?.completedTasks ?? []);
  const currentTask = progress?.currentTask ?? '';
  const financialTotal = Number(financialJob?.total_count ?? 0);
  const financialProcessed = Math.min(financialTotal, Math.max(0, Number(financialJob?.processed_count ?? 0)));
  const financialPercent = financialTotal > 0 ? Math.round((financialProcessed / financialTotal) * 100) : 0;
  const financialSummary = financialJob?.summary ?? {};
  const financialMode = textValue(run.config?.financial_mode, 'full_gap_refill');
  const financialModeLabel = financialMode === 'daily_incremental'
    ? '日常增量：最新到期报告期，最多 500 只股票'
    : '全量补齐：按报告期范围处理历史缺口';
  const financialScope = financialJob?.scope ?? {};
  const financialRange = financialScope.start_period || financialScope.end_period
    ? `${textValue(financialScope.start_period, '-')} ~ ${textValue(financialScope.end_period, '-')}`
    : '待解析';
  const financialHeartbeat = typeof financialSummary.progress_updated_at === 'string'
    ? financialSummary.progress_updated_at
    : null;
  const financialCurrentPeriod = typeof financialSummary.current_period === 'string'
    ? financialSummary.current_period
    : typeof financialScope.end_period === 'string'
      ? financialScope.end_period
      : null;
  const showFinancialProgress = Boolean(
    financialJob && (currentTask === 'financial_update' || ['queued', 'running'].includes(financialJob.status)),
  );
  const isAnalysisSnapshot = run.config?.profile === 'analysis_snapshot';
  const isDailyCloseout = run.config?.profile === 'daily_closeout';
  const analysisScopeGate = run.summary?.analysis_scope_gate && typeof run.summary.analysis_scope_gate === 'object'
    ? run.summary.analysis_scope_gate as Record<string, unknown>
    : null;
  const analysisResult = run.summary?.theme_score_snapshot_update;
  const analysisSummary = analysisResult && typeof analysisResult === 'object'
    ? analysisResult as Record<string, unknown>
    : null;
  const signalResult = run.summary?.trade_signal_snapshot_update;
  const signalSummary = signalResult && typeof signalResult === 'object'
    ? signalResult as Record<string, unknown>
    : null;
  const actionLabelCounts = signalSummary?.action_label_counts && typeof signalSummary.action_label_counts === 'object'
    ? Object.entries(signalSummary.action_label_counts as Record<string, unknown>)
      .map(([label, count]) => `${label} ${Number(count || 0).toLocaleString()}`)
    : [];
  const analysisRows = Array.isArray(analysisSummary?.results)
    ? analysisSummary.results.filter((item): item is Record<string, unknown> => Boolean(recordValue(item)))
    : [];
  const replayResult = run.summary?.historical_signal_replay;
  const replaySummary = replayResult && typeof replayResult === 'object'
    ? replayResult as Record<string, unknown>
    : null;
  const replayRows = Array.isArray(replaySummary?.results)
    ? replaySummary.results.map(recordValue).filter((row): row is Record<string, unknown> => Boolean(row))
    : [];
  const closeoutGate = isDailyCloseout && run.summary?.closeout_gate && typeof run.summary.closeout_gate === 'object'
    ? run.summary.closeout_gate as Record<string, unknown>
    : null;
  const closeoutStages = recordValue(closeoutGate?.stages);
  const closeoutInput = recordValue(closeoutGate?.core_input);
  const closeoutChoiceSector = recordValue(closeoutInput?.choice_sector);
  const closeoutChoiceStatus = textValue(closeoutChoiceSector?.status, 'pending');
  const closeoutChoiceStatusLabel = closeoutChoiceStatus === 'ready'
    ? '就绪'
    : closeoutChoiceStatus === 'partial'
      ? '部分'
      : closeoutChoiceStatus === 'blocked'
        ? '阻断'
        : '待完成';
  const closeoutGapReview = recordValue(run.summary?.quality_gap_review);
  const closeoutGapScope = textValue(closeoutGapReview?.quality_scope, 'full_quality');
  const closeoutHistoricalIgnoredCount = Array.isArray(closeoutGapReview?.historical_quality_ignored_tables)
    ? closeoutGapReview.historical_quality_ignored_tables.length
    : 0;
  const closeoutStatus = textValue(closeoutGate?.status, 'pending');
  const closeoutStatusLabel = closeoutStatus === 'passed' ? '通过' : closeoutStatus === 'partial' ? '部分通过' : closeoutStatus === 'blocked' ? '阻断' : closeoutStatus === 'not_applicable' ? '不适用' : '待完成';
  const closeoutRootCauses = Array.isArray(closeoutGate?.root_causes)
    ? closeoutGate.root_causes.map(recordValue).filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
  const closeoutRepairActions = Array.isArray(closeoutGate?.repair_actions)
    ? closeoutGate.repair_actions.map(recordValue).filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
  const closeoutAutomaticRetries = [
    { label: '宇宙更新', retry: recordValue(recordValue(run.summary?.market_universe_daily_update)?.automatic_retry) },
    { label: '财务更新', retry: recordValue(recordValue(run.summary?.financial_update)?.automatic_retry) },
  ].filter((item): item is { label: string; retry: Record<string, unknown> } => Boolean(item.retry?.enabled));
  const automaticRetrySkipLabel = (retry: Record<string, unknown>) => {
    const reason = textValue(retry.skipped_reason, '');
    if (reason === 'known_exception_or_reported_incomplete') {
      return '本轮未触发自动重试：已知例外或字段不完整';
    }
    if (reason === 'historical_source_no_observation') {
      return '本轮未触发自动重试：历史目标日没有源端观测';
    }
    return reason || '本轮未触发自动重试';
  };
  const supportedCloseoutRepairActions = new Set([
    'retry_market_universe',
    'retry_news_for_target_date',
    'retry_news_source',
    'retry_financial_symbols',
    'retry_stock_fact',
    'backfill_market_environment_inputs',
    'materialize_theme_score_history',
    'retry_theme_score_snapshot',
    'retry_chain_opportunity_snapshot',
    'retry_trade_signal_snapshot',
    'retry_daily_brief',
  ]);
  const closeoutRepairActionLabels: Record<string, string> = {
    retry_market_universe: '重试市场宇宙',
    retry_news_for_target_date: '重试目标日资讯',
    retry_news_source: '重试资讯源',
    retry_financial_symbols: '重试财务数据',
    retry_stock_fact: '补齐个股评分源事实',
    backfill_market_environment_inputs: '回填市场环境输入',
    materialize_theme_score_history: '题材评分历史暖机',
    retry_theme_score_snapshot: '重试题材评分快照',
    retry_chain_opportunity_snapshot: '重试产业链机会评分',
    retry_trade_signal_snapshot: '重试动作信号快照',
    retry_daily_brief: '重试每日投研简报',
  };
  const closeoutRootCauseActionIds = closeoutRootCauses
    .map((cause) => textValue(cause.action_id, ''))
    .filter((actionId) => supportedCloseoutRepairActions.has(actionId));
  const visibleCloseoutRepairActions = [
    ...closeoutRepairActions,
    ...closeoutRootCauseActionIds
      .filter((actionId) => !closeoutRepairActions.some((action) => textValue(action.action_id, '') === actionId))
      .map((actionId) => ({ action_id: actionId })),
  ].sort((left, right) => {
    const leftId = textValue(left.action_id, '');
    const rightId = textValue(right.action_id, '');
    return Number(rightId === 'materialize_theme_score_history') - Number(leftId === 'materialize_theme_score_history');
  });
  const closeoutGroupLabel = (taskName: string, index: number) => {
    if (!isDailyCloseout) return null;
    if (index === 0) return '全市场数据更新';
    if (taskName === 'quality_gap_review') return '缺口复核';
    if (taskName === 'market_environment_update') return '每日分析快照';
    if (taskName === 'daily_brief_update') return '每日投研简报';
    return null;
  };

  return (
    <div className='pipeline-progress-panel'>
      <div className='pipeline-progress-head'>
        <div>
          <strong>{'\u672c\u8f6e\u4efb\u52a1\u8fdb\u5ea6'}</strong>
          <small className='muted'>
            {run.run_id.slice(0, 8)} · {progress?.updatedAt ? historyDate(progress.updatedAt) : historyDate(run.requested_at)}
          </small>
        </div>
        <span className={'job-state job-state-' + run.status}>{pipelineStatusLabel(run.status)}</span>
      </div>
      <div className='pipeline-progress-summary'>
        <strong>{percent}%</strong>
        <span>{'\u5df2\u5b8c\u6210'} {completedCount} / {totalTasks} {'\u4e2a\u9636\u6bb5'}</span>
        <span className='pipeline-current-stage'>
          {currentTask ? '\u5f53\u524d\uff1a' + pipelineTaskLabel(currentTask) : isTerminal ? '\u5f53\u524d\uff1a\u672c\u8f6e\u5df2\u7ed3\u675f' : '\u5f53\u524d\uff1a\u7b49\u5f85\u6267\u884c'}
        </span>
      </div>
      <div className='pipeline-progress-track' aria-label='pipeline progress'>
        <span style={{ width: `${percent}%` }} />
      </div>
      {repairSourceId && (
        <div className='pipeline-repair-trace'>
          <div>
            <strong>定向修复任务</strong>
            <small>
              原任务 {repairSourceId.slice(0, 8)} · 动作 {repairActionId || '-'}
              {repairAttempt > 0 ? ` · 第 ${repairAttempt} 次` : ''}
            </small>
          </div>
          <span className={'repair-outcome repair-outcome-' + repairOutcomeStatus}>{repairOutcomeLabel}</span>
          {repairOutcome && isTerminal && (repairResolvedCauses.length > 0 || repairRemainingCauses.length > 0) && (
            <small className='pipeline-repair-diff'>
              {repairResolvedCauses.length > 0 ? `已清除：${repairResolvedCauses.join('、')}` : '未清除原根因'}
              {repairRemainingCauses.length > 0 ? `；仍存在：${repairRemainingCauses.join('、')}` : '；当前未发现新的根因'}
            </small>
          )}
        </div>
      )}
      {isDailyCloseout && closeoutGate && (
        <details className='pipeline-subtask-progress pipeline-closeout-summary' open={isTerminal}>
          <summary className='pipeline-subtask-head'>
            <span className='pipeline-closeout-title'>
              <strong>每日闭环验收</strong>
              <small>一条任务记录串联数据更新、缺口复核、分析快照和简报读取</small>
            </span>
            <span>{closeoutStatusLabel}</span>
          </summary>
          <div className='pipeline-subtask-meta'>
            <span>目标日 {textValue(run.config?.universe_as_of_date, '后端解析中')}</span>
            <span>数据更新 {textValue(closeoutStages?.data_refresh, '-')}</span>
            <span>缺口复核 {textValue(closeoutStages?.gap_review, '-')}</span>
            <span>分析快照 {textValue(closeoutStages?.analysis_snapshot, '-')}</span>
            <span>每日简报 {textValue(closeoutStages?.daily_brief, '-')}</span>
            {financialCoverage && (
              <span>
                财务有效覆盖 {typeof financialCoverage.effective_coverage_pct === 'number'
                  ? `${financialCoverage.effective_coverage_pct.toFixed(2)}%`
                  : '-'}
                {' · 边界单元 '}{financialCoverage.confirmed_exception_cell_count.toLocaleString()}
                {' · 未解决 '}{financialCoverage.unresolved_gap_count.toLocaleString()}
              </span>
            )}
            {closeoutChoiceSector && (
              <span>
                Choice 板块源 {closeoutChoiceStatusLabel}
                {'（成员 '}{pipelineStatusLabel(textValue(closeoutChoiceSector.membership_status, '-'))}
                {' · canonical '}{pipelineStatusLabel(textValue(closeoutChoiceSector.canonical_status, '-'))}{'）'}
              </span>
            )}
          </div>
          {closeoutGapReview && (
            <small className='quality-domain-gap'>
              缺口复核范围：{closeoutGapScope === 'target_date_operational' ? '目标日核心输入' : '全库质量审计'}
              {closeoutGapScope === 'target_date_operational' && closeoutHistoricalIgnoredCount > 0
                ? `；${closeoutHistoricalIgnoredCount} 类历史质量仅作审计证据，不阻断当天闭环`
                : ''}
            </small>
          )}
          {Array.isArray(closeoutGate.blocking_reasons) && closeoutGate.blocking_reasons.length > 0 && (
            <small className='quality-domain-gap'>阻断：{closeoutGate.blocking_reasons.map(String).join('、')}</small>
          )}
          {Array.isArray(closeoutGate.attention_items) && closeoutGate.attention_items.length > 0 && (
            <small className='quality-domain-gap'>需关注：{closeoutGate.attention_items.map(String).join('、')}</small>
          )}
          {closeoutInput?.status === 'not_applicable' && (
            <small className='quality-domain-gap'>核心输入：{textValue(closeoutInput.error, '目标日不适用，未执行后续闭环。')}</small>
          )}
          {closeoutInput && !['ready', 'not_applicable'].includes(String(closeoutInput.status)) && (
            <small className='quality-domain-gap'>核心输入阻断：目标日 {textValue(closeoutInput.target_date, '-')} · {textValue(closeoutInput.error, textValue(closeoutInput.error_code, '市场宇宙未就绪'))}</small>
          )}
          {closeoutAutomaticRetries.map(({ label, retry }) => (
            <small className='quality-domain-gap' key={`automatic-retry-${label}`}>
              自动重试 · {label}：{retry.attempted === true
                ? `已执行 ${numberValue(retry.rounds, 0)} 次，${textValue(retry.before_status, '-')} → ${textValue(retry.after_status, '-')}`
                : automaticRetrySkipLabel(retry)}
            </small>
          ))}
          {closeoutRootCauses.length > 0 && (
            <div className='pipeline-closeout-diagnostics'>
              <strong>根因与处理建议</strong>
              <div className='pipeline-analysis-detail-list'>
                {closeoutRootCauses.map((cause, index) => (
                  <div className='pipeline-analysis-stock-row' key={`${textValue(cause.code, 'cause')}-${index}`}>
                    <span>
                      <strong>{textValue(cause.code, '未命名根因')}</strong>
                      <small>{textValue(cause.message, '-')}</small>
                    </span>
                    <em>{Array.isArray(cause.affected_tasks) ? cause.affected_tasks.map(String).join('、') : '单一阶段'}</em>
                    <span className={'coverage-status coverage-status-' + (cause.retryable ? 'pending' : 'failed')}>
                      {cause.retryable ? '可重试' : '需判断'}
                    </span>
                  </div>
                ))}
              </div>
              {visibleCloseoutRepairActions.length > 0 && (
                <div className='pipeline-closeout-actions'>
                  {visibleCloseoutRepairActions.some((action) => textValue(action.action_id, '') === 'materialize_theme_score_history') && (
                    <small className='pipeline-closeout-action-hint'>
                      题材评分历史暖机：自动补齐目标日前 5 个开市日及目标日的历史评分，然后重算阶段、产业链机会和动作信号。
                    </small>
                  )}
                  {visibleCloseoutRepairActions.map((action) => {
                    const actionId = textValue(action.action_id, '');
                    const supported = supportedCloseoutRepairActions.has(actionId);
                    return (
                      <button
                        type='button'
                        className={actionId === 'materialize_theme_score_history' ? 'primary-action' : 'quiet-button'}
                        key={actionId}
                        disabled={!supported || !onRepairAction || !isTerminal}
                        title={supported ? '按原目标日和原作用域启动定向修复' : '该动作仍需专用历史补齐执行器'}
                        onClick={() => onRepairAction?.(actionId)}
                      >
                        {supported ? `执行 ${closeoutRepairActionLabels[actionId] || actionId}` : `${actionId}（待接入）`}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </details>
      )}
      {showFinancialProgress && financialJob && (
        <div className='pipeline-subtask-progress'>
          <div className='pipeline-subtask-head'>
            <small className='muted'>{financialModeLabel}；报告期 {financialRange}</small>
            <strong>财务补齐子任务</strong>
            <span>{financialPercent}% · {financialProcessed.toLocaleString()} / {financialTotal.toLocaleString()} 个报告期</span>
          </div>
          <div className='pipeline-progress-track pipeline-subtask-track' aria-label='financial refill progress'>
            <span style={{ width: `${financialPercent}%` }} />
          </div>
          <div className='pipeline-subtask-meta'>
            <span>成功 {Number(financialJob.success_count ?? 0).toLocaleString()}</span>
            <span>失败 {Number(financialJob.failed_count ?? 0).toLocaleString()}</span>
            <span>已写入 {Number(financialJob.rows_written ?? 0).toLocaleString()} 条</span>
            {financialCurrentPeriod && <span>当前 {financialCurrentPeriod}</span>}
            <span>最近心跳 {financialHeartbeat ? historyDate(financialHeartbeat) : '等待首个进度回写'}</span>
          </div>
        </div>
      )}
      {(isAnalysisSnapshot || isDailyCloseout) && analysisSummary && (
        <div className='pipeline-subtask-progress'>
          {analysisScopeGate && analysisScopeGate.status !== 'ready' && (
            <div className='pipeline-warning'>
              <strong>分析快照未获得严格作用域</strong>
              <span>{textValue(analysisScopeGate.error, textValue(analysisScopeGate.error_code, '请先完成对应交易日的严格宇宙快照。'))}</span>
            </div>
          )}
          <div className='pipeline-subtask-head'>
            <small className='muted'>当前领域 {textValue(run.config?.theme_domain_ids, '-')} / 题材与个股 Alpha 快照</small>
            <strong>分析快照结果</strong>
            <span>题材 {Number(analysisSummary.succeeded_count ?? 0).toLocaleString()} / {Number(analysisSummary.candidate_count ?? 0).toLocaleString()}
              {' · '}个股快照 {Number(analysisSummary.stock_snapshot_count ?? 0).toLocaleString()}
              {' · '}Alpha 快照 {Number(analysisSummary.alpha_stock_snapshot_count ?? 0).toLocaleString()}
              {' · '}动作信号 {Number(signalSummary?.trade_signal_snapshot_count ?? 0).toLocaleString()}
            </span>
          </div>
          <div className='pipeline-subtask-meta'>
            <span>题材失败 {Number(analysisSummary.failed_count ?? 0).toLocaleString()}</span>
            <span>个股证据部分失败 {Number(analysisSummary.stock_snapshot_partial_count ?? 0).toLocaleString()}</span>
            <span>动作信号任务 {signalSummary ? pipelineStatusLabel(textValue(signalSummary.status, 'pending')) : '等待执行'}</span>
            {actionLabelCounts.length > 0 && <span>动作分布 {actionLabelCounts.join(' · ')}</span>}
            <span>动作信号部分 {Number(signalSummary?.trade_signal_snapshot_partial_count ?? 0).toLocaleString()}</span>
            <span>动作信号失败 {Number(signalSummary?.trade_signal_snapshot_failed_count ?? 0).toLocaleString()}</span>
            <span>作用域 {textValue(run.config?.analysis_universe_snapshot_id, '未指定（scope_missing）')}</span>
          </div>
          {analysisRows.length > 0 && (
            <div className='pipeline-analysis-detail-list'>
              {analysisRows.map((item, index) => {
                const themeId = textValue(item.theme_id, `theme-${index + 1}`);
                const themeName = textValue(item.theme_name, themeId);
                const themeStatus = textValue(item.status, 'unknown');
                const alphaRows = Array.isArray(item.alpha_stock_results)
                  ? item.alpha_stock_results.map(recordValue).filter((row): row is Record<string, unknown> => Boolean(row))
                  : [];
                const stockRows = alphaRows.length > 0
                  ? alphaRows
                  : Array.isArray(item.stock_results)
                    ? item.stock_results.map(recordValue).filter((row): row is Record<string, unknown> => Boolean(row))
                    : [];
                const stockRowsLabel = alphaRows.length > 0 ? '个股 Alpha' : '个股评分';
                const themeStatusClass = themeStatus === 'succeeded'
                  ? 'passed'
                  : ['failed', 'degraded', 'partial'].includes(themeStatus)
                    ? 'failed'
                    : 'pending';
                return (
                  <details className='pipeline-analysis-detail' key={`${themeId}-${index}`} open={index === 0}>
                    <summary>
                      <span>
                        <strong>{themeName}</strong>
                        <small>{themeId}</small>
                      </span>
                      <em>{numberValue(item.total_score, 2)} 分</em>
                      <span className={'coverage-status coverage-status-' + themeStatusClass}>{pipelineStatusLabel(themeStatus)}</span>
                    </summary>
                    <div className='pipeline-analysis-detail-meta'>
                      <span>题材评分 {numberValue(item.total_score, 2)}</span>
                      <span>关联个股 {numberValue(item.stock_count, 0)}</span>
                      <span>个股成功 {numberValue(item.stock_succeeded_count, 0)}</span>
                      <span>个股失败 {numberValue(item.stock_failed_count, 0)}</span>
                      <span>Alpha 成功 {numberValue(item.alpha_stock_succeeded_count, 0)}</span>
                      <span>Alpha 部分 {numberValue(item.alpha_stock_partial_count, 0)}</span>
                      <span>Alpha 失败 {numberValue(item.alpha_stock_failed_count, 0)}</span>
                      <span>执行性成功 {numberValue(item.trade_signal_succeeded_count, 0)}</span>
                      <span>执行性部分 {numberValue(item.trade_signal_partial_count, 0)}</span>
                      <span>执行性失败 {numberValue(item.trade_signal_failed_count, 0)}</span>
                    </div>
                    {stockRows.length > 0 ? (
                      <div className='pipeline-analysis-stock-list'>
                        <small className='pipeline-analysis-stock-list-title'>{stockRowsLabel}明细</small>
                        {stockRows.map((stock, stockIndex) => {
                          const stockStatus = textValue(stock.status, 'unknown');
                          const stockQualityStatus = textValue(stock.quality_status, stockStatus);
                          const stockStatusClass = stockStatus === 'succeeded'
                            ? 'passed'
                            : ['failed', 'partial', 'degraded'].includes(stockStatus)
                              ? 'failed'
                              : 'pending';
                          const stockStatusLabel = stockQualityStatus === 'usable_with_proxy'
                            ? '代理可用'
                            : pipelineStatusLabel(stockStatus);
                          const factorRows = Array.isArray(stock.factor_details)
                            ? stock.factor_details.map(recordValue).filter((row): row is Record<string, unknown> => Boolean(row))
                            : [];
                          const missingItems = Array.isArray(stock.missing_items) ? stock.missing_items.map(String) : [];
                          const proxyFactors = Array.isArray(stock.proxy_factor_ids) ? stock.proxy_factor_ids.map(String) : [];
                          return (
                            <details className='pipeline-analysis-stock-detail' key={`${themeId}-${textValue(stock.stock_code, String(stockIndex))}`}>
                              <summary className='pipeline-analysis-stock-row'>
                                <span>
                                  <strong>{textValue(stock.stock_name, textValue(stock.stock_code, '-'))}</strong>
                                  <small>{textValue(stock.stock_code, '-')}</small>
                                </span>
                                <em>{numberValue(stock.total_score, 2)} 分</em>
                                <span className={'coverage-status coverage-status-' + stockStatusClass}>{stockStatusLabel}</span>
                              </summary>
                              <div className='pipeline-analysis-stock-detail-body'>
                                <div className='pipeline-analysis-stock-meta'>
                                  <span>质量 {stockQualityStatus}</span>
                                  <span>事实日期 {textValue(stock.fact_trade_date, '-')}</span>
                                  {missingItems.length > 0 && <span>缺失 {missingItems.join('、')}</span>}
                                  {proxyFactors.length > 0 && <span>代理 {proxyFactors.join('、')}</span>}
                                </div>
                                {factorRows.length > 0 ? (
                                  <div className='pipeline-analysis-factor-list'>
                                    {factorRows.map((factor, factorIndex) => (
                                      <div className='pipeline-analysis-factor-row' key={`${textValue(factor.factor_id, String(factorIndex))}`}>
                                        <span>
                                          <strong>{textValue(factor.label, textValue(factor.factor_id, '-'))}</strong>
                                          <small>{textValue(factor.source_field, '-')}</small>
                                        </span>
                                        <em>{numberValue(factor.score, 2)} 分</em>
                                        <small>{factor.missing ? '缺失' : '已纳入'}</small>
                                      </div>
                                    ))}
                                  </div>
                                ) : (
                                  <small className='muted'>当前任务没有返回因子级 Alpha 明细。</small>
                                )}
                              </div>
                            </details>
                          );
                        })}
                      </div>
                    ) : (
                      <small className='muted'>本题材没有返回可展示的个股评分明细。</small>
                    )}
                  </details>
                );
              })}
            </div>
          )}
        </div>
      )}
      {run.config?.profile === 'historical_replay' && replaySummary && (
        <div className='pipeline-subtask-progress'>
          <div className='pipeline-subtask-head'>
            <small className='muted'>
              {textValue(replaySummary.start_date, '-')}
              {' ~ '}
              {textValue(replaySummary.end_date, '-')}
              {' / 来源：已保存的历史动作信号'}
            </small>
            <strong>逐日回放结果</strong>
            <span>
              信号 {numberValue(replaySummary.signal_snapshot_count, 0)}
              {' · '}成功日期 {numberValue(replaySummary.succeeded_date_count, 0)}
              {' · '}部分日期 {numberValue(replaySummary.partial_date_count, 0)}
              {' · '}缺失日期 {numberValue(replaySummary.blocked_date_count, 0)}
            </span>
          </div>
          {replayRows.length > 0 && (
            <div className='pipeline-analysis-detail-list'>
              {replayRows.slice(0, 30).map((row, index) => {
                const rowStatus = textValue(row.status, 'unknown');
                const rowClass = rowStatus === 'succeeded' ? 'passed' : rowStatus === 'blocked' ? 'failed' : 'pending';
                return (
                  <div className='pipeline-analysis-stock-row' key={`${textValue(row.replay_date, String(index))}-${textValue(row.domain_id, String(index))}`}>
                    <span>
                      <strong>{textValue(row.replay_date, '-')}</strong>
                      <small>{textValue(row.domain_id, '-')}</small>
                    </span>
                    <em>{numberValue(row.signal_count, 0)} 个信号 / {numberValue(row.settled_count, 0)} 个已结算</em>
                    <span className={'coverage-status coverage-status-' + rowClass}>{pipelineStatusLabel(rowStatus)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
      <div className='pipeline-stage-list'>
        {run.task_names.map((taskName, index) => {
          const result = run.summary?.[taskName];
          const taskResult = result && typeof result === 'object' ? result as Record<string, unknown> : null;
          const taskResultStatus = typeof taskResult?.status === 'string' ? taskResult.status : '';
          const done = completedTasks.has(taskName) || (!progress && isTerminal);
          const current = !done && currentTask === taskName && run.status === 'running';
          const failed = taskResultStatus === 'failed' || taskResultStatus === 'degraded' || taskResultStatus === 'partial';
          const stepClass = failed ? 'failed' : current ? 'current' : done ? 'done' : 'pending';
          return (
            <React.Fragment key={taskName}>
              {closeoutGroupLabel(taskName, index) && (
                <div className='pipeline-stage-group'>
                  <span className='pipeline-stage-group-line' />
                  <strong>{closeoutGroupLabel(taskName, index)}</strong>
                </div>
              )}
              <details className={'pipeline-stage-detail pipeline-stage-detail-' + stepClass}>
                <summary className={'pipeline-stage ' + stepClass}>
                  <span className='pipeline-stage-marker'>
                    {failed ? <AlertTriangle size={14} /> : done ? <CheckCircle2 size={14} /> : current ? <RefreshCw size={14} className='spin' /> : <span className='pipeline-stage-dot' />}
                  </span>
                  <span className='pipeline-stage-index'>{String(index + 1).padStart(2, '0')}</span>
                  <strong>{pipelineTaskLabel(taskName)}</strong>
                  <small>{current ? '\u6267\u884c\u4e2d' : taskResultStatus ? pipelineStatusLabel(taskResultStatus) : done ? '\u5df2\u5b8c\u6210' : '\u7b49\u5f85\u4e2d'}</small>
                </summary>
                <PipelineStageDetail taskResult={taskResult} />
              </details>
            </React.Fragment>
          );
        })}
      </div>
      {run.observation_notice && <p role='status'>{run.observation_notice}</p>}
      {(run.error_message || progress?.errorMessage) && (
        <p className='quality-error'>{run.error_message || progress?.errorMessage}</p>
      )}
      {onRetry && ['partial', 'failed'].includes(run.status) && (
        <button type='button' className='quiet-button pipeline-retry-button' disabled={retryBusy} onClick={onRetry}>
          <RefreshCw size={14} />
          {retryBusy ? '正在创建新批次…' : '重试本轮任务'}
        </button>
      )}
    </div>
  );
}



function PipelineProgressSummary({ run, loading, error }: { run: PipelineRun | null; loading: boolean; error?: string | null }) {
  if (!run) {
    return (
      <div className='quality-analysis-snapshot-status'>
        <div className='quality-analysis-snapshot-status-head'>
          <strong>{'\u4efb\u52a1\u72b6\u6001'}</strong>
          <span className='job-state job-state-idle'>{loading ? '\u521b\u5efa\u4e2d' : '\u5c1a\u672a\u521b\u5efa'}</span>
        </div>
        <small>{error || (loading ? '\u6b63\u5728\u63d0\u4ea4\u5feb\u7167\u4efb\u52a1\uff0c\u8bf7\u7a0d\u5019\u3002' : '\u70b9\u51fb\u4e0a\u65b9\u6309\u94ae\u540e\uff0c\u8fd9\u91cc\u4f1a\u663e\u793a\u6392\u961f\u3001\u8fd0\u884c\u548c\u5b8c\u6210\u72b6\u6001\u3002')}</small>
      </div>
    );
  }

  const progress = readPipelineProgress(run);
  const totalTasks = progress?.totalTasks || run.task_names.length;
  const isTerminal = !['queued', 'running'].includes(run.status);
  const completedCount = progress
    ? Math.min(totalTasks, progress.completedCount)
    : isTerminal ? totalTasks : 0;
  const percent = totalTasks > 0 ? Math.round((completedCount / totalTasks) * 100) : 0;
  const currentStage = progress?.currentTask
    ? pipelineTaskLabel(progress.currentTask)
    : isTerminal
      ? '\u672c\u8f6e\u5df2\u7ed3\u675f'
      : '\u7b49\u5f85\u6267\u884c';

  return (
    <div className='quality-analysis-snapshot-status'>
      <div className='quality-analysis-snapshot-status-head'>
        <div>
          <strong>{'\u4efb\u52a1\u72b6\u6001'}</strong>
          <small>{run.run_id.slice(0, 8)} · {historyDate(progress?.updatedAt ?? run.requested_at)}</small>
        </div>
        <span className={'job-state job-state-' + run.status}>{pipelineStatusLabel(run.status)}</span>
      </div>
      <div className='quality-analysis-snapshot-status-meta'>
        <strong>{percent}%</strong>
        <span>{'\u5df2\u5b8c\u6210'} {completedCount} / {totalTasks} {'\u4e2a\u9636\u6bb5'}</span>
        <span>{'\u5f53\u524d\uff1a'}{currentStage}</span>
      </div>
      <div className='quality-analysis-snapshot-progress-track' aria-label='analysis snapshot progress'>
        <span style={{ width: percent + '%' }} />
      </div>
      {error && <small className='quality-analysis-snapshot-error'>{error}</small>}
      {run.error_message && <small className='quality-analysis-snapshot-error'>{run.error_message}</small>}
    </div>
  );
}



function universeRuleLabel(ruleId: string) {
  if (ruleId === 'ALL_A_LISTED') return '全量上市标的';
  if (ruleId === 'TRADABLE_A') return '可交易标的';
  if (ruleId === 'RESEARCHABLE_A') return '可研究标的';
  if (ruleId === 'BACKTEST_A') return '回测标的';
  return ruleId || '-';
}

function UniverseCoveragePanel({ coverage, jobs, loading, error, onRefresh, onCreateBackfill, onResume, scope, marketMetric, marketMetricLoading, marketMetricSaving, onBuildMarketMetric, backtestReadiness, backtestReadinessLoading, onRefreshBacktestReadiness }: {
  coverage: UniverseCoverage | null;
  jobs: UniverseBackfillJob[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onCreateBackfill: (startDate: string, endDate: string) => void;
  onResume: (jobId: string) => void;
  scope: UniverseScope | null;
  marketMetric: UniverseMarketMetric | null;
  marketMetricLoading: boolean;
  marketMetricSaving: boolean;
  onBuildMarketMetric: () => void;
  backtestReadiness: BacktestReadiness | null;
  backtestReadinessLoading: boolean;
  onRefreshBacktestReadiness: () => void;
}) {
  const rules = coverage?.by_rule ?? [];
  const expected = coverage?.expected_date_count ?? coverage?.calendar?.open_date_count ?? 0;
  const covered = coverage?.covered_date_count ?? 0;
  const missing = coverage?.missing_date_count ?? Math.max(0, expected - covered);
  const missingDates = coverage?.missing_dates ?? [];
  const readyRules = rules.filter((rule) => rule.snapshot_count > 0 && (rule.missing_date_count ?? 0) === 0).length;
  const latestJob = jobs[0];
  const activeJob = jobs.find((job) => job.status === 'queued' || job.status === 'running');
  const master = coverage?.master;
  const calendar = coverage?.calendar;

  return (
    <section className='universe-coverage-panel'>
      <div className='panel-title split'>
        <span>
          <Network size={18} />
          <h2>{'市场宇宙覆盖'}</h2>
        </span>
        <button type='button' className='quiet-button' disabled={loading} onClick={onRefresh}>
          <RefreshCw size={15} />
          {loading ? '刷新中' : '刷新宇宙质量'}
        </button>
      </div>
      {error && <p className='quality-error'>{error}</p>}
      <UniverseScopePanel scope={scope} />
      <UniverseDerivedMetricPanel scope={scope} metric={marketMetric} loading={marketMetricLoading} saving={marketMetricSaving} onBuild={onBuildMarketMetric} />
      <BacktestReadinessPanel scope={scope} readiness={backtestReadiness} loading={backtestReadinessLoading} onRefresh={onRefreshBacktestReadiness} />
      <div className='universe-coverage-summary'>
        <div className='quality-overview-card'>
          <span>{'规则覆盖'}</span>
          <strong className={readyRules === rules.length && rules.length > 0 ? 'quality-value-ready' : 'quality-value-pending'}>
            {readyRules} / {rules.length || '-'}
          </strong>
          <small>{'四条规则均无日期缺口'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'快照交易日'}</span>
          <strong className={missing === 0 && expected > 0 ? 'quality-value-ready' : 'quality-value-pending'}>
            {covered.toLocaleString()} / {expected.toLocaleString()}
          </strong>
          <small>{'缺口'} {missing.toLocaleString()} {'天'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'规范化标的'}</span>
          <strong>{(master?.stock_count ?? 0).toLocaleString()}</strong>
          <small>{'名称缺失'} {(master?.missing_name_count ?? 0).toLocaleString()} {'条'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'最新快照'}</span>
          <strong>{historyDate(coverage?.latest_as_of_date)}</strong>
          <small>{'当前状态'} {universeCoverageStatusLabel(coverage?.coverage_status)}</small>
        </div>
      </div>
      <div className='universe-coverage-meta'>
        <span>{'交易日历'} {calendar?.open_date_count?.toLocaleString() ?? 0} {'个开放日'}</span>
        <span>{'范围'} {historyDate(coverage?.start_date)} ~ {historyDate(coverage?.end_date)}</span>
        <span>{'主数据来源'} {master?.source_count ?? 0} {'个'}</span>
        <span>{'最后更新'} {historyDate(master?.latest_updated_at ?? master?.latest_fetched_at)}</span>
      </div>
      <div className='universe-coverage-rule-grid'>
        {rules.map((rule) => {
          const ruleMissing = rule.missing_date_count ?? 0;
          const status = rule.snapshot_count <= 0
            ? 'pending_snapshots'
            : rule.latest_quality_status === 'failed'
              ? 'failed'
              : ruleMissing > 0
                ? 'warning'
                : 'passed';
          const ruleProgress = expected > 0
            ? Math.min(100, Math.round((rule.covered_date_count / expected) * 100))
            : rule.snapshot_count > 0 ? 100 : 0;
          const statusClass = status === 'pending_snapshots' ? 'pending_calendar' : status;
          return (
            <article className={'universe-rule-card universe-rule-card-' + status} key={rule.rule_id + '-' + rule.rule_version}>
              <div className='universe-rule-head'>
                <strong>{universeRuleLabel(rule.rule_id)}</strong>
                <span className={'coverage-status coverage-status-' + statusClass}>{universeCoverageStatusLabel(status)}</span>
              </div>
              <small className='universe-rule-id'>{rule.rule_id} / {rule.rule_version}</small>
              <div className='quality-stat-line'>
                <span>{'快照'} {rule.snapshot_count.toLocaleString()}</span>
                <span>{'覆盖'} {rule.covered_date_count.toLocaleString()} / {expected.toLocaleString()}</span>
                <span>{'缺口'} {ruleMissing.toLocaleString()} {'天'}</span>
              </div>
              <div className='quality-progress-track' aria-label={universeRuleLabel(rule.rule_id) + '覆盖进度'}>
                <span style={{ width: ruleProgress + '%' }} />
              </div>
              <small className='coverage-gap-list muted'>
                {rule.missing_dates.length
                  ? '缺失日：' + rule.missing_dates.slice(0, 5).map(historyDate).join('、') + (rule.missing_dates.length > 5 ? '…' : '')
                  : '范围内无缺失'}
              </small>
            </article>
          );
        })}
        {!rules.length && <p className='muted'>{'暂无宇宙规则覆盖结果'}</p>}
      </div>
      <div className='universe-backfill-panel'>
        <div className='quality-job-head'>
          <div>
            <strong>{'历史回填任务'}</strong>
            <small className='muted'>{'按交易日分批处理，失败时可从最后完成日断点续跑。'}</small>
          </div>
          <div className='action-row'>
            {missing > 0 && missingDates.length > 0 && (
              <button
                type='button'
                className='quiet-button'
                disabled={loading || Boolean(activeJob)}
                onClick={() => onCreateBackfill(missingDates[0], missingDates[missingDates.length - 1])}
              >
                <RefreshCw size={14} />
                {'创建宇宙回填任务'}
              </button>
            )}
            <span className={'job-state job-state-' + (activeJob?.status ?? latestJob?.status ?? 'idle')}>
              {activeJob ? universeCoverageStatusLabel(activeJob.status) : latestJob ? historyJobStatusLabel(latestJob.status) : '暂无任务'}
            </span>
          </div>
        </div>
        <div className='universe-backfill-list'>
          {jobs.slice(0, 4).map((job) => {
            const progress = job.total_date_count > 0
              ? Math.min(100, Math.round((job.processed_date_count / job.total_date_count) * 100))
              : 0;
            const resumable = ['queued', 'partial', 'failed'].includes(job.status);
            return (
              <article className='universe-backfill-row' key={job.job_id}>
                <div className='universe-backfill-row-head'>
                  <strong>{job.rule_ids.map(universeRuleLabel).join('、')}</strong>
                  <span className={'job-state job-state-' + job.status}>{historyJobStatusLabel(job.status)}</span>
                </div>
                <div className='universe-backfill-row-meta'>
                  <span>{historyDate(job.start_date)} ~ {historyDate(job.end_date)}</span>
                  <span>{job.processed_date_count} / {job.total_date_count} {'交易日'}</span>
                  <span>{'快照'} {job.snapshot_count.toLocaleString()}</span>
                  <span>{'最后日'} {historyDate(job.last_completed_date)}</span>
                </div>
                <div className='quality-progress-track'>
                  <span style={{ width: progress + '%' }} />
                </div>
                {job.error_message && <small className='coverage-gap-list'>{job.error_message}</small>}
                {resumable && (
                  <button type='button' className='text-button' disabled={loading} onClick={() => onResume(job.job_id)}>
                    {job.status === 'queued' ? '开始回填' : '从断点继续'}
                  </button>
                )}
              </article>
            );
          })}
          {!jobs.length && <p className='muted'>{'还没有宇宙回填任务记录'}</p>}
        </div>
      </div>
    </section>
  );
}


export function HistoryQualityPanel({ qualityWorkspace, quality, coverage, marketContextQuality, marketContextJobs, marketContextJobLoading, marketContextJobError, onCreateMarketContextAudit, onRerunMarketContextAudit, marketContextRepairJobs, marketContextRepairLoading, marketContextRepairError, onCreateMarketContextRepair, onRerunMarketContextRepair, loading, error, calendarFeedback, gapJobs, gapJobLoading, onRefresh, onRefreshCalendar, onCreateGapJob, onCreateFinancialGapJob, onRunGapJob, pipelineRun, pipelineLoading, runtime, domains, themePreviewDomain, onSelectThemePreviewDomain, onStartPipeline, onStartThemePreview, onStartAnalysisSnapshot, onStartHistoricalThemeV2Batch, onStartHistoricalAnalysisMaterializationBatch, onRetryPipelineRun, onRepairCloseoutAction, onToggleRuntime, onRunQualityDomainAction, universeCoverage, universeJobs, universeLoading, universeError, onRefreshUniverse, onCreateUniverseBackfill, onResumeUniverseJob, universeScope, universeScopeId, universeScopeLoading, onSelectUniverseScope, universeMarketMetric, universeMarketMetricLoading, universeMarketMetricSaving, onBuildUniverseMarketMetric, backtestReadiness, backtestReadinessLoading, onRefreshBacktestReadiness, replayReadiness, replayReadinessLoading, replayReadinessError, onCheckReplayReadiness, historicalScoringLinkageReplay, onHistoricalScoringLinkageReplayChange, historicalResearchEventLinkage, onHistoricalResearchEventLinkageChange, historicalDecisionRecompute, historicalDecisionRecomputeLoading, historicalDecisionRecomputeError, onRunHistoricalDecisionRecompute }: {
  qualityWorkspace: QualityWorkspacePage;
  quality: HistoryQualityOverview | null;
  coverage: HistoryQualityCoverage | null;
  marketContextQuality: MarketContextQuality | null;
  marketContextJobs: MarketContextAuditJob[];
  marketContextJobLoading: boolean;
  marketContextJobError: string | null;
  onCreateMarketContextAudit: () => void;
  onRerunMarketContextAudit: (jobId: string) => void;
  marketContextRepairJobs: MarketContextRepairJob[];
  marketContextRepairLoading: boolean;
  marketContextRepairError: string | null;
  onCreateMarketContextRepair: (startDate: string, endDate: string) => void;
  onRerunMarketContextRepair: (jobId: string) => void;
  loading: boolean;
  error: string | null;
  calendarFeedback: string | null;
  gapJobs: CoverageGapJob[];
  gapJobLoading: boolean;
  onRefresh: () => void;
  onRefreshCalendar: () => void;
  onCreateGapJob: (row: HistoricalTableQuality) => void;
  onCreateFinancialGapJob: (stockCodes?: string[]) => void;
  onRunGapJob: (jobId: string) => void;
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  runtime: SchedulerRuntime | null;
  domains: DomainListItem[];
  themePreviewDomain: string;
  onSelectThemePreviewDomain: (domainId: string) => void;
  onStartPipeline: (tradeDate?: string, profile?: 'core_daily' | 'daily_closeout' | 'legacy', tasks?: string[], endDate?: string) => void;
  onStartThemePreview: () => void;
  onStartAnalysisSnapshot: (startDate?: string, endDate?: string) => void;
  onStartHistoricalThemeV2Batch: (startDate: string, endDate: string) => void;
  onStartHistoricalAnalysisMaterializationBatch: (startDate: string, endDate: string) => void;
  onRetryPipelineRun?: () => void;
  onRepairCloseoutAction?: (actionId: string) => void;
  onToggleRuntime: (enabled: boolean) => void;
  onRunQualityDomainAction: (domain: QualityDomainStatus) => void;
  universeCoverage: UniverseCoverage | null;
  universeJobs: UniverseBackfillJob[];
  universeLoading: boolean;
  universeError: string | null;
  onRefreshUniverse: () => void;
  onCreateUniverseBackfill: (startDate: string, endDate: string) => void;
  onResumeUniverseJob: (jobId: string) => void;
  universeScope: UniverseScope | null;
  universeScopeId: string;
  universeScopeLoading: boolean;
  onSelectUniverseScope: (snapshotId: string) => void;
  universeMarketMetric: UniverseMarketMetric | null;
  universeMarketMetricLoading: boolean;
  universeMarketMetricSaving: boolean;
  onBuildUniverseMarketMetric: () => void;
  backtestReadiness: BacktestReadiness | null;
  backtestReadinessLoading: boolean;
  onRefreshBacktestReadiness: () => void;
  replayReadiness: HistoricalReplayReadiness | null;
  replayReadinessLoading: boolean;
  replayReadinessError: string | null;
  onCheckReplayReadiness: (startDate: string, endDate: string) => void;
  historicalScoringLinkageReplay: HistoricalScoringLinkageReplay | null;
  onHistoricalScoringLinkageReplayChange: (value: HistoricalScoringLinkageReplay | null) => void;
  historicalResearchEventLinkage: HistoricalResearchEventLinkage | null;
  onHistoricalResearchEventLinkageChange: (value: HistoricalResearchEventLinkage | null) => void;
  historicalDecisionRecompute?: HistoricalDecisionRecompute | null;
  historicalDecisionRecomputeLoading?: boolean;
  historicalDecisionRecomputeError?: string | null;
  onRunHistoricalDecisionRecompute?: (tradeDate: string) => void;
}) {
  const retryPipelineRun = onRetryPipelineRun;
  const latest = quality?.jobs.stock_daily_update.latest;
  const tableCount = quality?.summary?.table_count ?? Object.keys(quality?.tables ?? {}).length;
  const tablesWithData = quality?.summary?.tables_with_data ?? Object.values(quality?.tables ?? {}).filter((table) => table.row_count > 0).length;
  const latestBusinessDate = quality?.summary?.latest_business_date;
  const latestUpdateAt = quality?.summary?.latest_update_at;
  const calendarReady = quality?.summary?.coverage_ready === true;
  const qualityDomains: QualityDomainStatus[] = quality?.quality_domains ?? [];
  const qualityDomainStatusCounts = quality?.summary?.quality_domain_status_counts ?? {};
  const repairableDomainCount = quality?.summary?.quality_domain_repairable_count ?? qualityDomains.filter((domain) => domain.repairable).length;
  const manualReviewDomainCount = quality?.summary?.quality_domain_manual_review_count ?? qualityDomains.filter((domain) => domain.status !== 'passed' && !domain.repairable).length;
  const coreUniverseDomain = qualityDomains.find((domain) => domain.domain_id === 'core_universe');
  const coreUniverseReady = quality?.summary?.core_universe_strict_ready === true;
  const coreDailyTradeDate = String(coreUniverseDomain?.latest_business_date ?? quality?.summary?.latest_business_date ?? '').slice(0, 10);
  const selectedDomainMeta = domains.find((domain) => domain.domain_id === themePreviewDomain);
  const domainEffectiveFrom = selectedDomainMeta?.history?.effective_from || '';
  const [acceptanceTradeDate, setAcceptanceTradeDate] = useState('');
  const [replayStartDate, setReplayStartDate] = useState('');
  const [replayEndDate, setReplayEndDate] = useState('');
  const replayReadinessMatches = Boolean(
    replayReadiness
      && replayReadiness.start_date === replayStartDate
      && replayReadiness.end_date === replayEndDate
      && replayReadiness.domain_ids.includes(themePreviewDomain)
      && (replayReadiness.universe_snapshot_id || '') === (universeScopeId || ''),
  );
  const replayCanStart = replayReadinessMatches && replayReadiness?.strict_ready === true;
  const recomputeCanStart = replayCanStart && Boolean(replayStartDate) && replayStartDate === replayEndDate;
  const themeScoreReadinessCanStart = Boolean(themePreviewDomain && universeScopeId && replayStartDate && replayStartDate === replayEndDate);
  const historicalThemeV2DateBoundaryBlocked = Boolean(domainEffectiveFrom && replayStartDate && replayStartDate < domainEffectiveFrom);
  const historicalThemeV2ReadinessCanStart = themeScoreReadinessCanStart && !historicalThemeV2DateBoundaryBlocked;
  const historicalThemeV2BatchCanStart = Boolean(
    themePreviewDomain
      && replayStartDate
      && replayEndDate
      && replayStartDate <= replayEndDate
      && !historicalThemeV2DateBoundaryBlocked,
  );
  const [historicalThemeScoreReadiness, setHistoricalThemeScoreReadiness] = useState<HistoricalThemeScoreReadiness | null>(null);
  const [historicalThemeScoreReadinessLoading, setHistoricalThemeScoreReadinessLoading] = useState(false);
  const [historicalThemeScoreReadinessError, setHistoricalThemeScoreReadinessError] = useState<string | null>(null);
  const runHistoricalThemeScoreReadiness = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalThemeScoreReadinessLoading(true);
    setHistoricalThemeScoreReadinessError(null);
    fetchHistoricalThemeScoreReadiness({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '题材评分输入检查失败');
        setHistoricalThemeScoreReadiness(result.data);
      })
      .catch((err: Error) => {
        setHistoricalThemeScoreReadiness(null);
        setHistoricalThemeScoreReadinessError(err.message);
      })
      .finally(() => setHistoricalThemeScoreReadinessLoading(false));
  };
  const [historicalThemeV2Readiness, setHistoricalThemeV2Readiness] = useState<HistoricalThemeScoreReadiness | null>(null);
  const [historicalThemeV2ReadinessLoading, setHistoricalThemeV2ReadinessLoading] = useState(false);
  const [historicalThemeV2ReadinessError, setHistoricalThemeV2ReadinessError] = useState<string | null>(null);
  const [v2DailyRefillJob, setV2DailyRefillJob] = useState<HistoricalJob | null>(null);
  const [v2DailyRefillLoading, setV2DailyRefillLoading] = useState(false);
  const [v2DailyRefillError, setV2DailyRefillError] = useState<string | null>(null);
  const [v2FinancialRefillJob, setV2FinancialRefillJob] = useState<CoverageGapJob | null>(null);
  const [v2FinancialRefillLoading, setV2FinancialRefillLoading] = useState(false);
  const [v2FinancialRefillError, setV2FinancialRefillError] = useState<string | null>(null);
  const [v2Materialization, setV2Materialization] = useState<HistoricalThemeV2MaterializationResult | null>(null);
  const [v2MaterializationLoading, setV2MaterializationLoading] = useState(false);
  const [v2MaterializationError, setV2MaterializationError] = useState<string | null>(null);
  const runHistoricalThemeV2Readiness = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate || (domainEffectiveFrom && tradeDate < domainEffectiveFrom)) return;
    setHistoricalThemeV2ReadinessLoading(true);
    setHistoricalThemeV2ReadinessError(null);
    setV2Materialization(null);
    setV2MaterializationError(null);
    fetchHistoricalThemeV2Readiness({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || 'V2 双轴回填前置审计失败');
        setHistoricalThemeV2Readiness(result.data);
      })
      .catch((err: Error) => {
        setHistoricalThemeV2Readiness(null);
        setHistoricalThemeV2ReadinessError(err.message);
      })
      .finally(() => setHistoricalThemeV2ReadinessLoading(false));
  };
  const materializeHistoricalThemeV2 = () => {
    if (!themePreviewDomain || !universeScopeId || !replayStartDate || !historicalThemeV2Readiness?.strict_ready) return;
    if (!window.confirm('仅按当前目标日和严格宇宙快照写入 V2 产业链逻辑分、市场验证分和综合主线分；不会写入阶段、动作信号或简报。重复执行将幂等更新，是否继续？')) return;
    setV2MaterializationLoading(true);
    setV2MaterializationError(null);
    materializeHistoricalThemeV2Scores({
      tradeDate: replayStartDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || 'V2 三层评分快照写入失败');
        setV2Materialization(result.data);
      })
      .catch((err: Error) => {
        setV2Materialization(null);
        setV2MaterializationError(err.message);
      })
      .finally(() => setV2MaterializationLoading(false));
  };
  useEffect(() => {
    if (!themePreviewDomain || !universeScopeId || !replayStartDate) return undefined;
    setV2DailyRefillJob(null);
    setV2FinancialRefillJob(null);
    fetchStockDailyJobs(100)
      .then((result) => {
        const match = (result.data?.jobs ?? []).find((job) => {
          const context = recordValue(job.job_context);
          return context?.purpose === 'historical_theme_v2_input_refill'
            && context?.domain_id === themePreviewDomain
            && context?.target_trade_date === replayStartDate
            && context?.universe_snapshot_id === universeScopeId;
        });
        if (match) setV2DailyRefillJob(match);
      })
      .catch(() => undefined);
    const financialMatch = gapJobs.find((job) => {
      const context = recordValue(recordValue(job.scope)?.job_context);
      return context?.purpose === 'historical_theme_v2_financial_refill'
        && context?.domain_id === themePreviewDomain
        && context?.target_trade_date === replayStartDate
        && context?.universe_snapshot_id === universeScopeId;
    });
    if (financialMatch) setV2FinancialRefillJob(financialMatch);
    return undefined;
  }, [gapJobs, themePreviewDomain, universeScopeId, replayStartDate]);

  useEffect(() => {
    if (!v2DailyRefillJob || !['queued', 'running'].includes(v2DailyRefillJob.status)) return undefined;
    const timer = window.setInterval(() => {
      fetchStockDailyJob(v2DailyRefillJob.job_id)
        .then((result) => {
          if (result.ok && result.data) setV2DailyRefillJob(result.data);
          else if (!result.ok && result.error) setV2DailyRefillError(result.error);
        })
        .catch((err: Error) => setV2DailyRefillError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [v2DailyRefillJob?.job_id, v2DailyRefillJob?.status]);

  useEffect(() => {
    if (!v2FinancialRefillJob || !['queued', 'running'].includes(v2FinancialRefillJob.status)) return undefined;
    const timer = window.setInterval(() => {
      fetchCoverageGapJobs(100)
        .then((result) => {
          if (!result.ok || !result.data) {
            if (result.error) setV2FinancialRefillError(result.error);
            return;
          }
          const current = result.data.jobs.find((job) => job.job_id === v2FinancialRefillJob.job_id);
          if (current) setV2FinancialRefillJob(current);
        })
        .catch((err: Error) => setV2FinancialRefillError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [v2FinancialRefillJob?.job_id, v2FinancialRefillJob?.status]);

  const startV2DailyRefill = () => {
    if (!themePreviewDomain || !universeScopeId || !replayStartDate || !historicalThemeV2ReadinessCanStart) return;
    if (!window.confirm('将按 V2 审计列出的缺失股票和日期范围请求行情，并写入历史日线表。不会写入评分快照，是否继续？')) return;
    setV2DailyRefillLoading(true);
    setV2DailyRefillError(null);
    createHistoricalThemeV2DailyRefill({
      tradeDate: replayStartDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建 V2 行情缺口任务失败');
        const job = result.data.job;
        setV2DailyRefillJob(job);
        if (['queued', 'failed', 'partial'].includes(job.status)) {
          return runStockDailyJob(job.job_id).then((runResult) => {
            if (!runResult.ok || !runResult.data) throw new Error(runResult.error || '启动 V2 行情缺口任务失败');
            setV2DailyRefillJob(runResult.data);
          });
        }
        return undefined;
      })
      .catch((err: Error) => setV2DailyRefillError(err.message))
      .finally(() => setV2DailyRefillLoading(false));
  };

  const retryV2DailyRefill = () => {
    if (!v2DailyRefillJob || !['failed', 'partial'].includes(v2DailyRefillJob.status)) return;
    if (!window.confirm('将只重试该任务记录中的失败股票，确认继续吗？')) return;
    setV2DailyRefillLoading(true);
    setV2DailyRefillError(null);
    retryStockDailyJob(v2DailyRefillJob.job_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '重试 V2 行情缺口任务失败');
        setV2DailyRefillJob(result.data);
      })
      .catch((err: Error) => setV2DailyRefillError(err.message))
      .finally(() => setV2DailyRefillLoading(false));
  };

  const startV2FinancialRefill = () => {
    if (!themePreviewDomain || !universeScopeId || !replayStartDate || !historicalThemeV2ReadinessCanStart) return;
    if (!window.confirm('将按 V2 审计列出的缺失股票补齐目标日前到期财务披露。不会写入评分快照，是否继续？')) return;
    setV2FinancialRefillLoading(true);
    setV2FinancialRefillError(null);
    createHistoricalThemeV2FinancialRefill({
      tradeDate: replayStartDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建 V2 财务缺口任务失败');
        const job = result.data.job;
        setV2FinancialRefillJob(job);
        if (['queued', 'failed', 'partial'].includes(job.status)) {
          return runCoverageGapJob(job.job_id).then((runResult) => {
            if (!runResult.ok || !runResult.data) throw new Error(runResult.error || '启动 V2 财务缺口任务失败');
            setV2FinancialRefillJob(runResult.data);
          });
        }
        return undefined;
      })
      .catch((err: Error) => setV2FinancialRefillError(err.message))
      .finally(() => setV2FinancialRefillLoading(false));
  };

  const retryV2FinancialRefill = () => {
    if (!v2FinancialRefillJob || !['failed', 'partial'].includes(v2FinancialRefillJob.status)) return;
    if (!window.confirm('将只重试该任务记录中的失败股票，确认继续吗？')) return;
    setV2FinancialRefillLoading(true);
    setV2FinancialRefillError(null);
    runCoverageGapJob(v2FinancialRefillJob.job_id)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '重试 V2 财务缺口任务失败');
        setV2FinancialRefillJob(result.data);
      })
      .catch((err: Error) => setV2FinancialRefillError(err.message))
      .finally(() => setV2FinancialRefillLoading(false));
  };
  const [historicalThemeScoreRecompute, setHistoricalThemeScoreRecompute] = useState<HistoricalThemeScoreRecompute | null>(null);
  const [historicalThemeScoreRecomputeLoading, setHistoricalThemeScoreRecomputeLoading] = useState(false);
  const [historicalThemeScoreRecomputeError, setHistoricalThemeScoreRecomputeError] = useState<string | null>(null);
  const runHistoricalThemeScoreRecompute = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalThemeScoreRecomputeLoading(true);
    setHistoricalThemeScoreRecomputeError(null);
    fetchHistoricalThemeScoreRecompute({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史题材评分重算失败');
        setHistoricalThemeScoreRecompute(result.data);
      })
      .catch((err: Error) => {
        setHistoricalThemeScoreRecompute(null);
        setHistoricalThemeScoreRecomputeError(err.message);
      })
      .finally(() => setHistoricalThemeScoreRecomputeLoading(false));
  };
  const [historicalScoringLinkageRecompute, setHistoricalScoringLinkageRecompute] = useState<HistoricalScoringLinkageRecompute | null>(null);
  const [historicalScoringLinkageRecomputeLoading, setHistoricalScoringLinkageRecomputeLoading] = useState(false);
  const [historicalScoringLinkageRecomputeError, setHistoricalScoringLinkageRecomputeError] = useState<string | null>(null);
  const [historicalScoringLinkageMaterialization, setHistoricalScoringLinkageMaterialization] = useState<HistoricalScoringLinkageMaterialization | null>(null);
  const [historicalScoringLinkageMaterializationLoading, setHistoricalScoringLinkageMaterializationLoading] = useState(false);
  const [historicalScoringLinkageMaterializationError, setHistoricalScoringLinkageMaterializationError] = useState<string | null>(null);
  const runHistoricalScoringLinkageRecompute = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalScoringLinkageRecomputeLoading(true);
    setHistoricalScoringLinkageRecomputeError(null);
    setHistoricalScoringLinkageMaterialization(null);
    setHistoricalScoringLinkageMaterializationError(null);
    fetchHistoricalScoringLinkageRecompute({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史评分链路预览失败');
        setHistoricalScoringLinkageRecompute(result.data);
      })
      .catch((err: Error) => {
        setHistoricalScoringLinkageRecompute(null);
        setHistoricalScoringLinkageRecomputeError(err.message);
      })
      .finally(() => setHistoricalScoringLinkageRecomputeLoading(false));
  };
  const runHistoricalScoringLinkageMaterialization = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    if (!window.confirm('仅当历史输入严格可用时写入动作信号快照；重复执行会更新同一逻辑记录。确认继续吗？')) return;
    setHistoricalScoringLinkageMaterializationLoading(true);
    setHistoricalScoringLinkageMaterializationError(null);
    materializeHistoricalScoringLinkage({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史动作信号物化失败');
        setHistoricalScoringLinkageMaterialization(result.data);
      })
      .catch((err: Error) => {
        setHistoricalScoringLinkageMaterialization(null);
        setHistoricalScoringLinkageMaterializationError(err.message);
      })
      .finally(() => setHistoricalScoringLinkageMaterializationLoading(false));
  };
  const [historicalScoringLinkageReplayMode, setHistoricalScoringLinkageReplayMode] = useState<'strict' | 'partial'>('strict');
  const [historicalScoringLinkageReplayLoading, setHistoricalScoringLinkageReplayLoading] = useState(false);
  const [historicalScoringLinkageReplayError, setHistoricalScoringLinkageReplayError] = useState<string | null>(null);
  const linkageReplayCanStart = Boolean(
    themePreviewDomain && universeScopeId && replayStartDate && replayEndDate && replayStartDate <= replayEndDate,
  );
  const runHistoricalScoringLinkageReplay = () => {
    if (!linkageReplayCanStart) return;
    setHistoricalScoringLinkageReplayLoading(true);
    setHistoricalScoringLinkageReplayError(null);
    fetchHistoricalScoringLinkageReplay({
      startDate: replayStartDate,
      endDate: replayEndDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
      mode: historicalScoringLinkageReplayMode,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '多日历史评分联动回放失败');
        onHistoricalScoringLinkageReplayChange(result.data);
      })
      .catch((err: Error) => {
        onHistoricalScoringLinkageReplayChange(null);
        setHistoricalScoringLinkageReplayError(err.message);
      })
      .finally(() => setHistoricalScoringLinkageReplayLoading(false));
  };
  const [historicalResearchEventLinkageLoading, setHistoricalResearchEventLinkageLoading] = useState(false);
  const [historicalResearchEventLinkageError, setHistoricalResearchEventLinkageError] = useState<string | null>(null);
  const [historicalResearchEventConfirmingId, setHistoricalResearchEventConfirmingId] = useState<string | null>(null);
  const [historicalResearchEventConfirmation, setHistoricalResearchEventConfirmation] = useState<HistoricalResearchEventConfirmation | null>(null);
  const [historicalResearchEventConfirmationError, setHistoricalResearchEventConfirmationError] = useState<string | null>(null);
  const [historicalResearchEventRecognitionDates, setHistoricalResearchEventRecognitionDates] = useState<Record<string, string>>({});
  useEffect(() => {
    onHistoricalScoringLinkageReplayChange(null);
    setHistoricalScoringLinkageReplayError(null);
    onHistoricalResearchEventLinkageChange(null);
    setHistoricalResearchEventLinkageError(null);
    setHistoricalResearchEventConfirmation(null);
    setHistoricalResearchEventConfirmationError(null);
    setHistoricalResearchEventRecognitionDates({});
  }, [themePreviewDomain, universeScopeId, replayStartDate, replayEndDate]);
  const runHistoricalResearchEventLinkage = () => {
    if (!linkageReplayCanStart) return;
    setHistoricalResearchEventLinkageLoading(true);
    setHistoricalResearchEventLinkageError(null);
    fetchHistoricalResearchEventLinkage({
      startDate: replayStartDate,
      endDate: replayEndDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
      mode: historicalScoringLinkageReplayMode,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史研究事件预览失败');
        onHistoricalResearchEventLinkageChange(result.data);
      })
      .catch((err: Error) => {
        onHistoricalResearchEventLinkageChange(null);
        setHistoricalResearchEventLinkageError(err.message);
      })
      .finally(() => setHistoricalResearchEventLinkageLoading(false));
  };
  const confirmHistoricalResearchEvent = (event: HistoricalResearchEventPreview) => {
    const previewId = event.preview_id;
    const selectedDate = historicalResearchEventRecognitionDates[previewId] || event.event_date;
    const recognitionMode = selectedDate === event.event_date ? 'first_signal' : 'lagged';
    if (!linkageReplayCanStart || !previewId) return;
    setHistoricalResearchEventConfirmingId(`${previewId}:${selectedDate}`);
    setHistoricalResearchEventConfirmationError(null);
    confirmHistoricalResearchPreview({
      startDate: replayStartDate,
      endDate: replayEndDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
      previewId,
      mode: historicalScoringLinkageReplayMode,
      recognitionMode,
      recognitionDate: selectedDate,
      userNote: `由历史信号回放确认，区间 ${replayStartDate} 至 ${replayEndDate}`,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '确认研究事件失败');
        setHistoricalResearchEventConfirmation(result.data);
      })
      .catch((err: Error) => setHistoricalResearchEventConfirmationError(err.message))
      .finally(() => setHistoricalResearchEventConfirmingId(null));
  };
  const [localHistoricalDecisionRecompute, setLocalHistoricalDecisionRecompute] = useState<HistoricalDecisionRecompute | null>(null);
  const [localHistoricalDecisionRecomputeLoading, setLocalHistoricalDecisionRecomputeLoading] = useState(false);
  const [localHistoricalDecisionRecomputeError, setLocalHistoricalDecisionRecomputeError] = useState<string | null>(null);
  const runLocalHistoricalDecisionRecompute = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId) return;
    setLocalHistoricalDecisionRecomputeLoading(true);
    setLocalHistoricalDecisionRecomputeError(null);
    fetchHistoricalDecisionRecompute({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,


    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史决策重算失败');
        setLocalHistoricalDecisionRecompute(result.data);
      })
      .catch((err: Error) => {
        setLocalHistoricalDecisionRecompute(null);
        setLocalHistoricalDecisionRecomputeError(err.message);
      })
      .finally(() => setLocalHistoricalDecisionRecomputeLoading(false));
  };
  const recomputeResult = historicalDecisionRecompute ?? localHistoricalDecisionRecompute;
  const recomputeLoading = historicalDecisionRecomputeLoading ?? localHistoricalDecisionRecomputeLoading;
  const recomputeError = historicalDecisionRecomputeError ?? localHistoricalDecisionRecomputeError;
  const runRecompute = onRunHistoricalDecisionRecompute ?? runLocalHistoricalDecisionRecompute;
  const stageRecomputeCanStart = Boolean(
    themePreviewDomain && universeScopeId && replayStartDate && replayStartDate === replayEndDate,
  );
  const historicalMaterializationCanStart = Boolean(
    stageRecomputeCanStart
      && historicalScoringLinkageRecompute?.gate.strict_ready
      && historicalScoringLinkageRecompute.trade_date === replayStartDate
      && historicalScoringLinkageRecompute.domain_id === themePreviewDomain
      && historicalScoringLinkageRecompute.universe_snapshot_id === universeScopeId,
  );
  const historicalReplayAfterMaterializationCanStart = Boolean(
    historicalScoringLinkageMaterialization?.writes_performed
      && replayCanStart
      && historicalScoringLinkageMaterialization.trade_date >= replayStartDate
      && historicalScoringLinkageMaterialization.trade_date <= replayEndDate,
  );
  const startHistoricalReplayAfterMaterialization = () => {
    if (!historicalReplayAfterMaterializationCanStart) return;
    if (!window.confirm('动作信号快照已经写入，将按当前起止日期执行 T+5、T+10、T+20 历史收益回放。确认继续吗？')) return;
    onStartAnalysisSnapshot(replayStartDate, replayEndDate);
  };
  const [historicalThemeStageRecompute, setHistoricalThemeStageRecompute] = useState<HistoricalThemeStageRecompute | null>(null);
  const [historicalThemeStageRecomputeLoading, setHistoricalThemeStageRecomputeLoading] = useState(false);
  const [historicalThemeStageRecomputeError, setHistoricalThemeStageRecomputeError] = useState<string | null>(null);
  const runHistoricalThemeStageRecompute = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalThemeStageRecomputeLoading(true);
    setHistoricalThemeStageRecomputeError(null);
    fetchHistoricalThemeStageRecompute({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '题材阶段重算失败');
        setHistoricalThemeStageRecompute(result.data);
      })
      .catch((err: Error) => {
        setHistoricalThemeStageRecompute(null);
        setHistoricalThemeStageRecomputeError(err.message);
      })
      .finally(() => setHistoricalThemeStageRecomputeLoading(false));
  };
  const [historicalChainOpportunityRecompute, setHistoricalChainOpportunityRecompute] = useState<HistoricalChainOpportunityRecompute | null>(null);
  const [historicalChainOpportunityRecomputeLoading, setHistoricalChainOpportunityRecomputeLoading] = useState(false);
  const [historicalChainOpportunityRecomputeError, setHistoricalChainOpportunityRecomputeError] = useState<string | null>(null);
  const runHistoricalChainOpportunityRecompute = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalChainOpportunityRecomputeLoading(true);
    setHistoricalChainOpportunityRecomputeError(null);
    fetchHistoricalChainOpportunityRecompute({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '产业链机会重算失败');
        setHistoricalChainOpportunityRecompute(result.data);
      })
      .catch((err: Error) => {
        setHistoricalChainOpportunityRecompute(null);
        setHistoricalChainOpportunityRecomputeError(err.message);
      })
      .finally(() => setHistoricalChainOpportunityRecomputeLoading(false));
  };
  const [historicalScoringLinkageAudit, setHistoricalScoringLinkageAudit] = useState<HistoricalScoringLinkageAudit | null>(null);
  const [historicalScoringLinkageAuditLoading, setHistoricalScoringLinkageAuditLoading] = useState(false);
  const [historicalScoringLinkageAuditError, setHistoricalScoringLinkageAuditError] = useState<string | null>(null);
  const runHistoricalScoringLinkageAudit = (tradeDate: string) => {
    if (!themePreviewDomain || !universeScopeId || !tradeDate) return;
    setHistoricalScoringLinkageAuditLoading(true);
    setHistoricalScoringLinkageAuditError(null);
    fetchHistoricalScoringLinkageAudit({
      tradeDate,
      domainId: themePreviewDomain,
      universeSnapshotId: universeScopeId,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史评分联动审计失败');
        setHistoricalScoringLinkageAudit(result.data);
      })
      .catch((err: Error) => {
        setHistoricalScoringLinkageAudit(null);
        setHistoricalScoringLinkageAuditError(err.message);
      })
      .finally(() => setHistoricalScoringLinkageAuditLoading(false));
  };
  useEffect(() => {
    if (!acceptanceTradeDate && coreDailyTradeDate) {
      setAcceptanceTradeDate(coreDailyTradeDate);
    }
  }, [acceptanceTradeDate, coreDailyTradeDate]);
  const allQualityDomainsComplete = quality?.summary?.all_quality_domains_complete === true;
  const progress = latest && latest.total_count > 0
    ? Math.min(100, Math.round((latest.processed_count / latest.total_count) * 100))
    : 0;
  const pipelineProfile = String(pipelineRun?.config?.profile ?? 'legacy');
  const pipelineProfileLabel = pipelineProfile === 'core_daily'
    ? '\u6838\u5fc3\u6bcf\u65e5\u66f4\u65b0\uff1a\u542b\u5b87\u5b99\u66f4\u65b0\u4e0e\u8d28\u91cf\u626b\u63cf'
    : pipelineProfile === 'daily_closeout'
      ? '每日闭环：数据更新、缺口复核、分析快照与简报'
    : pipelineProfile === 'analysis_snapshot'
      ? '\u6bcf\u65e5\u5206\u6790\u5feb\u7167\uff1a\u5e02\u573a\u3001\u9898\u6750\u548c\u4e2a\u80a1 Alpha'
    : pipelineProfile === 'historical_replay'
      ? '历史信号回放：读取已保存信号并复盘后续收益'
    : pipelineProfile === 'historical_theme_v2_batch'
        ? 'V2 历史评分批量回填：逐交易日严格审计并物化'
        : pipelineProfile === 'historical_analysis_materialization_batch'
          ? 'V2 历史分析正式物化：评分、阶段、产业链机会与动作信号'
          : '\u517c\u5bb9\u7f16\u6392\uff1a\u4e0d\u542b\u6bcf\u65e5\u5b87\u5b99\u4efb\u52a1';
  const historicalThemeV2BatchPayload = pipelineProfile === 'historical_theme_v2_batch'
    ? recordValue(pipelineRun?.summary?.historical_theme_v2_score_batch)
    : null;
  const historicalThemeV2BatchCoverage = recordValue(historicalThemeV2BatchPayload?.coverage);
  const historicalThemeV2BatchDates = Array.isArray(historicalThemeV2BatchPayload?.date_results)
    ? historicalThemeV2BatchPayload.date_results
      .map((item) => recordValue(item))
      .filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
  const historicalAnalysisBatchPayload = pipelineProfile === 'historical_analysis_materialization_batch'
    ? recordValue(pipelineRun?.summary?.historical_analysis_materialization_batch)
    : null;
  const historicalAnalysisBatchCoverage = recordValue(historicalAnalysisBatchPayload?.coverage);
  const historicalAnalysisBatchDates = Array.isArray(historicalAnalysisBatchPayload?.date_results)
    ? historicalAnalysisBatchPayload.date_results
      .map((item) => recordValue(item))
      .filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
  const historicalAnalysisSourceRefill = recordValue(historicalAnalysisBatchPayload?.source_refill);
  const historicalAnalysisStockScoreRefill = recordValue(historicalAnalysisBatchPayload?.stock_score_refill);
  const historicalAnalysisStage = String(historicalAnalysisBatchPayload?.stage ?? 'materialization');
  const historicalAnalysisStageLabel = historicalAnalysisStage === 'source_refill'
    ? '源事实补充'
    : historicalAnalysisStage === 'stock_score_refill'
      ? '个股评分'
    : '四层分析物化';
  const historicalAnalysisSourceRefillStatus = String(historicalAnalysisSourceRefill?.status ?? 'pending');
  const historicalAnalysisSourceRefillLabel = historicalAnalysisSourceRefillStatus === 'succeeded'
    ? '已完成'
    : historicalAnalysisSourceRefillStatus === 'partial'
      ? '部分完成'
      : historicalAnalysisSourceRefillStatus === 'failed' || historicalAnalysisSourceRefillStatus === 'blocked'
        ? '未完成'
        : historicalAnalysisSourceRefillStatus === 'running'
          ? '进行中'
          : '待执行';
  const historicalAnalysisStockScoreRefillStatus = String(historicalAnalysisStockScoreRefill?.status ?? 'pending');
  const historicalAnalysisStockScoreRefillLabel = historicalAnalysisStockScoreRefillStatus === 'succeeded'
    ? '已完成'
    : historicalAnalysisStockScoreRefillStatus === 'partial'
      ? '部分完成'
      : historicalAnalysisStockScoreRefillStatus === 'failed' || historicalAnalysisStockScoreRefillStatus === 'blocked'
        ? '未完成'
        : historicalAnalysisStockScoreRefillStatus === 'running'
          ? '进行中'
          : '待执行';
  const handleQualityDomainChange = (domainId: string) => {
    onSelectThemePreviewDomain(domainId);
    setHistoricalThemeScoreReadiness(null);
    setHistoricalThemeScoreReadinessError(null);
    setHistoricalThemeV2Readiness(null);
    setHistoricalThemeV2ReadinessError(null);
    setV2DailyRefillJob(null);
    setV2DailyRefillError(null);
    setV2FinancialRefillJob(null);
    setV2FinancialRefillError(null);
    setV2Materialization(null);
    setV2MaterializationError(null);
  };
  const handleReplayStartDateChange = (date: string) => {
    setReplayStartDate(date);
    setHistoricalThemeV2Readiness(null);
    setV2Materialization(null);
    setV2MaterializationError(null);
  };

  return (
    <section className='panel history-quality-panel'>
      <div className='panel-title split'>
        <span>
          <ShieldCheck size={18} />
          <h2>{'\u5386\u53f2\u6570\u636e\u8d28\u91cf\u4e0e\u8986\u76d6'}</h2>
        </span>
        <button type='button' className='quiet-button' disabled={loading} onClick={onRefresh}>
          <RefreshCw size={15} />
          {loading ? '审计中' : '执行历史审计'}
        </button>
      </div>
      {error && <p className='quality-error'>{error}</p>}
      {!quality && !loading && <p role="status">暂无有效历史审计结果。</p>}
      {quality && <>
      <div className='quality-overview-grid'>
        <div className='quality-overview-card'>
          <span>{'\u6838\u5fc3\u6570\u636e\u8868'}</span>
          <strong>{tableCount}</strong>
          <small>{'\u5df2\u6709\u6570\u636e'} {tablesWithData} {'\u5f20'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'\u6700\u65b0\u4e1a\u52a1\u65e5\u671f'}</span>
          <strong>{historyDate(latestBusinessDate)}</strong>
          <small>{'\u4e0d\u7b49\u540c\u4e8e\u6293\u53d6\u65f6\u95f4'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'\u6700\u540e\u66f4\u65b0'}</span>
          <strong>{historyDate(latestUpdateAt)}</strong>
          <small>{'\u6700\u8fd1\u4e00\u6b21\u5165\u5e93\u65f6\u95f4'}</small>
        </div>
        <div className='quality-overview-card'>
          <span>{'\u7cbe\u786e\u7f3a\u53e3\u8ba1\u7b97'}</span>
          <strong className={calendarReady ? 'quality-value-ready' : 'quality-value-pending'}>
            {calendarReady ? '\u5df2\u542f\u7528' : '\u5f85\u4ea4\u6613\u65e5\u5386'}
          </strong>
          <small>{'\u5f53\u524d\u5148\u5c55\u793a\u5df2\u89c2\u6d4b\u8303\u56f4'}</small>
        </div>
      </div>
      <section className={'quality-core-banner quality-core-banner-' + (coreUniverseReady ? 'passed' : 'failed')}>
        <div className='quality-core-banner-copy'>
          <strong>{'\u6838\u5fc3\u5e02\u573a\u5b87\u5b99'}</strong>
          <small>{'\u8fd9\u662f\u4e25\u683c\u56de\u6d4b\u51c6\u5165\u7684\u72ec\u7acb\u7ed3\u8bba\uff0c\u4e0d\u4e0e\u5176\u4ed6\u4e1a\u52a1\u6570\u636e\u7684\u5b8c\u6574\u6027\u6df7\u5408\u3002'}</small>
        </div>
        <span className={'coverage-status coverage-status-' + (coreUniverseReady ? 'passed' : 'failed')}>
          {coreUniverseReady ? '\u4e25\u683c\u53ef\u7528' : '\u5b58\u5728\u963b\u65ad'}
        </span>
        <div className='quality-core-banner-meta'>
          <span>{'\u6700\u65b0\u5f00\u5e02\u65e5'} {historyDate(coreUniverseDomain?.latest_business_date)}</span>
          <span>{'\u5feb\u7167'} {textValue(coreUniverseDomain?.snapshot_id)}</span>
          <span>{'\u5168\u7ad9\u4e1a\u52a1'} {allQualityDomainsComplete ? '\u5168\u90e8\u5b8c\u6574' : '\u8fd8\u6709\u5173\u6ce8\u9879'}</span>
        </div>
      </section>
      </>}
      <AdminQualityContextBar
        domains={domains}
        selectedDomain={themePreviewDomain}
        onSelectDomain={handleQualityDomainChange}
        startDate={replayStartDate}
        endDate={replayEndDate}
        minDate={domainEffectiveFrom}
        maxDate={todayDateValue()}
        onStartDateChange={handleReplayStartDateChange}
        onEndDateChange={setReplayEndDate}
        coverage={universeCoverage}
        universeScope={universeScope}
        selectedSnapshotId={universeScopeId}
        scopeLoading={universeScopeLoading}
        onSelectSnapshot={onSelectUniverseScope}
      />
      {quality && qualityWorkspace === 'summary' && <section id='quality-summary' className='quality-domain-section' role='tabpanel' aria-labelledby='quality-workspace-tab-summary' aria-label='\u4e1a\u52a1\u6570\u636e\u8d28\u91cf\u5206\u533a'>
        <div className='quality-domain-head'>
          <div>
            <strong>{'\u4e1a\u52a1\u6570\u636e\u8d28\u91cf\u5206\u533a'}</strong>
            <small className='muted'>{'\u5404\u6570\u636e\u57df\u72ec\u7acb\u8bc4\u4f30\uff0c\u4e0d\u4f7f\u7528\u4e00\u4e2a\u5168\u5c40\u7eff\u8272\u63a9\u76d6\u5c40\u90e8\u7f3a\u53e3\u3002'}</small>
          </div>
          <div className='quality-domain-summary'>
            <span className='quality-domain-summary-passed'>{'\u901a\u8fc7'} {Number(qualityDomainStatusCounts.passed ?? 0)}</span>
            <span className='quality-domain-summary-attention'>{'\u5173\u6ce8'} {Number(qualityDomainStatusCounts.warning ?? 0) + Number(qualityDomainStatusCounts.pending ?? 0)}</span>
            <span className='quality-domain-summary-blocked'>{'\u963b\u65ad'} {Number(qualityDomainStatusCounts.failed ?? 0) + Number(qualityDomainStatusCounts.missing ?? 0)}</span>
            <span className='quality-domain-summary-action'>{'\u53ef\u521b\u5efa\u4efb\u52a1'} {repairableDomainCount}</span>
            <span className='quality-domain-summary-manual'>{'\u9700\u4eba\u5de5\u5ba1\u9605'} {manualReviewDomainCount}</span>
          </div>
        </div>
        <div className='quality-domain-grid'>
          {qualityDomains.map((domain) => {
            const statusClass = qualityDomainStatusClass(domain.status);
            const progress = typeof domain.coverage_pct === 'number'
              ? Math.max(0, Math.min(100, domain.coverage_pct))
              : domain.status === 'passed' ? 100 : 0;
            return (
              <article className={'quality-domain-card quality-domain-card-' + statusClass} key={domain.domain_id}>
                <div className='quality-domain-card-head'>
                  <div>
                    <strong>{domain.label}</strong>
                    <small>{domain.category}</small>
                  </div>
                  <span className={'coverage-status coverage-status-' + statusClass}>{qualityDomainStatusLabel(domain.status)}</span>
                </div>
                <div className='quality-domain-stats'>
                  <span>{domain.business_date_label} {historyDate(domain.latest_business_date)}</span>
                  <span>{'\u5165\u5e93'} {historyDate(domain.latest_ingested_at)}</span>
                  <span>{'\u884c\u6570'} {domain.row_count.toLocaleString()}</span>
                </div>
                <div className='quality-progress-track' aria-label={domain.label + '\u8986\u76d6\u8fdb\u5ea6'}>
                  <span style={{ width: progress + '%' }} />
                </div>
                <small className='quality-domain-reason'>{domain.status_reason}</small>
                {domain.table_key === 'stock_financial_v2' && Number(domain.exception_count ?? 0) > 0 && (
                  <small className='quality-domain-exception-note'>
                    已确认个股边界：{Number(domain.exception_count).toLocaleString()} 条案例，已从有效质量结论中隔离
                  </small>
                )}
                <div className='quality-domain-action'>
                  <span className={'quality-priority quality-priority-' + String(domain.action_priority || 'P2').toLowerCase()}>
                    {domain.action_priority || 'P2'}
                  </span>
                  <span>
                    {'\u5efa\u8bae'} {qualityActionLabel(domain.recommended_action)}
                    {domain.repairable ? ' · \u53ef\u521b\u5efa\u4efb\u52a1' : ''}
                  </span>
                </div>
                {domain.status !== 'passed' && domain.recommended_action && domain.recommended_action !== 'none' && (
                  <button
                    type='button'
                    className='quality-domain-action-button'
                    disabled={loading || pipelineLoading || gapJobLoading || universeLoading}
                    onClick={() => onRunQualityDomainAction(domain)}
                  >
                    {domain.recommended_action === 'rerun_target_day'
                      ? '重跑目标日'
                      : domain.recommended_action === 'refresh_theme_snapshot'
                        ? '刷新题材快照'
                        : domain.repairable
                          ? '创建修复任务'
                          : '查看处理入口'}
                  </button>
                )}
                {domain.quality_flags?.some((flag) => flag.startsWith('source_capability_gap:')) && (
                  <small className='quality-domain-capability'>
                    {'能力缺口：'}{domain.quality_flags.filter((flag) => flag.startsWith('source_capability_gap:')).join('、')}
                  </small>
                )}
                {domain.impact_scope?.length ? (
                  <div className='quality-domain-impacts'>
                    {domain.impact_scope.slice(0, 4).map((scope) => (
                      <span key={scope}>{qualityImpactLabel(scope)}</span>
                    ))}
                  </div>
                ) : null}
                <small className='quality-domain-source'>
                  {'\u6765\u6e90'} {domain.source_ids.length ? domain.source_ids.join('\u3001') : '\u6682\u65e0'}
                  {typeof domain.coverage_pct === 'number' ? ` · \u8986\u76d6 ${domain.coverage_pct.toFixed(1)}%` : ''}
                </small>
                {(domain.blocking_reasons.length > 0 || domain.missing_items.length > 0) && (
                  <small className='quality-domain-gap'>
                    {domain.missing_date_count ? `\u7f3a\u53e3 ${domain.missing_date_count} \u65e5` : ''}
                    {domain.retryable ? ' · \u53ef\u91cd\u8bd5' : ''}
                    {domain.missing_items.length ? ' · ' + domain.missing_items.slice(0, 2).map(historyDate).join('\u3001') : ''}
                  </small>
                )}
                <details className='quality-domain-evidence'>
                  <summary>{'\u67e5\u770b\u8d28\u91cf\u4f9d\u636e'}</summary>
                  <div className='quality-domain-evidence-body'>
                    <p><strong>{'\u89c4\u5219'}</strong>{domain.rule_note}</p>
                    <p>
                      <strong>{'\u5b9e\u9645\u8303\u56f4'}</strong>
                      {historyDate(domain.observed_range.start)} ~ {historyDate(domain.observed_range.end)}
                    </p>
                    <p>
                      <strong>{'\u76ee\u6807\u8303\u56f4'}</strong>
                      {domain.expected_range.start || domain.expected_range.end
                        ? historyDate(domain.expected_range.start) + ' ~ ' + historyDate(domain.expected_range.end)
                        : '\u5f53\u524d\u89c4\u5219\u65e0\u56fa\u5b9a\u65e5\u671f\u76ee\u6807'}
                    </p>
                    <p>
                      <strong>{'\u8986\u76d6\u8ba1\u6570'}</strong>
                      {domain.covered_date_count ?? '-'} / {domain.expected_date_count ?? '-'}
                      {typeof domain.coverage_pct === 'number' ? ` (${domain.coverage_pct.toFixed(1)}%)` : ''}
                    </p>
                    {domain.blocking_reasons.length > 0 && (
                      <p className='quality-domain-evidence-warning'>
                        <strong>{'\u963b\u65ad\u539f\u56e0'}</strong>{domain.blocking_reasons.join('\u3001')}
                      </p>
                    )}
                    {domain.source_details.length > 0 && (
                      <div className='quality-domain-source-list'>
                        <strong>{'\u6765\u6e90\u660e\u7ec6'}</strong>
                        {domain.source_details.slice(0, 3).map((source, index) => (
                          <small key={String(source.source_id ?? index)}>
                            {textValue(source.source_id, '-')}
                            {' · '}{textValue(source.row_count, '-')}{' \u884c'}
                            {' · '}{historyDate(textValue(source.latest_fetched_at))}
                          </small>
                        ))}
                      </div>
                    )}
                  </div>
                </details>
              </article>
            );
          })}
          {!qualityDomains.length && <p className='muted'>{'\u6682\u65e0\u4e1a\u52a1\u8d28\u91cf\u5206\u533a\u6570\u636e'}</p>}
        </div>
      </section>}
      {qualityWorkspace === 'analysis' && <><div id='quality-theme-preview' className='quality-analysis-snapshot' role='tabpanel' aria-labelledby='quality-workspace-tab-analysis'>
        <div className='quality-analysis-snapshot-context'>
          <div className='quality-analysis-snapshot-heading'>
            <Activity size={17} />
            <div>
              <strong>{'\u6bcf\u65e5\u5206\u6790\u5feb\u7167'}</strong>
              <small>{'\u5148\u9009\u5b9a\u9886\u57df\uff0c\u518d\u4ece\u53f3\u4fa7\u6267\u884c\u9898\u6750\u9a8c\u6536\u6216\u5b8c\u6574\u5206\u6790\u5feb\u7167\u3002'}</small>
            </div>
          </div>
          <div className='quality-analysis-snapshot-selector'>
            <span className='quality-analysis-snapshot-selected'>
              <strong>{'\u5206\u6790\u9886\u57df'}</strong>
              {selectedDomainMeta?.name || themePreviewDomain || '\u672a\u9009\u62e9'}
            </span>
          </div>
          <small className='quality-analysis-snapshot-scope'>
            {themePreviewDomain ? '\u5f53\u524d\u9886\u57df\uff1a' + themePreviewDomain + ' / ' : '\u5c1a\u672a\u9009\u62e9\u9886\u57df / '}
            {'\u9898\u6750\u524d\u0033\u4e2a\uff0c\u5355\u7ebf\u7a0b\uff1b\u5b8c\u6574\u5206\u6790\u5feb\u7167\u8fd8\u4f1a\u5199\u5165\u5e02\u573a\u4e0e\u4e2a\u80a1 Alpha \u8bc1\u636e\u3002'}
            {domainEffectiveFrom ? ` 该领域有效起点：${domainEffectiveFrom}` : ''}
          </small>
        </div>
        <div className='quality-analysis-snapshot-actions'>
          <button
            type='button'
            className='quiet-button'
            disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running'}
            onClick={() => {
              if (window.confirm('\u5c06\u5bf9\u5f53\u524d\u9886\u57df\u7684\u524d\u0033\u4e2a\u9898\u6750\u8fdb\u884c\u5355\u7ebf\u7a0b\u8bc4\u5206\u5feb\u7167\u9a8c\u6536\uff0c\u4e0d\u4f1a\u66f4\u65b0\u5168\u5e02\u573a\u65e5\u884c\u60c5\u3002\u786e\u5b9a\u7ee7\u7eed\u5417\uff1f')) {
                onStartThemePreview();
              }
            }}
          >
            <ShieldCheck size={15} />
            {pipelineLoading ? '\u521b\u5efa\u4efb\u52a1\u4e2d' : '\u9898\u6750\u5feb\u7167\u5c0f\u8303\u56f4\u9a8c\u6536'}
          </button>
          <button
            type='button'
            className='primary-action'
            disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !themePreviewDomain}
            onClick={() => {
              if (window.confirm('\u5c06\u6309\u5f53\u524d\u9886\u57df\u751f\u6210\u5e02\u573a\u3001\u9898\u6750\u548c\u4e2a\u80a1 Alpha \u7684\u65e5\u5206\u6790\u5feb\u7167\uff0c\u662f\u5426\u7ee7\u7eed\uff1f')) {
                onStartAnalysisSnapshot();
              }
            }}
          >
            <Activity size={15} />
            {pipelineLoading ? '\u521b\u5efa\u4efb\u52a1\u4e2d' : '\u751f\u6210\u6bcf\u65e5\u5206\u6790\u5feb\u7167'}
          </button>
        </div>
      <div className='quality-analysis-snapshot-progress'>
          <PipelineProgressSummary run={pipelineRun} loading={pipelineLoading} error={error} />
        </div>
        {historicalThemeV2BatchPayload && (
          <div className='historical-v2-batch-panel'>
            <div className='historical-v2-refill-head'>
              <div>
                <strong>V2 历史评分批量覆盖矩阵</strong>
                <small>按交易日展示严格审计、正式写入和缺口；重复任务会跳过已完整日期。</small>
              </div>
              <span className={'readiness-status readiness-status-' + (pipelineRun?.status === 'succeeded' ? 'passed' : pipelineRun?.status === 'partial' ? 'partial' : pipelineRun?.status === 'running' || pipelineRun?.status === 'queued' ? 'partial' : 'blocked')}>
                {pipelineRun?.status === 'succeeded' ? '完成' : pipelineRun?.status === 'partial' ? '部分完成' : pipelineRun?.status === 'running' || pipelineRun?.status === 'queued' ? '运行中' : '失败'}
              </span>
            </div>
            <div className='historical-v2-refill-meta'>
              <span>区间 {textValue(historicalThemeV2BatchPayload.start_date, '-')} → {textValue(historicalThemeV2BatchPayload.end_date, '-')}</span>
              <span>进度 {textValue(historicalThemeV2BatchPayload.processed_dates, '0')} / {textValue(historicalThemeV2BatchPayload.total_dates, '0')}</span>
              <span>覆盖 {textValue(historicalThemeV2BatchCoverage?.written_date_count, '0')} / {textValue(historicalThemeV2BatchCoverage?.expected_date_count, '0')}</span>
              <span>严格通过 {textValue(historicalThemeV2BatchCoverage?.strict_ready_date_count, '0')}</span>
              <span>未来数据 {historicalThemeV2BatchPayload.future_data_used ? '是' : '否'}</span>
            </div>
            <div className='quality-progress-track' aria-label='V2 历史评分批量回填进度'>
              <span style={{ width: `${Math.max(0, Math.min(100, Number(historicalThemeV2BatchCoverage?.coverage_pct ?? 0)))}%` }} />
            </div>
            {Array.isArray(historicalThemeV2BatchCoverage?.missing_dates) && historicalThemeV2BatchCoverage.missing_dates.length > 0 && (
              <small className='quality-domain-gap'>未覆盖日期：{historicalThemeV2BatchCoverage.missing_dates.slice(0, 30).map(String).join('、')}</small>
            )}
            {historicalThemeV2BatchDates.length > 0 && (
              <details className='historical-replay-readiness-gap'>
                <summary>查看按交易日结果</summary>
                <div className='historical-replay-readiness-gap-list'>
                  {historicalThemeV2BatchDates.map((item) => (
                    <div key={String(item.trade_date)}>
                      <strong>{String(item.trade_date)}</strong>
                      <small>
                        {String(item.audit_status || '-')} · 评分快照 {textValue(item.snapshot_count, '0')} / {textValue(item.expected_theme_count, '0')}
                        {Array.isArray(item.blocking_reasons) && item.blocking_reasons.length > 0 ? ` · ${item.blocking_reasons.slice(0, 3).map(String).join('、')}` : ''}
                      </small>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}
        {historicalAnalysisBatchPayload && (
          <div className='historical-v2-batch-panel historical-analysis-batch-panel'>
            <div className='historical-v2-refill-head'>
              <div>
                <strong>V2 四层分析正式物化矩阵</strong>
                <small>先补充领域个股日线、财务事实和个股评分，再按交易日写入题材评分、阶段、产业链机会和动作信号；阻断日期不会写入。</small>
              </div>
              <span className={'readiness-status readiness-status-' + (pipelineRun?.status === 'succeeded' ? 'passed' : pipelineRun?.status === 'partial' ? 'partial' : pipelineRun?.status === 'running' || pipelineRun?.status === 'queued' ? 'partial' : 'blocked')}>
                {pipelineRun?.status === 'succeeded' ? '完成' : pipelineRun?.status === 'partial' ? '部分完成' : pipelineRun?.status === 'running' || pipelineRun?.status === 'queued' ? '运行中' : '失败'}
              </span>
            </div>
            <div className='historical-v2-refill-meta'>
              <span>当前阶段 {historicalAnalysisStageLabel}</span>


              <span>源事实补充 {historicalAnalysisSourceRefillLabel}</span>
              <span>个股评分 {historicalAnalysisStockScoreRefillLabel}</span>
              <span>区间 {textValue(historicalAnalysisBatchPayload.start_date, '-')} → {textValue(historicalAnalysisBatchPayload.end_date, '-')}</span>
              <span>进度 {textValue(historicalAnalysisBatchPayload.processed_dates, '0')} / {textValue(historicalAnalysisBatchPayload.total_dates, '0')}</span>
              <span>完整日期 {textValue(historicalAnalysisBatchCoverage?.written_date_count, '0')} / {textValue(historicalAnalysisBatchCoverage?.expected_date_count, '0')}</span>
              <span>严格通过 {textValue(historicalAnalysisBatchCoverage?.strict_ready_date_count, '0')}</span>
              <span>未来数据 {historicalAnalysisBatchPayload.future_data_used ? '是' : '否'}</span>
            </div>
            <div className='quality-progress-track' aria-label='V2 四层分析正式物化进度'>
              <span style={{ width: `${Math.max(0, Math.min(100, Number(historicalAnalysisBatchCoverage?.coverage_pct ?? 0)))}%` }} />
            </div>
            {Array.isArray(historicalAnalysisBatchCoverage?.missing_dates) && historicalAnalysisBatchCoverage.missing_dates.length > 0 && (
              <small className='quality-domain-gap'>未完成日期：{historicalAnalysisBatchCoverage.missing_dates.slice(0, 30).map(String).join('、')}</small>
            )}
            {historicalAnalysisBatchDates.length > 0 && (
              <details className='historical-replay-readiness-gap'>
                <summary>查看四层按交易日结果</summary>
                <div className='historical-replay-readiness-gap-list'>
                  {historicalAnalysisBatchDates.map((item) => {
                    const counts = recordValue(item.layer_counts);
                    return (
                      <div key={String(item.trade_date)}>
                        <strong>{String(item.trade_date)}</strong>
                        <small>
                          {String(item.audit_status || '-')} · 完整 {item.complete ? '是' : '否'} · 题材 {textValue(counts?.theme_score, '0')} · 阶段 {textValue(counts?.theme_stage, '0')} · 产业链 {textValue(counts?.chain_opportunity, '0')} · 动作 {textValue(counts?.trade_signal, '0')}
                          {Array.isArray(item.blocking_reasons) && item.blocking_reasons.length > 0 ? ` · ${item.blocking_reasons.slice(0, 3).map(String).join('、')}` : ''}
                        </small>
                      </div>
                    );
                  })}
                </div>
              </details>
            )}
          </div>
        )}
      </div>
      <section id='quality-historical-replay' className='quality-analysis-snapshot historical-replay-panel'>
        <div className='quality-analysis-snapshot-context'>
          <div className='quality-analysis-snapshot-heading'>
            <RefreshCw size={17} />
            <div>
              <strong>历史信号回放</strong>
              <small>按过去的交易日读取已保存动作信号，复盘后续 T+5、T+10、T+20。</small>
            </div>
          </div>
          <small className='quality-analysis-snapshot-scope'>
            当前领域：{themePreviewDomain || '未选择'}；历史批处理仅用于项目初始化或明确修复，按每个交易日自动匹配对应宇宙快照，不使用今天的数据补造。
          </small>
        </div>
        <div className='historical-admin-boundary'>
          <strong>管理员：一次性历史收尾工具</strong>
          <span>日常使用只需要每日更新、生成简报和推送研究事件。区间批处理用于一次性补齐历史衍生层；单日审计和回看仍要求明确选择严格宇宙快照。</span>
        </div>
        <div className='historical-replay-controls'>
          <span className='historical-replay-selected-range'>
            <strong>当前区间</strong>
            {replayStartDate || '-'} → {replayEndDate || '-'}
          </span>
          <button
            type='button'
            className='quiet-button'
            disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !themePreviewDomain || !replayStartDate || !replayEndDate || !replayCanStart}
            onClick={() => onStartAnalysisSnapshot(replayStartDate, replayEndDate)}
          >
            <RefreshCw size={15} />
            {pipelineLoading ? '创建任务中' : '开始历史回放'}
          </button>
          <button
            type='button'
            className='quiet-button'
            disabled={replayReadinessLoading || !themePreviewDomain || !replayStartDate || !replayEndDate}
            onClick={() => onCheckReplayReadiness(replayStartDate, replayEndDate)}
          >
            <ShieldCheck size={15} />
            {replayReadinessLoading ? '检查中' : '检查回放输入'}
          </button>
          <button
            type='button'
            className='quiet-button'
            disabled={historicalThemeScoreReadinessLoading || !themeScoreReadinessCanStart}
            onClick={() => runHistoricalThemeScoreReadiness(replayStartDate)}
          >
            <Database size={15} />
            {historicalThemeScoreReadinessLoading ? '检查中' : '检查题材评分输入'}
          </button>
          <button
            type='button'
            className='quiet-button'
            disabled={historicalThemeV2ReadinessLoading || !historicalThemeV2ReadinessCanStart}
            onClick={() => runHistoricalThemeV2Readiness(replayStartDate)}
          >
            <ShieldCheck size={15} />
            {historicalThemeV2ReadinessLoading ? '审计中' : '审计 V2 双轴回填条件'}
          </button>
        </div>
        <details className='historical-admin-tools'>
          <summary>展开一次性历史收尾</summary>
          <div className='historical-admin-controls'>
            <small>选择领域和日期区间即可。批处理会逐个交易日解析对应的严格宇宙快照；缺失日期记录阻断，不使用今天的数据补造。</small>
            <div className='historical-replay-controls'>
              <button
                type='button'
                className='primary-action'
                disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !historicalThemeV2BatchCanStart}
                onClick={() => {
                  if (window.confirm('将按所选交易日逐日审计并回填当前领域的 V2 三层评分；缺失日期只记录阻断，不使用当前数据补造。是否继续？')) {
                    onStartHistoricalThemeV2Batch(replayStartDate, replayEndDate);
                  }
                }}
              >
                <Database size={15} />
                {pipelineLoading && pipelineProfile === 'historical_theme_v2_batch' ? '创建任务中' : '按区间回填历史评分'}
              </button>
              <button
                type='button'
                className='primary-action'
                disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !historicalThemeV2BatchCanStart}
                onClick={() => {
                  if (window.confirm('将按所选交易日逐日严格重算并正式写入题材评分、题材阶段、产业链机会和动作信号；阻断日期不写入。是否继续？')) {
                    onStartHistoricalAnalysisMaterializationBatch(replayStartDate, replayEndDate);
                  }
                }}
              >
                <Database size={15} />
                {pipelineLoading && pipelineProfile === 'historical_analysis_materialization_batch' ? '创建任务中' : '补充源事实并收口四层分析'}
              </button>
            </div>
          </div>
        </details>
        {!replayCanStart && <small className='historical-replay-readiness-hint'>请先用当前领域、日期和市场宇宙完成“检查回放输入”，并达到严格可用后再开始历史回放。</small>}
        {replayReadinessError && <p className='quality-error'>{replayReadinessError}</p>}
        {!themeScoreReadinessCanStart && <small className='historical-replay-readiness-hint'>题材评分输入检查需要把起始日和结束日设为同一交易日。</small>}
        {historicalThemeV2DateBoundaryBlocked && <small className='historical-replay-readiness-hint'>V2 历史回填审计起始日不能早于当前领域有效起点 {domainEffectiveFrom}；早于该日期的记录不属于该领域的有效历史。</small>}
        {historicalThemeScoreReadinessError && <p className='quality-error'>{historicalThemeScoreReadinessError}</p>}
        {historicalThemeV2ReadinessError && <p className='quality-error'>{historicalThemeV2ReadinessError}</p>}
        {replayReadiness && (
          <div className='historical-replay-readiness'>
            <div className='historical-replay-readiness-head'>
              <strong>已物化快照覆盖（辅助检查）</strong>
              <span className={`readiness-status readiness-status-${replayReadiness.status}`}>
                {replayReadiness.strict_ready ? '已覆盖' : replayReadiness.status === 'partial' ? '覆盖部分' : '阻断'}
              </span>
            </div>
            <small>
              交易日 {replayReadiness.expected_date_count} 天，作用域 {replayReadiness.universe_snapshot_id || '未选择'}
            </small>
            {replayReadiness.blocking_reasons.length > 0 && (
              <p className='quality-domain-gap'>阻断原因：{replayReadiness.blocking_reasons.slice(0, 5).join('、')}</p>
            )}
            <div className='historical-replay-readiness-grid'>
              {[...replayReadiness.market_layers, replayReadiness.universe].map((layer) => (
                <div className='historical-replay-readiness-item' key={layer.key}>
                  <span>{layer.label}</span>
                  <strong>{layer.status === 'passed' ? '通过' : layer.status === 'partial' ? '部分' : '阻断'}</strong>
                  {layer.coverage_pct !== undefined && layer.coverage_pct !== null && <small>{layer.coverage_pct.toFixed(1)}% · 缺 {layer.missing_date_count}</small>}
                </div>
              ))}
            </div>
            {replayReadiness.domain_results.map((domain) => (
              <details className='historical-replay-readiness-domain' key={domain.domain_id}>
                <summary>
                  {domain.domain_id} · {domain.strict_ready ? '严格可用' : '存在缺口'} · 覆盖 {numberValue(domain.coverage_pct, 1)}%
                </summary>
                <div className='historical-replay-readiness-grid'>
                  {Object.values(domain.layers).map((layer) => (
                    <div className='historical-replay-readiness-item' key={layer.key}>
                      <span>{layer.label}</span>
                      <strong>{layer.status === 'passed' ? '通过' : layer.status === 'partial' ? '部分' : '阻断'}</strong>
                      <small>缺 {layer.missing_date_count} 日</small>
                      {layer.effective_from && <small>生效 {layer.effective_from}</small>}
                      {layer.blocking_reasons && layer.blocking_reasons.length > 0 && <small>{layer.blocking_reasons.slice(0, 2).join('、')}</small>}
                    </div>
                  ))}
                </div>
              </details>
            ))}
            <small className='muted'>这里只统计已写入数据库的历史快照；只读多日联动回放不会写入阶段、产业链和动作快照，请以下方“多日历史评分联动回放”的验收框为准。</small>
          </div>
        )}
        {historicalThemeScoreReadiness && (
          <div className='historical-replay-readiness'>
            <div className='historical-replay-readiness-head'>
              <strong>题材评分原始输入覆盖</strong>
              <span className={`readiness-status readiness-status-${historicalThemeScoreReadiness.status}`}>
                {historicalThemeScoreReadiness.strict_ready ? '严格可用' : historicalThemeScoreReadiness.status === 'partial' ? '部分可用' : '阻断'}
              </span>
            </div>
            {historicalThemeScoreReadiness.blocking_reasons.length > 0 && (
              <p className='quality-domain-gap'>阻断原因：{historicalThemeScoreReadiness.blocking_reasons.slice(0, 6).join('、')}</p>
            )}
            <div className='historical-replay-readiness-grid'>
              {historicalThemeScoreReadiness.layers.map((layer) => (
                <div className='historical-replay-readiness-item' key={layer.key}>
                  <span>{layer.label}</span>
                  <strong>{layer.status === 'passed' ? '通过' : layer.status === 'partial' ? '部分' : '阻断'}</strong>
                  <small>{layer.coverage_pct === null || layer.coverage_pct === undefined ? '非计数型' : `${layer.coverage_pct.toFixed(1)}% · 缺 ${layer.missing_count}`}</small>
                  {layer.effective_from && <small>生效 {layer.effective_from}</small>}
                  {layer.source_id && <small>来源 {layer.source_id}</small>}
                </div>
              ))}
            </div>
            <small className='muted'>只读目标日前事实；该检查不会生成题材快照，也不会用当前新闻或当前行情补造历史。</small>
          </div>
        )}
        {historicalThemeV2Readiness && (
          <div className='historical-replay-readiness historical-theme-v2-readiness'>
            <div className='historical-replay-readiness-head'>
              <strong>V2 双轴历史回填前置审计</strong>
              <span className={`readiness-status readiness-status-${historicalThemeV2Readiness.status}`}>
                {historicalThemeV2Readiness.strict_ready ? '可进入回填' : historicalThemeV2Readiness.status === 'partial' ? '部分可审计' : '阻断'}
              </span>
            </div>
            <small>
              版本 {textValue(historicalThemeV2Readiness.score_versions?.mainline, '未标注')} · 产业逻辑 {textValue(historicalThemeV2Readiness.score_versions?.industrial_logic, '未标注')} · 市场验证 {textValue(historicalThemeV2Readiness.score_versions?.market_confirmation, '未标注')}
            </small>
            {historicalThemeV2Readiness.blocking_reasons.length > 0 && (
              <p className='quality-domain-gap'>阻断原因：{historicalThemeV2Readiness.blocking_reasons.slice(0, 8).join('、')}</p>
            )}
            <div className='historical-replay-readiness-grid'>
              {historicalThemeV2Readiness.layers.map((layer) => (
                <div className='historical-replay-readiness-item' key={layer.key}>
                  <span>{layer.label}</span>
                  <strong>{layer.status === 'passed' ? '通过' : layer.status === 'partial' ? '部分' : '阻断'}</strong>
                  <small>{layer.coverage_pct === null || layer.coverage_pct === undefined ? '非计数型' : `${layer.coverage_pct.toFixed(1)}% · 缺 ${layer.missing_count}`}</small>
                  {layer.required_for_strict ? <small>严格门槛</small> : <small>非阻断证据</small>}
                </div>
              ))}
            </div>
            {historicalThemeV2Readiness.layers.some((layer) => layer.missing_items.length > 0) && (
              <details className='historical-replay-readiness-gap'>
                <summary>查看输入缺口明细</summary>
                <div className='historical-replay-readiness-gap-list'>
                  {historicalThemeV2Readiness.layers.filter((layer) => layer.missing_items.length > 0).map((layer) => (
                    <div key={layer.key}>
                      <strong>{layer.label}</strong>
                      <small>{layer.missing_items.slice(0, 20).join('；')}</small>
                    </div>
                  ))}
                </div>
              </details>
            )}
            {(() => {
              const dailyLayer = historicalThemeV2Readiness.layers.find((layer) => layer.key === 'stock_daily_lookback');
              const gap = recordValue(dailyLayer?.gap_summary);
              const missingStockCount = Array.isArray(gap?.missing_stock_codes) ? gap.missing_stock_codes.length : 0;
              const missingDateCount = Number(gap?.missing_date_count ?? 0);
              const refillRunning = Boolean(v2DailyRefillJob && ['queued', 'running'].includes(v2DailyRefillJob.status));
              return dailyLayer && (missingStockCount > 0 || missingDateCount > 0 || v2DailyRefillJob) ? (
                <div className='historical-v2-refill-panel'>
                  <div className='historical-v2-refill-head'>
                    <div>
                      <strong>个股日线缺口补齐</strong>
                      <small>只处理 V2 审计列出的缺失股票和回看范围，不写入评分快照。</small>
                    </div>
                    <button
                      type='button'
                      className='quiet-button'
                      disabled={v2DailyRefillLoading || refillRunning || !historicalThemeV2ReadinessCanStart || !(missingStockCount > 0 && missingDateCount > 0)}
                      onClick={startV2DailyRefill}
                    >
                      <RefreshCw size={14} />
                      {v2DailyRefillLoading ? '提交中' : '创建并执行定向补齐'}
                    </button>
                  </div>
                  <div className='historical-v2-refill-meta'>
                    <span>缺失股票 {missingStockCount.toLocaleString()}</span>
                    <span>缺失交易日 {missingDateCount.toLocaleString()}</span>
                    {v2DailyRefillJob && <span>任务 {v2DailyRefillJob.job_id.slice(0, 8)} · {historyJobStatusLabel(v2DailyRefillJob.status)}</span>}
                    {v2DailyRefillJob && <span>进度 {v2DailyRefillJob.processed_count.toLocaleString()} / {v2DailyRefillJob.total_count.toLocaleString()}</span>}
                  </div>
                  {v2DailyRefillJob && ['failed', 'partial'].includes(v2DailyRefillJob.status) && (
                    <button type='button' className='text-button' disabled={v2DailyRefillLoading} onClick={retryV2DailyRefill}>重试失败股票</button>
                  )}
                  {v2DailyRefillJob?.status === 'succeeded' && <small className='muted'>任务完成后请重新运行“审计 V2 双轴回填条件”，确认日线缺口是否清零。</small>}
                  {v2DailyRefillError && <small className='quality-error'>{v2DailyRefillError}</small>}
                </div>
              ) : null;
            })()}
            {(() => {
              const financialLayer = historicalThemeV2Readiness.layers.find((layer) => layer.key === 'stock_financial_history');
              const gap = recordValue(financialLayer?.gap_summary);
              const missingStockCount = Array.isArray(gap?.missing_stock_codes) ? gap.missing_stock_codes.length : 0;
              const refillRunning = Boolean(v2FinancialRefillJob && ['queued', 'running'].includes(v2FinancialRefillJob.status));
              return financialLayer && (missingStockCount > 0 || v2FinancialRefillJob) ? (
                <div className='historical-v2-refill-panel'>
                  <div className='historical-v2-refill-head'>
                    <div>
                      <strong>历史财务缺口补齐</strong>
                      <small>只处理 V2 审计列出的缺失股票和目标日前到期报告期，不写入评分快照。</small>
                    </div>
                    <button
                      type='button'
                      className='quiet-button'
                      disabled={v2FinancialRefillLoading || refillRunning || !historicalThemeV2ReadinessCanStart || missingStockCount === 0}
                      onClick={startV2FinancialRefill}
                    >
                      <RefreshCw size={14} />
                      {v2FinancialRefillLoading ? '提交中' : '创建并执行定向补齐'}
                    </button>
                  </div>
                  <div className='historical-v2-refill-meta'>
                    <span>缺失股票 {missingStockCount.toLocaleString()}</span>
                    {v2FinancialRefillJob && <span>任务 {v2FinancialRefillJob.job_id.slice(0, 8)} · {historyJobStatusLabel(v2FinancialRefillJob.status)}</span>}
                    {v2FinancialRefillJob && <span>进度 {Number(v2FinancialRefillJob.processed_count ?? 0).toLocaleString()} / {Number(v2FinancialRefillJob.total_count ?? 0).toLocaleString()}</span>}
                    {v2FinancialRefillJob && <span>成功 {Number(v2FinancialRefillJob.success_count ?? 0).toLocaleString()} · 失败 {Number(v2FinancialRefillJob.failed_count ?? 0).toLocaleString()}</span>}
                  </div>
                  {v2FinancialRefillJob && ['failed', 'partial'].includes(v2FinancialRefillJob.status) && (
                    <button type='button' className='text-button' disabled={v2FinancialRefillLoading} onClick={retryV2FinancialRefill}>重试失败股票</button>
                  )}
                  {v2FinancialRefillJob?.status === 'succeeded' && <small className='muted'>任务完成后请重新运行“审计 V2 双轴回填条件”，确认财务缺口是否清零。</small>}
                  {v2FinancialRefillError && <small className='quality-error'>{v2FinancialRefillError}</small>}
                </div>
                ) : null;
            })()}
            <div className='historical-v2-refill-panel historical-v2-materialization-panel'>
              <div className='historical-v2-refill-head'>
                <div>
                  <strong>V2 三层评分快照正式回填</strong>
                  <small>仅在本次审计严格通过后写入产业链逻辑分、市场验证分和综合主线分；结果按领域、题材、日期和宇宙快照幂等保存。</small>
                </div>
                <button
                  type='button'
                  className='primary-action'
                  disabled={v2MaterializationLoading || !historicalThemeV2Readiness?.strict_ready || !historicalThemeV2ReadinessCanStart}
                  onClick={materializeHistoricalThemeV2}
                >
                  <ShieldCheck size={14} />
                  {v2MaterializationLoading ? '写入中' : '写入 V2 三层评分'}
                </button>
              </div>
              {!historicalThemeV2Readiness?.strict_ready && <small className='historical-replay-readiness-hint'>请先完成当前目标日的 V2 审计，并确认状态为“可进入回填”。</small>}
              {v2MaterializationError && <small className='quality-error'>{v2MaterializationError}</small>}
              {v2Materialization && (
                <>
                  <div className='historical-v2-refill-meta'>
                    <span>状态 {v2Materialization.status === 'succeeded' ? '完成' : v2Materialization.status === 'partial' ? '部分完成' : '阻断'}</span>
                    <span>题材 {v2Materialization.result_count.toLocaleString()}</span>
                    <span>写入 {v2Materialization.written_count.toLocaleString()}</span>
                    <span>部分 {v2Materialization.partial_count.toLocaleString()}</span>
                    <span>失败 {v2Materialization.failed_count.toLocaleString()}</span>
                    <span>未来数据 {v2Materialization.future_data_used ? '是' : '否'}</span>
                  </div>
                  {v2Materialization.blocking_reasons.length > 0 && <small className='quality-domain-gap'>阻断原因：{v2Materialization.blocking_reasons.join('、')}</small>}
                  {v2Materialization.results.length > 0 && (
                    <details className='historical-replay-readiness-gap'>
                      <summary>查看本次题材写入结果</summary>
                      <div className='historical-replay-readiness-gap-list'>
                        {v2Materialization.results.slice(0, 50).map((item) => (
                          <div key={item.theme_id}>
                            <strong>{item.theme_name || item.theme_id}</strong>
                            <small>
                              {item.status === 'failed' ? `失败：${item.error || '未知错误'}` : `产业逻辑 ${numberValue(item.industrial_logic_score, 2)} · 市场验证 ${numberValue(item.market_confirmation_score, 2)} · 综合 ${numberValue(item.total_score, 2)} · ${item.quality_status || item.status}`}
                            </small>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </>
              )}
            </div>
            <small className='muted'>前置审计本身只读；只有严格通过后才允许显式写入 V2 三层评分快照。产业链逻辑分是必需输入，催化缺失只标记部分，不使用未来数据补造。</small>
          </div>
        )}
        <div className='historical-theme-score-recompute'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>{'题材评分重算（单日只读）'}</strong>
              <small>{'使用目标日产业链、同宇宙个股 Alpha 和目标日前资讯；不写入正式题材评分快照。'}</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={historicalThemeScoreRecomputeLoading || !stageRecomputeCanStart}
              onClick={() => runHistoricalThemeScoreRecompute(replayStartDate)}
            >
              <Activity size={15} />
              {historicalThemeScoreRecomputeLoading ? '重算中' : '运行题材评分重算'}
            </button>
          </div>
          {!stageRecomputeCanStart && <small className='historical-replay-readiness-hint'>{'请先选择领域、严格宇宙快照和单一目标日。'}</small>}
          {historicalThemeScoreRecomputeError && <p className='quality-error'>{historicalThemeScoreRecomputeError}</p>}
          {historicalThemeScoreRecompute && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>{'状态'} <strong>{historicalThemeScoreRecompute.status === 'succeeded' ? '完成' : historicalThemeScoreRecompute.status === 'partial' ? '部分完成' : '阻断'}</strong></span>
                <span>{'日期'} {historicalThemeScoreRecompute.trade_date}</span>
                <span>{'题材'} {historicalThemeScoreRecompute.result_count}</span>
                <span>{'变化'} {historicalThemeScoreRecompute.changed_count}</span>
                <span>{'未变化'} {historicalThemeScoreRecompute.unchanged_count}</span>
                <span>{'部分'} {historicalThemeScoreRecompute.partial_count}</span>
                <span>{'写入'} {historicalThemeScoreRecompute.writes_performed ? '是' : '否'}</span>
              </div>
              {historicalThemeScoreRecompute.gate.blocking_reasons.length > 0 && (
                <p className='quality-domain-gap'>{'阻断原因：'}{historicalThemeScoreRecompute.gate.blocking_reasons.slice(0, 8).join('、')}</p>
              )}
              <div className='historical-decision-recompute-detail historical-score-recompute-summary-note'>
                <span>{'个股 Alpha 快照'} {historicalThemeScoreRecompute.gate.stock_snapshot_count}</span>
                <span>{'未来数据使用'} {historicalThemeScoreRecompute.future_data_used ? '是' : '否'}</span>
                <span>{'模式'} {historicalThemeScoreRecompute.mode}</span>
              </div>
              {historicalThemeScoreRecompute.results.length > 0 && (
                <div className='historical-decision-recompute-results'>
                  {historicalThemeScoreRecompute.results.slice(0, 50).map((item) => (
                    <details key={`${item.theme_id}-${item.layer ?? 'na'}`}>
                      <summary>
                        {item.theme_name || item.theme_id} {'·'} {item.status === 'changed' ? '结果变化' : item.status === 'unchanged' ? '无变化' : item.status === 'partial' ? '数据不完整' : '缺少输入'}
                      </summary>
                      <div className='historical-decision-recompute-detail'>
                        {item.status === 'blocked' ? (
                          <small>{'缺少：'}{item.missing_inputs.join('、')}</small>
                        ) : (
                          <>
                            <span>{'原始'} {item.original?.rating || '-'} / {numberValue(item.original?.total_score, 2)}</span>
                            <span>{'重算'} {item.recomputed?.rating || '-'} / {numberValue(item.recomputed?.total_score, 2)}</span>
                            <span>{'分数变化'} {numberValue(item.score_delta, 4)}</span>
                            <span>{'映射个股'} {item.source_summary?.mapped_stock_count ?? 0} / {'Alpha'} {item.source_summary?.stock_snapshot_count ?? 0}</span>
                            <span>{'历史资讯'} {item.source_summary?.historical_news_count ?? 0} / {'排除未来'} {item.source_summary?.future_news_excluded_count ?? 0}</span>
                            <span>{'质量'} {item.recomputed?.quality_status || '-'}</span>
                          </>
                        )}
                      </div>
                      {item.recomputed?.factors && item.recomputed.factors.length > 0 && (
                        <div className='historical-theme-factor-grid'>
                          {item.recomputed.factors.slice(0, 12).map((factor, index) => (
                            <span key={`${item.theme_id}-${String(factor.factor_id ?? index)}`}>
                              {String(factor.label || factor.factor_id || `因子${index + 1}`)} {' '}
                              {numberValue(factor.score, 2)} {'· 权重'} {numberValue(factor.weight, 3)}
                            </span>
                          ))}
                        </div>
                      )}
                    </details>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
        <div className='historical-linkage-recompute'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>{'历史评分链路（单日预览 / 正式物化）'}</strong>
              <small>{'默认只读预览；只有严格历史输入通过后，才允许显式写入正式动作信号快照。'}</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={historicalScoringLinkageRecomputeLoading || !stageRecomputeCanStart}
              onClick={() => runHistoricalScoringLinkageRecompute(replayStartDate)}
            >
              <Activity size={15} />
              {historicalScoringLinkageRecomputeLoading ? '预览中' : '运行历史评分链路预览'}
            </button>
            <button
              type='button'
              className='primary-action'
              disabled={historicalScoringLinkageMaterializationLoading || !historicalMaterializationCanStart}
              onClick={() => runHistoricalScoringLinkageMaterialization(replayStartDate)}
              title='只允许严格历史输入通过后写入正式动作信号快照'
            >
              <Database size={15} />
              {historicalScoringLinkageMaterializationLoading ? '物化中' : '写入正式动作信号'}
            </button>
          </div>
          {!stageRecomputeCanStart && <small className='historical-replay-readiness-hint'>{'请先选择领域、严格宇宙快照和单一目标日。'}</small>}
          {historicalScoringLinkageRecomputeError && <p className='quality-error'>{historicalScoringLinkageRecomputeError}</p>}
          {historicalScoringLinkageMaterializationError && <p className='quality-error'>{historicalScoringLinkageMaterializationError}</p>}
          {historicalScoringLinkageRecompute && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>{'状态'} <strong>{historicalScoringLinkageRecompute.status === 'succeeded' ? '完成' : historicalScoringLinkageRecompute.status === 'partial' ? '部分完成' : '阻断'}</strong></span>
                <span>{'日期'} {historicalScoringLinkageRecompute.trade_date}</span>
                <span>{'题材'} {historicalScoringLinkageRecompute.theme_count}</span>
                <span>{'动作信号'} {historicalScoringLinkageRecompute.signal_count}</span>
                <span>{'部分'} {historicalScoringLinkageRecompute.partial_count}</span>
                <span>{'阻断'} {historicalScoringLinkageRecompute.blocked_count}</span>
                <span>{'写入'} {historicalScoringLinkageRecompute.writes_performed ? '是' : '否'}</span>
              </div>
              {historicalScoringLinkageRecompute.gate.blocking_reasons.length > 0 && (
                <p className='quality-domain-gap'>{'阻断原因：'}{historicalScoringLinkageRecompute.gate.blocking_reasons.slice(0, 8).join('、')}</p>
              )}
              {historicalScoringLinkageRecompute.quality_summary && (
                <div className='historical-linkage-quality-summary'>
                  <span>证据引用 {historicalScoringLinkageRecompute.quality_summary.evidence_count ?? 0} 条</span>
                  <span>代理因子 {(historicalScoringLinkageRecompute.quality_summary.proxy_factor_ids ?? []).join('、') || '无'}</span>
                  <span className={(historicalScoringLinkageRecompute.quality_summary.missing_components ?? []).length > 0 ? 'historical-linkage-missing' : ''}>
                    缺失项 {(historicalScoringLinkageRecompute.quality_summary.missing_components ?? []).join('、') || '无'}
                  </span>
                </div>
              )}
              {historicalScoringLinkageMaterialization && (
                <div className='historical-linkage-materialization-result'>
                  <span>正式物化 {historicalScoringLinkageMaterialization.status === 'succeeded' ? '完成' : historicalScoringLinkageMaterialization.status === 'partial' ? '部分完成' : '阻断'}</span>
                  <span>写入 {historicalScoringLinkageMaterialization.materialized_count}</span>
                  <span>跳过 {historicalScoringLinkageMaterialization.skipped_count}</span>
                  <span>{historicalScoringLinkageMaterialization.writes_performed ? '已写入动作信号快照' : '未写入任何事实'}</span>
                  {historicalScoringLinkageMaterialization.blocking_reasons?.length ? <span>阻断：{historicalScoringLinkageMaterialization.blocking_reasons.join('、')}</span> : null}
                  {historicalScoringLinkageMaterialization.writes_performed && (
                    <button


                      type='button'
                      className='quiet-button'
                      disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !historicalReplayAfterMaterializationCanStart}
                      onClick={startHistoricalReplayAfterMaterialization}
                      title='使用当前历史回放区间，读取已物化动作信号并结算 T+5、T+10、T+20'
                    >
                      <RefreshCw size={14} />
                      {pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' ? '回放任务运行中' : '写入后开始收益回放'}
                    </button>
                  )}
                </div>
              )}
              <div className='historical-linkage-layer-grid historical-linkage-recompute-layer-grid'>
                {Object.entries(historicalScoringLinkageRecompute.layers).map(([key, layer]) => (
                  <div className='historical-linkage-layer' key={key}>
                    <strong>{key === 'theme_score' ? '题材评分' : key === 'theme_stage' ? '题材阶段' : key === 'chain_opportunity' ? '产业链机会' : key === 'trade_signal' ? '动作信号' : '市场环境'}</strong>
                    <span>{'状态'} {layer.status === 'succeeded' ? '完成' : layer.status === 'partial' ? '部分' : '阻断'}</span>
                    <span>{'结果'} {layer.result_count}</span>
                    {layer.partial_count !== undefined && <span>{'部分'} {layer.partial_count}</span>}
                    {layer.blocked_count !== undefined && <span>{'阻断'} {layer.blocked_count}</span>}
                  </div>
                ))}
              </div>
              <div className='historical-linkage-recompute-results'>
                {historicalScoringLinkageRecompute.themes.slice(0, 50).map((theme) => (
                  <details key={theme.theme_id}>
                    <summary>
                      {theme.theme_name || theme.theme_id} {'·'} {theme.status === 'succeeded' ? '完成' : theme.status === 'partial' ? '部分完成' : '阻断'}
                    </summary>
                    <div className='historical-linkage-recompute-theme-detail'>
                      <div className='historical-decision-recompute-detail'>
                        <span>{'题材评分'} {numberValue(theme.theme_score?.recomputed?.total_score, 2)} / {theme.theme_score?.recomputed?.rating || '-'}</span>
                        <span>{'题材阶段'} {theme.theme_stage?.stage_label || '-'} / {numberValue(theme.theme_stage?.stage_score, 2)}</span>
                        <span>{'产业链机会'} {numberValue(theme.chain_opportunity?.total_score, 2)} / {theme.chain_opportunity?.rating || '-'}</span>
                        <span>{'个股 Alpha'} {String(theme.source_summary?.stock_alpha_count ?? 0)}</span>
                        <span>{'催化事件'} {String(theme.source_summary?.catalyst_count_30d ?? 0)}</span>
                      </div>
                      <details className='historical-linkage-explanation'>
                        <summary>查看计算依据、规则与证据</summary>
                        <div className='historical-linkage-explanation-list'>
                          <HistoricalLinkageExplanationBlock
                            label='题材评分'
                            explanation={theme.theme_score?.recomputed?.calculation_explanation}
                            factors={theme.theme_score?.recomputed?.factors ?? []}
                          />
                          <HistoricalLinkageExplanationBlock
                            label='题材阶段'
                            explanation={theme.theme_stage?.calculation_explanation}
                          />
                          <HistoricalLinkageExplanationBlock
                            label='产业链机会'
                            explanation={theme.chain_opportunity?.calculation_explanation}
                            factors={theme.chain_opportunity?.factors ?? []}
                          />
                          {theme.signals.slice(0, 20).map((signal) => (
                            <HistoricalLinkageExplanationBlock
                              key={`${theme.theme_id}-${signal.stock_code}-explanation`}
                              label={`动作信号 · ${signal.stock_code} ${signal.stock_name || ''}`}
                              explanation={signal.calculation_explanation}
                              factors={signal.factors}
                            />
                          ))}
                        </div>
                      </details>
                      {theme.signals.length > 0 && (
                        <div className='historical-linkage-signal-list'>
                          {theme.signals.map((signal) => (
                            <span key={`${theme.theme_id}-${signal.stock_code}`}>
                              {signal.stock_code} {signal.stock_name || ''} {'·'} {signal.action_label || '-'} {'·'} {numberValue(signal.total_score, 2)} {'·'} {signal.quality_status || '-'}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </details>
                ))}
        </div>
        </>
          )}
        </div>
        <div className='historical-linkage-replay'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>多日历史评分联动回放（只读）</strong>
              <small>按交易日逐日重放四层评分链路，输出题材分、阶段、产业链机会和动作信号的时间序列，不写入正式快照。</small>
              <small>当前输入：领域 {themePreviewDomain || '-'} · 宇宙快照 {universeScopeId || '未选择'} · {replayStartDate || '-'} → {replayEndDate || '-'}</small>
            </div>
            <div className='historical-linkage-replay-actions'>
              <select
                aria-label='多日回放模式'
                value={historicalScoringLinkageReplayMode}
                onChange={(event) => setHistoricalScoringLinkageReplayMode(event.target.value as 'strict' | 'partial')}
              >
                <option value='strict'>严格模式</option>
                <option value='partial'>部分模式</option>
              </select>
              <button
                type='button'
                className='quiet-button'
                disabled={historicalScoringLinkageReplayLoading || !linkageReplayCanStart}
                onClick={runHistoricalScoringLinkageReplay}
              >
                <Activity size={15} />
                {historicalScoringLinkageReplayLoading ? '回放中' : '开始多日回放'}
              </button>
              <button
                type='button'
                className='quiet-button'
                disabled={historicalResearchEventLinkageLoading || !linkageReplayCanStart}
                onClick={runHistoricalResearchEventLinkage}
              >
                <CalendarClock size={15} />
                {historicalResearchEventLinkageLoading ? '预览中' : '生成研究事件预览'}
              </button>
            </div>
          </div>
          {!linkageReplayCanStart && <small className='historical-replay-readiness-hint'>请先选择领域、严格宇宙快照和起止交易日。</small>}
          {historicalScoringLinkageReplayError && <p className='quality-error'>{historicalScoringLinkageReplayError}</p>}
          <HistoricalSeedPanel
            domainId={themePreviewDomain}
            startDate={replayStartDate}
            endDate={replayEndDate}
            universeSnapshotId={universeScopeId}
          />
          {historicalScoringLinkageReplay && (
            <HistoricalLinkageReplayResults
              replay={historicalScoringLinkageReplay}
              researchEventLinkage={historicalResearchEventLinkage}
              researchEventLinkageError={historicalResearchEventLinkageError}
              recognitionDates={historicalResearchEventRecognitionDates}
              onRecognitionDateChange={(previewId, date) => setHistoricalResearchEventRecognitionDates((current) => ({ ...current, [previewId]: date }))}
              confirmingId={historicalResearchEventConfirmingId}
              onConfirm={confirmHistoricalResearchEvent}
              confirmation={historicalResearchEventConfirmation}
              confirmationError={historicalResearchEventConfirmationError}
            />
          )}
        </div>
        <details className='historical-advanced-tools'>
          <summary>
            展开高级诊断与单日重算
            {(recomputeResult || historicalThemeStageRecompute || historicalChainOpportunityRecompute || historicalScoringLinkageAudit) ? ' · 已有结果' : ''}
          </summary>
          <div className='historical-advanced-tools-body'>
        <div className='historical-decision-recompute'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>历史决策重算（单日预览）</strong>
              <small>只读取指定交易日的历史快照，复用当前规则重算动作信号，不覆盖原始结果。</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={recomputeLoading || !recomputeCanStart}
              onClick={() => runRecompute(replayStartDate)}
            >
              <Activity size={15} />
              {recomputeLoading ? '重算中' : '运行单日重算'}
            </button>
          </div>
          {!recomputeCanStart && <small className='historical-replay-readiness-hint'>先把起始日和结束日设为同一天，完成该日的严格输入检查后再运行。</small>}
          {recomputeError && <p className='quality-error'>{recomputeError}</p>}
          {recomputeResult && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>状态 <strong>{recomputeResult.status === 'succeeded' ? '完成' : recomputeResult.status === 'partial' ? '部分完成' : recomputeResult.status === 'no_signal' ? '无动作信号' : '阻断'}</strong></span>
                <span>日期 {recomputeResult.trade_date}</span>
                <span>结果 {recomputeResult.result_count}</span>
                <span>变化 {recomputeResult.changed_count}</span>
                <span>未变化 {recomputeResult.unchanged_count}</span>
                <span>缺组件 {recomputeResult.blocked_count}</span>
              </div>
              {recomputeResult.results.length > 0 && (
                <div className='historical-decision-recompute-results'>
                  {recomputeResult.results.slice(0, 50).map((item) => (
                    <details key={`${item.stock_code}-${item.theme_id}-${item.chain_node_id}`}>
                      <summary>
                        {item.stock_code} {item.stock_name || ''} · {item.status === 'changed' ? '结果变化' : item.status === 'unchanged' ? '无变化' : '缺少输入'}
                      </summary>
                      <div className='historical-decision-recompute-detail'>
                        {item.status === 'blocked' ? (
                          <small>缺少：{item.missing_components.join('、')}</small>
                        ) : (
                          <>
                            <span>原始 {numberValue(item.original?.total_score, 2)} / {item.original?.action_label || '-'}</span>
                            <span>重算 {numberValue(item.recomputed?.total_score, 2)} / {item.recomputed?.action_label || '-'}</span>
                            <span>分数变化 {numberValue(item.score_delta, 4)}</span>
                            <span>质量 {item.original?.quality_status || '-'} → {item.recomputed?.quality_status || '-'}</span>
                          </>
                        )}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
        <div className='historical-stage-recompute'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>{'\u9898\u6750\u9636\u6bb5\u91cd\u7b97\uff08\u5355\u65e5\u9884\u89c8\uff09'}</strong>
              <small>{'\u53ea\u8bfb\u4f7f\u7528\u6307\u5b9a\u65e5\u7684\u9898\u6750\u8bc4\u5206\u5386\u53f2\u548c\u5df2\u843d\u5e93\u50ac\u5316\u4e8b\u4ef6\uff0c\u4e0d\u5199\u56de\u9636\u6bb5\u5feb\u7167\u3002'}</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={historicalThemeStageRecomputeLoading || !stageRecomputeCanStart}
              onClick={() => runHistoricalThemeStageRecompute(replayStartDate)}
            >
              <Activity size={15} />
              {historicalThemeStageRecomputeLoading ? '\u91cd\u7b97\u4e2d' : '\u8fd0\u884c\u9898\u6750\u9636\u6bb5\u91cd\u7b97'}
            </button>
          </div>
          {!stageRecomputeCanStart && <small className='historical-replay-readiness-hint'>{'\u8bf7\u5148\u9009\u62e9\u9886\u57df\u3001\u4e25\u683c\u5b87\u5b99\u5feb\u7167\u548c\u5355\u4e00\u76ee\u6807\u65e5\u3002'}</small>}
          {historicalThemeStageRecomputeError && <p className='quality-error'>{historicalThemeStageRecomputeError}</p>}
          {historicalThemeStageRecompute && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>{'\u72b6\u6001'} <strong>{historicalThemeStageRecompute.status === 'succeeded' ? '\u5b8c\u6210' : historicalThemeStageRecompute.status === 'partial' ? '\u90e8\u5206\u5b8c\u6210' : '\u963b\u65ad'}</strong></span>
                <span>{'\u65e5\u671f'} {historicalThemeStageRecompute.trade_date}</span>
                <span>{'\u9898\u6750'} {historicalThemeStageRecompute.result_count}</span>
                <span>{'\u53d8\u5316'} {historicalThemeStageRecompute.changed_count}</span>
                <span>{'\u672a\u53d8\u5316'} {historicalThemeStageRecompute.unchanged_count}</span>
                <span>{'\u90e8\u5206'} {historicalThemeStageRecompute.partial_count}</span>
              </div>
              {historicalThemeStageRecompute.gate.blocking_reasons.length > 0 && (
                <p className='quality-domain-gap'>{'\u963b\u65ad\u539f\u56e0\uff1a'}{historicalThemeStageRecompute.gate.blocking_reasons.join(', ')}</p>
              )}
              {historicalThemeStageRecompute.results.length > 0 && (
                <div className='historical-decision-recompute-results'>
                  {historicalThemeStageRecompute.results.slice(0, 50).map((item) => (
                    <details key={item.theme_id}>
                      <summary>
                        {item.theme_name || item.theme_id} · {item.status === 'changed' ? '\u7ed3\u679c\u53d8\u5316' : item.status === 'unchanged' ? '\u65e0\u53d8\u5316' : item.status === 'partial' ? '\u6570\u636e\u4e0d\u5b8c\u6574' : '\u7f3a\u5c11\u8f93\u5165'}
                      </summary>
                      <div className='historical-decision-recompute-detail'>
                        {item.status === 'blocked' ? (
                          <small>{'\u7f3a\u5c11\uff1a'}{item.missing_inputs.join(', ')}</small>
                        ) : (
                          <>
                            <span>{'\u539f\u59cb'} {item.original?.stage_label || '-'} / {numberValue(item.original?.stage_score, 2)}</span>
                            <span>{'\u91cd\u7b97'} {item.recomputed?.stage_label || '-'} / {numberValue(item.recomputed?.stage_score, 2)}</span>
                            <span>{'\u5206\u6570\u53d8\u5316'} {numberValue(item.stage_score_delta, 4)}</span>
                            <span>{'\u8bc4\u5206\u5feb\u7167'} {item.source_summary?.score_snapshot_count ?? 0} · {'\u50ac\u5316\u4e8b\u4ef6'} {item.source_summary?.catalyst_count ?? 0}</span>
                            <span>{'\u8d28\u91cf'} {item.recomputed?.quality_status || '-'}</span>
                          </>
                        )}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
        <div className='historical-chain-recompute'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>{'\u4ea7\u4e1a\u94fe\u673a\u4f1a\u91cd\u7b97\uff08\u5355\u65e5\u9884\u89c8\uff09'}</strong>
              <small>{'\u53ea\u8bfb\u4f7f\u7528\u76ee\u6807\u65e5\u5df2\u843d\u5e93\u7684\u4ea7\u4e1a\u94fe\u673a\u4f1a\u56e0\u5b50\u548c\u53ef\u89c1\u50ac\u5316\u4e8b\u4ef6\uff0c\u5f53\u524d\u4ea7\u4e1a\u94fe\u914d\u7f6e\u4e0d\u4f5c\u4e3a\u5386\u53f2\u56de\u9000\u8f93\u5165\u3002'}</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={historicalChainOpportunityRecomputeLoading || !stageRecomputeCanStart}
              onClick={() => runHistoricalChainOpportunityRecompute(replayStartDate)}
            >
              <Activity size={15} />
              {historicalChainOpportunityRecomputeLoading ? '\u91cd\u7b97\u4e2d' : '\u8fd0\u884c\u4ea7\u4e1a\u94fe\u91cd\u7b97'}
            </button>
          </div>
          {!stageRecomputeCanStart && <small className='historical-replay-readiness-hint'>{'\u8bf7\u5148\u9009\u62e9\u9886\u57df\u3001\u4e25\u683c\u5b87\u5b99\u5feb\u7167\u548c\u5355\u4e00\u76ee\u6807\u65e5\u3002'}</small>}
          {historicalChainOpportunityRecomputeError && <p className='quality-error'>{historicalChainOpportunityRecomputeError}</p>}
          {historicalChainOpportunityRecompute && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>{'\u72b6\u6001'} <strong>{historicalChainOpportunityRecompute.status === 'succeeded' ? '\u5b8c\u6210' : historicalChainOpportunityRecompute.status === 'partial' ? '\u90e8\u5206\u5b8c\u6210' : '\u963b\u65ad'}</strong></span>
                <span>{'\u65e5\u671f'} {historicalChainOpportunityRecompute.trade_date}</span>
                <span>{'\u8282\u70b9'} {historicalChainOpportunityRecompute.result_count}</span>
                <span>{'\u53d8\u5316'} {historicalChainOpportunityRecompute.changed_count}</span>
                <span>{'\u672a\u53d8\u5316'} {historicalChainOpportunityRecompute.unchanged_count}</span>
                <span>{'\u90e8\u5206'} {historicalChainOpportunityRecompute.partial_count}</span>
              </div>
              {historicalChainOpportunityRecompute.gate.blocking_reasons.length > 0 && (
                <p className='quality-domain-gap'>{'\u963b\u65ad\u539f\u56e0\uff1a'}{historicalChainOpportunityRecompute.gate.blocking_reasons.join(', ')}</p>
              )}
              {historicalChainOpportunityRecompute.results.length > 0 && (
                <div className='historical-decision-recompute-results'>
                  {historicalChainOpportunityRecompute.results.slice(0, 80).map((item) => (
                    <details key={item.node_id}>
                      <summary>
                        {item.node_name || item.node_id} · {item.status === 'changed' ? '\u7ed3\u679c\u53d8\u5316' : item.status === 'unchanged' ? '\u65e0\u53d8\u5316' : item.status === 'partial' ? '\u6570\u636e\u4e0d\u5b8c\u6574' : '\u7f3a\u5c11\u8f93\u5165'}
                      </summary>
                      <div className='historical-decision-recompute-detail'>
                        {item.status === 'blocked' ? (
                          <small>{'\u7f3a\u5c11\uff1a'}{item.missing_inputs.join(', ')}</small>
                        ) : (
                          <>
                            <span>{'\u539f\u59cb'} {item.original?.rating || '-'} / {numberValue(item.original?.total_score, 2)}</span>
                            <span>{'\u91cd\u7b97'} {item.recomputed?.rating || '-'} / {numberValue(item.recomputed?.total_score, 2)}</span>
                            <span>{'\u5206\u6570\u53d8\u5316'} {numberValue(item.score_delta, 4)}</span>
                            <span>{'\u5386\u53f2\u50ac\u5316'} {item.source_summary?.historical_catalyst_count ?? 0} · {'\u6392\u9664\u672a\u6765'} {item.source_summary?.future_catalyst_excluded_count ?? 0}</span>
                            <span>{'\u8d28\u91cf'} {item.recomputed?.quality_status || '-'}</span>
                          </>
                        )}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
        <div className='historical-linkage-audit'>
          <div className='historical-decision-recompute-head'>
            <div>
              <strong>{'历史评分多层联动审计（单日只读）'}</strong>
              <small>{'校验题材评分、题材阶段与产业链机会是否使用同一交易日、同一宇宙作用域，并检查版本、质量和证据覆盖。'}</small>
            </div>
            <button
              type='button'
              className='quiet-button'
              disabled={historicalScoringLinkageAuditLoading || !stageRecomputeCanStart}
              onClick={() => runHistoricalScoringLinkageAudit(replayStartDate)}
            >
              <ShieldCheck size={15} />
              {historicalScoringLinkageAuditLoading ? '审计中' : '运行多层联动校验'}
            </button>
          </div>
          {!stageRecomputeCanStart && <small className='historical-replay-readiness-hint'>{'请先选择领域、严格宇宙快照和单一目标日。'}</small>}
          {historicalScoringLinkageAuditError && <p className='quality-error'>{historicalScoringLinkageAuditError}</p>}
          {historicalScoringLinkageAudit && (
            <>
              <div className='historical-decision-recompute-summary'>
                <span>{'状态'} <strong>{historicalScoringLinkageAudit.status === 'succeeded' ? '通过' : historicalScoringLinkageAudit.status === 'partial' ? '部分通过' : '阻断'}</strong></span>
                <span>{'日期'} {historicalScoringLinkageAudit.trade_date}</span>
                <span>{'检查'} {historicalScoringLinkageAudit.alignment.passed_check_count}/{historicalScoringLinkageAudit.alignment.check_count}</span>
                <span>{'题材评分'} {historicalScoringLinkageAudit.gate.theme_score_count}</span>
                <span>{'题材阶段'} {historicalScoringLinkageAudit.gate.theme_stage_count}</span>
                <span>{'产业链机会'} {historicalScoringLinkageAudit.gate.chain_opportunity_count}</span>
              </div>
              {historicalScoringLinkageAudit.gate.blocking_reasons.length > 0 && (
                <p className='quality-domain-gap'>{'阻断原因：'}{historicalScoringLinkageAudit.gate.blocking_reasons.join(', ')}</p>
              )}
              <div className='historical-linkage-layer-grid'>
                {(['theme_score', 'theme_stage', 'chain_opportunity'] as const).map((key) => {
                  const layer = historicalScoringLinkageAudit.layers[key];
                  const label = key === 'theme_score' ? '题材评分' : key === 'theme_stage' ? '题材阶段' : '产业链机会';
                  return (
                    <div className='historical-linkage-layer' key={key}>
                      <strong>{label}</strong>
                      <span>{'记录'} {layer.row_count} / {'实体'} {layer.entity_count}</span>
                      <span>{'证据覆盖'} {layer.evidence_coverage_pct.toFixed(2)}%</span>
                      <span>{'质量'} {Object.entries(layer.quality_status_counts).map(([status, count]) => `${status}:${count}`).join('，') || '-'}</span>
                    </div>
                  );
                })}
              </div>
              <div className='historical-decision-recompute-detail historical-linkage-audit-detail'>
                <span>{'阶段引用一致'} {historicalScoringLinkageAudit.alignment.checks.theme_score_stage_reference_aligned ? '是' : '否'}</span>
                <span>{'版本一致'} {historicalScoringLinkageAudit.alignment.checks.score_versions_consistent && historicalScoringLinkageAudit.alignment.checks.stage_versions_consistent && historicalScoringLinkageAudit.alignment.checks.chain_versions_consistent ? '是' : '否'}</span>
                <span>{'题材—节点关系'} {'当前快照未提供直接关系'}</span>
              </div>
              {historicalScoringLinkageAudit.alignment.issues.length > 0 && (
                <p className='quality-domain-gap'>{'需要关注：'}{historicalScoringLinkageAudit.alignment.issues.join(', ')}</p>
              )}
            </>
          )}
        </div>
          </div>
        </details>
      </section></>}
      {qualityWorkspace === 'coverage' && <>
      <HistoryCoverageMatrix
        quality={quality}
        coverage={coverage}
        loading={loading}
        calendarFeedback={calendarFeedback}
        gapJobs={gapJobs}
        gapJobLoading={gapJobLoading}
        onRefreshCalendar={onRefreshCalendar}
        onCreateGapJob={onCreateGapJob}
        onRunGapJob={onRunGapJob}
      />
      <MarketContextQualityPanel quality={marketContextQuality} jobs={marketContextJobs} jobLoading={marketContextJobLoading} jobError={marketContextJobError} onCreateAudit={onCreateMarketContextAudit} onRerunAudit={onRerunMarketContextAudit} repairJobs={marketContextRepairJobs} repairLoading={marketContextRepairLoading} repairError={marketContextRepairError} onCreateRepair={onCreateMarketContextRepair} onRerunRepair={onRerunMarketContextRepair} />
      <div id='quality-universe-coverage'>
      <UniverseCoveragePanel
        coverage={universeCoverage}
        jobs={universeJobs}
        loading={universeLoading}
        error={universeError}
        onRefresh={onRefreshUniverse}
        onCreateBackfill={onCreateUniverseBackfill}
        onResume={onResumeUniverseJob}
        scope={universeScope}
        marketMetric={universeMarketMetric}
        marketMetricLoading={universeMarketMetricLoading}
        marketMetricSaving={universeMarketMetricSaving}
        onBuildMarketMetric={onBuildUniverseMarketMetric}
        backtestReadiness={backtestReadiness}
        backtestReadinessLoading={backtestReadinessLoading}
        onRefreshBacktestReadiness={onRefreshBacktestReadiness}
      />
      </div>
      <FinancialCoveragePanel
        financial={quality?.financial_coverage}
        exceptionCases={quality?.exceptions?.cases ?? []}
        gapJobs={gapJobs}
        gapJobLoading={gapJobLoading}
        onCreateFinancialGapJob={onCreateFinancialGapJob}
        onRunGapJob={onRunGapJob}
      />
      <div className='quality-integrity-note'>
        <ShieldCheck size={15} />
        <span>{'\u5b57\u6bb5\u5b8c\u6574\u6027\u3001\u6765\u6e90\u6570\u91cf\u548c\u6700\u540e\u5165\u5e93\u65f6\u95f4\u5df2\u6536\u655b\u5230\u4e0a\u65b9\u8986\u76d6\u5361\u7247\u4e2d\uff0c\u4e0d\u518d\u91cd\u590d\u7f57\u5217\u516b\u5f20\u6570\u636e\u8868\u3002'}</span>
      </div>
      </>}
      {qualityWorkspace === 'operations' && <div id='quality-operations' className='quality-workspace-panel' role='tabpanel' aria-labelledby='quality-workspace-tab-operations'>
      <div className='history-quality-job'>
        <div className='quality-job-head'>
          <strong>{'\u6700\u8fd1\u65e5\u884c\u60c5\u66f4\u65b0\u4efb\u52a1'}</strong>
          <span className={'job-state job-state-' + (latest?.status ?? 'idle')}>{latest ? historyJobStatusLabel(latest.status) : '\u6682\u65e0\u8bb0\u5f55'}</span>
        </div>
        {latest ? (
          <>
            <div className='quality-progress-meta'>
              <span>{latest.processed_count} / {latest.total_count} {'\u53ea\u80a1\u7968'}</span>
              <span>{progress}%</span>
            </div>
            <div className='quality-progress-track' aria-label={'\u4efb\u52a1\u8fdb\u5ea6'}>
              <span style={{ width: progress + '%' }} />
            </div>
            <div className='quality-stat-line'>
              <span>{'\u6210\u529f'} {latest.success_count}</span>
              <span>{'\u5931\u8d25'} {latest.failed_count}</span>
              <span>{'\u5199\u5165'} {latest.rows_written} {'\u884c'}</span>
              <span>{'\u6279\u5927\u5c0f'} {latest.batch_size}</span>
            </div>
            <small className='muted'>{historyDate(latest.finished_at ?? latest.started_at ?? latest.requested_at)} - {historyQualityLabel(latest.status)}</small>
          </>
        ) : (
          <p className='muted'>{'\u8fd8\u6ca1\u6709\u65e5\u884c\u60c5\u66f4\u65b0\u4efb\u52a1\uff0c\u5efa\u8bae\u5148\u4f7f\u7528\u540e\u53f0\u4efb\u52a1\u8fdb\u884c\u5c0f\u6279\u66f4\u65b0\u3002'}</p>
        )}
      </div>
      {quality?.data_source_audit && (
        <div className='quality-audit-note'>
          <span>{'\u6700\u8fd1\u6765\u6e90\u5ba1\u8ba1'}</span>
          <strong>{historyQualityLabel(quality.data_source_audit.status)}</strong>
          <small>{historyDate(quality.data_source_audit.finished_at ?? quality.data_source_audit.started_at)}</small>
        </div>
      )}
      <div className='history-quality-orchestration'>
        <div className='quality-job-head'>
          <div>
            <strong>{'\u65e5\u5e38\u6570\u636e\u7f16\u6392'}</strong>
            <small className='muted'>{'\u5f53\u524d\u4e3a\u624b\u52a8\u9a8c\u8bc1\u6a21\u5f0f\uff0c\u4e0d\u4f1a\u81ea\u52a8\u89e6\u53d1\u5168\u5e02\u573a\u66f4\u65b0\u3002'}</small>
          </div>
          <span className={'job-state job-state-' + (pipelineRun?.status ?? 'idle')}>
            {pipelineRun ? pipelineStatusLabel(pipelineRun.status) : '\u6682\u65e0\u8fd0\u884c'}
          </span>
        </div>
        <div className='quality-stat-line'>
          <span>{'\u4efb\u52a1'} {pipelineRun?.task_names?.length ?? 0}</span>
          <span>{'\u4e0a\u6b21\u8fd0\u884c'} {historyDate(pipelineRun?.finished_at ?? pipelineRun?.started_at ?? pipelineRun?.requested_at)}</span>
        </div>
        <div className='quality-stat-line'>
          <span>{'\u81ea\u52a8\u89c4\u5219'} {runtime?.enabled ? '\u5df2\u542f\u7528' : '\u624b\u52a8\u6a21\u5f0f'}</span>
          <span>{'\u4e0b\u6b21\u8fd0\u884c'} {historyDate(runtime?.next_run_at)}</span>
        </div>
        <small className='muted'>{'\u672c\u6b21\u7f16\u6392\u53e3\u5f84\uff1a'}{pipelineProfileLabel}</small>
        <PipelineProgressPanel
          run={pipelineRun}
          financialJob={gapJobs.find((job) => job.table_key === 'stock_financial_v2' && ['queued', 'running'].includes(job.status)) ?? null}
          financialCoverage={quality?.financial_coverage}
          onRetry={retryPipelineRun}
          retryBusy={pipelineLoading}
          onRepairAction={onRepairCloseoutAction}
        />
        {runtime?.last_error && <p className='quality-error'>{runtime.last_error}</p>}
        <button
          type='button'
          className='quiet-button'
          onClick={() => onToggleRuntime(!runtime?.enabled)}
        >
          <RefreshCw size={15} />
          {runtime?.enabled ? '\u6682\u505c\u81ea\u52a8\u66f4\u65b0' : '\u542f\u7528\u5b9a\u65f6\u66f4\u65b0'}
        </button>        {pipelineRun?.error_message && <p className='quality-error'>{pipelineRun.error_message}</p>}
        <button
          type='button'
          className='primary-action'
          disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running'}
          onClick={() => {
            const targetLabel = acceptanceTradeDate ? `，目标日为 ${historyDate(acceptanceTradeDate)}` : '';
            if (window.confirm(`这将按当前规则执行一轮全市场数据更新${targetLabel}，并在同一条任务中完成缺口复核、每日分析快照和投研简报读取，可能需要较长时间。确定继续吗？`)) {
              onStartPipeline(acceptanceTradeDate || undefined, 'daily_closeout');
            }
          }}
        >
          <RefreshCw size={15} />
          {pipelineLoading ? '\u521b\u5efa\u4efb\u52a1\u4e2d' : '\u5f00\u59cb\u4e00\u8f6e\u5168\u5e02\u573a闭环'}
        </button>
        <div className='core-daily-date-control'>
          <label htmlFor='core-daily-trade-date'>验收目标交易日</label>
          <input
            id='core-daily-trade-date'
            type='date'
            value={acceptanceTradeDate}
            max={todayDateValue()}
            onChange={(event) => setAcceptanceTradeDate(event.target.value)}
          />
          <small>该日期同时用于全市场闭环和单日核心更新验收；留空时全市场闭环使用后端当天日期。无源数据的日期会明确阻断，不会自动跳到其他日期。</small>
        </div>
        <button
          type='button'
          className='quiet-button'
          disabled={pipelineLoading || pipelineRun?.status === 'queued' || pipelineRun?.status === 'running' || !acceptanceTradeDate}
          onClick={() => {
            if (window.confirm(`将以 ${historyDate(acceptanceTradeDate)} 为目标日执行一次核心每日更新，并正式写入受治理的市场宽度。是否继续？`)) {
              onStartPipeline(acceptanceTradeDate, 'core_daily');
            }
          }}
        >
          <ShieldCheck size={15} />
          {pipelineLoading ? '\u521b\u5efa\u4efb\u52a1\u4e2d' : '\u5355\u65e5\u6838\u5fc3\u66f4\u65b0\u9a8c\u6536'}
        </button>
      </div>
      </div>}
      {quality && <small className='quality-generated-at'>{'\u9762\u677f\u751f\u6210'} {historyDate(quality.generated_at)}</small>}
    </section>
  );
}



function qualityDomainStatusLabel(status: string | undefined) {
  if (status === 'passed') return '\u901a\u8fc7';
  if (status === 'warning') return '\u9884\u8b66';
  if (status === 'failed') return '\u963b\u65ad';
  if (status === 'missing') return '\u65e0\u6570\u636e';
  if (status === 'pending') return '\u5f85\u8ba1\u7b97';
  return status || '-';
}

function qualityActionLabel(action: string | undefined) {
  const labels: Record<string, string> = {
    none: '\u65e0\u9700\u5904\u7406',
    rerun_target_day: '\u91cd\u8dd1\u76ee\u6807\u65e5\u4e25\u683c\u6821\u9a8c',
    refresh_stock_master: '\u5237\u65b0\u80a1\u7968\u4e3b\u6570\u636e',
    create_financial_gap_job: '\u521b\u5efa\u8d22\u52a1\u7f3a\u53e3\u4efb\u52a1',
    create_coverage_gap_job: '\u521b\u5efa\u884c\u60c5\u8865\u9f50\u4efb\u52a1',
    create_universe_backfill_job: '\u521b\u5efa\u5386\u53f2\u5b87\u5b99\u56de\u586b',
    review_missing_dates: '\u5ba1\u9605\u7f3a\u5931\u4ea4\u6613\u65e5',
    review_source_capability_gap: '\u5ba1\u9605\u6570\u636e\u6e90\u80fd\u529b\u7f3a\u53e3',
    review_source_contract: '\u5ba1\u9605\u6570\u636e\u6e90\u5b57\u6bb5\u5951\u7ea6',
    review_snapshot_quality: '\u5ba1\u9605\u5feb\u7167\u8d28\u91cf',
    refresh_theme_snapshot: '\u5237\u65b0\u9898\u6750\u8bc4\u5206\u5feb\u7167',
    refresh_industry_membership: '\u5237\u65b0\u884c\u4e1a\u6620\u5c04',
    review_quality_evidence: '\u67e5\u770b\u8d28\u91cf\u8bc1\u636e',
  };
  return labels[action || ''] || action || '-';
}

function qualityImpactLabel(scope: string) {
  const labels: Record<string, string> = {
    market_monitoring: '\u5e02\u573a\u76d1\u63a7',
    backtest: '\u56de\u6d4b',
    all_downstream: '\u4e0b\u6e38\u5168\u90e8',
    universe: '\u5e02\u573a\u5b87\u5b99',
    stock_research: '\u4e2a\u80a1\u7814\u7a76',
    stock_scoring: '\u4e2a\u80a1\u8bc4\u5206',
    sector_monitoring: '\u677f\u5757\u76d1\u63a7',
    industry_mapping: '\u884c\u4e1a\u6620\u5c04',
    market_sentiment: '\u5e02\u573a\u60c5\u7eea',
    daily_review: '\u6bcf\u65e5\u590d\u76d8',
    theme_discovery: '\u9898\u6750\u53d1\u73b0',
    evidence_traceability: '\u8bc1\u636e\u8ffd\u6eaf',
    theme_review: '\u9898\u6750\u590d\u76d8',
  };
  return labels[scope] || scope;
}

function qualityDomainStatusClass(status: string | undefined) {
  if (status === 'missing') return 'failed';
  if (status === 'pending') return 'pending_calendar';
  return status || 'pending_calendar';
}
