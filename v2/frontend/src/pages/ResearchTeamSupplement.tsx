import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';
import type {LocalHandoff} from './ResearchLocalHandoffs';

type Props={project:string;version:string;summary:string;decision:string;branch:string;material?:'dataset'|'user_answer';
  publicRecords:LocalHandoff[];onChanged:()=>void};
type Successor={state:string;decision:string;parent:string;evidence_version:string;branch:string;round_limit:number;
  wake_state:string;reason?:string;receipt?:string;specialist_receipt?:string;final_evidence_version?:string;
  outcome?:string;next_step?:string;condition?:string;stage?:string;verdict?:string;decision_receipt?:string};
type Row={wake:string;handoff_id:string;state:string;version:string;summary:string;decision:string;branch:string;ref:string;message?:string;
  local_reviewer_available?:boolean;
  receipt?:string|null;local_lead?:{state:string;receipt:string|null;specialist_receipt:string|null;outcome?:string;next_step?:string;successor?:Successor}};
type Option={ref:'dataset';dataset_id:string;preview_hash:string};
const stateNames:Record<string,string>={pending:'等待本地审阅',claimed:'已领取，等待核对回执',
  returned:'分支已返回复核意见',blocked:'复核受阻',consumed_elsewhere:'本次材料已由其他工单领取'};
const decisions:Record<string,string>={adopt:'采纳',maintain:'维持原判断',unresolved:'仍未决'};
const challengeDecisions:Record<string,string>={adopt:'采纳异议',maintain:'维持原判断',reject:'不采纳异议',defer:'保留待核'};
const challengeVerdicts:Record<string,string>={no_supported_objection:'未找到有依据的异议',narrow:'建议缩窄原判断',
  withdraw:'建议撤回原判断',unknown:'证据不足，无法判断'};
const next:Record<string,string>={ask_user:'需要澄清',wait_material:'等待材料',stop_round:'本轮可停',
  targeted_review:'提出定向复核',recommend_plan_review:'建议审阅计划，尚未批准'};
const terminal:Record<string,string>={limited_delivery:'带限制交付',ask_user:'需要澄清',wait_material:'等待材料',stop_round:'本轮可停'};
const stages:Record<string,string>={proposed:'等待本地专员领取',branch_claimed:'专员已领取，等待回执',
  branch_returned:'专员已返回，等待负责人收束',lead_claimed:'负责人已领取，等待收束回执',
  held:'无新增判断，未派工',blocked:'复核受阻'};
const hash=(s:unknown):s is string=>typeof s==='string' && /^[a-f0-9]{64}$/.test(s);
const has=(table:Record<string,string>,s?:string)=>Object.hasOwnProperty.call(table,s??'');
function working(row:Row|null){
  if(row?.local_reviewer_available!==true)return false;
  const lead=row.local_lead;
  if(lead?.successor)return lead.successor.wake_state==='successor_ready';
  // Claimed without a known receipt is reconciled explicitly; do not poll it indefinitely.
  return row.state==='pending' || row.state==='returned' && lead?.state==='waiting_branch';
}

function captured(row:Row|null,records:LocalHandoff[]){
  if(!row?.receipt)return true;
  const record=records.find(item=>item.handoff_id===row.handoff_id);
  if(!record)return false;
  if(record.state==='unverified')return true;
  return record.specialist.receipt===row.receipt &&
    (!row.local_lead?.receipt || record.lead?.receipt===row.local_lead.receipt) &&
    (!row.local_lead?.successor?.receipt || record.successor?.receipt===row.local_lead.successor.receipt);
}

