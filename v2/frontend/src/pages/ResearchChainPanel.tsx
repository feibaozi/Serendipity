import {useEffect,useRef,useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';

type Usage={model_calls:number;tokens:number;cost_micros:number;compute_attempts:number;rounds:number};
type Limits={ [K in keyof Usage]: K extends 'compute_attempts' ? number : number|null };
const limitLabel=(value:number|null,money=false)=>value===null?'仅观测':money?(value/1e6).toFixed(6):value;
interface Chain {
  state:string;effective_state:string;reason:string|null;state_hash:string;
  team_authorization?:string;
  limits:Limits;usage:Usage & {unknown:boolean;compute_start_records:number};
  expires_at:number;resume_blockers:string[];
  history:Array<{action:string;reason?:string;detail?:string;resolution?:string;at:number;operator:string}>;
}
interface Status {scope_hash:string;chain:Chain|null;membership_required?:boolean;parent_chain_id?:string|null;
  membership_review?:{confirmed_by:string;confirmed_at:number}|null}
interface JoinPreview {chain_id:string;candidate_hash:string;preview_hash:string;question:string;parent_project_id:string;
  dataset_id:string;source_hash:string;expires_at:number;limits:Limits;usage:Usage}
const reasons:Record<string,string>={user_stop:'用户停止',data_missing:'资料不足',goal_answered:'目标已回答',
  no_progress:'没有新增进展',unknown_consumption:'消耗尚未核清',expired:'已到期',
  budget_exhausted:'额度不足',scope_changed:'研究范围已变',budget_breach:'消耗超出预留',
  new_review_required:'需要新的专项审阅',not_stopped:'尚未停止'};

export default function ResearchChainPanel({project,epoch,onChanged}:{project:string;epoch:number;onChanged?:()=>void}) {
  const [status,setStatus]=useState<Status|null>(null);
  const [fields,setFields]=useState({model_calls:'',tokens:'',cost:'',compute_attempts:'',rounds:'',minutes:''});
  const [observed,setObserved]=useState(false);
  const [consent,setConsent]=useState(false);const [reason,setReason]=useState('user_stop');
  const [detail,setDetail]=useState('');const [resumeConsent,setResumeConsent]=useState(false);
  const [error,setError]=useState('');const [busy,setBusy]=useState(false);const lock=useRef(false);
  const [refresh,setRefresh]=useState(0);
  const [joinPreview,setJoinPreview]=useState<JoinPreview|null>(null);const [joinConsent,setJoinConsent]=useState(false);
  const path=`projects/${project}/chain`;
  useEffect(()=>{
    const controller=new AbortController();setStatus(null);setError('');setConsent(false);setResumeConsent(false);setDetail('');setObserved(false);
    setJoinPreview(null);setJoinConsent(false);
    readLab<Status>(path,controller.signal).then(setStatus).catch(e=>{
      if(!controller.signal.aborted)setError(String(e));
    });
    return ()=>controller.abort();
  },[path,epoch,refresh]);
  async function join(commit:boolean){
    if(lock.current||!status?.parent_chain_id)return;lock.current=true;setBusy(true);setError('');
    try{
      if(commit&&joinPreview){
        setStatus(await writeLab<Status>(path+'/membership',{chain_id:joinPreview.chain_id,
          candidate_hash:joinPreview.candidate_hash,preview_hash:joinPreview.preview_hash,confirm_join:true}));
        setJoinPreview(null);setJoinConsent(false);onChanged?.();
      }else{
        setJoinConsent(false);
        setJoinPreview(await writeLab<JoinPreview>(path+'/membership-preview',{chain_id:status.parent_chain_id}));
      }
    }catch(e){setError(String(e));}finally{lock.current=false;setBusy(false);}
  }
  async function operate(operation:'create'|'stop'|'resume'){
    if(lock.current||!status)return;lock.current=true;setBusy(true);setError('');
    try{
      const body=operation==='create'?{
        scope_hash:status.scope_hash,limits:{model_calls:observed?null:Number(fields.model_calls),tokens:observed?null:Number(fields.tokens),
          cost_micros:observed?null:Math.round(Number(fields.cost)*1e6),compute_attempts:Number(fields.compute_attempts),rounds:observed?null:Number(fields.rounds)},
        ttl_seconds:Number(fields.minutes)*60,confirm_limits:true
      }:operation==='stop'?{state_hash:status.chain!.state_hash,reason,detail,confirm_stop:true}:
        {state_hash:status.chain!.state_hash,resolution:detail,confirm_resume:true};
      setStatus(await writeLab<Status>(path+(operation==='create'?'':'/'+operation),body));
      setConsent(false);setResumeConsent(false);setDetail('');
    }catch(e){setError(String(e));}finally{lock.current=false;setBusy(false);}
  }
  const chain=status?.chain;
  return <section aria-label="研究链累计预算">
    <h3>研究链累计预算</h3>
    <p>本区管理研究链及用量。团队模型调用按任务授权执行；正式计算须批准具体计划并明确启动。</p>
    <button disabled={busy} onClick={()=>setRefresh(v=>v+1)}>只读刷新研究链</button>
    {error&&<p role="alert">{error}</p>}
    {!status?<p role="status">读取研究链…</p>:status.membership_required?<>
      <p>该候选须明确加入父研究链 {status.parent_chain_id}，不能另建额度。</p>
      <button disabled={busy} onClick={()=>void join(false)}>审阅加入父链</button>
      {joinPreview&&<>
        <p>{joinPreview.question} · 父课题：{joinPreview.parent_project_id}</p>
        <p>登记来源：{joinPreview.dataset_id} · 截止：{new Date(joinPreview.expires_at*1000).toLocaleString()}</p>
        <dl><dt>模型次数（占用/总量）</dt><dd>{joinPreview.usage.model_calls} / {limitLabel(joinPreview.limits.model_calls)}</dd>
          <dt>费用估价/预留（元）</dt><dd>{(joinPreview.usage.cost_micros/1e6).toFixed(6)} / {limitLabel(joinPreview.limits.cost_micros,true)}</dd>
          <dt>Token（占用/总量）</dt><dd>{joinPreview.usage.tokens} / {limitLabel(joinPreview.limits.tokens)}</dd>
          <dt>计算名额（占用/总量）</dt><dd>{joinPreview.usage.compute_attempts} / {joinPreview.limits.compute_attempts}</dd>
          <dt>轮数（占用/总量）</dt><dd>{joinPreview.usage.rounds} / {limitLabel(joinPreview.limits.rounds)}</dd></dl>
        <p>加入不清零额度、不续期；不继承父批准，先前计划须重新预览确认。不会发送模型或启动研究。</p>
        <label><input type="checkbox" disabled={busy} checked={joinConsent}
          onChange={e=>setJoinConsent(e.target.checked)}/>我已审阅候选、来源及父链剩余额度，确认加入</label>
        <button disabled={busy||!joinConsent} onClick={()=>void join(true)}>确认加入父链（不批准）</button>
      </>}
    </>:!chain?<>
      <p>尚未登记研究链额度。</p>
      <label><input type="checkbox" disabled={busy} checked={observed}
        onChange={e=>{setObserved(e.target.checked);setConsent(false);}}/>团队 DeepSeek 用量仅观测</label>
      <fieldset disabled={busy}><legend>{observed?'团队用量观测与初始登记':'整轮上限'}</legend>
        {([
          ['model_calls','模型调用次数','1'],['tokens','累计Token','1'],['cost','费用上限（元）','0.000001'],
          ['compute_attempts','计算预留名额','1'],['rounds','最多轮数','1'],['minutes','有效分钟','1'],
        ] as const).filter(([key])=>!observed||key==='compute_attempts'||key==='minutes').map(([key,label,step])=><label key={key}>{observed&&key==='compute_attempts'?'初始计算预留（留档）':label}<input type="number" min={key==='minutes'?1:0}
          step={step} value={fields[key]} onChange={e=>{
            setFields(old=>({...old,[key]:e.target.value}));setConsent(false);
          }}/></label>)}
      </fieldset>
      <label><input type="checkbox" disabled={busy} checked={consent} onChange={e=>setConsent(e.target.checked)}/>
        {observed?'我确认团队用量观测、初始计算预留和有效期。计算须批准具体计划并明确启动。':'我确认本课题整轮上限与期限；每次外发和计算仍须单独授权'}</label>
      <button disabled={busy||!consent||(observed?[fields.compute_attempts,fields.minutes]:Object.values(fields)).some(v=>v==='')} onClick={()=>void operate('create')}>
        登记整轮额度（不启动）</button>
    </>:<>
      {status.membership_review&&<p>成员已确认：{status.membership_review.confirmed_by} ·
        {new Date(status.membership_review.confirmed_at*1000).toLocaleString()} · 不授予计划批准</p>}
      <p>状态：{chain.effective_state} {chain.reason?'· '+(reasons[chain.reason]||chain.reason):''}</p>
      <p>到期：{new Date(chain.expires_at*1000).toLocaleString()}</p>
      <table><thead><tr><th>额度</th><th>已用或占用</th><th>{chain.team_authorization?'约束或历史登记':'整轮上限'}</th></tr></thead><tbody>
        {([['model_calls','模型次数'],['tokens','Token'],['cost_micros','费用估价/预留（元）'],
          ['compute_attempts','计算预留'],['rounds','轮数']] as const).map(([key,label])=><tr key={key}>
          <th>{key==='compute_attempts'&&chain.team_authorization?'计算预留 / 启动':label}</th><td>{key==='compute_attempts'&&chain.team_authorization?
            `${chain.usage.compute_attempts} 次预留 / ${chain.usage.compute_start_records} 次启动`:key==='cost_micros'?(chain.usage[key]/1e6).toFixed(6):chain.usage[key]}</td>
          <td>{key==='compute_attempts'&&chain.team_authorization?<>按具体计划批准并明确启动；初始预留 {chain.limits.compute_attempts}（留档）</>:limitLabel(chain.limits[key],key==='cost_micros')}</td></tr>)}
      </tbody></table>
      <p>计算启动回执：{chain.usage.compute_start_records} · {chain.usage.unknown?
        (chain.team_authorization?'部分模型用量未知':'存在未知消耗，保留预留，不可恢复'):'无待核清消耗'} · 服务商账单未核实</p>
      {chain.effective_state==='active'?<>
        <label>停止原因<select disabled={busy} value={reason} onChange={e=>{setReason(e.target.value);setConsent(false);}}>
          {['user_stop','data_missing','goal_answered','no_progress'].map(r=><option key={r} value={r}>{reasons[r]}</option>)}
        </select></label>
        <label>停止说明<textarea disabled={busy} maxLength={1000} value={detail} onChange={e=>{setDetail(e.target.value);setConsent(false);}}/></label>
        <label><input type="checkbox" disabled={busy} checked={consent} onChange={e=>setConsent(e.target.checked)}/>
          我确认停止后不再接纳新动作，不代表研究假设失败</label>
        <button disabled={busy||!consent||!detail.trim()} onClick={()=>void operate('stop')}>停止研究链</button>
      </>:<>
        {!!chain.resume_blockers.length&&<p>恢复阻断：{chain.resume_blockers.map(r=>reasons[r]||r).join('、')}</p>}
        <label>恢复说明<textarea disabled={busy||!!chain.resume_blockers.length} maxLength={1000}
          value={detail} onChange={e=>{setDetail(e.target.value);setResumeConsent(false);}}/></label>
        <label><input type="checkbox" disabled={busy||!!chain.resume_blockers.length} checked={resumeConsent}
          onChange={e=>setResumeConsent(e.target.checked)}/>我确认按原剩余额度恢复，不清零、不续期、不重试</label>
        <button disabled={busy||!!chain.resume_blockers.length||!resumeConsent||!detail.trim()}
          onClick={()=>void operate('resume')}>恢复研究链（不执行）</button>
      </>}
      <details><summary>停止与恢复记录（{chain.history.length}）</summary>{chain.history.map((h,i)=><p key={i}>
        {new Date(h.at*1000).toLocaleString()} · {h.operator} · {h.action} · {h.reason?reasons[h.reason]||h.reason:''} {h.detail||h.resolution}
      </p>)}</details>
    </>}
  </section>;
}
