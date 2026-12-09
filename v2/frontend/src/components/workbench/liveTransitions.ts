export type Transition={event_id:string;sequence:number;at:number;news_id:string|null;stage:string;scope:'branch'|'article'|'batch';work_key:string;attempt_id:string;kind:'attempt_started'|'retry'|'fallback'|'hold'|'resume'|'resolved';issue_id?:string;previous_attempt_id?:string;next_attempt_id?:string;from_provider?:string;to_provider?:string;reason_code?:string};
export type Issue={key:string;issue_id:string;news_id:string|null;stage:string;work_key:string;scope:Transition['scope'];attempt_id:string;state:'held'|'recovering';reason_code?:string};
export type TransitionStream={contract:string;last_sequence:number;first_sequence:number|null;events:Transition[];issues:Issue[];scope:string};
export type Cursor={batch:string;sequence:number};
export const transitionLabels:Record<string,string>={attempt_started:'开始尝试',retry:'协议补答',fallback:'渠道回退',hold:'暂挂',resume:'开始恢复',resolved:'恢复成功'};
export const scopeLabels:Record<string,string>={branch:'分支',article:'整篇',batch:'批次'};
// Display capabilities of the explicitly instrumented stages, not retry permissions.
export const auxiliaryStages=[
  {stage:'source',back:true},{stage:'navigation',back:true},
  {stage:'shared_eligibility',back:true},{stage:'shared',back:true},
  {stage:'screening',back:false},
];
export function mergeMotions(previous:Transition[],events:Transition[]){
  let result=previous;
  const key=(e:Transition)=>JSON.stringify([e.news_id,e.stage,e.work_key,e.scope]);
  for(const event of events){
    if(event.kind==='attempt_started')continue;
    result=result.filter(e=>key(e)!==key(event));
    if(event.kind!=='resolved')result=[...result,event];
  }
  return result.slice(-128);
}
export function receiveTransitions(cursor:Cursor|null,batch:string,stream:TransitionStream|null|undefined,continuous:boolean){
  if(!stream||stream.contract!=='news_transitions_v1')return {cursor:null,events:[] as Transition[],gap:false};
  const next={batch,sequence:stream.last_sequence};
  if(!cursor||cursor.batch!==batch||!continuous)return {cursor:next,events:[] as Transition[],gap:false};
  const events=stream.events.filter(e=>e.sequence>cursor.sequence).sort((a,b)=>a.sequence-b.sequence);
  let expected=cursor.sequence+1;
  const gap=stream.last_sequence<cursor.sequence||events.some(e=>e.sequence!==expected++)||expected-1!==stream.last_sequence;
  return {cursor:next,events:gap?[]:events,gap};
}
