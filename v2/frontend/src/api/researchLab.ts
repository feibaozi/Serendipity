export interface HistoryDataset {
  symbols: string[]; start: string; end: string; calendar_count: number;
  snapshot_sha256: string; method: string; lookback: number; threshold: number; horizon: number;
}
export interface HistoryAsset {
  asset_id: string; kind: 'historical_reference'; dataset: HistoryDataset;
  conclusion_type: string; sample_count: number;
}
export interface HistoryDetail {
  asset_id: string; kind: 'historical_reference'; dataset: HistoryDataset;
  bundle: {execution_status: string; conclusion_type: string; validation_status: string;
    summary: string; sample_count: number; limitations: string[];
    findings: {value: number; unit: string; interval: number[] | null}[]};
  provenance: {files: Record<string,string>; source_attempt_id: string; source_mode: string; reporting_sha256: string | null};
}
export interface LabProject {
  project_id: string; original_text: string; status: string; epoch: number; plan_available: boolean;
}
export async function readLab<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v2/research-lab/${path}`, {signal});
  if (!response.ok) throw new Error(response.status === 409 ? '资产完整性或研究状态校验失败' : `读取失败（${response.status}）`);
  return response.json() as Promise<T>;
}
export const labArtifactUrl = (id: string, name: string) =>
  `/api/v2/research-lab/assets/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(name)}`;

export interface LabDataset {
  dataset_id: string; symbols: string[]; calendar: string[];
  available_time: string; volume_unit: string; adjustment: string;
  research_allowed: boolean; external_allowed: boolean;
}
export interface LabDataSummary {
  dataset_id:string;source_label:string|null;symbols:string[];start:string;end:string;calendar_count:number;
  status:string;diagnostics_state:string;facts_state:string;research_allowed:boolean;external_allowed:boolean;
  preview_hash:string|null;registered:boolean;
}
export interface LabDataCatalogue {initialized:boolean;items:LabDataSummary[];previews:LabDataSummary[]}
export interface LabMaterial {
  material_id:string;label:string;sha256:string;bytes:number;symbols:string[];calendar:string[];calendar_basis:string;current_file_checked:false;
}
export interface LabSourceSemantics {
  source_label:string;source_basis:string;confirmed:boolean;research_allowed:boolean;
  volume_unit:'lot'|'share'|'unknown';adjustment:'close_times_factor'|'unknown';
  available_time:'source_verified'|'rule_inferred'|'unknown';availability_basis:string;
}
export interface LabSourceConfirmation {dataset_id:string;confirmed_by:string;manifest_sha256:string;semantics:LabSourceSemantics}
export interface LabRegistrationPreview {material_id:string;preview_hash:string;request_hash:string;can_confirm:boolean;detail:LabDataDetail;
  source_reuse?:Omit<LabSourceConfirmation,'semantics'>|null}
export interface LabDataDetail {
  kind:'registered_dataset'|'saved_preview';registered:boolean;dataset_id:string;status:string;
  source:LabDataset & {sha256:string;availability_basis:string};
  facts:{quality_ready:boolean|null;adjustment_verified:boolean;fields:string[];numeric_fields:string[]}|null;
  facts_state:string;diagnostics_state:string;current_file_checked:boolean;can_register:false;
  registration_admission:{ready:boolean;blockers:string[];scope:string};
  metric_capabilities:Array<{metric_id:string;version:number;ready:boolean;blockers:string[];
    potential_observations:number;valid_observations:number|null;assessment:string}>;
  method_admissions:Array<{method_id:string;ready:boolean;blockers:string[];warnings:string[];
    execution_available:boolean;potential_observations:number;valid_observations:number|null;admission_hash:string}>;
  diagnostics:{rows:number;bytes:number;fields:string[];numeric_fields:string[];missing_fields:string[];invalid_types:string[];
    checks_complete:boolean;quality_ready:boolean;duplicate_keys:number|null;invalid_key_rows:number|null;
    invalid_dates:number|null;out_of_calendar_rows:number|null;invalid_numbers:Record<string,number>|null;
    actual_symbols:string[]|null;rows_per_symbol:Record<string,number>|null;missing_rows:number|null}|null;
  semantics:{source_label:string;source_basis:string;confirmed:boolean;research_allowed:boolean;
    volume_unit:string;adjustment:string;available_time:string;availability_basis:string}|null;
  calendar_basis:string|null;semantics_origin:string|null;pending_confirmations:string[];warnings:string[];
  preview:{preview_hash:string;dataset_id:string;snapshot_sha256:string;source_hash:string;facts_hash:string;status:string}|null;
}
export type ReplyTarget = 'population' | 'signal' | 'outcome' | 'decision_time' | 'metric' | 'narrative.purpose' | 'narrative.requested_mode';
export interface LabSlot {
  origin: 'user_explicit' | 'suggested' | 'unresolved';
  value: string | string[] | Record<string,unknown> | null;
  evidence: Array<{turn_id: string; quote: string}>;
}
interface LabUnderstandingBase {
  minimum_delivery?:string|null;
  narrative: {question: string; purpose: string; requested_mode: string;
    mechanism_hypothesis?: string; alternative_explanations?: string[]};
  population: LabSlot;
  issues: Array<{target: string; question: string}>;
}
export type LabUnderstanding=LabUnderstandingBase & (
  {metric:LabSlot} | {signal:LabSlot;outcome:LabSlot;decision_time:LabSlot});
export interface LabReceipt {
  grant_id?: string; request_key: string; status: string; mode: string;
  cost_micros: number | null; reserved_tokens: number; reserved_cost_micros: number | null;
  usage: {prompt_tokens: number; completion_tokens: number} | null;
  model?: string; error_type?: string; budget_breach?: boolean;
}
export interface LabDialogue {
  project_id: string; original_text: string; dataset_id: string; epoch: number;
  answers: string[]; status: string;
  proposal: {proposal_id: string; epoch: number; is_current: boolean; origin:string|null; understanding: LabUnderstanding} | null;
  receipts: LabReceipt[];
}
export interface LabIntentAlignment {
  project_id:string; epoch:number; original_text:string;
  proposal:{proposal_id:string;proposal_hash:string}|null;
  confirmation:{minimum_delivery:string;binding:string}|null;
  confirmed:boolean;
}
export interface LabPreview {
  project_id: string; epoch: number; preview_hash: string; packet_hash: string;
  route_hash: string; prompt_hash: string; external_payload: Record<string,unknown>;
  model: string; endpoint: string; mode: Record<string,unknown>; currency: string; cost_unit: string;
  max_calls: number; output_tokens: number; reserved_tokens: number;
  reserved_cost_micros: number | null; ttl_seconds: number; authorization_available: boolean;
}
export interface LabPlan {
  plan_hash:string; project_id:string; proposal_id:string; intent_proposal_id:string|null; dataset_id:string; epoch:number; status:string;program_hash?:string;
  source_hash:string; analysis_source_hash:string; capability_ref:string; execution_code_ref:string;
  approved:boolean; execution_started:boolean;
  execution_spec:(({symbols:string[];calendar:string[];lookback:number} & (
    {method:'daily_metric_description_v1'} | {method:'daily_volume_association_v1';threshold:number;horizon:number})) |
    {method:'registered_table_program_v1';schema_version:string;tool:unknown;program:unknown;source:unknown;inputs:unknown;output_schema:{name:string;dtype:string;meaning:string}[];budget:unknown;runtime:unknown}) | null;
  execution_budget:{seconds:number;memory_bytes:number;output_bytes:number;threads:number;max_attempts:number;
    model_calls_allowed:number;external_payloads_allowed:boolean};
  method_defaults:{missing_policy:string} & ({quantile_interpolation:'linear';sample_policy:'ratio_only'} |
    {block_days:number;bootstrap:number;seed:number;interval:string;effect_statistic:string;min_valid_draws:number}) | Record<string,never>;
  method_admission?:{ready:boolean;admission_hash:string;source_ref:string;profile_ref:string;scope_ref:string;registration_ref:string};
  understanding_provenance?:{origin:'archived_description_receipt_v1';handoff_hash:string;archive_sha256:string;
    grant_id:string;request_key:string;packet_hash:string;receipt_hash:string;imported_by:string;registration_ref:string} |
    {origin:'local_fixed_description_v1'|'local_fixed_association_v1';selection_hash:string;registration_ref:string} |
    {origin:'human_team_association_v1';project_id:string;epoch:number;review_version:string;summary_receipt:string;
      selection_hash:string;source_hash:string;registration_ref:string;admission_hash:string} |
    {origin:'role_team_design_v1';project_id:string;epoch:number;review_version:string;summary_receipt:string;
      design_hash:string;design:RoleDesign;source_hash:string;registration_ref:string;admission_hash:string};
  questions:Array<{target:string;question:string}>;
  blockers:Array<{layer:string;code:string;target:string}>;
  warnings:Array<{layer:string;code:string}>;
}
export interface RoleDesign {evidence_refs:string[];steps:string[];output:string;stop:string}
export interface LabPlanState {
  plan:LabPlan | null; current:boolean; reasons:string[];
  approval:{approval_id:string;plan_hash:string;confirmed_by:string;is_current:boolean;execution_started:boolean} | null;
}
export interface LabRun {
  chain_binding:{chain_id:string;round_number:number}|null;
  approval_id:string;plan_hash:string;status:'dispatching'|'succeeded'|'failed'|'cancelled';
  activity:'unverified'|'not_applicable'|'bound_not_live_verified';error_type:string|null;
  attempt_binding:{attempt_id:string;fingerprint:string}|null;execution_status:string|null;cancel_requested:boolean;can_cancel:boolean;
  receipt:{attempt_id?:string;status?:string;mode?:string;fingerprint?:string;elapsed_seconds?:number} | null;
}
export interface LabRuns {
  items:LabRun[];active_approval_id:string|null;can_start:boolean;reasons:string[];
  candidate_start_binding:{chain_id:string;round_number:number}|null;
  start_blocker:'handoff_missing'|'already_attempted'|'reservation_unknown'|'chain_unavailable'|null;
}
export interface LabRunResult {
  metric_observation_refs?:Array<{name:string;artifact_name:string;artifact_sha256:string}>;
  dataset:(Pick<HistoryDataset,'symbols'|'start'|'end'|'calendar_count'|'lookback'> & (
    {method:'daily_metric_description_v1';definition_ref:{metric_id:string;version:number;definition_hash:string}} |
    {method:'daily_volume_association_v1';threshold:number;horizon:number})) |
    {method:'registered_table_program_v1';dataset_id:string;tool_version:string;program_hash:string;source:Record<string,unknown>;inputs:Record<string,unknown>;runtime:unknown};
  table_preview?:{columns:{name:string;type:string}[];rows:Record<string,unknown>[];total_rows:number;shown_rows:number;truncated:boolean};
  result:Record<string,unknown>;
  bundle:(Omit<HistoryDetail['bundle'],'findings'> & {
    schema_version:'research_result_bundle_v1';
    findings:Array<{value:number|null;unit:string;interval:number[]|null}>;
  }) | (Omit<HistoryDetail['bundle'],'findings'|'sample_count'> & {
    schema_version:'research_description_bundle_v1';observation_count:number;unit:'multiple';
    statistics:Array<{stock_code:string;n:number;mean:number|null;median:number|null;min:number|null;q25:number|null;q75:number|null;max:number|null}>;
  }) | {schema_version:'registered_table_bundle_v1';method:'registered_table_program_v1';execution_status:'succeeded';
    tool_version:string;program_hash:string;source:Record<string,unknown>;output:{name:string;columns:unknown;rows:number;sha256:string};
    runtime:unknown;budget:unknown;steps:unknown[];summary:string;limitations:string[]};
  provenance:{project_id:string;approval_id:string;plan_hash:string;attempt_id:string;fingerprint:string;
    source_hash:string;analysis_source_hash:string;capability_ref:string;snapshot_sha256:string;
    execution_code_ref:string;reporting_sha256:string;execution_budget:LabPlan['execution_budget'];
    inputs:Record<string,string>;artifacts:Record<string,string>};
}
export interface LabFollowup {
  attempt_id:string;
  decision:'review_existing_evidence'|'ask_user'|'stop_no_proposals'|'stop_no_eligible_actions';
  selected_index:number|null;
  actions:Array<{
    proposal:{kind:'clarify'|'review_evidence'|'new_experiment';target_question:string;reason:string;decision_use:string};
    can_propose:boolean;can_execute:boolean;authorized_to_execute:boolean;blockers:string[];
  }>;
  evidence_refs:string[];
  compute_attempt_budget:number;
  external_payloads_allowed:boolean;
}
export interface LabResultReviewAuthorization {
  released:boolean;can_authorize:boolean;handoff_state:string|null;release_hash:string|null;blocked_reason:string|null;
}
export interface LabResultReviewAuthorizationReceipt {
  project_id:string;approval_id:string;attempt_id:string;plan_hash:string;created:boolean;
  authorization:LabResultReviewAuthorization;
}
export interface LabResultDialogueTurn {
  request_id:string;question:string;status:'pending'|'returned'|'rejected'|'unknown';
  reply:{answer:string;refs:string[];next_step:'answer'|'needs_material'|'needs_new_plan';reason:string}|null;
}
export interface LabResultDialogue {
  project_id:string;approval_id:string;attempt_id:string;plan_hash:string;
  supported:boolean;available:boolean;code:string|null;reason:string|null;turns:LabResultDialogueTurn[];
}
export interface LabResultDialogueReceipt {
  project_id:string;approval_id:string;attempt_id:string;plan_hash:string;turn:LabResultDialogueTurn;
}
export interface LabOwnerUserRequest {
  request_id:string;owner_work_id:string;owner_step_binding:string;kind:'intent'|'material'|'permission';
  question:string;reason:string;refs:string[];impact:string;scope:string|null;
  state:'pending'|'answered';answer:string|null;answer_receipt:string|null;
}
export function labResultReviewChainReason(code:string|null|undefined):string|null{
  if(!code?.startsWith('result_review_chain_'))return null;
  const reasons:Record<string,string>={result_review_chain_expired:'研究链已到期，当前不能进行新的模型发送。',result_review_chain_user_stop:'研究链已停止，当前不能进行新的模型发送。',
    result_review_chain_scope_changed:'研究范围已变化，当前不能沿旧范围发送。',result_review_chain_goal_answered:'研究链已停止，当前不能进行新的模型发送。',
    result_review_chain_data_missing:'研究链因资料不足停止，当前不能进行新的模型发送。',result_review_chain_no_progress:'研究链因无进展停止，当前不能进行新的模型发送。',
    result_review_chain_binding_changed:'研究链绑定已变化，当前不能沿旧绑定发送。',result_review_chain_budget_exhausted:'研究链当前不允许新的模型发送，请核对轮次与额度约束。',
    result_review_chain_authorization_required:'缺少有效的团队研究链授权，当前不能发送模型。'};
  return reasons[code]??`当前研究链不允许新的模型发送（${code}）。`;
}
export const labRunArtifactUrl=(project:string,approval:string,name:string)=>
  `/api/v2/research-lab/projects/${encodeURIComponent(project)}/runs/${encodeURIComponent(approval)}/artifacts/${encodeURIComponent(name)}`;
export async function writeLab<T>(path: string, body: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v2/research-lab/${path}`, {
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),
    });
  } catch {
    throw new Error('提交结果待核实，请刷新记录；不会自动重试。');
  }
  if (!response.ok) throw new Error(response.status===409 ? '研究状态、数据或授权已变更，请刷新记录并重新预览。' :
    response.status===403 ? '仅限本机操作本人课题。' : response.status===404 ? '服务尚未加载该接口。' : `提交失败（${response.status}）`);
  return response.json() as Promise<T>;
}
