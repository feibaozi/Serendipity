import type {ReactNode} from 'react';

export type SchedulingRow={description:string;responsible:string;resume_when:string;state:string;state_label?:string;wait_for:unknown};
export type ResearchRoundProgress={
  round_id:string;number:number;task_ids:string[];replies:{task_id:string;work_id:string}[];
  unreceived_task_ids:string[];ready_binding:string|null;
  published_task_ids:string[];stopped_task_ids:string[];resolution_ready:boolean;
  resolution_review:{phase:string}|null;
  review:{phase:'returned'|'accepted'|'applied';owner_work_id:string;step_binding:string;result_binding:string;binding:string}|null;
  interruption:{reason:string}|null;late_replies:{task_id:string;work_id:string}[];late_owner_reply_count:number;
};
export type SchedulingStatus={
  project_id:string;review_version:string;
  research_round:ResearchRoundProgress|null;
  project:{state:'open'|'round_stopped'|'closed';description:string;closure_state:unknown};
  tasks:(SchedulingRow&{task_id:string;role:string;goal:string;kind:string;request_id?:string|null;parent_task_id?:string|null})[];
  owner_works:(SchedulingRow&{owner_work_id:string;stage:string})[];
  jobs:unknown[];
  authorization:{state:string;team_authorization_present:boolean;description:string};
  diagnostics:{source:string;status:string;rule:string;responsible?:string;resume_when?:string}[];
  transport:{ticket:string;channel:string;state:string;responsible:string;resume_when:string}[];
  attention:{code:string;description:string;responsible:string;resume_when:string}[];
  permission_checkpoints:{action:string;description:string}[];
};

export function checkSchedulingStatus(value:SchedulingStatus,project:string,version:string){
  if(!value || value.project_id!==project || value.review_version!==version ||
    !value.project || !['open','round_stopped','closed'].includes(value.project.state) || typeof value.project.description!=='string' ||
    !Array.isArray(value.tasks) || !Array.isArray(value.owner_works) || !Array.isArray(value.jobs) ||
    !Array.isArray(value.diagnostics) || !Array.isArray(value.transport) || !Array.isArray(value.attention) ||
    !Array.isArray(value.permission_checkpoints) || !value.authorization || typeof value.authorization.state!=='string' ||
    typeof value.authorization.description!=='string' || typeof value.authorization.team_authorization_present!=='boolean')throw new Error('调度说明与当前课题版本不匹配');
  const explanation=(row:SchedulingRow)=>row && ['description','responsible','resume_when','state'].every(key=>typeof row[key as keyof SchedulingRow]==='string');
  if(value.tasks.some(row=>!explanation(row) || typeof row.task_id!=='string' || typeof row.role!=='string' || typeof row.goal!=='string') ||
    value.owner_works.some(row=>!explanation(row) || typeof row.owner_work_id!=='string' || typeof row.stage!=='string') ||
    value.attention.some(row=>!row || ['code','description','responsible','resume_when'].some(key=>typeof row[key as keyof typeof row]!=='string')) ||
    value.permission_checkpoints.some(row=>!row || typeof row.action!=='string' || typeof row.description!=='string') ||
    value.diagnostics.some(row=>!row || typeof row.source!=='string' || !['active','resolved'].includes(row.status) || typeof row.rule!=='string') ||
    value.transport.some(row=>!row || ['ticket','channel','state','responsible','resume_when'].some(key=>typeof row[key as keyof typeof row]!=='string')))
    throw new Error('调度说明缺少原状态、责任人或接回条件');
  const round=value.research_round;
  if(round!==null && (!round || typeof round.round_id!=='string' || !Number.isInteger(round.number) || round.number<1 ||
    !Array.isArray(round.task_ids) || !round.task_ids.every(id=>typeof id==='string') ||
    !Array.isArray(round.published_task_ids) || !Array.isArray(round.stopped_task_ids) || typeof round.resolution_ready!=='boolean' ||
    !Array.isArray(round.replies) || !Array.isArray(round.unreceived_task_ids) || !Array.isArray(round.late_replies) ||
    typeof round.late_owner_reply_count!=='number' ||
    (round.ready_binding!==null && typeof round.ready_binding!=='string') ||
    (round.review!==null && (!round.review || !['returned','accepted','applied'].includes(round.review.phase))) ||
    (round.interruption!==null && (!round.interruption || typeof round.interruption.reason!=='string'))))
    throw new Error('研究轮进度与当前版本事实不匹配');
}

