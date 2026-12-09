import { useEffect, useState } from 'react';
import { Search, ShieldCheck } from 'lucide-react';
import {
  type MarketContextCrossSourceCategoryReport,
  type MarketContextCrossSourceReport,
  type MarketContextQuality,
  type MarketContextSourceProbeCandidate,
  type MarketContextSourceProbeJob,
  type MarketContextSourceProbeResult,
  type MarketContextSourceBaseline,
} from '../../api/client';
import { historyDate, recordValue, textValue } from '../../utils/display';
import { AdminTaskDrawer } from './AdminTaskDrawer';
import {
  sourceComparisonStatusClass,
  sourceComparisonStatusLabel,
  sourceProbeCategoryLabel,
  sourceProbeStatusLabel,
} from '../../utils/sourceGovernance';

function numberValue(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '' || value === '-') return '-';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

export function MarketContextCrossSourceReportPanel({ report }: { report?: MarketContextCrossSourceReport }) {
  if (!report) return null;
  return (
    <div className='market-context-cross-report'>
      <div className='market-context-cross-report-head'>
        <div>
          <strong>跨源差异报告</strong>
          <small className='muted'>只读证据，不会写入正式事实表；行业数值在建立跨源身份映射前只比较覆盖。</small>
        </div>
        <span className={'coverage-status coverage-status-' + sourceComparisonStatusClass(report.status)}>
          {sourceComparisonStatusLabel(report.status)}
        </span>
      </div>
      {report.status === 'ready_with_warnings' && (
        <small className='market-context-cross-note'>至少一个主数据源可用；第二数据源只用于增强校验，失败不会阻断业务链路。</small>
      )}
      <div className='market-context-cross-report-grid'>
        {report.categories.map((category: MarketContextCrossSourceCategoryReport) => {
          const rows = category.rows ?? [];
          const mismatchRows = rows.filter((row) => row.status === 'mismatch').slice(0, 5);
          const operationalStatus = category.operational_status ?? category.status;
          const usableSourceIds = category.usable_source_ids ?? [];
          return (
            <article className='market-context-cross-card' key={category.category}>
              <div className='quality-table-head'>
                <strong>{sourceProbeCategoryLabel(category.category)}</strong>
                <span className={'coverage-status coverage-status-' + sourceComparisonStatusClass(operationalStatus)}>
                  {sourceComparisonStatusLabel(operationalStatus)}
                </span>
              </div>
              {category.operational_note && <small className='market-context-cross-note'>{category.operational_note}</small>}
              <small className='market-context-cross-basis'>跨源比较状态：{sourceComparisonStatusLabel(category.status)}</small>
              {usableSourceIds.length > 0 && <small className='market-context-cross-basis'>可用来源：{usableSourceIds.join('、')}</small>}
              <small className='market-context-cross-basis'>比较口径：{category.comparison_basis}</small>
              <div className='market-context-cross-sources'>
                {category.coverage_by_source.map((source) => (
                  <span key={source.source_id}>{source.provider} {numberValue(source.coverage_pct, 1)}%</span>
                ))}
              </div>
              {typeof category.common_pair_count === 'number' && (
                <small className='market-context-cross-basis'>共同股票/日期对：{category.common_pair_count}，差异：{category.mismatch_count ?? 0}</small>
              )}
              {typeof category.mismatch_count === 'number' && category.category === 'broken_board' && (
                <small className='market-context-cross-basis'>逐日数量差异：{category.mismatch_count} 个交易日</small>
              )}
              {category.value_comparison_note && <small className='market-context-cross-note'>{category.value_comparison_note}</small>}
              {(category.source_blockers ?? []).map((blocker) => (
                <small className='market-context-cross-blocker' key={category.category + blocker.source_id}>
                  {blocker.provider}：{blocker.failure_kind === 'network_blocked' ? '网络/TLS 或权限阻断' : '来源请求失败'}；{blocker.message}
                </small>
              ))}
              {mismatchRows.length > 0 && (
                <div className='market-context-cross-mismatch-list'>
                  {mismatchRows.map((row, index) => {
                    const sourceCounts = recordValue(row.source_counts);
                    return (
                      <div key={category.category + '-mismatch-' + index}>
                        <strong>{historyDate(textValue(row.trade_date, ''))}</strong>
                        <span>{sourceCounts ? Object.entries(sourceCounts).map(([source, value]) => source + ': ' + value).join(' / ') : '存在数值差异'}</span>
                      </div>
                    );
                  })}
                </div>
              )}
              {!mismatchRows.length && category.status === 'passed' && <small className='market-context-cross-note'>共同样本在当前容差内一致。</small>}
            </article>
          );
        })}
      </div>
    </div>
  );
}

