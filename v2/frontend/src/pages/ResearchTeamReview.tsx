import {Fragment, useCallback, useEffect, useRef, useState} from 'react';
import {ClipboardList, Eye, Play, RefreshCw} from 'lucide-react';
import {readLab, writeLab, type LabPlan, type RoleDesign,type LabOwnerUserRequest} from '../api/researchLab';
import ResearchExitBrief,{type Brief} from './ResearchExitBrief';
import ResearchTeamSupplement from './ResearchTeamSupplement';
import ResearchPlanMaterialSupplement,{validPlanMaterialRequest,type PlanMaterialRequest} from './ResearchPlanMaterialSupplement';
import ResearchUserDeliveryIntent,{validUserDeliveryIntent,type UserDeliveryIntent} from './ResearchUserDeliveryIntent';
import ResearchEarlyEnd from './ResearchEarlyEnd';
import ResearchAssociationSelection from './ResearchAssociationSelection';
import ResearchDesignDetails from './ResearchDesignDetails';
import ResearchTeamScheduling,{checkSchedulingStatus,type SchedulingStatus} from './ResearchTeamScheduling';
import ResearchLocalHandoffs,{checkLocalHandoffs,type LocalHandoff} from './ResearchLocalHandoffs';

type SampleCell=string|number|boolean|null;
type SampleTable={columns:{name:string;dtype:string;meaning:string}[];rows:Record<string,SampleCell>[]};
type OwnerStageOrigin={stage:'lead'|'summary'|'task_review'|'peer_update_review'|'stalled_review'|'supplement_review';request_binding:string}|{stage:'coordination';case_id:string;request_binding:string};
const ownerStageNames={task_review:'任务交件实审阶段',lead:'派工准备阶段',coordination:'协调阶段',summary:'汇总阶段',peer_update_review:'增量复核阶段',stalled_review:'停滞裁决阶段',supplement_review:'补充材料审阅阶段'};
type LeadDecision={initial_answer:string;minimum_delivery:string;assignments:{task_ref:string;role:string;goal:string;
  completion_criteria:string;refs:string[];depends_on:string[]}[]};
type PrototypeVersion={source_ref:string;prototype_hash:string|null;parent_prototype:string|null;status:string;
  purpose:string|null;decision_use:string|null;inputs:Record<string,SampleTable>|null;expected:SampleTable|null;actual:SampleTable|null;
  differences:{kind:string;row?:number;column?:string;expected?:unknown;actual?:unknown}[];
  safe_errors:{path:(string|number)[];code:string}[];
  execution:{kind:string;attempt_id?:string;source_ref?:string;reuse_reason?:string}|null};

type Task = {
  task_id:string;
  role:string;
  kind:'primary'|'assistance';
  parent_task_id?:string|null;
  parent_origin?:{kind:'task';task_id:string;parent_binding:string}|{
    kind:'owner_stage';owner_work_id:string;step_binding:string;stage_origin:OwnerStageOrigin}|null;
  predecessor_task_id?:string|null;
  replaced_by?:string|null;
  creator_application?:string|null;
  approach?:string|null;
  decision_use?:string|null;
  goal:string;
  completion_criteria:string;
  assignment:string;
  depends_on:string[];
  status:string;
  reason?:string|null;
  opinion?:string|null;
  progress_binding?:string|null;
  progress?:{summary:string;unresolved:string;next_action:string}|null;
  repair?:SummaryRepair|null;
  peer_messages?:{request_id:string;message_id:string;kind:string;text:string;repair_of_failure?:string|null}[];
  needs_peer_review?:boolean;
  progress_repairs?:{repair_binding:string;action_kind:'task_progress'|'ask_role';progress_binding:string;summary:string|null}[];
  prototypes?:PrototypeVersion[];
};
const outcomes={adopt:'采纳',maintain:'维持原判断',unresolved:'未决'};
const routes={prepare_plan:'准备计划',ask_user:'询问用户',wait_material:'等待材料',stop_round:'停止本轮',check_internal:'定向核查'};
const readinessLabels={ready:'支持编译待审计划',blocked:'阻断计划准备',unknown:'计划准备度未核实'};
const deliveryLabels={satisfied:'已有足够交付证据',blocked:'交付受阻',unknown:'尚未确认交付'};
type Summary = {items:{task_id:string;work_id:string|null;role:string;outcome:keyof typeof outcomes;reason:string;basis:string|string[];
  plan_readiness?:keyof typeof readinessLabels|null;
  delivery?:{status:keyof typeof deliveryLabels}|null}[];
  next_step:keyof typeof routes;reason:string;exit_brief?:Brief|null};
const coordinationActions={revise_dependencies:'调整任务依赖',set_order:'调整执行顺序',stop_affected:'停止相关步骤'};
const supplementActions={maintain:'维持原判断',request_revision:'要求原角色修订',hold:'保留等待'};
const peerReviewActions={maintain:'维持原成果',request_revision:'要求原角色局部复核',accept_revision:'接受修订',hold:'暂留待核'};
const coordinationStates={pending:'等待负责人领取',awaiting_receipt:'等待负责人回件',resolved:'负责人已决定',rejected:'协调回件待补正',superseded:'后续决定已取代这次等待'};
type Coordination={case_id:string;task_id:string;kind:string;state:keyof typeof coordinationStates;
  requirement:string;impact:string;related_task_ids:string[];reason:string|null;
  repair?:SummaryRepair|null;
  decision:{action:keyof typeof coordinationActions;reason:string}|null};
const repairStates={rejected:'等待原负责人修订',claimed:'等待负责人修订回件',accepted:'负责人已修订汇总',
  hold:'负责人暂留处理',no_progress:'重复拒因待负责人调整办法'};
type SummaryRepair={status:keyof typeof repairStates;attempts:number;claim_binding:string|null;
  reason:string|null;reopen_when:string|null};
const stalledStates={ready:'负责人待续作',waiting:'负责人等待协助或新依据',paused:'负责人已保留事项暂停',no_progress:'负责人尚未取得新进展',
  claimed:'等待负责人原票回件',accepted:'负责人已接受处置',rejected:'负责人处置回件待本人修订'};
type SuccessorSpec={role:string;goal:string;completion_criteria:string;refs:string[];depends_on:string[];approach:string;decision_use:string};
type StalledDecision={action:'stop_affected';reason:string;affected_task_ids:string[]}|{
  action:'replace_task';reason:string;new_task:SuccessorSpec;redirects:{task_id:string;refs:string[]}[]};
type StalledReview={task_kind:'primary'|'assistance';action_kind?:'task_progress'|'ask_role'|'coordination_request'|null;
  source:{stage:'primary'|'assistance'|'task_action';request_binding:string;terminal_result_binding:string;terminal_status:'hold'|'no_progress'};
  binding:string;origin:PeerUpdateReview['origin'];status:keyof typeof stalledStates;reason:string|null;affected_task_ids:string[];candidate_task_ids:string[];
  decision:StalledDecision|null;successor_task_id:string|null;repair?:SummaryRepair|null;application:{kind:string;binding:string}|null;
  legacy_receipts?:{kind:'review'|'repair';claim_binding:string;result_binding:string|null}[]};
type PeerUpdateReview={source:{task_id:string;old_work_id:string;request_binding:string;
  updates:{request_id:string;message_id:string}[]};phase:'initial'|'targeted';binding:string;
  origin:{kind:'legacy';claim_binding:string;repair_binding:string|null}|{
    kind:'owner_work';source_binding:string;owner_result_binding:string|null;owner_work_id:string|null};
  status:'pending'|'ready'|'waiting'|'claimed'|'accepted'|'rejected'|'hold'|'no_progress';new_work_id:string|null;current:boolean;
  decision:{action:'maintain'|'request_revision'|'accept_revision'|'hold';reason:string;
    focus?:string;decision_use?:string;reopen_when?:string}|null;
  application:{kind:string;binding:string}|null;repair:SummaryRepair|null;
  revision_decision:{action:'request_revision';reason:string;focus:string;decision_use:string;refs:string[]}|null;
  continued_by:string|null;reopen:{from:unknown;facts:{updates:{request_id:string;message_id:string}[];binding:string}}|null};
const ownerStates={ready:'负责人阶段待续作',claimed:'等待负责人本步回件',waiting:'等待阶段输入或协助',
  completed:'阶段决定已应用',paused:'保留原任务，等待重开依据',rejected:'阶段回件未通过核验',no_progress:'阶段未取得新进展'};
type OwnerProgress={summary:string;unresolved:string;next_action:string};
type OwnerStep={step_binding:string;status:'claimed'|'accepted'|'rejected'|'no_progress';
  application:{kind:string;binding:string}|null;safe_errors:{issues:{path:(string|number)[];rule:string}[]}|null}&(
  {output_kind:null;value:null}|{output_kind:'task_progress';value:OwnerProgress}|
  {output_kind:'review_work';value:{reason:string;items:Summary['items']}}|
  {output_kind:'assign_work';value:{reason:string;tasks:{task_ref:string;role:string;goal:string;completion_criteria:string;refs:string[];depends_on:string[];method_delivery:'candidate'|'validated_method'|null}[]}}|
  {output_kind:'ask_role';value:{role:string;question:string;decision_use:string}}|
  {output_kind:'stall_disposition';value:{action:'pause'|'exit_brief';reason:string;known:{text:string;refs:string[]}[];
    gaps:string[];attempted_steps:string[];reopen_when:string;user_need:{kind:'intent'|'material'|'permission';question:string;decision_use:string}|null}}|
  {output_kind:'business_decision';value:LeadDecision|Summary|{action:keyof typeof coordinationActions;reason:string}|
    NonNullable<PeerUpdateReview['decision']>|StalledDecision});
type OwnerWork={owner_work_id:string;stage_origin:OwnerStageOrigin;
  stall?:{case_id:string;source:{owner_work_id:string;step_binding:string;result_binding:string};
    state:'open'|'paused'|'resolved';minimum_delivery:string|null;reads:{binding:string;basis_binding:string;read_from:{step_binding:string;result_binding:string}}[]};
  state:keyof typeof ownerStates;progress:OwnerProgress|null;peer_messages:{request_id:string;message_id:string}[];
  steps:OwnerStep[];application:{kind:string;binding:string}|null};
type OwnerHelperTerminal={role:string;request_id:string;task_id:string;message_id:string;
  parent_origin:{kind:'owner_stage';owner_work_id:string;step_binding:string;stage_origin:OwnerStageOrigin};
  family:{stage:'assistance'|'task_action';request_binding:string};claim_binding:string;result_binding:string;
  status:'hold'|'no_progress';hold_opinion:{reason:string;reopen_when:string}|null;
  safe_errors:{issues:{path:(string|number)[];rule:string}[]}|null};
type Review = {project_id:string; state:string; tasks:Task[]; reason?:string|null; review_version:string; can_start:boolean;
  phase:'not_started'|'preparing'|'primary_assigned';primary_publication_binding:string|null;
  coordinations:Coordination[];
  stalled_reviews?:StalledReview[];
  peer_update_reviews?:PeerUpdateReview[];
  owner_works?:OwnerWork[];
  owner_helper_terminals?:OwnerHelperTerminal[];
  local_handoffs:LocalHandoff[];
  material_requests?:PlanMaterialRequest[];
  user_delivery_intents?:UserDeliveryIntent[];
  summary_repair?:SummaryRepair|null;
  initial_answer:string|null; minimum_delivery:string|null; can_summarize?:boolean;summary_version?:string|null;summary?:Summary|null;
  summary_receipt?:string|null;can_prepare_plan?:boolean;clarification_questions?:{task_id:string;question:string}[];
  owner_user_requests?:LabOwnerUserRequest[]};
