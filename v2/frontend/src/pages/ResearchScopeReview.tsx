import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';

type Range={minimum:number;maximum:number};
type Target={target_hash:string;question:string;question_hash:string;kind:string;method_id:string|null};
type Source={dataset_id:string;source_hash:string;symbols:string[];start:string;end:string};
interface Form {targets:Target[];sources:Source[];original_dataset_id:string;valid:boolean;
  review:{record_hash:string;preview:Preview}|null;budget:{chain_id:string|null;limits:{rounds:number|null};state:string}}
interface Preview {preview_hash:string;scope:{symbols:string[];tools:string[];methods:Array<{method_id:string;parameters:Record<string,Range>}>};
  binding:{dataset_id:string;source_hash:string};round_number:number}

export default function ResearchScopeReview({base,revision,onChanged}:{base:string;revision:number;onChanged:()=>void}) {
  const [data,setData]=useState<Form|null>(null);const [target,setTarget]=useState('');
  const [source,setSource]=useState('');const [symbols,setSymbols]=useState<string[]>([]);
  const [round,setRound]=useState('1');const [ranges,setRanges]=useState<Record<string,[string,string]>>({});
  const [preview,setPreview]=useState<Preview|null>(null);const [ack,setAck]=useState(false);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const lock=useRef(false);const [reload,setReload]=useState(0);
  useEffect(()=>{const c=new AbortController();setData(null);setPreview(null);setAck(false);setTarget('');setSource('');setSymbols([]);setRanges({});setRound('1');setError('');
    readLab<Form>(base+'/form',c.signal).then(d=>{if(!c.signal.aborted)setData(d);})
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});return ()=>c.abort();},[base,revision,reload]);
  const selected=data?.targets.find(t=>t.target_hash===target);
  const dataset=data?.sources.find(s=>s.dataset_id===source);
  const parameters=selected?.kind==='new_experiment'?(selected.method_id==='daily_metric_description_v1'?
    ['lookback_sessions']:['lookback_sessions','threshold','horizon_sessions']):[];
  const labels:Record<string,string>={lookback_sessions:'均量窗口',threshold:'放量倍数',horizon_sessions:'收益窗口'};
  const invalidate=()=>{setPreview(null);setAck(false);setNotice('');};
  async function act(confirm:boolean){
    if(lock.current||!data||!selected||!dataset)return;
    lock.current=true;setBusy(true);setError('');
    try{
      const p:Record<string,Range>={};
      for(const key of parameters){const r=ranges[key];if(!r||!r[0]||!r[1])throw new Error('请填写完整参数范围。');
        p[key]={minimum:Number(r[0]),maximum:Number(r[1])};}
      const request={target_hash:target,dataset_id:source,round_number:Number(round),scope:{
        question_hash:selected.question_hash,source_hash:dataset.source_hash,symbols,
        tools:[selected.kind==='new_experiment'?'prepare_plan':selected.kind==='clarify'?'ask_user':'read_evidence'],
        methods:parameters.length?[{method_id:selected.method_id,parameters:p}]:[]}};
      if(confirm){
        if(!preview||!ack)return;
        await writeLab(base+'/confirm',{...request,preview_hash:preview.preview_hash,
          previous_record_hash:data.review?.record_hash??null,confirm_scope:true});
        invalidate();setNotice('范围已确认，计划尚未批准，研究未启动。');setReload(v=>v+1);onChanged();
      }else{setAck(false);setPreview(await writeLab<Preview>(base+'/preview',request));}
    }catch(e){setError(String(e));setPreview(null);setAck(false);}finally{lock.current=false;setBusy(false);}
  }
  return <section aria-label="研究范围审阅"><h4>研究范围审阅</h4>
    {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {!data?<p>读取范围目录…</p>:<>
      <p>{data.valid?'当前范围已确认':'尚无有效范围确认'} · 链状态：{data.budget.state}</p>
      {data.review&&<details><summary>已保存范围{data.valid?'':'（已失效）'}</summary>
        <p>{data.review.preview.binding.dataset_id} · 第{data.review.preview.round_number}轮 · {data.review.preview.scope.symbols.join('、')}</p>
        {data.review.preview.scope.methods.map(m=><div key={m.method_id}>{m.method_id}
          {Object.entries(m.parameters).map(([k,v])=><p key={k}>{labels[k]}：{v.minimum}—{v.maximum}</p>)}</div>)}
      </details>}
      {!data.targets.length?<p>没有当前有效提案，不创建研究范围。</p>:<fieldset disabled={busy||!data.budget.chain_id}>
        <label>范围目标<select value={target} onChange={e=>{setTarget(e.target.value);setSource('');setSymbols([]);setRanges({});invalidate();}}>
          <option value="">请选择提案</option>{data.targets.map(t=><option key={t.target_hash} value={t.target_hash}>{t.question}</option>)}
        </select></label>
        <label>范围数据<select value={source} onChange={e=>{setSource(e.target.value);setSymbols([]);invalidate();}}>
          <option value="">请选择已登记数据</option>{data.sources.filter(s=>selected?.kind==='new_experiment'||s.dataset_id===data.original_dataset_id)
            .map(s=><option key={s.dataset_id} value={s.dataset_id}>{s.dataset_id} · {s.start}—{s.end}</option>)}
        </select></label>
        {dataset&&<fieldset><legend>研究总体</legend>{dataset.symbols.map(s=><label key={s}>
          <input type="checkbox" checked={symbols.includes(s)} onChange={e=>{setSymbols(v=>e.target.checked?[...v,s]:v.filter(x=>x!==s));invalidate();}}/>{s}
        </label>)}</fieldset>}
        <label>明确轮次<input type="number" min="1" max={data.budget.limits.rounds??undefined} value={round} onChange={e=>{setRound(e.target.value);invalidate();}}/></label>
        {parameters.map(key=><fieldset key={key}><legend>{labels[key]}允许范围</legend>
          {(['下限','上限'] as const).map((label,i)=><label key={label}>{labels[key]+label}<input type="number" step="any"
            value={ranges[key]?.[i]??''} onChange={e=>{const value=e.target.value;setRanges(v=>{const pair:[string,string]=[...(v[key]??['',''])];pair[i]=value;return {...v,[key]:pair};});invalidate();}}/></label>)}
        </fieldset>)}
        <button disabled={!target||!source||!symbols.length||!round} onClick={()=>void act(false)}>预览研究范围</button>
        {preview&&<>
          <dl><dt>数据指纹</dt><dd>{preview.binding.source_hash}</dd><dt>总体</dt><dd>{preview.scope.symbols.join('、')}</dd>
            <dt>轮次</dt><dd>{preview.round_number}</dd><dt>允许工具</dt><dd>{preview.scope.tools.join('、')}</dd></dl>
          {preview.scope.methods.map(m=><div key={m.method_id}>{m.method_id}{Object.entries(m.parameters).map(([k,v])=><p key={k}>{labels[k]}：{v.minimum}—{v.maximum}</p>)}</div>)}
          <label><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>我已审阅研究范围；不批准计划、不启动计算</label>
          <button disabled={!ack} onClick={()=>void act(true)}>确认研究范围</button>
        </>}
      </fieldset>}
    </>}
  </section>;
}
