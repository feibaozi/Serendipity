import { useEffect, useState } from 'react';
import { readObjectResearch } from '../api/client';
import { NavigationImpactList } from './NavigationImpactList';

export function StandardObjectResearch({objectId, asOf}: {objectId: string; asOf: string}) {
  const instant = new Date(asOf);
  const cutoffLabel = Number.isNaN(instant.getTime()) ? asOf : instant.toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const [data, setData] = useState<Awaited<ReturnType<typeof readObjectResearch>> | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setData(null); setError('');
    readObjectResearch(objectId, asOf).then(result => { if (active) setData(result); },
      reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [objectId, asOf]);
  return <section className="panel" aria-label="标准对象研究">
    <h2>{data?.object.name || '标准对象研究'}</h2>
    <p title={asOf}>截至 {cutoffLabel}（北京时间）</p>
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">加载中…</p> : <>
      <p>{data.object.definition}</p>
      <NavigationImpactList objects={[{...data.object_view, object_name: data.object.name}]} asOf={asOf}/>
    </>}
  </section>;
}