const jobStates={queued:'等待后台领取',running:'后台处理中',waiting:'等待任务输入',completed:'本轮团队作业已结束',blocked:'后台协调受阻',needs_reconciliation:'等待回执对账'};
const jobReasons:Record<string,string>={outstanding_role_receipt:'专员回执未确认，不重发',
  team_model_authorization_required:'当前课题缺少团队模型授权，尚未发送',
  legacy_intake_pending:'旧模型票据需要核对；不会改用新票重问',
  legacy_summary_intake_pending:'旧汇总作业需要核对原票；不会改用新票重问',
  summary_owner_input_wait:'负责人汇总阶段等待实际输入或协助',
  outstanding_owner_work_receipt:'负责人阶段原票待核，不重发',owner_work_transport_unavailable:'负责人阶段运输暂不可用',
  owner_work_rejected:'负责人阶段回件未通过核验，已保留原件',owner_work_input_wait:'负责人阶段等待新输入或协助',
  outstanding_peer_update_review_receipt:'阶段后增量复核原票待核，不重发',
  peer_update_review_rejected:'阶段后增量复核回件未通过核验',
  peer_update_review_wait:'等待阶段后增量复核接回条件',
  peer_update_review_transport_unavailable:'阶段后增量复核运输暂不可用',
  outstanding_peer_update_repair_receipt:'负责人增量复核修订原票待核，不重发',
  peer_update_repair_wait:'负责人增量复核修订等待接回条件',
  outstanding_stalled_review_receipt:'负责人停滞处置原票待核，不重发',stalled_review_rejected:'负责人处置回件待本人修订',
  stalled_review_transport_unavailable:'负责人停滞处置运输暂不可用',
  outstanding_stalled_review_repair_receipt:'负责人处置修订原票待核，不重发',
  stalled_review_repair_wait:'负责人处置修订正在等待接回条件',
  outstanding_coordination_receipt:'负责人协调回件未确认，按原票对账',coordination_receipt_rejected:'负责人协调回件待本人补正',
  outstanding_coordination_repair_receipt:'等待协调修订原票核对',coordination_repair_wait:'负责人暂留协调修订',
  outstanding_role_repair_receipt:'等待原专员修订回件核对',role_repair_wait:'等待专员修订的接回条件',
  role_repair_transport_unavailable:'专员修订运输暂不可用',
  coordination_transport_unavailable:'负责人协调运输暂不可用，原记录已保留',
  outstanding_summary_repair_receipt:'负责人修订原票待核，不重发',summary_repair_hold:'负责人暂留处理',
  outstanding_summary_receipt:'负责人汇总原票待核，不重发',
  summary_repair_no_progress:'重复拒因待负责人调整办法',
  claimed_without_confirmed_result:'已领取，尚无可核实的结果',specialist_review_incomplete:'当前没有可供汇总的专员回执',
  missing_committed_summary:'尚无已保存的负责人汇总',
  summary_receipt_rejected:'负责人原答未通过收件核验；原答和专员意见已保留，未自动重发'};
const actions={prepare_plan:'待审计划',plan_review_needed:'计划规格仍待审阅',wait_material:'等待补充材料',
  ask_user:'等待用户澄清',round_stopped:'本轮已停',exit_brief:'阶段性退出简报',limited_delivery:'有限范围交付'};
type Decision={action:keyof typeof actions;project:string;version:string;summary_receipt:string;reason:string;binding:string;
  gates:Record<string,Record<string,string[]>>;closed:false;authorized_to_execute:false};
type IntradayWindow={project:string;chain:string;review_version:string;round_number:1;execution_authorized:false;
  day:string;start_close:string;end_close:string;anchor:string;peers:string[];minimum_coverage:number;
  inputs:{result_ref:string;source_version:string}[]};
const metricLabels={median_return_pct:'对照收益中位数',falling_share:'下跌对照占比'};
type IntradayComparison={op:'paired_returns';result_refs:string[]}|
  {op:'ordered_paired_returns';earlier_refs:string[];later_refs:string[]};
type IntradayAggregate={op:'peer_aggregate';metric:keyof typeof metricLabels;denominator:'valid_pairs'};
type IntradayPreview={kind:'intraday_review_preview';summary_receipt:string;preview:{preview_hash:string;
  execution_authorized:false;paired_input?:IntradayWindow;ordered_inputs?:{earlier:IntradayWindow;later:IntradayWindow};
  recipe:{operations:[IntradayComparison,...IntradayAggregate[]]}}};
const designCheckNames={method_validation:'方法样例验证',data_review:'数据分支审阅',method_review:'方法分支审阅',
  data_registration:'正式数据登记与本地使用',method_admission:'该方法的数据准入',execution:'正式执行方案编译'};
const designCheckStates={ready:'已核通过',blocked:'存在阻点',not_checked:'未检查'};
type DesignReadiness=Record<keyof typeof designCheckNames,{status:keyof typeof designCheckStates;reasons:string[]}>;
type RoleDesignPreview={kind:'role_design_preview';summary_receipt:string;preview:{project:string;review_version:string;
  design:RoleDesign;blockers:string[];readiness?:DesignReadiness;execution_authorized:false}};
type PendingPlan=(LabPlan&{summary_receipt:string;kind?:never})|IntradayPreview|RoleDesignPreview;
const designBlockers:Record<string,string>={method_validation_required:'方法尚未形成有效验证推荐',
  method_validation_not_recorded:'本版本未记录方法样例验证',role_work_not_selected:'尚未选择对应角色的交件',
  registered_data_unavailable:'正式数据登记不可用',registered_data_integrity_failed:'正式数据登记或快照完整性核验失败',
  registered_data_kind_not_supported:'当前登记核查入口不支持该数据类型，尚未核验',
  diagnostics_missing:'正式数据登记检查尚不完整',data_checks_not_ready:'已登记的数据检查未通过',
  source_semantics_not_confirmed:'来源语义尚未确认',research_not_allowed:'尚无研究使用许可',
  research_not_authorized:'尚无研究使用许可',volume_unit_unknown:'成交量单位未知',adjustment_unknown:'复权语义未知',
  method_for_admission_not_selected:'尚未选定用于核验数据准入的方法',data_registration_required:'须先核实正式数据登记',
  method_admission_required:'须先核实该方法的数据准入',plan_prerequisites_not_checked:'仍有计划前置条件未检查',
  insufficient_or_invalid_calendar:'该方法要求的日历范围尚不满足',association_quality_not_ready:'关联方法的数据质量条件未通过',
  unverified_adjustment:'复权依据尚未核实',missing_metric_fields:'缺少该方法要求的字段',
  unverified_numeric_types:'必要字段的数值类型尚未核实',capability_missing:'正式数据能力记录缺失',execution_operator_not_selected:'缺少与该设计匹配的受控执行算子',
  data_and_method_readiness_required:'数据和方法准备度尚未共同核实',registered_method_admission_unavailable:'无法核对已登记的方法准入',
  registered_method_not_admitted:'已登记的方法条件尚未满足',parameters_outside_method_contract:'设计参数超出现有方法支持的范围',
  population_snapshot_mismatch:'设计样本范围与登记快照不一致',local_source_partition_required:'需要经核实的本地计算来源'};
type Job={job_id:string;chain_id:string;project_id:string;review_version:string;state:keyof typeof jobStates;reason:string;
  decision?:Decision|null;plan:PendingPlan|null};

function intradayFor(plan:IntradayPreview,job:Job){
  const p=plan.preview;
  const hash=/^[a-f0-9]{64}$/;
  if(!p || p.execution_authorized!==false || !hash.test(p.preview_hash) ||
    !hash.test(plan.summary_receipt) || (p.paired_input==null)===(p.ordered_inputs==null) ||
    !Array.isArray(p.recipe?.operations) || !p.recipe.operations.length)return false;
  const d=job.decision;
  if(!d || d.action!=='plan_review_needed' || d.project!==job.project_id || d.version!==job.review_version ||
    d.summary_receipt!==plan.summary_receipt || d.authorized_to_execute!==false || d.closed!==false)return false;
  const time=/^(?:[01]\d|2[0-3]):[0-5]\d$/;
  const code=/^[0-9]{6}\.(XSHG|XSHE)$/;
  const windows=p.paired_input?[p.paired_input]:[p.ordered_inputs?.earlier,p.ordered_inputs?.later];
  if(!windows.every(w=>w && w.project===job.project_id && !!job.chain_id && w.chain===job.chain_id &&
    w.review_version===job.review_version && w.round_number===1 && w.execution_authorized===false &&
    /^\d{4}-\d{2}-\d{2}$/.test(w.day) && time.test(w.start_close) && time.test(w.end_close) && w.start_close<w.end_close &&
    code.test(w.anchor) && Array.isArray(w.peers) && w.peers.length>0 && w.peers.every(s=>code.test(s)) &&
    typeof w.minimum_coverage==='number' && w.minimum_coverage>0 && w.minimum_coverage<=1 &&
    Array.isArray(w.inputs) && w.inputs.length>0 && w.inputs.every(i=>i && hash.test(i.result_ref) && hash.test(i.source_version))))return false;
  const [first,...rest]=p.recipe.operations;
  if(!first || !rest.every(op=>op?.op==='peer_aggregate' && op.denominator==='valid_pairs' &&
    Object.hasOwnProperty.call(metricLabels,op.metric)) || new Set(rest.map(op=>op.metric)).size!==rest.length)return false;
  const matches=(w:IntradayWindow,refs:string[])=>Array.isArray(refs) && refs.length===w.inputs.length &&
    new Set(refs).size===refs.length && refs.every(ref=>w.inputs.some(input=>input.result_ref===ref));
  if(p.paired_input)return first.op==='paired_returns' && matches(p.paired_input,first.result_refs);
  const {earlier,later}=p.ordered_inputs!;
  return first.op==='ordered_paired_returns' && earlier.day===later.day && earlier.end_close<later.start_close &&
    matches(earlier,first.earlier_refs) && matches(later,first.later_refs);
}
function planFor(plan:LabPlan,project:string,version:string,summary:string){
  if(typeof plan?.project_id!=='string' || !plan.project_id || !/^[a-f0-9]{64}$/.test(plan.plan_hash) ||
    plan.approved===true || plan.execution_started===true)return false;
  if(plan.project_id!==project)return true;
  const p=plan.understanding_provenance;
  return (p?.origin==='human_team_association_v1'||p?.origin==='role_team_design_v1') && p.project_id===project &&
    p.review_version===version && p.summary_receipt===summary && p.epoch===plan.epoch &&
    /^[a-f0-9]{64}$/.test(p.origin==='role_team_design_v1'?p.design_hash:p.selection_hash) && p.source_hash===plan.source_hash &&
    p.admission_hash===plan.method_admission?.admission_hash;
}
function rolePreviewFor(plan:RoleDesignPreview,job:Job){
  const p=plan.preview;
  return p?.project===job.project_id && p.review_version===job.review_version && p.execution_authorized===false &&
    job.decision?.summary_receipt===plan.summary_receipt && Array.isArray(p.blockers) && p.blockers.length>0 &&
    (p.readiness===undefined || Object.keys(designCheckNames).every(key=>{
      const check=p.readiness?.[key as keyof DesignReadiness];
      return check && Object.hasOwnProperty.call(designCheckStates,check.status) &&
        Array.isArray(check.reasons) && check.reasons.every(reason=>typeof reason==='string');
    })) && Array.isArray(p.design?.steps) && Array.isArray(p.design?.evidence_refs) &&
    typeof p.design.output==='string' && typeof p.design.stop==='string';
}
function jobFor(value:Job,project:string,version:string){
  if(!value || value.project_id!==project || value.review_version!==version ||
    !/^[a-f0-9]{64}$/.test(value.job_id) || !Object.hasOwnProperty.call(jobStates,value.state))
    throw new Error('后台工单与当前审阅不匹配');
  const revisingReadOnly=value.plan?.kind==='role_design_preview' && value.decision?.action==='plan_review_needed' &&
    ['running','waiting','needs_reconciliation'].includes(value.state);
  if(value.plan && ((value.state!=='completed' && !revisingReadOnly) ||
    !(value.plan.kind==='intraday_review_preview'?intradayFor(value.plan,value):
      value.plan.kind==='role_design_preview'?rolePreviewFor(value.plan,value):
      planFor(value.plan,project,version,value.plan.summary_receipt))))throw new Error('后台计划回执无效');
  return value;
}
const labels:Record<string,string> = {empty:'尚未启动', blocked:'受阻', awaiting_summary:'待汇总',awaiting_supplement_review:'待负责人审阅补充材料',awaiting_contract_review:'待负责人接回原题',
  dispatching:'派工中', waiting:'等待依赖', waiting_input:'等待任务输入', awaiting_coordination:'等待负责人协调', stopped:'已停止相关步骤',
  repairing:'专员正在修订回件',awaiting_lead:'负责人正在准备首轮派工',ready:'待派发', dispatched:'已派发', returned:'已返回',
  failed:'失败', summarized:'已汇总', data:'数据', method:'方法',clarification:'语义澄清',
  challenge:'独立反证',display:'展示',observer:'观察与记录',custodian:'证据维护'};
const label=(s:string)=>Object.hasOwnProperty.call(labels,s)?labels[s]:s;
const optionalText=(s:unknown)=>s==null || typeof s==='string';
function TaskLink({tasks,id}:{tasks:Task[];id:string}){
  const task=tasks.find(item=>item.task_id===id)!;
  return <a href={'#team-task-'+id}>{task.goal}（{id.slice(0,8)}）</a>;
}
function validStalledDecision(value:StalledDecision,tasks:Task[]){
  const refs=(items:string[])=>Array.isArray(items) && items.every(item=>typeof item==='string');
  if(!value || typeof value.reason!=='string')return false;
  if(value.action==='stop_affected')return refs(value.affected_task_ids) && value.affected_task_ids.every(id=>tasks.some(t=>t.task_id===id));
  if(value.action!=='replace_task')return false;
  const next=value.new_task;
  return next && ['role','goal','completion_criteria','approach','decision_use'].every(key=>typeof next[key as keyof SuccessorSpec]==='string') &&
    refs(next.refs) && refs(next.depends_on) && next.depends_on.every(id=>tasks.some(t=>t.task_id===id)) &&
    Array.isArray(value.redirects) && value.redirects.every(item=>item && tasks.some(t=>t.task_id===item.task_id) && refs(item.refs));
}
const sampleText=(value:unknown)=>value===null?'缺失':typeof value==='boolean'?(value?'是':'否'):
  typeof value==='object'?JSON.stringify(value):String(value);
