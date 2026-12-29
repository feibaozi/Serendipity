import { RefreshCw, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import {
  type CoverageGapJob,
  type HistoricalTableQuality,
  type HistoryQualityCoverage,
  type HistoryQualityOverview,
} from '../../api/client';
import {
  historyDate,
  historyJobStatusLabel,
  qualityCoverageStatusLabel,
} from '../../utils/display';
import { AdminTaskDrawer } from './AdminTaskDrawer';

function sourceFactDimensionLabel(dimension: string | undefined) {
  const labels: Record<string, string> = {
    trade_date: '交易日',
    snapshot_date: '快照日',
    report_period: '报告期',
    entity: '实体',
    interval: '有效区间',
    event_date: '事件日',
  };
  return labels[dimension ?? ''] ?? dimension ?? '-';
}

type HistoryCoverageMatrixProps = {
  quality: HistoryQualityOverview | null;
  coverage: HistoryQualityCoverage | null;
  loading: boolean;
  calendarFeedback: string | null;
  gapJobs: CoverageGapJob[];
  gapJobLoading: boolean;
  onRefreshCalendar: () => void;
  onCreateGapJob: (row: HistoricalTableQuality) => void;
  onRunGapJob: (jobId: string) => void;
};

const tableDefinitions: Array<{ key: keyof HistoryQualityOverview['tables']; label: string }> = [
  { key: 'stock_basic_v2', label: '股票基础信息' },
  { key: 'stock_daily_v2', label: '个股日线历史' },
  { key: 'stock_financial_v2', label: '财务指标历史' },
  { key: 'sector_daily_v2', label: '板块日行情历史' },
  { key: 'market_breadth_daily_v2', label: '市场宽度历史' },
  { key: 'market_moneyflow_daily_v2', label: '市场资金流历史' },
  { key: 'news_policy_raw_v2', label: '新闻政策原文' },
  { key: 'market_snapshot_daily_v2', label: '市场日快照' },
  { key: 'theme_score_snapshot_v2', label: '题材评分快照' },
  { key: 'theme_stage_snapshot_v2', label: '题材阶段快照' },
  { key: 'chain_opportunity_snapshot_v2', label: '产业链机会快照' },
];

export function HistoryCoverageMatrix({
  quality,
  coverage,
  loading,
  calendarFeedback,
  gapJobs,
  gapJobLoading,
  onRefreshCalendar,
  onCreateGapJob,
  onRunGapJob,
}: HistoryCoverageMatrixProps) {
  const [selectedGapJob, setSelectedGapJob] = useState<CoverageGapJob | null>(null);
  const sourceFactRows = coverage?.source_facts ?? [];
  const sourceFactSummary = coverage?.source_fact_summary;
  const coverageRows = coverage?.tables ?? [];
  const tableRows = tableDefinitions.map((definition) => ({
    ...definition,
    data: quality?.tables?.[definition.key],
  }));

  return (
    <>
      <div className='quality-coverage-note'>
        <ShieldCheck size={15} />
        <span>已接入交易日历基准：下方覆盖矩阵展示预期开市日、实际入库日和缺口。记录不足时会明确标记，不会当作正常。</span>
      </div>
      <div id='quality-coverage-matrix' className='quality-coverage-matrix' role='tabpanel' aria-labelledby='quality-workspace-tab-coverage'>
        <div className='quality-job-head'>
          <div>
            <strong>数据覆盖矩阵</strong>
            <small className='muted'>当前按全表范围计算，精确缺口可在后续下钻到单股、题材或领域。</small>
          </div>
          <div className='quality-matrix-actions'>
            <button type='button' className='quiet-button' disabled={loading} onClick={onRefreshCalendar}>
              <RefreshCw size={14} />
              {loading ? '更新中' : '更新交易日历'}
            </button>
            <span className={'coverage-status coverage-status-' + (coverage?.calendar?.calendar_status === 'ready' ? 'passed' : 'pending_calendar')}>
              {coverage?.calendar?.calendar_status === 'ready' ? '交易日历已就绪' : '待更新交易日历'}
            </span>
          </div>
        </div>
        {calendarFeedback && <p className='quality-success'>{calendarFeedback}</p>}
        <div className='quality-calendar-summary'>
          <span>交易日历记录 {coverage?.calendar?.row_count?.toLocaleString() ?? 0}</span>
          <span>开市日 {coverage?.calendar?.open_date_count?.toLocaleString() ?? 0}</span>
          <span>官方范围 {historyDate(coverage?.start_date ?? coverage?.calendar?.min_trade_date) + ' ~ ' + historyDate(coverage?.end_date ?? coverage?.calendar?.max_trade_date)}</span>
          <span>最后更新 {historyDate(coverage?.calendar?.latest_fetched_at)}</span>
        </div>
        {sourceFactRows.length > 0 && (
          <section className='source-fact-matrix-panel'>
            <div className='quality-job-head'>
              <div>
                <strong>源事实总览</strong>
                <small className='muted'>先看原始数据是否就绪，再查看下方分表覆盖卡片。</small>
              </div>
              <span className={'coverage-status coverage-status-' + (sourceFactSummary?.status ?? 'pending')}>
                {qualityCoverageStatusLabel(sourceFactSummary?.status)}
              </span>
            </div>
            <div className='source-fact-summary'>
              <span>源事实 {sourceFactSummary?.count ?? sourceFactRows.length} 类</span>
              <span>日常必需 {sourceFactSummary?.required_passed_count ?? 0}/{sourceFactSummary?.required_count ?? 0} 通过</span>
              <span>必需未完整 {sourceFactSummary?.required_incomplete_count ?? 0}</span>
              <span>扩展未完整 {sourceFactSummary?.optional_incomplete_count ?? 0}</span>
            </div>
            <div className='source-fact-table-wrap'>
              <table className='source-fact-table'>
                <thead>
                  <tr><th>源事实</th><th>状态</th><th>用途</th><th>来源策略</th><th>覆盖维度</th><th>覆盖/观测</th><th>最新</th><th>详情</th></tr>
                </thead>
                <tbody>
                  {sourceFactRows.map((row) => {
                    const coverageText = typeof row.covered_date_count === 'number' && typeof row.expected_date_count === 'number'
                      ? `${row.covered_date_count}/${row.expected_date_count} 日`
                      : typeof row.coverage_pct === 'number'
                        ? `${row.coverage_pct.toFixed(1)}%`
                        : typeof row.covered_observation_count === 'number' && typeof row.expected_observation_count === 'number'
                          ? `${row.covered_observation_count}/${row.expected_observation_count}`
                          : '-';
                    return (
                      <tr key={row.table_key}>
                        <td><strong>{row.label}</strong><small>{row.table_key}</small></td>
                        <td><span className={'coverage-status coverage-status-' + row.coverage_status}>{qualityCoverageStatusLabel(row.coverage_status)}</span></td>
                        <td>{row.required_for_daily ? '日常必需' : '扩展参考'}</td>
                        <td>{row.source_policy}</td>
                        <td>{sourceFactDimensionLabel(row.coverage_dimension)}</td>
                        <td>{coverageText}</td>
                        <td>{historyDate(row.latest_business_date ?? row.latest_ingested_at ?? row.end_date)}</td>
                        <td>
                          <details className='source-fact-details'>
                            <summary>展开</summary>
                            <div>
                              <span>范围：{historyDate(row.start_date)} ~ {historyDate(row.end_date)}</span>
                              <span>行数：{typeof row.row_count === 'number' ? row.row_count.toLocaleString() : '-'}</span>
                              <span>来源数：{row.source_count ?? '-'}</span>
                              <span>缺口：{row.missing_date_count ?? row.missing_observation_count ?? 0}</span>
                              {row.missing_dates?.length ? <span>缺口日期：{row.missing_dates.slice(0, 8).map(historyDate).join('、')}{row.missing_dates.length > 8 ? '…' : ''}</span> : null}
                              {row.quality_note ? <span>说明：{row.quality_note}</span> : null}
                            </div>
                          </details>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
        <div className='quality-coverage-grid'>
          {tableRows.map((row) => {
            const item = coverageRows.find((entry) => entry.table_key === row.key);
            const qualityReview = row.data;
            const status = item?.coverage_status ?? 'calendar_missing';
            const expected = item?.expected_date_count;
            const covered = item?.covered_date_count;
            const missing = item?.missing_date_count;
            const gapJob = gapJobs.find((job) => job.table_key === row.key && String(job.scope?.start_date ?? '') === String(item?.start_date ?? '') && String(job.scope?.end_date ?? '') === String(item?.end_date ?? ''));
            return (
              <article className='quality-coverage-card' key={'coverage-' + row.key}>
                <div className='quality-table-head'>
                  <strong>{row.label}</strong>
                  <span className={'coverage-status coverage-status-' + status}>{qualityCoverageStatusLabel(status)}</span>
                </div>
                <div className='quality-stat-line'>
                  <span>已覆盖 {typeof covered === 'number' ? covered + '天' : '-'}</span>
                  <span>期待 {typeof expected === 'number' ? expected + '天' : '-'}</span>
                  <span>覆盖率 {typeof item?.coverage_pct === 'number' ? item.coverage_pct.toFixed(1) + '%' : '-'}</span>
                </div>
                <div className='quality-stat-line'>
                  <span>缺口 {typeof missing === 'number' ? missing + '天' : '暂无可计算区间'}</span>
                  <span>范围 {historyDate(item?.start_date) + ' ~ ' + historyDate(item?.end_date)}</span>
                </div>
                {item?.missing_dates?.length ? (
                  <small className='coverage-gap-list'>缺失日：{item.missing_dates.slice(0, 8).map(historyDate).join('、')}{item.missing_dates.length > 8 ? '…' : ''}</small>
                ) : (
                  <small className='coverage-gap-list muted'>{item?.coverage_status === 'passed' ? '范围内无缺失' : '待交易日历或有效数据'}</small>
                )}
                {item?.not_applicable_date_count ? (
                  <small className='coverage-gap-list'>
                    {`不适用 ${item.not_applicable_date_count} 天`}
                    {item.not_applicable_dates?.length ? `：${item.not_applicable_dates.slice(0, 8).map(historyDate).join('、')}${item.not_applicable_dates.length > 8 ? '…' : ''}` : ''}
                    {item.date_scope_note ? `。${item.date_scope_note}` : ''}
                  </small>
                ) : null}
                <div className='quality-stat-line'>
                  <span>实际行数 {row.data ? row.data.row_count.toLocaleString() + ' 行' : '-'}</span>
                  <span>来源 {row.data?.source_count ?? 0}</span>
                  <span>最后入库 {historyDate(row.data?.latest_update_at ?? row.data?.latest_fetched_at ?? row.data?.latest_created_at ?? row.data?.latest_updated_at)}</span>
                </div>
                {row.key === 'stock_daily_v2' && row.data?.quality_counts && (
                  <small className='coverage-gap-list'>
                    质量分布：{Object.entries(row.data?.quality_counts ?? {}).map(([status, count]) => `${status} ${count}`).join(' · ')}
                  </small>
                )}
                {row.key === 'stock_daily_v2' && (qualityReview?.quality_review_row_count ?? 0) > 0 && (
                  <details className='quality-review-details'>
                    <summary>查看非通过行情记录（{qualityReview?.quality_review_row_count ?? 0} 条{qualityReview?.quality_review_truncated ? '，仅展示前 500 条' : ''}）</summary>
                    <div className='quality-review-table-wrap'>
                      <table className='quality-review-table'>
                        <thead><tr><th>交易日</th><th>代码</th><th>名称</th><th>来源</th><th>质量</th><th>收盘</th><th>成交量</th></tr></thead>
                        <tbody>
                          {(qualityReview?.quality_review_rows ?? []).map((reviewRow, index) => (
                            <tr key={`${String(reviewRow.trade_date ?? '')}-${String(reviewRow.stock_code ?? '')}-${String(reviewRow.source_id ?? '')}-${index}`}>
                              <td>{historyDate(String(reviewRow.trade_date ?? ''))}</td>
                              <td>{String(reviewRow.stock_code ?? '-')}</td>
                              <td>{String(reviewRow.stock_name ?? '-')}</td>
                              <td>{String(reviewRow.source_id ?? '-')}</td>
                              <td>{String(reviewRow.quality_status ?? '-')}</td>
                              <td>{reviewRow.close == null ? '-' : String(reviewRow.close)}</td>
                              <td>{reviewRow.volume == null ? '-' : String(reviewRow.volume)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}
                {row.key === 'chain_opportunity_snapshot_v2' && row.data && (
                  <small className='coverage-gap-list'>
                    A 股映射 {row.data.latest_mapping_present_count ?? 0}/{row.data.latest_mapping_row_count ?? 0}
                    {' · 最新日'} {typeof row.data.latest_mapping_coverage_pct === 'number' ? row.data.latest_mapping_coverage_pct.toFixed(1) + '%' : '-'}
                    {' · 全历史'} {typeof row.data.mapping_coverage_pct === 'number' ? row.data.mapping_coverage_pct.toFixed(1) + '%' : '-'}
                  </small>
                )}
                {row.key === 'sector_daily_v2' && row.data?.amount_status === 'not_provided_by_source' && (
                  <small className='coverage-gap-list'>成交额：当前主源未提供；已保存成交量和换手率</small>
                )}
                {typeof missing === 'number' && missing > 0 && (
                  <div className='coverage-gap-actions'>
                    {row.key === 'stock_daily_v2' ? (
                      <button
                        type='button'
                        className='quiet-button'
                        disabled={gapJobLoading || gapJob?.status === 'queued' || gapJob?.status === 'running'}
                        onClick={() => onCreateGapJob(item as HistoricalTableQuality)}
                      >
                        <RefreshCw size={14} />
                        创建补齐任务
                      </button>
                    ) : (
                      <span className='coverage-gap-manual'>当前仅支持缺口审阅</span>
                    )}
                    {gapJob && (
                      <div className='coverage-gap-job admin-task-row-actions'>
                        <span>最近任务：{historyJobStatusLabel(gapJob.status)}</span>
                        <button type='button' className='text-button' onClick={() => setSelectedGapJob(gapJob)}>查看任务详情</button>
                        {['queued', 'failed', 'partial'].includes(gapJob.status) && row.key === 'stock_daily_v2' && (
                          <button type='button' className='text-button' disabled={gapJobLoading} onClick={() => onRunGapJob(gapJob.job_id)}>
                            {gapJob.status === 'queued' ? '执行补齐' : '重试补齐'}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </div>
      <AdminTaskDrawer open={Boolean(selectedGapJob)} title='数据缺口补齐任务' subtitle={selectedGapJob?.job_id} onClose={() => setSelectedGapJob(null)}>
        {selectedGapJob && (
          <>
            <div className='admin-task-drawer-summary'>
              <span>状态：{historyJobStatusLabel(selectedGapJob.status)}</span>
              <span>数据表：{selectedGapJob.table_key}</span>
              <span>市场：{selectedGapJob.market}</span>
              <span>缺口日期：{selectedGapJob.missing_dates?.length ? selectedGapJob.missing_dates.map(historyDate).join('、') : '无'}</span>
              <span>进度：{selectedGapJob.processed_count} / {selectedGapJob.total_count}</span>
              <span>成功 {selectedGapJob.success_count} · 失败 {selectedGapJob.failed_count} · 写入 {selectedGapJob.rows_written}</span>
            </div>
            {selectedGapJob.error_message && <p className='admin-task-drawer-warning'>{selectedGapJob.error_message}</p>}
            <pre className='admin-task-drawer-json'>{JSON.stringify({ scope: selectedGapJob.scope, summary: selectedGapJob.summary }, null, 2)}</pre>
          </>
        )}
      </AdminTaskDrawer>
    </>
  );
}