export function MarketContextSourceProbePanel({ quality, candidates, jobs, loading, error, onCreate, onRerun }: {
  quality: MarketContextQuality | null;
  candidates: MarketContextSourceProbeCandidate[];
  jobs: MarketContextSourceProbeJob[];
  loading: boolean;
  error: string | null;
  onCreate: (startDate: string, endDate: string, candidateIds: string[], symbols: string[]) => void;
  onRerun: (jobId: string) => void;
}) {
  const [startDate, setStartDate] = useState(quality?.start_date ?? '');
  const [endDate, setEndDate] = useState(quality?.end_date ?? '');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [symbolsText, setSymbolsText] = useState('000001,600519,300750');
  const [selectedJob, setSelectedJob] = useState<MarketContextSourceProbeJob | null>(null);

  useEffect(() => {
    setStartDate(quality?.start_date ?? '');
    setEndDate(quality?.end_date ?? '');
  }, [quality?.start_date, quality?.end_date]);

  useEffect(() => {
    if (candidates.length && selectedIds.length === 0) {
      setSelectedIds(candidates.map((candidate) => candidate.candidate_id));
    }
  }, [candidates, selectedIds.length]);

  const rangeError = !quality
    ? '等待市场上下文质量范围'
    : !startDate || !endDate
      ? '请选择开始日期和结束日期'
      : startDate > endDate
        ? '开始日期不能晚于结束日期'
        : selectedIds.length === 0
          ? '至少选择一个候选来源'
          : null;
  const activeJob = jobs.find((job) => job.status === 'queued' || job.status === 'running');

  function submit() {
    if (rangeError || activeJob) return;
    const symbols = symbolsText.split(',').map((item) => item.trim()).filter(Boolean).slice(0, 10);
    if (!symbols.length) return;
    if (!window.confirm('将按所选日期和候选来源执行只读校验，不会写入任何行情、宽度、板块或快照事实表。是否继续？')) return;
    onCreate(startDate, endDate, selectedIds, symbols);
  }

  return (
    <section className='market-context-source-probe-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>历史第二数据源只读校验</strong>
          <small className='muted'>验证炸板、板块历史和观察股票日线的覆盖与字段，不改变当前主数据源和准入门槛。</small>
        </div>
        <span className='coverage-status coverage-status-pending'>只读</span>
      </div>
      <div className='market-context-repair-controls'>
        <label><span>校验开始日</span><input type='date' value={startDate} min={quality?.start_date ?? undefined} max={quality?.end_date ?? undefined} onChange={(event) => setStartDate(event.target.value)} /></label>
        <label><span>校验结束日</span><input type='date' value={endDate} min={quality?.start_date ?? undefined} max={quality?.end_date ?? undefined} onChange={(event) => setEndDate(event.target.value)} /></label>
        <label className='market-context-source-symbols'><span>观察股票代码</span><input type='text' value={symbolsText} onChange={(event) => setSymbolsText(event.target.value)} placeholder='000001,600519,300750' /></label>
        <button type='button' className='quiet-button' disabled={loading || Boolean(activeJob) || Boolean(rangeError)} onClick={submit}>
          <Search size={15} />
          {loading || activeJob ? '校验进行中' : '开始只读校验'}
        </button>
      </div>
      {rangeError && <small className='market-context-repair-range-error'>{rangeError}</small>}
      <div className='market-context-source-candidates'>
        {candidates.map((candidate) => (
          <label className='market-context-source-candidate' key={candidate.candidate_id}>
            <input type='checkbox' checked={selectedIds.includes(candidate.candidate_id)} onChange={() => setSelectedIds((previous) => previous.includes(candidate.candidate_id) ? previous.filter((item) => item !== candidate.candidate_id) : [...previous, candidate.candidate_id])} />
            <span><strong>{sourceProbeCategoryLabel(candidate.category)}</strong><small>{candidate.label}</small></span>
          </label>
        ))}
      </div>
      {error && <p className='quality-error'>{error}</p>}
      {!jobs.length && <p className='muted'>暂无历史第二数据源校验记录</p>}
      {[...jobs].sort((left, right) => right.requested_at.localeCompare(left.requested_at)).slice(0, 5).map((job) => {
        const total = Math.max(0, Number(job.total_probe_count ?? 0));
        const processed = Math.max(0, Number(job.processed_probe_count ?? 0));
        const progress = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0;
        const crossSourceReport = job.summary?.cross_source_report;
        const operationalStatus = crossSourceReport?.status;
        const displayStatus = operationalStatus && operationalStatus !== 'pending' ? operationalStatus : job.status;
        const statusClass = job.status === 'succeeded' ? 'passed' : job.status === 'partial' ? 'warning' : job.status === 'failed' ? 'failed' : 'pending';
        return (
          <article className='market-context-job-row' key={job.job_id}>
            <div className='market-context-job-row-head'>
              <div>
                <strong>{operationalStatus && operationalStatus !== 'pending' ? '业务状态：' + sourceComparisonStatusLabel(operationalStatus) : sourceProbeStatusLabel(job.status)}</strong>
                <small>{job.job_id}{operationalStatus && operationalStatus !== 'pending' ? ' · 候选源任务：' + sourceProbeStatusLabel(job.status) : ''}</small>
              </div>
              <span className={'coverage-status coverage-status-' + (job.status === 'queued' || job.status === 'running' ? statusClass : sourceComparisonStatusClass(displayStatus))}>
                {job.status === 'queued' || job.status === 'running' ? progress + '%' : sourceComparisonStatusLabel(displayStatus)}
              </span>
            </div>
            <div className='market-context-job-meta'>
              <span>{historyDate(job.start_date)} ~ {historyDate(job.end_date)}</span>
              <span>{processed} / {total} 个候选来源</span>
              <span>通过 {job.passed_count}</span><span>部分 {job.partial_count}</span><span>失败 {job.failed_count}</span>
            </div>
            <div className='admin-task-row-actions'>
              <button type='button' className='text-button' onClick={() => setSelectedJob(job)}>查看任务详情</button>
              {(job.status === 'partial' || job.status === 'failed') && <button type='button' className='text-button' disabled={loading || Boolean(activeJob)} onClick={() => onRerun(job.job_id)}>重新校验</button>}
            </div>
          </article>
        );
      })}
      <AdminTaskDrawer
        open={Boolean(selectedJob)}
        title='历史第二数据源只读校验'
        subtitle={selectedJob?.job_id}
        onClose={() => setSelectedJob(null)}
      >
        {selectedJob && (() => {
          const selectedSummary = selectedJob.summary;
          const selectedReport = selectedSummary.cross_source_report;
          const selectedResults = selectedSummary.results ?? [];
          const selectedTotal = Math.max(0, Number(selectedJob.total_probe_count ?? 0));
          const selectedProcessed = Math.max(0, Number(selectedJob.processed_probe_count ?? 0));
          const selectedProgress = selectedTotal > 0 ? Math.min(100, Math.round((selectedProcessed / selectedTotal) * 100)) : (selectedJob.status === 'queued' ? 0 : 100);
          return (
            <>
              <div className='admin-task-drawer-summary'>
                <span>状态：{sourceProbeStatusLabel(selectedJob.status)}</span>
                <span>范围：{historyDate(selectedJob.start_date)} ~ {historyDate(selectedJob.end_date)}</span>
                <span>候选来源：{selectedProcessed} / {selectedTotal}</span>
                <span>通过 {selectedJob.passed_count} · 部分 {selectedJob.partial_count} · 失败 {selectedJob.failed_count}</span>
                {selectedJob.active_candidate_label && <span>当前来源：{selectedJob.active_candidate_label}</span>}
              </div>
              <div className='market-context-job-progress' aria-label={'探针进度 ' + selectedProgress + '%'}><span style={{ width: selectedProgress + '%' }} /></div>
              {selectedResults.length > 0 && (
                <section className='admin-task-drawer-section'>
                  <strong>来源结果</strong>
                  {selectedResults.map((result: MarketContextSourceProbeResult) => (
                    <div className='admin-task-drawer-list-item' key={selectedJob.job_id + '-' + result.candidate_id}>
                      <span>{result.label}</span>
                      <span className={'pill pill-' + (result.status === 'passed' ? 'passed' : result.status === 'failed' ? 'failed' : 'degraded')}>{sourceProbeStatusLabel(result.status)}</span>
                      <small>请求覆盖 {numberValue(result.request_coverage_pct, 1)}% · 日期覆盖 {numberValue(result.event_date_coverage_pct, 1)}% · 字段 {result.missing_required_fields.length ? '缺 ' + result.missing_required_fields.join(', ') : '完整'}</small>
                    </div>
                  ))}
                </section>
              )}
              {selectedReport && <section className='admin-task-drawer-section'><strong>跨源结论</strong><span>{sourceComparisonStatusLabel(selectedReport.status)}</span><small>对比类别 {selectedReport.categories?.length ?? 0} · 差异 {selectedReport.mismatch_count ?? 0}</small></section>}
              {selectedJob.error_message && <p className='admin-task-drawer-warning'>{selectedJob.error_message}</p>}
              <pre className='admin-task-drawer-json'>{JSON.stringify(selectedSummary, null, 2)}</pre>
            </>
          );
        })()}
      </AdminTaskDrawer>
    </section>
  );
}

