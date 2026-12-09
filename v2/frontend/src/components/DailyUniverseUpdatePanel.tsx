import { Database, RefreshCw, Search, ShieldCheck, Zap } from 'lucide-react';
import type { DailyUniverseQualityScanJob, DailyUniverseUpdateJob, DailyUniverseUpdateQuality } from '../api/client';

interface DailyUniverseUpdatePanelProps {
  jobs: DailyUniverseUpdateJob[];
  quality: DailyUniverseUpdateQuality | null;
  scanJobs: DailyUniverseQualityScanJob[];
  scanLoading: boolean;
  scanError: string | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onStart: (dryRun: boolean) => void;
  onResume: (jobId: string) => void;
  onScan: () => void;
  onRetryScan: (dryRun: boolean) => void;
}

function stageStatus(value: unknown) {
  if (!value || typeof value !== 'object') return '未执行';
  const record = value as Record<string, unknown>;
  return String(record.status ?? record.quality_status ?? '已记录');
}

function statusLabel(status: string) {
  if (status === 'queued') return '\u6392\u961f\u4e2d';
  if (status === 'running') return '\u8fd0\u884c\u4e2d';
  if (status === 'succeeded') return '\u5df2\u5b8c\u6210';
  if (status === 'partial') return '\u90e8\u5206\u5b8c\u6210';
  if (status === 'failed') return '\u5931\u8d25';
  if (status === 'skipped_no_trade') return '\u975e\u4ea4\u6613\u65e5\u8df3\u8fc7';
  return status || '\u672a\u77e5';
}

function stageLabel(stage: string) {
  if (stage === 'stock_basic') return '\u80a1\u7968\u4e3b\u6570\u636e';
  if (stage === 'history_state') return '\u5386\u53f2\u72b6\u6001\u4e0e\u5feb\u7167';
  if (stage === 'daily_price') return '\u5f53\u65e5\u884c\u60c5';
  return stage;
}

function stageStatusLabel(value: string) {
  if (value === 'passed' || value === 'verified' || value === 'succeeded') return '\u901a\u8fc7';
  if (value === 'partial' || value === 'degraded') return '\u90e8\u5206';
  if (value === 'dry_run_skipped') return '\u5ba1\u8ba1\u6a21\u5f0f';
  if (value === 'queued') return '\u6392\u961f\u4e2d';
  if (value === 'running') return '\u8fd0\u884c\u4e2d';
  return value;
}

