import {useEffect,useRef,useState} from 'react';
import {readLab} from '../api/researchLab';

type Status='accepted'|'completed'|'needs_clarification'|'deferred'|'not_adopted';
const labels:Record<Status,string>={accepted:'接受，尚未完成',completed:'只读复核完成',
  needs_clarification:'待澄清',deferred:'暂缓',not_adopted:'不采纳'};
interface Target {request_hash:string;action_index:number;target_hash:string;action_key:string;
  current:boolean;action:{kind:string;target_question:string};evidence_refs:string[]}
interface Entry {record_hash:string;action_key:string;status:Status;question_resolution:string;
  note:string;remaining_question:string;at:string;operator:string;action:{target_question:string}}
interface Panel {history_hash:string;targets:Target[];entries:Entry[]}
export default function ResearchActionHistory({path,onRecorded}:{path:string;onRecorded:()=>void}) {
  const [data,setData]=useState<Panel|null>(null);const [error,setError]=useState('');
  const [selected,setSelected]=useState('');const [status,setStatus]=useState<Status>('accepted');
  const [resolution,setResolution]=useState('unresolved');const [note,setNote]=useState('');
  const [remaining,setRemaining]=useState('');const [refs,setRefs]=useState<string[]>([]);
  const [ack,setAck]=useState(false);const [busy,setBusy]=useState(false);const lock=useRef(false);
  const base=path.replace(/\/proposals$/,'/action-history');
  useEffect(()=>{const c=new AbortController();setData(null);setSelected('');setAck(false);
    readLab<Panel>(base,c.signal).then(setData).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();},[base]);
  const target=data?.targets.find(t=>t.target_hash===selected);
  const latest=target?[...data!.entries].reverse().find(e=>e.action_key===target.action_key):undefined;
  const terminal=latest?.status==='completed'||latest?.status==='not_adopted';
  async function save(){
    if(lock.current||!data||!target||!ack||terminal)return;
    lock.current=true;setBusy(true);setError('');
    try{const r=await fetch('/api/v2/research-lab/'+base,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({request_hash:target.request_hash,action_index:target.action_index,
        target_hash:target.target_hash,history_hash:data.history_hash,status,question_resolution:resolution,
        note,remaining_question:remaining,evidence_refs:refs,confirm_record:true})});
      if(!r.ok)throw new Error('记录未完成或版本已变化，请刷新核对；不会自动重试。');
      setData(await r.json());setAck(false);onRecorded();
    }catch(e){setError(String(e));setAck(false);}finally{lock.current=false;setBusy(false);}
  }
  return <section aria-label="动作处理记录"><h4>动作处理记录</h4>
    <p>处理完成不等于验证成功；不批准执行、不推进下一轮。</p>
    {error&&<p role="alert">{error}</p>}
    {!data?<p>读取动作记录…</p>:<>
      {!data.targets.length&&<p>暂无可记录的真实提案动作。</p>}
      {!!data.targets.length&&<>
        <label>选择提案动作<select value={selected} disabled={busy} onChange={e=>{
          setSelected(e.target.value);setAck(false);setRefs([]);setResolution('unresolved');setStatus('accepted');}}>
          <option value="">选择动作</option>{data.targets.map(t=><option key={t.target_hash} value={t.target_hash}
            disabled={!t.current}>{t.action.target_question}{t.current?'':'（来源或上下文已变化）'}</option>)}
        </select></label>
        {target&&<>
          {terminal?<p>此动作已有终态记录，不重复处理。</p>:<fieldset disabled={busy}>
            <label>处理状态<select value={status} onChange={e=>{setStatus(e.target.value as Status);setAck(false);setResolution('unresolved');}}>
              {Object.entries(labels).map(([v,label])=><option key={v} value={v}
                disabled={v==='completed'&&target.action.kind!=='review_evidence'}>{label}</option>)}
            </select></label>
            <label>问题结论<select value={resolution} onChange={e=>{setResolution(e.target.value);setAck(false);}}>
              <option value="unresolved">仍未解决</option><option value="insufficient_evidence">证据不足</option>
              <option value="answered_within_scope" disabled={status!=='completed'}>已在限定范围回答（非验证成功）</option>
            </select></label>
            <label>处理依据<textarea value={note} maxLength={2000} onChange={e=>{setNote(e.target.value);setAck(false);}}/></label>
            <label>剩余问题<textarea value={remaining} maxLength={2000} onChange={e=>{setRemaining(e.target.value);setAck(false);}}/></label>
            {target.evidence_refs.map(ref=><label key={ref}><input type="checkbox" checked={refs.includes(ref)}
              onChange={e=>{setRefs(old=>e.target.checked?[...old,ref]:old.filter(x=>x!==ref));setAck(false);}}/>{ref}</label>)}
            <label><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>
              确认仅记录人工处理结果，不批准或启动研究</label>
            <button disabled={!ack||!note.trim()||(status==='completed'&&!refs.length)||
              (status==='needs_clarification'&&!remaining.trim())} onClick={()=>void save()}>保存动作记录</button>
          </fieldset>}
        </>}
      </>}
      {data.entries.map(e=><article key={e.record_hash}><strong>{labels[e.status]}</strong>
        <p>{e.action.target_question}</p><p>{e.note}</p><p>问题结论：{e.question_resolution==='answered_within_scope'?
          '已在限定范围回答，非验证成功':e.question_resolution==='insufficient_evidence'?'证据不足':'仍未解决'}</p>
        {e.remaining_question&&<p>剩余问题：{e.remaining_question}</p>}<small>{e.operator} · {e.at}</small>
      </article>)}
    </>}
  </section>;
}
