import {useEffect, useRef, useState} from 'react';
import {Plus, Send, ShieldCheck, Ban, Save, Eye} from 'lucide-react';
import ResearchPlan from './ResearchPlan';
import ResearchTeamReview from './ResearchTeamReview';
import ResearchProjectClosurePreview from './ResearchProjectClosurePreview';
import {CandidateParameters} from './ResearchCandidate';
import ResearchChainPanel from './ResearchChainPanel';
import {readLab, writeLab, type LabDataset, type LabDialogue, type LabPreview, type LabProject,
  type LabSlot, type ReplyTarget, type LabIntentAlignment} from '../api/researchLab';

const targets: Array<[ReplyTarget,string]> = [['population','研究对象'],['signal','信号定义'],['outcome','结果定义'],
  ['decision_time','研究时点'],['metric','描述指标'],['narrative.purpose','研究目的'],['narrative.requested_mode','研究模式']];
const names: Record<string,string> = {association:'关联研究',description:'描述研究',prediction:'预测研究',trading:'交易研究',
  causal:'因果研究',unresolved:'待明确',retrospective:'历史回顾',historical_prediction:'历史预测',after_close:'收盘后'};
const statuses: Record<string,string> = {returned:'已收到理解',rejected:'回答未通过校验',unknown:'结果待核实'};
const money = (v:number | null) => v===null ? '未知' : `¥${(v/1000000).toFixed(6)}`;
function slotText(slot:LabSlot):string {
  const v=slot.value;
  if(v===null)return '待明确';
  if(typeof v==='string')return names[v] || v;
  if(Array.isArray(v))return v.join('、');
  if(v.kind==='volume_metric')return `此前${v.lookback_sessions}日${v.baseline_stat==='mean'?'均量':'中位量'} · ${v.exclude_current?'不含当日':'含当日'}`;
  if(v.kind==='volume_ratio')return `${v.lookback_sessions}日${v.baseline_stat==='mean'?'均量':'中位量'} · ${v.exclude_current?'不含当日':'含当日'} · ${v.comparison==='greater_or_equal'?'至少':v.comparison==='greater'?'大于':v.comparison==='less'?'小于':'等于'}${v.threshold}倍`;
  if(v.kind==='price_return')return `${v.horizon_sessions}个交易日收益 · ${v.price_basis==='adjusted_close'?'复权收盘价':v.price_basis==='raw_close'?'原始收盘价':'开盘价'} · ${v.anchor==='signal_close'?'信号日收盘':v.anchor==='next_open'?'次日开盘':'前日收盘'}起算${v.benchmark ? ` · 基准 ${v.benchmark}` : ''}`;
  return typeof v.description==='string' ? v.description : JSON.stringify(v);
}