function elapsedLabel(timestamp: string | null | undefined) {
  if (!timestamp) return '\u2014';
  const started = Date.parse(timestamp);
  if (!Number.isFinite(started)) return '\u2014';
  const seconds = Math.max(0, Math.floor((Date.now() - started) / 1000));
  if (seconds < 60) return `${seconds}\u79d2`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}\u5206${seconds % 60}\u79d2`;
  return `${Math.floor(minutes / 60)}\u5c0f\u65f6${minutes % 60}\u5206`;
}

function activeTaskProgress(job: DailyUniverseUpdateJob) {
  const expectedStages = [
    ...(job.refresh_stock_basic ? ['stock_basic'] : []),
    ...(job.rebuild_snapshots ? ['history_state'] : []),
    ...(job.materialize_prices ? ['daily_price'] : []),
  ];
  const stages = (job.summary?.stages ?? {}) as Record<string, unknown>;
  const stageValues = expectedStages.map((key) => ({ key, status: stageStatus(stages[key]) }));
  const completed = stageValues.reduce((total, item) => {
    if (['passed', 'verified', 'succeeded', 'dry_run_skipped'].includes(item.status)) return total + 1;
    if (['partial', 'degraded'].includes(item.status)) return total + 0.5;
    return total;
  }, 0);
  const total = Math.max(1, expectedStages.length);
  const current = stageValues.find((item) => !['passed', 'verified', 'succeeded', 'dry_run_skipped'].includes(item.status));
  const currentLabel = current ? stageLabel(current.key) : (job.status === 'queued' ? '\u7b49\u5f85\u6267\u884c\u5668\u63a5\u7ba1' : '\u6536\u5c3e\u5904\u7406');
  return {
    completed,
    total,
    percent: Math.min(99, Math.round((completed / total) * 100)),
    current: currentLabel,
  };
}

function calculateActiveScanProgress(job: DailyUniverseQualityScanJob) {
  const summary = (job.summary ?? {}) as Record<string, unknown>;
  const targetDates = Array.isArray(summary.target_dates) ? summary.target_dates.length : job.max_dates;
  const completedDates = Array.isArray(summary.date_results) ? summary.date_results.length : 0;
  const total = Math.max(1, targetDates);
  return {
    completed: Math.min(total, completedDates),
    total,
    percent: Math.min(99, Math.round((Math.min(total, completedDates) / total) * 100)),
    current: job.status === 'queued' ? '\u7b49\u5f85\u6267\u884c\u5668\u63a5\u7ba1' : '\u9010\u65e5\u8d28\u91cf\u6838\u9a8c',
  };
}

function resultDescription(job: DailyUniverseUpdateJob) {
  const resolution = (job.summary?.target_resolution ?? {}) as Record<string, unknown>;
  if (job.status === 'skipped_no_trade') {
    const date = String(resolution.calendar_date ?? job.as_of_date ?? '\u5f53\u524d\u65e5\u671f');
    return `\u76ee\u6807\u65e5\u671f ${date} \u4e0d\u662f\u4ea4\u6613\u65e5\uff0c\u672c\u6b21\u4ec5\u5b8c\u6210\u65e5\u5386\u5224\u65ad\uff0c\u672a\u5199\u5165\u5b87\u5b99\u6570\u636e\u3002`;
  }
  if (job.status === 'succeeded') {
    return job.dry_run ? '\u5ba1\u8ba1\u5df2\u5b8c\u6210\uff0c\u672a\u6267\u884c\u6b63\u5f0f\u5199\u5165\u3002' : '\u6b63\u5f0f\u66f4\u65b0\u5df2\u5b8c\u6210\uff0c\u53ef\u67e5\u770b\u65b0\u7684\u5feb\u7167\u548c\u8d28\u91cf\u7ed3\u679c\u3002';
  }
  if (job.status === 'partial') return '\u4efb\u52a1\u5df2\u7ed3\u675f\uff0c\u4f46\u90e8\u5206\u9636\u6bb5\u5b58\u5728\u8d28\u91cf\u95ee\u9898\uff0c\u8bf7\u67e5\u770b\u4e0b\u65b9\u9636\u6bb5\u8be6\u60c5\u3002';
  return job.error_message || '\u4efb\u52a1\u6267\u884c\u5931\u8d25\uff0c\u53ef\u4f7f\u7528\u91cd\u8bd5\u6309\u94ae\u91cd\u65b0\u6267\u884c\u3002';
}

function finishedTimeLabel(timestamp: string | null | undefined) {
  if (!timestamp) return '\u2014';
  const value = new Date(timestamp);
  return Number.isNaN(value.getTime()) ? '\u2014' : value.toLocaleString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function qualityScanResultClass(job: DailyUniverseQualityScanJob) {
  if (job.status === 'failed') return 'failed';
  const overall = String((job.summary ?? {}).overall_quality_status ?? '');
  return overall === 'passed' ? 'succeeded' : 'partial';
}

function qualityScanResultDescription(job: DailyUniverseQualityScanJob) {
  const retryExecution = (job.summary?.retry_execution ?? {}) as Record<string, unknown>;
  const retryStatus = String(retryExecution.status ?? '');
  if (retryStatus === 'queued' || retryStatus === 'running') {
    return `已创建 ${Number(retryExecution.job_count ?? 0)} 个${retryExecution.dry_run ? '审计' : '正式'}重试任务，任务完成后将自动刷新本次扫描结果；当前统计仍是上一轮扫描结果。`;
  }
  if (retryStatus === 'failed') {
    return `扫描原结果已保留，但重试或结果刷新失败：${String(retryExecution.error_message ?? '请重新执行')}`;
  }
  if (job.status === 'failed') return job.error_message || '\u8d28\u91cf\u626b\u63cf\u6267\u884c\u5931\u8d25\uff0c\u53ef\u91cd\u65b0\u53d1\u8d77\u626b\u63cf\u3002';
  return `\u5df2\u68c0\u67e5 ${job.start_date} \u81f3 ${job.end_date}\uff1a\u901a\u8fc7 ${job.passed_date_count}\u5929\uff0c\u90e8\u5206 ${job.partial_date_count}\u5929\uff0c\u7f3a\u5931 ${job.missing_date_count}\u5929\uff0c\u53ef\u91cd\u8bd5 ${job.retryable_date_count}\u5929\u3002`;
}

type QualityScanActionDate = {
  as_of_date: string;
  quality_status: string;
  retryable: boolean;
  blocking_reasons: string[];
  next_action: string;
};

function qualityScanActionSummary(summary: Record<string, unknown>) {
  const raw = summary.action_summary;
  if (!raw || typeof raw !== 'object') {
    return { attentionDateCount: 0, retryableDateCount: 0, manualReviewDateCount: 0, attentionDates: [] as QualityScanActionDate[] };
  }
  const record = raw as Record<string, unknown>;
  const attentionDates = Array.isArray(record.attention_dates)
    ? record.attention_dates.flatMap((item): QualityScanActionDate[] => {
        if (!item || typeof item !== 'object') return [];
        const value = item as Record<string, unknown>;
        const asOfDate = String(value.as_of_date ?? '').trim();
        if (!asOfDate) return [];
        return [{
          as_of_date: asOfDate,
          quality_status: String(value.quality_status ?? 'unknown'),
          retryable: Boolean(value.retryable),
          blocking_reasons: Array.isArray(value.blocking_reasons) ? value.blocking_reasons.map(String) : [],
          next_action: String(value.next_action ?? ''),
        }];
      })
    : [];
  return {
    attentionDateCount: Number(record.attention_date_count ?? attentionDates.length),
    retryableDateCount: Number(record.retryable_date_count ?? 0),
    manualReviewDateCount: Number(record.manual_review_date_count ?? 0),
    attentionDates,
  };
}

function qualityScanActionLabel(action: string) {
  if (action === 'create_audit_retry') return '\u53ef\u521b\u5efa\u5ba1\u8ba1\u91cd\u8bd5';
  if (action === 'manual_review_source_gap') return '\u9700\u4eba\u5de5\u6838\u5bf9\u6765\u6e90';
  return '\u9700\u67e5\u770b\u8bc1\u636e';
}

function qualityScanStatusLabel(status: string) {
  if (status === 'partial') return '\u90e8\u5206\u5b8c\u6210';
  if (status === 'missing') return '\u6570\u636e\u7f3a\u5931';
  return status || '\u5f85\u6838\u67e5';
}

export function DailyUniverseUpdatePanel({ jobs, quality, scanJobs, scanLoading, scanError, loading, error, onRefresh, onStart, onResume, onScan, onRetryScan }: DailyUniverseUpdatePanelProps) {
  const active = jobs.find((job) => job.status === 'queued' || job.status === 'running');
  const activeProgress = active ? activeTaskProgress(active) : null;
  const activeScan = scanJobs.find((job) => job.status === 'queued' || job.status === 'running');
  const activeScanProgress = activeScan ? calculateActiveScanProgress(activeScan) : null;
  const latest = jobs[0];
  const latestIsTerminal = Boolean(latest && ['succeeded', 'partial', 'failed', 'skipped_no_trade'].includes(latest.status));
  const latestStages = (latest?.summary?.stages ?? {}) as Record<string, unknown>;
  const resumable = latest && ['partial', 'failed'].includes(latest.status);
  const latestScan = scanJobs[0];
  const latestScanIsTerminal = Boolean(latestScan && ['succeeded', 'failed'].includes(latestScan.status));
  const latestScanSummary = (latestScan?.summary ?? {}) as Record<string, unknown>;
  const latestScanActions = qualityScanActionSummary(latestScanSummary);
  const retryableDates = Number(latestScan?.retryable_date_count ?? 0);
  const retryStatus = String((latestScanSummary.retry_execution as Record<string, unknown> | undefined)?.status ?? '');
  const retryPending = retryStatus === 'queued' || retryStatus === 'running';

  return (
    <article className="panel daily-update-panel">
      <div className="panel-title split">
        <span>
          <ShieldCheck size={18} />
          <h2>每日宇宙更新</h2>
        </span>
        <div className="action-row">
          {active && <span className="job-state job-state-running">{statusLabel(active.status)}</span>}
          {retryPending && !activeScan && <span className="job-state job-state-running">{'\u91cd\u8bd5\u5e76\u5237\u65b0\u4e2d'}</span>}
          {activeScan && !active && <span className="job-state job-state-running">{'\u8d28\u91cf\u626b\u63cf\u8fd0\u884c\u4e2d'}</span>}
          <button type="button" className="quiet-button" disabled={loading} onClick={onRefresh}>
            <RefreshCw size={14} />
            {loading ? '读取中' : '刷新任务'}
          </button>
        </div>
      </div>
      <div className="daily-update-intro">
        <div>
          <strong>按一个交易日更新市场宇宙</strong>
          <p>依次检查交易日历、股票主数据、点时状态、宇宙快照和全市场日行情。每个阶段单独保留质量结果。</p>
        </div>
        <div className="daily-update-actions">
          <button type="button" disabled={Boolean(active) || loading} onClick={() => onStart(true)}>
            <ShieldCheck size={15} />
            审计运行
          </button>
          <button type="button" className="primary-button" disabled={Boolean(active) || loading} onClick={() => onStart(false)}>
            <Zap size={15} />
            正式写入
          </button>
        </div>
      </div>
      {latestScan && !activeScan && latestScanIsTerminal && (
        <div className={`daily-task-result daily-task-result-${qualityScanResultClass(latestScan)}`} role="status">
          <div className="daily-task-result-head">
            <div>
              <strong>{'\u6700\u8fd1\u4e00\u6b21\u8d28\u91cf\u626b\u63cf\u7ed3\u679c'}</strong>
              <small>{latestScan.start_date} {'\u81f3'} {latestScan.end_date} · {latestScan.job_id.slice(0, 12)}...</small>
            </div>
            <span className={`job-state job-state-${qualityScanResultClass(latestScan)}`}>{statusLabel(qualityScanResultClass(latestScan))}</span>
          </div>
          <p>{qualityScanResultDescription(latestScan)}</p>
          <small>{'\u5b8c\u6210\u65f6\u95f4'}：{finishedTimeLabel(latestScan.finished_at)}</small>
        </div>
      )}
      {latest && !active && !activeScan && !latestScanIsTerminal && latestIsTerminal && (
        <div className={`daily-task-result daily-task-result-${latest.status}`} role="status">
          <div className="daily-task-result-head">
            <div>
              <strong>{'\u6700\u8fd1\u4e00\u6b21\u4efb\u52a1\u7ed3\u679c'}</strong>
              <small>{latest.dry_run ? '\u5ba1\u8ba1\u8fd0\u884c' : '\u6b63\u5f0f\u5199\u5165'} · {latest.job_id.slice(0, 12)}...</small>
            </div>
            <span className={`job-state job-state-${latest.status}`}>{statusLabel(latest.status)}</span>
          </div>
          <p>{resultDescription(latest)}</p>
          <small>{'\u5b8c\u6210\u65f6\u95f4'}：{finishedTimeLabel(latest.finished_at)}</small>
        </div>
      )}
      {active && activeProgress && (
        <div className="daily-active-task" role="status" aria-live="polite">
          <div className="daily-active-task-head">
            <div className="daily-active-task-title">
              <span className="daily-active-task-pulse" aria-hidden="true" />
              <strong>{'\u5f53\u524d\u5360\u7528\u4efb\u52a1'}</strong>
              <span className={`job-state job-state-${active.status}`}>{statusLabel(active.status)}</span>
            </div>
            <button type="button" className="quiet-button" disabled={loading} onClick={onRefresh}>
              <RefreshCw size={14} />
              {'\u5237\u65b0\u6b64\u4efb\u52a1'}
            </button>
          </div>
          <div className="daily-active-task-meta">
            <div>
              <span>{'\u4efb\u52a1\u7c7b\u578b'}</span>
              <strong>{active.dry_run ? '\u5ba1\u8ba1\u8fd0\u884c' : '\u6b63\u5f0f\u5199\u5165'}</strong>
            </div>
            <div>
              <span>{'\u4efb\u52a1\u7f16\u53f7'}</span>
              <strong title={active.job_id}>{active.job_id.slice(0, 12)}...</strong>
            </div>
            <div>
              <span>{'\u76ee\u6807\u65e5\u671f'}</span>
              <strong>{active.as_of_date ?? '\u5f85\u89e3\u6790'}</strong>
            </div>
            <div>
              <span>{active.status === 'queued' ? '\u5df2\u7b49\u5f85' : '\u5df2\u8fd0\u884c'}</span>
              <strong>{elapsedLabel(active.status === 'queued' ? active.requested_at : (active.started_at ?? active.requested_at))}</strong>
            </div>
          </div>
          <div className="daily-active-task-progress">
            <div className="daily-active-task-progress-head">
              <span>{'\u5f53\u524d\u9636\u6bb5\uff1a'}{activeProgress.current}</span>
              <strong>{activeProgress.percent}%</strong>
            </div>
            <div className="daily-active-task-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={activeProgress.percent}>
              <span style={{ width: `${Math.max(active.status === 'queued' ? 4 : 8, activeProgress.percent)}%` }} />
            </div>
            <small>{'\u5df2\u5b8c\u6210'} {activeProgress.completed} / {activeProgress.total} {'\u4e2a\u9636\u6bb5\uff0c\u4efb\u52a1\u7ed3\u675f\u524d\u65e0\u6cd5\u65b0\u5efa\u540c\u7c7b\u4efb\u52a1\u3002'}</small>
          </div>
        </div>
      )}
      {activeScan && activeScanProgress && (
        <div className="daily-active-task daily-active-task-scan" role="status" aria-live="polite">
          <div className="daily-active-task-head">
            <div className="daily-active-task-title">
              <span className="daily-active-task-pulse" aria-hidden="true" />
              <strong>{'\u5f53\u524d\u5360\u7528\u4efb\u52a1'}</strong>
              <span className={`job-state job-state-${activeScan.status}`}>{statusLabel(activeScan.status)}</span>
            </div>
            <button type="button" className="quiet-button" disabled={scanLoading} onClick={onRefresh}>
              <RefreshCw size={14} />
              {'\u5237\u65b0\u6b64\u4efb\u52a1'}
            </button>
          </div>
          <div className="daily-active-task-meta">
            <div>
              <span>{'\u4efb\u52a1\u7c7b\u578b'}</span>
              <strong>{'\u5386\u53f2\u8d28\u91cf\u626b\u63cf'}</strong>
            </div>
            <div>
              <span>{'\u4efb\u52a1\u7f16\u53f7'}</span>
              <strong title={activeScan.job_id}>{activeScan.job_id.slice(0, 12)}...</strong>
            </div>
            <div>
              <span>{'\u626b\u63cf\u8303\u56f4'}</span>
              <strong>{activeScan.start_date} {'\u81f3'} {activeScan.end_date}</strong>
            </div>
            <div>
              <span>{activeScan.status === 'queued' ? '\u5df2\u7b49\u5f85' : '\u5df2\u8fd0\u884c'}</span>
              <strong>{elapsedLabel(activeScan.status === 'queued' ? activeScan.requested_at : (activeScan.started_at ?? activeScan.requested_at))}</strong>
            </div>
          </div>
          <div className="daily-active-task-progress">
            <div className="daily-active-task-progress-head">
              <span>{'\u5f53\u524d\u9636\u6bb5\uff1a'}{activeScanProgress.current}</span>
              <strong>{activeScanProgress.percent}%</strong>
            </div>
            <div className="daily-active-task-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={activeScanProgress.percent}>
              <span style={{ width: `${Math.max(activeScan.status === 'queued' ? 4 : 8, activeScanProgress.percent)}%` }} />
            </div>
            <small>{'\u5df2\u626b\u63cf'} {activeScanProgress.completed} / {activeScanProgress.total} {'\u4e2a\u4ea4\u6613\u65e5\u3002'}</small>
          </div>
        </div>
      )}
      {error && <p className="quality-error">{error}</p>}
      {quality && (
        <div className="daily-update-quality-grid">
          <div>
            <span>检查日期</span>
            <strong>{quality.as_of_date ?? '未解析'}</strong>
          </div>
          <div>
            <span>历史状态</span>
            <strong>{quality.history_state.verified_count.toLocaleString()} / {quality.stock_master_count.toLocaleString()}</strong>
            <small>{quality.history_state.coverage_pct ?? '-'}% 严格验证</small>
          </div>
          <div>
            <span>当日行情</span>
            <strong>{quality.daily_price.stock_count.toLocaleString()} / {quality.daily_price.expected_stock_count.toLocaleString()}</strong>
            <small>{quality.daily_price.coverage_pct ?? '-'}% 覆盖</small>
          </div>
          <div>
            <span>准入状态</span>
            <strong className={quality.strict_ready ? 'quality-value-ready' : 'quality-value-pending'}>{quality.strict_ready ? '严格可用' : '存在阻断'}</strong>
            <small>{quality.blocking_reasons.length ? quality.blocking_reasons.join(' / ') : '无阻断原因'}</small>
          </div>
        </div>
      )}
      <div className="daily-quality-scan">
        <div className="daily-quality-scan-head">
          <div>
            <strong>历史缺口扫描</strong>
            <small>只读检查近 31 个交易日，识别缺失、部分完成和可恢复日期。</small>
          </div>
          <div className="daily-update-actions">
            <button type="button" disabled={scanLoading || loading || Boolean(activeScan)} onClick={onScan}>
              <Search size={15} />
              {scanLoading ? '扫描中' : '扫描近 31 日'}
            </button>
            {latestScan && retryableDates > 0 && (
              <>
                <button type="button" disabled={scanLoading || loading || Boolean(activeScan)} onClick={() => onRetryScan(true)}>
                  <ShieldCheck size={15} />
                  创建审计重试
                </button>
                <button type="button" className="primary-button" disabled={scanLoading || loading || Boolean(activeScan)} onClick={() => onRetryScan(false)}>
                  <Zap size={15} />
                  创建正式重试
                </button>
              </>
            )}
          </div>
        </div>
        {scanError && <p className="quality-error">{scanError}</p>}
        {latestScan ? (
          <div className="daily-quality-scan-summary">
            <span>范围 {latestScan.start_date} 至 {latestScan.end_date}</span>
            <span className="quality-value-ready">通过 {latestScan.passed_date_count}</span>
            <span className="quality-value-pending">部分 {latestScan.partial_date_count}</span>
            <span className="quality-value-pending">缺失 {latestScan.missing_date_count}</span>
            <span>可重试 {retryableDates}</span>
            <small>{String(latestScanSummary.overall_quality_status ?? '等待扫描')} · {latestScan.job_id.slice(0, 8)}</small>
          </div>
        ) : (
          <p className="muted">还没有扫描记录。每日更新完成后，建议先执行一次只读扫描。</p>
        )}
        {latestScan && latestScanActions.attentionDateCount > 0 && (
          <div className="daily-quality-action-queue">
            <div className="daily-quality-action-queue-head">
              <div>
                <strong>{'\u5f85\u5904\u7406\u65e5\u671f'}</strong>
                <small>{'\u6eda\u52a8\u5ba1\u8ba1\u4e0d\u4f1a\u76f4\u63a5\u6539\u53d8\u76ee\u6807\u65e5\u51c6\u5165\uff0c\u8bf7\u6309\u65e5\u671f\u5206\u522b\u91cd\u8bd5\u6216\u4eba\u5de5\u6838\u5bf9\u3002'}</small>
              </div>
              <span>{'\u5171'} {latestScanActions.attentionDateCount} {'\u65e5\uff0c\u53ef\u91cd\u8bd5'} {latestScanActions.retryableDateCount} {'\u65e5\uff0c\u9700\u4eba\u5de5\u6838\u5bf9'} {latestScanActions.manualReviewDateCount} {'\u65e5'}</span>
            </div>
            <div className="daily-quality-action-list">
              {latestScanActions.attentionDates.slice(0, 8).map((item) => (
                <div className="daily-quality-action-row" key={`${latestScan.job_id}-${item.as_of_date}`}>
                  <strong>{item.as_of_date}</strong>
                  <span className="daily-quality-action-status">{qualityScanStatusLabel(item.quality_status)}</span>
                  <span className="daily-quality-action-reasons" title={item.blocking_reasons.join(' / ')}>
                    {item.blocking_reasons.length ? item.blocking_reasons.join(' / ') : '\u672a\u63d0\u4f9b\u963b\u65ad\u539f\u56e0'}
                  </span>
                  <span className={item.retryable ? 'quality-value-pending' : 'quality-value-ready'}>{qualityScanActionLabel(item.next_action)}</span>
                </div>
              ))}
            </div>
            {latestScanActions.attentionDateCount > 8 && (
              <small className="daily-quality-action-more">{'\u8fd8\u6709'} {latestScanActions.attentionDateCount - 8} {'\u65e5\u672a\u5c55\u5f00\uff0c\u5b8c\u6574\u660e\u7ec6\u4ecd\u4fdd\u5b58\u5728\u626b\u63cf\u7ed3\u679c\u4e2d\u3002'}</small>
            )}
          </div>
        )}
      </div>
      <details className="daily-update-details">
        <summary>查看最近任务阶段与历史记录</summary>
      {latest && (
        <div className="daily-update-latest">
          <div className="daily-update-latest-head">
            <div>
              <strong>最近任务 · {latest.as_of_date ?? '等待解析日期'}</strong>
              <small>{latest.dry_run ? '审计模式，不写入事实表' : '正式写入模式'} · {latest.job_id.slice(0, 8)}</small>
            </div>
            <span className={`job-state job-state-${latest.status}`}>{statusLabel(latest.status)}</span>
          </div>
          <div className="daily-update-stage-list">
            {Object.entries(latestStages).map(([stage, value]) => (
              <span className="daily-update-stage" key={stage}>
                <Database size={13} />
                {stageLabel(stage)} · {stageStatusLabel(stageStatus(value))}
              </span>
            ))}
            {latest.snapshot_id && <span className="daily-update-stage">快照 · {latest.snapshot_id}</span>}
          </div>
          {latest.error_message && <small className="coverage-gap-list">{latest.error_message}</small>}
          {resumable && (
            <button type="button" className="text-button" disabled={loading} onClick={() => onResume(latest.job_id)}>
              重试本次更新
            </button>
          )}
        </div>
      )}
      {!latest && <p className="muted">还没有每日更新任务。建议先运行审计，确认源数据和质量后再正式写入。</p>}
      <div className="daily-update-history">
        {jobs.slice(0, 4).map((job) => (
          <div className="daily-update-history-row" key={job.job_id}>
            <span>{job.as_of_date ?? '未解析'}</span>
            <span>{job.dry_run ? '审计' : '写入'}</span>
            <span className={`job-state job-state-${job.status}`}>{statusLabel(job.status)}</span>
            <small>{job.snapshot_id ? `快照 ${job.snapshot_id}` : job.error_message ?? job.job_id.slice(0, 8)}</small>
          </div>
        ))}
      </div>
      </details>
    </article>
  );
}
