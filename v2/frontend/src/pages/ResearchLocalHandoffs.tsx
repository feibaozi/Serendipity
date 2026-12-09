const outcomes:Record<string,string>={maintain:'维持原判断',revise:'建议修订',unresolved:'仍未决',adopt:'采纳'};
const steps:Record<string,string>={ask_user:'需要澄清',wait_material:'等待材料',stop_round:'本轮可停',
  recommend_plan_review:'建议审阅计划',targeted_review:'提出定向复核',limited_delivery:'带限制交付'};
const digest=(value:unknown):value is string=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);

type Permission={local_only:true;external_allowed:false;authorized_to_execute:false};
type Base={state:'verified'|'unverified';binding:string;handoff_id:string;project_id:string;review_version:string;
  source_kind:'local_followup';permission:Permission;source_current:boolean;effective_summary:false};
export type LocalHandoff=Base&(
  {state:'unverified';reason:'source_unverified'}|
  {state:'verified';wake:string;summary_receipt:string;task_id:string;role:string;
   specialist:{ticket:string;receipt:string;outcome:string;reason:string;ref:string};
   lead:null|{ticket:string;receipt:string;specialist_receipt:string;outcome:string;reason:string;next_step:string};
   successor:null|{receipt:string;[key:string]:unknown}});

export function checkLocalHandoffs(items:LocalHandoff[], project:string, version:string){
  if(!Array.isArray(items))throw new Error('本地复审交接记录无效');
  for(const item of items){
    if(!item || !digest(item.binding) || !digest(item.handoff_id) || item.project_id!==project ||
       item.review_version!==version || item.source_kind!=='local_followup' ||
       typeof item.source_current!=='boolean' || item.effective_summary!==false ||
       item.permission?.local_only!==true || item.permission.external_allowed!==false ||
       item.permission.authorized_to_execute!==false)throw new Error('本地复审权限或出处无法核对');
    if(item.state==='unverified'){
      if(item.reason!=='source_unverified')throw new Error('本地复审待核状态无效');
      continue;
    }
    if(item.state!=='verified' || !digest(item.wake) || !digest(item.summary_receipt) ||
       !digest(item.task_id) || typeof item.role!=='string' || !item.specialist ||
       !digest(item.specialist.ticket) || !digest(item.specialist.receipt) ||
       !Object.hasOwnProperty.call(outcomes,item.specialist.outcome) ||
       typeof item.specialist.reason!=='string' || typeof item.specialist.ref!=='string')
      throw new Error('本地专员复审回件无法核对');
    if(item.lead && (!digest(item.lead.ticket) || !digest(item.lead.receipt) ||
       item.lead.specialist_receipt!==item.specialist.receipt ||
       !Object.hasOwnProperty.call(outcomes,item.lead.outcome) ||
       !Object.hasOwnProperty.call(steps,item.lead.next_step) || typeof item.lead.reason!=='string'))
      throw new Error('本地负责人处置无法核对原专员回件');
    if(item.successor && !digest(item.successor.receipt))throw new Error('本地后继复审原件无法核对');
  }
}

export default function ResearchLocalHandoffs({items}:{items:LocalHandoff[]}){
  if(!items.length)return null;
  return <section aria-label="补料复审交接"><h5>补料复审交接</h5>
    {items.map(item=><article className="rl-turn" key={item.binding} id={'local-handoff-'+item.handoff_id}>
      {item.state==='unverified'?<p role="status">本地复审原件待核，已保留交接记录。</p>:<>
        <h6>{item.source_current?'本轮局部复审':'历史局部复审'}</h6>
        <p>专员复审：{outcomes[item.specialist.outcome]}。{item.specialist.reason}</p>
        {item.lead?<p>负责人：{outcomes[item.lead.outcome]}；{steps[item.lead.next_step]}。{item.lead.reason}</p>:
          <p>已保存专员回件，负责人处置见本地复审状态。</p>}
        {item.successor && <p>已有可核对的本地后继回件。</p>}
        <p>局部意见尚未纳入当前汇总。</p>
      </>}
      <p>仅限本地使用，不授权外发或研究计算。</p>
    </article>)}
  </section>;
}