function sampleTable(value:SampleTable){
  return value && Array.isArray(value.columns) && value.columns.every(c=>c && typeof c.name==='string' &&
    typeof c.dtype==='string' && typeof c.meaning==='string') && Array.isArray(value.rows) &&
    value.rows.every(row=>row && Object.values(row).every(cell=>cell===null || ['string','boolean'].includes(typeof cell) ||
      typeof cell==='number' && Number.isFinite(cell)));
}
function SampleTableView({title,table}:{title:string;table:SampleTable}){
  return <div style={{maxWidth:'100%',overflowX:'auto',margin:'12px 0'}}>
    <table aria-label={title} style={{borderCollapse:'collapse',width:'100%',fontSize:13}}>
      <caption style={{textAlign:'left',fontWeight:600,padding:'6px 0'}}>{title}</caption>
      <thead><tr>{table.columns.map(column=><th key={column.name} scope="col"
        style={{textAlign:'left',verticalAlign:'top',padding:8,borderBottom:'1px solid #dce1e6'}}>
        {column.meaning}<br/><small>{column.name} · {column.dtype}</small></th>)}</tr></thead>
      <tbody>{table.rows.map((row,index)=><tr key={index}>{table.columns.map(column=><td key={column.name}
        style={{padding:8,borderBottom:'1px solid #e3e8eb',overflowWrap:'anywhere'}}>{sampleText(row[column.name])}</td>)}</tr>)}</tbody>
    </table>{table.rows.length===0 && <p>无输出行。</p>}
  </div>;
}
const prototypeStates:Record<string,string>={matched:'与预期一致',mismatched:'与预期不符',invalid_spec:'规格待修订',
  failed:'样例执行未完成',resource_exceeded:'样例超出资源范围',unsupported_operation:'当前不支持该运算',unknown:'状态待核实'};
function PrototypeVersions({versions}:{versions:PrototypeVersion[]}){
  return <section aria-label="合成样例版本" style={{minWidth:0,maxWidth:'100%'}}><details>
    <summary>合成样例版本（{versions.length}）</summary>
    <p>仅验证该样例，不代表正式研究结果。</p>
    {versions.map((version,index)=>{
      const parent=versions.findIndex(item=>item.source_ref===version.parent_prototype);
      return <details data-prototype-version key={version.source_ref} style={{margin:'12px 0',overflowWrap:'anywhere'}}>
        <summary>版本 {index+1} · {prototypeStates[version.status]??version.status}
          {version.execution?.kind==='reused_output'?' · 复用已有产物':''}</summary>
        <dl className="rl-bindings">
          {version.purpose && <><dt>样例目的</dt><dd>{version.purpose}</dd></>}
          {version.decision_use && <><dt>如何影响下一步</dt><dd>{version.decision_use}</dd></>}
          <dt>版本关系</dt><dd>{version.parent_prototype?(parent>=0?'父版本：版本 '+(parent+1):'父版本：'+version.parent_prototype):'首次样例'}</dd>
        </dl>
        {version.inputs && Object.entries(version.inputs).map(([name,table])=><SampleTableView key={name} title={'合成输入 · '+name} table={table}/>)}
        {version.expected && <SampleTableView title="预期输出" table={version.expected}/>}
        {version.actual && <SampleTableView title="实际输出" table={version.actual}/>}
        {version.differences.length>0 && <div><h5>与预期的差异</h5><ul>{version.differences.map((difference,i)=><li key={i}>
          {difference.kind==='cell'?'第 '+((difference.row??0)+1)+' 行 · '+difference.column:
            difference.kind==='row_count'?'输出行数':difference.kind==='columns'?'输出列定义':difference.kind}：
          预期 {sampleText(difference.expected)}，实际 {sampleText(difference.actual)}</li>)}</ul></div>}
        {version.safe_errors.length>0 && <div><h5>待修订的规格</h5><ul>{version.safe_errors.map((error,i)=><li key={i}>
          {error.path.join(' / ') || '样例规格'}：{error.code==='schema_validation'?'字段未通过规格核对':error.code}</li>)}</ul></div>}
        <details><summary>来源与执行详情</summary><dl className="rl-bindings">
          <dt>样例来源</dt><dd><code>{version.source_ref}</code></dd>
          {version.prototype_hash && <><dt>版本指纹</dt><dd><code>{version.prototype_hash}</code></dd></>}
          {version.execution && <><dt>执行方式</dt><dd>{version.execution.kind==='executed'?'实际运行合成样例':
            version.execution.kind==='reused_output'?'复用已有产物':version.execution.kind}</dd>
            {version.execution.attempt_id && <><dt>执行记录</dt><dd><code>{version.execution.attempt_id}</code></dd></>}
            {version.execution.source_ref && <><dt>复用来源</dt><dd><code>{version.execution.source_ref}</code></dd></>}
            {version.execution.reuse_reason && <><dt>复用原因</dt><dd>{version.execution.reuse_reason==='expectation_only'?
              '仅调整预期，重新比较已有产物':version.execution.reuse_reason==='no_executable_change'?
                '输入和运算未变，沿用已有产物':version.execution.reuse_reason}</dd></>}
          </>}
        </dl></details>
      </details>;
    })}
  </details></section>;
}

