import {useEffect,useRef,useState} from 'react';
import {readLab} from '../api/researchLab';

interface Review {question:string;context_hash:string;original_question:string;
  limitations:string[];projection:unknown;subject_mapping:Record<string,string>;confirmed_by?:string}
interface State {supported:boolean;valid:boolean;review:Review|null;external_allowed:false}
interface Preview {document:Review;previous_context_hash:string|null}

export default function ResearchProposalContext({path,onConfirmed}:{path:string;onConfirmed:()=>void}) {
  const [state,setState]=useState<State|null>(null);
  const [question,setQuestion]=useState('');
  const [preview,setPreview]=useState<Preview|null>(null);
  const [ack,setAck]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const lock=useRef(false);
  const base=path.replace(/\/proposals$/,'/context');
  useEffect(()=>{
    const controller=new AbortController();
    setState(null);setQuestion('');setPreview(null);setAck(false);setError('');
    readLab<State>(base,controller.signal).then(s=>{if(!controller.signal.aborted){
      setState(s);setQuestion(s.review?.question||'');
    }}).catch(e=>{if(!controller.signal.aborted)setError(String(e));});
    return ()=>controller.abort();
  },[base]);
  async function operate(confirm:boolean) {
    if(lock.current||!state?.supported||!question.trim()||(confirm&&(!preview||!ack)))return;
    lock.current=true;setBusy(true);setError('');
    try {
      const response=await fetch('/api/v2/research-lab/'+base+'/'+(confirm?'confirm':'preview'),{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(confirm?{
          question,context_hash:preview!.document.context_hash,
          previous_context_hash:preview!.previous_context_hash,confirm_context:true}:{question})});
      if(!response.ok)throw new Error('问题、来源或当前确认可能已变化，请重新读取并审阅；不会自动重试。');
      const result=await response.json();
      if(confirm){setState(result);setPreview(null);setAck(false);onConfirmed();}
      else {setPreview(result);setAck(false);}
    }catch(e){setPreview(null);setAck(false);setError(String(e));}
    finally{lock.current=false;setBusy(false);}
  }
  return <section aria-label="后续问题与证据审阅">
    <h4>后续问题与证据审阅</h4>
    {error&&<p role="alert">{error}</p>}
    {!state?<p>读取问题确认状态…</p>:!state.supported?<p>此类报告暂未开放后续问题证据投影。</p>:<>
      <p>{state.review?(state.valid?'当前问题已确认':'旧确认已失效，需重新审阅来源'):'尚未确认后续问题'} · 外发关闭 · 不批准或启动研究</p>
      {state.review&&<p>已记录问题：{state.review.question} · 确认人：{state.review.confirmed_by}</p>}
      <label>新增研究问题<textarea value={question} maxLength={2000} disabled={busy}
        onChange={e=>{setQuestion(e.target.value);setPreview(null);setAck(false);}}/></label>
      {state.review&&question!==state.review.question&&<p>修改尚未确认，不替换已记录问题；旧确认不能用于修改后的问题。</p>}
      <button disabled={busy||!question.trim()} onClick={()=>operate(false)}>审阅问题与已有证据</button>
      {preview&&<div>
        <p>原问题：{preview.document.original_question}</p>
        <p>新增问题：{preview.document.question}</p>
        <details open><summary>已有聚合证据与限制</summary>
          <pre className="rl-payload">{JSON.stringify(preview.document.projection,null,2)}</pre>
          <p>本地匿名映射：{JSON.stringify(preview.document.subject_mapping)}</p>
        </details>
        <label><input type="checkbox" checked={ack} disabled={busy} onChange={e=>setAck(e.target.checked)}/>
          确认本问题及证据范围，不授予外发、费用或研究执行权限</label>
        <button disabled={busy||!ack} onClick={()=>operate(true)}>确认后续问题</button>
      </div>}
    </>}
  </section>;
}