const people:Record<string,string>={lead:'负责人',owner:'负责人',platform:'平台维护',user:'用户',data:'数据专员',method:'方法专员',observer:'观察专员',
  challenge:'独立反证专员',clarification:'语义澄清专员',display:'展示专员',custodian:'证据维护专员',original_role:'原出件角色',requester:'原请求者',transport_reconciliation:'原票对账'};
const transportStates:Record<string,string>={unreserved:'尚未发送',known_reply:'原回件已到',receipt_available:'原回件待格式诊断',
  awaiting_original_receipt:'原票结果未知，等待对账',proven_local_rejection_needs_recovery:'已证发送前拒绝，等待原票恢复依据',
  recovery_ready:'恢复依据已到，仍需现场核权限',invalid_binding:'来源绑定待修正'};
const recovery:Record<string,string>={normal_send_permission_check:'现场核当前发送权限',receive_original_paid_response:'接回原付费回件',
  diagnose_original_paid_response:'由原出件者处理格式诊断',reconcile_original_ticket:'核对原票，不换号重发',
  record_verified_local_recovery:'核实发送前拒绝并登记恢复依据',same_ticket_current_permission_check:'沿原票再核当前权限',
  reconcile_original_binding:'修正原来源绑定',repair_transport_binding:'修正运输绑定',platform_evidence_valid:'平台证明修正后接回原执行'};
const diagnosticLabels:Record<string,string>={role_preflight_invalid:'发送前的平台来源或材料绑定需修正',
  role_receipt_binding_invalid:'已收回件的来源或落盘需平台处理',role_execution_failed:'角色执行遇到平台故障，原任务保留',
  owner_step_binding_invalid:'负责人步骤的来源绑定需核对',owner_application_failed:'负责人决定尚未完成应用，需接回原记录',
  wake_source_missing:'待办来源缺失',wake_permission_denied:'待办来源的读取权限不满足',wake_source_invalid:'待办来源不一致',
  wake_source_shape:'待办来源格式不完整',wake_source_storage:'待办存储暂不可读取'};
const person=(value:string)=>people[value]??value;
const condition=(value:string)=>recovery[value]??value;
function Table({children}:{children:ReactNode}){return <div className="rl-scheduling-scroll"><table className="rl-scheduling-table"><thead><tr>
  <th>工作</th><th>当前状态</th><th>说明</th><th>接回责任人</th><th>接回条件</th>
</tr></thead><tbody>{children}</tbody></table></div>;}

function WaitFor({raw,tasks}:{raw:unknown;tasks:SchedulingStatus['tasks']}){
  const waits=Array.isArray(raw)?raw:raw?[raw]:[];
  return <>{waits.map((value,index)=>{
    if(!value || typeof value!=='object')return null;
    const wait=value as Record<string,unknown>;
    if(wait.kind==='due' && typeof wait.at==='string'){
      const date=new Date(wait.at);
      return <p key={index}>到期检查：<time dateTime={wait.at} title={wait.at}>{Number.isFinite(date.getTime())?date.toLocaleString('zh-CN',{hour12:false}):wait.at}</time>（本机时间）
        {typeof wait.purpose==='string'?' · '+wait.purpose:''}</p>;
    }
    if(wait.kind==='delivery' || wait.kind==='reviewed_delivery'){
      const task=tasks.find(item=>item.task_id===wait.task_id);
      return <p key={index}>等待{task?<a href={'#team-task-'+task.task_id}>{person(task.role)} · {task.goal}</a>:'原依赖任务'}
        {wait.kind==='reviewed_delivery'?'的当前交件由负责人实审':'提交适用交件'}</p>;
    }
    if(wait.kind==='peer' || wait.kind==='peer_reply'){
      const task=tasks.find(item=>item.request_id===wait.request_id);
      return <p key={index}>等待{task?<a href={'#team-task-'+task.task_id}>{person(task.role)} · {task.goal}</a>:
        typeof wait.role==='string'?person(wait.role):'指定同事'}的协助答复</p>;
    }
    if(wait.kind==='prototype_capability')return <p key={index}>等待合成工具能力：{String(wait.operation)} · {String(wait.version)}</p>;
    if(wait.kind==='assigned_work')return <p key={index}>等待本次已派任务交件</p>;
    return null;
  })}</>;
}

