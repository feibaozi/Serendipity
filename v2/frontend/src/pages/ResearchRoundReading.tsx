import type {ReactNode} from 'react';
import type {LabRunResult} from '../api/researchLab';
import type {Preview} from './ResearchRoundPreview';

const decisions:Record<string,string>={stop_no_pending_actions:'无待处理动作',wait_for_user:'待用户澄清或审阅',
  blocked:'当前动作受阻',wait_for_new_plan:'等待新计划',read_existing_evidence:'可继续复核已有证据'};

const statuses:Record<string,string>={completed:'已完成',accepted:'已接受，尚未完成',not_adopted:'未采纳',deferred:'已暂缓',unreviewed:'未审阅'};
export default function ResearchRoundReading({detail,preview,failed,children}:{detail:LabRunResult;preview:Preview|null;failed:boolean;children?:ReactNode}) {
  const {dataset,result,provenance:p}=detail;
  if(dataset.method==='registered_table_program_v1')return null;
  return <section role="tabpanel" aria-label="本轮审阅" className="rl-provenance">
    <h4>已验真证据</h4>
    <p>{dataset.symbols.join('、')} · {dataset.start} 至 {dataset.end} · {dataset.calendar_count} 个交易日</p>
    {dataset.method==='daily_metric_description_v1'?<>
      <p>日频量比描述 · 回看 {dataset.lookback} 个交易日 · {result.unit==='multiple'?'单位：倍':'单位未记录'}</p>
      <p>有效股票日：{String(result.observation_count??'未记录')} · 扩样阶段：未记录</p>
      <details><summary>逐股覆盖与证据引用</summary><pre>{JSON.stringify(result.coverage,null,2)??'未记录'}</pre>
        {detail.metric_observation_refs?.map(r=><p key={r.name}>{r.name} · {r.artifact_name} · <code>{r.artifact_sha256}</code></p>)}</details>
    </>:<p>该方法的计算口径见原报告。</p>}
    {children}
    <details><summary>证据版本</summary>{[p.attempt_id,p.plan_hash,p.source_hash,p.snapshot_sha256].map((x,i)=>
      <p key={i}>{['运行','计划','来源','快照'][i]}：<code>{x}</code></p>)}</details>
    <h4>当前轮次建议</h4>
    {failed?<p role="alert">建议不可读；已验真结果仍可查看。</p>:!preview?<p role="status">正在读取建议…</p>:<>
      <strong>{decisions[preview.decision]??'未识别的建议'}{preview.decision==='stop_no_pending_actions' && preview.round_stop_preview?'，本轮可停':''}</strong>
      <p>本轮可停：{preview.round_stop_preview?'是':'否'}</p>
      <p>问题结论：{preview.research_problem_solved?'已解决（回执）':'未宣称已解决'}</p>
      <p>用户结项：无结项凭据。</p>
      {preview.actions.map(a=><div key={a.action_key}><p>{a.question}</p><p>动作状态：{statuses[a.processing_status]??a.processing_status}</p>
        {!!a.blockers.length && <p>阻断原因：{a.blockers.join('、')}</p>}</div>)}
      {preview.unresolved_questions.length?preview.unresolved_questions.map(q=><p key={q.action_key}>{q.remaining_question||'存在未决项，详情未记录'}</p>):<p>无已登记未决项。</p>}
      <p>建议版本：<code>{preview.decision_hash}</code></p>
    </>}
  </section>;
}
