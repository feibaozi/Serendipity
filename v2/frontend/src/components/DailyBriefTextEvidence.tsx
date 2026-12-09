import type { DailyResearchBrief } from '../api/client';
import { SharedImpactList } from './StandardImpactList';
import { NavigationImpactList } from './NavigationImpactList';
import { textObservationDate } from './TextObservationDate';

export function DailyBriefTextEvidence({ brief }: { brief: DailyResearchBrief }) {
  const summary = brief.domain.text_impact;
  const observedDate = textObservationDate(summary.as_of);
  return <section className="daily-brief-text-evidence" aria-label="每日文本影响">
    <div className="daily-brief-text-evidence-head">
      <strong>文本影响</strong><small>截至 {observedDate} · 不计入当前量化评分</small>
    </div>
    {summary.unresolved.length > 0 && <details><summary>部分绑定未就绪 · {summary.unresolved.length}</summary>
      {summary.unresolved.map((item, index) => <p key={index}>{item.domain_id} / {item.node_id || '-'} · {item.status}</p>)}
    </details>}
    <details><summary>对象影响 · {summary.object_count} 个标准对象</summary>
      <div className="standard-object-impacts"><NavigationImpactList objects={summary.objects} asOf={summary.as_of} /></div>
    </details>
    <SharedImpactList data={summary.shared} />
  </section>;
}
