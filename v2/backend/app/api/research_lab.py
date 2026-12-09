"""Local research entry points. Importing/GET never initializes storage."""
import sqlite3
import json
import getpass
import time
from contextlib import ExitStack
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Path,Request
from pydantic import Field, field_validator
from pydantic import model_validator
from fastapi.responses import JSONResponse,Response

from .local_operator import require_local_operator
from . import research_team_worker
from app.research_lab.assets import ASSET_ROOT,WORKSPACE_ROOT,list_assets,read_asset,artifact_bytes,read_projects
from app.research_lab import dialogue
from app.research_lab import team_association_handoff as association
from app.research_lab import run_results
from app.research_lab import final_export
from app.research_lab.final_export.report import FORMAT as EXPORT_FORMAT,TEMPLATE as EXPORT_TEMPLATE
from app.research_lab.followup import read_round
from app.research_lab.followup import process_observations
from app.research_lab.followup.proposals import read_panel
from app.research_lab import data_catalogue
from app.research_lab import controlled_registration
from app.research_lab import qdc_review
from app.research_lab import run_control
from app.research_lab import admission
from app.research_lab.data_registration import SourceSemantics
from app.research_lab.planning import Contract, seal
from app.research_lab.model_channel import configured_route
from app.research_lab.chain_budget import Limits, TeamObservationLimits
from app.research_lab.followup.action_history import Decision as ActionDecision
from app.research_lab.followup.step_handoff import Selection as StepSelection
from app.research_lab.followup.scope_review import Preview as ScopePreview, Confirmation as ScopeConfirmation

def project_lifecycle_guard(request:Request):
    project=request.path_params.get('project')
    # Default-deny new project writes after closure; only pure previews and the
    # confirmation transaction itself and isolated final-document publication
    # are exempt. Export rechecks the exact locked version; it cannot edit it.
    # A name ending in "preview"
    # is not sufficient: understanding/plan previews can persist state.
    exempt=(chain_membership_preview,research_scope_preview,candidate_source_preview,
            candidate_preview,proposal_context_preview,closure_preview,closure_confirmation,final_report_publish,association_draft)
    if project is None or request.method in ('GET','HEAD','OPTIONS') or request.scope.get('endpoint') in exempt:
        yield
        return
    from app.research_lab.project_closure import project_write
    with ExitStack() as stack:
        _read(stack.enter_context,project_write(WORKSPACE_ROOT,project))
        yield


router=APIRouter(prefix='/research-lab',tags=['research-lab'],
                 dependencies=[Depends(require_local_operator),Depends(project_lifecycle_guard)])


def _read(fn,*args):
    try:return fn(*args)
    except PermissionError:raise HTTPException(403,'research_owner_required')
    except FileNotFoundError:raise HTTPException(404,'research_asset_not_found')
    except (ValueError,KeyError,sqlite3.DatabaseError):raise HTTPException(409,'research_asset_integrity_or_state_error')


@router.get('/assets')
def assets():return _read(list_assets,ASSET_ROOT)


@router.get('/projects')
def projects():return _read(read_projects,WORKSPACE_ROOT)


@router.get('/data-catalogue')
def data_catalogue_list():return _read(data_catalogue.list_catalogue,WORKSPACE_ROOT)


@router.get('/metric-catalogue')
def metric_catalogue():return _read(admission.metric_catalogue)


@router.get('/method-catalogue')
def method_catalogue():return _read(admission.method_catalogue)


@router.get('/data-catalogue/datasets/{dataset_id}')
def data_capability(dataset_id:str):return _read(data_catalogue.read_capability,WORKSPACE_ROOT,dataset_id)


@router.get('/data-catalogue/previews/{preview_hash}')
def saved_registration_preview(preview_hash:str):return _read(data_catalogue.read_preview,WORKSPACE_ROOT,preview_hash)


@router.get('/assets/{asset_id}')
def asset(asset_id:str):return _read(read_asset,ASSET_ROOT,asset_id)


@router.get('/assets/{asset_id}/artifacts/{name}')
def artifact(asset_id:str,name:str):
    from app.research_lab.assets import PUBLIC_FILES
    if name not in PUBLIC_FILES:raise HTTPException(400,'artifact_not_public')
    data,mime=_read(artifact_bytes,ASSET_ROOT,asset_id,name)
    headers={'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'}
    if name=='report.html':
        headers['Content-Security-Policy']="sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; frame-ancestors 'self'"
    return Response(data,media_type=mime,headers=headers)


class CreateDialogue(Contract):
    original_text:str=Field(min_length=1,max_length=12000)
    dataset_id:str|None=Field(default=None,min_length=1,max_length=200)


class Epoch(Contract):
    expected_epoch:int=Field(ge=0)


class IntentConfirmation(Epoch):
    proposal_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    proposal_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    minimum_delivery:str=Field(min_length=1,max_length=2000)
    confirm_intent:Literal[True]

    @field_validator('confirm_intent',mode='before')
    @classmethod
    def explicit_confirmation(cls,value):
        if value is not True:
            raise ValueError('explicit intent confirmation required')
        return value


class ChainCreate(Contract):
    scope_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    limits:Limits|TeamObservationLimits
    ttl_seconds:int=Field(gt=0,le=86400)
    confirm_limits:Literal[True]


class ChainStop(Contract):
    state_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    reason:Literal['user_stop','data_missing','goal_answered','no_progress']
    detail:str=Field(min_length=1,max_length=1000)
    confirm_stop:Literal[True]


class ChainResume(Contract):
    state_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    resolution:str=Field(min_length=1,max_length=1000)
    confirm_resume:Literal[True]


class ChainJoinPreview(Contract):
    chain_id:str=Field(pattern=r'^[a-f0-9]{32}$')


class ChainJoinConfirmation(ChainJoinPreview):
    candidate_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    confirm_join:Literal[True]


class Answer(Epoch):
    text:str=Field(min_length=1,max_length=12000)
    targets:list[Literal['population','signal','outcome','decision_time','metric','narrative.purpose','narrative.requested_mode']]=Field(min_length=1,max_length=7)


class Grant(Epoch):
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    confirm_external:Literal[True]
    confirm_cost:Literal[True]


class Invoke(Epoch):
    grant_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    request_key:str=Field(pattern=r'^[a-f0-9]{32}$')


class PlanPreview(Epoch):
    proposal_id:str=Field(pattern=r'^[a-f0-9]{32}$')


class PlanConfirmation(Epoch):
    plan_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    confirm:Literal[True]


class ChainBinding(Contract):
    chain_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')
    round_number:int|None=Field(default=None,ge=1)

    @model_validator(mode='after')
    def paired_binding(self):
        if (self.chain_id is None)!=(self.round_number is None):
            raise ValueError('chain and explicit round are required together')
        return self


