import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab,labResultReviewChainReason,type LabRunResult,type LabResultReviewAuthorization,type LabResultReviewAuthorizationReceipt} from '../api/researchLab';
import ResearchTableProjectionScope,{validTableProjectionScope,type ProjectionColumn} from './ResearchTableProjectionScope';

const states={not_reviewed:'尚未复核',not_applicable:'不适用',unavailable:'未配置',pending:'待回执',
  conflict:'证据冲突',reviewed:'复核完整',partial:'部分复核'};
const roles={data:'数据',method:'方法'};
const statuses:Record<string,string>={returned:'已返回',pending:'待回执',failed:'失败',blocked:'受阻',
  reviewed:'已复核',ok:'已核实',partial:'部分复核',rejected:'回执拒收',unavailable:'未配置',not_reviewed:'尚未复核',conflict:'证据冲突'};
const fields={answered:'已回答',unresolved:'未决',limitations:'限制'};
const owns=(obj:object,key:string)=>Object.prototype.hasOwnProperty.call(obj,key);
type Summary=Record<keyof typeof fields,string[]> & {next_step?:string[]};
type Review={project_id:string;approval_id:string;attempt_id:string|null;plan_hash:string;
  state:keyof typeof states;reason:string|null;
  authorization?:LabResultReviewAuthorization;
  roles:{role:keyof typeof roles;status:string;opinion:string}[];summary:Summary|null};

const digest=(value:unknown):value is string=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const object=(value:unknown):value is Record<string,unknown>=>!!value && typeof value==='object' && !Array.isArray(value);
const validAuthorization=(value:unknown):value is LabResultReviewAuthorization=>object(value) &&
  typeof value.released==='boolean' && typeof value.can_authorize==='boolean' &&
  (value.blocked_reason===null || (typeof value.blocked_reason==='string' && !value.can_authorize)) &&
  (value.handoff_state===null || typeof value.handoff_state==='string') && (value.release_hash===null || digest(value.release_hash)) &&
  (value.released?(!value.can_authorize && digest(value.release_hash)):value.release_hash===null);

