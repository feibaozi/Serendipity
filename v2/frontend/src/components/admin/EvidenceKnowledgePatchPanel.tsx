import { useEffect, useState } from 'react';
import { AlertTriangle, Ban, Check, FileDiff, LoaderCircle, RotateCcw, ShieldCheck, Sparkles } from 'lucide-react';
import {
  acceptEvidenceKnowledgePatch,
  fetchEvidenceKnowledgeChangeSets,
  previewEvidenceKnowledgePatch,
  rejectEvidenceKnowledgePatch,
  rollbackEvidenceKnowledgePatch,
  type KnowledgePatchPreviewData,
  type KnowledgePatchOperation,
  type KnowledgeChangeSetSummary,
} from '../../api/client';
import { EvidenceResearchSynthesisPanel } from './EvidenceResearchSynthesisPanel';

const statusLabels: Record<string, string> = {
  previewed: '可预览',
  conflicted: '存在冲突',
  blocked: '暂不可生成',
  empty: '无可用变更',
  accepted: '已采纳并写入',
  rejected: '已拒绝并归档',
  rolled_back: '已回退',
  rollback_conflicted: '回退冲突',
  rollback_failed: '回退失败',
};

const actionLabels: Record<string, string> = {
  create: '建议创建页面',
  unchanged: '页面无变化',
  conflict: '页面有冲突',
  create_page_link: '建议建立页面链接',
  propose_page_link: '建议补充页面链接',
  link_present: '已有页面链接',
};

function OperationCard({ operation }: { operation: KnowledgePatchOperation }) {
  const content = operation.content || '';
  const headerEnd = content.startsWith('---\n') ? content.indexOf('\n---\n', 4) : -1;
  const body = headerEnd >= 0 ? content.slice(headerEnd + 5).trimStart() : content;
  return (
    <article className={`knowledge-patch-operation ${operation.action === 'conflict' ? 'conflict' : ''}`}>
      <div className="knowledge-patch-operation-head">
        <span>{actionLabels[operation.action] || operation.action}</span>
        <strong>{operation.operation_type === 'source_page_sync' ? 'Source 页' : '知识页'}</strong>
      </div>
      <code>{operation.path}</code>
      {operation.target_id && <p>{operation.target_type} · {operation.target_id}</p>}
      <div className="knowledge-patch-hashes">
        {operation.base_sha256 ? <span>当前 {operation.base_sha256.slice(0, 12)}…</span> : <span>当前不存在</span>}
        {operation.proposed_sha256 && <span>提案 {operation.proposed_sha256.slice(0, 12)}…</span>}
      </div>
      {operation.content && <details className="knowledge-patch-content">
        <summary>查看拟写入内容</summary>
        <pre>{body}</pre>
        {headerEnd >= 0 && <details><summary>文档元数据</summary><pre>{content.slice(0, headerEnd + 5)}</pre></details>}
      </details>}
    </article>
  );
}

export type KnowledgePatchSelection = {relationId: string; objectName: string; asOf: string};