export default function ResearchDialogue({projects,revision,onChanged}: {
  projects:LabProject[]; revision:number; onChanged:()=>void;
}) {
  const [datasets,setDatasets]=useState<LabDataset[] | null>(null);
  const [datasetId,setDatasetId]=useState('');
  const [projectId,setProjectId]=useState(new URLSearchParams(location.search).get('project')||'');
  const [session,setSession]=useState<LabDialogue | null>(null);
  const [original,setOriginal]=useState('');
  const [answer,setAnswer]=useState('');
  const [replyTargets,setReplyTargets]=useState<ReplyTarget[]>([]);
  const [preview,setPreview]=useState<LabPreview | null>(null);
  const [grant,setGrant]=useState<{id:string;key:string;sent:boolean} | null>(null);
  const [external,setExternal]=useState(false);
  const [cost,setCost]=useState(false);
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(false);
  const [planBusy,setPlanBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [alignment,setAlignment]=useState<LabIntentAlignment|null>(null);
  const [minimumDelivery,setMinimumDelivery]=useState('');
  const locked=useRef(false);
  const mounted=useRef(true);
  const blocked=busy || loading || planBusy;
  const path=`projects/${encodeURIComponent(projectId)}`;
  const data=datasets?.find(d=>d.dataset_id===(session?.dataset_id || datasetId));

  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  useEffect(()=>{
    const c=new AbortController();
    readLab<{items:LabDataset[]}>('datasets',c.signal).then(d=>{
      setDatasets(d.items);
    }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[revision]);
  useEffect(()=>{
    if(!projectId){setSession(null);return;}
    const c=new AbortController();setLoading(true);setError('');
    readLab<LabDialogue>(`projects/${encodeURIComponent(projectId)}`,c.signal).then(s=>{
      setSession(s);
      setPreview(old=>old && old.epoch===s.epoch ? old : null);
    }).catch(e=>{if(!c.signal.aborted)setError(String(e));}).finally(()=>{if(!c.signal.aborted)setLoading(false);});
    return ()=>c.abort();
  },[projectId,revision]);
  useEffect(()=>{
    setAlignment(null);
    if(!session || session.project_id!==projectId || !session.proposal?.is_current)return;
    const c=new AbortController();
    readLab<LabIntentAlignment>(`${path}/intent-alignment`,c.signal).then(setAlignment)
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[projectId,revision,session?.epoch,session?.proposal?.proposal_id,session?.proposal?.is_current]);
  useEffect(()=>{
    setMinimumDelivery(session?.project_id===projectId ? session.proposal?.understanding.minimum_delivery || '' : '');
  },[projectId,session?.epoch,session?.proposal?.proposal_id,session?.proposal?.understanding.minimum_delivery]);

  function clearPreview(){setPreview(null);setExternal(false);setCost(false);}
  function selectProject(id:string){
    const url=new URL(location.href);
    url.searchParams.delete('asset');
    url.searchParams.set('project',id);
    history.replaceState(history.state,'',url);
    setProjectId(id);
  }
  async function act(fn:()=>Promise<void>){
    if(locked.current)return;
    locked.current=true;setBusy(true);setError('');setNotice('');
    try{await fn();}catch(e){if(mounted.current)setError(String(e));}
    finally{locked.current=false;if(mounted.current)setBusy(false);}
  }
  function choose(id:string){
    if(locked.current || grant)return;
    if(!id)setDatasetId('');
    selectProject(id);setSession(null);setAnswer('');setReplyTargets([]);clearPreview();setError('');setNotice('');
  }
  async function create(){
    await act(async()=>{
      const body: {original_text:string;dataset_id?:string}={original_text:original};
      if(datasetId)body.dataset_id=datasetId;
      const r=await writeLab<{project_id:string}>('projects',body);
      selectProject(r.project_id);setOriginal('');clearPreview();onChanged();
    });
  }
  async function supplement(){
    if(!session)return;
    await act(async()=>{
      await writeLab(`${path}/answers`,{expected_epoch:session.epoch,text:answer,targets:replyTargets});
      clearPreview();setAnswer('');setReplyTargets([]);setNotice('补充已保存；尚未发送模型。');onChanged();
    });
  }
  async function confirmIntent(){
    if(!session || !alignment?.proposal || !minimumDelivery.trim())return;
    const proposed=alignment.proposal;
    await act(async()=>{
      await writeLab(`${path}/intent-confirmations`,{expected_epoch:session.epoch,
        proposal_id:proposed.proposal_id,proposal_hash:proposed.proposal_hash,
        minimum_delivery:minimumDelivery,confirm_intent:true});
      setAlignment(await readLab<LabIntentAlignment>(`${path}/intent-alignment`));
      setNotice('研究理解与最低交付已确认。');onChanged();
    });
  }
  async function quote(){
    if(!session)return;
    clearPreview();
    await act(async()=>{setPreview(await writeLab<LabPreview>(`${path}/understanding-preview`,{expected_epoch:session.epoch}));});
  }
  async function authorize(){
    if(!preview || !external || !cost)return;
    await act(async()=>{
      const r=await writeLab<{grant_id:string}>(`${path}/understanding-grants`,{expected_epoch:preview.epoch,
        preview_hash:preview.preview_hash,confirm_external:true,confirm_cost:true});
      setGrant({id:r.grant_id,key:crypto.randomUUID().replace(/-/g,''),sent:false});
      setNotice('本次授权已登记；尚未发送模型。');
    });
  }
  async function send(){
    if(!session || !grant || grant.sent)return;
    const pending=grant;
    await act(async()=>{
      setGrant({...pending,sent:true});
      const r=await writeLab<{status:string}>(`${path}/understanding`,{expected_epoch:session.epoch,grant_id:pending.id,request_key:pending.key});
      setGrant(null);clearPreview();setNotice(statuses[r.status] || r.status);onChanged();
    });
  }
  async function revoke(){
    if(!grant)return;
    await act(async()=>{
      await writeLab(`${path}/understanding-grants/${encodeURIComponent(grant.id)}/revoke`,{});
      setGrant(null);clearPreview();setNotice('本次授权已撤销');
    });
  }
  const proposal=session?.proposal;
  const currentAlignment=alignment?.project_id===projectId && alignment.epoch===session?.epoch
    && alignment.proposal?.proposal_id===proposal?.proposal_id && proposal?.is_current ? alignment : null;
  const understanding=proposal?.understanding;
  const descriptive=!!understanding && 'metric' in understanding;
  const fields:Array<[ReplyTarget,string,LabSlot]>=!understanding?[]:'metric' in understanding?
    [['population','研究对象',understanding.population],['metric','描述指标',understanding.metric]]:
    [['population','研究对象',understanding.population],['signal','信号定义',understanding.signal],
      ['outcome','结果定义',understanding.outcome],['decision_time','研究时点',understanding.decision_time]];
  const replyOptions=targets.filter(([key])=>descriptive?!['signal','outcome','decision_time'].includes(key):key!=='metric');
  return <div className="rl-dialogue-layout">
    <aside className="rl-topics" aria-label="课题列表">
      <button className="rl-command" disabled={blocked || !!grant} onClick={()=>choose('')}><Plus size={16}/>新建课题</button>
      {projects.length ? projects.map(p=><button className="rl-topic" key={p.project_id} aria-pressed={projectId===p.project_id}
        disabled={blocked || !!grant} onClick={()=>choose(p.project_id)}><strong>{p.original_text}</strong><span>版本 {p.epoch}{p.status==='proposal_ready'?' · 待审阅':''}</span></button>) : <p className="rl-empty">暂无研究课题</p>}
    </aside>
    <section className="rl-conversation" aria-label="课题对话">
      {error && <p className="rl-feedback" role="alert">{error}</p>}
      {notice && <p className="rl-feedback" role="status">{notice}</p>}
      {!projectId ? <form className="rl-create" onSubmit={e=>{e.preventDefault();void create();}}>
        <h2>新建研究课题</h2>
        <label>研究数据（可选）<select aria-label="研究数据" value={datasetId} disabled={blocked || datasets===null} onChange={e=>setDatasetId(e.target.value)}>
          <option value="">由团队查找数据</option>{datasets?.map(d=><option key={d.dataset_id} value={d.dataset_id} disabled={!d.research_allowed}>{d.dataset_id}{d.research_allowed?'':' · 不允许研究'}</option>)}
        </select></label>
        {datasets?.length===0 && <p className="rl-empty">暂无已登记数据，可以先提出研究问题。</p>}
        {data && <dl className="rl-data-summary"><dt>覆盖</dt><dd>{data.symbols.join('、')} · {data.calendar[0]} — {data.calendar[data.calendar.length-1]}</dd>
          <dt>研究 / 外发许可</dt><dd>{data.research_allowed?'允许':'不允许'} / {data.external_allowed?'允许':'不允许'}</dd></dl>}
        <label>研究想法<textarea aria-label="研究想法" rows={5} maxLength={12000} value={original} disabled={blocked} onChange={e=>setOriginal(e.target.value)}/></label>
        <button className="rl-command rl-primary" disabled={blocked || !original.trim() || (!!datasetId && !data?.research_allowed)} type="submit"><Plus size={16}/>创建课题</button>
      </form> : loading && !session ? <p role="status" className="rl-message">加载课题…</p> : session && <>
        <div className="rl-conversation-title"><h2>课题对话</h2><span>版本 {session.epoch}</span></div>
        <div className="rl-turn"><h3>研究想法</h3><p>{session.original_text}</p></div>
        {session.answers.map((text,i)=><div className="rl-turn" key={i}><h3>补充 {i+1}</h3><p>{text}</p></div>)}
        {understanding && <section className={`rl-understanding${proposal?.is_current?'':' rl-stale'}`}>
          <h3>{proposal?.origin==='human_candidate_parameters_v1'?'人工参数确认':proposal?.origin==='local_fixed_description_v1'||proposal?.origin==='local_fixed_association_v1'?'人工选择固定方法':'模型理解'} · 未批准</h3>{!proposal?.is_current && <p className="rl-warning">历史理解 · 非当前轮次</p>}
          <p>{understanding.narrative.question}</p>
          <dl className="rl-bindings"><dt>研究目的</dt><dd>{names[understanding.narrative.purpose] || understanding.narrative.purpose}</dd>
            <dt>研究模式</dt><dd>{names[understanding.narrative.requested_mode] || understanding.narrative.requested_mode}</dd>
            {fields.map(([key,label,slot])=><div className="rl-binding" key={key}>
              <dt>{label}</dt><dd>{slotText(slot)}<small>{slot.origin==='suggested'?'模型建议':slot.origin==='unresolved'?'待明确':'引用用户定义'}</small>
                {!!slot.evidence.length && <details><summary>原话依据</summary>{slot.evidence.map((e,i)=><blockquote key={i}>{e.quote}</blockquote>)}</details>}</dd>
            </div>)}
          </dl>
          {!!understanding.narrative.mechanism_hypothesis && <p>机制假设：{understanding.narrative.mechanism_hypothesis}</p>}
          {!!understanding.narrative.alternative_explanations?.length && <ul>{understanding.narrative.alternative_explanations.map((t,i)=><li key={i}>{t}</li>)}</ul>}
          {!!understanding.issues.length && <div className="rl-questions"><h4>需澄清的问题</h4><ul>{understanding.issues.map((q,i)=><li key={i}>{q.question}</li>)}</ul></div>}
        </section>}
        {understanding && proposal?.is_current && <section className="rl-intent-confirmation" aria-label="意图确认">
          <h3>确认理解与交付</h3>
          {currentAlignment?.confirmed && currentAlignment.confirmation ? <>
            <p role="status">当前理解已确认</p><p>{currentAlignment.confirmation.minimum_delivery}</p>
          </> : <>
            <label>本次最低交付<textarea aria-label="本次最低交付" rows={3} maxLength={12000}
              value={minimumDelivery} disabled={blocked} onChange={e=>setMinimumDelivery(e.target.value)}/></label>
            <p>请核对上方研究理解，可编辑建议或补充希望收到的具体成果。</p>
            <button className="rl-command" disabled={blocked || !!grant || !currentAlignment?.proposal || !minimumDelivery.trim()}
              onClick={()=>void confirmIntent()}>确认理解与交付</button>
          </>}
        </section>}
        {session.project_id===projectId && <ResearchTeamReview key={'team:'+projectId} project={projectId} revision={revision} onChanged={onChanged}/>}
        <ResearchChainPanel key={'chain:'+projectId} project={projectId} epoch={session.epoch} onChanged={onChanged}/>
        <CandidateParameters key={'candidate:'+projectId} project={projectId} epoch={session.epoch} onChanged={onChanged}/>
        <ResearchPlan key={'plan:'+projectId} project={projectId} epoch={session.epoch} proposal={proposal?.proposal_id || null}
          currentProposal={!!proposal?.is_current} revision={revision} disabled={busy || loading || !!grant || !!answer.trim()}
          onChanged={onChanged} onBusy={setPlanBusy}/>
        <ResearchProjectClosurePreview key={'closure:'+projectId} project={projectId}/>
        <form className="rl-supplement" onSubmit={e=>{e.preventDefault();void supplement();}}>
          <p>这里补充课题理解，保存后更新课题版本，不会自动接回当前团队工单。回应团队问题或补料，请使用团队审阅区的对应入口。</p>
          <label>补充内容<textarea aria-label="补充内容" rows={3} maxLength={12000} value={answer} disabled={blocked || !!grant} onChange={e=>setAnswer(e.target.value)}/></label>
          <fieldset disabled={blocked || !!grant}><legend>本次补充涉及</legend><div className="rl-checks">{replyOptions.map(([id,label])=><label key={id}>
            <input type="checkbox" checked={replyTargets.includes(id)} onChange={e=>setReplyTargets(old=>e.target.checked?[...old,id]:old.filter(t=>t!==id))}/>{label}</label>)}</div></fieldset>
          <button className="rl-command" type="submit" disabled={blocked || !!grant || !answer.trim() || !replyTargets.length}><Save size={16}/>保存补充</button>
        </form>
        <section className="rl-authorization" aria-label="外发与费用授权">
          <h3>外发与费用授权</h3>
          {!grant && <button className="rl-command" disabled={blocked || !!answer.trim()} onClick={()=>void quote()}><Eye size={16}/>预览本次外发</button>}
          {preview && <>
            <dl className="rl-quote"><dt>模型</dt><dd>{preview.model==='deepseek-flash'?'DeepSeek Flash':preview.model}</dd>
              <dt>渠道</dt><dd>{preview.endpoint}</dd><dt>思考模式</dt><dd>{preview.mode.type==='enabled'?'开启':preview.mode.type==='disabled'?'关闭':'按渠道配置'}</dd>
              <dt>调用与有效期</dt><dd>最多 {preview.max_calls} 次 · {preview.ttl_seconds/60} 分钟</dd>
              <dt>Token预留</dt><dd>{preview.reserved_tokens.toLocaleString()} · 输出上限 {preview.output_tokens.toLocaleString()}</dd>
              <dt>费用预留</dt><dd>{money(preview.reserved_cost_micros)} {preview.currency} <small>配置估算，非账单</small></dd></dl>
            <details><summary>准确外发材料</summary><pre className="rl-payload">{JSON.stringify(preview.external_payload,null,2)}</pre></details>
            <details><summary>版本指纹</summary><dl className="rl-quote">{(['preview_hash','packet_hash','route_hash','prompt_hash'] as const).map(key=><div className="rl-binding" key={key}><dt>{key}</dt><dd><code>{preview[key]}</code></dd></div>)}</dl></details>
            {!preview.authorization_available && <p className="rl-warning">数据许可、价格或渠道条件不满足，本次不能授权。</p>}
            {!grant && <><label className="rl-consent"><input type="checkbox" checked={external} disabled={blocked || !preview.authorization_available} onChange={e=>setExternal(e.target.checked)}/>我同意将预览材料发送至上述渠道</label>
              <label className="rl-consent"><input type="checkbox" checked={cost} disabled={blocked || !preview.authorization_available} onChange={e=>setCost(e.target.checked)}/>我同意本次费用预留，且明白这不是研究计划批准</label>
              <button className="rl-command" disabled={blocked || !external || !cost || !preview.authorization_available} onClick={()=>void authorize()}><ShieldCheck size={16}/>授权本次外发与费用</button></>}
          </>}
          {grant && <div className="rl-granted"><p>{grant.sent?'本次请求已提交，结果待核实；不会自动重发。':'已登记单次许可，尚未发送。'}</p>
            <button className="rl-command rl-primary" disabled={blocked || grant.sent} onClick={()=>void send()}><Send size={16}/>发送理解请求</button>
            <button className="rl-command" disabled={blocked} onClick={()=>void revoke()}><Ban size={16}/>撤销本次授权</button></div>}
        </section>
        {!!session.receipts.length && <section className="rl-receipts"><h3>请求回执 <small>最近100条</small></h3>{session.receipts.map(r=><article key={`${r.grant_id}-${r.request_key}`}>
          <strong>{statuses[r.status] || r.status}</strong><span>{r.model || '模型未确认'}</span>
          <span>{r.usage ? `${r.usage.prompt_tokens.toLocaleString()} 输入 / ${r.usage.completion_tokens.toLocaleString()} 输出 token`:'用量未知，预留未自动释放'}</span>
          <span>配置估算 {money(r.cost_micros)} · 非账单</span>{r.error_type && <span>校验/运输状态：{r.error_type}</span>}
          {r.budget_breach && <p className="rl-warning">用量超过预留，本许可已失效。</p>}</article>)}</section>}
      </>}
    </section>
  </div>;
}