export function MarketContextSourceBaselinePanel({ jobs, baselines, loading, error, onApprove }: {
  jobs: MarketContextSourceProbeJob[];
  baselines: MarketContextSourceBaseline[];
  loading: boolean;
  error: string | null;
  onApprove: (jobId: string, selections: Array<{ category: string; primarySourceId: string }>) => void;
}) {
  const latestCompletedJob = jobs.find((job) => {
    const report = job.summary?.cross_source_report;
    return job.status !== 'queued' && job.status !== 'running' && Boolean(report?.categories?.length);
  });
  const report = latestCompletedJob?.summary?.cross_source_report;
  const categories = (report?.categories ?? []).filter((category) => ['broken_board', 'market_breadth', 'sector_daily', 'watch_quotes'].includes(category.category));
  const [selectedSources, setSelectedSources] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!latestCompletedJob) {
      setSelectedSources({});
      return;
    }
    const next: Record<string, string> = {};
    for (const category of categories) {
      const usable = category.usable_source_ids ?? [];
      next[category.category] = usable.find((sourceId) => sourceId.startsWith('tushare/')) ?? usable[0] ?? '';
    }
    setSelectedSources(next);
  }, [latestCompletedJob?.job_id]);

  const expectedDateCount = report?.expected_dates?.length ?? 0;
  const requiredCategoriesReady = ['broken_board', 'sector_daily', 'watch_quotes'].every((category) => {
    const item = categories.find((candidate) => candidate.category === category);
    return Boolean(item && ['ready', 'ready_with_warnings'].includes(item.operational_status ?? ''));
  });
  const selectionComplete = ['broken_board', 'sector_daily', 'watch_quotes'].every((category) => Boolean(selectedSources[category]));
  const selectedBreadth = selectedSources.market_breadth;
  const breadthCategory = categories.find((category) => category.category === 'market_breadth');
  const breadthReady = !selectedBreadth || Boolean(breadthCategory && ['ready', 'ready_with_warnings'].includes(breadthCategory.operational_status ?? ''));
  const canApprove = Boolean(latestCompletedJob && expectedDateCount >= 21 && requiredCategoriesReady && selectionComplete && breadthReady && !loading);

  function approve() {
    if (!latestCompletedJob || !canApprove) return;
    onApprove(latestCompletedJob.job_id, Object.entries(selectedSources).map(([category, primarySourceId]) => ({ category, primarySourceId })));
  }

  return (
    <section className='market-context-source-baseline-panel'>
      <div className='quality-job-head'>
        <div><strong>V2 主源质量基线</strong><small className='muted'>基于完整只读探针显式确认主源；只保存治理证据，不写入行情事实表。</small></div>
        <span className='coverage-status coverage-status-pending'>需人工确认</span>
      </div>
      {baselines.length > 0 ? <div className='market-context-baseline-list'>{baselines.slice(0, 3).map((baseline) => (
        <article className='market-context-baseline-card' key={baseline.category}>
          <div className='quality-table-head'><strong>{sourceProbeCategoryLabel(baseline.category)}</strong><span className={'coverage-status coverage-status-' + sourceComparisonStatusClass(baseline.operational_status)}>{sourceComparisonStatusLabel(baseline.operational_status)}</span></div>
          <small>主源：{baseline.primary_source_id}</small>
          <small>证据区间：{historyDate(baseline.evidence_start_date)} ~ {historyDate(baseline.evidence_end_date)} · {baseline.expected_date_count} 个交易日</small>
          {baseline.warning_count > 0 && <small className='market-context-cross-blocker'>第二源告警 {baseline.warning_count} 条，未影响主源使用。</small>}
        </article>
      ))}</div> : <p className='muted'>尚未确认 V2 主源基线。</p>}
      {latestCompletedJob && <div className='market-context-baseline-form'>
        <div className='market-context-baseline-form-head'><strong>待确认探针：{latestCompletedJob.job_id}</strong><small>当前证据覆盖 {expectedDateCount} 个交易日</small></div>
        {categories.map((category) => <label className='market-context-baseline-select' key={category.category}>
          <span>{sourceProbeCategoryLabel(category.category)}</span>
          <select value={selectedSources[category.category] ?? ''} onChange={(event) => setSelectedSources((previous) => ({ ...previous, [category.category]: event.target.value }))}>
            <option value=''>请选择通过的主源</option>
            {(category.usable_source_ids ?? []).map((sourceId) => <option value={sourceId} key={sourceId}>{sourceId}</option>)}
          </select>
        </label>)}
        {expectedDateCount < 21 && <small className='market-context-repair-range-error'>当前探针不足 21 个交易日，不能生成正式主源基线。</small>}
        {!requiredCategoriesReady && expectedDateCount >= 21 && <small className='market-context-repair-range-error'>三个核心业务域必须均存在可用来源。</small>}
        <button type='button' className='quiet-button' disabled={!canApprove} onClick={approve}><ShieldCheck size={15} />{loading ? '保存中' : '确认并保存主源基线'}</button>
      </div>}
      {!latestCompletedJob && <p className='muted'>请先完成一次至少 21 个交易日的历史第二数据源只读探针。</p>}
      {error && <p className='quality-error'>{error}</p>}
    </section>
  );
}
