import { useEffect, useState } from 'react';
import { AlertTriangle, Ban, Check, FileDiff, LoaderCircle, MessageSquareText, RotateCcw, Sparkles } from 'lucide-react';
import {
  acceptEvidenceResearchSynthesisPatch,
  previewEvidenceResearchSynthesisPatch,
  rejectEvidenceResearchSynthesisPatch,
  rollbackEvidenceKnowledgePatch,
  type ResearchSynthesisPatchData,
} from '../../api/client';

const statusLabels: Record<string, string> = {
  previewed: '可预览',
  conflicted: '存在冲突',
  empty: '暂无可综合证据',
  failed: '综合生成失败',
  accepted: '已采纳并写入',
  rejected: '已拒绝并归档',
  rolled_back: '已回退',
  rollback_conflicted: '回退冲突',
  rollback_failed: '回退失败',
};

export function EvidenceResearchSynthesisPanel() {
  const [targetType, setTargetType] = useState<'domain' | 'theme' | 'chain_node' | 'stock'>('domain');
  const [targetId, setTargetId] = useState('');
  const [domainId, setDomainId] = useState('');
  const [question, setQuestion] = useState('');
  const [asOf, setAsOf] = useState('');
  const [vaultPath, setVaultPath] = useState('D:\\Serendipity_obsidian');
  const [data, setData] = useState<ResearchSynthesisPatchData | null>(null);
  const [loading, setLoading] = useState(false);
  const [decisionLoading, setDecisionLoading] = useState(false);
  const [rollbackLoading, setRollbackLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previewRequest, setPreviewRequest] = useState<Parameters<typeof previewEvidenceResearchSynthesisPatch>[0] | null>(null);
  useEffect(() => { setData(null); setPreviewRequest(null); }, [targetType, targetId, domainId, question, asOf, vaultPath]);

  const preview = async () => {
    if (!targetId.trim() || !question.trim() || !asOf || !vaultPath.trim()
        || (['theme', 'chain_node'].includes(targetType) && !domainId.trim())) {
      setData(null);
      setError('请填写对象、研究问题、观察日期和 Vault 路径；题材与节点还需领域 ID。');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const request = {
        targetType,
        targetId: targetId.trim(),
        domainId: ['theme', 'chain_node'].includes(targetType) ? domainId.trim() : undefined,
        question: question.trim(),
        asOf,
        vaultPath: vaultPath.trim(),
      };
      const result = await previewEvidenceResearchSynthesisPatch(request);
      if (!result.ok || !result.data) throw new Error(result.error || '生成研究综合草案失败');
      setData(result.data);
      setPreviewRequest({...request, asOf: result.data.as_of!});
    } catch (previewError) {
      setData(null);
      setError(previewError instanceof Error ? previewError.message : '生成研究综合草案失败');
    } finally {
      setLoading(false);
    }
  };

  const decide = async (decision: 'accept' | 'reject') => {
    if (!data?.change_set_id || !previewRequest) return;
    if (decision === 'accept' && !window.confirm('确认采纳本次研究综合并写入 Vault？')) return;
    setDecisionLoading(true);
    setError(null);
    try {
      const params = {
        ...previewRequest,
        changeSetId: data.change_set_id,
      };
      const result = decision === 'accept'
        ? await acceptEvidenceResearchSynthesisPatch(params)
        : await rejectEvidenceResearchSynthesisPatch(params);
      if (!result.ok || !result.data) throw new Error(result.error || '研究综合变更集处理失败');
      setData(result.data);
    } catch (decisionError) {
      setError(decisionError instanceof Error ? decisionError.message : '研究综合变更集处理失败');
    } finally {
      setDecisionLoading(false);
    }
  };

  const rollback = async () => {
    if (!data?.change_set_id || !previewRequest) return;
    setRollbackLoading(true);
    setError(null);
    try {
      const result = await rollbackEvidenceKnowledgePatch({ changeSetId: data.change_set_id, vaultPath: previewRequest.vaultPath });
      if (!result.ok || !result.data) throw new Error(result.error || '研究综合回退失败');
      setData({ ...data, ...result.data });
    } catch (rollbackError) {
      setError(rollbackError instanceof Error ? rollbackError.message : '研究综合回退失败');
    } finally {
      setRollbackLoading(false);
    }
  };

  const proposal = data?.research_synthesis?.proposal;
  return (
    <div className="knowledge-patch-page research-synthesis">
      <header className="evidence-review-hero knowledge-patch-hero">
        <div>
          <span className="panel-kicker">RESEARCH SYNTHESIS</span>
          <h2><MessageSquareText size={19} />研究综合</h2>
        </div>
      </header>

      <fieldset className="knowledge-patch-toolbar" disabled={loading || decisionLoading || rollbackLoading}>
        <label>
          对象类型
          <select value={targetType} onChange={(event) => setTargetType(event.target.value as typeof targetType)}>
            <option value="domain">领域</option>
            <option value="theme">题材</option>
            <option value="chain_node">产业链节点</option>
            <option value="stock">个股</option>
          </select>
        </label>
        {['theme', 'chain_node'].includes(targetType) && <label>所属领域 ID
          <input value={domainId} onChange={event => setDomainId(event.target.value)} />
        </label>}
        <label>
          对象 ID
          <input value={targetId} onChange={(event) => setTargetId(event.target.value)} placeholder="例如 solar_pv" />
        </label>
        <label>
          观察日期
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <label>
          Vault 路径
          <input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} />
        </label>
        <label className="knowledge-patch-question">
          研究问题
          <textarea value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="例如：需求、供给、催化与主要不确定性分别是什么？" rows={2} />
        </label>
        <button type="button" className="primary-button" onClick={() => void preview()} disabled={loading}>
          {loading ? <LoaderCircle size={14} className="spin" /> : <Sparkles size={14} />}生成综合草案
        </button>
      </fieldset>

      {error && <p className="quality-error">{error}</p>}
      {data && (
        <div className="knowledge-patch-result">
          <div className={`knowledge-patch-status ${data.status}`}>
            {['conflicted', 'failed', 'rollback_conflicted', 'rollback_failed'].includes(data.status) ? <AlertTriangle size={19} /> : <FileDiff size={19} />}
            <div><strong>{statusLabels[data.status] || data.status}</strong><span>{data.change_set_id || data.reason || '未创建变更集'}</span></div>
          </div>
          <div className="knowledge-patch-summary">
            <div><span>可用关系</span><strong>{data.evidence_pack?.usable_relation_count ?? 0}</strong></div>
            <div><span>证据主张</span><strong>{data.counts?.claim_count ?? 0}</strong></div>
            <div><span>新闻来源</span><strong>{data.evidence_pack?.evidence_ids?.length ?? 0}</strong></div>
            <div><span>冲突</span><strong>{data.counts?.conflict_count ?? 0}</strong></div>
          </div>
          {data.as_of && <p>文本观察点：{new Date(data.as_of).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'})}</p>}
          {!!data.evidence_pack?.unresolved?.length && <p className="quality-error">部分研究节点绑定未就绪，当前综合仅含可用关系。</p>}
          {!!data.evidence_pack?.items?.length && <details className="knowledge-patch-policy-details"><summary>冻结文本依据</summary>
            {data.evidence_pack.items.map(item => <article key={item.relation_id}>
              <strong>{item.object_name} · {item.title}</strong><p>{item.published_at} · 衰减系数 {item.evaluation.decay_factor.toFixed(4)}</p>
              {item.answer.evaluations.map((impact, index) => <p key={index}>{impact.direction}：{impact.outcome} · {impact.explanation}</p>)}
              {item.answer.limitations.map((value, index) => <small key={index}>{value}</small>)}
            </article>)}
          </details>}
          {proposal && (
            <article className="knowledge-patch-policy">
              <strong>{proposal.title}</strong>
              <p>{proposal.summary}</p>
              {proposal.claims?.map((claim, index) => (
                <div key={`${claim.text}-${index}`}>
                  <span>{claim.text}</span>
                  <small>关系 {claim.relation_ids.join('、')} · 证据 {claim.evidence_ids.join('、')} · 支持度 {(claim.confidence * 100).toFixed(0)}%</small>
                  <small>不确定性：{claim.uncertainty}</small>
                </div>
              ))}
              {proposal.unknowns?.length ? <p>未知项：{proposal.unknowns.join('；')}</p> : null}
              {proposal.follow_up_questions?.length ? <p>后续问题：{proposal.follow_up_questions.join('；')}</p> : null}
            </article>
          )}
          {data.change_set_id && (data.status === 'previewed' || data.status === 'conflicted') && (
            <div className="knowledge-patch-actions">
              <button type="button" className="primary-button" onClick={() => void decide('accept')} disabled={decisionLoading || data.status === 'conflicted'}>
                {decisionLoading ? <LoaderCircle size={14} className="spin" /> : <Check size={14} />}采纳并写入 Vault
              </button>
              <button type="button" className="secondary-button" onClick={() => void decide('reject')} disabled={decisionLoading}>
                <Ban size={14} />拒绝并归档
              </button>
            </div>
          )}
          {data.status === 'accepted' && data.rollback_available !== false && (
            <div className="knowledge-patch-actions">
              <button type="button" className="secondary-button" onClick={() => void rollback()} disabled={rollbackLoading}>
                {rollbackLoading ? <LoaderCircle size={14} className="spin" /> : <RotateCcw size={14} />}回退本次变更
              </button>
            </div>
          )}
          {data.operations?.length ? <details className="knowledge-patch-policy-details"><summary>查看文件变更</summary>{data.operations.map((operation) => <details key={operation.operation_id}><summary><code>{operation.path}</code> · {operation.action}</summary><pre style={{whiteSpace: 'pre-wrap', overflowWrap: 'anywhere'}}>{operation.content}</pre></details>)}</details> : null}
        </div>
      )}
    </div>
  );
}
