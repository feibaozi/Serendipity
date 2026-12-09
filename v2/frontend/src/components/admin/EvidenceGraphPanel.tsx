import { useCallback, useEffect, useState } from 'react';
import { FileSearch, History, Link2, LoaderCircle, RefreshCw } from 'lucide-react';
import {
  fetchEvidenceGraph,
  fetchEvidenceRelationContext,
  type EvidenceGraphData,
  type EvidenceRelationContext,
} from '../../api/client';

const targetLabels: Record<string, string> = {
  domain: '领域',
  theme: '题材',
  chain_node: '产业链节点',
  stock: '个股',
  catalyst_event: '催化事件',
  research_event: '研究事件',
  fact: '证据',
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

function todayDate() {
  return new Date().toISOString().slice(0, 10);
}

function formatDate(value?: string | null) {
  return value ? value.slice(0, 19).replace('T', ' ') : '—';
}

function confidence(value: number) {
  return `${(Number(value || 0) * 100).toFixed(0)}%`;
}

function textQualityLabel(level?: string) {
  return {
    full_text: '完整正文',
    summary_only: '仅有摘要',
    metadata_only: '仅有元数据',
    not_applicable: '非文本证据',
  }[level || ''] || '文本状态未知';
}

export function EvidenceGraphPanel() {
  const [targetType, setTargetType] = useState('');
  const [targetId, setTargetId] = useState('');
  const [reviewStatus, setReviewStatus] = useState('');
  const [asOf, setAsOf] = useState(todayDate);
  const [graph, setGraph] = useState<EvidenceGraphData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [context, setContext] = useState<EvidenceRelationContext | null>(null);
  const [contextLoading, setContextLoading] = useState(false);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSelectedId(null);
    setContext(null);
    try {
      const response = await fetchEvidenceGraph({
        targetType: targetType || undefined,
        targetId: targetId.trim() || undefined,
        reviewStatus: reviewStatus || undefined,
        asOf: asOf || undefined,
        limit: 100,
      });
      if (!response.ok || !response.data) throw new Error(response.error || '读取证据图谱失败');
      setGraph(response.data);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '读取证据图谱失败');
    } finally {
      setLoading(false);
    }
  }, [asOf, reviewStatus, targetId, targetType]);

  useEffect(() => {
    void loadGraph();
  }, [loadGraph]);

  const openContext = async (relationId: string) => {
    setSelectedId(relationId);
    setContextLoading(true);
    setError(null);
    try {
      const response = await fetchEvidenceRelationContext(relationId);
      if (!response.ok || !response.data) throw new Error(response.error || '读取证据上下文失败');
      setContext(response.data);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '读取证据上下文失败');
    } finally {
      setContextLoading(false);
    }
  };

  return (
    <section className="evidence-graph-page">
      <header className="evidence-review-hero">
        <div>
          <span className="panel-kicker">SEMANTIC EVIDENCE GRAPH</span>
          <h2><Link2 size={19} /> 文本证据图谱</h2>
          <p>把已入库证据与领域、题材、产业链节点和个股的关系集中展示。这里只读，不修改评分、信号和每日闭环。</p>
        </div>
        <button type="button" className="quiet-button" onClick={() => void loadGraph()} disabled={loading}>
          <RefreshCw size={14} className={loading ? 'spin' : undefined} />刷新图谱
        </button>
      </header>

      <div className="evidence-graph-policy">
        <History size={15} />
        <span>历史截点：{asOf || '未设置'} · 严格排除截点后的关系；正文需通过“查看上下文”按需读取。</span>
      </div>

      <div className="evidence-graph-toolbar">
        <label>
          对象类型
          <select value={targetType} onChange={(event) => setTargetType(event.target.value)}>
            <option value="">全部对象</option>
            <option value="domain">领域</option>
            <option value="theme">题材</option>
            <option value="chain_node">产业链节点</option>
            <option value="stock">个股</option>
            <option value="catalyst_event">催化事件</option>
            <option value="research_event">研究事件</option>
          </select>
        </label>
        <label>
          对象 ID
          <input value={targetId} onChange={(event) => setTargetId(event.target.value)} placeholder="如 solar_pv" />
        </label>
        <label>
          审核状态
          <select value={reviewStatus} onChange={(event) => setReviewStatus(event.target.value)}>
            <option value="">全部状态</option>
            <option value="candidate">待审核</option>
            <option value="confirmed">已确认</option>
            <option value="rejected">已拒绝</option>
            <option value="superseded">已替代</option>
          </select>
        </label>
        <label>
          历史截点
          <input type="date" value={asOf} max={todayDate()} onChange={(event) => setAsOf(event.target.value)} />
        </label>
        <button type="button" className="primary-button" onClick={() => void loadGraph()} disabled={loading}>
          <FileSearch size={15} />查询
        </button>
      </div>

      {error && <p className="quality-error">{error}</p>}
      <div className="evidence-graph-summary">
        <div><span>可见关系边</span><strong>{graph?.edge_count ?? '—'}</strong></div>
        <div><span>可见节点</span><strong>{graph?.nodes.length ?? '—'}</strong></div>
        <div><span>总关系边</span><strong>{graph?.total_count ?? '—'}</strong></div>
        <div><span>时间口径</span><strong>{graph?.temporal_policy === 'as_of_strict' ? '严格截点' : '当前范围'}</strong></div>
      </div>

      {loading ? (
        <div className="evidence-review-empty"><LoaderCircle className="spin" size={17} />正在读取证据图谱…</div>
      ) : graph && graph.records.length === 0 ? (
        <div className="evidence-review-empty"><FileSearch size={17} />当前筛选下没有证据关系</div>
      ) : graph ? (
        <div className="evidence-graph-layout">
          <div className="evidence-graph-list">
            {graph.records.map((record) => {
              const relation = record.relation;
              const sourceTitle = record.source_article?.title || record.evidence?.title || record.evidence?.evidence_id || '未命名证据';
              const sourceSummary = record.source_article?.summary || record.evidence?.summary || '没有摘要。';
              const sourceName = record.source_article?.source || record.evidence?.source_name || record.evidence?.source_provider || '未知来源';
              const sourcePublishedAt = record.source_article?.published_at || record.evidence?.published_at;
              const textQuality = record.text_quality;
              const active = selectedId === relation.relation_id;
              return (
                <article className={`evidence-graph-row${active ? ' active' : ''}`} key={record.edge_id}>
                  <div className="evidence-graph-row-head">
                    <strong>{sourceTitle}</strong>
                    <span className={`evidence-review-status ${relation.review_status}`}>{relation.review_status}</span>
                  </div>
                  <div className="evidence-graph-row-meta">
                    <span>{targetLabels[relation.target_type] || relation.target_type} · {relation.target_id}</span>
                    <span>{relationLabels[relation.relation_type] || relation.relation_type}</span>
                    <span>置信度 {confidence(relation.confidence)}</span>
                    <span>文本：{textQualityLabel(textQuality.level)}</span>
                    <span>{formatDate(relation.valid_from || relation.created_at)}</span>
                  </div>
                  <p>{sourceSummary}</p>
                  <div className="evidence-graph-row-foot">
                    <small>{sourceName} · {formatDate(sourcePublishedAt)}</small>
                    <button type="button" className="quiet-button" onClick={() => void openContext(relation.relation_id)} disabled={contextLoading && active}>
                      {contextLoading && active ? <LoaderCircle size={14} className="spin" /> : <FileSearch size={14} />}查看上下文
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
          {context && selectedId && (
            <aside className="evidence-graph-context">
              <span className="panel-kicker">SOURCE CONTEXT</span>
              <h3>{context.source_article?.title || context.evidence?.title || '证据上下文'}</h3>
              <div className="evidence-review-facts">
                <span>对象：<strong>{targetLabels[context.relation.target_type] || context.relation.target_type} · {context.relation.target_id}</strong></span>
                <span>关系：<strong>{relationLabels[context.relation.relation_type] || context.relation.relation_type}</strong></span>
                <span>匹配：<strong>{context.relation.match_method}</strong></span>
                <span>文本：<strong>{textQualityLabel(context.text_quality?.level)}</strong></span>
              </div>
              <p>{context.source_article?.summary || context.evidence?.summary || '没有摘要。'}</p>
              <details open>
                <summary>查看原文正文</summary>
                {context.text_quality?.level === 'full_text' && context.source_article ? (
                  context.source_article.content ? (
                    <p>{context.source_article.content}</p>
                  ) : (
                    <p className="evidence-context-note">文本状态标记为完整正文，但正文读取为空，请检查来源记录。</p>
                  )
                ) : context.text_quality?.level === 'not_applicable' ? (
                  <p className="evidence-context-note">该证据为非文本证据，不适用原文正文。</p>
                ) : context.source_article ? (
                  <p className="evidence-context-note">已关联到原文记录，但当前来源未提供独立正文；上方显示的是已保存摘要。</p>
                ) : (
                  <p className="evidence-context-note">关系已关联，但当前证据没有对应的原文记录。</p>
                )}
              </details>
            </aside>
          )}
        </div>
      ) : null}
      {graph?.truncated && <div className="evidence-graph-footnote">当前只显示前 100 条关系边，请缩小对象或日期范围后继续查询。</div>}
    </section>
  );
}
