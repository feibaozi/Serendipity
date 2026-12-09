import {useEffect, useRef, useState} from 'react';
import {readLab,writeLab} from '../api/researchLab';
import ResearchFinalExport,{type ExportBinding} from './ResearchFinalExport';
import ResearchExitBrief,{type Brief,frozenBrief} from './ResearchExitBrief';

type Run = {
  project_id?:string; approval_id:string; attempt_id:string|null; status:string;
  disposition:'include'|'history'; review_hash:string; [key:string]:unknown;
};
type Manifest = {
  project_id:string; manifest_hash:string; runs:Run[]; blockers:string[]; run_count:number;
  original_question?:string; epoch?:number; scope_hash?:string|null;
};
type Edit = {kind:''|'duplicate'|'outside'; reason:string};
type View = {manifest:Manifest; edits:Map<string,Edit>};
const empty:Edit = {kind:'',reason:''};
const digest = (v:unknown) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const nonempty = (v:unknown):v is string => typeof v === 'string' && v.trim().length > 0;
const object = (v:unknown):v is Record<string,unknown> => !!v && typeof v==='object' && !Array.isArray(v);
const outcomeOnly = (reason:string) =>
  /^(?:(?:仅|只)?(?:因(?:为)?)?)?(?:结果)?(?:反例|阴性(?:结果)?|不显著|无统计学意义|负结果)[。.!！\s]*$/.test(reason.trim());
const excluded = (edit?:Edit) => !!edit?.kind && nonempty(edit.reason) && !outcomeOnly(edit.reason);
const reasons = {duplicate:'重复证据',outside:'超出本次结项问题范围'};

function validate(m:Manifest, project:string) {
  if (m?.project_id !== project) throw new Error('清单与当前课题不一致。');
  if (!digest(m.manifest_hash) || !Array.isArray(m.runs) || !Array.isArray(m.blockers) ||
      !m.blockers.every(nonempty)) throw new Error('清单版本、运行列表或阻断状态无法核对。');
  const approvals = new Set<string>(), attempts = new Set<string>();
  for (const r of m.runs) {
    if (!r || (r.project_id !== undefined && r.project_id !== project) || !nonempty(r.approval_id) ||
        approvals.has(r.approval_id) || (r.attempt_id != null && (!nonempty(r.attempt_id) || attempts.has(r.attempt_id))))
      throw new Error('运行归属不符、缺少标识或存在重复记录。');
    if (!['include','history'].includes(r.disposition) || !nonempty(r.status) || !digest(r.review_hash) ||
        (r.disposition === 'include' && (!r.attempt_id || r.status !== 'succeeded')))
      throw new Error('运行状态、处置或审阅指纹无法核对。');
    for (const bound of [r.provenance,r.decision_card]) {
      if (bound!=null && (!object(bound) || bound.project_id!==project || bound.approval_id!==r.approval_id ||
          bound.attempt_id!==r.attempt_id)) throw new Error('运行来源或决策卡与清单归属不一致。');
    }
    approvals.add(r.approval_id);
    if (r.attempt_id) attempts.add(r.attempt_id);
  }
}

function reviewFields(run:Run,edit:Edit) {
  const observations=object(run.observations) ? run.observations : undefined;
  return {
    '执行回执':run.attempt_id,'运行状态':run.status,'运行审阅版本':run.review_hash,
    '证据引用':run.evidence,'指标观测引用':run.metric_observation_refs,
    '保护引用':observations?.protected_refs,'有效更正':observations?.effective_hashes,
    '异常与更正记录':observations?.entries ?? run.observations,
    '问题版本':run.question_version,'未决事项':run.unresolved_questions,'问题解决状态':run.research_problem_solved,
    '研究限制':run.limitations,'运行阻断':run.blockers,'来源':run.provenance,'研究范围':run.dataset,
    '处置':excluded(edit) ? '显式排除' : run.disposition==='history' ? '仅留过程历史' : '纳入研究证据',
    '排除类别':edit.kind ? reasons[edit.kind] : '未选择','排除理由':edit.reason || '未填写',
  };
}

