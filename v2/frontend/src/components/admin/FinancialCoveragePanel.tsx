import { useState } from 'react';
import {
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import {
  type CoverageGapJob,
  type DataExceptionCase,
  type FinancialCoverageSummary,
} from '../../api/client';
import {
  historyDate,
  historyJobStatusLabel,
  recordValue,
  textValue,
} from '../../utils/display';
import { AdminTaskDrawer } from './AdminTaskDrawer';

function financialCoverageStatusLabel(status: string | undefined) {
  if (status === 'passed') return '正常';
  if (status === 'warning') return '预警';
  if (status === 'failed') return '异常';
  if (status === 'stock_universe_missing') return '待补股票宇宙';
  if (status === 'no_due_period') return '暂无到期报告期';
  return '待计算';
}

type FinancialCoveragePanelProps = {
  financial?: FinancialCoverageSummary;
  exceptionCases: DataExceptionCase[];
  gapJobs: CoverageGapJob[];
  gapJobLoading: boolean;
  onCreateFinancialGapJob: (stockCodes?: string[]) => void;
  onRunGapJob: (jobId: string) => void;
};

export function FinancialCoveragePanel({
  financial,
  exceptionCases,
  gapJobs,
  gapJobLoading,
  onCreateFinancialGapJob,
  onRunGapJob,
}: FinancialCoveragePanelProps) {
  const [selectedJob, setSelectedJob] = useState<CoverageGapJob | null>(null);
  if (!financial) return null;

  const financialBoundaryCases = exceptionCases.filter(
    (item) => item.object_type === 'stock_financial'
      && item.exception_type === 'individual_boundary'
      && item.resolution_state === 'confirmed',
  );
  const financialEffectiveCoverage = financial.effective_coverage_pct;
  const financialUnresolvedGapCount = financial.unresolved_gap_count ?? 0;
  const financialGapJob = gapJobs.find((job) => job.table_key === 'stock_financial_v2');
  const financialJobScope = recordValue(financialGapJob?.scope);
  const financialJobSummary = recordValue(financialGapJob?.summary);
  const financialJobCoverageAfter = recordValue(financialJobSummary?.coverage_after);
  const globalFinancialPeriods = (financial.report_periods ?? [])
    .map((row) => textValue(row.report_period, ''))
    .filter(Boolean)
    .sort();
  const globalFinancialRange = globalFinancialPeriods.length
    ? `${globalFinancialPeriods[0]} ~ ${globalFinancialPeriods[globalFinancialPeriods.length - 1]}`
    : '-';
  const financialJobRange = financialJobScope
    ? `${textValue(financialJobScope.start_period)} ~ ${textValue(financialJobScope.end_period)}`
    : null;
  const financialJobCoverage = typeof financialJobCoverageAfter?.coverage_pct === 'number'
    ? `${financialJobCoverageAfter.coverage_pct.toFixed(2)}%`
    : null;
  const financialFailedPeriods = Array.isArray(financialJobSummary?.failed_periods)
    ? financialJobSummary.failed_periods
      .map((item) => textValue(recordValue(item)?.period, ''))
      .filter(Boolean)
    : [];
  const financialMissingCells = Array.isArray(financialJobSummary?.source_missing_cells)
    ? financialJobSummary.source_missing_cells
      .map((item) => recordValue(item))
      .filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
  const financialFailedSymbols = Array.from(new Set(
    financialMissingCells
      .map((item) => textValue(item.stock_code, ''))
      .filter(Boolean),
  ));
  const excludedFinancialSymbols = new Set(financial.fully_excluded_stock_codes ?? []);
  const resolvedFinancialFailedSymbols = financialFailedSymbols.filter((symbol) => excludedFinancialSymbols.has(symbol));
  const actionableFinancialFailedSymbols = financialFailedSymbols.filter((symbol) => !excludedFinancialSymbols.has(symbol));
  const financialJobReconciled = Boolean(
    financialGapJob
      && financialFailedSymbols.length > 0
      && actionableFinancialFailedSymbols.length === 0,
  );
  const financialJobDisplayStatus = financialJobReconciled
    ? '已结案（当前规则排除）'
    : financialGapJob
      ? historyJobStatusLabel(financialGapJob.status)
      : null;

  return (
    <section id='quality-financial' className='financial-coverage-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>财务数据覆盖</strong>
          <small className='muted'>全局质量范围：{globalFinancialRange}，回放时点：{historyDate(financial.as_of)}，规则 {financial.rule_version}</small>
        </div>
        <span className={'coverage-status coverage-status-' + financial.coverage_status}>
          {financialCoverageStatusLabel(financial.coverage_status)}
        </span>
      </div>
      <div className='financial-coverage-metrics'>
        <div className='quality-overview-card'>
          <span>应有单元</span>
          <strong>{financial.universe_ready ? financial.expected_cell_count.toLocaleString() : '-'}</strong>
          <small>{financial.eligible_stock_count.toLocaleString()} 只股票 / {financial.due_report_period_count} 个到期报告期</small>
        </div>
        <div className='quality-overview-card'>
          <span>有效覆盖率</span>
          <strong>{typeof financialEffectiveCoverage === 'number' ? financialEffectiveCoverage.toFixed(2) + '%' : '-'}</strong>
          <small>
            可用 {financial.usable_cell_count.toLocaleString()} 个单元
            {typeof financial.raw_coverage_pct === 'number' ? ` · 原始 ${financial.raw_coverage_pct.toFixed(2)}%` : ''}
          </small>
        </div>
        <div className='quality-overview-card'>
          <span>核心字段完整率</span>
          <strong>{typeof financial.field_completeness_pct === 'number' ? financial.field_completeness_pct.toFixed(2) + '%' : '-'}</strong>
          <small>字段 {financial.required_fields.join('、')}</small>
        </div>
        <div className='quality-overview-card quality-overview-card-exception'>
          <span>已确认个股边界</span>
          <strong>{Number(financial.confirmed_exception_cell_count ?? 0).toLocaleString()}</strong>
          <small>{Number(financial.confirmed_exception_stock_codes?.length ?? 0).toLocaleString()} 只股票 · 已从有效覆盖排除</small>
        </div>
        <div className='quality-overview-card'>
          <span>到期质量缺口</span>
          <strong className={financialUnresolvedGapCount > 0 ? 'quality-value-pending' : 'quality-value-ready'}>
            {Number(financialUnresolvedGapCount).toLocaleString()}
          </strong>
          <small>缺报 {financial.missing_overdue_count} / 不完整 {financial.reported_incomplete_count} · 已确认边界不计入</small>
        </div>
      </div>
      {financialGapJob && (
        <div className='financial-coverage-scope'>
          <strong>最近一次补齐任务</strong>
          <span>任务范围：{financialJobRange || '全市场缺口'}</span>
          <span>任务状态：{financialJobDisplayStatus}{financialJobReconciled && '；原始失败记录仍保留在审计历史中'}</span>
          <span>{financialJobCoverage ? '本轮范围覆盖率：' + financialJobCoverage : ['queued', 'running'].includes(financialGapJob.status) ? '本轮范围覆盖率：执行中' : '本轮范围覆盖率：待重新计算'}</span>
          {financialJobCoverageAfter && <span>本轮剩余缺口：{Number(financialJobCoverageAfter.detail_count ?? 0).toLocaleString()}</span>}
          <button type='button' className='text-button' onClick={() => setSelectedJob(financialGapJob)}>查看任务详情</button>
        </div>
      )}
      {(financialFailedSymbols.length > 0 || financialFailedPeriods.length > 0) && financialGapJob && (
        <div className='financial-failed-symbols'>
          <div>
            <strong>本轮未返回的财务单元</strong>
            {financialFailedSymbols.length > 0 && <span>股票：{financialFailedSymbols.join('、')}</span>}
            {financialFailedPeriods.length > 0 && <span>报告期：{financialFailedPeriods.join('、')}</span>}
            {resolvedFinancialFailedSymbols.length > 0 && <small>当前规则已按上市日期排除：{resolvedFinancialFailedSymbols.join('、')}</small>}
          </div>
          {actionableFinancialFailedSymbols.length > 0 ? (
            <button type='button' className='quiet-button' disabled={gapJobLoading} onClick={() => onCreateFinancialGapJob(actionableFinancialFailedSymbols)}>
              <RefreshCw size={14} />
              定向重试仍有缺口的股票
            </button>
          ) : (
            <small className='financial-failed-resolved'>当前失败记录均已被新规则排除，无需重试</small>
          )}
        </div>
      )}
      <AdminTaskDrawer open={Boolean(selectedJob)} title='财务数据补齐任务' subtitle={selectedJob?.job_id} onClose={() => setSelectedJob(null)}>
        {selectedJob && (
          <>
            <div className='admin-task-drawer-summary'>
              <span>状态：{financialJobDisplayStatus}</span>
              <span>范围：{financialJobRange || '全市场缺口'}</span>
              <span>进度：{selectedJob.processed_count} / {selectedJob.total_count} 只股票</span>
              <span>成功 {selectedJob.success_count} · 失败 {selectedJob.failed_count} · 写入 {selectedJob.rows_written}</span>
              {financialJobCoverage && <span>本轮覆盖率：{financialJobCoverage}</span>}
            </div>
            {selectedJob.error_message && <p className='admin-task-drawer-warning'>{selectedJob.error_message}</p>}
            <pre className='admin-task-drawer-json'>{JSON.stringify({ scope: selectedJob.scope, summary: selectedJob.summary }, null, 2)}</pre>
          </>
        )}
      </AdminTaskDrawer>
      <div className='quality-stat-line'>
        <span>最新公告 {historyDate(financial.latest_announce_date)}</span>
        <span>最新入库 {historyDate(financial.latest_fetched_at)}</span>
        <span>来源故障 {financial.source_failed_count}</span>
        <span>必需字段 {financial.required_fields.length} 个</span>
      </div>
      <p className='quality-coverage-note'><ShieldCheck size={15} /><span>{financial.quality_note}</span></p>
      {financial.detail_count > 0 && financial.universe_ready && (
        <div className='coverage-gap-actions'>
          <button type='button' className='quiet-button' disabled={gapJobLoading || financialGapJob?.status === 'queued' || financialGapJob?.status === 'running'} onClick={() => onCreateFinancialGapJob()}>
            <RefreshCw size={14} />
            创建财务补齐任务
          </button>
          {financialGapJob && (
            <small className='coverage-gap-job'>
              最近任务：{financialJobDisplayStatus}
              {['queued', 'running'].includes(financialGapJob.status) && <span>{' · '}{Number(financialGapJob.processed_count ?? 0).toLocaleString()} / {Number(financialGapJob.total_count ?? 0).toLocaleString()} 只股票{' · 成功 '}{Number(financialGapJob.success_count ?? 0).toLocaleString()}{' · 失败 '}{Number(financialGapJob.failed_count ?? 0).toLocaleString()}</span>}
              {['queued', 'failed', 'partial'].includes(financialGapJob.status) && (
                <button type='button' className='text-button' disabled={gapJobLoading} onClick={() => onRunGapJob(financialGapJob.job_id)}>
                  {financialGapJob.status === 'queued' ? '执行财务补齐' : '重试财务补齐'}
                </button>
              )}
            </small>
          )}
        </div>
      )}
      {financial.details.length > 0 ? (
        <details className='financial-coverage-details'>
          <summary>查看首批缺口明细{financial.details_truncated ? '（已截取）' : ''}</summary>
          <div className='financial-detail-list'>
            {financial.details.slice(0, 8).map((detail) => (
              <div className='financial-detail-row' key={detail.stock_code + '-' + detail.report_period}>
                <strong>{detail.stock_code} {detail.stock_name || ''}</strong>
                <span>{detail.report_period}</span>
                <span>应披露 {historyDate(detail.expected_due_date)}</span>
                <span>{financialCoverageStatusLabel(detail.status)}</span>
                <small>{detail.missing_fields.length ? '缺失：' + detail.missing_fields.join('、') : detail.reason || '-'}</small>
              </div>
            ))}
          </div>
        </details>
      ) : (
        <small className='coverage-gap-list muted'>当前范围内没有需要下钻的财务缺口。</small>
      )}
      {financialBoundaryCases.length > 0 && (
        <details className='financial-coverage-details financial-boundary-details'>
          <summary>查看已确认个股边界证据（{financialBoundaryCases.length} 条案例 / {Number(financial.confirmed_exception_cell_count ?? 0).toLocaleString()} 个单元）</summary>
          <div className='financial-detail-list'>
            {financialBoundaryCases.map((item) => {
              const scope = recordValue(item.scope) ?? {};
              const fieldScope = recordValue(scope.field_scope) ?? {};
              const cells = Array.isArray(fieldScope.cells) ? fieldScope.cells.map(recordValue).filter((cell): cell is Record<string, unknown> => Boolean(cell)) : [];
              const sourceIds = Array.isArray(scope.source_ids) ? scope.source_ids.map(String) : [];
              return (
                <div className='financial-detail-row financial-boundary-row' key={item.case_id}>
                  <strong>{item.object_key}</strong>
                  <span>报告期 {cells.map((cell) => textValue(cell.report_period)).filter(Boolean).join('、') || textValue(fieldScope.report_periods, '-')}</span>
                  <span>字段 {cells.map((cell) => textValue(cell.field)).filter(Boolean).join('、') || textValue(fieldScope.fields, '-')}</span>
                  <small>来源 {sourceIds.join('、') || '已登记证据'} · 最后核验 {historyDate(item.last_checked_at)}</small>
                  <details className='financial-boundary-evidence'>
                    <summary>查看证据</summary>
                    <pre>{JSON.stringify({ case_id: item.case_id, evidence_ids: item.evidence_ids, evidence: scope.evidence ?? null }, null, 2)}</pre>
                  </details>
                </div>
              );
            })}
          </div>
        </details>
      )}
    </section>
  );
}