function check(r:Review, project:string) {
  checkLocalHandoffs(r.local_handoffs,project,r.review_version);
  if(r?.project_id!==project)throw new Error('审阅记录与当前课题不匹配');
  if(r.user_delivery_intents!==undefined && (!Array.isArray(r.user_delivery_intents) ||
    r.user_delivery_intents.some(intent=>!validUserDeliveryIntent(intent)) ||
    new Set(r.user_delivery_intents.map(intent=>intent.binding)).size!==r.user_delivery_intents.length))
    throw new Error('用户交付要求的来源记录无效');
  if(r.material_requests!==undefined && (!Array.isArray(r.material_requests) ||
    r.material_requests.some(request=>!validPlanMaterialRequest(request,project,r.review_version,r.summary_receipt) ||
      !r.tasks.some(task=>task.task_id===request.branch && task.role==='data')) ||
    new Set(r.material_requests.map(request=>request.request_id)).size!==r.material_requests.length))
    throw new Error('计划材料请求与当前汇总不匹配');
  if(typeof r.review_version!=='string' || !/^[a-f0-9]{64}$/.test(r.review_version) || typeof r.can_start!=='boolean' ||
    !['not_started','preparing','primary_assigned'].includes(r.phase) ||
    (r.initial_answer!==null && typeof r.initial_answer!=='string') ||
    (r.minimum_delivery!==null && typeof r.minimum_delivery!=='string') ||
    (r.primary_publication_binding!==null && (typeof r.primary_publication_binding!=='string' || !/^[a-f0-9]{64}$/.test(r.primary_publication_binding))) ||
    typeof r.state!=='string' || !r.state || !optionalText(r.reason) || !Array.isArray(r.tasks) ||
    r.tasks.some(t=>!t || typeof t.task_id!=='string' || !/^[a-f0-9]{64}$/.test(t.task_id) ||
      !['primary','assistance'].includes(t.kind) || typeof t.goal!=='string' || typeof t.completion_criteria!=='string' ||
      typeof t.role!=='string' || typeof t.assignment!=='string' ||
      typeof t.status!=='string' || !Array.isArray(t.depends_on) || t.depends_on.some(d=>typeof d!=='string') ||
      !optionalText(t.reason) || !optionalText(t.opinion)) || !Array.isArray(r.coordinations) ||
    r.coordinations.some(c=>!c || typeof c.case_id!=='string' || !/^[a-f0-9]{64}$/.test(c.case_id) ||
      !r.tasks.some(t=>t.task_id===c.task_id) || !Object.hasOwnProperty.call(coordinationStates,c.state) ||
      typeof c.requirement!=='string' || typeof c.impact!=='string' || !Array.isArray(c.related_task_ids) ||
      c.related_task_ids.some(id=>!r.tasks.some(t=>t.task_id===id)) || !optionalText(c.reason) ||
      (c.decision!=null && (!Object.hasOwnProperty.call(coordinationActions,c.decision.action) ||
        typeof c.decision.reason!=='string'))))throw new Error('审阅记录格式无效');
  if(r.phase==='primary_assigned'?(typeof r.initial_answer!=='string' || typeof r.minimum_delivery!=='string' || !r.primary_publication_binding):
    (r.initial_answer!==null || r.minimum_delivery!==null || r.primary_publication_binding!==null ||
      r.tasks.some(t=>t.kind==='primary') || r.can_summarize || r.can_prepare_plan))throw new Error('首轮任务阶段与实际发布记录不匹配');
  for(const owner of r.owner_works??[]){
    if(!owner || !/^[a-f0-9]{64}$/.test(owner.owner_work_id) || !owner.stage_origin ||
      !Object.hasOwnProperty.call(ownerStageNames,owner.stage_origin.stage) || !/^[a-f0-9]{64}$/.test(owner.stage_origin.request_binding) ||
      (owner.stage_origin.stage==='coordination' && !/^[a-f0-9]{64}$/.test(owner.stage_origin.case_id)) ||
      !Object.hasOwnProperty.call(ownerStates,owner.state) || !Array.isArray(owner.steps) || !Array.isArray(owner.peer_messages))
      throw new Error('负责人工作身份或阶段无效');
    if(owner.stall && (!/^[a-f0-9]{64}$/.test(owner.stall.case_id) || !owner.stall.source ||
      owner.stall.source.owner_work_id!==owner.owner_work_id || !['open','paused','resolved'].includes(owner.stall.state) ||
      !/^[a-f0-9]{64}$/.test(owner.stall.source.result_binding) ||
      !owner.steps.some(step=>step.step_binding===owner.stall!.source.step_binding && step.status==='no_progress') ||
      !optionalText(owner.stall.minimum_delivery) || !Array.isArray(owner.stall.reads)))
      throw new Error('负责人停滞事项与原任务来源不匹配');
    for(const step of owner.steps){
      if(step.output_kind==='stall_disposition' && (!owner.stall || !['pause','exit_brief'].includes(step.value.action) ||
        typeof step.value.reason!=='string' || !Array.isArray(step.value.known) || !Array.isArray(step.value.gaps) ||
        !Array.isArray(step.value.attempted_steps) || typeof step.value.reopen_when!=='string' ||
        step.value.attempted_steps.some(id=>!owner.steps.some(prior=>prior.step_binding===id))))
        throw new Error('负责人停滞处置缺少实际来源或尝试');
      if(step.output_kind==='review_work' && (!['summary','task_review'].includes(owner.stage_origin.stage) ||
        !step.value || typeof step.value.reason!=='string' || !step.value.reason.trim() ||
        !Array.isArray(step.value.items) || !step.value.items.length || step.value.items.some(item=>!item ||
          !r.tasks.some(task=>task.task_id===item.task_id && task.role===item.role) ||
          !Object.hasOwnProperty.call(outcomes,item.outcome) || typeof item.reason!=='string' ||
          typeof item.basis!=='string' || (item.work_id!==null && !/^[a-f0-9]{64}$/.test(item.work_id)))))
        throw new Error('负责人阶段实审缺少明确交件和依据');
      if(step.output_kind==='assign_work' && (!['summary','coordination','peer_update_review','supplement_review','stalled_review'].includes(owner.stage_origin.stage) ||
        !step.value || typeof step.value.reason!=='string' || !step.value.reason.trim() ||
        !Array.isArray(step.value.tasks) || !step.value.tasks.length || step.value.tasks.some(task=>!task ||
          typeof task.task_ref!=='string' || typeof task.goal!=='string' || typeof task.completion_criteria!=='string' ||
          !Array.isArray(task.refs) || !Array.isArray(task.depends_on) ||
          !['candidate','validated_method',null].includes(task.method_delivery))))throw new Error('负责人后续派工回执无效');
      if(step.output_kind==='business_decision'){
        const value=step.value;
        if(!value || typeof value!=='object' || (owner.stage_origin.stage==='lead'?(!('assignments' in value) || typeof value.initial_answer!=='string' ||
          typeof value.minimum_delivery!=='string' || !Array.isArray(value.assignments)):
          owner.stage_origin.stage==='summary'?(!('items' in value) || !Array.isArray(value.items) ||
            !Object.hasOwnProperty.call(routes,value.next_step) || typeof value.reason!=='string'):
          owner.stage_origin.stage==='peer_update_review'?(!('action' in value) ||
            !Object.hasOwnProperty.call(peerReviewActions,value.action) || typeof value.reason!=='string'):
          owner.stage_origin.stage==='stalled_review'?(!('action' in value) || !validStalledDecision(value as StalledDecision,r.tasks)):
          owner.stage_origin.stage==='supplement_review'?(!('action' in value) ||
            !Object.hasOwnProperty.call(supplementActions,value.action) || typeof value.reason!=='string' ||
            (value.action==='request_revision' && (!('focus' in value) || !value.focus?.trim() ||
              !('decision_use' in value) || !value.decision_use?.trim() || !('refs' in value) ||
              !Array.isArray(value.refs) || !value.refs.length || value.refs.some(ref=>typeof ref!=='string' || !ref.trim()))) ||
            (value.action==='hold' && (!('reopen_when' in value) || !value.reopen_when?.trim()))):
          (!('action' in value) || !Object.hasOwnProperty.call(coordinationActions,value.action) || typeof value.reason!=='string')))
          throw new Error('负责人决定与实际业务阶段不匹配');
      }
    }
  }
  for(const item of r.owner_helper_terminals??[]){
    if(!item || !['hold','no_progress'].includes(item.status) || !item.parent_origin ||
      item.parent_origin.kind!=='owner_stage' || !Object.hasOwnProperty.call(ownerStageNames,item.parent_origin.stage_origin?.stage) ||
      !r.tasks.some(task=>task.task_id===item.task_id && task.kind==='assistance') ||
      ![item.request_id,item.message_id,item.claim_binding,item.result_binding].every(value=>/^[a-f0-9]{64}$/.test(value)) ||
      !/^[a-f0-9]{64}$/.test(item.parent_origin.owner_work_id) || !/^[a-f0-9]{64}$/.test(item.parent_origin.step_binding) ||
      !item.family || !['assistance','task_action'].includes(item.family.stage) || !/^[a-f0-9]{64}$/.test(item.family.request_binding) ||
      (item.status==='hold' && (!item.hold_opinion || typeof item.hold_opinion.reason!=='string' || typeof item.hold_opinion.reopen_when!=='string')) ||
      (item.status==='no_progress' && (!item.safe_errors || !Array.isArray(item.safe_errors.issues))))
      throw new Error('协助终态与实际父工作或修订原件不匹配');
  }
  for(const repair of [r.summary_repair,...r.coordinations.map(c=>c.repair),...r.tasks.map(t=>t.repair),
    ...(r.peer_update_reviews??[]).map(item=>item.repair)]){
    if(repair!=null && (!Object.hasOwnProperty.call(repairStates,repair.status) || !Number.isInteger(repair.attempts) ||
      repair.attempts<0 || !optionalText(repair.reason) || !optionalText(repair.reopen_when)))
      throw new Error('负责人修订记录无效');
  }
  if(r.stalled_reviews!=null && (!Array.isArray(r.stalled_reviews) || r.stalled_reviews.some(item=>
    !item || !Object.hasOwnProperty.call(stalledStates,item.status) || !optionalText(item.reason) ||
    !/^[a-f0-9]{64}$/.test(item.binding) || !item.origin ||
    (item.origin.kind==='legacy'?(!/^[a-f0-9]{64}$/.test(item.origin.claim_binding) ||
      (item.origin.repair_binding!==null && !/^[a-f0-9]{64}$/.test(item.origin.repair_binding))):
      item.origin.kind!=='owner_work' || !/^[a-f0-9]{64}$/.test(item.origin.source_binding) ||
      (item.origin.owner_result_binding!==null && !/^[a-f0-9]{64}$/.test(item.origin.owner_result_binding)) ||
      (item.origin.owner_work_id!==null && !/^[a-f0-9]{64}$/.test(item.origin.owner_work_id))) ||
    !['primary','assistance'].includes(item.task_kind) ||
    !item.source || !['primary','assistance','task_action'].includes(item.source.stage) || !['hold','no_progress'].includes(item.source.terminal_status) ||
    !/^[a-f0-9]{64}$/.test(item.source.request_binding) || !/^[a-f0-9]{64}$/.test(item.source.terminal_result_binding) ||
    !Array.isArray(item.affected_task_ids) || item.affected_task_ids.some(id=>!r.tasks.some(task=>task.task_id===id)) ||
    !Array.isArray(item.candidate_task_ids) || item.candidate_task_ids.some(id=>!r.tasks.some(task=>task.task_id===id)) ||
    (item.decision!=null && !validStalledDecision(item.decision,r.tasks)) ||
    (item.successor_task_id!==null && !r.tasks.some(task=>task.task_id===item.successor_task_id)) ||
    (item.status==='accepted' && (item.decision==null ||
      (item.decision.action==='replace_task' && item.successor_task_id==null))) ||
    (item.status!=='accepted' && (item.affected_task_ids.length>0 || item.decision!==null)))))
    throw new Error('负责人停滞处置记录无效');
  for(const item of r.stalled_reviews??[]){
    const repair=item.repair;
    if(repair!=null && (!Object.hasOwnProperty.call(repairStates,repair.status) || !Number.isInteger(repair.attempts) ||
      repair.attempts<0 || !optionalText(repair.reason) || !optionalText(repair.reopen_when)))throw new Error('负责人处置修订记录无效');
  }
  if(r.peer_update_reviews!=null && (!Array.isArray(r.peer_update_reviews) || r.peer_update_reviews.some(item=>
    !item || !['initial','targeted'].includes(item.phase) || !['pending','ready','waiting','claimed','accepted','rejected','hold','no_progress'].includes(item.status) ||
    !/^[a-f0-9]{64}$/.test(item.binding) || !item.origin ||
    (item.origin.kind==='legacy'?(!/^[a-f0-9]{64}$/.test(item.origin.claim_binding) ||
      (item.origin.repair_binding!==null && !/^[a-f0-9]{64}$/.test(item.origin.repair_binding))):
      item.origin.kind!=='owner_work' || !/^[a-f0-9]{64}$/.test(item.origin.source_binding) ||
      (item.origin.owner_result_binding!==null && !/^[a-f0-9]{64}$/.test(item.origin.owner_result_binding)) ||
      (item.origin.owner_work_id!==null && !/^[a-f0-9]{64}$/.test(item.origin.owner_work_id))) || !item.source ||
    !r.tasks.some(task=>task.task_id===item.source.task_id) || !/^[a-f0-9]{64}$/.test(item.source.old_work_id) ||
    !/^[a-f0-9]{64}$/.test(item.source.request_binding) || !Array.isArray(item.source.updates) ||
    item.source.updates.some(update=>!update || !/^[a-f0-9]{64}$/.test(update.request_id) || !/^[a-f0-9]{64}$/.test(update.message_id)) ||
    (item.new_work_id!==null && !/^[a-f0-9]{64}$/.test(item.new_work_id)) ||
    (item.decision!=null && (!['maintain','request_revision','accept_revision','hold'].includes(item.decision.action) ||
      typeof item.decision.reason!=='string' || !optionalText(item.decision.focus) || !optionalText(item.decision.decision_use) ||
      !optionalText(item.decision.reopen_when))))))throw new Error('阶段后增量复核记录无效');
  for(const task of r.tasks){
    if(!optionalText(task.approach) || !optionalText(task.decision_use) || !optionalText(task.creator_application) ||
      (task.predecessor_task_id!=null && !r.tasks.some(item=>item.task_id===task.predecessor_task_id)) ||
      (task.replaced_by!=null && !r.tasks.some(item=>item.task_id===task.replaced_by)))throw new Error('后继任务来源无效');
    if(task.prototypes!=null && (!Array.isArray(task.prototypes) || task.prototypes.some(version=>
      !version || typeof version.source_ref!=='string' || !optionalText(version.prototype_hash) || !optionalText(version.parent_prototype) ||
      typeof version.status!=='string' || !optionalText(version.purpose) || !optionalText(version.decision_use) ||
      (version.inputs!=null && (typeof version.inputs!=='object' || !Object.values(version.inputs).every(sampleTable))) ||
      (version.expected!=null && !sampleTable(version.expected)) || (version.actual!=null && !sampleTable(version.actual)) ||
      !Array.isArray(version.differences) || version.differences.some(item=>!item || typeof item.kind!=='string') ||
      !Array.isArray(version.safe_errors) || version.safe_errors.some(item=>!item || !Array.isArray(item.path) || typeof item.code!=='string') ||
      (version.execution!=null && (typeof version.execution.kind!=='string' || !optionalText(version.execution.attempt_id) ||
        !optionalText(version.execution.source_ref) || !optionalText(version.execution.reuse_reason))))))throw new Error('合成样例记录无效');
    if(task.progress_repairs!=null && (!Array.isArray(task.progress_repairs) || task.progress_repairs.some(item=>
      !item || typeof item.repair_binding!=='string' || typeof item.progress_binding!=='string' ||
      !['task_progress','ask_role'].includes(item.action_kind) || (item.summary!=null && typeof item.summary!=='string'))))throw new Error('进度修订记录无效');
    if(task.peer_messages!=null && (!Array.isArray(task.peer_messages) || task.peer_messages.some(message=>
      !message || typeof message.message_id!=='string' || typeof message.request_id!=='string' ||
      typeof message.kind!=='string' || typeof message.text!=='string' || !optionalText(message.repair_of_failure))))
      throw new Error('协助消息记录无效');
  }
  const s=r.summary;
  if(s!=null && (!Object.prototype.hasOwnProperty.call(routes,s.next_step) || typeof s.reason!=='string' ||
    !Array.isArray(s.items) || s.items.some(i=>!i || !r.tasks.some(t=>t.task_id===i.task_id && t.role===i.role) ||
      !(i.work_id===null || typeof i.work_id==='string') || typeof i.role!=='string' || typeof i.reason!=='string' ||
      !Object.prototype.hasOwnProperty.call(outcomes,i.outcome) || !(typeof i.basis==='string' ||
      Array.isArray(i.basis) && i.basis.every(v=>typeof v==='string')))))throw new Error('负责人汇总格式无效');
  if(r.clarification_questions!=null && (!Array.isArray(r.clarification_questions) || r.clarification_questions.some(q=>
    !q || !/^[a-f0-9]{64}$/.test(q.task_id) || typeof q.question!=='string' || !q.question.trim() ||
    !s?.items.some(item=>item.task_id===q.task_id && item.role==='clarification' && item.outcome==='adopt'))))
    throw new Error('研究意图未绑定已采纳的澄清问题');
  if(r.owner_user_requests!==undefined && (!Array.isArray(r.owner_user_requests) || r.owner_user_requests.some(request=>
    !request || !/^[a-f0-9]{64}$/.test(request.request_id) || typeof request.owner_work_id!=='string' || !request.owner_work_id ||
    typeof request.owner_step_binding!=='string' || !request.owner_step_binding || !['intent','material','permission'].includes(request.kind) ||
    ['question','reason','impact'].some(key=>typeof request[key as 'question'|'reason'|'impact']!=='string' || !request[key as 'question'|'reason'|'impact'].trim()) ||
    !Array.isArray(request.refs) || request.refs.some(ref=>typeof ref!=='string') || !(request.scope===null || typeof request.scope==='string') ||
    (request.state==='pending'?(request.answer!==null || request.answer_receipt!==null):request.state!=='answered' ||
      typeof request.answer!=='string' || !/^[a-f0-9]{64}$/.test(request.answer_receipt??''))) ||
    new Set(r.owner_user_requests.map(request=>request.request_id)).size!==r.owner_user_requests.length))
    throw new Error('负责人用户请求或持久答复记录无效');
  return r;
}

