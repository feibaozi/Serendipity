import {useEffect,useRef,useState} from 'react';
import {Check,Eye} from 'lucide-react';
import {readLab,writeLab} from '../api/researchLab';

type Fields={symbols:string[];signal:{lookback_sessions:number;threshold:number;exclude_current:boolean;comparison:string};
  outcome:{anchor:string;price_basis:string;horizon_sessions:number}};
type Status={project_id:string;epoch:number;fields:Fields|null;available:boolean;selection_hash:string|null};
type Draft={project_id:string;epoch:number;draft_hash:string;selection:Fields;dataset_id:string;admission_hash:string};
const hash=(s:unknown)=>typeof s==='string' && /^[0-9a-f]{64}$/.test(s);
const valid=(f:Fields|null|undefined)=>f && Array.isArray(f.symbols) && f.symbols.length>0 &&
  f.symbols.every(s=>typeof s==='string' && s.length>0) &&
  f.signal?.comparison==='greater_or_equal' && f.signal.exclude_current===true &&
  Number.isInteger(f.signal.lookback_sessions) && Number.isFinite(f.signal.threshold) &&
  f.outcome?.anchor==='signal_close' && f.outcome.price_basis==='adjusted_close' &&
  Number.isInteger(f.outcome.horizon_sessions);

export default function ResearchAssociationSelection({project,revision,onChanged,disabled}:{
  project:string;revision:number;onChanged:()=>void;disabled:boolean
}){
  const path=`projects/${encodeURIComponent(project)}/team-review/association-selection`;
  const [state,setState]=useState<Status|null>(null),[draft,setDraft]=useState<Draft|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const request=useRef<AbortController|null>(null),posting=useRef(false);
  useEffect(()=>{
    const c=new AbortController();
    request.current=c;posting.current=false;
    setState(null);setDraft(null);setBusy(false);setError('');
    readLab<Status>(path,c.signal).then(v=>{
      if(!c.signal.aborted && v.project_id===project && v.available && valid(v.fields))setState(v);
    }).catch(()=>{});
    return ()=>c.abort();
  },[path,project,revision]);
  const fields=draft?.selection ?? state?.fields;
  async function submit(confirm:boolean){
    if(!fields || !state || disabled || posting.current || (confirm && !draft))return;
    const c=request.current;
    const prior=draft;
    posting.current=true;setBusy(true);setError('');
    if(confirm)setDraft(null);
    try{
      const body={fields,...(prior && confirm?{expected_draft:prior.draft_hash,confirm_selection:true}:{})};
      const v=await writeLab<Draft & {selection_hash?:string}>(path+(confirm?'/confirm':'/draft'),body);
      if(c?.signal.aborted)return;
      if(v.project_id!==project || v.epoch!==state.epoch || !hash(v.draft_hash) || !hash(v.admission_hash) ||
        !valid(v.selection) || typeof v.dataset_id!=='string' ||
        (confirm && (v.draft_hash!==prior?.draft_hash || !hash(v.selection_hash))))throw Error();
      if(confirm){setState({...state,selection_hash:v.selection_hash!});onChanged();}
      else setDraft(v);
    }catch{
      if(!c?.signal.aborted)setError('无法核对当前确认。请刷新后重新审阅；没有自动提交。');
    }finally{if(!c?.signal.aborted){posting.current=false;setBusy(false);}}
  }
  if(!fields)return null;
  return <section aria-label="关联法研究规格">
    <h4>关联法研究规格</h4>
    <dl className="rl-bindings"><dt>范围</dt><dd>{fields.symbols.join('、')} · 标的 × 交易日</dd>
      <dt>事件</dt><dd>成交量至少为此前 {fields.signal.lookback_sessions} 日均量的 {fields.signal.threshold} 倍，不含当日</dd>
      <dt>结果窗</dt><dd>信号日复权收盘到后第 {fields.outcome.horizon_sessions} 个交易日复权收盘</dd>
      <dt>最低交付</dt><dd>有效事件日与有效非事件日的平均收益差（百分点）；仅事后对照</dd>
      {draft && <><dt>数据编号</dt><dd>{draft.dataset_id}</dd>
        <dt>方法准入</dt><dd><code>{draft.admission_hash}</code></dd></>}
    </dl>
    {state?.selection_hash ? <p role="status">规格已确认；未批准计算。</p> : draft ?
      <button type="button" className="rl-command" disabled={busy||disabled} onClick={()=>void submit(true)}><Check size={16}/>确认此研究规格</button> :
      <button type="button" className="rl-command" disabled={busy||disabled} onClick={()=>void submit(false)}><Eye size={16}/>预览规格确认</button>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
