import type { SharedImpacts } from '../api/client';
import { textObservationDate } from './TextObservationDate';

const directions: Record<string, string> = { positive: '正向', negative: '负向', neutral: '中性', uncertain: '不确定' };

export function SharedImpactList({ data }: { data: SharedImpacts }) {
  return <section className="standard-object-impacts" aria-label="市场与宏观影响">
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
        {Object.entries(impact.citations ?? {}).map(([id, text]) => <blockquote key={id}>{text}</blockquote>)}
        <small>新闻 ID：{impact.news_id} · 权重对象：{impact.driver_object_id}</small>
      </details>
      </details>
    </article>)}
  </section>;
}