export function EvidenceKnowledgePatchPanel({ selection }: {selection?: KnowledgePatchSelection}) {
  const [view, setView] = useState<'relation' | 'synthesis'>('relation');
  const [relationId, setRelationId] = useState(selection?.relationId || '');
  const [vaultPath, setVaultPath] = useState('D:\\Serendipity_obsidian');
  const [asOf, setAsOf] = useState(selection?.asOf || '');
  const [data, setData] = useState<KnowledgePatchPreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [decisionLoading, setDecisionLoading] = useState(false);
  const [rollbackLoading, setRollbackLoading] = useState(false);
  const [pendingSets, setPendingSets] = useState<KnowledgeChangeSetSummary[]>([]);
  const [queueLoading, setQueueLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busy = loading || decisionLoading || rollbackLoading;
  const observationDay = asOf.length > 10
    ? new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(asOf))
    : asOf;

  const loadQueue = async () => {
    if (selection) return;
    setQueueLoading(true);
    try {
      const result = await fetchEvidenceKnowledgeChangeSets({ limit: 200 });
      if (!result.ok || !result.data) throw new Error(result.error || '读取待处理变更集失败');
      setPendingSets(result.data.items.filter((item) => item.status === 'previewed' || item.status === 'conflicted'));
    } catch (queueError) {
      setError(queueError instanceof Error ? queueError.message : '读取待处理变更集失败');
    } finally {
      setQueueLoading(false);
    }
  };

  useEffect(() => {
    void loadQueue();
  }, []);

  const preview = async () => {
    if (!relationId.trim() || !vaultPath.trim()) {
      setError('请输入已确认的证据关系 ID 和 Vault 绝对路径。');
      setData(null);
      return;
    }
    setLoading(true);
    setError(null);
    setData(null);
    try {
      const result = await previewEvidenceKnowledgePatch({ relationId: relationId.trim(), vaultPath: vaultPath.trim(), asOf: asOf || undefined });
      if (!result.ok || !result.data) throw new Error(result.error || '生成知识变更集失败');
      setData(result.data);
      void loadQueue();
    } catch (previewError) {
      setData(null);
      setError(previewError instanceof Error ? previewError.message : '生成知识变更集失败');
    } finally {
      setLoading(false);
    }
  };

  const decide = async (decision: 'accept' | 'reject') => {
    if (!data?.change_set_id) return;
    if (decision === 'accept' && !window.confirm('确认采纳本次变更并写入 Vault？')) return;
    setDecisionLoading(true);
    setError(null);
    try {
      const result = decision === 'accept'
        ? await acceptEvidenceKnowledgePatch({
            changeSetId: data.change_set_id,
            relationId: data.relation_id,
            vaultPath: vaultPath.trim(),
            asOf: data.as_of || undefined,
          })
        : await rejectEvidenceKnowledgePatch({
            changeSetId: data.change_set_id,
            relationId: data.relation_id,
            vaultPath: vaultPath.trim(),
            asOf: data.as_of || undefined,
          });
      if (!result.ok || !result.data) throw new Error(result.error || '变更集处理失败');
      setData(result.data);
      void loadQueue();
    } catch (decisionError) {
      setError(decisionError instanceof Error ? decisionError.message : '变更集处理失败');
    } finally {
      setDecisionLoading(false);
    }
  };

  const rollback = async () => {
    if (!data?.change_set_id || !['accepted', 'rollback_conflicted', 'rollback_failed'].includes(data.status)) return;
    if (!window.confirm('确认回退本次已采纳的变更？若页面在采纳后被修改，系统将自动拒绝回退且不覆盖修改。')) return;
    setRollbackLoading(true);
    setError(null);
    try {
      const result = await rollbackEvidenceKnowledgePatch({
        changeSetId: data.change_set_id,
        vaultPath: vaultPath.trim(),
      });
      if (!result.ok || !result.data) throw new Error(result.error || '变更集回退失败');
      setData({ ...data, ...result.data });
      void loadQueue();
    } catch (rollbackError) {
      setError(rollbackError instanceof Error ? rollbackError.message : '变更集回退失败');
    } finally {
      setRollbackLoading(false);
    }
  };

  return (
    <section className="knowledge-patch-page">
      {!selection && <div className="evidence-workspace-tabs" aria-label="知识变更集方式">
        <button type="button" className={view === 'relation' ? 'active' : ''} onClick={() => setView('relation')}>关系知识卡片</button>
        <button type="button" className={view === 'synthesis' ? 'active' : ''} onClick={() => setView('synthesis')}>研究综合</button>
      </div>}
      {!selection && view === 'synthesis' ? <EvidenceResearchSynthesisPanel /> : <>
      <header className="evidence-review-hero knowledge-patch-hero">
        <div>
          <span className="panel-kicker">KNOWLEDGE CHANGE SET</span>
          <h2><FileDiff size={19} />知识变更集预览</h2>
          <p>把已确认的证据关系转换成可审阅的页面变更提案。只有人工采纳后才会写入 Vault。</p>
          {selection && <p>{selection.objectName} · 观察点 {selection.asOf}</p>}
        </div>
        <span className="obsidian-source-preview-badge"><ShieldCheck size={14} />人工采纳前</span>
      </header>

      <div className="knowledge-patch-policy">
        <strong>当前边界</strong>
        <span>Source 页生成确定性内容</span>
        <span>冻结解释与来源分开保存</span>
        <span>现有内容变化则标记冲突</span>
        <span>采纳前不写入</span>
      </div>

      {!selection && <div className="knowledge-patch-queue">
        <div className="knowledge-patch-queue-head">
          <div>
            <strong>待处理变更集</strong>
            <span>只展示尚未采纳或拒绝的结构化登记，不读取数据库中的正文。</span>
          </div>
          <button type="button" className="secondary-button" onClick={() => void loadQueue()} disabled={queueLoading}>
            {queueLoading ? <LoaderCircle size={14} className="spin" /> : <ShieldCheck size={14} />}刷新队列
          </button>
        </div>
        {pendingSets.length === 0 ? (
          <div className="knowledge-patch-queue-empty">当前没有待处理变更集。</div>
        ) : (
          <div className="knowledge-patch-queue-list">
            {pendingSets.map((item) => (
              <article key={item.change_set_id} className="knowledge-patch-queue-item">
                <div>
                  <strong>{item.status === 'conflicted' ? '存在冲突' : '待人工处理'}</strong>
                  <code>{item.change_set_id}</code>
                  <span>{item.relation_id} · {item.operation_count} 个操作 · {item.updated_at}</span>
                </div>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={busy}
                  onClick={() => {
                    setRelationId(item.relation_id);
                    setVaultPath(item.vault_path);
                    setAsOf(item.as_of || '');
                    setData(null);
                    setError(null);
                  }}
                >
                  使用
                </button>
              </article>
            ))}
          </div>
        )}
      </div>}

      <div className="knowledge-patch-toolbar">
        <label>
          {relationId.startsWith('driver_reading_') ? '共享影响 ID' : '证据关系 ID'}
          <input value={relationId} readOnly={Boolean(selection)} disabled={busy} onChange={(event) => { setRelationId(event.target.value); setData(null); }} placeholder="例如 stdrel_..." onKeyDown={(event) => { if (event.key === 'Enter' && !busy) void preview(); }} />
        </label>
        <label>
          Vault 路径
          <input value={vaultPath} disabled={busy} onChange={(event) => { setVaultPath(event.target.value); setData(null); }} placeholder="D:\\Serendipity_obsidian" />
        </label>
        <label>
          历史截面（可选）
          <input type="date" value={observationDay} readOnly={Boolean(selection)} disabled={busy} onChange={(event) => { setAsOf(event.target.value); setData(null); }} />
        </label>
        <button type="button" className="primary-button" onClick={() => void preview()} disabled={busy}>
          {loading ? <LoaderCircle size={14} className="spin" /> : <Sparkles size={14} />}生成变更预览
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      {!data && !error && !loading && (
        <div className="evidence-review-empty knowledge-patch-empty">
          <FileDiff size={22} />
          <strong>等待生成知识变更集</strong>
          <span>选择已准入的标准文本关系，或已有知识关系。</span>
        </div>
      )}

      {data && (
        <div className="knowledge-patch-result">
          <div className={`knowledge-patch-status ${data.status}`}>
            {data.status === 'conflicted' || data.status === 'blocked' || data.status === 'rollback_conflicted' || data.status === 'rollback_failed' ? <AlertTriangle size={19} /> : <FileDiff size={19} />}
            <div><strong>{statusLabels[data.status] || data.status}</strong><span>{data.change_set_id || data.reason || '没有生成变更集'}</span></div>
          </div>
          {data.change_set_id && (data.status === 'previewed' || data.status === 'conflicted') && (
            <div className="knowledge-patch-actions">
              <button
                type="button"
                className="primary-button"
                onClick={() => void decide('accept')}
                disabled={decisionLoading || data.status === 'conflicted'}
                title={data.status === 'conflicted' ? '先解决冲突并重新生成预览' : '采纳并写入 Vault'}
              >
                {decisionLoading ? <LoaderCircle size={14} className="spin" /> : <Check size={14} />}采纳并写入 Vault
              </button>
              <button type="button" className="secondary-button" onClick={() => void decide('reject')} disabled={decisionLoading}>
                {decisionLoading ? <LoaderCircle size={14} className="spin" /> : <Ban size={14} />}拒绝并归档
              </button>
            </div>
          )}
          {(data.status === 'accepted' || data.status === 'rejected') && data.manifest_path && (
            <div className="knowledge-patch-decision-note">
              审计清单：<code>{data.manifest_path}</code>
            </div>
          )}
          {((data.status === 'accepted' && data.rollback_available !== false) || data.status === 'rollback_conflicted' || data.status === 'rollback_failed') && (
            <div className="knowledge-patch-actions">
              <button type="button" className="secondary-button" onClick={() => void rollback()} disabled={rollbackLoading}>
                {rollbackLoading ? <LoaderCircle size={14} className="spin" /> : <RotateCcw size={14} />}
                {data.status === 'accepted' ? '回退本次变更' : '修正后重试回退'}
              </button>
            </div>
          )}
          {(data.status === 'rolled_back' || data.status === 'rollback_conflicted' || data.status === 'rollback_failed') && (
            <div className="knowledge-patch-decision-note">
              {data.manifest_path && <>回退审计清单：<code>{data.manifest_path}</code></>}
              {data.error && <span>{data.error}</span>}
              {data.restored_paths && data.restored_paths.length > 0 && <span>恢复 {data.restored_paths.length} 个页面</span>}
              {data.deleted_paths && data.deleted_paths.length > 0 && <span>删除 {data.deleted_paths.length} 个本次新建页面</span>}
            </div>
          )}
          {data.counts && (
            <div className="knowledge-patch-summary">
              <div><span>操作</span><strong>{data.counts.operation_count}</strong></div>
              <div><span>新建页面</span><strong>{data.counts.create_count}</strong></div>
              <div><span>链接提案</span><strong>{data.counts.link_proposal_count}</strong></div>
              <div><span>冲突</span><strong>{data.counts.conflict_count}</strong></div>
            </div>
          )}
          {data.conflicts.length > 0 && (
            <div className="knowledge-patch-conflicts">
              <strong>发现现有页面内容变化，未允许覆盖</strong>
              {data.conflicts.map((conflict) => <p key={conflict.operation_id}>{conflict.path} · {conflict.reason}</p>)}
            </div>
          )}
          {data.operations.length > 0 && (
            <div className="knowledge-patch-operations">
              {data.operations.map((operation) => <OperationCard key={operation.operation_id} operation={operation} />)}
            </div>
          )}
          <details className="knowledge-patch-policy-details">
            <summary>查看变更集规则</summary>
            {data.policy.map((item) => <p key={item}>{item}</p>)}
          </details>
        </div>
      )}
      </>}
    </section>
  );
}
