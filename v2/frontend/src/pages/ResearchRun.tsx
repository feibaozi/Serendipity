import {useEffect,useRef,useState} from 'react';
import {FileText,Play,RefreshCw,Square} from 'lucide-react';
import {readLab,writeLab,type LabRuns,type LabRun,type LabPlan} from '../api/researchLab';
import ResearchRunResult from './ResearchRunResult';
import ResearchChainBinding,{useTaskBinding} from './ResearchChainBinding';
import ResearchTableProjectionScope,{validTableProjectionScope} from './ResearchTableProjectionScope';

const labels={dispatching:'已派发（活性未核实）',succeeded:'执行成功',failed:'执行失败',cancelled:'已取消'};
const startBlockers={
  handoff_missing:'缺少与当前范围和候选匹配的单步交接，不能启动。',
  already_attempted:'同一候选已有尝试，不能再次启动；请查看原运行记录。',
  reservation_unknown:'已有计算额度预留，但启动状态未知；请核对原记录，不要重发。',
  chain_unavailable:'候选尚未加入已确认的父研究链，或绑定不一致，不能启动。',
};

export default function ResearchRun({project,plan,revision,disabled,onBusy,onState}: {
  project:string;plan:LabPlan|null;revision:number;disabled:boolean;onBusy:(v:boolean)=>void;onState:(v:LabRuns)=>void;
}) {
  const [state,setState]=useState<LabRuns|null>(null);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [consent,setConsent]=useState(false);
  const [reviewApproval,setReviewApproval]=useState<string|null>(null);
  const [correctionApproval,setCorrectionApproval]=useState<string|null>(null);
  const [tableColumns,setTableColumns]=useState<string[]>([]);
  const [tableRowLimit,setTableRowLimit]=useState('');
  const [attempted,setAttempted]=useState<string|null>(null);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [selected,setSelected]=useState<{project:string;approval:string}|null>(null);
  const lock=useRef(false);
  const [cancelConsent,setCancelConsent]=useState<string|null>(null);
  const [cancelSubmitted,setCancelSubmitted]=useState<string|null>(null);
  const [cancelling,setCancelling]=useState(false);const cancelLock=useRef(false);
  const path=`projects/${encodeURIComponent(project)}`;
  const selection=useTaskBinding(project,`${revision}:${refresh}`,state?.candidate_start_binding ?? null);
  const observedReview=!!selection.chain?.team_authorization;
  const tableSpec=plan?.execution_spec?.method==='registered_table_program_v1'?plan.execution_spec:null;
  const tableReviewAvailable=!!tableSpec && observedReview && /^[a-f0-9]{64}$/.test(plan?.program_hash??'');
  const tableLimit=Number(tableRowLimit);
  const tableScopeReady=tableReviewAvailable && validTableProjectionScope(tableSpec!.output_schema,tableColumns,tableRowLimit);
  useEffect(()=>{setTableColumns([]);setTableRowLimit('');setReviewApproval(null);setCorrectionApproval(null);setConsent(false);},[plan?.plan_hash,state?.active_approval_id]);
  useEffect(()=>{
    const c=new AbortController();setLoading(true);setConsent(false);setCancelConsent(null);setReviewApproval(null);setCorrectionApproval(null);
    readLab<LabRuns>(`${path}/runs`,c.signal).then(v=>{
      setState(v);onState(v);
      if(cancelSubmitted && v.items.some(r=>r.approval_id===cancelSubmitted && r.can_cancel && !r.cancel_requested))setCancelSubmitted(null);
      if(!attempted || v.items.some(r=>r.approval_id===attempted))setError('');
    })
      .catch(e=>{if(!c.signal.aborted){setState(null);setError(String(e));}})
      .finally(()=>{if(!c.signal.aborted)setLoading(false);});
    return ()=>c.abort();
  },[path,revision,refresh]);
  async function start(){
    const aid=state?.active_approval_id;
    if(lock.current || !aid || !state.can_start || !consent || !selection.ready || attempted===aid ||
      (tableSpec && reviewApproval===aid && !tableScopeReady))return;
    lock.current=true;setBusy(true);onBusy(true);setError('');setConsent(false);setAttempted(aid);
    try{
      const correction=correctionApproval===aid;
      const review=reviewApproval===aid ? {result_review:tableSpec?{
        confirm_projection:true,confirm_table_projection:true,allow_ref_correction:correction,
        plan_hash:plan!.plan_hash,program_hash:plan!.program_hash,table_columns:tableColumns,table_row_limit:tableLimit,
        max_calls:null,max_tokens:null,max_cost_micros:null,
      }:{confirm_projection:true,allow_ref_correction:correction,
        ...(observedReview?{max_calls:null,max_tokens:null,max_cost_micros:null}:correction?
          {max_calls:7,max_tokens:2989056,max_cost_micros:22493184}:
          {max_calls:3,max_tokens:1281024,max_cost_micros:9639936})}} : {};
      setReviewApproval(null);setCorrectionApproval(null);
      await writeLab(`${path}/start`,{approval_id:aid,confirm_start:true,...selection.binding,...review});
      const v=await readLab<LabRuns>(`${path}/runs`);setState(v);onState(v);
    }catch(e){setError(`${String(e)} 请只读刷新运行状态；不会自动重发启动。`);}
    finally{lock.current=false;setBusy(false);onBusy(false);}
  }
  async function cancel(run:LabRun){
    if(cancelLock.current || !run.can_cancel || !run.attempt_binding || cancelConsent!==run.approval_id)return;
    cancelLock.current=true;setCancelling(true);setCancelConsent(null);setCancelSubmitted(run.approval_id);setError('');
    try{
      await writeLab(`${path}/runs/${encodeURIComponent(run.approval_id)}/cancel`,{...run.attempt_binding,confirm_cancel:true});
      const v=await readLab<LabRuns>(`${path}/runs`);setState(v);onState(v);
    }catch(e){setError(`${String(e)} 请只读刷新核实取消状态；不会自动重发。`);}
    finally{cancelLock.current=false;setCancelling(false);}
  }
  const blocked=disabled || busy || loading || !selection.ready || !state?.can_start || attempted===state.active_approval_id;
  return <section className="rl-run" aria-label="研究运行">
    <div className="rl-run-title"><h3>研究运行</h3>
      <button className="rl-command" disabled={loading} onClick={()=>setRefresh(v=>v+1)} title="只读刷新运行状态"><RefreshCw size={16}/>刷新运行状态</button></div>
    {error && <p role="alert" className="rl-feedback">{error}</p>}
    {loading && <p role="status">读取运行状态…</p>}
    {!!state?.reasons.length && <p className="rl-warning">当前批准已失效，不能启动；需重新预览并人工确认。</p>}
    {state?.start_blocker && <p className="rl-warning" role="status">{startBlockers[state.start_blocker]}</p>}
    {state && !state.items.length && <p>尚无启动记录</p>}
    {busy && <p role="status">启动请求已提交，等待回执；断线后仅查询，不自动重发。</p>}
    <ResearchChainBinding selection={selection} disabled={disabled||busy||loading} onChange={()=>{setConsent(false);setReviewApproval(null);setCorrectionApproval(null);}}
      lockedLabel="范围确认轮次"/>
    <label className="rl-consent"><input type="checkbox" checked={!!reviewApproval && reviewApproval===state?.active_approval_id}
      disabled={blocked || (!!tableSpec && !tableReviewAvailable)} onChange={e=>{setReviewApproval(e.target.checked ? state?.active_approval_id ?? null : null);setCorrectionApproval(null);setConsent(false);}}/>
      {tableSpec?'可选：允许选中的派生结果列在明确行上限内用于 DeepSeek 模型复核；不发送原始输入表。':
        <>可选：允许 DeepSeek 复核已发布的汇总、覆盖和限制，不发原题或逐日明细。{observedReview?'用量仅观测。':'最多 3 次，1,281,024 token，费用预留上限 9.639936 元。'}</>}</label>
    {tableSpec && !tableReviewAvailable && <p>表结果复核需有效团队研究链及冻结的程序指纹；当前可不选模型复核，按已批准计划启动计算。</p>}
    {tableSpec && reviewApproval===state?.active_approval_id && !!reviewApproval && <>
      <ResearchTableProjectionScope columns={tableSpec.output_schema} selected={tableColumns} rowLimit={tableRowLimit}
        planHash={plan!.plan_hash} programHash={plan!.program_hash!} disabled={blocked}
        onColumns={value=>{setTableColumns(value);setConsent(false);}} onRowLimit={value=>{setTableRowLimit(value);setConsent(false);}}/>
      {!tableScopeReady && <p role="status">请明确选择结果列和有效行上限，或取消可选模型复核。</p>}
    </>}
    {reviewApproval && reviewApproval===state?.active_approval_id &&
      <label className="rl-consent"><input type="checkbox" checked={correctionApproval===reviewApproval}
        disabled={blocked} onChange={e=>setCorrectionApproval(e.target.checked?reviewApproval:null)}/>
        另行允许引用补正及负责人单项复审。{!observedReview&&'含常规复核合计最多 7 次，2,989,056 token，费用预留上限 22.493184 元。'}</label>}
    <label className="rl-consent"><input type="checkbox" checked={consent} disabled={blocked} onChange={e=>setConsent(e.target.checked)}/>我确认现在启动本批准的研究计算（最多一次）</label>
    <button className="rl-command rl-primary" disabled={blocked || !consent || (!!tableSpec && reviewApproval===state?.active_approval_id && !tableScopeReady)} onClick={()=>void start()}><Play size={16}/>启动研究</button>
    {state?.items.map(r=><article className="rl-run-record" key={r.approval_id}>
      <strong>{labels[r.status]}</strong>
      {r.chain_binding?.chain_id&&<p>保存的研究链：{r.chain_binding.chain_id} · 轮次 {r.chain_binding.round_number}</p>}
      {r.attempt_binding && <p>工作器记录：{r.execution_status==='preparing'?'准备中':r.execution_status==='running'?'运行中':r.execution_status==='succeeded'?'执行成功，等待终态回执':r.execution_status==='cancelled'?'已停止，等待终态回执':r.execution_status==='failed'?'执行失败，等待终态回执':r.execution_status}（活性未独立核实）</p>}
      {r.cancel_requested && r.status==='dispatching' && <p role="status" className="rl-warning">取消已请求，等待终态回执；不代表研究假设失败。</p>}
      {r.status==='cancelled' && <p>本次执行已取消，未形成研究结论。</p>}
      {r.can_cancel && <><label className="rl-consent"><input type="checkbox" disabled={cancelling || loading || cancelSubmitted===r.approval_id}
        checked={cancelConsent===r.approval_id} onChange={e=>setCancelConsent(e.target.checked?r.approval_id:null)}/>
        我确认请求停止此次运行（不作研究结论）</label>
        <button className="rl-command" title="请求停止已绑定的研究运行" disabled={cancelling || loading || cancelSubmitted===r.approval_id || cancelConsent!==r.approval_id}
          onClick={()=>void cancel(r)}><Square size={16}/>请求取消运行</button></>}
      {r.status==='succeeded' && <button className="rl-command rl-result-open" aria-expanded={selected?.project===project && selected.approval===r.approval_id}
        onClick={()=>setSelected({project,approval:r.approval_id})}><FileText size={16}/>查看本次报告</button>}
      <dl className="rl-quote"><dt>批准记录</dt><dd><code>{r.approval_id}</code></dd><dt>计划指纹</dt><dd><code>{r.plan_hash}</code></dd>
        {r.receipt?.attempt_id && <><dt>执行回执</dt><dd>{r.receipt.attempt_id}</dd></>}
        {r.attempt_binding && <><dt>关联attempt</dt><dd>{r.attempt_binding.attempt_id}</dd></>}
        {r.receipt?.mode && <><dt>来源模式</dt><dd>{r.receipt.mode}</dd></>}
        {r.error_type && <><dt>错误类型</dt><dd>{r.error_type}</dd></>}
      </dl>
    </article>)}
    {selected?.project===project && <ResearchRunResult key={`${project}:${selected.approval}`} project={project} approval={selected.approval} onClose={()=>setSelected(null)}/>}
  </section>;
}
