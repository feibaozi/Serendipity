import { useEffect, useState } from 'react';
import { Database, Search } from 'lucide-react';
import {
  type MarketContextAuditJob,
  type MarketContextQuality,
  type MarketContextRepairJob,
} from '../../api/client';
import {
  historyDate,
  qualityCoverageStatusLabel,
  recordValue,
  textValue,
} from '../../utils/display';
import { AdminTaskDrawer } from './AdminTaskDrawer';

function numberValue(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '' || value === '-') return '-';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : '-';
}

function marketContextAuditStatusLabel(status: string) {
  const labels: Record<string, string> = {
    queued: '排队中',
    running: '执行中',
    succeeded: '审计通过',
    partial: '部分通过',
    failed: '存在阻断',
  };
  return labels[status] ?? status;
}

function MarketContextAuditJobsPanel({ jobs, loading, error, onCreate, onRerun }: {
  jobs: MarketContextAuditJob[];
  loading: boolean;
  error: string | null;
  onCreate: () => void;
  onRerun: (jobId: string) => void;
}) {
  const [selectedJob, setSelectedJob] = useState<MarketContextAuditJob | null>(null);
  return (
    <div className='market-context-job-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>只读审计任务</strong>
          <small className='muted'>只检查交易日、市场宽度和市场快照，不写入事实表</small>
        </div>
        <button type='button' className='quiet-button' disabled={loading} onClick={onCreate}>
          <Search size={15} />
          {loading ? '处理中' : '创建审计任务'}
        </button>
      </div>
      {error && <p className='quality-error'>{error}</p>}
      {!jobs.length && <p className='muted'>暂无市场上下文审计任务</p>}
      {jobs.slice(0, 5).map((job) => {
        const total = Math.max(0, Number(job.total_date_count ?? 0));
        const processed = Math.max(0, Number(job.processed_date_count ?? 0));
        const progress = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : (job.status === 'queued' ? 0 : 100);
        const summary = recordValue(job.summary);
        const result = recordValue(summary?.result);
        const blockingReasons = Array.isArray(summary?.blocking_reasons)
          ? summary.blocking_reasons.map((item) => textValue(item, '')).filter(Boolean)
          : [];
        const canRerun = job.status === 'partial' || job.status === 'failed';
        return (
          <article className='market-context-job-row' key={job.job_id}>
            <div className='market-context-job-row-head'>
              <div>
                <strong>{marketContextAuditStatusLabel(job.status)}</strong>
                <small>{job.job_id}</small>
              </div>
              <span className={'coverage-status coverage-status-' + (job.status === 'succeeded' ? 'passed' : job.status === 'partial' ? 'warning' : job.status === 'failed' ? 'failed' : 'pending')}>
                {job.status === 'queued' || job.status === 'running' ? `${progress}%` : marketContextAuditStatusLabel(job.status)}
              </span>
            </div>
            <div className='market-context-job-meta'>
              <span>{historyDate(job.start_date)} ~ {historyDate(job.end_date)}</span>
              <span>已检查 {processed} / {total} 个交易日</span>
              <span>通过 {job.passed_date_count}</span>
              <span>预警 {job.warning_date_count}</span>
              <span>阻断 {job.failed_date_count}</span>
            </div>
            <div className='market-context-job-progress' aria-label={`审计进度 ${progress}%`}>
              <span style={{ width: `${progress}%` }} />
            </div>
            {result && <small className='market-context-job-result'>质量结论：{qualityCoverageStatusLabel(textValue(summary?.overall_quality_status, 'pending'))}</small>}
            {blockingReasons.length > 0 && <small className='coverage-gap-list'>阻断原因：{blockingReasons.slice(0, 4).join('、')}</small>}
            {job.error_message && <small className='coverage-gap-list'>{job.error_message}</small>}
            <div className='admin-task-row-actions'>
              <button type='button' className='text-button' onClick={() => setSelectedJob(job)}>查看任务详情</button>
              {canRerun && <button type='button' className='text-button' disabled={loading} onClick={() => onRerun(job.job_id)}>重新审计</button>}
            </div>
          </article>
        );
      })}
      <AdminTaskDrawer open={Boolean(selectedJob)} title='市场上下文只读审计' subtitle={selectedJob?.job_id} onClose={() => setSelectedJob(null)}>
        {selectedJob && (
          <>
            <div className='admin-task-drawer-summary'>
              <span>状态：{marketContextAuditStatusLabel(selectedJob.status)}</span>
              <span>范围：{historyDate(selectedJob.start_date)} ~ {historyDate(selectedJob.end_date)}</span>
              <span>已检查 {selectedJob.processed_date_count} / {selectedJob.total_date_count} 个交易日</span>
              <span>通过 {selectedJob.passed_date_count} · 预警 {selectedJob.warning_date_count} · 阻断 {selectedJob.failed_date_count}</span>
            </div>
            {selectedJob.error_message && <p className='admin-task-drawer-warning'>{selectedJob.error_message}</p>}
            <pre className='admin-task-drawer-json'>{JSON.stringify(selectedJob.summary, null, 2)}</pre>
          </>
        )}
      </AdminTaskDrawer>
    </div>
  );
}

