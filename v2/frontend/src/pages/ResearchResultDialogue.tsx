import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab,labResultReviewChainReason,type LabRunResult,type LabResultDialogue,type LabResultDialogueTurn,type LabResultDialogueReceipt} from '../api/researchLab';

const states={pending:'等待原答复',returned:'已返回',rejected:'原回件未通过校验',unknown:'原请求状态未知，仅查询'};
const nextSteps={answer:'依据本次结果解释',needs_material:'仍需材料',needs_new_plan:'需要新的研究计划（未创建或启动）'};
const object=(value:unknown):value is Record<string,unknown>=>!!value && typeof value==='object' && !Array.isArray(value);
function validTurn(value:unknown):value is LabResultDialogueTurn{
  if(!object(value) || typeof value.request_id!=='string' || !/^[a-f0-9]{32}$/.test(value.request_id) ||
    typeof value.question!=='string' || !Object.prototype.hasOwnProperty.call(states,String(value.status)))return false;
  const reply=value.reply;
  return reply===null || (object(reply) && typeof reply.answer==='string' && typeof reply.reason==='string' &&
    Array.isArray(reply.refs) && reply.refs.every(ref=>typeof ref==='string') &&
    Object.prototype.hasOwnProperty.call(nextSteps,String(reply.next_step)));
}

