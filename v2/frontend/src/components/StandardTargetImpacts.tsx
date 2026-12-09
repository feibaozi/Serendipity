import { useEffect, useState } from 'react';
import { fetchStandardTargetImpacts, fetchSharedImpacts, type StandardTargetImpacts as TargetData, type SharedImpacts } from '../api/client';
import { SharedImpactList } from './StandardImpactList';
import { NavigationImpactList } from './NavigationImpactList';
import { TextObservationDate, useTextObservationDate } from './TextObservationDate';

export function StandardTargetImpacts({ targetType, targetId, domainId, asOf: suppliedAsOf }: {
  targetType: 'domain' | 'theme' | 'stock'; targetId: string; domainId?: string; asOf?: string;
}) {
  const { date: asOf, setDate } = useTextObservationDate(suppliedAsOf);
  const [data, setData] = useState<TargetData | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  useEffect(() => {
    let active = true;
    setData(null); setError('');
    if (asOf) fetchStandardTargetImpacts(targetType, targetId, asOf, domainId).then(
      value => { if (active) setData(value); }, reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [targetType, targetId, domainId, asOf]);
  const matchingObjects = (data?.objects || []).filter(object =>
    `${object.object_name || object.object_id} ${object.items.map(item => `${item.title} ${item.groups.map(group => group.path).join(' ')}`).join(' ')}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="standard-object-impacts" aria-label="标准对象文本影响">
    <h4>文本影响</h4><small>{asOf ? `截至 ${asOf.slice(0, 10)} · ` : ''}不计入当前量化评分</small>
    {suppliedAsOf === undefined && <TextObservationDate value={asOf} onChange={setDate} />}
    {!asOf ? <p>请选择观察日期。</p> : error ? <p role="alert">读取失败：{error}</p> : !data ? <p role="status">正在读取…</p> : <>
      {data.has_eod_only_items && (
        <p className="quality-coverage-note" role="note">
          {data.time_scope_notice || '仅日级/盘后研究口径，不用于盘中时序'}
        </p>
      )}
      {data.unresolved.length > 0 && <details><summary>部分对象未就绪 · {data.unresolved.length}</summary>
        {data.unresolved.map((item, index) => <p key={index}>{item.node_id || item.symbol || item.domain_id}：{item.status === 'stale' ? '绑定已过期' : item.status === 'security_identity_unavailable' ? '证券主表尚未提供唯一市场身份' : '尚未绑定标准对象'}</p>)}
      </details>}
      {!data.objects.length && <p>当前范围暂无可用的标准对象影响。</p>}
      {data.objects.length > 1 && <label className="impact-object-filter">筛选文本对象
        <input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="对象名称或影响内容" />
      </label>}
      {data.objects.length > 0 && !matchingObjects.length && <p>没有符合筛选条件的对象。</p>}
      <NavigationImpactList objects={matchingObjects} asOf={data.as_of} />
    </>}
  </section>;
}

export function SharedMarketImpacts({ asOf: suppliedAsOf }: { asOf?: string }) {
  const { date: asOf, setDate } = useTextObservationDate(suppliedAsOf);
  const [data, setData] = useState<SharedImpacts | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setData(null); setError('');
    if (asOf) fetchSharedImpacts(asOf).then(value => { if (active) setData(value); },
      reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [asOf]);
  return <section className="standard-object-impacts" aria-label="共享市场文本观察">
    {suppliedAsOf === undefined && <TextObservationDate value={asOf} onChange={setDate} />}
    {data ? <SharedImpactList data={data} /> : <><h4>市场与宏观影响</h4>
      <p role={error ? 'alert' : 'status'}>{!asOf ? '请选择观察日期。' : error ? `读取失败：${error}` : '正在读取…'}</p></>}
  </section>;
}