function MarketContextRepairJobsPanel({ quality, jobs, loading, error, onCreate, onRerun }: {
  quality: MarketContextQuality | null;
  jobs: MarketContextRepairJob[];
  loading: boolean;
  error: string | null;
  onCreate: (startDate: string, endDate: string) => void;
  onRerun: (jobId: string) => void;
}) {
  const [startDate, setStartDate] = useState(quality?.start_date ?? '');
  const [endDate, setEndDate] = useState(quality?.end_date ?? '');
  const [selectedJob, setSelectedJob] = useState<MarketContextRepairJob | null>(null);

  useEffect(() => {
    setStartDate(quality?.start_date ?? '');
    setEndDate(quality?.end_date ?? '');
  }, [quality?.start_date, quality?.end_date]);

  const rangeError = !quality
    ? '等待质量检查范围'
    : !startDate || !endDate
      ? '请选择起始日和结束日'
      : startDate > endDate
        ? '起始日不能晚于结束日'
        : null;

  return (
    <div className='market-context-job-panel market-context-repair-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>正式修复任务</strong>
          <small className='muted'>显式写入历史表；无法证明的炸板数和历史快照细节不会被猜测补齐</small>
        </div>
      </div>
      <div className='market-context-repair-controls'>
        <label>
          <span>修复起始日</span>
          <input
            type='date'
            value={startDate}
            min={quality?.start_date ?? undefined}
            max={quality?.end_date ?? undefined}
            disabled={!quality || loading}
            onChange={(event) => setStartDate(event.target.value)}
          />
        </label>
        <label>
          <span>修复结束日</span>
          <input
            type='date'
            value={endDate}
            min={quality?.start_date ?? undefined}
            max={quality?.end_date ?? undefined}
            disabled={!quality || loading}
            onChange={(event) => setEndDate(event.target.value)}
          />
        </label>
        <button type='button' className='quiet-button' disabled={loading || Boolean(rangeError)} onClick={() => onCreate(startDate, endDate)}>
          <Database size={15} />
          {loading ? '处理中' : '创建正式修复'}
        </button>
      </div>
      {rangeError && <small className='market-context-repair-range-error'>{rangeError}</small>}
      {!rangeError && quality && <small className='market-context-repair-range-hint'>默认范围：{historyDate(quality.start_date)} ~ {historyDate(quality.end_date)}；建议先选择少量交易日验证。</small>}
      {error && <p className='quality-error'>{error}</p>}
      {!jobs.length && <p className='muted'>暂无正式修复任务</p>}
      {jobs.slice(0, 5).map((job) => {
        const total = Math.max(0, Number(job.total_date_count ?? 0));
        const processed = Math.max(0, Number(job.processed_date_count ?? 0));
        const progress = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0;
        const summary = recordValue(job.summary);
        const canRerun = job.status === 'partial' || job.status === 'failed';
        const statusClass = job.status === 'succeeded' ? 'passed' : job.status === 'partial' ? 'warning' : job.status === 'failed' ? 'failed' : 'pending';
        return (
          <article className='market-context-job-row' key={job.job_id}>
            <div className='market-context-job-row-head'>
              <div>
                <strong>{marketContextAuditStatusLabel(job.status)}</strong>
                <small>{job.job_id}</small>
              </div>
              <span className={'coverage-status coverage-status-' + statusClass}>
                {job.status === 'queued' || job.status === 'running' ? `${progress}%` : marketContextAuditStatusLabel(job.status)}
              </span>
            </div>
            <div className='market-context-job-meta'>
              <span>{historyDate(job.start_date)} ~ {historyDate(job.end_date)}</span>
              <span>已处理 {processed} / {total} 个交易日</span>
              <span>宽度写入 {job.breadth_written_count}</span>
              <span>快照写入 {job.snapshot_written_count}</span>
              <span>部分 {job.partial_date_count}</span>
              <span>失败 {job.failed_date_count}</span>
            </div>
            <div className='market-context-job-progress' aria-label={`修复进度 ${progress}%`}>
              <span style={{ width: `${progress}%` }} />
            </div>
            <small className='market-context-job-result'>写入模式：{textValue(job.write_mode, 'explicit_write')}；修复策略：{textValue(recordValue(summary?.repair_policy)?.historical_broken_board, '保守处理')}</small>
            {job.error_message && <small className='coverage-gap-list'>{job.error_message}</small>}
            <div className='admin-task-row-actions'>
              <button type='button' className='text-button' onClick={() => setSelectedJob(job)}>查看任务详情</button>
              {canRerun && <button type='button' className='text-button' disabled={loading} onClick={() => onRerun(job.job_id)}>重新修复</button>}
            </div>
          </article>
        );
      })}
      <AdminTaskDrawer open={Boolean(selectedJob)} title='市场上下文正式修复' subtitle={selectedJob?.job_id} onClose={() => setSelectedJob(null)}>
        {selectedJob && (
          <>
            <div className='admin-task-drawer-summary'>
              <span>状态：{marketContextAuditStatusLabel(selectedJob.status)}</span>
              <span>范围：{historyDate(selectedJob.start_date)} ~ {historyDate(selectedJob.end_date)}</span>
              <span>已处理 {selectedJob.processed_date_count} / {selectedJob.total_date_count} 个交易日</span>
              <span>宽度写入 {selectedJob.breadth_written_count} · 快照写入 {selectedJob.snapshot_written_count}</span>
              <span>部分 {selectedJob.partial_date_count} · 失败 {selectedJob.failed_date_count}</span>
              <span>写入模式：{textValue(selectedJob.write_mode, 'explicit_write')}</span>
            </div>
            {selectedJob.error_message && <p className='admin-task-drawer-warning'>{selectedJob.error_message}</p>}
            <pre className='admin-task-drawer-json'>{JSON.stringify(selectedJob.summary, null, 2)}</pre>
          </>
        )}
      </AdminTaskDrawer>
    </div>
  );
}

