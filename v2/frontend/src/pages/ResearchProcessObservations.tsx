import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';

const kinds={counterexample:'正常反例',design_gap:'疑似设计缺口',confirmed_defect:'已确认缺陷'};
const fields={expected:'预期',observed:'实际情况',impact:'影响',disposition:'处置',recognition:'下次如何识别'};
type Notes=Record<keyof typeof fields,string>;
type Binding={project_id:string;approval_id:string;attempt_id:string;version_key:string};
type Draft=Notes & {category:keyof typeof kinds;evidence_refs:string[];protected_refs:string[];corrects_hash:string|null};
type Entry=Draft & {binding:Binding;operator:string;at:string;record_hash:string};
type Panel={binding:Binding;allowed_refs:string[];entries:Entry[];can_record:boolean};
const empty=():Draft=>({expected:'',observed:'',impact:'',disposition:'',recognition:'',category:'counterexample',
  evidence_refs:[],protected_refs:[],corrects_hash:null});
const keys=Object.keys(fields) as (keyof Notes)[];
function checked(xs:string[],v:string,on:boolean){return on?[...xs,v]:xs.filter(x=>x!==v);}

type Target={base:string;expectedAttempt:string};
export default function ResearchProcessObservations({base,expectedAttempt}:Target){
  const [open,setOpen]=useState(false);
  return <section aria-label="过程异常记录">
    <button aria-expanded={open} onClick={()=>setOpen(v=>!v)}>过程异常记录</button>
    {open&&expectedAttempt&&<Records key={JSON.stringify([base,expectedAttempt])} base={base} expectedAttempt={expectedAttempt}/>}
    {open&&!expectedAttempt&&<p>未绑定本页运行，不能追加记录。</p>}
  </section>;
}

function Records({base,expectedAttempt}:Target){
  const [panel,setPanel]=useState<Panel|null>(null);
  const [draft,setDraft]=useState<Draft|null>(null);
  const [consent,setConsent]=useState(false);
  const [error,setError]=useState('');
  const [revision,setRevision]=useState(0);
  const [blocked,setBlocked]=useState(false);
  const [busy,setBusy]=useState(false);
  const lock=useRef(false);
  function verify(p:Panel){
    if(!expectedAttempt||p.binding.attempt_id!==expectedAttempt||
      base!==`projects/${encodeURIComponent(p.binding.project_id)}/runs/${encodeURIComponent(p.binding.approval_id)}/followup/process-observations`)
      throw new Error('记录与当前运行不一致。');
    return p;
  }
  useEffect(()=>{
    const c=new AbortController();
    setPanel(null);setDraft(null);setConsent(false);setError('');setBlocked(false);
    readLab<Panel>(base,c.signal).then(p=>{if(!c.signal.aborted)setPanel(verify(p));})
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[base,expectedAttempt,revision]);
  function edit(d:Draft){setConsent(false);setDraft(d);}
  const ready=!!(panel?.can_record&&draft&&keys.every(k=>draft[k].trim())&&draft.evidence_refs.length&&consent&&!blocked);
  async function submit(){
    if(lock.current||!ready||!panel||!draft)return;
    lock.current=true;setBusy(true);setConsent(false);setError('');
    try{
      const p=verify(await writeLab<Panel>(base,{...draft,binding:panel.binding,confirm_record:true}));
      setPanel(p);setDraft(null);
    }catch(e){setError(String(e));setBlocked(true);}
    finally{lock.current=false;setBusy(false);}
  }
  return <>
    {error&&<p role="alert">{error}</p>}
    <button disabled={busy} onClick={()=>setRevision(v=>v+1)}>只读刷新记录</button>
    {!panel&&!error&&<p role="status">读取过程记录…</p>}
    {panel&&<>
      {!panel.entries.length&&<p>尚无过程异常记录。</p>}
      {panel.entries.map(e=><article key={e.record_hash}>
        <strong>{kinds[e.category]} · {e.observed}</strong><p>{e.at} · {e.operator}</p>
        <details><summary>查看记录与出处</summary>
          {keys.map(k=><p key={k}>{fields[k]}：{e[k]}</p>)}
          <p>依据：{e.evidence_refs.join('、')}</p><p>保护引用：{e.protected_refs.join('、')||'无'}</p>
          <p>运行：<code>{e.binding.attempt_id}</code> · 问题版本：<code>{e.binding.version_key}</code></p>
          <p>记录指纹：{e.record_hash}</p>{e.corrects_hash&&<p>更正前条：{e.corrects_hash}</p>}
        </details>
        {panel.can_record&&!draft&&!blocked&&e.binding.version_key===panel.binding.version_key&&
          !panel.entries.some(x=>x.corrects_hash===e.record_hash)&&
          <button onClick={()=>edit({expected:e.expected,observed:e.observed,impact:e.impact,
            disposition:e.disposition,recognition:e.recognition,category:e.category,
            evidence_refs:e.evidence_refs.filter(x=>panel.allowed_refs.includes(x)),
            protected_refs:e.protected_refs.filter(x=>panel.allowed_refs.includes(x)),corrects_hash:e.record_hash})}>追加更正</button>}
      </article>)}
      {!panel.can_record&&<p>当前绑定不允许追加。</p>}
      {panel.can_record&&!draft&&!blocked&&<button onClick={()=>edit(empty())}>新增过程记录</button>}
      {draft&&<fieldset disabled={busy||blocked}><legend>{draft.corrects_hash?'追加更正':'新增过程记录'}</legend>
        <p>运行：<code>{expectedAttempt}</code> · 问题版本：<code>{panel.binding.version_key}</code></p>
        <label>类别<select value={draft.category} onChange={e=>edit({...draft,category:e.target.value as Draft['category']})}>
          {Object.entries(kinds).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
        {keys.map(k=><label key={k}>{fields[k]}<textarea maxLength={2000} value={draft[k]} onChange={e=>edit({...draft,[k]:e.target.value})}/></label>)}
        {panel.allowed_refs.map(r=><div key={r}><label><input type="checkbox" checked={draft.evidence_refs.includes(r)}
          onChange={e=>edit({...draft,evidence_refs:checked(draft.evidence_refs,r,e.target.checked),
            protected_refs:e.target.checked?draft.protected_refs:draft.protected_refs.filter(x=>x!==r)})}/>{r}</label>
          <label><input type="checkbox" disabled={!draft.evidence_refs.includes(r)} checked={draft.protected_refs.includes(r)}
            onChange={e=>edit({...draft,protected_refs:checked(draft.protected_refs,r,e.target.checked)})}/>标记保护</label></div>)}
        <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>我已核对内容与依据，确认仅追加本地记录</label>
        <button disabled={!ready} onClick={()=>void submit()}>确认追加</button>
        <button onClick={()=>{setDraft(null);setConsent(false);}}>取消编辑</button>
      </fieldset>}
    </>}
  </>;
}