async function successorText(row:Row){
  const lead=row.local_lead,s=lead?.successor;
  if(!s && lead?.next_step!=='targeted_review')return '';
  const invalid='后继决定与当前回执无法核对。';
  if(!s || !lead || lead.state!=='returned' || lead.next_step!=='targeted_review' || !has(decisions,lead.outcome) ||
     !hash(row.receipt) || lead.specialist_receipt!==row.receipt || !hash(lead.receipt) || s.parent!==lead.receipt ||
     s.branch!==row.branch || !hash(s.decision) || s.decision===row.decision || !hash(s.evidence_version) ||
     ![0,1].includes(s.round_limit))throw new Error(invalid);
  if(s.round_limit===0 && !['held','proposed'].includes(s.state))throw new Error(invalid);
  if(s.state!=='returned'){
    if(!has(stages,s.state))throw new Error(invalid);
    if(s.reason==='missing_independent_source')return '独立反证已暂停：缺少可核验的原断言或独立出处。';
    if(s.wake_state==='blocked')return '后继复核受阻。';
    if(s.state==='proposed' && !s.round_limit)return '已提出后继检查，本单未授权后继复核。';
    return '后继复核：'+stages[s.state];
  }
  if(s.wake_state!=='returned' || !hash(s.receipt) || !hash(s.specialist_receipt) || !hash(s.final_evidence_version) ||
     new Set([row.receipt,lead.receipt,s.receipt,s.specialist_receipt]).size!==4 ||
     !globalThis.crypto?.subtle)throw new Error(invalid);
  const bytes=new TextEncoder().encode(JSON.stringify([s.evidence_version,s.specialist_receipt]));
  const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
  if(Array.from(digest,b=>b.toString(16).padStart(2,'0')).join('')!==s.final_evidence_version)throw new Error(invalid);
  if(s.stage==='independent_challenge'){
    if(!hash(s.decision_receipt) || !has(challengeDecisions,s.outcome) || !has(challengeVerdicts,s.verdict) ||
      (s.outcome==='adopt' && !['withdraw','narrow'].includes(s.verdict!)))throw new Error(invalid);
    return '独立反证处置：'+challengeDecisions[s.outcome!]+'；专员判定：'+challengeVerdicts[s.verdict!];
  }
  if(!has(decisions,s.outcome) || !has(terminal,s.next_step))throw new Error(invalid);
  const last='后继负责人：'+decisions[s.outcome!]+'；'+terminal[s.next_step!];
  if(s.next_step==='ask_user' || s.next_step==='wait_material'){
    if(typeof s.condition!=='string' || !s.condition.trim() || s.condition.length>1600)throw new Error(invalid);
    return last+'：'+s.condition;
  }
  return last;
}

