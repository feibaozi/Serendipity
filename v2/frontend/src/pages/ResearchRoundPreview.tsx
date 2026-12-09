import {useEffect,useState} from 'react';
import {readLab} from '../api/researchLab';

export interface Preview {decision:string;round_stop_preview:boolean;research_problem_solved:boolean;input_hash:string;decision_hash:string;
  actions:Array<{action_key:string;question:string;processing_status:string;question_resolution:string;
    remaining_question:string;recommendation:string;blockers:string[]}>;
  unresolved_questions:Array<{action_key:string;question_resolution:string;remaining_question:string}>;
  budget:{state:string;unknown:boolean;remaining:Record<string,number>;chain_id:string|null}}
const names:Record<string,string>={read_existing_evidence:'可继续阅读已有证据',wait_for_user:'等待用户审阅或澄清',
  wait_for_new_plan:'等待新计划与独立确认',blocked:'当前条件阻断',stop_no_pending_actions:'本轮无待处理动作，可停止',
  already_handled:'该动作已处理',deferred:'已暂缓',unreviewed:'未审阅',accepted:'已接受，尚未完成',
  completed:'只读复核完成',not_adopted:'不采纳',needs_clarification:'待澄清',
  unresolved:'仍未解决',insufficient_evidence:'证据不足',answered_within_scope:'已在限定范围回答，非验证成功',
  active:'有效',stopped:'已停止',expired:'已过期',unbound:'未入链',membership_required:'待加入父链',scope_changed:'研究范围已变化',
  source_or_context_changed:'来源或问题已变化',evidence_view_unavailable:'所需已有证据不可用',
  method_not_supported:'方法未支持',method_not_ready:'登记资料尚不满足方法准入',
  unknown_consumption:'存在未知消耗',no_compute_capacity:'无剩余计算名额',
  chain_unbound:'尚无研究链授权',chain_membership_required:'尚未加入父链',
  chain_stopped:'链已停止',chain_expired:'链已过期',chain_scope_changed:'链范围已变化'};
export default function ResearchRoundPreview({path,revision}:{path:string;revision:number}) {
  const [data,setData]=useState<Preview|null>(null);const [error,setError]=useState('');
  useEffect(()=>{const c=new AbortController();setData(null);setError('');
    readLab<Preview>(path.replace(/\/proposals$/,'/round-preview'),c.signal).then(d=>{if(!c.signal.aborted)setData(d);})
      .catch(e=>{if(!c.signal.aborted)setError(String(e));});return ()=>c.abort();},[path,revision]);
  return <section aria-label="单轮决策预览"><h4>单轮决策预览</h4>
    <p>只读建议，不分配轮次、不批准、不启动、不改变研究链状态。</p>
    {error?<p role="alert">{error}</p>:!data?<p>读取协调预览…</p>:<>
      <strong>{names[data.decision]||data.decision}</strong>
      {data.round_stop_preview&&<p>停止的是本轮动作；不表示研究问题已解决或假设被否定。</p>}
      <p>链状态：{names[data.budget.state]||data.budget.state} · {data.budget.unknown?'存在未知消耗':'无已登记未知消耗'}</p>
      {data.budget.chain_id?<p>剩余：模型{data.budget.remaining.model_calls}次，{data.budget.remaining.tokens} token，
        {(data.budget.remaining.cost_micros/1e6).toFixed(6)}元，计算{data.budget.remaining.compute_attempts}次，
        未占用轮次编号{data.budget.remaining.rounds}个。剩余不等于授权。</p>:<p>未获得整链额度，不按无限额度处理。</p>}
      <p>阅读已有结果不消耗模型请求或计算名额；新计算仍需独立准入、批准和明确启动。</p>
      {data.actions.map(a=><article key={a.action_key}><p>{a.question}</p>
        <p>{names[a.processing_status]||a.processing_status} · {names[a.question_resolution]||a.question_resolution}</p>
        <p>{names[a.recommendation]||a.recommendation}</p>
        {!!a.blockers.length&&<p>{a.blockers.map(b=>names[b]||b).join('、')}</p>}
      </article>)}
      {!!data.unresolved_questions.length&&<div><h5>保留的未决问题</h5>
        {data.unresolved_questions.map(q=><p key={q.action_key}>{names[q.question_resolution]||q.question_resolution}：
          {q.remaining_question||'未记录具体补充问题，不自动生成新任务。'}</p>)}
      </div>}
    </>}
  </section>;
}
