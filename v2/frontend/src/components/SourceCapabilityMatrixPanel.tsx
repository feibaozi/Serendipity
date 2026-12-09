import { useCallback, useEffect, useMemo, useState } from 'react';
import { ChevronRight, Database, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  fetchSourceCapabilities,
  type SourceCapability,
  type SourceCapabilityGroup,
  type SourceCapabilityMatrix,
} from '../api/client';

function statusLabel(status: string) {
  return ({
    passed: '已通过',
    degraded: '部分可用',
    failed: '失败',
    untested: '未审计',
  } as Record<string, string>)[status] ?? status;
}

function statusClass(status: string) {
  if (status === 'passed') return 'passed';
  if (status === 'degraded') return 'degraded';
  if (status === 'failed') return 'failed';
  return 'untested';
}

function formatDate(value: string | null) {
  return value ? value.slice(0, 10) : '-';
}

function GroupCard({ group, sources }: { group: SourceCapabilityGroup; sources: SourceCapability[] }) {
  return (
    <article className="source-capability-group">
      <div className="source-capability-group-head">
        <div>
          <strong>{group.label}</strong>
          <small>{group.description}</small>
        </div>
        <span className={`source-capability-status ${statusClass(group.status)}`}>{statusLabel(group.status)}</span>
      </div>
      <div className="source-capability-group-meta">
        <span>{group.source_count} 个来源</span>
        <span>{Array.from(new Set(sources.map((source) => source.category_label))).join(' / ')}</span>
      </div>
      <div className="source-capability-sources">
        {sources.map((source) => (
          <details className="source-capability-source" key={source.source_id}>
            <summary>
              <ChevronRight size={14} />
              <span>
                <strong>{source.source_id}</strong>
                <small>{source.category_label} · {source.recommendation === 'unassessed' ? '未评估角色' : source.recommendation}</small>
              </span>
              <em className={`source-capability-status ${statusClass(source.status)}`}>{statusLabel(source.status)}</em>
            </summary>
            <div className="source-capability-source-detail">
              <div><span>目标数据层</span><strong>{source.data_layer}</strong></div>
              <div><span>刷新要求</span><strong>{source.freshness_rule}</strong></div>
              <div><span>最近观测日</span><strong>{formatDate(source.latest_date)}</strong></div>
              <div><span>观测行数</span><strong>{source.row_count?.toLocaleString() ?? '-'}</strong></div>
              <div className="source-capability-detail-wide"><span>业务用途</span><strong>{source.business_uses.join('、') || '-'}</strong></div>
              <div className="source-capability-detail-wide"><span>必需字段</span><code>{source.required_fields.join(', ') || '-'}</code></div>
              <div className="source-capability-detail-wide"><span>历史要求</span><strong>{source.history_requirement}</strong></div>
              {source.error_message && <div className="source-capability-detail-wide source-capability-error"><span>最近错误</span><strong>{source.error_type ?? 'source_error'} · {source.error_message}</strong></div>}
            </div>
          </details>
        ))}
      </div>
    </article>
  );
}

export function SourceCapabilityMatrixPanel({ auditRunId }: { auditRunId?: string | null }) {
  const [matrix, setMatrix] = useState<SourceCapabilityMatrix | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await fetchSourceCapabilities();
      if (!result.ok || !result.data) throw new Error(result.error || '读取来源能力矩阵失败');
      setMatrix(result.data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '读取来源能力矩阵失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [auditRunId, load]);

  const sourcesByGroup = useMemo(() => {
    const groups = new Map<string, SourceCapability[]>();
    for (const source of matrix?.sources ?? []) {
      groups.set(source.group_id, [...(groups.get(source.group_id) ?? []), source]);
    }
    return groups;
  }, [matrix]);

  return (
    <article className="panel source-capability-panel">
      <div className="panel-title split">
        <span><ShieldCheck size={18} /><h2>来源能力基线</h2></span>
        <button type="button" onClick={() => void load()} disabled={loading} title="刷新来源能力基线">
          <RefreshCw size={15} />{loading ? '读取中' : '刷新'}
        </button>
      </div>
      <p className="source-capability-intro">先确认来源能提供什么，再决定是否进入事实层和领域分析；本区只读，不触发探针、不写入业务数据。</p>
      {error && <p className="quality-error">{error}</p>}
      {loading && !matrix && <p className="muted">正在读取来源能力基线…</p>}
      {matrix && (
        <>
          <div className="source-capability-summary">
            {matrix.groups.map((group) => (
              <div className={`source-capability-summary-card ${statusClass(group.status)}`} key={group.group_id}>
                <Database size={15} />
                <span><strong>{group.label}</strong><small>{group.source_count} 个来源 · {statusLabel(group.status)}</small></span>
              </div>
            ))}
          </div>
          <div className="source-capability-grid">
            {matrix.groups.map((group) => <GroupCard key={group.group_id} group={group} sources={sourcesByGroup.get(group.group_id) ?? []} />)}
          </div>
          <div className="source-capability-policy">
            <strong>使用边界</strong>
            <span>{matrix.policy.untested_status}</span>
            <span>{matrix.policy.fact_boundary}</span>
            <small>{matrix.audit_run_id ? `最近审计：${matrix.audit_run_id} · ${formatDate(matrix.audited_at)}` : '尚未运行来源审计'}</small>
          </div>
        </>
      )}
    </article>
  );
}