const displayValue=(v:unknown) => v==null ? '未记录' : typeof v==='string' ? v : JSON.stringify(v,null,2);

function Changes({before,after}:{before:View;after:View}) {
  const a=new Map(before.manifest.runs.map(r=>[r.approval_id,r])), b=new Map(after.manifest.runs.map(r=>[r.approval_id,r]));
  const added=[...b.keys()].filter(k => !a.has(k)), removed=[...a.keys()].filter(k => !b.has(k));
  const changed=[...b.keys()].filter(k => {
    const prev=a.get(k), next=b.get(k)!;
    const left=before.edits.get(k) ?? empty, right=after.edits.get(k) ?? empty;
    return prev && (prev.review_hash!==next.review_hash || prev.attempt_id!==next.attempt_id ||
      prev.status!==next.status || prev.disposition!==next.disposition || left.kind!==right.kind || left.reason!==right.reason);
  });
  const prev=before.manifest, next=after.manifest;
  const projectChanges=[
    ['课题版本',prev.epoch,next.epoch],
    ['范围指纹',prev.scope_hash,next.scope_hash],
    ['项目阻断',[...prev.blockers].sort(),[...next.blockers].sort()],
    ['原题',prev.original_question,next.original_question],
    ['账本启动总数',prev.run_count,next.run_count],
  ].map(([label,oldValue,newValue])=>[String(label),displayValue(oldValue),displayValue(newValue)])
    .filter(([,oldValue,newValue])=>oldValue!==newValue);
  const stale=prev.manifest_hash!==next.manifest_hash || !!(projectChanges.length+added.length+removed.length+changed.length);
  return <section aria-label="审阅差异"><h5>与前一审阅视图对比</h5>
    <p>{stale ? '旧视图已失效，须重新审阅当前清单。' : '清单与本页处置无变化。'}</p>
    {projectChanges.length>0 && <div style={{overflowX:'auto'}}><table data-testid="project-manifest-changes">
      <caption>项目级差异</caption>
      <thead><tr><th scope="col">变化项</th><th scope="col">前值</th><th scope="col">后值</th></tr></thead>
      <tbody>{projectChanges.map(([label,left,right])=><tr key={label}><th scope="row">{label}</th>
        <td><pre className="rl-payload">{left}</pre></td><td><pre className="rl-payload">{right}</pre></td></tr>)}</tbody>
    </table></div>}
    {([['新增',added],['移除',removed],['变更',changed]] as const).map(([label,ids]) =>
      <p key={label}>{label}：{ids.length}{ids.length>0 && ' · '+ids.join('、')}</p>)}
    {changed.map(id=>{
      const left=reviewFields(a.get(id)!,before.edits.get(id) ?? empty);
      const right=reviewFields(b.get(id)!,after.edits.get(id) ?? empty);
      return <details key={id} data-change-approval-id={id}><summary>查看变化明细 · {id}</summary>
        <div style={{overflowX:'auto'}}><table><thead><tr><th>变化项</th><th>前值</th><th>后值</th></tr></thead>
          <tbody>{(Object.keys(left) as (keyof typeof left)[]).map(k=>{
            if (left[k]===right[k]) return null;
            const oldValue=displayValue(left[k]),newValue=displayValue(right[k]);
            return oldValue===newValue ? null : <tr key={k}><th scope="row">{k}</th>
              <td><pre className="rl-payload">{oldValue}</pre></td><td><pre className="rl-payload">{newValue}</pre></td></tr>;
          })}</tbody></table></div>
      </details>;
    })}
  </section>;
}

type Exclusion={approval_id:string;kind:Exclude<Edit['kind'],''>;reason:string};
type Binding={manifest_hash:string;exclusions:Exclusion[];preview_hash?:string};
function sameExclusions(value:unknown, expected:Exclusion[]) {
  if (!Array.isArray(value) || value.length!==expected.length) return false;
  const ids=new Map(expected.map(e=>[e.approval_id,e]));
  return value.every(e=>{
    if (!object(e) || !nonempty(e.approval_id)) return false;
    const match=ids.get(e.approval_id);
    ids.delete(e.approval_id);
    return !!match && match.kind===e.kind && match.reason===e.reason;
  });
}

