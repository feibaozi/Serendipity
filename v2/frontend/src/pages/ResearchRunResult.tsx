import {useEffect,useState} from 'react';
import {ExternalLink,X} from 'lucide-react';
import {labRunArtifactUrl,readLab,type LabRunResult,type LabFollowup} from '../api/researchLab';
import ResearchProposalPanel from './ResearchProposalPanel';
import ResearchRoundReading from './ResearchRoundReading';
import ResearchTeamResultReview from './ResearchTeamResultReview';
import ResearchDescriptionEvidence from './ResearchDescriptionEvidence';
import ResearchEvidenceConversation from './ResearchEvidenceConversation';
import ResearchClosurePreview from './ResearchClosurePreview';
import type {Preview} from './ResearchRoundPreview';
import ResearchResultDialogue from './ResearchResultDialogue';

const conclusions:Record<string,string>={no_stable_pattern:'未发现稳定规律',supporting_evidence:'存在探索性支持证据',insufficient_conditions:'研究条件不足',descriptive_result:'量比分布描述完成'};
const nextSteps:Record<LabFollowup['decision'],string>={
  review_existing_evidence:'继续复核已有证据', ask_user:'待用户澄清',
  stop_no_proposals:'本轮停止：无需追加动作', stop_no_eligible_actions:'本轮停止：没有可推进的动作',
};
const blockers:Record<string,string>={
  user_input_required:'需要用户补充或确认范围', evidence_view_unavailable:'现有产物没有这项证据',
  duplicate_action:'已复核或重复提出', method_not_supported:'方法尚不支持',
  new_plan_required:'需新计划', no_compute_budget:'本轮无计算额度',
};

// Mounted only for the selected, verified run and the active reading tab.
function RoundReadingRequest({detail,onResult,onFollowup}:{detail:LabRunResult;onResult:()=>void;onFollowup:()=>void}) {
  const {project_id,approval_id}=detail.provenance;
  const [preview,setPreview]=useState<Preview|null>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    const c=new AbortController();
    readLab<Preview>(`projects/${encodeURIComponent(project_id)}/runs/${encodeURIComponent(approval_id)}/followup/round-preview`,c.signal)
      .then(d=>{if(!c.signal.aborted)setPreview(d);})
      .catch(()=>{if(!c.signal.aborted)setFailed(true);});
    return ()=>c.abort();
  },[project_id,approval_id]);
  return <ResearchRoundReading detail={detail} preview={preview} failed={failed}>
    <ResearchDescriptionEvidence detail={detail}/>
    <ResearchEvidenceConversation detail={detail} onResult={onResult} onFollowup={onFollowup}/>
    <ResearchClosurePreview detail={detail}/>
  </ResearchRoundReading>;
}

function Followup({path,attempt,onEvidence}:{path:string;attempt:string;onEvidence:()=>void}) {
  const [data,setData]=useState<LabFollowup|null>(null);
  const [error,setError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    readLab<LabFollowup>(path,controller.signal).then(result=>{
      if(controller.signal.aborted)return;
      if(result.attempt_id!==attempt)throw new Error('建议与当前执行回执不一致。');
      setData(result);
    }).catch(e=>{if(!controller.signal.aborted)setError(String(e));});
    return ()=>controller.abort();
  },[path,attempt]);
  return <div role="tabpanel" aria-label="本次运行下一步" className="rl-provenance">
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">读取下一步建议…</p> : <>
      <h4>{nextSteps[data.decision]}</h4>
      {data.actions.map((item,i)=><div key={i}>
        {data.selected_index===i && <strong>本轮建议</strong>}
        <p>{item.proposal.target_question}</p>
        <p>{item.proposal.reason}</p>
        <p>{item.proposal.decision_use}</p>
        <dl>{[
          ['可提出', item.can_propose?'是':'否'],
          ['可执行', item.can_execute?'是，仅复核已有证据':'否'],
          ['已获准执行', item.authorized_to_execute?'是':'否'],
        ].map(([label,value])=><div className="rl-binding" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        {item.blockers.length>0 && <p>{item.blockers.map(code=>blockers[code] ?? code).join('、')}</p>}
      </div>)}
      {data.evidence_refs.length>0 && <p>证据见结构化结果：{data.evidence_refs.map(ref=><code key={ref}>{ref} </code>)}</p>}
      <p>计算额度：{data.compute_attempt_budget} 次 · 外发{data.external_payloads_allowed?'开启':'关闭'}</p>
    </>}
    <ResearchProposalPanel path={path+'/proposals'} attempt={attempt} onEvidence={onEvidence}/>
  </div>;
}