class StartResearch(ChainBinding):
    approval_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    confirm_start:Literal[True]

    @field_validator('confirm_start',mode='before')
    @classmethod
    def require_explicit_start(cls,value):
        if value is not True:
            raise ValueError('explicit research start required')
        return value


class CancelResearch(Contract):
    attempt_id:str=Field(pattern=r'^[0-9a-f]{32}$')
    fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')
    confirm_cancel:Literal[True]


def json_only(request:Request):
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
        raise HTTPException(415,'json_required')


def team_review_provider(project: str):
    from functools import partial
    from .research_role_transport import team_provider
    return partial(team_provider, WORKSPACE_ROOT, project)


class TeamReviewStart(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    allow_role_projection: Literal[True]

    @field_validator("allow_role_projection", mode="before")
    @classmethod
    def explicit_release(cls, value):
        if value is not True:
            raise ValueError("explicit role projection consent required")
        return value


class AssociationDraft(Contract):
    fields:association.Selection


class AssociationConfirmation(AssociationDraft):
    expected_draft:str=Field(pattern=r'^[0-9a-f]{64}$')
    confirm_selection:Literal[True]

    @field_validator("confirm_selection", mode="before")
    @classmethod
    def human_confirmation(cls, value):
        if value is not True:
            raise ValueError("explicit human confirmation required")
        return value


@router.get('/projects/{project}/team-review/association-selection')
def association_status(project:str, response:Response):
    response.headers['Cache-Control']='no-store'
    return _read(association.status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/team-review/association-selection/draft',dependencies=[Depends(json_only)])
def association_draft(project:str,body:AssociationDraft):
    return _read(association.draft,WORKSPACE_ROOT,project,body.fields.model_dump())


@router.post('/projects/{project}/team-review/association-selection/confirm',dependencies=[Depends(json_only)])
def association_confirm(project:str,body:AssociationConfirmation):
    return _read(lambda:association.confirm(WORKSPACE_ROOT,project,body.fields.model_dump(),
        expected_draft=body.expected_draft,confirm_selection=body.confirm_selection))


@router.get('/projects/{project}/team-review')
def team_review_panel(project:str, provider=Depends(team_review_provider)):
    from .research_team_round import panel
    return JSONResponse(_read(panel,WORKSPACE_ROOT,project,provider()),headers={'Cache-Control':'no-store'})


@router.get('/projects/{project}/team-review/tasks/{task_id}/note')
def data_task_note(project: str, review_version: str, task_id: str = Path(pattern=r'^[a-f0-9]{64}$')):
    from .research_team_task_notes import read
    from app.research_lab.team_workspace import TaskNoteRepairRequired
    def current():
        try:
            return read(WORKSPACE_ROOT, project, review_version, task_id)
        except TaskNoteRepairRequired:
            raise HTTPException(409, 'task_note_repair_required')
    return JSONResponse(_read(current),
                        headers={'Cache-Control':'no-store'})


class TaskNoteRepair(Contract):
    review_version: str = Field(pattern=r'^[a-f0-9]{64}$')


@router.get('/projects/{project}/team-review/owner-works/{task_id}/note')
def owner_task_note(project: str, review_version: str, task_id: str = Path(pattern=r'^[a-f0-9]{64}$')):
    from .research_team_task_notes import read_owner
    return JSONResponse(_read(read_owner, WORKSPACE_ROOT, project, review_version, task_id),
                        headers={'Cache-Control':'no-store'})


@router.post('/projects/{project}/team-review/tasks/{task_id}/note/repair', dependencies=[Depends(json_only)])
def repair_private_task_note(project: str, body: TaskNoteRepair, task_id: str = Path(pattern=r'^[a-f0-9]{64}$')):
    from .research_team_task_notes import repair
    return JSONResponse(_read(repair, WORKSPACE_ROOT, project, body.review_version, task_id),
                        headers={'Cache-Control':'no-store'})


@router.post('/projects/{project}/team-review',dependencies=[Depends(json_only)])
def start_team_review(project:str, body:TeamReviewStart, provider=Depends(team_review_provider)):
    from .research_team_round import begin
    release = dict(confirm_external=True,review_version=body.review_version)
    return _read(begin,WORKSPACE_ROOT,project,body.review_version,provider(**release))


@router.get('/projects/{project}/team-review/jobs', response_model=list[research_team_worker.Job])
def team_jobs(project: str, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return _read(research_team_worker.jobs, WORKSPACE_ROOT, project)


@router.get('/projects/{project}/team-review/scheduling-status')
def team_scheduling_status(project: str, response: Response):
    from .research_team_schedule import scheduling_status
    response.headers['Cache-Control'] = 'no-store'
    return _read(scheduling_status, WORKSPACE_ROOT, project)


@router.get('/projects/{project}/team-review/scheduling-diagnostics')
def team_scheduling_diagnostics(project: str, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return _read(research_team_worker.wake_diagnostics, WORKSPACE_ROOT, project)


@router.get('/projects/{project}/team-review/transport-status')
def team_transport_status(project: str, response: Response):
    from app.research_lab import team_transport_state
    response.headers['Cache-Control'] = 'no-store'
    return _read(team_transport_state.project_status, WORKSPACE_ROOT, project)


@router.post('/projects/{project}/team-review/jobs', dependencies=[Depends(json_only)],
             response_model=research_team_worker.Job, status_code=202)
def queue_team_job(project: str, body: TeamReviewStart, provider=Depends(team_review_provider)):
    return _read(research_team_worker.enqueue, WORKSPACE_ROOT, project, body.review_version, provider)


class TeamJobRetry(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    expected_state_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    request_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    reason: str = Field(min_length=1, max_length=2000)


@router.post('/projects/{project}/team-review/jobs/{job_id}/retry', dependencies=[Depends(json_only)],
             response_model=research_team_worker.Job, status_code=202)
def retry_team_job(project: str, job_id: str, body: TeamJobRetry, provider=Depends(team_review_provider)):
    return _read(lambda: research_team_worker.retry_job(WORKSPACE_ROOT, project, job_id,
                 factory=provider, **body.model_dump()))


class OwnerTransportRecovery(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    owner_work_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    step_binding: str = Field(pattern=r'^[0-9a-f]{64}$')
    original_ticket: str = Field(pattern=r'^[0-9a-f]{64}$')
    original_grant: str = Field(min_length=1,max_length=100)
    request_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    reason: str = Field(min_length=1,max_length=2000)


class RoleTransportRecovery(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    slot: str = Field(min_length=1,max_length=100)
    packet: dict[str, object]
    original_ticket: str = Field(pattern=r'^[0-9a-f]{64}$')
    original_grant: str = Field(pattern=r'^[0-9a-f]{32}$')
    request_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    reason: str = Field(min_length=1,max_length=2000)


@router.post('/projects/{project}/team-review/jobs/{job_id}/role-transport-recovery',
             dependencies=[Depends(json_only)],status_code=201)
def recover_role_transport(project: str, job_id: str, body: RoleTransportRecovery,
                           provider=Depends(team_review_provider)):
    from app.research_lab import role_transport_recovery
    return _read(lambda: role_transport_recovery.submit(WORKSPACE_ROOT,project,job_id,
        factory=provider,**body.model_dump()))


@router.post('/projects/{project}/team-review/jobs/{job_id}/owner-transport-recovery',
             dependencies=[Depends(json_only)],status_code=201)
def recover_owner_transport(project: str, job_id: str, body: OwnerTransportRecovery,
                            provider=Depends(team_review_provider)):
    from app.research_lab import owner_transport_recovery
    return _read(lambda: owner_transport_recovery.submit(WORKSPACE_ROOT,project,job_id,
        factory=provider,**body.model_dump()))


class TeamSummaryReview(TeamReviewStart):
    summary_version: str = Field(pattern=r'^[0-9a-f]{64}$')


class TeamContractContinuation(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt: str = Field(pattern=r'^[0-9a-f]{64}$')
    target_policy: Literal['research_continuation_v1']
    confirm_same_scope: bool = Field(strict=True)
    confirm_contract: bool = Field(strict=True)


@router.post('/projects/{project}/team-review/continuation', dependencies=[Depends(json_only)], status_code=201)
def record_team_contract_continuation(project: str, body: TeamContractContinuation):
    from app.research_lab import team_contract_continuation
    return _read(lambda: team_contract_continuation.submit(WORKSPACE_ROOT, project,
        expected_version=body.review_version, expected_summary=body.summary_receipt,
        target_policy=body.target_policy, confirm_same_scope=body.confirm_same_scope,
        confirm_contract=body.confirm_contract))


class TeamContextReassessment(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt: str = Field(pattern=r'^[0-9a-f]{64}$')


class TeamMethodCapabilityReassessment(TeamContextReassessment):
    operation: str = Field(pattern=r'^[A-Za-z_][A-Za-z0-9_]{0,47}$')
    operator_version: str = Field(pattern=r'^[A-Za-z0-9_.-]{1,40}$')
    upgrade_from: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')


@router.post('/projects/{project}/team-review/method-capability-reassessment',
             dependencies=[Depends(json_only)], status_code=201)
def reassess_team_method_capability(project: str, body: TeamMethodCapabilityReassessment):
    from app.research_lab import team_method_capability_reassessment
    return _read(lambda: team_method_capability_reassessment.request(WORKSPACE_ROOT, project,
        expected_version=body.review_version, expected_summary=body.summary_receipt,
        operation=body.operation, operator_version=body.operator_version, upgrade_from=body.upgrade_from))


@router.post('/projects/{project}/team-review/context-reassessment', dependencies=[Depends(json_only)], status_code=201)
def reassess_team_context(project: str, body: TeamContextReassessment):
    from app.research_lab import team_context_reassessment
    return _read(lambda: team_context_reassessment.request(WORKSPACE_ROOT, project,
        expected_version=body.review_version, expected_summary=body.summary_receipt))


class TeamTransportReconciliation(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    task_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    expected_head: str = Field(pattern=r'^[0-9a-f]{64}$')
    original_ticket: str = Field(pattern=r'^[0-9a-f]{64}$')
    grant_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    attestation: dict[str, object]


@router.post('/projects/{project}/team-review/transport-reconciliation', dependencies=[Depends(json_only)], status_code=201)
def reconcile_team_transport(project: str, body: TeamTransportReconciliation):
    from app.research_lab import engineering_transport_reconciliation
    return _read(lambda: engineering_transport_reconciliation.submit(
        WORKSPACE_ROOT, project, **body.model_dump()))


class TeamUserDeliveryIntent(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt: str = Field(pattern=r'^[0-9a-f]{64}$')
    source_message_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    minimum_delivery: str = Field(min_length=1, max_length=2000)
    confirm_official_model: bool = Field(strict=True)
    source_kind: Literal['authenticated_owner_intent', 'manual_developer_transcription'] = 'authenticated_owner_intent'


class TeamTechnicalRepair(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt: str = Field(pattern=r'^[0-9a-f]{64}$')
    task_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    failed_step: int = Field(ge=0,strict=True)
    failed_grant: str = Field(pattern=r'^[0-9a-f]{32}$')
    repair_version: str = Field(min_length=1,max_length=120)
    verification_hash: str = Field(pattern=r'^[0-9a-f]{64}$')


@router.post('/projects/{project}/team-review/technical-repairs', dependencies=[Depends(json_only)], status_code=201)
def record_technical_repair(project: str, body: TeamTechnicalRepair):
    from app.research_lab import team_technical_repair
    return _read(lambda: team_technical_repair.submit(WORKSPACE_ROOT,project,expected_version=body.review_version,
        expected_summary=body.summary_receipt,task_id=body.task_id,failed_step=body.failed_step,
        failed_grant=body.failed_grant,repair_version=body.repair_version,verification_hash=body.verification_hash))


@router.post('/projects/{project}/team-review/delivery-intent', dependencies=[Depends(json_only)], status_code=201)
def record_user_delivery_intent(project: str, body: TeamUserDeliveryIntent):
    from app.research_lab import team_user_delivery_intent
    return _read(lambda: team_user_delivery_intent.submit(WORKSPACE_ROOT, project,
        expected_version=body.review_version, expected_summary=body.summary_receipt,
        source_message_id=body.source_message_id, minimum_delivery=body.minimum_delivery,
        confirm_official_model=body.confirm_official_model, source_kind=body.source_kind))


@router.post('/projects/{project}/team-review/summary',dependencies=[Depends(json_only)])
def summarize_team_review(project:str, body:TeamSummaryReview, provider=Depends(team_review_provider)):
    from .research_team_round import summarize
    return _read(summarize,WORKSPACE_ROOT,project,body.review_version,body.summary_version,
                 provider(confirm_external=True,review_version=body.review_version))


class TeamPlanHandoff(Contract):
    review_version: str = Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt: str = Field(pattern=r'^[0-9a-f]{64}$')


@router.post('/projects/{project}/team-review/plan',dependencies=[Depends(json_only)])
def prepare_team_plan(project:str, body:TeamPlanHandoff):
    from .research_team_actions import prepare_from_round
    return _write(lambda flow:prepare_from_round(flow, project, expected_version=body.review_version,
                                                expected_summary=body.summary_receipt))


def _write(action):
    try:return action(dialogue.open_flow(WORKSPACE_ROOT,configured_route()))
    except PermissionError:raise HTTPException(403,'research_owner_required')
    except (FileNotFoundError,FileExistsError,ValueError,KeyError,sqlite3.DatabaseError):
        raise HTTPException(409,'research_state_or_authorization_error')


@router.get('/projects/{project}/chain')
def chain_status(project:str):
    from app.research_lab.chain_budget import project_status
    return _read(project_status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/chain',dependencies=[Depends(json_only)])
def create_chain(project:str,body:ChainCreate):
    from app.research_lab.chain_budget import ResearchChain,project_status
    _read(project_status,WORKSPACE_ROOT,project)
    request = body.model_dump() if isinstance(body.limits, TeamObservationLimits) else None
    authorization = seal(dict(action='team_deepseek_observation', project=project, request=request)) if request else None
    _write(lambda flow:ResearchChain(flow.ws).create(project,body.limits.model_dump(),
        confirmed_by=flow.owner,ttl_seconds=body.ttl_seconds,mode='live',expected_binding=body.scope_hash,
        team_authorization=authorization,role_design=authorization is not None,
        owner_model_request=request,model_route=flow.access.route))
    return _read(project_status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/chain/stop',dependencies=[Depends(json_only)])
def stop_chain(project:str,body:ChainStop):
    from app.research_lab.chain_budget import ResearchChain,project_status
    state=_read(project_status,WORKSPACE_ROOT,project)
    if state['chain'] is None:raise HTTPException(409,'chain_missing')
    _write(lambda flow:ResearchChain(flow.ws).stop(state['chain']['chain_id'],body.reason,body.detail,
        expected_state_hash=body.state_hash))
    from app.research_lab.team_round_interruptions import reconcile
    _read(reconcile, WORKSPACE_ROOT, project)
    return _read(project_status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/chain/resume',dependencies=[Depends(json_only)])
def resume_chain(project:str,body:ChainResume):
    from app.research_lab.chain_budget import ResearchChain,project_status
    state=_read(project_status,WORKSPACE_ROOT,project)
    if state['chain'] is None:raise HTTPException(409,'chain_missing')
    _write(lambda flow:ResearchChain(flow.ws).resume(state['chain']['chain_id'],expected_state_hash=body.state_hash,
        confirmed_by=flow.owner,resolution=body.resolution))
    return _read(project_status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/chain/membership-preview',dependencies=[Depends(json_only)])
def chain_membership_preview(project:str,body:ChainJoinPreview):
    from app.research_lab.chain_budget import candidate_join_preview
    return _read(candidate_join_preview,WORKSPACE_ROOT,body.chain_id,project)


@router.post('/projects/{project}/chain/membership',dependencies=[Depends(json_only)])
def chain_membership_confirm(project:str,body:ChainJoinConfirmation):
    from app.research_lab.chain_budget import ResearchChain,project_status
    # The service revalidates the exact reviewed preview atomically; repeats reuse its record.
    _write(lambda flow:ResearchChain(flow.ws).attach_candidate(body.chain_id,project,
        expected_candidate_hash=body.candidate_hash,expected_preview_hash=body.preview_hash,confirmed_by=flow.owner))
    return _read(project_status,WORKSPACE_ROOT,project)


class RegistrationPreview(Contract):
    material_id:str=Field(pattern=controlled_registration.MATERIAL_PATTERN)
    semantics:SourceSemantics|None=None
    reuse_source_dataset_id:str|None=Field(default=None,pattern=r'^dataset_[0-9a-f]{64}$')

    @model_validator(mode='after')
    def one_source_mode(self):
        if (self.semantics is None)==(self.reuse_source_dataset_id is None):
            raise ValueError('choose manual declaration or confirmed source')
        return self


class RegistrationConfirm(Contract):
    material_id:str=Field(pattern=controlled_registration.MATERIAL_PATTERN)
    preview_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    request_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    confirm_registration:Literal[True]


@router.get('/registration-materials')
def registration_materials():return _read(controlled_registration.materials,WORKSPACE_ROOT)


class QDCReadConfirmation(Contract):
    review_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    confirm_handoff:Literal[True]


@router.get('/qdc-read-review')
def qdc_read_review():return _read(qdc_review.read,WORKSPACE_ROOT)


@router.post('/qdc-read-review/confirm',dependencies=[Depends(json_only)])
def qdc_read_confirmation(body:QDCReadConfirmation):
    try:return qdc_review.confirm(WORKSPACE_ROOT,qdc_review.SOURCE_ROOT,body.review_hash)
    except (FileNotFoundError,FileExistsError,ValueError,KeyError,sqlite3.DatabaseError):
        raise HTTPException(409,'qdc_review_changed_or_unavailable')


@router.get('/registration-materials/{material_id}/source-confirmations')
def source_confirmations(material_id:str):return _read(controlled_registration.source_confirmations,WORKSPACE_ROOT,material_id)


@router.post('/registration-preview',dependencies=[Depends(json_only)])
def registration_preview(body:RegistrationPreview):
    try:return controlled_registration.preview(WORKSPACE_ROOT,body.material_id,body.semantics,reuse_source_dataset_id=body.reuse_source_dataset_id)
    except PermissionError:raise HTTPException(403,'research_owner_required')
    except (FileNotFoundError,FileExistsError,ValueError,KeyError,sqlite3.DatabaseError):
        raise HTTPException(409,'research_state_or_authorization_error')


@router.post('/registration-confirm',dependencies=[Depends(json_only)])
def registration_confirm(body:RegistrationConfirm):
    return _write(lambda flow:controlled_registration.confirm(flow,body.material_id,body.preview_hash,body.request_hash))


@router.get('/datasets')
def datasets():return _read(dialogue.list_datasets,WORKSPACE_ROOT)


@router.get('/projects/{project}')
def project_detail(project:str):return _read(dialogue.read_dialogue,WORKSPACE_ROOT,project)


@router.post('/projects',dependencies=[Depends(json_only)])
def create_dialogue(body:CreateDialogue):
    def action(flow):
        if body.dataset_id is not None and not flow._source(body.dataset_id).research_allowed:
            raise ValueError('research permission denied')
        return dict(project_id=flow.create(body.original_text,body.dataset_id))
    return _write(action)


@router.post('/projects/{project}/answers',dependencies=[Depends(json_only)])
def answer(project:str,body:Answer):
    result = _write(lambda f:f.answer(project,body.text,expected_epoch=body.expected_epoch,targets=body.targets))
    from app.research_lab.team_round_interruptions import reconcile
    _read(reconcile, WORKSPACE_ROOT, project)
    return result


@router.get('/projects/{project}/intent-alignment')
def intent_alignment(project:str):
    from app.research_lab.intent_alignment import read
    return _read(read,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/intent-confirmations',dependencies=[Depends(json_only)])
def confirm_intent(project:str,body:IntentConfirmation):
    return _write(lambda f:f.confirm_intent(project,expected_epoch=body.expected_epoch,
        proposal_id=body.proposal_id,proposal_hash=body.proposal_hash,minimum_delivery=body.minimum_delivery))


@router.post('/projects/{project}/understanding-preview',dependencies=[Depends(json_only)])
def preview(project:str,body:Epoch):
    return _write(lambda f:f.understanding_preview(project,expected_epoch=body.expected_epoch))


@router.post('/projects/{project}/understanding-grants',dependencies=[Depends(json_only)])
def authorize(project:str,body:Grant):
    return _write(lambda f:dict(grant_id=f.authorize_live_understanding(project,
        expected_epoch=body.expected_epoch,preview_hash=body.preview_hash)))


@router.post('/projects/{project}/understanding',dependencies=[Depends(json_only)])
def understand(project:str,body:Invoke):
    def action(f):
        f._session(project,body.expected_epoch)
        result=f.request_understanding(project,body.grant_id,body.request_key)
        return {k:v for k,v in result.items() if k not in ('content',)}
    return _write(action)


@router.post('/projects/{project}/understanding-grants/{grant}/revoke',dependencies=[Depends(json_only)])
def revoke(project:str,grant:str,body:Contract):
    def action(f):
        f.read(project)
        with f.ws.connection(readonly=True) as conn:
            row=conn.execute('SELECT project_id FROM flow_grants WHERE grant_id=?',(grant,)).fetchone()
        if row is None or row['project_id']!=project:raise ValueError('grant project mismatch')
        f.access.revoke(grant)
        return dict(revoked=True)
    return _write(action)


@router.get('/projects/{project}/plan')
def plan(project:str):return _read(dialogue.read_plan,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/plan-preview',dependencies=[Depends(json_only)])
def plan_preview(project:str,body:PlanPreview):
    return _write(lambda f:f.prepare_plan(project,body.proposal_id,expected_epoch=body.expected_epoch))


@router.post('/projects/{project}/plan-confirmations',dependencies=[Depends(json_only)])
def plan_confirmation(project:str,body:PlanConfirmation):
    return _write(lambda f:f.confirm_plan(project,body.plan_hash,expected_epoch=body.expected_epoch))


@router.get('/projects/{project}/runs')
def runs(project:str):return _read(dialogue.read_runs,WORKSPACE_ROOT,project)


@router.get('/projects/{project}/closure-manifest')
def project_closure_manifest(project:str):
    from app.research_lab.closure_manifest import read_manifest
    return _read(read_manifest,WORKSPACE_ROOT,project)


class ClosureExclusion(Contract):
    approval_id:str=Field(pattern=r'^[0-9a-f]{32}$')
    kind:Literal['duplicate','outside']
    reason:str=Field(min_length=1,max_length=2000)


class ExitReview(Contract):
    review_version:str=Field(pattern=r'^[0-9a-f]{64}$')
    summary_receipt:str=Field(pattern=r'^[0-9a-f]{64}$')
    decision_binding:str=Field(pattern=r'^[0-9a-f]{64}$')


class ClosureDraft(Contract):
    manifest_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    exclusions:list[ClosureExclusion]
    exit_review:ExitReview|None=None


class ClosureConfirm(ClosureDraft):
    preview_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    confirm_close:Literal[True]

    @model_validator(mode='before')
    @classmethod
    def explicit_early_close(cls, value):
        if isinstance(value,dict) and value.get("exit_review") is not None and value.get("confirm_close") is not True:
            raise ValueError("explicit human confirmation required")
        return value


@router.get('/projects/{project}/closure-status')
def closure_status(project:str):
    from app.research_lab.project_closure import status
    return _read(status,WORKSPACE_ROOT,project)


@router.post('/projects/{project}/closure-preview',dependencies=[Depends(json_only)])
def closure_preview(project:str,body:ClosureDraft):
    from app.research_lab.project_closure import preview
    return _read(preview,WORKSPACE_ROOT,project,body.manifest_hash,[e.model_dump() for e in body.exclusions],
                 body.exit_review.model_dump() if body.exit_review else None)


@router.post('/projects/{project}/closure-confirmation',dependencies=[Depends(json_only)])
def closure_confirmation(project:str,body:ClosureConfirm):
    from app.research_lab.project_closure import confirm
    return _read(confirm,WORKSPACE_ROOT,project,body.manifest_hash,[e.model_dump() for e in body.exclusions],
                 body.preview_hash,body.confirm_close,body.exit_review.model_dump() if body.exit_review else None)


class FinalReportCommand(Contract):
    receipt_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    format:Literal['html']
    template_version:Literal['research_project_final_html_v1']
    operation:Literal['generate','check_recovery','recover']
    confirm_export:Literal[True]

    @model_validator(mode='before')
    @classmethod
    def explicit_confirmation(cls, value):
        if not isinstance(value,dict) or value.get('confirm_export') is not True:
            raise ValueError('explicit export confirmation required')
        return value


@router.get('/projects/{project}/final-export/{receipt_hash}')
def final_report_status(project:str,receipt_hash:str=Path(pattern=r'^[0-9a-f]{64}$')):
    state=_read(final_export.export_status,WORKSPACE_ROOT,project,receipt_hash,EXPORT_FORMAT,EXPORT_TEMPLATE)
    return JSONResponse(state,headers={'Cache-Control':'no-store'})


@router.post('/projects/{project}/final-export',dependencies=[Depends(json_only)])
def final_report_publish(project:str,body:FinalReportCommand):
    def publish():
        args=WORKSPACE_ROOT,project,body.receipt_hash,body.format,body.template_version
        if body.operation=='check_recovery':
            return final_export.verify_export_recovery(*args)
        receipt,_=final_export.create_export(*args,recover=body.operation=='recover')
        binding={k:receipt[k] for k in ('project_id','epoch','manifest_hash','receipt_hash','format','template_version')}
        return dict(binding,state='published',receipt=receipt)
    try:
        state=_read(publish)
    except final_export.EvidenceConflict as ex:
        raise HTTPException(409,'export_evidence_conflict') from ex
    except final_export.RecoveryBusy as ex:
        raise HTTPException(409,'export_recovery_busy') from ex
    except HTTPException as ex:
        if ex.status_code != 409:
            raise
        # A failed request may have left a stage, but never auto-resume it.
        raise HTTPException(409,'export_requires_status_check') from ex
    except OSError as ex:
        raise HTTPException(503,'export_requires_status_check') from ex
    return JSONResponse(state,headers={'Cache-Control':'no-store'})


@router.get('/projects/{project}/final-export/{receipt_hash}/report')
def final_report_content(project:str,receipt_hash:str=Path(pattern=r'^[0-9a-f]{64}$')):
    result=_read(final_export.read_export,WORKSPACE_ROOT,project,receipt_hash,EXPORT_FORMAT,EXPORT_TEMPLATE)
    if result is None:
        raise HTTPException(404,'final_report_not_published')
    _,data=result
    return Response(data,media_type='text/html',headers={
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"sandbox; default-src 'none'; style-src 'unsafe-inline'",
    })


from .research_result_transport import ResultProjectionConsent, ResultTransport


class StartWithResultReview(StartResearch):
    result_review: ResultProjectionConsent | None = None


@router.post('/projects/{project}/start',dependencies=[Depends(json_only)])
def start_research(project:str,body:StartWithResultReview):
    def start(flow):
        release = (ResultTransport(flow, project, body.approval_id, body.result_review,
                                   body.chain_id, body.round_number).release() if body.result_review else None)
        return dialogue.public_run(flow.start(project,body.approval_id,
            chain_id=body.chain_id,round_number=body.round_number,review_release=release))
    return _write(start)


@router.get('/projects/{project}/runs/{approval_id}/result')
def run_result(project:str,approval_id:str):
    return _read(run_results.read_result,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/team-result-review')
def team_result_review(project:str,approval_id:str=Path(pattern=r'^[0-9a-f]{32}$')):
    from .research_run_review import read
    from .research_result_transport import published_result_review_authorization
    def read_view():
        with dialogue.connection(WORKSPACE_ROOT) as db:
            db.execute('BEGIN')
            view=read(WORKSPACE_ROOT,project,approval_id,snapshot=db)
            authorization=published_result_review_authorization(WORKSPACE_ROOT,project,approval_id,snapshot=db)
            return dict(view,authorization=authorization)
    return JSONResponse(_read(read_view),headers={'Cache-Control':'no-store'})


@router.post('/projects/{project}/runs/{approval_id}/team-result-review',dependencies=[Depends(json_only)])
def authorize_team_result_review(project:str,body:ResultProjectionConsent,approval_id:str=Path(pattern=r'^[0-9a-f]{32}$')):
    from .research_result_transport import authorize_published_result_review,ResultReviewScopeConflict,ResultReviewChainUnavailable
    try:
        flow=dialogue.open_flow(WORKSPACE_ROOT,configured_route())
        response=authorize_published_result_review(flow,project,approval_id,body)
        return JSONResponse(response,status_code=201 if response['created'] else 200)
    except ResultReviewScopeConflict:raise HTTPException(409,'result_review_scope_conflict')
    except ResultReviewChainUnavailable as error:raise HTTPException(409,str(error))
    except PermissionError:raise HTTPException(403,'research_owner_required')
    except (ValueError,KeyError,TypeError,FileNotFoundError,FileExistsError,sqlite3.DatabaseError):
        raise HTTPException(409,'research_state_or_authorization_error')


@router.get('/projects/{project}/runs/{approval_id}/followup')
def run_followup(project:str,approval_id:str):
    return _read(read_round,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/followup/round-preview')
def round_decision_preview(project:str,approval_id:str):
    from app.research_lab.followup.round_preview import read_preview
    return _read(read_preview,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/followup/decision-card')
def decision_card(project:str,approval_id:str):
    from app.research_lab.followup.decision_card import read_card
    return _read(read_card,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/followup/process-observations')
def process_observation_panel(project:str,approval_id:str):
    return _read(process_observations.panel,WORKSPACE_ROOT,project,approval_id)


@router.post('/projects/{project}/runs/{approval_id}/followup/process-observations',dependencies=[Depends(json_only)])
def record_process_observation(project:str,approval_id:str,body:process_observations.Observation):
    return _read(process_observations.record,WORKSPACE_ROOT,project,approval_id,body,getpass.getuser())


@router.get('/projects/{project}/runs/{approval_id}/followup/step-handoffs')
def step_handoff_panel(project:str,approval_id:str):
    from app.research_lab.followup.step_handoff import panel
    return _read(panel,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/followup/scope')
def research_scope_status(project:str,approval_id:str):
    from app.research_lab.followup.scope_review import status
    return _read(status,WORKSPACE_ROOT,project,approval_id)


@router.get('/projects/{project}/runs/{approval_id}/followup/scope/form')
def research_scope_form(project:str,approval_id:str):
    from app.research_lab.followup.scope_review import form
    return _read(form,WORKSPACE_ROOT,project,approval_id)


@router.post('/projects/{project}/runs/{approval_id}/followup/scope/preview',dependencies=[Depends(json_only)])
def research_scope_preview(project:str,approval_id:str,body:ScopePreview):
    from app.research_lab.followup.scope_review import prepare
    return _read(prepare,WORKSPACE_ROOT,project,approval_id,body.model_dump())


@router.post('/projects/{project}/runs/{approval_id}/followup/scope/confirm',dependencies=[Depends(json_only)])
def research_scope_confirm(project:str,approval_id:str,body:ScopeConfirmation):
    from app.research_lab.followup.scope_review import confirm
    return _write(lambda flow:confirm(flow.ws,project,approval_id,body.model_dump(),operator=getpass.getuser()))


@router.post('/projects/{project}/runs/{approval_id}/followup/step-handoffs',dependencies=[Depends(json_only)])
def select_step_handoff(project:str,approval_id:str,body:StepSelection):
    from app.research_lab.followup.step_handoff import handoff,panel
    _write(lambda flow:handoff(flow.ws,project,approval_id,body.model_dump(),operator=getpass.getuser()))
    return _read(panel,WORKSPACE_ROOT,project,approval_id)


def proposal_transport():
    # Only an isolated application may override this dependency.
    return None


def proposal_live_service():
    # No formal live activation. Isolated tests inject the exact scoped service.
    return None


class CandidateReview(Contract):
    request_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    handoff_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    action_index:int=Field(ge=0,le=1)
    accept_intent:Literal[True]


class CandidateRegistration(CandidateReview):
    candidate_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    dataset_id:str=Field(min_length=1,max_length=200)
    source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')


class CandidateParameters(Epoch):
    source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    scope_record_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    symbols:list[str]=Field(min_length=1,max_length=100)
    lookback_sessions:int=Field(gt=0,le=252)
    threshold:float|None=Field(default=None,gt=0,allow_inf_nan=False)
    horizon_sessions:int|None=Field(default=None,gt=0,le=252)
    confirm_parameters:Literal[True]


class CandidateSourcePreview(Epoch):
    dataset_id:str=Field(min_length=1,max_length=200)


class CandidateSourceChange(CandidateSourcePreview):
    source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    confirm_invalidation:Literal[True]


@router.post('/projects/{project}/candidate-source-preview',dependencies=[Depends(json_only)])
def candidate_source_preview(project:str,body:CandidateSourcePreview):
    from app.research_lab.followup.candidate_portal import source_change_preview
    return _read(source_change_preview,WORKSPACE_ROOT,project,body.dataset_id,body.expected_epoch)


@router.post('/projects/{project}/candidate-source',dependencies=[Depends(json_only)])
def candidate_source_change(project:str,body:CandidateSourceChange):
    from app.research_lab.followup.candidate_registration import select_source
    return _write(lambda flow:select_source(flow,project,expected_epoch=body.expected_epoch,
        dataset_id=body.dataset_id,expected_source_hash=body.source_hash,expected_preview_hash=body.preview_hash))


@router.get('/candidate-sources')
def candidate_sources():
    from app.research_lab.followup.candidate_portal import sources
    return _read(sources,WORKSPACE_ROOT)


@router.get('/projects/{project}/candidate')
def candidate_detail(project:str):
    from app.research_lab.followup.candidate_portal import read_candidate
    return _read(read_candidate,WORKSPACE_ROOT,project)


def _candidate_preview(project,approval_id,body):
    from app.research_lab.followup.candidates import preview_candidate
    return preview_candidate(WORKSPACE_ROOT,project,approval_id,body.request_hash,body.action_index,
        expected_handoff_hash=body.handoff_hash,reviewed_by=getpass.getuser())


@router.post('/projects/{project}/runs/{approval_id}/candidate-preview',dependencies=[Depends(json_only)])
def candidate_preview(project:str,approval_id:str,body:CandidateReview):
    return _read(_candidate_preview,project,approval_id,body)


@router.post('/projects/{project}/runs/{approval_id}/candidate-registration',dependencies=[Depends(json_only)])
def candidate_registration(project:str,approval_id:str,body:CandidateRegistration):
    from app.research_lab.followup.candidate_registration import register
    result=_read(_candidate_preview,project,approval_id,body)
    if result['candidate'] is None:raise HTTPException(409,'no_new_candidate')
    return _write(lambda flow:register(flow,result['candidate'],expected_hash=body.candidate_hash,
        dataset_id=body.dataset_id,expected_source_hash=body.source_hash))


@router.post('/projects/{project}/candidate-parameters',dependencies=[Depends(json_only)])
def candidate_parameters(project:str,body:CandidateParameters):
    from app.research_lab.followup.candidate_portal import submit_form
    return _write(lambda flow:submit_form(flow,project,body.model_dump()))


def _live_proposal_status(panel, project, approval_id, service):
    state = dict(enabled=service is not None, permit_id=None, permission='missing',
                 grant_id=None, status='unconfirmed',permit_binding=None,grant_binding=None)
    panel['live_dispatch'] = state
    if not panel['preview']:
        return panel
    packet_hash = seal(panel['preview'])
    with dialogue.connection(WORKSPACE_ROOT) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'proposal_export_permits' in tables:
            permit = conn.execute('SELECT * FROM proposal_export_permits WHERE packet_hash=? AND operator=?',
                                  (packet_hash, getpass.getuser())).fetchone()
            if permit:
                state.update(permit_id=permit['permit_id'], permission='revoked' if permit['revoked']
                             else 'expired' if time.time() >= permit['expires_at'] else 'active')
                binding=conn.execute('SELECT chain_id,round_number FROM proposal_permit_chains WHERE permit_id=?',
                    (permit['permit_id'],)).fetchone() if 'proposal_permit_chains' in tables else None
                state['permit_binding']=dict(binding) if binding else dict(chain_id=None,round_number=None)
        if 'model_grants' in tables:
            for row in conn.execute('SELECT document,revoked FROM model_grants'):
                grant = json.loads(row['document'])
                if (grant.get('protocol_id') == 'followup_proposal_only_v1' and grant['mode'] == 'live'
                        and grant['project_id'] == project and grant['packet_hash'] == packet_hash
                        and grant['approved_by'] == getpass.getuser()):
                    receipt = conn.execute('SELECT result FROM model_receipts WHERE grant_id=?',
                                           (grant['grant_id'],)).fetchone()
                    state.update(grant_id=grant['grant_id'],status=json.loads(receipt['result'])['status'] if receipt
                        else 'revoked' if row['revoked'] else 'expired' if time.time() >= grant['expires_at'] else 'confirmed')
                    state['grant_binding']=dict(chain_id=grant.get('chain_id'),round_number=grant.get('round_number'))
    return panel


class ContextQuestion(Contract):
    question:str=Field(min_length=1,max_length=2000)


@router.get('/projects/{project}/runs/{approval_id}/followup/action-history')
def action_history_panel(project:str,approval_id:str):
    from app.research_lab.followup.action_history import panel
    return _read(panel,WORKSPACE_ROOT,project,approval_id)


@router.post('/projects/{project}/runs/{approval_id}/followup/action-history',dependencies=[Depends(json_only)])
def action_history_record(project:str,approval_id:str,body:ActionDecision):
    from app.research_lab.followup.action_history import record,panel
    _write(lambda flow:record(flow.ws,project,approval_id,body.model_dump(),operator=getpass.getuser()))
    return _read(panel,WORKSPACE_ROOT,project,approval_id)


class ContextConfirmation(ContextQuestion):
    context_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    previous_context_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    confirm_context:Literal[True]


@router.get('/projects/{project}/runs/{approval_id}/followup/context')
def proposal_context_status(project:str,approval_id:str):
    from app.research_lab.followup.proposal_context import status
    return _read(status,WORKSPACE_ROOT,project,approval_id)


@router.post('/projects/{project}/runs/{approval_id}/followup/context/preview',dependencies=[Depends(json_only)])
def proposal_context_preview(project:str,approval_id:str,body:ContextQuestion):
    from app.research_lab.followup.proposal_context import status,prepare
    state=_read(status,WORKSPACE_ROOT,project,approval_id)
    document=_read(prepare,WORKSPACE_ROOT,project,approval_id,body.question)
    return dict(document=document,previous_context_hash=state['review']['context_hash'] if state['review'] else None)


@router.post('/projects/{project}/runs/{approval_id}/followup/context/confirm',dependencies=[Depends(json_only)])
def proposal_context_confirm(project:str,approval_id:str,body:ContextConfirmation):
    from app.research_lab.followup.proposal_context import confirm,status
    _write(lambda flow:confirm(flow.ws,project,approval_id,body.question,
        expected_hash=body.context_hash,expected_previous_hash=body.previous_context_hash,
        operator=getpass.getuser(),confirmed=body.confirm_context))
    return _read(status,WORKSPACE_ROOT,project,approval_id)


class ProposalOperation(ChainBinding):
    request_hash: str = Field(min_length=64, max_length=64)


def _proposal_status(project, approval_id, transport):
    panel = read_panel(WORKSPACE_ROOT, project, approval_id)
    panel['dispatch'] = dict(enabled=transport is not None, grant_id=None, status='unconfirmed')
    with dialogue.connection(WORKSPACE_ROOT) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='model_grants'").fetchone():
            return panel
        for row in conn.execute('SELECT document FROM model_grants'):
            grant = json.loads(row['document'])
            if (panel['preview'] and grant['project_id'] == project
                    and grant.get('protocol_id') == 'followup_proposal_only_v1'
                    and grant['mode'] == 'simulation'
                    and grant['packet_hash'] == seal(panel['preview'])):
                receipt = conn.execute('SELECT result FROM model_receipts WHERE grant_id=?', (grant['grant_id'],)).fetchone()
                panel['dispatch'].update(grant_id=grant['grant_id'],
                    grant_binding=dict(chain_id=grant.get('chain_id'),round_number=grant.get('round_number')),
                    status=json.loads(receipt['result'])['status'] if receipt else 'confirmed')
    return panel


@router.get('/projects/{project}/runs/{approval_id}/followup/proposals')
def proposal_panel(project:str,approval_id:str,transport=Depends(proposal_transport),
                   service=Depends(proposal_live_service)):
    panel = _read(_proposal_status,project,approval_id,transport)
    return _read(_live_proposal_status,panel,project,approval_id,service)


@router.post('/projects/{project}/runs/{approval_id}/followup/proposals/live/{operation}',dependencies=[Depends(json_only)])
def live_proposal_operation(project:str,approval_id:str,operation:Literal['permit','confirm','send','revoke'],
                            body:ProposalOperation,service=Depends(proposal_live_service)):
    if service is None:
        raise HTTPException(403,'proposal_live_disabled')
    if service.project != project or service.approval_id != approval_id:
        raise HTTPException(409,'proposal_service_scope_mismatch')
    panel = _read(_proposal_status,project,approval_id,None)
    panel = _read(_live_proposal_status,panel,project,approval_id,service)
    if not panel['preview'] or panel['preview']['request_hash'] != body.request_hash:
        raise HTTPException(409,'proposal_preview_changed')
    state, operator = panel['live_dispatch'], getpass.getuser()
    binding=dict(chain_id=body.chain_id,round_number=body.round_number)
    if any(state[key] is not None and state[key]!=binding for key in ('permit_binding','grant_binding')):
        raise HTTPException(409,'proposal_chain_binding_mismatch')
    from app.research_lab.followup.proposal_dispatch import LiveProposalDispatch
    if operation!='revoke':
        from app.research_lab.chain_budget import check_binding
        _read(check_binding,WORKSPACE_ROOT,project,body.chain_id,body.round_number)
    service=LiveProposalDispatch(service.workspace,project,approval_id,live_enabled=service.access.live_enabled,
        chain_id=body.chain_id,round_number=body.round_number)
    if operation == 'permit':
        if state['permission'] == 'missing':
            _read(service.permit_export,body.request_hash,operator)
        elif state['permission'] != 'active':
            raise HTTPException(409,'proposal_permission_inactive')
    elif operation == 'revoke':
        if not state['permit_id']:
            raise HTTPException(409,'proposal_permission_missing')
        _read(service.revoke_export,state['permit_id'])
    elif operation == 'confirm':
        if state['permission'] != 'active':
            raise HTTPException(409,'proposal_permission_inactive')
        if not state['grant_id']:
            _read(service.authorize_live,body.request_hash,operator,state['permit_id'])
    else:
        if not state['grant_id']:
            raise HTTPException(409,'proposal_confirmation_required')
        _read(service.send,state['grant_id'],operator)
    panel = _read(_proposal_status,project,approval_id,None)
    return _read(_live_proposal_status,panel,project,approval_id,service)


@router.post('/projects/{project}/runs/{approval_id}/followup/proposals/{operation}',dependencies=[Depends(json_only)])
def proposal_operation(project:str,approval_id:str,operation:Literal['confirm','send'],
                       body:ProposalOperation,transport=Depends(proposal_transport)):
    if transport is None:
        raise HTTPException(403,'proposal_dispatch_disabled')
    from app.research_lab.followup.proposal_dispatch import FixedProposalDispatch
    from app.research_lab.planning import ResearchWorkspace
    panel = _read(_proposal_status,project,approval_id,transport)
    if not panel['preview'] or panel['preview']['request_hash'] != body.request_hash:
        raise HTTPException(409,'proposal_preview_changed')
    binding=dict(chain_id=body.chain_id,round_number=body.round_number)
    if panel['dispatch'].get('grant_binding') is not None and panel['dispatch']['grant_binding']!=binding:
        raise HTTPException(409,'proposal_chain_binding_mismatch')
    from app.research_lab.chain_budget import check_binding
    _read(check_binding,WORKSPACE_ROOT,project,body.chain_id,body.round_number)
    dispatch = FixedProposalDispatch(ResearchWorkspace(WORKSPACE_ROOT), project, approval_id,
        chain_id=body.chain_id,round_number=body.round_number)
    if operation == 'confirm':
        if not panel['dispatch']['grant_id']:
            _read(dispatch.authorize, body.request_hash, 'local_operator')
    else:
        if not panel['dispatch']['grant_id']:
            raise HTTPException(409,'proposal_confirmation_required')
        _read(dispatch.simulate, panel['dispatch']['grant_id'], 'local_operator', transport)
    return _read(_proposal_status,project,approval_id,transport)


@router.post('/projects/{project}/runs/{approval_id}/cancel',dependencies=[Depends(json_only)])
def cancel_research(project:str,approval_id:str,body:CancelResearch):
    return _read(run_control.cancel,WORKSPACE_ROOT,project,approval_id,body.attempt_id,body.fingerprint)


@router.get('/projects/{project}/runs/{approval_id}/artifacts/{name}')
def run_artifact(project:str,approval_id:str,name:str):
    if name not in run_results.PUBLIC_FILES:raise HTTPException(400,'artifact_not_public')
    data,mime=_read(run_results.artifact_bytes,WORKSPACE_ROOT,project,approval_id,name)
    headers={'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'}
    if name=='report.html':
        headers['Content-Security-Policy']="sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; frame-ancestors 'self'"
    return Response(data,media_type=mime,headers=headers)

class LibraryBatchUserControl(Contract):
    review_version: str = Field(pattern=r'^[a-f0-9]{64}$')
    task_id: str = Field(min_length=1,max_length=200)
    expected_version: str = Field(pattern=r'^[a-f0-9]{64}$')
    state_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_id: str = Field(min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_.-]+$')
    action: Literal['pause','cancel','resume']
    reason: str = Field(min_length=1,max_length=600)


@router.get('/projects/{project}/team-review/library-batches/{batch_id}')
def library_batch_status(project:str,batch_id:str):
    from .research_library_batches import user_status
    return _read(user_status,WORKSPACE_ROOT,project,batch_id)


@router.post('/projects/{project}/team-review/library-batches/{batch_id}/control',dependencies=[Depends(json_only)])
def control_library_batch(project:str,batch_id:str,body:LibraryBatchUserControl):
    from .research_library_batches import user_control
    return _write(lambda flow:user_control(WORKSPACE_ROOT,project,batch_id,body.model_dump(),owner=flow.owner))
