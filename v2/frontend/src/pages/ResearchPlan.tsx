import {useEffect,useRef,useState} from 'react';
import {Eye,Check} from 'lucide-react';
import {readLab,writeLab,type LabPlan,type LabPlanState,type LabRuns} from '../api/researchLab';
import ResearchRun from './ResearchRun';
import ResearchDesignDetails from './ResearchDesignDetails';

const reasons:Record<string,string>={source_missing:'计划数据来源已移除',source_changed:'来源或许可变化',research_permission_denied:'研究许可已关闭',
  capability_changed:'数据能力变化',dialogue_changed:'用户轮次或理解变化',execution_changed:'执行代码或预算变化',snapshot_changed:'快照完整性变化',method_admission_changed:'方法准入或来源登记变化',understanding_receipt_changed:'复用理解回执或交接绑定变化',role_design_changed:'团队采纳的设计或证据绑定已变化'};

export default function ResearchPlan({project,epoch,proposal,currentProposal,revision,disabled,onChanged,onBusy}: {
  project:string;epoch:number;proposal:string | null;currentProposal:boolean;revision:number;
  disabled:boolean;onChanged:()=>void;onBusy:(busy:boolean)=>void;
}) {
  const [view,setView]=useState<LabPlanState | null>(null);
  const [consent,setConsent]=useState(false);
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [runBusy,setRunBusy]=useState(false);
  const [runs,setRuns]=useState<LabRuns|null>(null);
  const lock=useRef(false);
  const path=`projects/${encodeURIComponent(project)}`;
  useEffect(()=>{
    const c=new AbortController();setLoading(true);setError('');setConsent(false);setView(null);
    readLab<LabPlanState>(`${path}/plan`,c.signal).then(setView)
      .catch(e=>{if(!c.signal.aborted)setError(String(e));})
      .finally(()=>{if(!c.signal.aborted)setLoading(false);});
    return ()=>c.abort();
  },[path,revision,epoch,proposal]);
  async function act(fn:()=>Promise<void>){
    if(lock.current)return;
    lock.current=true;setBusy(true);onBusy(true);setError('');
    try{await fn();}catch(e){setError(String(e));}
    finally{lock.current=false;setBusy(false);onBusy(false);}
  }
  async function preview(){
    if(formalPlan){
      await act(async()=>setView(await readLab<LabPlanState>(`${path}/plan`)));
      return;
    }
    if(!proposal)return;
    setConsent(false);
    await act(async()=>{
      const p=await writeLab<LabPlan>(`${path}/plan-preview`,{expected_epoch:epoch,proposal_id:proposal});
      setView({plan:p,current:true,reasons:[],approval:null});onChanged();
    });
  }
  async function confirm(){
    if(!view?.plan || !view.current || !consent)return;
    await act(async()=>{
      await writeLab(`${path}/plan-confirmations`,{expected_epoch:epoch,plan_hash:view.plan!.plan_hash,confirm:true});
      setConsent(false);onChanged();
    });
  }
  const plan=view?.plan;
  const confirmed=!!view?.approval?.is_current;
  const hasRun=runs?.items.some(r=>r.approval_id===view?.approval?.approval_id);
  const valid=view?.current && plan?.epoch===epoch && plan?.intent_proposal_id===proposal;
  const canConfirm=valid && plan?.status==='ready_for_confirmation' && !confirmed;
  const blocked=disabled || busy || loading || runBusy;
  const spec=plan?.execution_spec;
  const formalPlan=plan?.understanding_provenance?.origin==='role_team_design_v1' || spec?.method==='registered_table_program_v1';
  return <section className="rl-plan" aria-label="研究计划与人工确认">
    <h3>研究计划与人工确认</h3>
    {error && <p role="alert" className="rl-feedback">{error}</p>}
    {loading && <p role="status">读取计划…</p>}
    <button className="rl-command" disabled={blocked || (!formalPlan && (!currentProposal || !proposal || confirmed))} onClick={()=>void preview()}><Eye size={16}/>{formalPlan?'只读刷新团队计划':'预览研究计划'}</button>
    {plan && <>
      <p className={valid?'rl-feedback':'rl-warning'}>{!valid ? formalPlan?'团队计划已失效，需团队重新核证；刷新仅查看记录。':'计划已失效，需重新预览' : confirmed ? hasRun ? '计划已确认 · 已有启动记录' : runs ? '计划已确认 · 尚未启动' : '计划已确认' : plan.status==='ready_for_confirmation' ? '待人工确认' : '计划条件未满足'}</p>
      {plan.understanding_provenance?.origin==='archived_description_receipt_v1' && <dl className="rl-quote"><dt>理解来源</dt><dd>复用已验收的隔离模型回执 · 未新增调用</dd>
        <dt>交接指纹</dt><dd><code>{plan.understanding_provenance.handoff_hash}</code></dd></dl>}
      {plan.understanding_provenance && 'selection_hash' in plan.understanding_provenance && <dl className="rl-quote"><dt>理解来源</dt><dd>{plan.understanding_provenance.origin==='human_team_association_v1'?'人工确认规格后由团队审阅交接':plan.understanding_provenance.origin==='local_fixed_association_v1'?'人工选择固定放量与复权收益关联方法':'人工选择固定量比描述方法'}</dd>
        <dt>选择指纹</dt><dd><code>{plan.understanding_provenance.selection_hash}</code></dd></dl>}
      {plan.understanding_provenance?.origin==='role_team_design_v1' && <section aria-label="团队提出的研究设计">
        <h4>团队提出的研究设计</h4><ResearchDesignDetails design={plan.understanding_provenance.design}/>
      </section>}
      {!!view?.reasons.length && <ul>{view.reasons.map(r=><li key={r}>{reasons[r] || r}</li>)}</ul>}
      {spec?.method==='registered_table_program_v1'?<dl className="rl-quote">
        <dt>方法</dt><dd>角色登记的受控表程序</dd><dt>计划数据来源</dt><dd>{plan.dataset_id}</dd>
        <dt>工具及程序</dt><dd><pre>{JSON.stringify({tool:spec.tool,program:spec.program},null,2)}</pre></dd>
        <dt>实际输入映射</dt><dd><pre>{JSON.stringify(spec.inputs,null,2)}</pre></dd>
        <dt>输出表结构</dt><dd><pre>{JSON.stringify(spec.output_schema,null,2)}</pre></dd>
        <dt>执行环境</dt><dd><pre>{JSON.stringify(spec.runtime,null,2)}</pre></dd>
      </dl>:spec && <dl className="rl-quote"><dt>研究范围</dt><dd>{spec.symbols.join('、')} · {spec.calendar[0]} — {spec.calendar[spec.calendar.length-1]}</dd>
        {spec.method==='daily_metric_description_v1'?<>
          <dt>描述指标</dt><dd>当日成交量 / 此前{spec.lookback}交易日均量，不含当日；单位：倍数</dd>
          <dt>目的与时点</dt><dd>事后描述；当日成交量形成后可观察，不设收益目标或交易入场时点</dd>
        </>:<><dt>信号定义</dt><dd>前{spec.lookback}交易日算术均量，不含信号日；信号日成交量至少{spec.threshold}倍</dd>
        <dt>结果定义</dt><dd>信号日复权收盘至后{spec.horizon}交易日复权收盘收益，无基准调整</dd>
        <dt>目的与时点</dt><dd>事后关联 · 收盘后识别 · 探索性研究</dd></>}</dl>}
      <h4>固定执行预算</h4><dl className="rl-quote"><dt>时间 / 内存</dt><dd>{plan.execution_budget.seconds}秒 / {plan.execution_budget.memory_bytes/1024**3} GiB</dd>
        <dt>产物 / 线程</dt><dd>{plan.execution_budget.output_bytes/1024**2} MiB / {plan.execution_budget.threads}线程</dd>
        <dt>启动次数</dt><dd>最多{plan.execution_budget.max_attempts}次</dd>
        <dt>模型 / 外发</dt><dd>{plan.execution_budget.model_calls_allowed}模型调用 / {plan.execution_budget.external_payloads_allowed?'允许外发':'禁止外发'}</dd></dl>
      {spec?.method==='registered_table_program_v1'?<p>按冻结的表程序、输入映射及输出结构执行；未套用其他研究方法的默认参数。</p>:
      'quantile_interpolation' in plan.method_defaults?<><h4>描述计算规范</h4><dl className="rl-quote">
        <dt>样本口径</dt><dd>仅按量比自身有效性筛选，不过滤未来收益</dd><dt>分位数</dt><dd>线性插值；逐股描述，无置信区间或稳定性判断</dd></dl></>:<>
      <h4>方法默认参数</h4><dl className="rl-quote"><dt>日期块 / 重采样</dt><dd>{plan.method_defaults.block_days}日 / {plan.method_defaults.bootstrap}次</dd>
        <dt>随机种子</dt><dd>{plan.method_defaults.seed}</dd><dt>区间与缺失处理</dt><dd>共享日期移动块95%区间；不完整窗口排除，不向后补移</dd></dl>
      </>}
      {plan.method_admission && <><h4>冻结方法准入</h4><dl className="rl-quote">
        <dt>计划数据来源</dt><dd>{plan.dataset_id}</dd>
        <dt>准入</dt><dd>{plan.method_admission.ready?'结构条件满足':'结构条件未满足'}</dd>
        <dt>准入指纹</dt><dd><code>{plan.method_admission.admission_hash}</code></dd>
        <dt>来源指纹</dt><dd><code>{plan.source_hash}</code></dd>
        <dt>登记指纹</dt><dd><code>{plan.method_admission.registration_ref}</code></dd></dl></>}
      {!!plan.warnings.length && <ul className="rl-warning">{plan.warnings.map((w,i)=><li key={i}>{w.code==='unknown_historical_availability_retrospective_only'?'历史信息可得时间未知，仅用于事后研究，不代表可交易或因果结论。':w.code}</li>)}</ul>}
      {!!plan.questions.length && <ul>{plan.questions.map((q,i)=><li key={i}>{q.question}</li>)}</ul>}
      {!!plan.blockers.length && <ul className="rl-warning">{plan.blockers.map((b,i)=><li key={i}>{b.target}：{b.code}</li>)}</ul>}
      <details><summary>完整计划与指纹</summary><pre className="rl-payload">{JSON.stringify(plan,null,2)}</pre></details>
      {view?.approval && <p>批准记录：<code>{view.approval.approval_id}</code> · {view.approval.confirmed_by}{!view.approval.is_current?' · 已失效':''}</p>}
      {!confirmed && <><label className="rl-consent"><input type="checkbox" checked={consent} disabled={blocked || !canConfirm} onChange={e=>setConsent(e.target.checked)}/>我已审阅完整计划与固定预算；本次确认不启动计算</label>
        <button className="rl-command rl-primary" disabled={blocked || !canConfirm || !consent} onClick={()=>void confirm()}><Check size={16}/>确认计划（不启动）</button></>}
    </>}
    <ResearchRun project={project} plan={plan??null} revision={revision} disabled={disabled || busy || loading}
      onBusy={v=>{setRunBusy(v);onBusy(v);}} onState={setRuns}/>
  </section>;
}