export default function ResearchRunResult({project,approval,onClose}: {
  project:string;approval:string;onClose:()=>void;
}) {
  const [loaded,setDetail]=useState<LabRunResult|null>(null);
  const detail=loaded?.provenance.project_id===project && loaded.provenance.approval_id===approval ? loaded : null;
  const [error,setError]=useState('');
  const [tab,setTab]=useState('report');
  useEffect(()=>{
    const c=new AbortController();setDetail(null);setError('');setTab('report');
    readLab<LabRunResult>(`projects/${encodeURIComponent(project)}/runs/${encodeURIComponent(approval)}/result`,c.signal)
      .then(d=>{
        if(c.signal.aborted)return;
        if(d.provenance?.project_id!==project || d.provenance.approval_id!==approval)
          throw new Error('结果与当前课题或批准不一致。');
        setDetail(d);
      }).catch(e=>{if(!c.signal.aborted)setError(String(e));});
    return ()=>c.abort();
  },[project,approval]);
  const p=detail?.provenance;
  const tableResult=detail?.bundle.schema_version==='registered_table_bundle_v1';
  const finding=detail?.bundle.schema_version==='research_result_bundle_v1'?detail.bundle.findings[0]:undefined;
  return <section className="rl-live-result" aria-label="本次运行结果">
    <div className="rl-run-title"><h3>本次运行结果</h3><div className="rl-result-actions">
      {detail && <a className="rl-command" href={labRunArtifactUrl(project,approval,'report.html')} target="_blank" rel="noreferrer" title="独立打开本次原报告" aria-label="独立打开本次原报告"><ExternalLink size={16}/></a>}
      <button className="rl-command" onClick={onClose} title="关闭本次结果" aria-label="关闭本次结果"><X size={16}/></button>
    </div></div>
    {error ? <p className="rl-feedback" role="alert">{error}</p> : !detail || !p ? <p role="status">读取已保存结果…</p> : <>
      <p className="rl-result-identity">执行回执 <code>{p.attempt_id}</code></p>
      <div className="rl-summary"><strong>{detail.bundle.schema_version==='registered_table_bundle_v1'?'受控表程序执行完成':conclusions[detail.bundle.conclusion_type] || detail.bundle.conclusion_type}</strong>
        <span>{detail.bundle.schema_version==='registered_table_bundle_v1'?`${detail.bundle.output.rows} 行输出表`:
          `${detail.bundle.schema_version==='research_description_bundle_v1'?detail.bundle.observation_count:detail.bundle.sample_count} 个有效股票日`}</span>
        {finding?.value!=null && <span>等权差异 {finding.value>0?'+':''}{finding.value.toFixed(4)} 个百分点</span>}
      </div>
      <p>{detail.bundle.summary}</p>
      <div className="rl-tabs" role="tablist" aria-label="本次运行结果内容">
        <button role="tab" aria-selected={tab==='report'} onClick={()=>setTab('report')}>研究报告</button>
        <button role="tab" aria-selected={tab==='result'} onClick={()=>setTab('result')}>结构化结果</button>
        <button role="tab" aria-selected={tab==='source'} onClick={()=>setTab('source')}>来源链</button>
        <button role="tab" aria-selected={tab==='followup'} onClick={()=>setTab('followup')}>下一步</button>
        <button role="tab" aria-selected={tab==='reading'} onClick={()=>setTab('reading')}>本轮审阅</button>
        <button role="tab" aria-selected={tab==='team'} onClick={()=>setTab('team')}>团队复核</button>
        <button role="tab" aria-selected={tab==='dialogue'} onClick={()=>setTab('dialogue')}>解释对话</button>
      </div>
      {tab==='report' ? <iframe className="rl-report" title="本次运行原报告" sandbox="" src={labRunArtifactUrl(project,approval,'report.html')}/> :
        tab==='dialogue' ? <ResearchResultDialogue key={JSON.stringify([project,approval,p.attempt_id,p.plan_hash])} detail={detail} onAuthorization={()=>setTab('team')}/> :
        tab==='team' ? <ResearchTeamResultReview key={JSON.stringify([project,approval,p.attempt_id,p.plan_hash])}
          project={project} approval={approval} attempt={p.attempt_id} plan={p.plan_hash} detail={detail}/> :
        tab==='reading' && tableResult ? <section role="tabpanel" aria-label="本轮审阅"><p>本次表程序的研究判断以团队复核及负责人实审为准；执行成功不代表原研究问题已解决或用户已结项。</p><ResearchTeamResultReview
          project={project} approval={approval} attempt={p.attempt_id} plan={p.plan_hash} detail={detail}/></section> :
        tab==='reading' ? <RoundReadingRequest key={JSON.stringify([project,approval,p.attempt_id,p.plan_hash,p.source_hash,p.snapshot_sha256])}
          detail={detail} onResult={()=>setTab('result')} onFollowup={()=>setTab('followup')}/> :
        tab==='result' ? <div role="tabpanel" aria-label="本次结构化结果">
          {detail.table_preview && <section aria-label="真实输出表预览"><h4>真实输出表预览</h4>
            <p>共 {detail.table_preview.total_rows} 行 · 展示 {detail.table_preview.shown_rows} 行{detail.table_preview.truncated?'（仅预览截取，实际计算结果未截断）':''}</p>
            <div style={{overflowX:'auto'}}><table><thead><tr>{detail.table_preview.columns.map(column=><th key={column.name}>{column.name}<small> · {column.type}</small></th>)}</tr></thead>
              <tbody>{detail.table_preview.rows.map((row,index)=><tr key={index}>{detail.table_preview!.columns.map(column=><td key={column.name}>{row[column.name]===null?'空值':typeof row[column.name]==='object'?JSON.stringify(row[column.name]):String(row[column.name])}</td>)}</tr>)}</tbody></table></div>
            <a href={labRunArtifactUrl(project,approval,'result_table.parquet')} download>下载完整结果表（Parquet）</a>
          </section>}
          <h4>计算结果</h4><pre className="rl-payload">{JSON.stringify(detail.result,null,2)}</pre>
          <h4>结构化报告</h4><pre className="rl-payload">{JSON.stringify(detail.bundle,null,2)}</pre>
        </div> : tab==='followup' && tableResult ? <p role="tabpanel">可在课题对话继续提问；本表未自动形成后续研究行动或结项决定。团队意见见“团队复核”。</p> :
        tab==='followup' ? <Followup key={p.attempt_id} attempt={p.attempt_id} onEvidence={()=>setTab('result')}
          path={`projects/${encodeURIComponent(project)}/runs/${encodeURIComponent(approval)}/followup`}/> :
        <div className="rl-provenance" role="tabpanel" aria-label="本次运行来源链">
          <dl>{[
            ['课题ID',p.project_id],['批准ID',p.approval_id],['计划指纹',p.plan_hash],['执行回执',p.attempt_id],
            ['执行指纹',p.fingerprint],['来源指纹',p.source_hash],['原理解来源指纹',p.analysis_source_hash],
            ['数据能力指纹',p.capability_ref],['快照SHA-256',p.snapshot_sha256],['执行代码指纹',p.execution_code_ref],
            ['报告代码SHA-256',p.reporting_sha256],['研究范围',detail.dataset.method==='registered_table_program_v1'?`登记来源 ${detail.dataset.dataset_id}`:`${detail.dataset.symbols.join('、')} · ${detail.dataset.start} — ${detail.dataset.end}`],
            ['方法',detail.dataset.method==='registered_table_program_v1'?`受控表程序 · 工具版本 ${detail.dataset.tool_version} · 程序 ${detail.dataset.program_hash}`:
              detail.dataset.method==='daily_metric_description_v1'?`量比分布描述 · 此前${detail.dataset.lookback}日均量（不含当日） · 单位：倍数`:
              `${detail.dataset.method} · ${detail.dataset.lookback}日均量 / ${detail.dataset.threshold}倍 / 后${detail.dataset.horizon}日收益`],
            ['执行预算',`${p.execution_budget.seconds}秒 / ${p.execution_budget.memory_bytes/1024**3}GiB / ${p.execution_budget.output_bytes/1024**2}MiB / ${p.execution_budget.threads}线程 / 最多${p.execution_budget.max_attempts}次`],
          ].map(([label,value])=><div className="rl-binding" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
          {detail.dataset.method==='registered_table_program_v1' && <><h4>实际输入与执行环境</h4><pre>{JSON.stringify({source:detail.dataset.source,inputs:detail.dataset.inputs,runtime:detail.dataset.runtime},null,2)}</pre></>}
          <h4>输入SHA-256</h4><ul>{Object.entries(p.inputs).map(([name,hash])=><li key={name}><span>{name}</span><code>{hash}</code></li>)}</ul>
          <h4>产物SHA-256</h4><ul>{Object.entries(p.artifacts).map(([name,hash])=><li key={name}><span>{name}</span><code>{hash}</code></li>)}</ul>
          <h4>研究限制</h4><ul className="rl-limitations">{detail.bundle.limitations.map((text,i)=><li key={i}>{text}</li>)}</ul>
          {tableResult && detail.bundle.limitations.length===0 && <p>执行产物未记录研究局限，不能据此认定没有局限；以团队复核为准。</p>}
        </div>}
    </>}
  </section>;
}
