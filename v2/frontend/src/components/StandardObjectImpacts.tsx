import { useEffect, useState } from 'react';
import { fetchStandardNodeImpacts, type StandardNodeImpacts } from '../api/client';
import { NavigationImpactList } from './NavigationImpactList';
import { TextObservationDate, useTextObservationDate } from './TextObservationDate';

export function StandardObjectImpacts({ domainId, nodeId, asOf: suppliedAsOf }: {
  domainId: string; nodeId: string; asOf?: string;
}) {
  const { date: asOf, setDate } = useTextObservationDate(suppliedAsOf);
  const [data, setData] = useState<StandardNodeImpacts | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setData(null); setError('');
    if (asOf) fetchStandardNodeImpacts(domainId, nodeId, asOf).then(
      value => { if (active) setData(value); },
      reason => { if (active) setError(String(reason)); },
    );
    return () => { active = false; };
  }, [domainId, nodeId, asOf]);
  return <section className="standard-object-impacts" aria-label="标准对象文本影响">
    <h4>文本影响</h4>
    {suppliedAsOf === undefined && <TextObservationDate value={asOf} onChange={setDate} />}
    <small>{asOf ? `截至 ${asOf.slice(0, 10)} · ` : ''}不计入当前量化评分</small>
    {!asOf ? <p>当前节点缺少观察日期，暂不读取文本影响。</p> : error ? <p role="alert">读取失败：{error}</p> : !data ? <p role="status">正在读取…</p> :
      data.status !== 'bound' ? <p>{data.status === 'structural_null' ? '研究分组，无独立标准对象。' : data.status === 'stale' ? '领域配置已变更，需更新对象绑定。' : '当前节点尚未绑定标准对象。'}</p> :
      <NavigationImpactList objects={data.object_view ? [{ ...data.object_view, object_name: data.object_name }] : []} asOf={data.as_of} />}
  </section>;
}