function useClosure(project:string) {
  const path=`projects/${encodeURIComponent(project)}/closure-`;
  const [preview,setPreview]=useState<Binding|null>(null), [consent,setConsent]=useState(false);
  const [closed,setClosed]=useState<{receipt:Record<string,unknown>;manifest:Manifest;binding:ExportBinding;brief:Brief|null}|null>(null);
  const receipt=closed?.receipt;
  const [notice,setNotice]=useState(''), [operation,setOperation]=useState('');
  const [unknown,setUnknown]=useState(false);
  const [conflict,setConflict]=useState(false);
  const submitted=useRef<Binding|null>(null);
  const active=useRef(0), lock=useRef(''), expected=useRef<Binding|null>(null);
  useEffect(()=>()=>{active.current++;},[]);
  function invalidate() {
    if (lock.current==='confirm' || unknown || receipt) return false;
    active.current++; lock.current='';setOperation('');setPreview(null);setConsent(false);setNotice('');
    return true;
  }
  function start(kind:string) {
    lock.current=kind;setOperation(kind);setNotice('');setConsent(false);
    return ++active.current;
  }
  function finish(token:number) {
    if (active.current===token) {lock.current='';setOperation('');}
  }
  function verifyClosed(response:unknown) {
    if (!object(response) || response.project_id!==project || response.closed!==true ||
        !object(response.manifest) || !object(response.receipt)) throw new Error('冻结清单或回执归属不符。');
    const frozen=response.manifest as Manifest, r=response.receipt;
    validate(frozen,project);
    if (r.project_id!==project || !digest(r.manifest_hash) || !digest(r.preview_hash) || !digest(r.receipt_hash) ||
        typeof frozen.epoch!=='number' || !Number.isSafeInteger(frozen.epoch) || frozen.epoch<0 ||
        r.epoch!==frozen.epoch || frozen.manifest_hash!==r.manifest_hash ||
        frozen.run_count!==frozen.runs.length || !Array.isArray(r.exclusions))
      throw new Error('结项回执与课题或审阅版本不一致。');
    const ids=new Set(frozen.runs.filter(run=>run.disposition==='include').map(run=>run.approval_id));
    for (const e of r.exclusions) {
      if (!object(e) || !nonempty(e.approval_id) || !ids.delete(e.approval_id) ||
          (e.kind!=='outside' && e.kind!=='duplicate') || !nonempty(e.reason))
        throw new Error('回执排除项与冻结清单不一致。');
    }
    return {receipt:r,manifest:frozen,brief:frozenBrief(r,frozen),binding:{project,epoch:frozen.epoch,manifest_hash:frozen.manifest_hash,
      receipt_hash:r.receipt_hash as string}};
  }
  function matchesBinding(r:Record<string,unknown>, b:Binding) {
    const sameDecision=!('exit_review' in r) && r.manifest_hash===b.manifest_hash && sameExclusions(r.exclusions,b.exclusions);
    if (b.preview_hash && (r.preview_hash===b.preview_hash)!==sameDecision)
      throw new Error('回执的预览指纹与清单或排除项不一致。');
    return sameDecision;
  }
  async function generate(view:View) {
    if (lock.current || unknown || receipt) return;
    const exclusions:Exclusion[]=[];
    for (const [approval_id,e] of view.edits) {
      if (!e.kind || !excluded(e)) return;
      exclusions.push({approval_id,kind:e.kind,reason:e.reason.trim()});
    }
    exclusions.sort((a,b)=>a.approval_id.localeCompare(b.approval_id));
    const body={manifest_hash:view.manifest.manifest_hash,exclusions};
    const token=start('preview');setPreview(null);
    try {
      const r=await writeLab<unknown>(path+'preview',body);
      if (token!==active.current) return;
      if (!object(r) || r.project_id!==project || r.manifest_hash!==body.manifest_hash ||
          !digest(r.preview_hash) || !sameExclusions(r.exclusions,exclusions) ||
          typeof r.can_close!=='boolean' || !Array.isArray(r.blockers) || !r.blockers.every(nonempty))
        throw new Error('服务端预览与本次清单或排除项不一致。');
      if (!r.can_close || r.blockers.length) {setNotice('当前不能结项：'+(r.blockers.join('；') || '服务端未放行'));return;}
      setPreview({...body,preview_hash:r.preview_hash as string});
    } catch (e) {
      if (token===active.current) {
        setNotice(e instanceof Error ? e.message : '预览结果未知。');
        expected.current=body;setUnknown(true);
      }
    } finally {finish(token);}
  }
  async function confirm() {
    if (lock.current || unknown || receipt || !consent || !preview?.preview_hash) return;
    const token=start('confirm');submitted.current=preview;expected.current=preview;setPreview(null);
    try {
      const r=await writeLab<unknown>(path+'confirmation',{...preview,confirm_close:true});
      if (token!==active.current) return;
      const result=verifyClosed(r);
      if (!matchesBinding(result.receipt,preview)) throw new Error('确认回包不是本次提交的清单，请查询结项状态。');
      setClosed(result);expected.current=null;submitted.current=null;
    } catch (e) {
      if (token===active.current) {
        setUnknown(true);setNotice(e instanceof Error ? e.message : '确认结果未知。');
      }
    } finally {finish(token);}
  }
  async function status(manifest?:string) {
    if (lock.current || receipt) return;
    const token=start('status'), binding=expected.current ?? preview;setPreview(null);
    try {
      const r=await readLab<unknown>(path+'status');
      if (token!==active.current) return;
      if (!object(r) || r.project_id!==project || !('receipt' in r))
        throw new Error('状态回包归属或结构不符。');
      if (r.receipt===null) {
        if (r.closed!==false || r.manifest!==null) throw new Error('状态与结项回执不一致。');
        setNotice('未查到结项回执。继续操作须重新生成预览并人工勾选。');
      } else {
        const result=verifyClosed(r);
        if (submitted.current) {
          setConflict(!matchesBinding(result.receipt,submitted.current));
        } else if (binding ? !matchesBinding(result.receipt,binding) : manifest && result.receipt.manifest_hash!==manifest) {
          throw new Error('结项回执与当前审阅版本不一致。');
        }
        setClosed(result);
      }
      submitted.current=null;expected.current=null;setUnknown(false);
    } catch (e) {
      if (token===active.current) {
        expected.current=binding;setUnknown(true);setNotice(e instanceof Error ? e.message : '结项状态未知。');
      }
    } finally {finish(token);}
  }
  return {preview,consent,setConsent,receipt,closed,conflict,notice,operation,unknown,invalidate,generate,confirm,status,
    frozen:!!receipt || unknown || operation==='confirm'};
}

