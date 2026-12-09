import { useCallback, useEffect, useState } from 'react';
import { Database, Play, RefreshCw, ShieldCheck, PauseCircle } from 'lucide-react';
import {
  fetchQdcWatermarks,
  type PipelineRun,
  type QdcWatermarkDomain,
  type QdcWatermarksOverview,
  type SchedulerRuntime,
} from '../../api/client';

type QdcWatermarkPanelProps = {
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  runtime: SchedulerRuntime | null;
  onStartQdcSync: (domains?: string[]) => void;
};

function statusBadge(domain: QdcWatermarkDomain): { label: string; tone: string } {
  if (domain.paused || domain.status === 'paused') {
    return { label: '已暂停', tone: 'warning' };
  }
  if (domain.status === 'ready') {
    return { label: '已就绪', tone: 'passed' };
  }
  if (domain.status === 'empty') {
    return { label: '未同步', tone: 'muted' };
  }
  return { label: '未配置', tone: 'muted' };
}

function formatNumber(value?: number | null): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '-';
  return value.toLocaleString('zh-CN');
}

function formatUtc(value?: string | null): string {
  if (!value) return '-';
  return value.replace('T', ' ').replace(/\.\d+Z$/, ' UTC').replace(/Z$/, ' UTC');
}

export function QdcWatermarkPanel({
  pipelineRun,
  pipelineLoading,
  runtime,
  onStartQdcSync,
}: QdcWatermarkPanelProps) {
  const [overview, setOverview] = useState<QdcWatermarksOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDomain, setSelectedDomain] = useState<string>('all');

  const refreshWatermarks = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchQdcWatermarks()
      .then((res) => {
        if (!res.ok || !res.data) {
          throw new Error(res.error || '读取 QDC 水位失败');
        }
        setOverview(res.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refreshWatermarks();
  }, [refreshWatermarks]);

  const isQdcRun = pipelineRun?.run_type === 'qdc_platform_sync'
    || String(pipelineRun?.config?.profile || '') === 'qdc_platform_sync';
  const isRunActive = Boolean(pipelineRun && ['queued', 'running'].includes(pipelineRun.status));

  useEffect(() => {
    if (isQdcRun && pipelineRun && ['succeeded', 'partial', 'failed'].includes(pipelineRun.status)) {
      refreshWatermarks();
    }
  }, [isQdcRun, pipelineRun?.run_id, pipelineRun?.status, refreshWatermarks]);

  const domains = overview?.domain_list ?? [];
  const autoEnabled = Boolean(runtime?.enabled);

  return (
    <article className="panel qdc-watermark-panel" id="qdc-watermark-board" data-panel="qdc-watermarks">
      <div className="panel-title split">
        <span>
          <Database size={18} />
          <div>
            <h2>QDC 9 域统一水位与增量同步</h2>
            <small>
              严格只读查询 qdc_market.sqlite（进入本页零写库、零全库历史扫描）；自动调度当前为
              <strong>{autoEnabled ? '已开启' : '关闭（仅显式手动触发）'}</strong>
            </small>
          </div>
        </span>
        <div className="action-row">
          <label className="qdc-domain-select-label">
            <span>同步域：</span>
            <select
              aria-label="选择 QDC 同步域"
              value={selectedDomain}
              onChange={(event) => setSelectedDomain(event.target.value)}
              disabled={pipelineLoading || isRunActive}
            >
              <option value="all">全部 9 域</option>
              {domains.map((item) => (
                <option key={item.domain} value={item.domain}>
                  {item.label} ({item.domain})
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="quiet-button"
            disabled={loading}
            onClick={refreshWatermarks}
          >
            <RefreshCw size={14} />
            {loading ? '读取中...' : '刷新水位（只读）'}
          </button>
          <button
            type="button"
            className="primary-button"
            disabled={pipelineLoading || isRunActive || !overview?.configured}
            onClick={() => onStartQdcSync(selectedDomain === 'all' ? undefined : [selectedDomain])}
          >
            <Play size={14} />
            {isRunActive ? '同步执行中...' : '手动触发 QDC 增量同步'}
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="qdc-watermark-summary-strip" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '10px', marginBottom: '14px' }}>
        <div className="metric-card">
          <span>就绪域数</span>
          <strong>{overview ? `${overview.ready_count} / ${overview.domain_count}` : '-'}</strong>
        </div>
        <div className="metric-card">
          <span>最新行情交易日</span>
          <strong>{overview?.latest_trade_day || '-'}</strong>
        </div>
        <div className="metric-card">
          <span>累计事实行数</span>
          <strong>{formatNumber(overview?.total_row_count)}</strong>
        </div>
        <div className="metric-card">
          <span>暂停产品域</span>
          <strong>{overview ? String(overview.paused_count) : '-'}</strong>
        </div>
        <div className="metric-card">
          <span>自动调度</span>
          <strong>{autoEnabled ? '运行中' : '已关闭（手动）'}</strong>
        </div>
      </div>

      {isQdcRun && pipelineRun && (
        <div className="qdc-sync-run-banner" style={{ padding: '10px 12px', borderRadius: '8px', background: 'rgba(15, 23, 42, 0.04)', marginBottom: '12px', fontSize: '13px' }}>
          <ShieldCheck size={14} style={{ verticalAlign: 'text-bottom', marginRight: '6px' }} />
          <strong>最近一次 QDC 同步任务：</strong>
          <code>{pipelineRun.run_id.slice(0, 8)}</code> · 状态 <strong>{pipelineRun.status}</strong>
          {pipelineRun.error_message && <span> · {pipelineRun.error_message}</span>}
        </div>
      )}

      <div className="table-scroll">
        <table className="data-table qdc-watermark-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
          <thead>
            <tr>
              <th style={{ textAlign: 'left', padding: '8px' }}>核心域</th>
              <th style={{ textAlign: 'left', padding: '8px' }}>状态</th>
              <th style={{ textAlign: 'left', padding: '8px' }}>平台更新日</th>
              <th style={{ textAlign: 'left', padding: '8px' }}>事实日期范围</th>
              <th style={{ textAlign: 'right', padding: '8px' }}>累计行数</th>
              <th style={{ textAlign: 'left', padding: '8px' }}>暂停状态</th>
              <th style={{ textAlign: 'left', padding: '8px' }}>缺项与口径摘要</th>
            </tr>
          </thead>
          <tbody>
            {domains.map((item) => {
              const badge = statusBadge(item);
              const dateRange = item.source_min_day || item.source_max_day
                ? `${item.source_min_day || '-'} ~ ${item.source_max_day || '-'}`
                : '-';
              return (
                <tr key={item.domain} data-qdc-domain={item.domain} style={{ borderTop: '1px solid rgba(148, 163, 184, 0.2)' }}>
                  <td style={{ padding: '8px' }}>
                    <strong>{item.label}</strong>
                    <div style={{ fontSize: '11px', opacity: 0.7 }}><code>{item.domain}</code></div>
                  </td>
                  <td style={{ padding: '8px' }}>
                    <span className={`pill pill-${badge.tone}`}>{badge.label}</span>
                  </td>
                  <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>{formatUtc(item.platform_updated_at)}</td>
                  <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>{dateRange}</td>
                  <td style={{ padding: '8px', textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{formatNumber(item.row_count)}</td>
                  <td style={{ padding: '8px' }}>
                    {item.paused ? (
                      <span style={{ color: '#b45309' }}>
                        <PauseCircle size={13} style={{ verticalAlign: 'text-bottom', marginRight: '4px' }} />
                        {item.pause_reason || '已暂停'}
                      </span>
                    ) : '正常'}
                  </td>
                  <td style={{ padding: '8px' }}>{item.gap_summary}</td>
                </tr>
              );
            })}
            {!loading && domains.length === 0 && (
              <tr>
                <td colSpan={7} style={{ padding: '14px', textAlign: 'center', opacity: 0.7 }}>
                  未读取到 QDC 水位记录
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </article>
  );
}
