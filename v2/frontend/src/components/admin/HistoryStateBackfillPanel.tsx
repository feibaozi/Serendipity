import { RefreshCw, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { type HistoryStateBackfillJob } from '../../api/client';
import { historyDate, historyJobStatusLabel } from '../../utils/display';
import { AdminTaskDrawer } from './AdminTaskDrawer';

export function HistoryStateBackfillPanel({ jobs, loading, error, onRefresh, onResume }: {
  jobs: HistoryStateBackfillJob[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onResume: (jobId: string) => void;
}) {
  const activeJob = jobs.find((job) => ['queued', 'running'].includes(job.status));
  const [selectedJob, setSelectedJob] = useState<HistoryStateBackfillJob | null>(null);
  return (
    <section className='universe-backfill-panel history-state-backfill-panel'>
      <div className='quality-job-head'>
        <div>
          <strong>{'历史状态回填任务'}</strong>
          <small className='muted'>{'按交易日补齐名称、ST 和停牌状态；只有逐条验证通过后才会进入严格回测准入。'}</small>
        </div>
        <button type='button' className='quiet-button' disabled={loading} onClick={onRefresh}>
          <RefreshCw size={14} />
          {loading ? '刷新中' : '刷新任务'}
        </button>
      </div>
      {error && <p className='quality-error'>{error}</p>}
      {activeJob && <p className='quality-coverage-note'><ShieldCheck size={15} />{'当前有历史状态任务运行中，面板会自动轮询。'}</p>}
      <div className='universe-backfill-list'>
        {jobs.slice(0, 4).map((job) => {
          const total = job.as_of_dates.length;
          const progress = total > 0 ? Math.min(100, Math.round((job.processed_date_count / total) * 100)) : 0;
          const strict = job.success_date_count > 0 && job.strict_date_count === job.success_date_count && job.failed_date_count === 0;
          const resumable = ['queued', 'partial', 'failed'].includes(job.status);
          return (
            <article className='universe-backfill-row' key={job.job_id}>
              <div className='universe-backfill-row-head'>
                <strong>{job.as_of_dates.length ? `${historyDate(job.as_of_dates[0])} ~ ${historyDate(job.as_of_dates[job.as_of_dates.length - 1])}` : job.job_id.slice(0, 8)}</strong>
                <span className={'job-state job-state-' + (strict ? 'succeeded' : job.status)}>{strict ? '严格通过' : historyJobStatusLabel(job.status)}</span>
              </div>
              <div className='universe-backfill-row-meta'>
                <span>{job.processed_date_count} / {total} {'交易日'}</span>
                <span>{'严格'} {job.strict_date_count}</span>
                <span>{'部分'} {job.partial_date_count}</span>
                <span>{'验证行'} {job.verified_rows.toLocaleString()}</span>
                <span>{'快照'} {job.snapshot_count}</span>
                <span>{'最后日'} {historyDate(job.last_completed_date)}</span>
              </div>
              <div className='quality-progress-track' aria-label='历史状态回填进度'>
                <span style={{ width: progress + '%' }} />
              </div>
              {job.error_message && <small className='coverage-gap-list'>{job.error_message}</small>}
              {job.partial_date_count > 0 && <small className='coverage-gap-list'>{'存在部分验证日期，请先查看任务详情中的阻断原因。'}</small>}
              <div className='admin-task-row-actions'>
                <button type='button' className='text-button' onClick={() => setSelectedJob(job)}>查看任务详情</button>
                {resumable && (
                  <button type='button' className='text-button' disabled={loading} onClick={() => onResume(job.job_id)}>
                    {job.status === 'queued' ? '开始回填' : '从断点继续'}
                  </button>
                )}
              </div>
            </article>
          );
        })}
        {!jobs.length && <p className='muted'>{'暂无历史状态回填任务记录'}</p>}
      </div>
      <AdminTaskDrawer
        open={Boolean(selectedJob)}
        title="历史状态回填任务详情"
        subtitle={selectedJob ? selectedJob.job_id : undefined}
        onClose={() => setSelectedJob(null)}
      >
        {selectedJob && (
          <div className="admin-task-drawer-content">
            <div className="admin-task-drawer-summary">
              <span>状态 <strong>{historyJobStatusLabel(selectedJob.status)}</strong></span>
              <span>交易日 {selectedJob.as_of_dates.length}</span>
              <span>严格通过 {selectedJob.strict_date_count}</span>
              <span>部分完成 {selectedJob.partial_date_count}</span>
              <span>验证行 {selectedJob.verified_rows.toLocaleString()}</span>
              <span>快照 {selectedJob.snapshot_count}</span>
            </div>
            <section className="admin-task-drawer-section">
              <strong>任务范围</strong>
              <p>{selectedJob.as_of_dates.length ? `${historyDate(selectedJob.as_of_dates[0])} ~ ${historyDate(selectedJob.as_of_dates[selectedJob.as_of_dates.length - 1])}` : '未返回交易日范围'}</p>
              <small>最后完成日：{historyDate(selectedJob.last_completed_date)}</small>
            </section>
            {selectedJob.error_message && (
              <section className="admin-task-drawer-section is-warning">
                <strong>错误信息</strong>
                <p>{selectedJob.error_message}</p>
              </section>
            )}
            <section className="admin-task-drawer-section">
              <strong>交易日明细</strong>
              <div className="admin-task-date-list">
                {selectedJob.as_of_dates.slice(0, 60).map((date) => <span key={date}>{historyDate(date)}</span>)}
                {selectedJob.as_of_dates.length > 60 && <small>仅展示前 60 个交易日。</small>}
              </div>
            </section>
          </div>
        )}
      </AdminTaskDrawer>
    </section>
  );
}
