import { useState } from 'react';
import { FileSearch, FolderTree, Link2, LoaderCircle, ShieldCheck } from 'lucide-react';
import { fetchEvidenceAffectedPages, type AffectedPagesData } from '../../api/client';

const statusLabels: Record<string, string> = {
  ready: '已识别',
  empty: '没有可见关系',
  blocked: '暂不可识别',
};

const pathStatusLabels: Record<string, string> = {
  exists: '已存在',
  missing: '待创建',
  not_checked: '未检查',
  not_provisioned: '暂未配置页面',
};

const relationLabels: Record<string, string> = {
  mentions: '提及',
  supports: '支持',
  contradicts: '冲突',
  affected: '影响',
  catalyst: '催化',
  supply: '供给',
  demand: '需求',
  risk: '风险',
  company_exposure: '公司暴露',
  derived_from: '派生自',
};

function confidenceLabel(value: number) {
  return `${(Number(value || 0) * 100).toFixed(0)}%`;
}

export function EvidenceAffectedPagesPanel() {
  const [relationId, setRelationId] = useState('');
  const [asOf, setAsOf] = useState('');
  const [vaultPath, setVaultPath] = useState('');
  const [data, setData] = useState<AffectedPagesData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inspect = async () => {
    const normalizedId = relationId.trim();
    if (!normalizedId) {
      setError('请输入已确认的证据关系 ID。');
      setData(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await fetchEvidenceAffectedPages({
        relationId: normalizedId,
        asOf: asOf || undefined,
        vaultPath: vaultPath.trim() || undefined,
      });
      if (!result.ok || !result.data) throw new Error(result.error || '读取受影响页面失败');
      setData(result.data);
    } catch (inspectError) {
      setData(null);
      setError(inspectError instanceof Error ? inspectError.message : '读取受影响页面失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="evidence-affected-pages-page">
      <header className="evidence-review-hero evidence-affected-pages-hero">
        <div>
          <span className="panel-kicker">AFFECTED KNOWLEDGE PAGES</span>
          <h2><FolderTree size={19} />受影响页面识别</h2>
          <p>按一条已确认证据关系，聚合同一来源的领域、题材、产业链节点和研究页面。这里只读，不批量创建或改写页面。</p>
        </div>
        <span className="obsidian-source-preview-badge"><ShieldCheck size={14} />确认关系范围</span>
      </header>

      <div className="evidence-affected-pages-policy">
        <strong>当前边界</strong>
        <span>只读取已确认关系</span>
        <span>同一来源只保留一个 Source 页</span>
        <span>不写数据库、不调用 LLM</span>
      </div>

      <div className="evidence-affected-pages-toolbar">
        <label>
          证据关系 ID
          <input
            value={relationId}
            onChange={(event) => setRelationId(event.target.value)}
            placeholder="例如 rel_..."
            onKeyDown={(event) => { if (event.key === 'Enter') void inspect(); }}
          />
        </label>
        <label>
          历史截面（可选）
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <label>
          Vault 路径（可选）
          <input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} placeholder="D:\\Serendipity_obsidian" />
        </label>
        <button type="button" className="primary-button" onClick={() => void inspect()} disabled={loading}>
          {loading ? <LoaderCircle size={14} className="spin" /> : <FileSearch size={14} />}检查受影响页面
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      {!data && !error && !loading && (
        <div className="evidence-review-empty evidence-affected-pages-empty">
          <FolderTree size={22} />
          <strong>等待输入已确认的证据关系</strong>
          <span>可先在“候选关联审核”中确认关系，再输入关系 ID。</span>
        </div>
      )}

      {data && (
        <div className="evidence-affected-pages-result">
          <div className="evidence-affected-pages-summary">
            <div><span>状态</span><strong>{statusLabels[data.status] || data.status}</strong></div>
            <div><span>确认关系</span><strong>{data.counts.confirmed_relations}</strong></div>
            <div><span>建议页面</span><strong>{data.counts.page_count}</strong></div>
            <div><span>未配置页面类型</span><strong>{data.counts.unmapped_count}</strong></div>
          </div>

          {data.reason && <p className="evidence-affected-pages-reason">{data.reason}</p>}

          {data.source_page && (
            <article className="evidence-affected-pages-source">
              <div>
                <span className="panel-kicker">SOURCE PAGE</span>
                <h3>{data.source_page.doc_id}</h3>
                <p>同一来源只生成一个 Source 页面，其他页面通过关系引用它。</p>
              </div>
              <div className="evidence-affected-pages-path">
                <span>{pathStatusLabels[data.source_page.path_status] || data.source_page.path_status}</span>
                <code>{data.source_page.relative_path}</code>
              </div>
            </article>
          )}

          {data.pages.length > 0 && (
            <div className="evidence-affected-pages-list">
              {data.pages.map((page) => (
                <article className="evidence-affected-pages-card" key={`${page.page_type}:${page.target_id}`}>
                  <div className="evidence-affected-pages-card-head">
                    <div>
                      <span className="evidence-affected-pages-type">{page.page_label}</span>
                      <h3>{page.target_id}</h3>
                    </div>
                    <span className={`evidence-affected-pages-status ${page.path_status}`}>
                      {pathStatusLabels[page.path_status] || page.path_status}
                    </span>
                  </div>
                  <code>{page.relative_path}</code>
                  <div className="evidence-affected-pages-meta">
                    <span>关系 {page.relation_ids.length} 条</span>
                    <span>置信度 {confidenceLabel(page.max_confidence)}</span>
                    <span>{page.relation_types.map((value) => relationLabels[value] || value).join('、')}</span>
                  </div>
                </article>
              ))}
            </div>
          )}

          {data.unmapped_targets.length > 0 && (
            <details className="evidence-affected-pages-unmapped" open>
              <summary><Link2 size={14} />未映射到知识页契约的对象</summary>
              {data.unmapped_targets.map((item) => (
                <div key={item.relation_id}>
                  <strong>{item.target_label} · {item.target_id}</strong>
                  <span>{item.reason}</span>
                </div>
              ))}
            </details>
          )}

          {data.notes?.map((note) => <p className="evidence-affected-pages-note" key={note}>{note}</p>)}
        </div>
      )}
    </section>
  );
}
