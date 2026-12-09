import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';
import ResearchScopeReview from './ResearchScopeReview';

interface Source {dataset_id:string;source_hash:string;symbols:string[];start:string;end:string}
export interface Candidate {candidate_hash:string;question:string;method_candidate:string;parent:{project_id:string;run_locator:string}}
interface SourceView extends Source {volume_unit:string;adjustment:string;available_time:string}
interface SourceChange {epoch_after:number;changed_at:string;changed_by:string;preview:{old:SourceView;new:SourceView}}
interface SourcePreview {preview_hash:string;old:SourceView;new:SourceView;old_source_drifted:boolean}

export function CandidateSourceSelector({project,epoch,current,sources,history,disabled,onBusy,onChanged}:{
  project:string;epoch:number;current:string;sources:Source[];history:SourceChange[];
  disabled:boolean;onBusy:(busy:boolean)=>void;onChanged:()=>void;
}) {
  const [selected,setSelected]=useState('');
  const [preview,setPreview]=useState<SourcePreview|null>(null);
  const [consent,setConsent]=useState(false);
  const [error,setError]=useState('');
  const lock=useRef(false);
  async function act(commit:boolean){
    if(lock.current)return;lock.current=true;onBusy(true);setError('');
    try{
      if(commit && preview){
        await writeLab(`projects/${project}/candidate-source`,{expected_epoch:epoch,
          dataset_id:preview.new.dataset_id,source_hash:preview.new.source_hash,
          preview_hash:preview.preview_hash,confirm_invalidation:true});
        setPreview(null);setSelected('');setConsent(false);onChanged();
      }else{
        setConsent(false);
        setPreview(await writeLab<SourcePreview>(`projects/${project}/candidate-source-preview`,
          {expected_epoch:epoch,dataset_id:selected}));
      }
    }catch(e){setError(String(e));}finally{lock.current=false;onBusy(false);}
  }
  return <section aria-label="候选重新选源">
    <h4>重新选择已登记来源</h4>
    <label>新来源<select aria-label="候选新来源" disabled={disabled} value={selected}
      onChange={e=>{setSelected(e.target.value);setPreview(null);setConsent(false);}}>
      <option value="">请选择</option>{sources.map(s=><option key={s.dataset_id} value={s.dataset_id}>
        {s.dataset_id}{s.dataset_id===current?'（当前）':''} · {s.start}—{s.end}</option>)}
    </select></label>
    <button disabled={disabled||!selected} onClick={()=>void act(false)}>审阅换源影响</button>
    {preview && <>
      <dl>{([['原来源',preview.old],['新来源',preview.new]] as const).map(([name,s])=><div key={name}>
        <dt>{name}</dt><dd>{s.dataset_id} · {s.symbols.join('、')} · {s.start}—{s.end}</dd>
        <dd>成交量单位：{s.volume_unit} · 复权：{s.adjustment} · 历史可得时点：{s.available_time}</dd>
      </div>)}</dl>
      {preview.old_source_drifted && <p role="alert">当前来源已偏离原绑定，原参数不能继续使用。</p>}
      <p>换源将清空当前参数和计划，旧批准不可再用；须重新补参数、预览并确认。历史报告与变更记录保留，不启动研究。</p>
      <label><input type="checkbox" checked={consent} disabled={disabled}
        onChange={e=>setConsent(e.target.checked)}/>我已审阅新旧来源并确认上述失效影响</label>
      <button disabled={disabled||!consent} onClick={()=>void act(true)}>确认换源（不启动）</button>
    </>}
    {error && <p role="alert">{error}</p>}
    <details><summary>换源记录（{history.length}）</summary>{history.map(h=><p key={h.epoch_after}>
      {h.changed_at} · {h.changed_by} · {h.preview.old.dataset_id} → {h.preview.new.dataset_id} · 版本 {h.epoch_after}
    </p>)}</details>
  </section>;
}