export function MarketContextQualityPanel({ quality, jobs, jobLoading, jobError, onCreateAudit, onRerunAudit, repairJobs, repairLoading, repairError, onCreateRepair, onRerunRepair }: {
  quality: MarketContextQuality | null;
  jobs: MarketContextAuditJob[];
  jobLoading: boolean;
  jobError: string | null;
  onCreateAudit: () => void;
  onRerunAudit: (jobId: string) => void;
  repairJobs: MarketContextRepairJob[];
  repairLoading: boolean;
  repairError: string | null;
  onCreateRepair: (startDate: string, endDate: string) => void;
  onRerunRepair: (jobId: string) => void;
}) {
  if (!quality) {
    return (
      <section className='market-context-quality-panel'>
        <div className='quality-job-head'>
          <div>
            <strong>{'\u5e02\u573a\u5bbd\u5ea6与市场快照质量闭环'}</strong>
            <small className='muted'>{'正在等待质量证据'}</small>
          </div>
        </div>
        <MarketContextAuditJobsPanel jobs={jobs} loading={jobLoading} error={jobError} onCreate={onCreateAudit} onRerun={onRerunAudit} />
        <MarketContextRepairJobsPanel quality={quality} jobs={repairJobs} loading={repairLoading} error={repairError} onCreate={onCreateRepair} onRerun={onRerunRepair} />
      </section>
    );
  }

  const breadth = quality.breadth;
  const snapshot = quality.snapshot;
  const coreFields = breadth.required_core_fields ?? [];
  const fieldLabels: Record<string, string> = {
    amount: '\u6210\u4ea4\u989d',
    up_count: '\u4e0a\u6da8\u5bb6\u6570',
    down_count: '\u4e0b\u8dcc\u5bb6\u6570',
    limit_up_count: '\u6da8\u505c\u5bb6\u6570',
    limit_down_count: '\u8dcc\u505c\u5bb6\u6570',
    broken_board_count: '\u70b8\u677f\u5bb6\u6570',
  };
  const missingDates = (dates: string[]) => dates.length
    ? dates.slice(0, 8).map(historyDate).join('\u3001') + (dates.length > 8 ? '\u2026' : '')
    : '\u65e0';
  const statusClass = quality.overall_status === 'passed' || quality.overall_status === 'warning' || quality.overall_status === 'failed'
    ? quality.overall_status
    : 'pending';

  return (
    <section className='market-context-quality-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>{'\u5e02\u573a\u5bbd\u5ea6与市场快照质量闭环'}</strong>
          <small className='muted'>
            {'只读审计：先确认交易日覆盖和宽度核心字段，再判断快照是否可作为完整市场上下文。'}
          </small>
        </div>
        <span className={'coverage-status coverage-status-' + statusClass}>
          {qualityCoverageStatusLabel(quality.overall_status)}
        </span>
      </div>
      <div className='market-context-meta'>
        <span>{'检查范围'} {historyDate(quality.start_date)} ~ {historyDate(quality.end_date)}</span>
        <span>{'预期交易日'} {quality.expected_date_count}</span>
        <span>{'阻断原因'} {quality.blocking_reasons.length || '\u65e0'}</span>
      </div>
      <div className='market-context-grid'>
        <article className={'market-context-card market-context-card-' + breadth.status}>
          <div className='quality-table-head'>
            <strong>{'市场宽度'}</strong>
            <span className={'coverage-status coverage-status-' + (breadth.status === 'pending' ? 'pending' : breadth.status)}>
              {qualityCoverageStatusLabel(breadth.status)}
            </span>
          </div>
          <div className='quality-stat-line'>
            <span>{'完整日期'} {breadth.covered_date_count} / {breadth.expected_date_count}</span>
            <span>{'记录'} {breadth.row_count}</span>
            <span>{'最新完整日'} {historyDate(breadth.latest_complete_date)}</span>
            <span>{'最新入库'} {historyDate(breadth.latest_fetched_at)}</span>
          </div>
          <div className='market-context-field-list'>
            {coreFields.map((field) => (
              <span key={field}>
                {fieldLabels[field] ?? breadth.field_labels[field] ?? field}
                {' '}{numberValue(breadth.field_coverage_pct[field], 1)}%
              </span>
            ))}
          </div>
          <small className='coverage-gap-list'>
            {'缺失日期：'}{missingDates(breadth.missing_dates)}
          </small>
          {breadth.incomplete_dates.length > 0 && (
            <small className='coverage-gap-list'>
              {'字段不完整：'}{missingDates(breadth.incomplete_dates)}
            </small>
          )}
          <small className='market-context-rule'>{breadth.rule_note}</small>
        </article>
        <article className={'market-context-card market-context-card-' + snapshot.status}>
          <div className='quality-table-head'>
            <strong>{'市场快照'}</strong>
            <span className={'coverage-status coverage-status-' + (snapshot.status === 'pending' ? 'pending' : snapshot.status)}>
              {qualityCoverageStatusLabel(snapshot.status)}
            </span>
          </div>
          <div className='quality-stat-line'>
            <span>{'通过日期'} {snapshot.covered_date_count} / {snapshot.expected_date_count}</span>
            <span>{'记录'} {snapshot.row_count}</span>
            <span>{'最新日期'} {historyDate(snapshot.latest_business_date)}</span>
            <span>{'最新入库'} {historyDate(snapshot.latest_created_at)}</span>
          </div>
          <div className='market-context-dependency'>
            <span>{'宽度依赖'}</span>
            <span className={'coverage-status coverage-status-' + (snapshot.dependency_status === 'pending' ? 'pending' : snapshot.dependency_status)}>
              {qualityCoverageStatusLabel(snapshot.dependency_status)}
            </span>
          </div>
          <small className='coverage-gap-list'>
            {'快照缺失日期：'}{missingDates(snapshot.missing_dates)}
          </small>
          {snapshot.non_passed_dates.length > 0 && (
            <small className='coverage-gap-list'>
              {'降级日期：'}{missingDates(snapshot.non_passed_dates)}
            </small>
          )}
          {snapshot.dependency_missing_dates.length > 0 && (
            <small className='coverage-gap-list'>
              {'宽度依赖缺失：'}{missingDates(snapshot.dependency_missing_dates)}
            </small>
          )}
          <small className='market-context-rule'>{snapshot.rule_note}</small>
        </article>
      </div>
      <MarketContextAuditJobsPanel jobs={jobs} loading={jobLoading} error={jobError} onCreate={onCreateAudit} onRerun={onRerunAudit} />
      <MarketContextRepairJobsPanel quality={quality} jobs={repairJobs} loading={repairLoading} error={repairError} onCreate={onCreateRepair} onRerun={onRerunRepair} />
    </section>
  );
}