export default function ResearchTeamSupplement(props:Props){
  return <Supplement key={JSON.stringify([props.project,props.version,props.summary,props.decision,props.branch,props.material])} {...props}/>;
}
function Supplement({project,version,summary,decision,branch,material='user_answer',publicRecords,onChanged:notifyChanged}:Props){
  const path='projects/'+encodeURIComponent(project)+'/team-review/inbox';
  const [draft,setDraft]=useState(''),[row,setRow]=useState<Row|null>(null);
  const [notice,setNotice]=useState(''),[ready,setReady]=useState(false),[busy,setBusy]=useState(false);
  const [revision,refresh]=useState(0);
  const [allowSuccessor,setAllowSuccessor]=useState(false),[result,setResult]=useState(''),[readError,setReadError]=useState('');
  const [allowChallenge,setAllowChallenge]=useState(false);
  const wake=useRef<string|null>(null),successorBinding=useRef<string|null>(null);
  const postedLimit=useRef<number|null>(null);
  const [option,setOption]=useState<Option|null>(null);
  const onChanged=useRef(notifyChanged),observedReturn=useRef<string|null>(null);
  const publicSource=useRef(publicRecords);
  publicSource.current=publicRecords;
  onChanged.current=notifyChanged;
  const awaitingCapture=!captured(row,publicRecords);
  const submitting=useRef(false),alive=useRef(false);
  useEffect(()=>{alive.current=true;return ()=>{alive.current=false;};},[]);
  useEffect(()=>{
    const abort=new AbortController();
    setReady(false);
    void (async()=>{
      if(!hash(branch))throw new Error('补料任务身份无效。');
      const rows=await readLab<Row[]>(path,abort.signal);
      if(abort.signal.aborted)return;
      const current=rows.filter(r=>r.version===version && r.summary===summary && r.decision===decision &&
        r.branch===branch && r.ref===material);
      if(current.length>1)throw new Error('存在不同补料回执，需核对');
      if(!current.length && material==='dataset'){
        const query=new URLSearchParams({version,summary,decision,branch});
        const o=await readLab<Option|null>(path+'/dataset-option?'+query.toString(),abort.signal);
        if(abort.signal.aborted)return;
        if(o && (o.ref!=='dataset' || !o.dataset_id || !/^[a-f0-9]{64}$/.test(o.preview_hash)))
          throw new Error('材料选项未通过核对');
        setOption(o);
      }
      const r=current[0];
      if((r && (!hash(r.wake) || !hash(r.handoff_id))) || (wake.current && r?.wake!==wake.current))throw new Error('补料收件回执无法核对。');
      const text=r?await successorText(r):'';
      if(abort.signal.aborted)return;
      const s=r?.local_lead?.successor;
      if(s && postedLimit.current!==null && s.round_limit!==postedLimit.current)throw new Error('后继轮次与本次授权不符。');
      const binding=s?JSON.stringify([s.parent,s.decision,s.evidence_version,s.round_limit]):null;
      if(successorBinding.current && successorBinding.current!==binding)throw new Error('后继决定绑定已改变。');
      successorBinding.current=binding;
      if(r)wake.current=r.wake;
      setResult(text);setReadError('');setRow(r??null);setReady(true);
      if(r?.receipt){
        const returned=JSON.stringify([r.receipt,r.local_lead?.receipt,r.local_lead?.successor?.receipt]);
        if(returned!==observedReturn.current || !captured(r,publicSource.current)){
          observedReturn.current=returned;onChanged.current();
        }
      }
    })().catch(e=>{if(!abort.signal.aborted){setResult('');setReadError(String(e));setReady(false);}});
    return ()=>abort.abort();
  },[path,version,summary,decision,branch,revision,material]);
  useEffect(()=>{
    if(readError || (!working(row) && !awaitingCapture))return;
    const t=window.setTimeout(()=>refresh(n=>n+1),2000);
    return ()=>window.clearTimeout(t);
  },[row,readError,awaitingCapture]);
  async function send(){
    if(submitting.current || !ready || row || (material==='dataset'?!option:!draft.trim()))return;
    submitting.current=true;setBusy(true);setNotice('');
    try{
      const r=await writeLab<{state:string;wake:string|null}>(path,{expected_version:version,expected_summary:summary,
        expected_decision:decision,branch,material:material==='dataset'?{ref:'dataset',preview_hash:option!.preview_hash}:
          {ref:'user_answer',value:draft.trim()},allow_local_review:true,allow_local_lead:true,
          ...(allowSuccessor?{local_successor_rounds:1}:{}),
          ...(allowSuccessor && allowChallenge && material==='dataset'?{allow_local_challenge:true}:{})});
      if(!alive.current)return;
      if(r.state==='unchanged')setNotice('与已有材料相同，未派发复核。');
      else if(hash(r.wake)){wake.current=r.wake;postedLimit.current=allowSuccessor?1:0;setNotice('补充已收件。');}
      else throw new Error('未取得可核对的收件回执');
    }catch(e){if(alive.current)setNotice('提交状态需核对：'+String(e));}
    finally{if(alive.current){submitting.current=false;setBusy(false);setReady(false);refresh(n=>n+1);}}
  }
  const lead=row?.local_lead;
  const bound=lead?.state==='returned' && typeof row?.receipt==='string' && /^[a-f0-9]{64}$/.test(row.receipt) &&
    lead.specialist_receipt===row.receipt && !!lead.receipt && /^[a-f0-9]{64}$/.test(lead.receipt) &&
    Object.hasOwnProperty.call(decisions,lead.outcome??'') && Object.hasOwnProperty.call(next,lead.next_step??'');
  return <div className="rl-turn">
    {readError?<p role="alert">{readError}</p>:row?<><p role="status">{row.message || stateNames[row.state] || row.state}</p>
      {lead?.state==='returned' && (bound?<p>负责人本地处置已返回，意见见负责人工作记录。</p>:
        <p role="alert">负责人处置与当前专员回执无法核对。</p>)}
      {result && <p role="status">{result}</p>}</>:<>
      {material==='dataset'?<p>{option?'已登记材料：'+option.dataset_id:ready?'尚无可用的登记材料。':'正在核对登记材料…'}</p>:
        <label>补充口径（仅本地复核）<textarea value={draft} maxLength={12000} disabled={busy}
        onChange={e=>setDraft(e.target.value)}/></label>}
      <label><input type="checkbox" checked={allowSuccessor} disabled={!ready || busy}
        onChange={e=>{setAllowSuccessor(e.target.checked);if(!e.target.checked)setAllowChallenge(false);}}/>
        另行授权一轮本地定向复核（不外发）</label>
      {allowSuccessor && material==='dataset' &&
        <label><input type="checkbox" checked={allowChallenge} disabled={!ready || busy || !option}
          onChange={e=>setAllowChallenge(e.target.checked)}/>该轮改为独立反证审阅（须有可核验的独立出处）</label>}
      <button type="button" className="rl-command" disabled={!ready || busy || (material==='dataset'?!option:!draft.trim())}
        onClick={()=>void send()}>提交本地专员和负责人复核</button></>}
    {notice && <p role="status">{notice}</p>}
    {awaitingCapture && <p role="status">回件已保留，正在核对公共交接记录。</p>}
    <button type="button" className="rl-command" disabled={busy} onClick={()=>refresh(n=>n+1)}>核对收件状态</button>
  </div>;
}
