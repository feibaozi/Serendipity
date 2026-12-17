import { useEffect, useState } from 'react';
import type { NavigationObjectView } from '../api/client';
import { AdminTaskDrawer } from './admin/AdminTaskDrawer';
import {NavigationResearchPanel} from './NavigationResearchPanel';
import { EdgeRoleBadges } from './news/EdgeRoleBadges';

function objectResearchUrl(objectId: string, asOf: string) {
  return `/?${new URLSearchParams({view: 'research', object_id: objectId, as_of: asOf})}`;
}

const directions = {positive: '正向', negative: '负向', neutral: '中性', uncertain: '方向未明'};
type Item = NavigationObjectView['items'][number];

export function NavigationImpactList({objects, asOf}: {objects: NavigationObjectView[]; asOf: string}) {
  const [selected, setSelected] = useState<{object: NavigationObjectView; item: Item} | null>(null);
  const scope = objects.map(object => `${object.object_id}:${object.items.map(item => `${item.job_id}:${item.news_id}`).join(',')}`).join(';');
  useEffect(() => setSelected(null), [scope, asOf]);
  return <>
    {objects.map(object => <details key={object.object_id} open={objects.length === 1}>
      <summary>{object.object_name || object.object_id} · {object.items.length} 条文本</summary>
      {!object.items.length && <p>截至观察日暂无关联或待研究文本。</p>}
      {object.items.map(item => {
        const ds = [...new Set(item.groups.map(group => group.direction))];
        const tone = item.disposition === 'unknown' ? 'uncertain' : ds.length === 1 ? ds[0] : 'mixed';
        const label = item.disposition === 'unknown' ? '待研究' : ds.map(direction => directions[direction]).join(' / ');
        return <button type="button" key={item.news_id} className={`navigation-news-tag impact-direction-${tone}`}
          onClick={() => setSelected({object, item})} aria-haspopup="dialog">
          <span>{label}</span>{item.intraday_usable === false && <em> · 仅盘后研究</em>} · {item.title}
          {item.edge_roles && item.edge_roles.length > 0 && (
            <span className="ml-1.5 inline-flex align-middle">
              <EdgeRoleBadges edgeRoles={item.edge_roles} compact maxItems={2} />
            </span>
          )}
        </button>;
      })}
    </details>)}
    <AdminTaskDrawer open={Boolean(selected)} title={selected?.item.title || '新闻文本'}
      subtitle={selected?.object.object_name} onClose={() => setSelected(null)}>
      {selected && <div className="navigation-news-detail">
        <p>发布于 {selected.item.published_at}</p>
        {selected.item.intraday_usable === false && (
          <p className="quality-coverage-note" role="note">
            {selected.item.time_scope_notice || '仅日级/盘后研究口径，不用于盘中时序'}（可用日 {selected.item.available_date || selected.item.published_at}）
          </p>
        )}
        <h4>对当前对象的影响</h4>
        {selected.item.edge_roles && selected.item.edge_roles.length > 0 && (
          <div className="mb-2">
            <EdgeRoleBadges edgeRoles={selected.item.edge_roles} maxItems={5} />
          </div>
        )}
        {selected.item.disposition === 'unknown' && <p>待研究：尚未确认关联。</p>}
        {selected.item.groups.map((group, index) => <section key={index}>
          <strong>{directions[group.direction]}</strong><p>{group.path}</p>
          {group.condition && <p>条件：{group.condition}</p>}
        </section>)}
        <h4>{selected.item.source.kind === 'summary' ? '新闻摘要' : '已提供新闻材料'}</h4>
        <p className="navigation-source">{selected.item.source.text}</p>
        {selected.item.groups.length > 0 && <h4>相关路径对象</h4>}
        {selected.item.groups.map((group, index) => <details key={index}>
          <summary>{directions[group.direction]} · {group.path}</summary>
          <p>{group.objects.map((oid, position) => <span key={oid}>
            {position > 0 && '、'}<a href={objectResearchUrl(oid, selected.object.as_of)}>{selected.item.object_names[oid] || oid}</a>
          </span>)}</p>
        </details>)}
        <NavigationResearchPanel key={`${selected.item.news_id}:${selected.object.object_id}`}
          newsId={selected.item.news_id} objectId={selected.object.object_id}/>
      </div>}
    </AdminTaskDrawer>
  </>;
}