export default function ResearchResultDialogue({detail,onAuthorization}:{detail:LabRunResult;onAuthorization:()=>void}){
  const p=detail.provenance;
  const identity=JSON.stringify([p.project_id,p.approval_id,p.attempt_id,p.plan_hash]);
  const active=useRef(identity);active.current=identity;
  const [loaded,setLoaded]=useState<LabResultDialogue|null>(null);
  const view=loaded?.project_id===p.project_id && loaded.approval_id===p.approval_id && loaded.attempt_id===p.attempt_id && loaded.plan_hash===p.plan_hash?loaded:null;
  const [local,setLocal]=useState<{identity:string;turns:LabResultDialogueTurn[]}>({identity,turns:[]});
  const [question,setQuestion]=useState('');
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [readError,setReadError]=useState('');
  const [sendError,setSendError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const lock=useRef(false);
  const path=`projects/${encodeURIComponent(p.project_id)}/runs/${encodeURIComponent(p.approval_id)}/dialogue`;
  const matches=(value:{project_id:string;approval_id:string;attempt_id:string;plan_hash:string})=>
    value.project_id===p.project_id && value.approval_id===p.approval_id && value.attempt_id===p.attempt_id && value.plan_hash===p.plan_hash;
  useEffect(()=>{setQuestion('');setLocal({identity,turns:[]});setBusy(false);setSendError('');lock.current=false;},[identity]);
  useEffect(()=>{
    const controller=new AbortController();let timer:number|undefined;
    setLoading(true);setReadError('');
    const load=()=>readLab<LabResultDialogue>(path,controller.signal).then(value=>{
      if(controller.signal.aborted || active.current!==identity)return;
      if(!matches(value) || typeof value.supported!=='boolean' || typeof value.available!=='boolean' ||
        !(value.code===null || typeof value.code==='string') || !(value.reason===null || typeof value.reason==='string') ||
        !Array.isArray(value.turns) || !value.turns.every(validTurn) || new Set(value.turns.map(turn=>turn.request_id)).size!==value.turns.length)
        throw new Error('解释对话记录与本次原运行不一致或格式无效。');
      setLoaded(value);setLoading(false);
      if(value.turns.some(turn=>turn.status==='pending'))timer=window.setTimeout(load,2500);
    }).catch(reason=>{if(!controller.signal.aborted && active.current===identity){setReadError(String(reason));setLoading(false);}});
    void load();return ()=>{controller.abort();if(timer!==undefined)window.clearTimeout(timer);};
  },[identity,path,refresh]);
  const turns=[...(view?.turns??[]),...(local.identity===identity?local.turns:[]).filter(turn=>!view?.turns.some(saved=>saved.request_id===turn.request_id))];
  const original=turns.find(turn=>(turn.status==='pending'||turn.status==='unknown') && turn.question.trim()===question.trim());
  function save(turn:LabResultDialogueTurn){setLocal(previous=>({identity,turns:[...(previous.identity===identity?previous.turns:[]).filter(row=>row.request_id!==turn.request_id),turn]}));}
  async function send(){
    const text=question.trim();
    if(lock.current || !view?.supported || !view.available || loading || readError || !text || text.length>4000 || original)return;
    const request=crypto.randomUUID().replace(/-/g,'');const requestedIdentity=identity;
    lock.current=true;setBusy(true);setSendError('');
    save({request_id:request,question:text,status:'pending',reply:null});
    try{
      const response=await writeLab<LabResultDialogueReceipt>(path,{request_id:request,question:text});
      if(active.current!==requestedIdentity)return;
      if(!matches(response) || !validTurn(response.turn) || response.turn.request_id!==request || response.turn.question!==text)
        throw new Error('解释答复与原问题或原运行不一致。');
      save(response.turn);
      if(response.turn.status==='returned')setQuestion(current=>current.trim()===text?'':current);
    }catch(reason){
      if(active.current===requestedIdentity){save({request_id:request,question:text,status:'unknown',reply:null});
        setSendError(`${String(reason)} 保留原请求编号；只读查询，不自动重发。`);}
    }finally{if(active.current===requestedIdentity){lock.current=false;setBusy(false);setRefresh(value=>value+1);}}
  }
  return <section role="tabpanel" aria-label="本次结果解释对话" className="rl-provenance">
    <h4>解释本次结果</h4><p>沿用本次结果已明确获准的派生范围。历史查询不调用模型；问答不修改课题版本、不批准或启动计算。</p>
    <button type="button" disabled={loading} onClick={()=>setRefresh(value=>value+1)}>只读刷新解释记录</button>
    {loading && !view && <p role="status">读取原运行对话记录…</p>}
    {readError && <p role="alert">{readError}</p>}{sendError && <p role="alert">{sendError}</p>}
    {(view?.reason || labResultReviewChainReason(view?.code)) && <p>{labResultReviewChainReason(view?.code)??labResultReviewChainReason(view?.reason)??view?.reason}</p>}
    {view?.code==='projection_permission_required' && <><p>尚无可用的派生结果范围授权，请先审阅原结果的复核范围。</p>
      <button type="button" onClick={onAuthorization}>前往原结果复核授权</button></>}
    {view?.code==='projection_scope_changed' && <p>原授权范围、来源或运行状态已变化；本页不会扩大授权或采用最新计划代替。</p>}
    {turns.map(turn=><article key={turn.request_id} aria-label="解释问答记录">
      <h5>提问</h5><p>{turn.question}</p><p>{states[turn.status]}</p>
      {turn.reply && <><h5>答复</h5><p style={{whiteSpace:'pre-wrap'}}>{turn.reply.answer}</p>
        <p>{nextSteps[turn.reply.next_step]}</p><p>说明与未决：{turn.reply.reason}</p>
        <p>引用：{turn.reply.refs.length?turn.reply.refs.map(ref=><code key={ref}>{ref} </code>):'未列出可核对引用'}</p></>}
      {(turn.status==='unknown'||turn.status==='pending') && <button type="button" disabled={loading} onClick={()=>setRefresh(value=>value+1)}>只读查询原问题</button>}
    </article>)}
    {view?.supported && <><label>关于本次结果的问题<textarea aria-label="关于本次结果的问题" maxLength={4000} value={question}
      onChange={event=>setQuestion(event.target.value)} disabled={!view.available}/></label>
      {original?<><p>已有相同的未定原请求；查询该记录，不生成新编号重发。可以提出不同的新问题。</p>
        <button type="button" disabled={loading} onClick={()=>setRefresh(value=>value+1)}>只读查询这个原问题</button></>:
        <button type="button" disabled={busy||loading||!!readError||!view.available||!question.trim()||question.trim().length>4000} onClick={()=>void send()}>发送解释问题</button>}
    </>}
  </section>;
}