function TeamOwnerUserAnswer({path,version,summary,request,onAccepted,disabled=false}:{path:string;version:string;summary:string|null|undefined;
  disabled?:boolean;
  request:LabOwnerUserRequest;onAccepted:()=>void}){
  const [answer,setAnswer]=useState(''),[confirmed,setConfirmed]=useState(false);
  const [status,setStatus]=useState(''),[busy,setBusy]=useState(false),[submitted,setSubmitted]=useState(false);
  const sending=useRef(false);
  async function submit(){
    if(disabled || sending.current || submitted || !confirmed || !answer.trim() || !/^[a-f0-9]{64}$/.test(summary??''))return;
    sending.current=true;setBusy(true);setSubmitted(true);setStatus('');
    try{
      const receipt=await writeLab<{binding:string;authorized_to_execute:false}>(path+'/user-requests/'+encodeURIComponent(request.request_id)+'/answer',{
        expected_version:version,expected_summary:summary,answer:answer.trim(),confirm_official_model:true});
      if(!/^[a-f0-9]{64}$/.test(receipt.binding) || receipt.authorized_to_execute!==false)throw new Error('无法核对负责人请求收件回执');
      setStatus('答复已收件，等待负责人接回判断。');onAccepted();
    }catch(error){setStatus('提交状态需核对：'+String(error)+' 请只读刷新原记录，不会自动重发。');}
    finally{setBusy(false);}
  }
  const kinds={intent:'研究意图',material:'材料',permission:'权限'};
  return <article className="rl-turn" aria-label={'负责人'+kinds[request.kind]+'请求'}>
    <h5>{kinds[request.kind]}问题</h5><p>{request.question}</p>
    <dl className="rl-bindings"><dt>负责人理由</dt><dd>{request.reason}</dd><dt>影响</dt><dd>{request.impact}</dd>
      <dt>具体范围</dt><dd>{request.scope??'负责人未另列具体范围，请按原问题答复。'}</dd></dl>
    <details><summary>查看依据/收件记录</summary>
      <p>依据：{request.refs.map(ref=><code key={ref}>{ref} </code>)}</p>
      {request.answer_receipt && <p>收件指纹：<code>{request.answer_receipt}</code></p>}
    </details>
    {request.state==='answered'?<><p>已保存的答复：{request.answer}</p><p>等待负责人按原任务接回，不自动授予执行权限。</p></>:<>
      <p>仅填写安全说明，不包含原始序列、本机路径、旧回件或验收答案。答复不直接授予数据读取、正式计算、启动或结项权限。</p>
      <label>答复<textarea value={answer} maxLength={2000} disabled={disabled||busy||submitted}
        onChange={event=>{setAnswer(event.target.value);setConfirmed(false);}}/></label>
      <label><input type="checkbox" checked={confirmed} disabled={disabled||busy||submitted}
        onChange={event=>setConfirmed(event.target.checked)}/>允许将本段安全答复用于本题 DeepSeek 官方模型审阅。</label>
      {!/^[a-f0-9]{64}$/.test(summary??'') && <p>当前未取得对应汇总回执，请只读刷新后核对原请求。</p>}
      <button type="button" className="rl-command" disabled={disabled||!confirmed||!answer.trim()||busy||submitted||!/^[a-f0-9]{64}$/.test(summary??'')}
        onClick={()=>void submit()}>提交答复供负责人判断</button>
      {status && <p role="status">{status}</p>}
    </>}
  </article>;
}

function TeamClarificationAnswer({path,version,summary,task,onAccepted}:{path:string;version:string;summary:string;
  task:{task_id:string;question:string};onAccepted:()=>void}){
  const [answer,setAnswer]=useState(''),[confirmed,setConfirmed]=useState(false);
  const [status,setStatus]=useState(''),[busy,setBusy]=useState(false);
  const sending=useRef(false);
  async function submit(){
    if(sending.current || !confirmed || !answer.trim())return;
    sending.current=true;setBusy(true);setStatus('');
    try{
      const receipt=await writeLab<{binding:string;authorized_to_execute:false}>(path+'/clarification',{
        expected_version:version,expected_summary:summary,branch:task.task_id,answer:answer.trim(),confirm_official_model:true});
      if(!/^[a-f0-9]{64}$/.test(receipt.binding) || receipt.authorized_to_execute!==false)throw new Error('无法核对收件回执');
      setStatus('答复已收件，等待团队接回原任务。');onAccepted();
    }catch(error){sending.current=false;setStatus('提交状态需核对：'+String(error));}
    finally{setBusy(false);}
  }
  return <article className="rl-turn">
    <p>{task.question}</p>
    <label>答复<textarea value={answer} maxLength={2000} disabled={busy || sending.current}
      onChange={event=>{setAnswer(event.target.value);setConfirmed(false);}}/></label>
    <label><input type="checkbox" checked={confirmed} disabled={busy || sending.current}
      onChange={event=>setConfirmed(event.target.checked)}/>允许团队将这段研究意图发给已授权的官方模型。请勿填写原始数据或文件路径。</label>
    <button type="button" className="rl-command" disabled={!confirmed || !answer.trim() || busy || sending.current}
      onClick={()=>void submit()}>提交答复并继续原任务</button>
    {status && <p role="status">{status}</p>}
  </article>;
}

type BatchTaskFact = {
  batch_id:string;version:string;state_hash:string;status:string;part_count:number;parts_has_more:boolean;
  counts:{qualified:number;registered:number;inspected:number;adopted:number};
  generation?:{phase:string;complete:boolean;issue?:string;rows_decoded?:number;decode_bytes?:number;verification_bytes?:number};
  parts:{ordinal:number;status:string;issue:string|null;completed_stages:string[];matching_rows:number|null;reused:boolean}[];
};

type PrivateTaskNote = {
  project_id:string; review_version:string; task_id:string; role:string;
  note:null|{binding:string;progress:{summary:string;unresolved:string;next_action:string;evidence_refs:string[]}};
  assignment_relation?:{predecessor_task_id:string|null;replaced_by:string|null};
  inbox?:{message_id:string;request_id:string;origin_task_id:string;recipient_task_id:string;source_ref:string|null;kind:string;state:'unread'|'read'|'handled'}[];
  data_facts?:{counts:{qualified_nonempty:number;registered:number;inspected:number;adopted:number};batches:BatchTaskFact[]};
};

function TaskNote({project,version,taskId,role}:{project:string;version:string;taskId:string;role:string}) {
  const [open,setOpen]=useState(false);
  const [value,setValue]=useState<PrivateTaskNote|null>(null);
  const [error,setError]=useState('');
  const [refresh,setRefresh]=useState(0);
  const [needsRepair,setNeedsRepair]=useState(false);
  const [repairing,setRepairing]=useState(false);
  const path=`projects/${encodeURIComponent(project)}/team-review/${role==='lead'?'owner-works':'tasks'}/${taskId}/note`;
  useEffect(()=>{
    if(!open)return;
    const controller=new AbortController();
    setValue(null);setError('');setNeedsRepair(false);
    fetch(`/api/v2/research-lab/${path}?review_version=${encodeURIComponent(version)}`,{signal:controller.signal}).then(async response=>{
      if(!response.ok){
        if(response.status===409){
          const detail=(await response.json()).detail;
          if(detail==='task_note_repair_required'){
            if(!controller.signal.aborted)setNeedsRepair(true);
            throw new Error('笔记版本需要按本任务原件修复。');
          }
          if(detail==='repair_required')throw new Error('批次事实待对账，请保留原任务；此操作不能通过修复作者笔记解决。');
        }
        throw new Error(`读取任务笔记失败（${response.status}）`);
      }
      return await response.json() as PrivateTaskNote;
    }).then(result=>{
      if(result.project_id!==project || result.review_version!==version || result.task_id!==taskId || result.role!==role)
        throw new Error('任务或审阅版本已变化');
      if(!controller.signal.aborted)setValue(result);
    }).catch(err=>{if(!controller.signal.aborted)setError(String(err));});
    return ()=>controller.abort();
  },[open,project,version,taskId,refresh,path,role]);
  async function repair(){
    if(repairing)return;
    setRepairing(true);
    try{await writeLab(path+'/repair',{review_version:version});setRefresh(n=>n+1);}
    catch(err){setError(String(err));}
    finally{setRepairing(false);}
  }
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{role==='lead'?'负责人':label(role)+'专员'}任务笔记</summary>
    {open && <><button type="button" onClick={()=>setRefresh(n=>n+1)}>刷新笔记</button>
      {error ? <><p role="alert">{error}</p>{needsRepair && <button type="button" disabled={repairing}
        onClick={()=>void repair()}>按原件修复本任务笔记</button>}</> : !value ? <p role="status">正在读取任务笔记…</p> : <>
        {value.assignment_relation?.predecessor_task_id && <p>接续任务 <a href={'#team-task-'+value.assignment_relation.predecessor_task_id}>{value.assignment_relation.predecessor_task_id.slice(0,8)}</a></p>}
        {value.assignment_relation?.replaced_by && <p>已由任务 <a href={'#team-task-'+value.assignment_relation.replaced_by}>{value.assignment_relation.replaced_by.slice(0,8)}</a> 接续</p>}
        {value.note ? <dl className="rl-bindings">
          <dt>当前判断</dt><dd>{value.note.progress.summary}</dd>
          <dt>未决问题</dt><dd>{value.note.progress.unresolved}</dd>
          <dt>下一步</dt><dd>{value.note.progress.next_action==='wait'?'等待接回':'继续处理'}</dd>
          <dt>依据</dt><dd>{value.note.progress.evidence_refs?.join('、') || '尚无引用'}</dd>
          <dt>笔记版本</dt><dd>{value.note.binding.slice(0,12)}</dd>
        </dl> : <p>专员尚未保存判断。</p>}
        {value.data_facts && <><p>以下为独立单步工具回执，批次阶段另列；不合并计算有效量，单步为零不表示批次未采用。</p>
          <dl className="rl-bindings"><dt>单步非空完整资格核查</dt><dd>{value.data_facts.counts.qualified_nonempty}</dd>
          <dt>已登记</dt><dd>{value.data_facts.counts.registered}</dd><dt>已检查</dt><dd>{value.data_facts.counts.inspected}</dd>
          <dt>已采用</dt><dd>{value.data_facts.counts.adopted}</dd></dl>
          {value.data_facts.batches.map(batch=><section key={batch.batch_id} aria-label="批次执行事实">
            <p>批次 {batch.batch_id.slice(0,12)} · 方案 {batch.version.slice(0,12)} · 状态 {batch.status} · 事实 {batch.state_hash.slice(0,12)}</p>
            {batch.generation && <p>分片生成：{batch.generation.phase}{batch.generation.complete?' · 已停止展开':' · 进行中'}
              {batch.generation.issue?' · 待决点 '+batch.generation.issue:''} · 已解码 {batch.generation.rows_decoded ?? 0} 行
              {' · 解码 '+(batch.generation.decode_bytes ?? 0)+' 字节 · 源校验 '+(batch.generation.verification_bytes ?? 0)+' 字节'}</p>}
            <table><thead><tr><th>{batch.generation?'已展开片数':'计划片数'}</th><th>完整资格核查（含空片）</th><th>已登记</th><th>已检查</th><th>已采用</th></tr></thead>
              <tbody><tr><td>{batch.part_count}</td><td>{batch.counts.qualified}</td><td>{batch.counts.registered}</td><td>{batch.counts.inspected}</td><td>{batch.counts.adopted}</td></tr></tbody></table>
            <details><summary>分片明细{batch.parts_has_more?'（受阻优先，最多32片；另有更多）':''}</summary>
              <table><thead><tr><th>分片</th><th>状态／受阻点</th><th>已完成阶段</th><th>原片命中行数</th><th>复用旧片</th></tr></thead>
                <tbody>{batch.parts.map(part=><tr key={part.ordinal}><td>{part.ordinal+1}</td><td>{part.status}{part.issue?' · '+part.issue:''}</td>
                  <td>{part.completed_stages.join('、') || '尚无'}</td><td>{part.matching_rows ?? '未知'}</td><td>{part.reused?'是':'否'}</td></tr>)}</tbody></table>
            </details>
            <p>阶段数含显式复用；命中行数未去重。各方案单列，不能相加认定有效量或正式研究执行获准。</p>
          </section>)}</>}</>}
      {value?.inbox && value.inbox.length>0 && <section aria-label="本任务来信"><h5>本任务来信</h5>
        {value.inbox.map(mail=><p key={mail.message_id}>{{unread:'未读',read:'已读待处置',handled:'已处置'}[mail.state]}
          {' · 原任务 '}<a href={'#team-task-'+mail.origin_task_id}>{mail.origin_task_id.slice(0,8)}</a>
          {' · 原请求 '+mail.request_id.slice(0,8)}{mail.source_ref?' · 依据 '+mail.source_ref:
            mail.origin_task_id!==taskId?' · 原请求有新增证据':''}</p>)}</section>}
    </>}
  </details>;
}

