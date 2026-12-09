import React from 'react';
import {createRoot} from 'react-dom/client';
import {NavigationImpactList} from '../../v2/frontend/src/components/NavigationImpactList';
import {StandardObjectResearch} from '../../v2/frontend/src/components/StandardObjectResearch';
import '../../v2/frontend/src/styles.css';
const asOf='2026-11-04T02:00:00+08:00';
const params=new URLSearchParams(location.search);
const objects=[{object_id:'one',object_name:'同名节点',as_of:asOf,navigation_contract:'article_navigation_v1',items:[{
  object_id:'one',job_id:'nav_one',news_id:'news1',title:'跨领域影响测试',disposition:'related' as const,
  published_at:'2026-09-30',decided_at:1,age_days:35,profile_version:1,
  source:{kind:'summary',text:'隔离摘要。'},object_names:{one:'同名节点',two:'同名节点'},
  groups:[{direction:'positive' as const,path:'需求增长→机会',condition:'需求兑现',objects:['one','two']}] }]}];
createRoot(document.getElementById('root')!).render(<main style={{padding:24,maxWidth:1000,margin:'auto'}}>
  {params.has('object_id')?<StandardObjectResearch objectId={params.get('object_id')!} asOf={params.get('as_of')!}/>
    :<NavigationImpactList objects={objects} asOf={asOf}/>}
</main>);
