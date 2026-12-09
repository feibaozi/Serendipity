export type Activity={stage:string;state:string;activity_id?:string;parent_activity_id?:string|null;parent_stage?:string;lease_id?:string;pool_id?:string;account_alias?:string;request_slot?:number;worker_slot?:number;worker_role?:string;call_ref?:string;operations?:string[];source_id?:string;updated_at?:number;attempt_id?:string;work_key?:string};
export type Article={news_id:string;title:string;state:string;activities?:Record<string,Activity>};
export type Resource={kind:string;role?:string;provider?:string;capacity:number|null;capacity_status:string;availability:string;registration_status:string;configured_enabled?:boolean;stages?:string[];accounts?:{account_alias:string;capacity:number|null}[]};
export type Topology={contract:string;runtime_pool_aliases?:Record<string,string>;nodes:{id:string;kind:string}[];edges:{stage:string;label:string;source:string;target:string}[];recall_channels:{id:string;independent_timing:boolean}[];collection:{sources:string[]|null};resources:Record<string,Resource>};
export type Lane={id:string;label:string;kind:'summary'|'logical'|'slot'|'source';pool?:string;account?:string;slot?:number;source?:string};
export type Point={id:string;news:string;title:string;stage:string;state:string;lane:string;detail:string;unbound:boolean;attempt_id?:string};
export const waiting=(s:string)=>['queued','waiting','waiting_rate'].includes(s);
export const completed=(s:string)=>['returned','succeeded','released'].includes(s);
export const channelNames:Record<string,string>={name:'名称',business:'业务词',vector_raw:'原文向量',vector_event:'事件向量'};
const operationNames:Record<string,string>={entry:'入口',horizontal:'横向',vertical:'纵向',company:'公司终点'};
const slotId=(pool:string,account:string,slot:number)=>JSON.stringify([pool,account,slot]);
const validCapacity=(n:number|null)=>Number.isInteger(n)&&n!==null&&n>0;

// Lanes depend exclusively on the catalog, never on activity counts or max seen slot.
export function lanesFor(topology:Topology,stage:string):Lane[]{
  const lanes:Lane[]=[{id:'summary',label:'阶段活动 / 未分配槽位',kind:'summary'}];
  if(stage==='collection_source'){
    lanes[0].label=topology.collection.sources===null?'来源目录未知':'未关联来源';
    lanes.push(...(topology.collection.sources||[]).map(source=>({id:'source:'+source,label:source,kind:'source' as const,source})));
  }
  if(stage==='recall')lanes.push(...topology.recall_channels.map(c=>({id:c.id,label:channelNames[c.id]||c.id,kind:'logical' as const})));
  for(const [pool,r] of Object.entries(topology.resources).sort(([a],[b])=>a.localeCompare(b))){
    if(r.kind!=='account_pool'||!['configured','current_execution'].includes(r.registration_status)||r.capacity_status!=='known'||r.configured_enabled===false||!r.stages?.includes(stage))continue;
    for(const a of r.accounts||[]){
      if(!validCapacity(a.capacity))continue;
      for(let slot=1;slot<=a.capacity!;slot++)lanes.push({id:slotId(pool,a.account_alias,slot),label:`${r.provider||'账户池'} · ${a.account_alias} / ${slot}`,kind:'slot',pool,account:a.account_alias,slot});
    }
  }
  return lanes;
}

export function projectPoints(topology:Topology,articles:Article[],batch:Record<string,Activity>):Point[]{
  const stages=new Set(topology.edges.map(e=>e.stage));
  const result:Point[]=[];
  const lanes=new Map(topology.edges.map(e=>[e.stage,lanesFor(topology,e.stage)]));
  for(const article of [...articles,{news_id:'batch',title:'批次活动',state:'',activities:batch}]){
    const entries=Object.entries(article.activities||{});
    const records=new Map(entries);
    const bases=new Map(entries.filter(([,a])=>stages.has(a.stage)||a.stage==='screening_packet'));
    function owner(a:Activity):string|undefined{
      const seen=new Set<string>();let key=a.parent_activity_id;
      while(key&&!seen.has(key)){
        if(bases.has(key))return key;
        seen.add(key);key=records.get(key)?.parent_activity_id;
      }
    }
    const accounts=new Map<string,[string,Activity][]>();
    const httpByLease=new Map<string,[string,Activity][]>();
    const httpByBase=new Map<string,[string,Activity][]>();
    const covered=new Set<string>();
    for(const [id,a] of entries){
      const parent=owner(a);
      if(a.stage==='screening_packet'&&parent)covered.add(parent);
      if(a.stage==='account'&&parent)accounts.set(parent,[...(accounts.get(parent)||[]),[id,a]]);
      if(a.stage==='http'){
        if(a.lease_id)httpByLease.set(a.lease_id,[...(httpByLease.get(a.lease_id)||[]),[id,a]]);
        else if(parent)httpByBase.set(parent,[...(httpByBase.get(parent)||[]),[id,a]]);
      }
    }
    function add(id:string,base:Activity,a:Activity,state=a.state){
      const stage=base.stage==='screening_packet'?'screening':base.stage;
      const choices=lanes.get(stage)||[];
      const pool=a.pool_id&&(topology.runtime_pool_aliases?.[a.pool_id]||a.pool_id);
      const slot=choices.find(l=>l.kind==='slot'&&l.pool===pool&&l.account===a.account_alias&&l.slot===a.request_slot);
      const source=choices.find(l=>l.kind==='source'&&l.source===a.source_id);
      const detail=[a.stage,state,...(base.operations||[]).map(o=>operationNames[o]||o),a.call_ref,
        a.worker_slot!==undefined?`${a.worker_role||'工作池'} 工作位${a.worker_slot}`:'',
        a.pool_id?`资源池 ${a.pool_id} / ${a.account_alias||'未分配'} / ${a.request_slot??'未分配'}`:''].filter(Boolean).join(' · ');
      result.push({id:JSON.stringify([article.news_id,id]),news:article.news_id,title:article.title,stage,state,
        lane:slot?.id||source?.id||'summary',detail,unbound:!!a.pool_id&&!slot,attempt_id:a.attempt_id||base.attempt_id});
    }
    for(const [id,base] of bases){
      if(covered.has(id))continue;
      const leases=accounts.get(id)||[];
      const direct=httpByBase.get(id)||[];
      if(!leases.length&&!direct.length)add(id,base,base);
      for(const [httpId,http] of direct)add(httpId,base,http);
      for(const [leaseId,lease] of leases){
        const requests=httpByLease.get(leaseId)||[];
        if(requests.length){for(const [httpId,http] of requests)add(httpId,base,http);}
        else add(leaseId,base,lease,lease.state==='running'?'waiting':lease.state);
      }
    }
  }
  return result;
}