export default function ResearchTeamScheduling({value,stageNames}:{value:SchedulingStatus;stageNames:Record<string,string>}){
  const round=value.research_round;
  const taskName=(id:string)=>{const task=value.tasks.find(item=>item.task_id===id);return task?person(task.role)+' · '+task.goal:'原主任务';};
  const reviewLabels={returned:'实审回件已到，尚未接受',accepted:'实审已接受，尚未应用',applied:'实审决定已应用'};
  return <section className="rl-turn" id="team-scheduling" aria-label="团队调度说明">
    <h4>当前协作状态</h4><p>{value.project.description}</p>
    <p>{value.authorization.description}</p>
    <section aria-label="当前研究轮进度">
      {round?<><h5>当前研究轮 · 第 {round.number} 轮</h5>
        <p>当前应收 {round.task_ids.length} 件 · 已收 {round.replies.length} 件 · 缺件 {round.unreceived_task_ids.length} 件</p>
        {round.interruption?<p>本轮已中止：{round.interruption.reason==='user_stop'?'用户暂停':round.interruption.reason==='user_intent_changed'?'用户意图已变化':round.interruption.reason}。晚到回件仅归档，不计齐件或实审。</p>:
          <p>{round.resolution_ready?'存在已停止但未交件的主任务，正在形成不完整阶段说明。':round.ready_binding?'齐件事实已登记。':'等待本轮主单交件。'}{round.review?reviewLabels[round.review.phase]:'尚无统一实审回件。'}</p>}
        {round.resolution_review && <p>阶段说明：{round.resolution_review.phase==='applied'?'已应用':'待处理'}，不代表齐件实审或完整交付。</p>}
        <ul>{round.task_ids.map(id=><li key={id}>{taskName(id)}：{round.replies.some(reply=>reply.task_id===id)?'已收正式交件':round.stopped_task_ids.includes(id)?'负责人已停止，缺件保留':round.late_replies.some(reply=>reply.task_id===id)?'晚件已归档，仍不计齐件':'尚未收到正式交件'}</li>)}</ul>
        {(round.late_replies.length>0 || round.late_owner_reply_count>0) && <p>已归档晚到主单 {round.late_replies.length} 件 · 晚到负责人回件 {round.late_owner_reply_count} 件</p>}
      </>:<p>当前版本尚无已发布研究轮。</p>}
    </section>
    {!!value.attention.length && <div role="status">{value.attention.map((item,index)=><p key={item.code+index}>
      {item.description} · {person(item.responsible)} · {condition(item.resume_when)}</p>)}</div>}
    {!!value.tasks.length && <Table>{value.tasks.map(task=><tr key={task.task_id}>
      <td>{person(task.role)} · {task.goal}</td><td>{task.state_label??task.state}</td><td>{task.description}</td>
      <td>{person(task.responsible)}</td><td>{condition(task.resume_when)}<WaitFor raw={task.wait_for} tasks={value.tasks}/></td></tr>)}</Table>}
    {!!value.owner_works.length && <details open={value.owner_works.some(work=>!['completed','superseded','paused'].includes(work.state))}><summary>负责人接回与审阅</summary><Table>{value.owner_works.map(work=><tr key={work.owner_work_id}>
      <td><a href={'#owner-work-'+work.owner_work_id}>负责人 · {stageNames[work.stage]??work.stage}</a></td><td>{work.state_label??work.state}</td>
      <td>{work.description}</td><td>{person(work.responsible)}</td><td>{condition(work.resume_when)}<WaitFor raw={work.wait_for} tasks={value.tasks}/></td></tr>)}</Table></details>}
    {!!value.diagnostics.length && <details open={value.diagnostics.some(item=>item.status==='active')}><summary>平台运行诊断</summary>
      {value.diagnostics.map(item=><p key={item.source}>{item.status==='active'?'待处理':'已恢复'} · 平台维护 · {diagnosticLabels[item.rule]??('待核查的运行问题：'+item.rule)}
        {item.resume_when?' · '+condition(item.resume_when):''}</p>)}</details>}
    {!!value.transport.length && <details><summary>已记录的原票运输状态</summary>{value.transport.map(item=><p key={item.channel+item.ticket}>
      {item.channel==='owner_work'?'负责人':item.channel==='method_harness'?'方法专员':item.channel} · {transportStates[item.state]??item.state}
      {' · '}{person(item.responsible)} · {condition(item.resume_when)}</p>)}</details>}
    <details><summary>执行权限边界</summary>{value.permission_checkpoints.map(item=><p key={item.action}>{item.description}</p>)}</details>
  </section>;
}
