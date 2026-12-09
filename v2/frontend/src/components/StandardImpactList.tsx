import { lazy, Suspense, useEffect, useState } from 'react';
import { FilePlus2 } from 'lucide-react';
import type { SharedImpacts } from '../api/client';
import { AdminTaskDrawer } from './admin/AdminTaskDrawer';
import type { KnowledgePatchSelection } from './admin/EvidenceKnowledgePatchPanel';
import { textObservationDate } from './TextObservationDate';

const KnowledgePatchPanel = lazy(() => import('./admin/EvidenceKnowledgePatchPanel').then(module => ({default:module.EvidenceKnowledgePatchPanel})));

const directions: Record<string, string> = { positive: '正向', negative: '负向', neutral: '中性', uncertain: '不确定' };

function KnowledgeProposalDrawer({ selection, onClose }: {selection: KnowledgePatchSelection | null; onClose: () => void}) {
  return <AdminTaskDrawer open={Boolean(selection)} title="知识变更提案" subtitle={selection?.objectName} onClose={onClose}>
    {selection && <div className="impact-knowledge-proposal"><Suspense fallback={<p role="status">正在读取知识工具…</p>}>
      <KnowledgePatchPanel key={`${selection.relationId}:${selection.asOf}`} selection={selection} />
    </Suspense></div>}
  </AdminTaskDrawer>;
}

export function SharedImpactList({ data }: { data: SharedImpacts }) {
  const [selection, setSelection] = useState<(KnowledgePatchSelection & {market: string}) | null>(null);
  const scope = data.impacts.map(impact => impact.impact_id).join(';');
  useEffect(() => { setSelection(null); }, [scope, data.market, data.as_of]);
  const selected = selection && selection.asOf === data.as_of && selection.market === data.market
    && data.impacts.some(impact => impact.impact_id === selection.relationId) ? selection : null;
  return <><section className="standard-object-impacts" aria-label="市场与宏观影响">
    <h4>市场与宏观影响</h4><small>截至 {textObservationDate(data.as_of)} · 不计分</small>
    {!data.impacts.length && <p>截至观察日暂无适用本市场的共享解释。</p>}
    {data.impacts.map(impact => <article key={impact.impact_id} data-impact-id={impact.impact_id}>
      <details open={data.impacts.length === 1}>
      <summary>{impact.driver_name} · <strong>{directions[impact.direction]} · {impact.outcome}</strong></summary>
      <p>{impact.mechanism}</p>
      <ul>{impact.conditions.map((condition, index) => <li key={index}>{condition}</li>)}</ul>
      <small>期限：{impact.horizon} · 发布于 {impact.published_at}</small>
      {impact.limitations.length > 0 && <p>限制：{impact.limitations.join('；')}</p>}
      <details><summary>原文依据</summary>
        {Object.entries(impact.citations).map(([id, text]) => <blockquote key={id}>{text}</blockquote>)}
        <small>新闻 ID：{impact.news_id} · 权重对象：{impact.driver_object_id}</small>
      </details>
      {/^driver_reading_[0-9a-f]{24}:(0|[1-9][0-9]*)$/.test(impact.impact_id) && <div className="impact-knowledge-action">
        <button type="button" className="quiet-button" aria-haspopup="dialog" onClick={() => setSelection({
          relationId:impact.impact_id,objectName:impact.driver_name,asOf:data.as_of,market:data.market,
        })}><FilePlus2 size={15} />生成知识变更提案</button>
      </div>}
      </details>
    </article>)}
  </section><KnowledgeProposalDrawer selection={selected} onClose={() => setSelection(null)} /></>;
}
