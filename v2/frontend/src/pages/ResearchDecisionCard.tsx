export interface DecisionCard {
  project_id:string;approval_id:string;attempt_id:string;input_hash:string;
  suggestion_hash:string;handoff_decision_hash:string;scope_record_hash:string|null;
  question_version:{state:string;version_key:string;original_question:string;question:string;supports_followup:boolean};
  actions:Array<{action_key:string;target_hash:string|null;question:string;kind:string;reason:string|null;
    decision_use:string|null;review_note:string|null;evidence_refs:string[];processing_status:string;question_resolution:string;
    blockers:string[];recommendation:string;can_handoff:boolean}>;
  decision:string;round_stop_preview:boolean;research_problem_solved:boolean;
  unresolved_questions:Array<{action_key:string;remaining_question:string}>;
  budget:{state:string;unknown:boolean;remaining:Record<string,number>};
}

const labels:Record<string,string>={
  original:'原问题',confirmed:'已确认追问',stale:'已失效，需重新审阅',
  stop_no_pending_actions:'无待处理动作',read_existing_evidence:'复核已有证据',wait_for_user:'等待澄清',
  wait_for_new_plan:'申请新计划',blocked:'受阻',already_handled:'已处理',review_evidence:'复核',clarify:'澄清',
  new_experiment:'申请新计划',deferred:'暂缓',completed:'已完成',accepted:'已接受',not_adopted:'未采纳',
  unreviewed:'未审阅',needs_clarification:'待澄清',unresolved:'未解决',insufficient_evidence:'证据不足',
  answered_within_scope:'仅在限定范围内已答',unbound:'未入链',active:'有效',expired:'已到期',stopped:'已停止',
  unknown_consumption:'消耗待核实',scope_confirmation_required:'需确认当前范围',source_or_context_changed:'来源或问题已变化',
  no_compute_capacity:'无计算名额',method_not_supported:'方法不支持',method_not_ready:'方法条件不足',
};
const label=(s:string)=>labels[s]??s;
const destinations:Record<string,string>={clarify:'人工对话',review_evidence:'已有结构化结果',new_experiment:'候选计划预览'};

export default function ResearchDecisionCard({card}:{card:DecisionCard}) {
  const q=card.question_version;
  return <section aria-label="负责人决策卡" className="rl-provenance">
    <h5>{label(q.state)}</h5><p>{q.original_question}</p>
    {q.state!=='original'&&<p>追加问题：{q.question}</p>}
    {!q.supports_followup&&<p>当前结果视图不支持确认追加问题。</p>}
    <p>当前建议：{label(card.decision)} · 本轮可停：{card.round_stop_preview?'是':'否'}</p>
    {!card.actions.length&&card.decision==='stop_no_pending_actions'&&
      <p>本次预览没有待处理动作，不发起下一轮。</p>}
    <p>研究问题：{card.research_problem_solved?'已解决（回执）':'未宣称已解决'} · 无用户结项凭据</p>
    <p>预算：{label(card.budget.state)}{card.budget.unknown?' · 消耗待核实':''}</p>
    {card.actions.map(a=><article key={a.target_hash??a.action_key}>
      <strong>{label(a.kind)}：{a.question}</strong>
      <p>理由：{a.reason||'未记录'} · 决策用途：{a.decision_use||'未记录'}</p>
      {a.review_note&&<p>人工记录：{a.review_note}</p>}
      <p>交接目的地：{destinations[a.kind]??'未记录'}</p>
      <p>{label(a.processing_status)} · {label(a.question_resolution)} · {label(a.recommendation)}</p>
      <p>{a.can_handoff?'可在原入口确认交接，不代表执行授权':'不可交接'}{a.blockers.length?'：'+a.blockers.map(label).join('、'):''}</p>
      {!!a.evidence_refs.length&&<p>依据：{a.evidence_refs.join('、')}</p>}
      <details><summary>动作绑定</summary><p>动作键：<code>{a.action_key}</code></p>
        <p>目标签名：<code>{a.target_hash??'无'}</code></p></details>
    </article>)}
    {card.unresolved_questions.map(q=><p key={q.action_key}>未决：{q.remaining_question||'详情未记录'}</p>)}
    <details><summary>版本与绑定</summary>
      <p>课题：<code>{card.project_id}</code> · 批准：<code>{card.approval_id}</code></p>
      <p>问题版本：<code>{q.version_key}</code></p><p>运行：<code>{card.attempt_id}</code></p>
      <p>输入指纹：<code>{card.input_hash}</code></p>
      <p>建议指纹（不可提交）：<code>{card.suggestion_hash}</code></p>
      <p>交接指纹：<code>{card.handoff_decision_hash}</code></p>
      <p>范围确认：<code>{card.scope_record_hash??'无'}</code></p>
    </details>
  </section>;
}
