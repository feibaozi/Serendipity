import {useEffect,useRef,useState} from 'react';
import {readLab} from '../api/researchLab';
import {CandidateRegistration,type Candidate} from './ResearchCandidate';
import ResearchScopeReview from './ResearchScopeReview';
import ResearchDecisionCard,{type DecisionCard} from './ResearchDecisionCard';
import ResearchProcessObservations from './ResearchProcessObservations';

interface Option {target_hash:string;action_index:number;request_hash:string;handoff_hash:string;
  action:{kind:string;target_question:string}}
interface HandoffRecord {record_hash:string;decision_hash:string;target:Option;candidate_preview:Candidate|null;
  destination:{kind:string;project_id:string;question?:string};at:string;operator:string}
interface Panel {preview:{decision_hash:string};options:Option[];scope_status:{valid:boolean};handoffs:Array<{record:HandoffRecord;current:boolean}>}
const kinds:Record<string,string>={existing_result:'已有证据阅读',manual_dialogue:'人工澄清',candidate_review:'候选审阅'};

export default function ResearchStepHandoff({path,revision,onEvidence,attempt}:{path:string;revision:number;onEvidence:()=>void;attempt:string}) {
  const [data,setData]=useState<Panel|null>(null);const [selected,setSelected]=useState('');
  const [ack,setAck]=useState(false);const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);const lock=useRef(false);
  const [scopeRevision,setScopeRevision]=useState(0);
  const [open,setOpen]=useState(false);
  const [requested,setRequested]=useState(false);
  const [cardRevision,setCardRevision]=useState(0);
  const [card,setCard]=useState<DecisionCard|null>(null);
  const [cardError,setCardError]=useState('');
  const base=path.replace(/\/proposals$/,'/step-handoffs');
  useEffect(()=>{
    setCard(null);setCardError('');
    if(!requested)return;
    const c=new AbortController();
    readLab<DecisionCard>(base.replace(/step-handoffs$/,'decision-card'),c.signal).then(v=>{
      if(c.signal.aborted)return;
      if(base!==`projects/${encodeURIComponent(v.project_id)}/runs/${encodeURIComponent(v.approval_id)}/followup/step-handoffs`)
        throw new Error('决策卡与当前运行不一致。');
      setCard(v);
    }).catch(e=>{if(!c.signal.aborted)setCardError(String(e));});
    return ()=>c.abort();
  },[base,requested,revision,scopeRevision,cardRevision]);
  const cardMatches=!!card&&card.question_version.state!=='stale'&&card.handoff_decision_hash===data?.preview.decision_hash;
  const canSubmit=!requested||(cardMatches&&!!card?.actions.some(a=>a.target_hash===selected&&a.can_handoff));
  useEffect(()=>{const c=new AbortController();setData(null);setSelected('');setAck(false);setError('');
    readLab<Panel>(base,c.signal).then(d=>{if(!c.signal.aborted)setData(d);})
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});return ()=>c.abort();},[base,revision,scopeRevision]);
  async function submit(){
    if(lock.current||!data||!selected||!ack||!canSubmit)return;
    lock.current=true;setBusy(true);setError('');
    try{const response=await fetch('/api/v2/research-lab/'+base,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({decision_hash:data.preview.decision_hash,target_hash:selected,confirm_handoff:true})});
      if(!response.ok)throw new Error('交接未确认或预览已变化，请刷新重新审阅；不会自动重试。');
      setData(await response.json());setAck(false);setCard(null);setCardRevision(v=>v+1);
    }catch(e){setError(String(e));setAck(false);setCard(null);setCardRevision(v=>v+1);}finally{lock.current=false;setBusy(false);}
  }
  const chosen=data?.handoffs.some(h=>h.record.decision_hash===data.preview.decision_hash);
  return <section aria-label="单步交接"><h4>单步交接</h4>
    <button aria-expanded={open} onClick={()=>{setRequested(true);setOpen(v=>!v);setAck(false);
      if(!open&&requested){setCard(null);setScopeRevision(v=>v+1);}}}>查看决策卡</button>
    {open&&(cardError?<p role="alert">{cardError}</p>:!card?<p role="status">读取决策卡…</p>:<>
      <ResearchDecisionCard card={card}/>
      {data&&!cardMatches&&<p role="alert">问题或范围绑定已变化，请重新审阅。</p>}
    </>)}
    <ResearchScopeReview base={base.replace(/\/step-handoffs$/,'/scope')} revision={revision} onChanged={()=>setScopeRevision(v=>v+1)}/>
    <ResearchProcessObservations key={base} base={base.replace(/step-handoffs$/,'process-observations')} expectedAttempt={attempt}/>
    <p>只交接一个动作，不代表动作完成，不批准、不续轮、不启动。</p>
    {error&&<p role="alert">{error}</p>}
    {!data?<p>读取交接状态…</p>:<>
      {!data.options.length&&<p>当前没有可交接动作，不制造下一步。</p>}
      {!data.scope_status.valid&&<p>研究范围尚未确认或已变化；确认范围不等于批准研究。</p>}
      {!!data.options.length&&!chosen&&<>
        <label>选择本次动作<select value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);setAck(false);}}>
          <option value="">请选择一个动作</option>{data.options.map(o=><option key={o.target_hash} value={o.target_hash}>
            {o.action.target_question}</option>)}
        </select></label>
        <label><input type="checkbox" checked={ack} disabled={busy} onChange={e=>setAck(e.target.checked)}/>
          我已审阅并接受所选动作原意，仅确认交接，不登记候选或批准执行</label>
        <button disabled={busy||!selected||!ack||!canSubmit} onClick={()=>void submit()}>确认单步交接</button>
      </>}
      {data.handoffs.map(({record:r,current})=><article key={r.record_hash}>
        <strong>{kinds[r.destination.kind]} · {current?'当前交接':'历史交接，须重新审阅'}</strong>
        <p>{r.target.action.target_question}</p><p>{r.operator} · {r.at}</p>
        {current&&r.destination.kind==='existing_result'&&<button onClick={onEvidence}>打开已有结构化结果</button>}
        {current&&r.destination.kind==='manual_dialogue'&&<>
          <p>{r.destination.question}</p>
          <a href={'/?tool=research-lab&project='+encodeURIComponent(r.destination.project_id)}>进入原课题人工澄清</a>
        </>}
        {current&&r.destination.kind==='candidate_review'&&r.candidate_preview&&
          <CandidateRegistration key={r.record_hash} path={path} requestHash={r.target.request_hash}
            handoffHash={r.target.handoff_hash} index={r.target.action_index} initialCandidate={r.candidate_preview}/>}
      </article>)}
    </>}
  </section>;
}