function ProjectPreview({project}:{project:string}) {
  const [view,setView]=useState<View|null>(null), [before,setBefore]=useState<View|null>(null);
  const [error,setError]=useState(''), [busy,setBusy]=useState(false);
  const request=useRef<AbortController|null>(null);
  const started=useRef(false);
  const reasonBaseline=useRef<View|null>(null);
  const closure=useClosure(project);
  useEffect(() => () => request.current?.abort(),[]);
  async function load() {
    if (!project || request.current || closure.frozen) return;
    if (!closure.invalidate()) return;
    const c=new AbortController();
    request.current=c; started.current=true; reasonBaseline.current=null; setBusy(true); setError('');
    try {
      const m=await readLab<Manifest>(`projects/${encodeURIComponent(project)}/closure-manifest`,c.signal);
      if (c.signal.aborted) return;
      validate(m,project);
      setBefore(view);
      setView({manifest:m,edits:!error && view?.manifest.manifest_hash===m.manifest_hash ? view.edits : new Map()});
    } catch (e) {
      if (!c.signal.aborted) setError(e instanceof Error ? e.message : '清单不可用');
    } finally {
      if (!c.signal.aborted) {request.current=null;setBusy(false);}
    }
  }
  function edit(id:string,next:Edit,baseline:View|null=null) {
    if (!view || busy || error || closure.frozen) return;
    if (!closure.invalidate()) return;
    const edits=new Map(view.edits);
    if (next.kind) edits.set(id,next); else edits.delete(id);
    setBefore(baseline ?? view); setView({...view,edits});
  }
  const m=view?.manifest;
  const count={include:0,history:0,exclude:0};
  if (view) for (const r of view.manifest.runs)
    count[excluded(view.edits.get(r.approval_id)) ? 'exclude' : r.disposition]++;
  const ledgerKnown=m && Number.isSafeInteger(m.run_count) && m.run_count>=0;
  const ready=!!m && !busy && !error && ledgerKnown && m.run_count===m.runs.length &&
    !m.blockers.length && !m.runs.some(r=>Array.isArray(r.blockers) && r.blockers.length>0) &&
    [...view!.edits.values()].every(excluded);
  return <details className="rl-provenance" data-testid="research-project-closure-preview"
    onToggle={e => {if (e.currentTarget.open && !started.current) void load();}}>
    <summary>全课题结项清单预览</summary>
    <button type="button" disabled={busy || !project || closure.frozen} onClick={() => void load()}>刷新全课题清单</button>
    {busy ? <p role="status">正在读取全量清单…</p> : error ? <p role="alert">{error} 当前清单不可用，须重新审阅。</p> :
      view && m && <>
        <p>课题：<code>{project}</code> · 服务端清单指纹：<code>{m.manifest_hash}</code></p>
        <p>原题：{m.original_question || '未记录'} · 课题版本：{m.epoch ?? '未知'}</p>
        <p>阅读、编辑与生成预览均不结项。未保存续谈、未确认假设和其他课题结果不纳入。</p>
        <p>账本启动总数：{ledgerKnown ? m.run_count : '未知'}；已枚举：{m.runs.length}；
          纳入研究证据：{count.include}；仅留过程历史：{count.history}；显式排除：{count.exclude}。</p>
        <p>{ledgerKnown && m.run_count===count.include+count.history+count.exclude ? '计数对账一致。' :
          '全量计数无法对账，不能证明清单完整。'}</p>
        {!!m.blockers.length && <div role="alert">服务端阻断：<ul>{m.blockers.map((b,i)=><li key={i}>{b}</li>)}</ul></div>}
        {before && <Changes before={before} after={view}/>}
        <p>反例、阴性或不显著本身不是排除理由。排除不移除原引用或解除保护。</p>
        {m.runs.map(r => {
          const id=r.approval_id,e=view.edits.get(id) || empty;
          const blocked=Array.isArray(r.blockers) && r.blockers.length>0;
          return <article key={id} data-approval-id={id}>
            <h5>批准 <code>{id}</code></h5><p>执行回执：<code>{r.attempt_id || '未记录'}</code> · 状态：{r.status}</p>
            <p>处置：{r.disposition==='history' ? '仅留过程历史' : excluded(e) ? '显式排除' : '纳入研究证据'}</p>
            <p>原处置理由：{nonempty(r.reason) ? r.reason : '未知'}</p>
            {r.disposition==='include' && <p>研究问题：{r.research_problem_solved===false ? '未宣称问题已解决' :
              r.research_problem_solved===true ? '回执标记已解决' : '状态未知'}；
              未决事项：{Array.isArray(r.unresolved_questions) ? (r.unresolved_questions.length ?
                r.unresolved_questions.map(u=>object(u) && nonempty(u.remaining_question) ? u.remaining_question : '详情未记录').join('；') :
                '未登记未决事项') : '状态未知'}</p>}
            {blocked && <p>运行阻断：{(r.blockers as string[]).join('；')}</p>}
            {r.disposition==='include' && !closure.frozen && !blocked && ledgerKnown && m.run_count===m.runs.length && <>
              <label>本页处置 <select value={e.kind} onChange={ev=>edit(id,{kind:ev.target.value as Edit['kind'],reason:''})}>
                <option value="">纳入研究证据</option>
                {Object.entries(reasons).map(([k,v])=><option key={k} value={k}>排除：{v}</option>)}
              </select></label>
              {e.kind && <label>排除理由 <textarea maxLength={2000} value={e.reason} onFocus={()=>{reasonBaseline.current=view;}}
                onBlur={()=>{reasonBaseline.current=null;}}
                onChange={ev=>edit(id,{...e,reason:ev.target.value},reasonBaseline.current)}
                placeholder={e.kind==='duplicate' ? '说明与哪项证据重复' : '说明与结项问题的范围差异'}/></label>}
              {e.kind && !excluded(e) && <p>{outcomeOnly(e.reason) ? '不能仅因结果阴性或不显著而排除，本项仍纳入。' : '尚缺具体理由，本项仍纳入。'}</p>}
            </>}
            <details><summary>审阅依据与原引用</summary>
              {r.disposition==='include' && <>
                <p>方法：{object(r.dataset) && nonempty(r.dataset.method) ? r.dataset.method : '未知'}；
                  问题版本：{object(r.question_version) && nonempty(r.question_version.version_key) ? r.question_version.version_key : '未知'}</p>
                <p>限制：{Array.isArray(r.limitations) ? r.limitations.filter(nonempty).join('；') || '无已登记条目' : '未知'}</p>
                <p>保护引用：{object(r.observations) && Array.isArray(r.observations.protected_refs) ?
                  r.observations.protected_refs.filter(nonempty).join('；') || '无已登记条目' : '未知'}</p>
              </>}
              <pre className="rl-payload">{JSON.stringify(r,null,2)}</pre>
            </details>
          </article>;
        })}
      </>}
    <section data-testid="project-closure-actions" aria-label="人工结项">
      {!closure.receipt && <>
        <button type="button" disabled={!view || !ready || !!closure.operation || closure.unknown}
          onClick={()=>{if(view && ready) void closure.generate(view);}}>生成服务端结项预览</button>
        <button type="button" disabled={!project || busy || !!closure.operation}
          onClick={()=>void closure.status(error ? undefined : m?.manifest_hash)}>查询结项状态</button>
        {closure.preview && <div>
          <p>已审清单：<code>{closure.preview.manifest_hash}</code> · 预览指纹：<code>{closure.preview.preview_hash}</code></p>
          <p>排除：{closure.preview.exclusions.length} 项</p>
          <label><input data-testid="closure-consent" type="checkbox" checked={closure.consent}
            onChange={e=>closure.setConsent(e.target.checked)}/>我已审阅此版本清单并同意结束此课题版本</label>
          <button type="button" disabled={!closure.consent || !ready || !!closure.operation}
            onClick={()=>void closure.confirm()}>确认结束此课题版本</button>
        </div>}
      </>}
      {closure.notice && <p role="status">{closure.notice}</p>}
      {closure.unknown && <p>结果待核实；仅可查询结项状态，不会自动重试。</p>}
      {closure.conflict && <p role="status" data-testid="closure-conflict">另一份清单已锁定，本次提交未生效</p>}
      {closure.closed && <><div data-testid="closure-receipt"><h5>已锁定的结项回执</h5>
        <p>课题版本：{closure.closed.manifest.epoch}</p>
        <pre className="rl-payload">{JSON.stringify(closure.closed.receipt,null,2)}</pre></div>
        <details data-testid="closure-frozen-manifest"><summary>查看已锁定清单</summary>
          <pre className="rl-payload">{JSON.stringify(closure.closed.manifest,null,2)}</pre></details>
        {closure.closed.brief
          ? <ResearchExitBrief mode="frozen" brief={closure.closed.brief} binding={closure.closed.brief.question_binding} stopped/>
          : <ResearchFinalExport key={JSON.stringify([project,closure.closed.binding.receipt_hash])} {...closure.closed.binding}/>}</>}
    </section>
  </details>;
}

export default function ResearchProjectClosurePreview({project}:{project:string}) {
  return <ProjectPreview key={project} project={project}/>;
}