export default function ResearchTeamResultReview({project,approval,attempt,plan,detail}:{
  project:string;approval:string;attempt:string;plan:string;detail?:LabRunResult
}) {
  const [loaded,setData]=useState<Review|null>(null);
  const data=loaded?.project_id===project && loaded.approval_id===approval && loaded.plan_hash===plan &&
    (loaded.attempt_id===attempt || loaded.attempt_id===null)?loaded:null;
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [columns,setColumns]=useState<string[]>([]);
  const [rowLimit,setRowLimit]=useState('');
  const [consent,setConsent]=useState(false);
  const [busy,setBusy]=useState(false);
  const [submitted,setSubmitted]=useState(false);
  const [submitError,setSubmitError]=useState('');
  const lock=useRef(false);
  const reconcile=useRef(false);
  const identity=JSON.stringify([project,approval,attempt,plan]);
  const active=useRef(identity);active.current=identity;
  const path=`projects/${encodeURIComponent(project)}/runs/${encodeURIComponent(approval)}/team-result-review`;
  useEffect(()=>{setColumns([]);setRowLimit('');setConsent(false);setSubmitted(false);setSubmitError('');setBusy(false);lock.current=false;},[project,approval,attempt,plan]);
  useEffect(()=>{
    const c=new AbortController();
    let timer:number|undefined;
    const deadline=Date.now()+180_000;
    setData(null);setError('');
    const load=()=>readLab<Review>(path,c.signal)
      .then(r=>{
        if(c.signal.aborted)return;
        if(r?.project_id!==project || r.approval_id!==approval || r.plan_hash!==plan ||
          (r.attempt_id!==attempt && !(r.attempt_id===null && !r.roles?.length && r.summary===null &&
            ['not_reviewed','not_applicable','unavailable','pending'].includes(r.state))))
          throw new Error('复核记录与当前运行不一致。');
        if(!owns(states,r.state) || !(r.reason===null || typeof r.reason==='string') ||
          !Array.isArray(r.roles) || r.roles.some(v=>!v || !owns(roles,v.role) ||
            typeof v.status!=='string' || typeof v.opinion!=='string') ||
          new Set(r.roles.map(v=>v.role)).size!==r.roles.length ||
          (r.summary!==null && !Object.keys(fields).every(k=>{
            const items=r.summary?.[k as keyof Summary];
            return Array.isArray(items) && items.every(s=>typeof s==='string');
          })) || (r.summary?.next_step!==undefined && (!Array.isArray(r.summary.next_step) ||
            r.summary.next_step.length!==1 || typeof r.summary.next_step[0]!=='string')) ||
          (r.state==='reviewed' && (!r.summary || r.roles.length!==2)))
          throw new Error('复核记录格式无效。');
        if(r.authorization!==undefined && !validAuthorization(r.authorization))throw new Error('结果复核授权记录格式无效。');
        setData(r);
        if(reconcile.current){
          reconcile.current=false;
          if(validAuthorization(r.authorization) && !r.authorization.released && r.authorization.can_authorize){setSubmitted(false);setConsent(false);}
        }
        if(r.state==='pending' && r.attempt_id===attempt && Date.now()<deadline)
          timer=window.setTimeout(load,2500);
      }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    void load();
    return ()=>{c.abort();if(timer!==undefined)window.clearTimeout(timer);};
  },[project,approval,attempt,plan,refresh,path]);
  const table=detail?.dataset.method==='registered_table_program_v1';
  const metadata=detail?.result;
  const output=object(metadata?.output)?metadata.output:null;
  const rawColumns=output?.columns;
  const scopeColumns:ProjectionColumn[]=Array.isArray(rawColumns) && rawColumns.length>0 && rawColumns.every(column=>object(column) &&
    typeof column.name==='string' && typeof column.dtype==='string' && typeof column.meaning==='string')?rawColumns as ProjectionColumn[]:[];
  const program=metadata?.program_hash;
  const bound=detail?.provenance.project_id===project && detail.provenance.approval_id===approval &&
    detail.provenance.attempt_id===attempt && detail.provenance.plan_hash===plan;
  const resultRows=output?.rows;
  const hasScope=bound && digest(plan) && digest(program) && scopeColumns.length>0 && new Set(scopeColumns.map(column=>column.name)).size===scopeColumns.length &&
    typeof resultRows==='number' && Number.isSafeInteger(resultRows) && resultRows>=0;
  const authorization=data?.authorization;
  const canAuthorize=validAuthorization(authorization) && !authorization.released && authorization.can_authorize;
  const scopeReady=hasScope && validTableProjectionScope(scopeColumns,columns,rowLimit) && Number(rowLimit)>=(resultRows as number);
  async function authorize(){
    if(lock.current || submitted || !canAuthorize || !scopeReady || !consent)return;
    const requestedIdentity=identity;
    lock.current=true;setBusy(true);setSubmitted(true);setSubmitError('');setConsent(false);
    try{
      const receipt=await writeLab<LabResultReviewAuthorizationReceipt>(path,{
        confirm_projection:true,confirm_table_projection:true,allow_ref_correction:false,
        plan_hash:plan,program_hash:program,table_columns:columns,table_row_limit:Number(rowLimit),
        max_calls:null,max_tokens:null,max_cost_micros:null,
      });
      if(active.current!==requestedIdentity)return;
      if(receipt.project_id!==project || receipt.approval_id!==approval || receipt.attempt_id!==attempt || receipt.plan_hash!==plan ||
        typeof receipt.created!=='boolean' || !validAuthorization(receipt.authorization) || !receipt.authorization.released)
        throw new Error('授权回执与本次原运行不一致。');
      setData(previous=>previous?{...previous,authorization:receipt.authorization}:null);
    }catch(reason){if(active.current===requestedIdentity)setSubmitError(`${String(reason)} 请只读刷新复核状态；不会自动重发授权。`);}
    finally{if(active.current===requestedIdentity){lock.current=false;setBusy(false);setRefresh(value=>value+1);}}
  }
  return <section role="tabpanel" aria-label="结果团队复核" className="rl-provenance">
    <button type="button" disabled={busy} onClick={()=>{reconcile.current=true;setRefresh(value=>value+1);}}>只读刷新复核状态</button>
    {error && <p role="alert">{error}</p>}
    {submitError && <p role="alert">{submitError}</p>}
    {!data ? <p role="status">读取复核记录…</p> : <>
      <p role="status">{states[data.state]}</p>
      {data.reason && <p>{data.reason}</p>}
      {data.roles.map(r=><article key={r.role}><h4>{roles[r.role]}复核</h4>
        <p>{owns(statuses,r.status)?statuses[r.status]:r.status}</p>{r.opinion && <p>{r.opinion}</p>}</article>)}
      {data.summary && <section aria-label="负责人复核"><h4>负责人复核</h4>
        {(Object.keys(fields) as (keyof typeof fields)[]).filter(k=>data.state!=='conflict' || k!=='answered').map(k=>
          <div key={k}><h5>{fields[k]}</h5>{data.summary![k].length
            ? <ul>{data.summary![k].map((s,i)=><li key={i}>{s}</li>)}</ul> : <p>无记录</p>}</div>)}
        {data.summary.next_step && <div><h5>建议下一步</h5><p>{data.summary.next_step[0]}</p></div>}
      </section>}
      {table && <section aria-label="原运行结果复核授权">
        {validAuthorization(authorization) && authorization.blocked_reason && <p role="status">
          {labResultReviewChainReason(authorization.blocked_reason)??`当前不能进行新的模型发送（${authorization.blocked_reason}）。`}{authorization.released?'原授权范围仍保留，不续期、不重授。':'未新增授权，不自动恢复或调用模型。'}</p>}
        {validAuthorization(authorization) && authorization.released?<p>本次原运行已有复核授权，仅跟踪原复核进度，不再次派发。授权指纹 <code>{authorization.release_hash}</code></p>:
          !validAuthorization(authorization)?<p>未取得可核对的原运行授权状态，不能据此新增授权；请只读刷新。</p>:
          !canAuthorize?<p>本次原运行当前不能新增复核授权，请核对原运行、权限及复核状态。</p>:
          !hasScope?<p>原运行结果缺少匹配的计划、程序指纹或输出列信息，不能授权；请核对原产物，不采用最新计划代替。</p>:<>
            <h4>授权结果复核</h4><p>仅复核当前已保存结果；不重算、不批准新计划、不启动计算。</p>
            <p>原完整输出 {String(resultRows)} 行；授权上限须覆盖完整结果，否则不发送。</p>
            <ResearchTableProjectionScope columns={scopeColumns} selected={columns} rowLimit={rowLimit} planHash={plan} programHash={program as string}
              disabled={busy||submitted} onColumns={value=>{setColumns(value);setConsent(false);}} onRowLimit={value=>{setRowLimit(value);setConsent(false);}}/>
            <label className="rl-consent"><input type="checkbox" checked={consent} disabled={busy||submitted||!scopeReady}
              onChange={event=>setConsent(event.target.checked)}/>我明确允许选中的派生结果在所填行上限内用于模型复核，不授权重新计算</label>
            <button type="button" disabled={busy||submitted||!scopeReady||!consent} onClick={()=>void authorize()}>授权结果复核</button>
            {submitted && <p>本次授权请求已提交；只读核对原授权与复核进度，不自动重发。</p>}
          </>}
      </section>}
    </>}
  </section>;
}