export default function ResearchTeamReview({project,revision,onChanged}:{project:string;revision:number;onChanged?:()=>void}) {
  const path=`projects/${encodeURIComponent(project)}/team-review`;
  const [record,setRecord]=useState<Review|null>(null);
  const [ownerRequestRecord,setOwnerRequestRecord]=useState<Review|null>(null);
  const [scheduleVerified,setScheduleVerified]=useState(false);
  const verified=useRef(false);
  const [job,setJob]=useState<Job|null>(null);
  const [scheduling,setScheduling]=useState<SchedulingStatus|null>(null);
  const [acceptedAnswer,setAcceptedAnswer]=useState<{project:string;summary:string}|null>(null);
  const [busy,setBusy]=useState(true);
  const [workRole,setWorkRole]=useState('');
  const [error,setError]=useState('');
  const [startVersion,setStartVersion]=useState<string|null>(null);
  const [consent,setConsent]=useState(false);
  const [prepared,setPrepared]=useState<{version:string;receipt:string;plan:LabPlan}|null>(null);
  const active=useRef<AbortController|null>(null);
  const posting=useRef(false);
  const announced=useRef('');
  const load=useCallback(async(version?:string,summaryVersion?:string,quiet=false)=>{
    if(posting.current)return;
    if(version!==undefined && !verified.current)return;
    active.current?.abort();
    const request=new AbortController();
    active.current=request;posting.current=version!==undefined;
    verified.current=false;setScheduleVerified(false);
    if(!quiet){setBusy(true);setRecord(null);setJob(null);setScheduling(null);}
    setError('');setStartVersion(null);setConsent(false);
    try {
      const submitted=version!==undefined && summaryVersion===undefined?
        jobFor(await writeLab<Job>(path+'/jobs',{review_version:version,allow_role_projection:true}),project,version):null;
      const r=summaryVersion!==undefined?await writeLab<Review>(path+'/summary',{review_version:version,summary_version:summaryVersion,allow_role_projection:true}):
        await readLab<Review>(path,request.signal);
      check(r,project);
      if(version!==undefined && version!==r.review_version)throw new Error('审阅回执版本与提交版本不匹配');
      if(request.signal.aborted)return;
      setOwnerRequestRecord(r);
      const schedule=await readLab<SchedulingStatus>(path+'/scheduling-status',request.signal);
      checkSchedulingStatus(schedule,project,r.review_version);
      const rows=schedule.jobs as Job[];
      if(submitted && !rows.some(row=>row.job_id===submitted.job_id))throw new Error('调度说明缺少刚登记的原工单');
      if(!request.signal.aborted){
        if(!Array.isArray(rows) || rows.some(j=>j?.project_id!==project))throw new Error('后台工单归属无效');
        const current=rows.filter(j=>j.review_version===r.review_version);
        if(current.length>1)throw new Error('本轮出现重复工单，需核对');
        const activeJob=current.length?jobFor(current[0],project,r.review_version):null;
        setRecord(r);setJob(activeJob);setScheduling(schedule);
        verified.current=true;setScheduleVerified(true);
        if(!activeJob && version===undefined && r.can_start && r.phase==='not_started' && r.state==='empty')setStartVersion(r.review_version);
      }
    } catch(e) {
      if(!request.signal.aborted)setError(String(e));
    } finally {
      if(!request.signal.aborted){posting.current=false;setBusy(false);}
    }
  },[path,project]);
  useEffect(()=>()=>{active.current?.abort();posting.current=false;},[project]);
  useEffect(()=>{void load();},[load,revision]);
  useEffect(()=>{
    const awaitingWake=acceptedAnswer?.project===project && acceptedAnswer.summary===job?.decision?.summary_receipt && job.state==='completed';
    if(error || job?.project_id!==project || (!awaitingWake && !['queued','running','waiting','needs_reconciliation'].includes(job.state)))return;
    const timer=window.setTimeout(()=>{void load(undefined,undefined,true);},job.state==='needs_reconciliation'?10000:2000);
    return ()=>window.clearTimeout(timer);
  },[job,error,project,load,acceptedAnswer]);

  const actionsReady=scheduleVerified && !busy && !error && record?.project_id===project &&
    scheduling?.project_id===project && scheduling.review_version===record.review_version;
  const ownerRequests=ownerRequestRecord?.project_id===project?ownerRequestRecord:null;
  const receipt=record?.summary_receipt;
  const deliveryIntents=record?.user_delivery_intents;
  const latestDeliveryIntent=deliveryIntents?.[deliveryIntents.length-1];
  const d=job?.decision;
  const decision=d && receipt && d.summary_receipt===receipt && d.project===project && d.version===record?.review_version &&
    d.closed===false && d.authorized_to_execute===false && Object.hasOwnProperty.call(actions,d.action)?d:null;
  const canSummarize=actionsReady && !job && record?.phase==='primary_assigned' && record.state==='awaiting_summary' && record.can_summarize===true && record.summary===null &&
    typeof record.summary_version==='string' && /^[a-f0-9]{64}$/.test(record.summary_version);
  const jobPlan=job?.plan;
  const intraday=jobPlan?.kind==='intraday_review_preview' && receipt===jobPlan.summary_receipt &&
    decision?.action==='plan_review_needed'?jobPlan.preview:null;
  const rolePreview=jobPlan?.kind==='role_design_preview' && receipt===jobPlan.summary_receipt && decision?jobPlan.preview:null;
  const plan=jobPlan && !jobPlan.kind && receipt && record && jobPlan.summary_receipt===receipt &&
    (record.can_prepare_plan || jobPlan.project_id===project && (decision?.action==='prepare_plan' ||
      jobPlan.understanding_provenance?.origin==='role_team_design_v1')) ? jobPlan :
    (record && prepared?.version===record.review_version && prepared.receipt===receipt ? prepared.plan:null);
  useEffect(()=>{
    if(plan?.project_id!==project || announced.current===plan.plan_hash)return;
    announced.current=plan.plan_hash;
    onChanged?.();
  },[onChanged,plan,project]);
  const canPreview=actionsReady && !job && record?.project_id===project && record.can_prepare_plan===true &&
    record.summary?.next_step==='prepare_plan' && typeof receipt==='string' && /^[a-f0-9]{64}$/.test(receipt);
  async function previewPlan(){
    if(!canPreview || !record || !receipt || plan || posting.current)return;
    active.current?.abort();
    const request=new AbortController();
    active.current=request;posting.current=true;setBusy(true);setError('');
    try{
      const child=await writeLab<LabPlan>(path+'/plan',{review_version:record.review_version,summary_receipt:receipt});
      if(request.signal.aborted)return;
      if(!planFor(child,project,record.review_version,receipt))throw new Error('计划预览回执无效');
      setPrepared({version:record.review_version,receipt,plan:child});
    }catch(e){
      if(!request.signal.aborted){setError(String(e));setRecord(null);}
    }finally{
      if(!request.signal.aborted){posting.current=false;setBusy(false);}
    }
  }
  return <section className="rl-plan" aria-label="团队审阅" aria-busy={busy}>
    <div className="rl-conversation-title"><h3>团队审阅</h3>
      <button type="button" className="rl-command" aria-label="刷新团队审阅" title="刷新团队审阅"
        disabled={busy} onClick={()=>void load()}><RefreshCw size={16}/></button></div>
    {busy && <p role="status">{posting.current?'正在提交请求…':'正在读取审阅记录…'}</p>}
    {error && <p role="alert" className="rl-warning">{error}</p>}
    {!!ownerRequests?.owner_user_requests?.length && <section aria-label="负责人待答问题与答复"><h4>负责人待答问题与答复</h4>
      {!actionsReady && <p role="status">负责人请求已读取；调度与当前状态尚未核对，暂不能提交答复。</p>}
      {ownerRequests.owner_user_requests.map(request=><TeamOwnerUserAnswer key={project+ownerRequests.review_version+request.request_id}
        path={path} version={ownerRequests.review_version} summary={ownerRequests.summary_receipt} request={request}
        disabled={!actionsReady || ownerRequests.review_version!==record?.review_version}
        onAccepted={()=>{if(ownerRequests.summary_receipt)setAcceptedAnswer({project,summary:ownerRequests.summary_receipt});void load(undefined,undefined,true);}}/>)}
    </section>}
    {onChanged && <details><summary>目录方法参考与确认</summary><ResearchAssociationSelection key={project} project={project} revision={revision} onChanged={onChanged}
      disabled={!actionsReady||job?.state==='queued'||job?.state==='running'||job?.state==='waiting'||job?.state==='needs_reconciliation'}/></details>}
    {job?.project_id===project && <p role="status">{jobStates[job.state]}{job.reason && '：'+(jobReasons[job.reason]??job.reason)}</p>}
    {scheduling && <ResearchTeamScheduling value={scheduling} stageNames={ownerStageNames}/>}
    {record?.project_id===project && <fieldset disabled={!actionsReady} style={{border:0,padding:0,margin:0,minWidth:0}}><p role="status">{{not_started:'尚未派主任务',preparing:'负责人正在准备派工，协助可继续',primary_assigned:'首轮任务已发布'}[record.phase]} · {label(record.state)}</p>
      {record.reason && <p>{record.reason}</p>}
      {record.summary && <section aria-label="阶段与计划状态">
        <p>本轮汇总属于阶段交付；原题是否完成仍需核对，结项由你决定。</p>
        <dl className="rl-bindings"><dt>当前推进</dt><dd>{routes[record.summary.next_step]}</dd>
          <dt>正式计划</dt><dd>{plan?'已形成计划，审批与运行状态见计划区':'尚未形成正式待审计划'}</dd>
          <dt>方法样例</dt><dd>{record.tasks.some(t=>t.role==='method' && !!t.prototypes?.length)?
            '已有样例记录，具体状态见方法任务；样例不等于正式研究结果':'当前方法任务未记录样例试跑产物'}</dd>
        </dl>
      </section>}
      {(record.initial_answer || record.minimum_delivery) && <dl className="rl-bindings">
        {record.initial_answer && <><dt>负责人初答</dt><dd>{record.initial_answer}</dd></>}
        {record.minimum_delivery && <><dt>负责人本轮最低交付</dt><dd>{record.minimum_delivery}</dd></>}
      </dl>}
      {latestDeliveryIntent && <section aria-label="本题交付要求与阶段交付">
        <h4>本题交付要求与阶段交付</h4>
        <dl className="rl-bindings"><dt>原题</dt><dd>{latestDeliveryIntent.question}</dd>
          <dt>负责人此前阶段最低交付</dt><dd>{latestDeliveryIntent.stage_minimum_delivery}</dd></dl>
        {deliveryIntents!.map((intent,index)=><article className="rl-turn" key={intent.binding}>
          <h4>{index===deliveryIntents!.length-1?'当前用户交付要求':'此前用户交付要求'}</h4>
          <p>{intent.minimum_delivery}</p>
          <p>来源：{intent.source_kind==='authenticated_owner_intent'?'本人主动补充':'受托案例用户转录'}。该要求不授予正式计算或启动权限。</p>
        </article>)}
      </section>}

      {(startVersion || canSummarize) && <label className="rl-consent"><input type="checkbox" checked={consent}
        onChange={e=>setConsent(e.target.checked)}/>我同意发送本轮题面、目录与研究规格、角色意见；不发送快照数据行。</label>}
      {startVersion && <button type="button" className="rl-command" disabled={!consent}
        onClick={()=>void load(startVersion)}><Play size={16}/>启动团队审阅</button>}
      {(record.tasks.length>0 || !!record.owner_works?.length) && <section aria-label="角色工作区">
        <label>角色工作区 <select value={workRole} onChange={e=>setWorkRole(e.target.value)}>
          <option value="">选择角色</option>
          {Array.from(new Set(record.tasks.map(t=>t.role))).map(role=><option key={role} value={role}>{label(role)}</option>)}
          {!!record.owner_works?.length && <option value="lead">负责人</option>}
        </select></label>
        {workRole && <ul>{workRole==='lead'?record.owner_works?.map(owner=><li key={owner.owner_work_id}>
          <a href={'#owner-work-'+owner.owner_work_id}>{ownerStageNames[owner.stage_origin.stage]}</a> · {label(owner.state)}</li>):
          record.tasks.filter(t=>t.role===workRole).map(t=><li key={t.task_id}><a href={'#team-task-'+t.task_id}>{t.goal}</a>
            {' · '+(t.kind==='assistance'?'协助':'主任务')+' · '+label(t.status)}{t.reason && ' · '+t.reason}</li>)}</ul>}
      </section>}
      {record.tasks.map(t=><article className="rl-turn" key={t.task_id} id={'team-task-'+t.task_id} style={{scrollMarginTop:20}}>
        <h4>{label(t.role)}{t.kind==='assistance'?' · 协助':''} · {t.replaced_by?'已由后继任务接续':label(t.status)}</h4>
        <dl className="rl-bindings"><dt>任务</dt><dd>{t.goal}</dd>
          <dt>任务标识</dt><dd>{t.task_id.slice(0,8)}</dd>
          {t.predecessor_task_id && <><dt>接续原任务</dt><dd><TaskLink tasks={record.tasks} id={t.predecessor_task_id}/></dd></>}
          {t.replaced_by && <><dt>接续任务</dt><dd><TaskLink tasks={record.tasks} id={t.replaced_by}/></dd></>}
          {t.approach && <><dt>不同办法</dt><dd>{t.approach}</dd></>}
          {t.decision_use && <><dt>决定用途</dt><dd>{t.decision_use}</dd></>}
          {t.parent_origin?.kind==='owner_stage'?<><dt>协助对象</dt><dd><a href={'#owner-work-'+t.parent_origin.owner_work_id}>负责人{ownerStageNames[t.parent_origin.stage_origin.stage]}</a></dd></>:
            t.parent_task_id && <><dt>协助对象</dt><dd>{record.tasks.find(task=>task.task_id===t.parent_task_id)?.goal??'原任务'}</dd></>}
          <dt>完成判据</dt><dd>{t.completion_criteria}</dd>
          <dt>依赖</dt><dd>{t.depends_on.map(id=>record.tasks.find(task=>task.task_id===id)?.goal??id).join('、') || '无'}</dd>
          {t.reason && <><dt>原因</dt><dd>{t.reason}</dd></>}
          <dt>审阅意见</dt><dd>{t.opinion || '暂无意见'}</dd></dl>
        {<TaskNote role={t.role} key={project+record.review_version+t.task_id}
          project={project} version={record.review_version} taskId={t.task_id}/>}
        {t.repair && <section aria-label="专员回件修订">
          {t.status==='stopped' && ['hold','no_progress'].includes(t.repair.status) && record.stalled_reviews?.some(item=>
            item.status==='accepted' && item.affected_task_ids.includes(t.task_id))?
            <><p>历史修订记录 · 已由负责人处置</p><p>{t.repair.status==='hold'?'原回件暂留处理':'原回件重复拒因，未获采纳'}</p></>:
            <p>{({rejected:'等待原专员修订',claimed:'等待专员修订回件',accepted:'专员已修订回件',
              hold:'专员暂留处理',no_progress:'重复拒因待负责人协调'})[t.repair.status]}</p>}
          {t.repair.reason && <p>{t.repair.reason}</p>}
          {t.repair.reopen_when && <p>接回条件：{t.repair.reopen_when}</p>}
        </section>}
        {!!t.peer_messages?.length && <section aria-label="协助来回记录">
          {t.peer_messages.map(message=><div key={message.message_id}>
            <p>{message.kind==='peer_reassignment'?'收到负责人协助改派':message.kind==='peer_disposition'?'收到负责人协助处置':message.kind==='peer_failure'?
              '协助回件未通过核验':message.repair_of_failure?'协助角色已修订回信':'收到协助回信'}</p>
            <p>{message.text}</p>
          </div>)}
        </section>}
        {t.needs_peer_review && <p>阶段交件后收到新的协助消息，待负责人审阅。</p>}
        {!!t.progress_repairs?.length && <section aria-label="进度修订记录">
          {t.progress_repairs.map(item=><p key={item.repair_binding}>
            {item.action_kind==='ask_role'?'协助请求中的续办进度':'已应用修订进度'}</p>)}
        </section>}
        {!!t.prototypes?.length && <PrototypeVersions versions={t.prototypes}/>}
      </article>)}
      {(!!record.owner_works?.length || !!record.local_handoffs.length) && <section aria-label="负责人持续工作"><h4>负责人持续工作</h4>
        {record.owner_works?.map(owner=><article className="rl-turn" id={'owner-work-'+owner.owner_work_id} key={owner.owner_work_id}>
          <h4>{ownerStageNames[owner.stage_origin.stage]} · {ownerStates[owner.state]}</h4>
          {owner.stall && <details style={{overflowWrap:'anywhere'}}><summary>停滞处置来源</summary>
            <p>同一负责人、同一任务；事项{owner.stall.state==='resolved'?'已由阶段决定接回':owner.stall.state==='paused'?'已暂停':'仍在处理中'}。</p>
            <p>处置输入中的最低交付：{owner.stall.minimum_delivery??'当时尚未形成，保留原问题待负责人对齐'}</p>
            <p>原停滞步骤：<a href={'#owner-step-'+owner.stall.source.step_binding}>{owner.stall.source.step_binding}</a></p>
            <p>原结果：{owner.stall.source.result_binding}</p>
          </details>}
          <TaskNote key={project+record.review_version+owner.owner_work_id} role="lead" project={project} version={record.review_version} taskId={owner.owner_work_id}/>
          <p>已接回协助消息：{owner.peer_messages.length} 条</p>
          {owner.steps.map((step,index)=><section id={'owner-step-'+step.step_binding} key={step.step_binding} aria-label={'负责人步骤 '+(index+1)}>
            <p>步骤 {index+1}：{step.status==='claimed'?'等待原票回件':step.status==='accepted'?'本步回件已保存':
              step.status==='no_progress'?'未见新进展':'回件未通过核验'}</p>
            {step.output_kind==='review_work' && <section aria-label="负责人阶段实审">
              <p>{step.value.reason}</p>
              {step.value.items.map(item=><div key={item.task_id}><p>{label(item.role)} · {outcomes[item.outcome]}：{item.reason}</p>
                <details><summary>审阅依据</summary><p>{item.basis}</p></details></div>)}
            </section>}
            {step.output_kind==='assign_work' && <section aria-label="负责人后续独立派工">
              <p>{step.value.reason}</p>
              <ul>{step.value.tasks.map(task=><li key={task.task_ref}>{label(task.role)}：{task.goal}；完成条件：{task.completion_criteria}</li>)}</ul>
            </section>}
            {step.output_kind==='ask_role' && <p>向{label(step.value.role)}求助：{step.value.question}；用途：{step.value.decision_use}</p>}
            {step.output_kind==='stall_disposition' && <section aria-label="负责人停滞处置预览">
              <h5>{step.value.action==='exit_brief'?'退出简报建议':'暂停处置'}</h5><p>{step.value.reason}</p>
              <dl><dt>已知</dt><dd>{step.value.known.map((item,i)=><p key={i}>{item.text}（依据：{item.refs.join('、')||'未附引用'}）</p>)}</dd>
                <dt>缺口</dt><dd>{step.value.gaps.join('；')}</dd><dt>实际尝试记录</dt><dd>{step.value.attempted_steps.map((id,i)=><p key={id}><a href={'#owner-step-'+id}>查看尝试 {i+1}</a></p>)}</dd>
                <dt>重开条件</dt><dd>{step.value.reopen_when}</dd></dl>
              {step.value.user_need && <p>待用户决定：{step.value.user_need.question}；用途：{step.value.user_need.decision_use}。答复后的接回仍待核验。</p>}
              <p>保留原任务与对话；退出建议须由用户决定结项。</p>
            </section>}
            {step.output_kind==='business_decision' && ('assignments' in step.value?
              <p>负责人初答：{step.value.initial_answer}；最低交付：{step.value.minimum_delivery}；拟派 {step.value.assignments.length} 项主任务。</p>:
              'items' in step.value?<p>负责人汇总：审阅 {step.value.items.length} 项成果；{routes[step.value.next_step]}。{step.value.reason}</p>:
              step.value.action==='replace_task'?<p>完整接续任务：{label(step.value.new_task.role)} · {step.value.new_task.goal}；
                完成判据：{step.value.new_task.completion_criteria}；不同办法：{step.value.new_task.approach}；用途：{step.value.new_task.decision_use}。</p>:
              <p>{owner.stage_origin.stage==='supplement_review'?
                supplementActions[step.value.action as keyof typeof supplementActions]:
                Object.hasOwnProperty.call(peerReviewActions,step.value.action)?
                peerReviewActions[step.value.action as keyof typeof peerReviewActions]:
                coordinationActions[step.value.action as keyof typeof coordinationActions]}：{step.value.reason}</p>)}
            {step.application && <p>{step.output_kind==='business_decision'?'业务决定已实际应用':step.output_kind==='review_work'?'阶段实审已实际应用':step.output_kind==='assign_work'?'后续独立任务已实际登记':step.output_kind==='ask_role'?'协助请求已登记':step.output_kind==='stall_disposition'?'处置已保存，保留原任务':'本人工作记录已保存'}</p>}
            {step.safe_errors?.issues.map((issue,i)=><p key={i}>{issue.rule==='schema_validation'?'字段未通过当前契约核对':
              issue.rule==='unchanged_owner_step'?'未见新依据或不同办法':'业务或材料范围核对未通过'}</p>)}
          </section>)}
        </article>)}
        <ResearchLocalHandoffs items={record.local_handoffs}/>
      </section>}
      {!!record.peer_update_reviews?.length && <section aria-label="阶段后协助更新复核"><h4>阶段后协助更新复核</h4>
        {record.peer_update_reviews.map(item=><article className="rl-turn" key={item.binding}>
          <h4>{['pending','ready'].includes(item.status)?'负责人增量复核待续作':
            item.status==='waiting'?'负责人等待协助或阶段输入':
            item.status==='no_progress'?'增量复核尚未取得新进展':
            item.status==='claimed'?'等待负责人增量复核回件':item.status==='rejected'?'增量复核回件未通过核验':
            item.decision?.action==='maintain'?'负责人已审阅并维持原成果':
            item.decision?.action==='request_revision'?(item.current?'等待原角色局部复核':'负责人已要求原角色局部复核'):
            item.decision?.action==='accept_revision'?'修订已通过负责人审核':'增量复核暂留'}</h4>
          <p>任务：<TaskLink tasks={record.tasks} id={item.source.task_id}/></p>
          {item.origin.kind==='owner_work' && item.origin.owner_work_id &&
            <p><a href={'#owner-work-'+item.origin.owner_work_id}>负责人持续复核记录</a></p>}
          <p>原成果：{item.source.old_work_id.slice(0,8)}；本次新消息：{item.source.updates.length} 条</p>
          {item.new_work_id && <p>复核成果：{item.new_work_id.slice(0,8)}</p>}
          {item.decision && <p>{item.decision.reason}</p>}
          {item.decision?.focus && <p>复核问题：{item.decision.focus}</p>}
          {item.decision?.decision_use && <p>决定用途：{item.decision.decision_use}</p>}
          {item.decision?.reopen_when && <p>接回条件：{item.decision.reopen_when}</p>}
          {item.revision_decision && <section aria-label="原局部复核要求">
            <p>原复核要求：{item.revision_decision.focus}</p>
            <p>原决定用途：{item.revision_decision.decision_use}</p>
          </section>}
          {item.continued_by && <p>保留原暂留，已有新事实续审。</p>}
          {item.reopen && <p>本次续审依据：{item.reopen.facts.updates.length} 条实际新增协助消息；原暂留记录保留。</p>}
          {item.repair && <section aria-label="负责人增量复核修订">
            <p>{item.repair.status==='accepted'?'负责人已修订增量复核决定':repairStates[item.repair.status]}</p>
            {item.repair.reason && <p>{item.repair.reason}</p>}
            {item.repair.reopen_when && <p>接回条件：{item.repair.reopen_when}</p>}
          </section>}
          <details><summary>复核来源</summary><dl className="rl-bindings">
            {item.origin.kind==='owner_work'?<>
              <dt>来源记录</dt><dd><code>{item.origin.source_binding}</code></dd>
              {item.origin.owner_result_binding && <><dt>业务结果记录</dt>
                <dd><code>{item.origin.owner_result_binding}</code></dd></>}
            </>:<>
              <dt>原审阅记录</dt><dd><code>{item.origin.claim_binding}</code></dd>
              {item.origin.repair_binding && <><dt>修订记录</dt>
                <dd><code>{item.origin.repair_binding}</code></dd></>}
            </>}
          </dl></details>
        </article>)}
      </section>}
      {!!record.owner_helper_terminals?.length && <section aria-label="协助待负责人处置"><h4>协助待负责人处置</h4>
        {record.owner_helper_terminals.map(item=><article className="rl-turn" key={item.message_id}>
          <h4>{label(item.role)} · {item.status==='hold'?'本人暂留':'补正未取得新进展'}</h4>
          <p><TaskLink tasks={record.tasks} id={item.task_id}/> · <a href={'#owner-work-'+item.parent_origin.owner_work_id}>原负责人工作记录</a></p>
          {item.hold_opinion && <dl><dt>暂留理由</dt><dd>{item.hold_opinion.reason}</dd><dt>重开条件</dt><dd>{item.hold_opinion.reopen_when}</dd></dl>}
          {item.safe_errors && <p>本人补正未通过相同合同核对，已保留拒因与尝试记录。</p>}
          <p>原请求与未决项保留，尚未形成停止或改派决定；独立工作可继续。</p>
          <details style={{overflowWrap:'anywhere'}}><summary>终态来源</summary><p>原请求：{item.request_id}</p>
            <p>实际修订：{item.claim_binding}</p><p>实际终态：{item.result_binding}</p></details>
        </article>)}
      </section>}
      {!!record.stalled_reviews?.length && <section aria-label="负责人停滞处置"><h4>负责人停滞处置</h4>
        {record.stalled_reviews.map(item=><article className="rl-turn" key={item.binding}>
          <h4>{item.status==='accepted'?(item.decision?.action==='replace_task'?
            item.task_kind==='assistance'?'负责人已改派这项协助':'负责人已安排后继任务':
            item.task_kind==='assistance'?'负责人已停止这项协助':'负责人已停止受影响分支'):stalledStates[item.status]}</h4>
          <dl className="rl-bindings"><dt>原处理记录</dt><dd>{item.source.terminal_status==='hold'?'原专员暂留回件':'原专员修订重复拒因'}</dd>
            {item.reason && <><dt>处置说明</dt><dd>{item.reason}</dd></>}
            {item.status!=='accepted' && <><dt>候选范围</dt><dd>{item.candidate_task_ids.map((id,index)=><Fragment key={id}>
              {index>0?'、':''}<TaskLink tasks={record.tasks} id={id}/></Fragment>)}</dd></>}
            <dt>实际影响任务</dt><dd>{item.status==='accepted'?item.affected_task_ids.map((id,index)=><Fragment key={id}>
              {index>0?'、':''}<TaskLink tasks={record.tasks} id={id}/></Fragment>):'尚无已接受处置'}</dd>
            {item.successor_task_id && <><dt>新建接续任务</dt><dd><TaskLink tasks={record.tasks} id={item.successor_task_id}/></dd></>}
            {item.decision?.action==='replace_task' && <><dt>不同办法</dt><dd>{item.decision.new_task.approach}</dd>
              <dt>决定用途</dt><dd>{item.decision.new_task.decision_use}</dd>
              <dt>明确接续的依赖</dt><dd>{item.decision.redirects.length?item.decision.redirects.map((redirect,index)=><Fragment key={redirect.task_id}>
                {index>0?'、':''}<TaskLink tasks={record.tasks} id={redirect.task_id}/></Fragment>):'无'}</dd></>}
          </dl>
          {item.origin.kind==='owner_work' && item.origin.owner_work_id && <p><a href={'#owner-work-'+item.origin.owner_work_id}>负责人持续裁决记录</a></p>}
          <details style={{overflowWrap:'anywhere'}}><summary>裁决来源</summary>
            <p>原专员请求：{item.source.request_binding}</p><p>原处置结果：{item.source.terminal_result_binding}</p>
            {item.application && <p>实际应用记录：{item.application.binding}</p>}
            {item.origin.kind==='owner_work'?<><p>来源快照：{item.origin.source_binding}</p>
              {item.origin.owner_result_binding && <p>实际裁决：{item.origin.owner_result_binding}</p>}
              {item.legacy_receipts?.map(debt=><p key={debt.claim_binding}>承接旧{debt.kind==='review'?'裁决':'修订'}：{debt.claim_binding}
                {debt.result_binding && <>；结果：{debt.result_binding}</>}</p>)}</>:
              <><p>历史裁决：{item.origin.claim_binding}</p>{item.origin.repair_binding && <p>实际修订：{item.origin.repair_binding}</p>}</>}
          </details>
          {item.status==='accepted' && <p>{item.decision?.action==='replace_task'?
            item.task_kind==='assistance'?'原求助请求保留，新承办按负责人明确方案继续协助。':
            '原任务保留，新任务按负责人明确方案接续。':item.task_kind==='assistance'?
            '协助任务已停止，原求助方自行接回；原失败与未决交付保留。':'受影响分支已停止，课题保留未决交付。'}</p>}
          {item.repair && <section aria-label="负责人处置修订">
            <p>{item.repair.status==='accepted'?'负责人已修订处置决定':repairStates[item.repair.status]}</p>
            {item.repair.reason && <p>{item.repair.reason}</p>}
            {item.repair.reopen_when && <p>接回条件：{item.repair.reopen_when}</p>}
          </section>}
        </article>)}
      </section>}
      {record.coordinations.length>0 && <section aria-label="负责人执行中协调"><h4>负责人执行中协调</h4>
        {record.coordinations.map(c=><article className="rl-turn" key={c.case_id}>
          <h4>{coordinationStates[c.state]}</h4>
          <dl className="rl-bindings"><dt>发起任务</dt><dd>{record.tasks.find(t=>t.task_id===c.task_id)?.goal}</dd>
            <dt>协调需求</dt><dd>{c.requirement}</dd><dt>交付影响</dt><dd>{c.impact}</dd>
            <dt>相关任务</dt><dd>{c.related_task_ids.map(id=>record.tasks.find(t=>t.task_id===id)?.goal).join('、')}</dd>
            {c.decision && <><dt>负责人决定</dt><dd>{coordinationActions[c.decision.action]}：{c.decision.reason}</dd></>}
            {c.reason && <><dt>待处理原因</dt><dd>{c.reason}</dd></>}
            {c.repair && <><dt>负责人协调修订</dt><dd>{c.repair.status==='accepted'?'负责人已修订协调决定':repairStates[c.repair.status]}</dd>
              {c.repair.reason && <><dt>暂留原因</dt><dd>{c.repair.reason}</dd></>}
              {c.repair.reopen_when && <><dt>接回条件</dt><dd>{c.repair.reopen_when}</dd></>}</>}
          </dl>
        </article>)}
      </section>}
      {([['负责人汇总返工',record.summary_repair,'负责人已修订汇总']] as const).map(([title,repair,accepted])=>
        repair && <section key={title} aria-label={title}><h4>{title}</h4>
          <p>{repair.status==='accepted'?accepted:repairStates[repair.status]}</p>
          {repair.reason && <p>{repair.reason}</p>}
          {repair.reopen_when && <p>接回条件：{repair.reopen_when}</p>}
        </section>)}
      {canSummarize &&
        <button type="button" className="rl-command" disabled={!consent} onClick={()=>void load(record.review_version,record.summary_version!)}>
          <ClipboardList size={16}/>请求负责人汇总</button>}
      {record.summary && <section aria-label="负责人汇总建议"><h4>负责人汇总建议</h4>
        {record.summary.items.map(i=><article key={i.task_id} className="rl-turn">
          <h4>{label(i.role)} · {outcomes[i.outcome]}</h4>
          <p>{record.tasks.find(task=>task.task_id===i.task_id)?.goal}</p>
          <dl className="rl-bindings"><dt>理由</dt><dd>{i.reason}</dd>
            <dt>依据</dt><dd>{Array.isArray(i.basis)?i.basis.join('、'):i.basis}</dd>
            {(i.plan_readiness || i.delivery) && <>
              <dt>计划准备度</dt><dd>{i.plan_readiness && Object.hasOwnProperty.call(readinessLabels,i.plan_readiness)?
                readinessLabels[i.plan_readiness]:'未记录'}</dd>
              <dt>本任务交付</dt><dd>{i.delivery && Object.hasOwnProperty.call(deliveryLabels,i.delivery.status)?
                deliveryLabels[i.delivery.status]:'未记录'}</dd></>}
          </dl>
        </article>)}
        <dl className="rl-bindings"><dt>建议下一步</dt><dd>{routes[record.summary.next_step]}</dd>
          <dt>路线理由</dt><dd>{record.summary.reason}</dd></dl>
        {decision && receipt && job?.state==='completed' && !plan && (!job.plan || job.plan.kind==='role_design_preview') &&
          <ResearchUserDeliveryIntent key={project+receipt} path={path} version={record.review_version} summary={receipt}
            onAccepted={()=>{setAcceptedAnswer({project,summary:receipt});void load(undefined,undefined,true);}}
            onRefresh={()=>void load(undefined,undefined,true)}/>}
        {decision && receipt && job?.state==='completed' && !!record.clarification_questions?.length &&
          <section aria-label="向团队确认研究意图"><h4>向团队确认研究意图</h4>
            {record.clarification_questions.map(task=><TeamClarificationAnswer key={receipt+task.task_id}
              path={path} version={record.review_version} summary={receipt} task={task}
              onAccepted={()=>{setAcceptedAnswer({project,summary:receipt});void load(undefined,undefined,true);}}/>)}
          </section>}
        <ResearchExitBrief brief={record.summary.exit_brief} binding={record.summary_version}
          stopped={record.summary.next_step==='stop_round'}>
          {decision?.action==='exit_brief' && <ResearchEarlyEnd key={project+decision.binding}
            project={project} version={decision.version} summary={decision.summary_receipt} decision={decision.binding}
            evidenceBinding={record.summary_version!}/>}
        </ResearchExitBrief>
        {decision && receipt && job?.state==='completed' && !!record.material_requests?.length &&
          <section aria-label="正式计划待补材料"><h4>正式计划待补材料</h4>
            <p>任务交付与正式计划准备分别核对；以下材料仍待补充。</p>
            {record.material_requests.map(request=><ResearchPlanMaterialSupplement key={request.request_id}
              request={request} decision={decision.binding}
              taskLabel={record.tasks.find(task=>task.task_id===request.branch)!.goal}
              onAccepted={()=>{setAcceptedAnswer({project,summary:receipt});void load(undefined,undefined,true);}}
              onRefresh={()=>void load(undefined,undefined,true)}/>)}
          </section>}
        {decision && <section aria-label="后台处置"><h4>{actions[decision.action]}</h4>
          {Object.entries(decision.gates).flatMap(([taskId,refs])=>Object.entries(refs).map(([ref,notes])=>
            <div key={taskId+':'+ref}><p>{record.tasks.find(task=>task.task_id===taskId)?.goal??taskId} · {ref==='user_answer'?'待澄清':ref}：{notes.join('；')}</p>
              {((ref==='user_answer' && decision.action==='ask_user') || (ref==='dataset' &&
                ['wait_material','exit_brief','round_stopped'].includes(decision.action))) && /^[0-9a-f]{64}$/.test(decision.binding) &&
                <ResearchTeamSupplement key={decision.binding+taskId+ref} material={ref} project={project} version={decision.version}
                  summary={decision.summary_receipt} decision={decision.binding} branch={taskId}
                  publicRecords={record.local_handoffs}
                  onChanged={()=>void load(undefined,undefined,true)}/>}
            </div>))}
        </section>}
        {intraday && <section aria-label="日内方案预览"><h4>日内方案预览</h4>
          <p>仅供审阅，未获执行权限。</p>
          <dl className="rl-bindings"><dt>预览指纹</dt><dd><code>{intraday.preview_hash}</code></dd>
            <dt>比较方法</dt><dd>{intraday.paired_input?'窗口内配对收益':'前后两段分别配对收益'}</dd>
            {intraday.recipe.operations.slice(1).map(op=>op.op==='peer_aggregate' &&
              <Fragment key={op.metric}><dt>拟用汇总</dt><dd>{metricLabels[op.metric]}（仅纳入有效配对）</dd></Fragment>)}
            {(intraday.paired_input?[["观察窗口",intraday.paired_input]] as const:
              [["前段",intraday.ordered_inputs!.earlier],["后段",intraday.ordered_inputs!.later]] as const).map(([title,w])=>
              <Fragment key={title}><dt>{title}</dt><dd>{w.day} {w.start_close} 至 {w.end_close}</dd>
                <dt>参考与对照</dt><dd>{w.anchor} / {w.peers.join('、')}</dd>
                <dt>最低覆盖</dt><dd>{new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2}).format(w.minimum_coverage)}</dd>
                <dt>证据回件</dt><dd>{w.inputs.map(i=><div key={i.result_ref}><code>{i.result_ref}</code></div>)}</dd></Fragment>)}
          </dl></section>}
        {rolePreview && <section aria-label="只读研究设计"><h4>研究设计 · 暂不可执行</h4>
          <ResearchDesignDetails design={rolePreview.design}/>
          {rolePreview.readiness ? <dl>{(Object.keys(designCheckNames) as (keyof DesignReadiness)[]).map(key=>{
            const check=rolePreview.readiness![key];
            return <Fragment key={key}><dt>{designCheckNames[key]}</dt><dd>{designCheckStates[check.status]}
              {check.reasons.length>0 && <ul>{check.reasons.map(reason=><li key={reason}>{designBlockers[reason]??reason}</li>)}</ul>}
            </dd></Fragment>;
          })}</dl> : <p>本版本未记录分项检查，不能由缺算子推断数据状态。</p>}
          <p>这些检查不授权正式计算；合成样例也不构成正式研究观测。</p>
          <ul>{rolePreview.blockers.map((code,index)=><li key={index}>{designBlockers[code]??code}</li>)}</ul>
        </section>}
        {plan ? <div><p>计划指纹：<code>{plan.plan_hash}</code></p>
          {plan.project_id===project?<p>本课题待审计划已生成，请在下方核对。</p>:
            <a href={'/?tool=research-lab&project='+encodeURIComponent(plan.project_id)}>查看子课题计划</a>}</div> :
          canPreview && <button type="button" className="rl-command" disabled={busy} onClick={()=>void previewPlan()}>
            <Eye size={16}/>预览子课题计划</button>}
      </section>}</fieldset>}
  </section>;
}