export function CandidateRegistration({path,requestHash,handoffHash,index,initialCandidate}:{
  path:string;requestHash:string;handoffHash:string;index:number;initialCandidate:Candidate;
}) {
  const candidate=initialCandidate;
  const [sources,setSources]=useState<Source[]>([]);
  const [selected,setSelected]=useState('');
  const [project,setProject]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);const lock=useRef(false);
  const base=path.replace(/\/followup\/proposals$/,'');
  const review={request_hash:requestHash,handoff_hash:handoffHash,action_index:index,accept_intent:true};
  useEffect(()=>{
    const c=new AbortController();
    readLab<{items:Source[]}>('candidate-sources',c.signal).then(result=>{
      if(!c.signal.aborted)setSources(result.items);
    }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[initialCandidate]);
  async function act() {
    if(lock.current)return;lock.current=true;setBusy(true);setError('');
    try {
        const source=sources.find(s=>s.dataset_id===selected);
        if(!source)throw new Error('请选择已登记数据。');
        const result=await writeLab<{project_id:string}>(base+'/candidate-registration',{
          ...review,candidate_hash:candidate.candidate_hash,dataset_id:source.dataset_id,source_hash:source.source_hash});
        setProject(result.project_id);
    }catch(e){setError(String(e));}finally{lock.current=false;setBusy(false);}
  }
  return <section aria-label="新研究候选">
    <p>已通过单步交接接受研究原意；候选尚未登记，计划未批准。</p>
    {candidate && !project && <>
      <p>{candidate.question} · {candidate.method_candidate}</p>
      <label>登记数据<select aria-label="候选登记数据" value={selected} onChange={e=>setSelected(e.target.value)} disabled={busy}>
        <option value="">请选择</option>{sources.map(s=><option key={s.dataset_id} value={s.dataset_id}>
          {s.dataset_id} · {s.symbols.join('、')} · {s.start}—{s.end}</option>)}
      </select></label>
      <button disabled={busy||!selected} onClick={()=>void act()}>登记独立候选课题</button>
    </>}
    {project && <a href={'/?tool=research-lab&project='+encodeURIComponent(project)}>补齐新课题参数</a>}
    {error && <p role="alert">{error}</p>}
  </section>;
}

export function CandidateParameters({project,epoch,onChanged}:{project:string;epoch:number;onChanged:()=>void}) {
  const [data,setData]=useState<{candidate:Candidate|null;source_hash:string;dataset_id:string;source_changes:SourceChange[];
    scope_status:{valid:boolean;binding:{scope_record_hash:string}|null;reason:string|null}}|null>(null);
  const [scopeRevision,setScopeRevision]=useState(0);
  const [sources,setSources]=useState<Source[]>([]);
  const [symbols,setSymbols]=useState<string[]>([]);
  const [window,setWindow]=useState('');
  const [threshold,setThreshold]=useState('');
  const [horizon,setHorizon]=useState('');
  const [consent,setConsent]=useState(false);
  const [busy,setBusy]=useState(false);const lock=useRef(false);
  const [error,setError]=useState('');const [notice,setNotice]=useState('');
  useEffect(()=>{
    const c=new AbortController();setData(null);setConsent(false);setNotice('');setError('');
    setWindow('');setThreshold('');setHorizon('');
    Promise.all([readLab<typeof data>(`projects/${project}/candidate`,c.signal),
      readLab<{items:Source[]}>('candidate-sources',c.signal)]).then(([d,s])=>{
      if(!c.signal.aborted){setData(d);setSources(s.items);setSymbols([]);}
    }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[project,epoch,scopeRevision]);
  if(!data?.candidate)return error?<p role="alert">{error}</p>:null;
  const description=data.candidate.method_candidate==='daily_metric_description_v1';
  const source=sources.find(s=>s.dataset_id===data.dataset_id);
  const changed=()=>{setConsent(false);setNotice('');};
  async function save(){
    if(lock.current||!data)return;lock.current=true;setBusy(true);setError('');
    try{
      await writeLab(`projects/${project}/candidate-parameters`,{expected_epoch:epoch,source_hash:data.source_hash,
        scope_record_hash:data.scope_status.binding?.scope_record_hash,
        symbols,lookback_sessions:Number(window),threshold:description?null:Number(threshold),
        horizon_sessions:description?null:Number(horizon),confirm_parameters:true});
      setConsent(false);setNotice('参数已保存，尚未预览或批准计划。');onChanged();
    }catch(e){setError(String(e));}finally{lock.current=false;setBusy(false);}
  }
  return <section aria-label="候选人工参数">
    <h3>候选人工参数</h3><p>{data.candidate.question}</p>
    <ResearchScopeReview base={`projects/${data.candidate.parent.project_id}/runs/${data.candidate.parent.run_locator}/followup/scope`}
      revision={scopeRevision} onChanged={()=>setScopeRevision(v=>v+1)}/>
    {!data.scope_status.valid&&<p role="status">当前来源尚无有效范围确认，先重新审阅范围。</p>}
    <CandidateSourceSelector key={project+':'+epoch} project={project} epoch={epoch} current={data.dataset_id}
      sources={sources} history={data.source_changes} disabled={busy} onBusy={setBusy} onChanged={onChanged}/>
    <p>{data.dataset_id} · 历史回顾 · 算术均量，不含当日</p>
    {!description && <p>放量至少指定倍数 · 收盘后观察 · 信号日复权收盘至后续交易日 · 无基准</p>}
    <fieldset disabled={busy}><legend>研究对象</legend>{source?.symbols.map(s=><label key={s}>
      <input type="checkbox" checked={symbols.includes(s)} onChange={e=>{
        setSymbols(old=>e.target.checked?[...old,s]:old.filter(v=>v!==s));changed();
      }}/>{s}</label>)}</fieldset>
    <label>均量窗口（交易日）<input type="number" min="1" max="252" value={window}
      onChange={e=>{setWindow(e.target.value);changed();}} disabled={busy}/></label>
    {!description && <>
      <label>放量倍数<input type="number" min="0.01" step="any" value={threshold}
        onChange={e=>{setThreshold(e.target.value);changed();}} disabled={busy}/></label>
      <label>后续收益窗口（交易日）<input type="number" min="1" max="252" value={horizon}
        onChange={e=>{setHorizon(e.target.value);changed();}} disabled={busy}/></label>
    </>}
    <label><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/>
      我确认上述参数及固定口径；提交将使原计划批准失效，不启动研究</label>
    <button disabled={busy||!data.scope_status.valid||!consent||!symbols.length||!window||(!description&&(!threshold||!horizon))}
      onClick={()=>void save()}>保存人工参数（不批准）</button>
    {notice && <p role="status">{notice}</p>}{error&&<p role="alert">{error}</p>}
  </section>;
}
