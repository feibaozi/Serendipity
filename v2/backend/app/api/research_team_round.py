"""Project-bound team review. Only explicit writes may invoke a role provider."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from copy import deepcopy
import json
import logging
from pathlib import Path
import sqlite3
from pydantic import ValidationError
from app.research_lab.team_execution_errors import PlatformExecutionBlocked, RoleContractRejected, role_receipt_boundary
from app.research_lab.method_validation import MethodEvidenceError

from app.research_lab import chain_budget, dialogue, project_closure, team_consultation, team_coordination, team_dispatch, team_dispatch_summary, team_rejection
from app.research_lab import team_primary_repair
from app.research_lab import team_assistance_repair
from app.research_lab import team_action_repair, team_stalled_review, specialist_rounds, team_peer_update_review, team_owner_work
from app.research_lab import team_association_handoff as association
from app.research_lab.admission import ASSOCIATION, DESCRIPTION, assess_method
from app.research_lab.data_catalogue import read_registration
from app.research_lab.execution import DESCRIPTION_FIXED, FIXED
from app.research_lab.planning import canonical, seal
from app.research_lab.specialist_skills import SKILLS
from app.research_lab.team_role_delta import adoption
from app.research_lab.understanding_v2 import method_contract
from .research_metadata_jobs import MetadataDecision, MethodMetadataDecision, decision_contract, has_trial_dispatch_policy


TEAM_CONTRACT_VERSION = "summary_owner_episode_contract_v1"
_LOGGER = logging.getLogger(__name__)


class RoleReceiptPending(ValueError):
    """The original model ticket has no confirmed reply yet."""


class MethodFormatRejected(ValueError):
    """A paid SDK format failure was recorded for the same author to repair."""


class MethodFormatStalled(ValueError):
    """The same SDK node repeated a diagnosis without new task evidence."""

    def __init__(self, code):
        self.code = code
        super().__init__('SDK response format repeated without new evidence: ' + code)


def _method_projection(root, source):
    try:
        registration = read_registration(root, source["dataset_id"])
    except (FileNotFoundError, ValueError):
        return [], None
    if registration.get("program") is None or registration["source"] != source:
        return [], None
    projection = []
    for method, spec, fields in ((ASSOCIATION, FIXED, ("lookback", "threshold", "horizon")),
                                 (DESCRIPTION, DESCRIPTION_FIXED, ("lookback",))):
        known = assess_method(method, source, registration["facts"], registration["program"], registration["spec"])
        contract = method_contract(method)
        semantics = {k: contract[k] for k in ("supported_signal", "supported_outcome", "decision_time",
                                               "supported_metric") if k in contract}
        projection.append(dict(method_id=method, ready=known["ready"], blockers=known["blockers"],
            mode="retrospective", fixed_parameters={key:spec[key] for key in fields},
            metric_semantics=semantics,
            scope="metadata_structural_only", valid_observations=None, execution_authorized=False))
    return projection, registration["preview_hash"]


def _team_capabilities(root, project):
    chain = chain_budget.project_status(root, project)['chain']
    if chain and chain.get('team_authorization') and chain.get('role_design') and chain['root_project'] == project:
        return canonical(dict(dispatch_policy=chain['dispatch_policy'], role_design=True,
                              authorized_to_execute=False))
    return None


def _intent_materials(root, project, session, intent):
    if intent is None:
        return dict(intent_pending=canonical(dict(epoch=session['epoch'], state='user_confirmation_required')))
    from app.research_lab.intent_alignment import research_projection
    return dict(intent_confirmation=canonical(intent),
                research_intent=research_projection(root, project, intent))


def context(root, project):
    session = dialogue.read_dialogue(root, project)  # also checks local ownership
    from app.research_lab import intent_alignment
    intent = intent_alignment.read(root, project)['confirmation']
    with dialogue.connection(root) as db:
        row = db.execute("SELECT document FROM flow_sources WHERE dataset_id=?", (session["dataset_id"],)).fetchone()
        from app.research_lab.intraday_selection import projection
        intraday = projection(db, project, session["epoch"])
    if row is None and session["dataset_id"] is None:
        # Intent alignment is available before any research source is selected.
        materials = {}
        capabilities = _team_capabilities(root, project)
        if capabilities is not None:
            materials['team_capabilities'] = capabilities
        materials.update(_intent_materials(root, project, session, intent))
        from app.research_lab.team_research_input import projection as research_input_projection
        materials.update(research_input_projection(root, project))
        version = seal([TEAM_CONTRACT_VERSION, project, session["epoch"], session["original_text"], materials, None])
        path = Path(root) / ("team-review-" + version + ".sqlite")
        if path.is_symlink():
            raise ValueError("unexpected review journal")
        return session["original_text"], materials, version, path
    if row is None:
        raise ValueError("missing project source")
    source = json.loads(row[0])
    directory = {k: source[k] for k in
                 ("dataset_id", "sha256", "available_time", "research_allowed", "volume_unit", "adjustment")}
    methods, registration_ref = _method_projection(root, source)
    if methods:
        directory["method_admission"] = methods
    selection = association.projection(root, project, session["epoch"])
    if selection:
        directory[association.MATERIAL] = selection[0]
    if not selection:
        from app.research_lab.chain_budget import project_status
        chain = project_status(root, project)['chain']
        if chain and chain.get('role_design') and chain['root_project']==project:
            directory['role_design'] = True
            if chain.get('dispatch_policy') in chain_budget.TRIAL_DISPATCH_POLICIES:
                directory['dispatch_policy'] = chain['dispatch_policy']
            if 'synthetic_tools' in chain:
                directory['synthetic_tools'] = dict(scope='synthetic_only', at_authorization=chain['synthetic_tools'],
                    current_contract_tool='prototype_capabilities', formal_execution_authorized=False)
    materials = {"dataset": canonical(directory)}
    capabilities = _team_capabilities(root, project)
    if capabilities is not None:
        materials['team_capabilities'] = capabilities
    materials.update(_intent_materials(root, project, session, intent))
    from app.research_lab.team_research_input import projection as research_input_projection
    materials.update(research_input_projection(root, project))
    if intraday:
        materials["intraday_catalogue"] = intraday
        directory["registered_calendar"] = source["calendar"]
        materials["dataset"] = canonical(directory)
    question = session["original_text"]
    from app.research_lab import team_description_plan
    if not selection and question in (team_description_plan.QUESTION, team_description_plan.REGISTERED_QUESTION) and not session["answers"]:
        try:
            spec = team_description_plan._spec(root, session["dataset_id"], question)
        except (KeyError, ValueError, FileNotFoundError):
            pass  # Review may still explain why the fixed plan is unavailable.
        else:
            materials[team_description_plan.SOURCE] = canonical(spec)
    version_parts = [TEAM_CONTRACT_VERSION, project, session["epoch"], question, materials, seal(source)]
    if registration_ref is not None:
        version_parts.append(registration_ref)
    if selection:
        version_parts.append(selection[1])
    version = seal(version_parts)
    path = Path(root) / ("team-review-" + version + ".sqlite")
    if path.is_symlink():
        raise ValueError("unexpected review journal")
    return question, materials, version, path


def _project(project, version, state):
    tasks = []
    for task_id, task in state["tasks"].items():
        role = task["role"]
        status = task["state"]
        dependencies = task["depends_on"]
        from .research_team_schedule import task_explanation
        reason = task_explanation(task,state['tasks'])['description']
        reply = task.get("reply")
        opinion = ""
        if reply and task["kind"] == "assistance":
            opinion = reply.get("finding", "")
        elif reply and role == "data":
            opinion = "；".join(filter(None, [reply.get("observed"), *(v["text"] for v in reply["limits"])]))
        elif reply and role == "method":
            opinion = "；".join(filter(None, [reply.get("reason"), reply.get("decision_use")]))
        elif reply:
            opinion = adoption(dict(role=role, proposal=reply, basis=reply['refs']))['independent_text']
        tasks.append(dict(task_id=task_id, role=role, kind=task["kind"],
                          parent_origin=task['parent_origin'],
                          parent_task_id=task.get("parent_task_id"), request_id=task.get("request_id"), goal=task["goal"],
                          predecessor_task_id=task['predecessor_task_id'], replaced_by=task.get('replaced_by'),
                          creator_application=task['creator_application'],
                          approach=task['successor_spec']['approach'] if task['successor_spec'] else None,
                          decision_use=task['successor_spec']['decision_use'] if task['successor_spec'] else None,
                          completion_criteria=task["completion_criteria"],
                          assignment=task["assignment"], depends_on=dependencies,
                          progress_binding=task.get("progress_binding"),
                          peer_messages=[dict(request_id=request_id, message_id=message['message_id'],
                              kind=message['op'], text=message['decision']['reason'] if message['op'] in ('peer_disposition', 'peer_reassignment')
                                  else message.get('error') or (message.get('reply') or {}).get('finding', ''),
                              repair_of_failure=message.get('repair_of_failure'))
                              for request_id, messages in task.get('peer_messages', {}).items() for message in messages],
                          needs_peer_review=bool(task.get('peer_review_pending')),
                          status=status, reason=reason, opinion=opinion))
    first = state['first_reply']
    publication = state['primary_publication']
    return dict(project_id=project, review_version=version, state=state["state"], phase=state['phase'], tasks=tasks,
                primary_publication_binding=publication['binding'] if publication else None,
                initial_answer=first['initial_answer'] if first else None, minimum_delivery=first['minimum_delivery'] if first else None,
                can_start=False, reason="有失败或依赖受阻，供负责人审阅。" if any(t["status"] in
                ("failed", "blocked") for t in tasks) else "")


def _saved(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return None
    rows = team_dispatch._history(db, version)
    return team_dispatch._state(rows) if rows else None


def coordinate_feedback(root, project, version, task_id, *, chain_id, round_number, reservation, **feedback):
    """Stage local feedback against the current journal and existing chain, without sending."""
    _, _, current, path = context(root, project)
    if current != version or not path.is_file() or project_closure.status(root, project)["closed"]:
        raise ValueError("team review no longer current")
    with closing(specialist_rounds.connect_writer(path)) as journal, journal:
        journal.execute("BEGIN IMMEDIATE")
        if context(root, project)[2] != version or project_closure.status(root, project)["closed"]:
            raise ValueError("team review no longer current")
        with dialogue.connection(root) as ledger:
            chain_budget.require_binding(ledger, project, chain_id, round_number)
            if chain_id is None:
                raise ValueError("feedback requires an existing research chain")
            if any(type(reservation.get(k)) is not int or reservation[k] < 0
                   for k in ("reserve_tokens", "reserve_cost_micros")):
                raise ValueError("invalid feedback reservation estimate")
            reason = chain_budget.model_capacity_reason(ledger, chain_id,
                dict(reservation, project_id=project), round_number)
        return team_dispatch.feedback(journal, version, task_id, capacity_reason=reason, **feedback)


def _repair_view(db, version, stage, binding):
    correction = team_rejection.replay(db, version, stage, binding) if binding else None
    if correction is None:
        return None
    hold = correction['result']['raw'] if correction['status'] == 'hold' else {}
    return dict(status=correction['status'], attempts=len(correction['claims']),
        claim_binding=correction['claim']['binding'] if correction['claim'] else None,
        reason=hold.get('reason'), reopen_when=hold.get('reopen_when'))


def _prototype_views(db, version, task_id):
    from . import research_team_tools as tools
    result = []
    for row in team_dispatch._history(db, version):
        sent = row['event']
        if sent['op'] != 'dispatch' or sent['task_id'] != task_id:
            continue
        journal = specialist_rounds.history(db, ['role_local_tools', version, sent['role'], sent['request']['binding']])
        for index in range(0, len(journal) - 1, 2):
            request, output = journal[index]['event'], journal[index + 1]
            if request['request']['intent'].get('op') != 'prototype_run':
                continue
            ref = tools.source_ref(request['request']['intent'], output['binding'])
            event = tools.validate_source(db, version, ref)
            value = json.loads(event['value'])
            spec = value.get('prototype')
            result.append(dict(source_ref=ref, prototype_hash=value.get('prototype_hash'),
                parent_prototype=spec['parent_prototype'] if spec else None, status=value['status'],
                purpose=spec['purpose'] if spec else None, decision_use=spec['decision_use'] if spec else None,
                inputs=spec['tables'] if spec else None, expected=spec['expectation']['table'] if spec else None,
                actual=value.get('actual_output'), differences=value.get('differences', []),
                safe_errors=value.get('safe_errors', []), execution=value.get('execution')))
    return result


def _stalled_effects(db, version, decision, application, task_kind):
    affected, successor = [], None
    if decision is not None:
        if decision['action'] == 'stop_affected':
            affected = decision['affected_task_ids']
        else:
            row = next(row for row in team_dispatch._history(db, version)
                       if row['binding'] == application['binding'])
            successor = row['event']['assignment']['task_id']
            if task_kind == 'assistance':
                event = team_dispatch.require_assistance_successor(db, version, successor)['event']
                affected = [event['task_id']]
            else:
                event = team_dispatch.require_successor(db, version, successor)['event']
                affected = [event['task_id'], *(item['task_id'] for item in event['redirects'])]
    return affected,successor


def _stalled_view(db, version, record):
    decision = record['decision'] if record['status'] == 'accepted' else None
    affected,successor=_stalled_effects(db,version,decision,record['application'],record['claim']['task_kind'])
    return dict(source=record['source'], task_kind=record['claim']['task_kind'], action_kind=record['claim']['action_kind'],
        binding=record['claim']['binding'],origin=dict(kind='legacy',claim_binding=record['claim']['binding'],repair_binding=record['repair_binding']),
        status=record['status'], reason=decision['reason'] if decision else None, decision=decision,
        application=record['application'],
        repair=_repair_view(db, version, 'stalled_review', record['claim']['binding']),
        affected_task_ids=affected, candidate_task_ids=record['claim']['affected_task_ids'],
        successor_task_id=successor)


def _stalled_views(db,version):
    from app.research_lab import team_stalled_work
    current=team_stalled_work.owner_records(db,version)
    sources={seal(item['source']) for item in current}
    result=[_stalled_view(db,version,record) for record in _stalled_records(db,version) if seal(record['source']) not in sources]
    for item in current:
        row,packet,outcome=item['row'],item['packet'],item['owner_result']
        origin=dict(stage='stalled_review',request_binding=row['event']['episode_binding'])
        owner_id=seal([packet['project'],version,origin])
        owner=team_owner_work.replay(db,version,owner_id)
        decision=None
        if outcome is not None:
            team_stalled_work.require_owner_review(db,version,row['binding'],outcome['binding'])
            decision=outcome['event']['decision']
        affected,successor=_stalled_effects(db,version,decision,item['application'],packet['task_kind'])
        business=owner['claim']['current_business_request'] if owner and owner['claim'] else packet
        result.append(dict(binding=row['binding'],source=item['source'],task_kind=packet['task_kind'],action_kind=packet['action_kind'],
            origin=dict(kind='owner_work',source_binding=row['binding'],owner_result_binding=outcome['binding'] if outcome else None,
                        owner_work_id=owner_id if owner else None),
            status='accepted' if outcome else owner['state'] if owner else 'ready',decision=decision,
            reason=decision['reason'] if decision else None,application=item['application'],repair=None,
            affected_task_ids=affected,candidate_task_ids=business['affected_task_ids'],successor_task_id=successor,
            legacy_receipts=[{key:debt[key] for key in ('kind','claim_binding','result_binding')} for debt in row['event']['legacy_debt']]))
    return result


def _reviewable_terminal(tasks):
    return any(task['status'] == 'returned' for task in tasks) or (
        any(task['status'] == 'stopped' for task in tasks)
        and all(task['status'] in ('stopped', 'blocked') for task in tasks))


def _peer_update_views(db, version):
    views = []
    records = team_peer_update_review.records(db, version)
    successors = {}
    for record in records:
        if record.get('effective_origin') == 'owner_work':
            continue
        for claim in record['claims']:
            packet = claim['packet']
            if packet['reopen'] is not None:
                parent = packet['reopen']['from']
                successors[(seal(parent['source']), parent['claim_binding'])] = packet['binding']
    for record in records:
        if record.get('effective_origin') == 'owner_work':
            continue
        results = list(record['results'])
        if not any(item['claim_binding'] == record['claim']['binding'] for item in results):
            results.append(dict(packet=record['claim'], claim_binding=record['claim']['binding'],
                status=record['status'], decision=record['decision'], application=record['application'],
                repair_binding=record['repair_binding']))
        for result in results:
            packet = result['packet']
            views.append(dict(source=record['source'], phase=packet['phase'], binding=result['claim_binding'],
                origin=dict(kind='legacy',claim_binding=result['claim_binding'],repair_binding=result['repair_binding']),
                current=result['claim_binding'] == record['claim']['binding'], status=result['status'],
                reopen=packet['reopen'],
                revision_decision=packet['revision_decision'],
                continued_by=successors.get((seal(record['source']), result['claim_binding'])),
                new_work_id=packet['new_work_id'], decision=result['decision'], application=result['application'],
                repair=_repair_view(db, version, 'peer_update_review', result['claim_binding'])))
    if not any(record.get('effective_origin') == 'owner_work' for record in records):
        return views
    from app.research_lab import team_peer_update_work
    owners = team_owner_work.records(db,version)
    for item in team_peer_update_work.owner_records(db,version):
        source_row, packet, result = item['row'], item['packet'], item['owner_result']
        current = team_peer_update_review.replay(db,version,item['source'])
        owner = next((record for record in owners if record['stage_origin']==dict(
            stage='peer_update_review',request_binding=source_row['event']['episode_binding'])),None)
        effective = (team_peer_update_work.require_owner_review(db,version,source_row['binding'],result['binding'])
                     if result is not None else None)
        views.append(dict(source=item['source'],phase=packet['phase'],binding=source_row['binding'],
            origin=dict(kind='owner_work',source_binding=source_row['binding'],
                owner_result_binding=result['binding'] if result else None,
                owner_work_id=owner['owner_work_id'] if owner else None),
            current=current['source_snapshot']['binding']==source_row['binding'],
            status=result['event']['status'] if result else owner['state'] if owner else 'pending',
            reopen=packet['reopen'],revision_decision=packet['revision_decision'],continued_by=None,
            new_work_id=packet['new_work_id'],decision=effective['decision'] if effective else None,
            application=effective['application'] if effective else None,repair=None))
    return views


def _with_summary(db, root, project, version, state, closed, provider, *, dispatch_rows=None):
    dispatch_rows = team_dispatch._history(db, version) if dispatch_rows is None else dispatch_rows
    saved_summary = team_dispatch_summary._saved(db, version) if not closed else None
    view = _project(project, version, state)
    from app.research_lab import team_followup_handoff
    view['local_handoffs'] = team_followup_handoff.project_view(db, root, project, version)
    view['owner_works'] = _owner_views(db, version)
    terminals=team_consultation.pending_owner_terminals(db,version)
    if terminals:
        view['owner_helper_terminals']=[dict(role=state['tasks'][message['task_id']]['role'],
            **{key:message[key] for key in ('request_id','task_id','parent_origin','message_id','family',
                'claim_binding','result_binding','status','hold_opinion','safe_errors')}) for message in terminals]
    view['pending_peer_updates'] = team_dispatch.pending_peer_updates(db, version)
    pending_tasks = {source['task_id'] for source in view['pending_peer_updates']}
    for task in view['tasks']:
        task['needs_peer_review'] = task['task_id'] in pending_tasks
    view['peer_update_reviews'] = _peer_update_views(db, version)
    view['stalled_reviews'] = _stalled_views(db,version)
    checkpoints = [row['event'] for row in dispatch_rows
                   if row['event']['op'] == 'checkpoint' and row['event']['action_receipt'] is not None]
    for task in view['tasks']:
        task['prototypes'] = _prototype_views(db, version, task['task_id'])
        task['progress_repairs'] = [dict(repair_binding=event['action_receipt']['repair_binding'],
            action_kind=event['action_receipt']['action_kind'],
            progress_binding=event['progress_binding'])
            for event in checkpoints if event['task_id'] == task['task_id']]
    active_repairs = {}
    for task in view['tasks']:
        from .research_role_transport import task_ticket
        sent = team_dispatch._sent(dispatch_rows, task['task_id'])
        if sent is not None:
            stage = _repair_stage(db, version, task['task_id'], sent['request']['binding'])
            repair = _repair_view(db, version, stage, task_ticket(project, version, sent['request']))
            task['repair'] = repair
            if task['status'] == 'failed' and repair and repair['status'] != 'accepted':
                active_repairs[task['task_id']] = repair
    view["coordinations"] = []
    for case_id in state["coordinations"]:
        record = team_coordination.replay(db, version, case_id)
        request = record["request"]
        status = ("superseded" if record['superseded'] else
                  {"pending": "pending", "claimed": "awaiting_receipt", "applied": "resolved", "rejected": "rejected"}[record["status"]])
        repair = (_repair_view(db, version, 'coordination', record['claim']['binding'])
                  if state['coordinations'][case_id].get('rejected') else None)
        view["coordinations"].append(dict(case_id=case_id, task_id=request["task_id"], repair=repair,
            **request["request"], state=status, decision=record["decision"],
            reason=record["reason"] if status == 'rejected' else None))
    current = team_dispatch_summary.status(db, version)
    ready = current["state"] == "awaiting_summary" and _reviewable_terminal(view['tasks'])
    view.update(state='repairing' if active_repairs else current["state"], summary_version=current["binding"], can_summarize=
                ready and not closed and not active_repairs and callable(getattr(provider, "owner_work", None)),
                summary=current["summary"] if current["state"] == "summarized" else None)
    view['summary_repair'] = _repair_view(db, version, 'summary', current['binding'])
    if current["state"] == "stale":
        view.update(summary_version=None, reason="来源或工作记录已变更，须重新审阅；旧建议不再适用。")
    elif current['state'] == 'awaiting_summary' and not ready:
        view['reason'] = '尚无成功成果或已完成的负责人处置；保留失败原因。'
    elif ready and not view["can_summarize"]:
        view['reason'] = ('课题已结项，原专员回执保留。' if closed else
                          '原专员回执已保留；当前汇总执行条件未满足，具体等待与研究链状态见调度说明。')
    saved = current["state"] == "summarized"
    view["summary_receipt"] = current["receipt"] if saved else None
    from app.research_lab import team_user_delivery_intent
    view['user_delivery_intents'] = team_user_delivery_intent.summary_records(db, version, dispatch_rows)
    from app.research_lab.team_plan_material_requests import preview as material_requests
    view['material_requests'] = material_requests(project, version, current) if saved and not closed else []
    from app.research_lab import team_user_clarification
    view['owner_user_requests'] = team_user_clarification.owner_request_options(
        db, root, project, version, saved_summary) if not closed else []
    if saved and not closed and current['summary']['next_step'] in ('ask_user', 'prepare_plan'):
        previous = saved_summary
        view['clarification_questions'] = team_user_clarification.options(db, root, project, version, previous)
    view["can_prepare_plan"] = bool(saved and not closed and
        current["summary"]["next_step"] == "prepare_plan" and
        (team_dispatch_summary.admitted_fixed_spec(current["evidence"]) or
         association.recommended(current["evidence"],current["summary"])))
    if saved and not closed and current["summary"]["next_step"] == "prepare_plan" and not view["can_prepare_plan"]:
        view["reason"] = "负责人建议准备计划；当前回执未满足已确认规格的计划交接条件。"
    from app.research_lab import team_supplement_review
    if not closed and team_supplement_review.pending_permissions(db, project, version):
        view.update(state='awaiting_supplement_review', summary=None, summary_receipt=None,
            summary_version=None, can_summarize=False, can_prepare_plan=False,
            reason='获准补充等待原题负责人审阅，原交付保留。')
    from app.research_lab import team_contract_continuation
    if not closed and team_contract_continuation.pending_permissions(db, project, version):
        view.update(state='awaiting_contract_review', summary=None, summary_receipt=None,
            summary_version=None, can_summarize=False, can_prepare_plan=False,
            reason='新工作合同等待原题负责人接回，原交付保留。')
    if view['summary_receipt'] is None:
        view['material_requests'] = []
    return view


def _owner_views(db, version):
    result = []
    for record in team_owner_work.records(db, version):
        steps = []
        for step in record['steps']:
            receipt = step['receipt']
            if receipt and receipt['output_kind']=='stall_disposition' and receipt['application'] is not None:
                from ..research_lab import team_owner_stall
                team_owner_stall.require_disposition(db,version,record['owner_work_id'],receipt['step_binding'])
            visible_value = receipt['value'] if receipt and receipt['output_kind']!='task_progress' else None
            if visible_value and receipt['output_kind']=='ask_role':
                visible_value={k:v for k,v in visible_value.items() if k!='continuation'}
            steps.append(dict(step_binding=step['packet']['binding'], status=step['status'],
                output_kind=receipt['output_kind'] if receipt else None,
                value=visible_value,
                application=receipt['application'] if receipt else None,
                safe_errors=step['safe_errors']))
        item=dict(owner_work_id=record['owner_work_id'], stage_origin=record['stage_origin'],
            state=record['state'], peer_messages=record['peer_messages'],
            steps=steps, application=record['application'])
        if record.get('stall') is not None:
            from ..research_lab import team_owner_stall
            matter=team_owner_stall.require_stall(db,version,record['owner_work_id'],record['stall']['case_id'])
            item['stall']=dict(case_id=record['stall']['case_id'],source=matter['source'],
                minimum_delivery=record['claim']['minimum_delivery'],
                state='resolved' if record['state']=='completed' else 'paused' if record['state']=='paused' else 'open',
                reads=[dict(binding=row['binding'],read_from=row['event']['read_from'],basis_binding=row['event']['basis_binding']) for row in matter['reads']])
        result.append(item)
    return result


def panel(root, project, provider):
    question, materials, version, path = context(root, project)
    closed = project_closure.status(root, project)["closed"]
    if path.is_file():
        with specialist_rounds.journal_read_transaction(path) as db, team_dispatch_summary.proof_scope(db):
            rows = team_dispatch._history(db, version)
            saved = team_dispatch._state(rows) if rows else None
            if saved:
                return _with_summary(db, root, project, version, saved, closed, provider, dispatch_rows=rows)
    reason = ""
    if closed:
        reason = "课题已结项。"
    elif provider is None:
        reason = ("请先确认当前研究理解和最低交付。" if "intent_pending" in materials else
                  "团队审阅不可用，请核对本课题的有效研究链、剩余额度与渠道配置。")
    if not closed:
        from .research_role_transport import lead_start_context, LegacyLeadIntakePending
        status = chain_budget.project_status(root, project)['chain']
        if (status and status.get('team_authorization') and status['effective_state'] == 'active'
                and 'intent_pending' not in materials):
            try:
                lead_start_context(root, project, version, status['chain_id'])
            except LegacyLeadIntakePending:
                return dict(project_id=project, review_version=version, phase='not_started',
                    state='needs_reconciliation', reason='旧首答票据尚待核对收件，未发送新版首问。', can_start=False,
                    initial_answer=None, minimum_delivery=None, primary_publication_binding=None,
                    tasks=[], coordinations=[], owner_works=[], local_handoffs=[], summary_repair=None,
                    summary=None, summary_version=None, can_summarize=False, can_prepare_plan=False)
    return dict(project_id=project, review_version=version, can_start=not reason,
                phase='not_started', state='blocked' if reason else 'empty',
                initial_answer=None, minimum_delivery=None, primary_publication_binding=None,
                reason=reason, tasks=[], coordinations=[], owner_works=[], local_handoffs=[], summary_repair=None,
                summary=None, summary_version=None, can_summarize=False, can_prepare_plan=False)


def lead_request(question, materials, version):
    model = decision_contract(materials)
    schema = model.model_json_schema()
    allowed_refs = sorted({"_question", *materials})
    definition = schema["properties"]["assignments"]["items"]["$ref"].split("/")[-1]
    schema["$defs"][definition]["properties"]["refs"]["items"]["enum"] = allowed_refs
    local = "intraday_catalogue" in materials
    tools = ("选定的日内目录可由专员通过受限本地工具核查；只收摘要和引用，不读原始行、不计算。"
             "区分正式方法执行准入与只读小批方案预检。若要求方法使用本轮实际取数证据预检，"
             "方法应依赖数据回件；只做独立方法讨论时不必建立依赖。"
             if local else
             "本次权限只允许核对所给目录与方法元信息；不得要求专员读明细、计算、验证实际数值或以题面当观测。")
    assignment_scope = ("按关键未知点名所需职责，为每项任务写具体 goal 和 completion_criteria。"
                        "同一角色可以承担多项任务，每项给唯一 task_ref；depends_on 只引用本轮已派任务的 task_ref。"
                        "明确 initial_answer 和 minimum_delivery，保留用户原话与本轮理解的出处，不代用户确认。")
    if json.loads(materials.get('dataset','{}')).get('role_design') is True:
        assignment_scope += '拟交付研究设计时，把 dataset 分给方法专员；准备可执行计划需数据与方法分别核实。'
    closing_instruction = '本轮不汇总、不批准或执行。'
    if model is MethodMetadataDecision:
        assignment_scope += ('方法派工须明确 method_delivery：candidate 交候选设计；validated_method 须自主试跑后推荐或提交具体受阻报告。'
                             '其他角色填 null。方法专员在原任务内直接试跑、修订和求助，无需逐次批准。')
    if has_trial_dispatch_policy(materials):
        tools = ('有选定日内目录时，专员可经现有受限工具做获准的本地只读核查，只收摘要和引用。' if local else
                 '正式材料只按所给目录与方法元信息核查。')
        tools += ('正式研究计算需用户另行审批与启动。不得读取未经许可的明细、验证实际数值或把题面当观测。'
                  '角色可自主用自己构造的合成输入和受控原型工具验证方法或算子，决定是否试跑、修订或请同事复查。'
                  '合成试跑可在意图或正式材料尚待确认时独立进行，前提是它能解决眼前的设计问题；'
                  '不得替角色规定样例、方法或必须试跑。')
        if local:
            tools += ('区分正式方法准入和只读方案预检。若方法预检需要本轮取数回件，应依赖数据任务；独立工作不必加依赖。')
        closing_instruction = ('负责人首包只负责派工。每项派工的 refs 须包含负责人本步可见的全部非 _question 材料键，'
                               '因为派工说明可能基于完整上下文；_question 自动共享。引用不增加数据读取、模型外发或执行权限。')
    if model is MethodMetadataDecision:
        tools = ('角色可在职责内直接使用获准的本地核查和受控合成工具。确定或修订方法须实际尝试验证，'
                 '成功后附证据推荐，受阻则提交具体尝试与缺口交负责人决定。'
                 '样例、预期、修订和求助由角色自主决定，无需逐次批准。正式计算仍需用户批准并明确启动。')
    if "research_intent" in materials:
        assignment_scope += ("research_intent是当前用户确认版本的结构化研究理解，不是研究观测或计算许可。"
                             "definitions保留原origin，suggested仍是建议而不是用户逐项指定。"
                             "issues是尚待研究或澄清的事项；资料可用性由团队核查，关键用户意图由负责人集中询问。")
    return dict(question=question, materials=dict(materials), review_version=version,
        schema=schema, instruction=SKILLS["K1"] +
        " 主交付以用户原话为依据。观察单位、分组及比较对象按用户指定，"
        "不得用合并样本替代分组，也不得将总体题擅自拆成分组主结果。没有明确就审阅歧义，不代选。"
        + tools + assignment_scope +
        "refs 逐字选择 Schema 中的引用键；材料内容中的数据集编号、名称或指纹不是引用键。各自可核时无依赖；"
        "只有一方必须看到另一方回执才能判断时才填 depends_on。" + closing_instruction)


def _receive_role(db, version, role, packet, reply, *, producer=None):
    binding = packet["binding"]
    task_id = packet["task_id"]
    if isinstance(reply, dict) and set(reply) == {"task_progress"}:
        try:
            # The durable task chooses the frozen progress contract once;
            # the receipt path must not reinterpret it with a global model.
            with db:
                team_dispatch.checkpoint(db, version, task_id, binding=binding, progress=reply['task_progress'])
        except (RoleContractRejected, MethodEvidenceError, ValidationError):
            with db:
                team_dispatch.collect(db, version, task_id, binding=binding,
                    error="工作进度未通过任务或证据核对。", rejected_reply=reply, producer=producer)
    elif isinstance(reply, dict) and set(reply) == {"ask_role"}:
        try:
            with db:
                team_consultation.submit_task(db, version, binding, reply["ask_role"])
        except (RoleContractRejected, MethodEvidenceError, ValidationError):
            with db:
                team_dispatch.collect(db, version, task_id, binding=binding,
                                      error="协助请求未通过任务或材料范围核对。", rejected_reply=reply, producer=producer)
    elif isinstance(reply, dict) and set(reply) == {"coordination_request"}:
        try:
            with db:
                team_coordination.submit(db, version, task_id, binding=binding, request=reply["coordination_request"])
        except (RoleContractRejected, MethodEvidenceError, ValidationError):
            with db:
                team_dispatch.collect(db, version, task_id, binding=binding,
                    error="协调请求未通过任务或材料范围核对。", rejected_reply=reply, producer=producer)
    else:
        try:
            with db:
                team_dispatch.collect(db, version, task_id, binding=binding, reply=reply, producer=producer)
                _record_round_reply(db, version, task_id, binding)
        except (RoleContractRejected, MethodEvidenceError, ValidationError):
            with db:
                team_dispatch.collect(db, version, task_id, binding=binding,
                                      error="专员回执未通过合同校验，未重试。",
                                      rejected_reply=reply if isinstance(reply, dict) else None, producer=producer)


def _record_round_reply(db, version, task_id, request_binding):
    from app.research_lab import team_research_rounds as rounds

    rows = team_dispatch._history(db, version)
    project = rows[0]['event']['project']
    matching = [item for item in rounds.rounds(db, version, project).values()
                if task_id in item['task_ids']]
    if not matching:
        if team_dispatch.status(db, version)['tasks'][task_id]['kind'] == 'assistance':
            return
        raise ValueError('formal main reply requires its published research round')
    if len(matching) != 1:
        raise ValueError('main task belongs to multiple research rounds')
    received = next(row for row in reversed(rows) if row['event']['op'] in ('collect', 'repair_success')
                    and row['event']['task_id'] == task_id
                    and row['event']['binding'] == request_binding)
    if received['event'].get('error') is None:
        rounds.collect(db, version, project, matching[0]['round_id'], task_id, received['binding'])


def _receive_coordination(db, root, project, version, packet, raw):
    from .research_role_transport import _Provider, coordination_ticket
    with db:
        db.execute("BEGIN IMMEDIATE")
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError("coordination review no longer current")
            state = team_coordination.receive(db, version, packet["case_id"], binding=packet["binding"], raw=raw)
            record = team_coordination.replay(db, version, packet["case_id"])
            if record['status'] == 'rejected' and not record['superseded']:
                errors = team_rejection.safe_coordination_errors(packet, raw, ValueError(record['reason']))
                producer = dict(slot='coordination', ticket=coordination_ticket(project, version, packet),
                                wire_hash=seal(_Provider._messages(packet)))
                team_rejection.record(db, version, 'coordination', packet['binding'],
                                      raw=raw, errors=errors, producer=producer)
            return state


@role_receipt_boundary
def _receive_project_role(db, root, project, version, role, packet, raw, *, producer=None):
    # This is local receipt application, not permission for another model call.
    with db:
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta,project)
            if context(root,project)[2] != version:
                from app.research_lab import team_research_rounds
                from .research_role_transport import known_role_completion
                current = team_research_rounds.record_interruption(db, version, project, metadata=meta)
                if current is None or current['interruption'] is None:
                    raise PlatformExecutionBlocked('role_receipt_binding_invalid')
                member = meta.execute('SELECT chain_id FROM chain_members WHERE project_id=?', (project,)).fetchone()
                if member is None or known_role_completion(db, root, project, version, member[0], packet) != (raw, producer):
                    raise PlatformExecutionBlocked('role_receipt_binding_invalid')
            if isinstance(raw, dict) and set(raw) == {'tool_request'} and producer is not None:
                from .research_role_transport import _confirm_tool_completion
                from .research_team_tools import require_repeated_tool
                member = meta.execute('SELECT chain_id FROM chain_members WHERE project_id=?', (project,)).fetchone()
                with team_dispatch_summary.proof_scope(db):
                    if member is None or producer != _confirm_tool_completion(db, root, project, version, member[0],
                            packet, producer['tool_turn'], raw):
                        raise PlatformExecutionBlocked('role_receipt_binding_invalid')
                require_repeated_tool(db, version, packet['task_id'], packet['binding'], raw, producer)
                team_dispatch.collect(db, version, packet['task_id'], binding=packet['binding'],
                    error='相同工具请求已有结果，本次未重复执行。请原作者交代已知依据与缺口，或说明暂停及重开条件。',
                    rejected_reply=raw, producer=producer, receipt_kind='repeated_tool_intent')
            else:
                _receive_role(db, version, role, packet, raw, producer=producer)
            _record_role_rejection(db, project, version, role, packet, raw, producer=producer)


def _archive_interrupted_owner_work(db, root, project, version, packet, raw, metadata):
    from .research_role_transport import interrupted_owner_receipt
    from app.research_lab import team_research_rounds

    interrupted = interrupted_owner_receipt(db, root, project, version, packet)
    if interrupted is None:
        return False
    original, disposition, source = interrupted
    if original != raw:
        raise ValueError('interrupted owner reply differs from its exact paid original')
    producer = dict(slot='owner_work', ticket=disposition['ticket'], wire_hash=disposition['wire_hash'])
    team_owner_work.archive_interrupted_receipt(db, version, packet['owner_work_id'],
        packet['binding'], raw=raw, producer=producer, disposition=disposition,
        source=source, metadata=metadata)
    team_research_rounds.record_late_owner_reply(db, version, project,
        packet['owner_work_id'], packet['binding'])
    return True


def _receive_owner_work(db, root, project, version, packet, raw, *, expired_chain_id=None):
    from .research_role_transport import _owner_work_projection, _immutable_owner_messages, _known_reply, superseded_owner_disposition
    from app.research_lab import team_research_rounds, owner_transport_recovery
    from app.research_lab.team_round_interruptions import intent_interruption
    with db:
        db.execute('BEGIN IMMEDIATE')
        with dialogue.connection(root) as metadata:
            metadata.execute('BEGIN')
            team_research_rounds.record_interruption(db, version, project, metadata=metadata)
            if _archive_interrupted_owner_work(db, root, project, version, packet, raw, metadata):
                db.commit()
                return
        disposition = superseded_owner_disposition(db, root, project, version, packet, raw)
        if disposition is not None:
            team_owner_work.archive_superseded_receipt(db, version, packet['owner_work_id'],
                packet['binding'], disposition=disposition)
            db.commit()
            return
        ticket = team_owner_work.ticket(packet)
        with dialogue.connection(root) as ledger:
            attempt = owner_transport_recovery.resolve(ledger, project, ticket)
        if attempt is None:
            raise ValueError('owner response has no original model receipt')
        chain = attempt['link'][0]
        owner_state = team_owner_work.replay(db, version, packet['owner_work_id'])
        if owner_state['state'] == 'claimed' and owner_state['claim'] == packet:
            wire = _owner_work_projection(db, root, project, version, chain, packet, ticket,
                for_send=True)['messages']
        else:
            wire = _immutable_owner_messages(db, root, project, version, chain, packet, ticket)
        producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(wire))
        if _known_reply(root, project, 'owner_work', ticket, chain, expected_wire_hash=producer['wire_hash']) != raw:
            raise ValueError('owner response differs from its original paid receipt')
        team_owner_work.receive(db, version, packet['owner_work_id'],
            step_binding=packet['binding'], raw=raw, producer=producer)
        _record_round_owner(db, version, project, packet)
        # Validate and commit together, after staging the review changes.
        # Replaying the owner's evidence can take longer than a concurrent
        # model grant can wait for the metadata writer.
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if intent_interruption(meta, project, packet['materials'].get('intent_confirmation')) is not None:
                # A stop or answer may commit during the expensive evidence proof.
                # Roll back every staged business write, then retain the paid original.
                db.rollback()
                db.execute('BEGIN IMMEDIATE')
                team_research_rounds.record_interruption(db, version, project, metadata=meta)
                if not _archive_interrupted_owner_work(db, root, project, version, packet, raw, meta):
                    raise ValueError('interrupted owner work lacks its exact paid original')
                db.commit()
                return
            if context(root, project)[2] != version:
                raise ValueError('owner work no longer current')
            if expired_chain_id is not None:
                from app.research_lab import chain_budget

                chain = chain_budget.project_status(root, project)['chain']
                expired = chain and (chain['effective_state'] == 'expired'
                    or chain['effective_state'] == 'stopped' and chain.get('reason') == 'expired')
                if (not expired or chain['chain_id'] != expired_chain_id or chain['mode'] != 'live'
                        or not chain.get('team_authorization')
                        or chain['root_project'] != project or 'scope_changed' in chain['resume_blockers']):
                    raise ValueError('expired owner receipt no longer belongs to this review')
            db.commit()


def _record_round_owner(db, version, project, packet):
    from app.research_lab import team_research_rounds as rounds

    state = team_owner_work.replay(db, version, packet['owner_work_id'])
    step = next(item for item in state['steps'] if item['packet']['binding'] == packet['binding'])
    raw = step.get('raw')
    review_action = (isinstance(raw, dict) and len(raw) == 1
                     and next(iter(raw)) in ('business_decision', 'assign_work', 'review_work'))
    if (not review_action or packet['stage_origin']['stage'] not in ('lead', 'summary')
            and 'assign_work' not in raw):
        return
    saved = list(rounds.rounds(db, version, project).values())
    application = (step.get('receipt') or {}).get('application')
    if application:
        published = next((item for item in saved if item['publication_binding'] == application['binding']), None)
        if published is not None:
            # Redelivery belongs to its original round, even if a later round is ready.
            rounds.publish(db, version, project, application['binding'], previous_round=published['previous_round'])
            return
        attached = next((item for item in saved if any(
            addition['publication_binding']==application['binding']
            for addition in item['assignment_attachments'])),None)
        if attached is not None:
            rounds.attach_assignment(db,version,project,attached['round_id'],application['binding'])
            return
    if (saved and review_action and packet['stage_origin']['stage'] == 'summary'
            and not (saved[-1]['review'] and saved[-1]['review']['phase'] == 'applied')):
        rounds.record_review(db, version, project, saved[-1]['round_id'],
                             packet['owner_work_id'], packet['binding'])
    if step['status'] != 'accepted':
        return
    receipt = team_owner_work.require_result(db, version, packet['owner_work_id'], packet['binding'])
    application = receipt['application']
    if application is None:
        return
    if receipt['output_kind'] == 'assign_work' or (
            receipt['output_kind'] == 'business_decision' and packet['stage_origin']['stage'] == 'lead'):
        if receipt['output_kind']=='assign_work' and saved and packet['stage_origin']['stage']!='summary':
            rounds.attach_assignment(db,version,project,saved[-1]['round_id'],application['binding'])
            return
        rounds.publish(db, version, project, application['binding'],
                       previous_round=saved[-1]['round_id'] if saved else None)


def _receive_owner_json_format(db, root, project, version, provider, packet, rejection):
    try:
        return _apply_owner_json_format(db,root,project,version,provider,packet,rejection)
    except PlatformExecutionBlocked:
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('owner_step_binding_invalid') from error


def _apply_owner_json_format(db, root, project, version, provider, packet, rejection):
    from .research_role_transport import _Provider, verified_format_rejection
    ticket = team_owner_work.ticket(packet)
    wire = _Provider._messages(packet)
    diagnostic = verified_format_rejection(root,project,'owner_work',ticket,wire,provider.chain)
    if rejection.ticket != ticket or diagnostic['provider_format_rejection']['content_hash'] != rejection.content_hash:
        raise PlatformExecutionBlocked('owner_step_binding_invalid')
    producer = dict(slot='owner_work',ticket=ticket,wire_hash=seal(wire))
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta,project)
            if context(root,project)[2] != version:
                raise PlatformExecutionBlocked('owner_step_binding_invalid')
            return team_owner_work.record_format_rejection(db,version,packet['owner_work_id'],packet['binding'],
                diagnostic=diagnostic,producer=producer)


@role_receipt_boundary
def _receive_role_json_format(db, root, project, version, provider, packet, rejection):
    from . import research_team_tools as tools
    from . import research_role_transport as transport
    role, ticket = packet['role'], transport.task_ticket(project,version,packet)
    if rejection.ticket == ticket:
        wire = tools.messages(role,packet)
        producer = dict(slot=role,ticket=ticket,wire_hash=seal(wire))
    else:
        # A tool response belongs to its actual consumed turn, never the first
        # role ticket. Resolve identity from the persisted journal, not text.
        history = specialist_rounds.history(db,['role_local_tools',version,role,packet['binding']])
        turns = [turn for turn in range(len(history)//2)
                 if rejection.ticket == seal(['precompute_team_tool',project,version,role,packet['binding'],turn])]
        if len(turns) != 1:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid')
        with specialist_rounds.read_snapshot(context(root,project)[3]) as source, team_dispatch_summary.proof_scope(source):
            producer, wire = transport._tool_completion_source(source,root,project,version,
                provider.chain,packet,turns[0])
    diagnostic = transport.verified_format_rejection(root,project,producer['slot'],producer['ticket'],wire,provider.chain)
    if diagnostic['provider_format_rejection']['content_hash'] != rejection.content_hash:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid')
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta,project)
            if context(root,project)[2] != version:
                raise PlatformExecutionBlocked('role_receipt_binding_invalid')
            team_dispatch.collect(db,version,packet['task_id'],binding=packet['binding'],
                error='原票已收到无效 JSON 格式，安全诊断交回原作者修订。',
                rejected_reply=diagnostic,producer=producer,receipt_kind='provider_format')
            _record_role_rejection(db,project,version,role,packet,diagnostic,producer=producer)


def _record_role_rejection(db, project, version, role, packet, raw, *, producer=None):
    state = team_dispatch.status(db, version)
    job = state['tasks'][packet['task_id']]
    if job['state'] != 'failed' or not isinstance(raw, dict):
        return
    failures = [row['event'] for row in team_dispatch._history(db,version)
                if row['event']['op']=='collect' and row['event']['task_id']==packet['task_id']
                and row['event']['binding']==packet['binding']]
    kind = failures[-1].get('receipt_kind') if failures else None
    if set(raw) == {'tool_request'} and kind != 'repeated_tool_intent':
        return
    stage = _repair_stage(db, version, packet['task_id'], packet['binding'])
    domain = _repair_domain(stage)
    from .research_role_transport import task_ticket
    family=team_rejection.replay(db,version,stage,task_ticket(project,version,packet))
    base=(domain.require_base(db,version,family['origin'],current=True) if family is not None
          else domain.base(db, version, packet['task_id'], project=project))
    safe_errors = {'primary':team_rejection.safe_primary_errors,
                   'assistance':team_rejection.safe_assistance_errors,
                   'task_action':team_rejection.safe_action_errors}[stage]
    if kind in ('provider_format', 'repeated_tool_intent'):
        rule = 'provider_format_rejection' if kind == 'provider_format' else kind
        errors = dict(issues=[dict(path=[],rule=rule)], allowed_refs=sorted(base['materials']))
    else:
        try:
            from app.research_lab.specialist_skills import read_role_result
            if stage == 'primary':
                team_dispatch.require_observation_basis(db, version, packet['task_id'], raw)
                from app.research_lab.method_validation import require_recommendation
                require_recommendation(db, version, packet['task_id'], raw)
                read_role_result(base['reply_packet'], raw)
            elif stage == 'assistance':
                team_consultation.PeerAnswer.model_validate(raw)
            else:
                if base['action_kind'] == 'task_progress':
                    team_rejection.repair_progress(base, raw['task_progress'])
                elif base['action_kind'] == 'ask_role':
                    team_consultation.normalize_ask(raw['ask_role'], base['materials'],
                        base['reply_packet'].get('peer_request_protocol'), progress_protocol=base['reply_packet'].get('progress_protocol'))
                else:
                    team_coordination.CoordinationRequest.model_validate(raw['coordination_request'])
        except (ValueError, KeyError, TypeError) as exc:
            errors = safe_errors(base, raw, exc)
        else:
            errors = safe_errors(base, raw, ValueError('role receipt contract'))
    origin_producer = base['origin_producer']
    if producer is not None and producer != origin_producer:
        raise ValueError('rejected reply differs from its actual producer')
    producer = {key: origin_producer[key] for key in ('slot','ticket','wire_hash')}
    with db:
        team_rejection.record(db, version, stage, base['origin_ticket'], raw=raw, errors=errors, producer=producer, origin=base)


def recover_role_rejections(root, project, version):
    path = context(root, project)[3]
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db:
        state = _saved(db, version)
        if state is None:
            return
        rows = team_dispatch._history(db, version)
        for task_id, task in state['tasks'].items():
            if task['state'] != 'failed':
                continue
            sent = team_dispatch._sent(rows, task_id)
            rejected = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
                             and row['event']['task_id'] == task_id and sent is not None
                             and row['event'].get('binding') == sent['request']['binding']
                             and 'rejected_reply' in row['event']), None)
            if sent and rejected:
                from .research_role_transport import task_ticket
                stage = _repair_stage(db, version, task_id, sent['request']['binding'])
                if team_rejection.replay(db, version, stage, task_ticket(project, version, sent['request'])):
                    continue
                _record_role_rejection(db, project, version, task['role'], sent['request'], rejected['rejected_reply'])
        for record in _stalled_records(db, version):
            if (record['status'] == 'rejected' and record['repair_binding'] is None
                    and team_rejection.replay(db, version, 'stalled_review', record['claim']['binding']) is None):
                with db:
                    _record_stalled_rejection(db, project, version, record)
        for record in team_peer_update_review.records(db, version):
            if (record['status'] == 'rejected'
                    and team_rejection.replay(db, version, 'peer_update_review', record['claim']['binding']) is None):
                with db:
                    _record_peer_update_rejection(db, project, version, record)


def _repair_domain(stage):
    return {'primary':team_primary_repair, 'assistance':team_assistance_repair,
            'task_action':team_action_repair}[stage]


def _repair_stage(db, version, task_id, binding):
    rows = team_dispatch._history(db, version)
    failure = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
                    and row['event']['task_id'] == task_id and row['event'].get('binding') == binding
                    and 'rejected_reply' in row['event']), None)
    if (failure and isinstance(failure['rejected_reply'], dict)
            and set(failure['rejected_reply']) in ({'task_progress'}, {'ask_role'}, {'coordination_request'})):
        return 'task_action'
    return team_dispatch.status(db, version)['tasks'][task_id]['kind']


def _owner_assistance(job):
    return job['kind'] == 'assistance' and job['parent_origin']['kind'] == 'owner_stage'


def _role_repairs(db, project, version, state):
    for task_id, task in state['tasks'].items():
        if task['state'] != 'failed':
            continue
        from .research_role_transport import task_ticket
        sent = team_dispatch._sent(team_dispatch._history(db, version), task_id)
        if sent is None:
            continue
        stage = _repair_stage(db, version, task_id, sent['request']['binding'])
        family = team_rejection.replay(db, version, stage, task_ticket(project, version, sent['request']))
        if family:
            yield task_id, family


def _busy_roles(jobs):
    roles = set()
    for kind, packet in jobs.values():
        if kind == 'role':
            roles.add(packet['role'])
        elif kind in ('repair_role', 'repair_role_sdk'):
            roles.add(packet['evidence']['role'])
    return roles


def _select_role_work(state, candidates, *, busy_roles, limit):
    """Replay preserves task insertion order even when coordination changes priority."""
    selected = []
    occupied = set(busy_roles)
    for task_id, task in state['tasks'].items():
        if len(selected) >= limit:
            break
        if task_id not in candidates or task['role'] in occupied:
            continue
        selected.append((task_id, *candidates[task_id]))
        occupied.add(task['role'])
    return selected


def _method_task_for_repair(db, version, claim):
    evidence = claim['evidence']
    if claim['stage'] != 'primary' or evidence.get('role') != 'method':
        raise ValueError('Deep Agents repair requires an ordinary primary method task')
    sent = team_dispatch._sent(team_dispatch._history(db, version), evidence['task_id'])
    if (sent is None or sent['role'] != 'method'
            or sent['request']['binding'] != evidence['request_binding']):
        raise ValueError('Deep Agents repair cannot recover the exact original method request')
    return sent['request']


def _receive_role_repair(db, root, project, version, claim, raw, *, producer=None):
    try:
        return _apply_role_repair(db, root, project, version, claim, raw, producer=producer)
    except (PlatformExecutionBlocked, RoleContractRejected, MethodEvidenceError, ValidationError):
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error


def _apply_role_repair(db, root, project, version, claim, raw, *, producer=None):
    from .research_role_transport import _Provider
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('primary repair review no longer current')
            if producer is None:
                producer = dict(slot='repair_' + claim['evidence']['role'], ticket=team_rejection.ticket(project, claim),
                                wire_hash=seal(_Provider._messages(claim)))
            domain = _repair_domain(claim['stage'])
            state = domain.receive(db, version, claim['evidence']['task_id'], packet=claim, raw=raw, producer=producer)
            task_id = claim['evidence']['task_id']
            if claim['stage'] == 'primary' and state['tasks'][task_id]['state'] == 'returned':
                _record_round_reply(db, version, task_id, claim['evidence']['request_binding'])


def _receive_role_format_rejection(db, root, project, version, provider, claim, rejection):
    """Record an exact paid format failure without treating it as a role answer."""
    from .research_role_transport import RoleReplyFormatRejected, _Provider

    role = claim['evidence']['role']
    ticket = team_rejection.ticket(project, claim)
    if claim['stage'] not in ('primary','assistance','task_action') or ticket != rejection.ticket:
        raise ValueError('format rejection is outside the original role repair')
    try:
        provider.known_role_repair(role, claim, ticket)
    except RoleReplyFormatRejected as verified:
        if (verified.ticket, verified.content_hash) != (ticket, rejection.content_hash):
            raise ValueError('format rejection differs from the original paid response') from None
    else:
        raise ValueError('original paid response is not a verified format rejection')
    wire_hash = seal(_Provider._messages(claim))
    diagnostic = dict(provider_format_rejection=dict(
        protocol='role_repair_format_rejection_v1', ticket=ticket,
        content_hash=rejection.content_hash, wire_hash=wire_hash))
    producer = dict(slot='repair_' + role, ticket=ticket, wire_hash=wire_hash)
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as metadata:
            project_closure.require_open(metadata, project)
            if context(root, project)[2] != version:
                raise ValueError('format rejection review changed')
            origin = claim['evidence']
            team_rejection.require_current_claim(
                db, version, claim['stage'], claim['request_binding'], claim, origin)
            team_rejection.receive(db, version, claim['stage'], claim['request_binding'],
                binding=claim['binding'], raw=diagnostic, producer=producer, status='rejected',
                errors=dict(issues=[dict(path=[], rule='schema_validation')],
                            allowed_refs=sorted(origin['materials'])))


def _stalled_records(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    result = []
    for body in specialist_rounds.subject_heads(db, 'team-stalled-review', version):
        record=team_stalled_review.replay(db, version, body['event']['packet']['source'])
        if record is not None:
            result.append(record)
    return result


def _receive_peer_update_review(db, root, project, version, claim, raw):
    from .research_role_transport import _Provider
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('peer update review no longer current')
            producer = dict(slot='review_peer_update', ticket=team_peer_update_review.ticket(claim),
                wire_hash=seal(_Provider._messages(claim)))
            record = team_peer_update_review.receive(db, version, claim['source'],
                binding=claim['binding'], raw=raw, producer=producer)
            if record['status'] == 'rejected':
                _record_peer_update_rejection(db, project, version, record)


def _record_peer_update_rejection(db, project, version, record):
    base = team_peer_update_review.repair_base(db, version, record['source'], record['claim']['binding'])
    errors = team_rejection.safe_peer_update_errors(base, record['raw'], ValueError('peer update review decision contract'))
    team_rejection.record(db, version, 'peer_update_review', record['claim']['binding'],
        raw=record['raw'], errors=errors, producer=record['producer'])


def _peer_update_repair_families(db, version):
    for record in team_peer_update_review.records(db, version):
        if record['status'] == 'rejected':
            family = team_rejection.replay(db, version, 'peer_update_review', record['claim']['binding'])
            if family is not None:
                yield record, family


def _receive_peer_update_repair(db, root, project, version, claim, raw):
    from .research_role_transport import _Provider
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('peer update review repair no longer current')
            producer = dict(slot='repair_peer_update_review', ticket=team_rejection.ticket(project, claim),
                wire_hash=seal(_Provider._messages(claim)))
            team_peer_update_review.receive_repair(db, version, claim['evidence']['source'],
                packet=claim, raw=raw, producer=producer)


def _reconcile_legacy_peer_receipts(db, root, project, version, provider, errors):
    """Intake an existing historical ticket only; never create or send one."""
    for record in team_peer_update_review.records(db,version):
        if record.get('effective_origin')=='owner_work':
            continue
        try:
            if record['status']=='claimed':
                claim=record['claim']
                raw=provider.known_peer_update(claim,record['ticket'])
                if raw is not None:
                    _receive_peer_update_review(db,root,project,version,claim,raw)
            elif record['status']=='rejected':
                family=team_rejection.replay(db,version,'peer_update_review',record['claim']['binding'])
                if family is not None and family['status']=='claimed':
                    raw=provider.known_peer_update_repair(family['claim'],family['claim_ticket'])
                    if raw is not None:
                        _receive_peer_update_repair(db,root,project,version,family['claim'],raw)
        except (ValueError,KeyError,TypeError) as error:
            errors[seal(record['source'])]=type(error).__name__


def _reconcile_legacy_stalled_receipts(db, root, project, version, provider, errors):
    """Recover only an already issued original ticket; never prepare or send."""
    for record in _stalled_records(db,version):
        if record.get('effective_origin')=='owner_work':
            continue
        try:
            if record['status']=='claimed':
                raw=provider.known_stalled_review(record['claim'],record['ticket'])
                if raw is not None:
                    _receive_stalled_review(db,root,project,version,record['claim'],raw)
            elif record['status']=='rejected':
                family=team_rejection.replay(db,version,'stalled_review',record['claim']['binding'])
                if family is not None and family['status']=='claimed':
                    raw=provider.known_stalled_review_repair(family['claim'],family['claim_ticket'])
                    if raw is not None:
                        _receive_stalled_review_repair(db,root,project,version,family['claim'],raw)
        except (ValueError,KeyError,TypeError) as error:
            errors[seal(record['source'])]=type(error).__name__


def _receive_stalled_review(db, root, project, version, claim, raw):
    from .research_role_transport import _Provider
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('stalled review no longer current')
            producer = dict(slot='review_stalled', ticket=team_stalled_review.ticket(claim),
                wire_hash=seal(_Provider._messages(claim)))
            record = team_stalled_review.receive(db, version, claim['source'], binding=claim['binding'], raw=raw, producer=producer)
            if record['status'] == 'rejected':
                _record_stalled_rejection(db, project, version, record)


def _record_stalled_rejection(db, project, version, record):
    base = team_stalled_review.repair_base(db, version, record['source'])
    errors = team_rejection.safe_stalled_review_errors(base, record['raw'], ValueError('stalled review decision contract'))
    team_rejection.record(db, version, 'stalled_review', record['claim']['binding'],
        raw=record['raw'], errors=errors, producer=record['producer'])


def _stalled_repair_families(db, version):
    for record in _stalled_records(db, version):
        if record.get('effective_origin')=='owner_work':
            continue
        if record['status'] == 'rejected':
            family = team_rejection.replay(db, version, 'stalled_review', record['claim']['binding'])
            if family is not None:
                yield record, family


def _receive_stalled_review_repair(db, root, project, version, claim, raw):
    from .research_role_transport import _Provider
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('stalled review repair no longer current')
            producer = dict(slot='repair_stalled_review', ticket=team_rejection.ticket(project, claim),
                wire_hash=seal(_Provider._messages(claim)))
            team_stalled_review.receive_repair(db, version, claim['evidence']['source'], packet=claim, raw=raw, producer=producer)


def _coordination_repairs(db, version, state):
    for case_id, case in state['coordinations'].items():
        rejected = case.get('rejected')
        if not rejected or case['decision'] is not None:
            continue
        requester = state['tasks'][case['request']['task_id']]
        if requester['state'] != 'awaiting_coordination' or requester.get('coordination_case') != case_id:
            continue
        family = team_rejection.replay(db, version, 'coordination', rejected['claim_binding'])
        if family and family['status'] == 'claimed':
            yield case_id, family


def _receive_coordination_repair(db, root, project, version, claim, raw):
    from .research_role_transport import _Provider, coordination_repair_ticket
    with db:
        db.execute('BEGIN IMMEDIATE')
        with project_closure._transaction(root) as meta:
            project_closure.require_open(meta, project)
            if context(root, project)[2] != version:
                raise ValueError('coordination repair review no longer current')
            producer = dict(slot='repair_coordination', ticket=coordination_repair_ticket(project, version, claim),
                            wire_hash=seal(_Provider._messages(claim)))
            team_coordination.receive_repair(db, version, claim['evidence']['case_id'],
                                             packet=claim, raw=raw, producer=producer)


def _receive_known_coordination_receipt(db, root, project, version, provider):
    """Consume one exact old paid receipt; never prepare or send an old claim."""
    from .research_role_transport import coordination_ticket

    for case_id in team_coordination.pending(db, version):
        record = team_coordination.replay(db, version, case_id)
        if record.get('owner_start') is not None or record['claim'] is None:
            continue
        if record['status'] == 'claimed':
            claim = record['claim']
            raw = provider.known_coordination(claim, coordination_ticket(project, version, claim))
            intake = _receive_coordination
        elif record['status'] == 'rejected':
            family = team_rejection.replay(db, version, 'coordination', record['claim']['binding'])
            if not family or family['status'] != 'claimed':
                continue
            claim = family['claim']
            raw = provider.known_coordination_repair(claim, family['claim_ticket'])
            intake = _receive_coordination_repair
        else:
            continue
        if raw is not None:
            db.commit()
            intake(db, root, project, version, claim, raw)
            return True
    return False


def _recover_unreserved_roles(db, root, project, version, provider):
    from .research_role_transport import _verify_unreserved_role_recovery
    from app.research_lab import chain_budget, team_model_authorization

    chain = provider.chain
    state = team_dispatch.status(db, version)
    candidates = [task['task_id'] for task in state['tasks'].values()
                  if task['state'] == 'failed' and not task.get('recovered')
                  and task.get('error') == team_dispatch.UNRESERVED_TRANSPORT_ERROR]
    for task_id in candidates:
        with db:
            db.execute('BEGIN IMMEDIATE')
            state = team_dispatch.status(db, version)
            task = state['tasks'][task_id]
            with project_closure._transaction(root) as meta:
                meta.row_factory = sqlite3.Row
                project_closure.require_open(meta, project)
                chain_budget.require_binding(meta, project, chain, 1)
                reason = chain_budget._gate(meta, chain_budget._document(meta, chain), project, 1)
                if context(root, project)[2] != version:
                    continue
                if reason:
                    if reason != 'expired' or not team_model_authorization.current_model_consent(
                            meta, chain, project, version, route=provider.route):
                        continue

                def verify(request, proof):
                    return _verify_unreserved_role_recovery(meta, project, version, request, proof)

                try:
                    team_dispatch.recover_once(db, version, task_id, expected_head=state['head'],
                                               binding=task['binding'], require_unreserved=verify)
                except ValueError:
                    # Leave ineligible failures on their existing disposition path.
                    continue
                db.commit()


def _method_sdk_path(root, project, version, packet):
    return Path(root) / 'method-harness' / seal([project, version, packet['task_id'], packet['binding']]) / 'checkpoint.sqlite'


def _has_method_sdk(root, project, version, packet):
    path = _method_sdk_path(root, project, version, packet)
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='method_task_binding'").fetchone():
            return False
        return db.execute('SELECT document FROM method_task_binding').fetchall() == [(canonical(packet),)]


def known_role_completion(root, project, version, chain, packet):
    """Inspect paid ordinary/tool results only; never execute a tool or send."""
    from . import research_role_transport as transport, research_team_tools as tools
    try:
        role = packet['role']
        reader = transport._Provider(root,project,version,chain,None,None,True)
        ticket = transport.task_ticket(project,version,packet)
        raw = reader.known_reply(role,ticket,packet)
        if raw is None:
            return None
        if not isinstance(raw,dict) or set(raw) != {'tool_request'}:
            return raw, None
        with specialist_rounds.read_snapshot(context(root,project)[3]) as db:
            history = specialist_rounds.history(db,['role_local_tools',version,role,packet['binding']])
            if not history or len(history)%2:
                return None  # Pending tools belong to normal execution, not discovery.
            turn = len(history)//2-1
            consumed = tools.consumed_history(db,version,packet['task_id'],packet['binding'],turn)
        final = reader.known_tool_reply(role,packet,turn,consumed[-1]['result'])
        if final is None:
            return None
        if isinstance(final, dict) and set(final) == {'tool_request'}:
            if role == 'method' and _method_sdk_path(root, project, version, packet).exists():
                return None  # SDK stages have their own tool-turn boundaries.
            if tools.prior_resolved_tool(consumed, final['tool_request']) is None:
                return None  # A new operation still belongs to normal execution.
        producer = transport.confirm_tool_completion(root,project,version,chain,packet,turn,final)
        return final, producer
    except (transport.RoleReplyFormatRejected, RoleReceiptPending, PlatformExecutionBlocked):
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error


def known_method_sdk_completion(root, project, version, chain, packet, *, repair_claim=None):
    """Read only a finished original SDK checkpoint and prove its paid producer."""
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.sqlite import SqliteSaver
    from app.research_lab import method_harness
    from . import research_role_transport as transport

    path = _method_sdk_path(root, project, version, packet)
    if not path.is_file():
        return None
    if path.is_symlink() or not _has_method_sdk(root, project, version, packet):
        raise PlatformExecutionBlocked('role_receipt_binding_invalid')
    def no_model(*args, **kwargs):
        raise RuntimeError('checkpoint inspection cannot call a model')
    try:
        # The SDK may run setup on its connection. An owned copy keeps the
        # original checkpoint strictly read-only, including during setup.
        with closing(sqlite3.connect(':memory:', check_same_thread=False)) as copied:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as source:
                source.backup(copied)
            saver = SqliteSaver(copied)
            values = method_harness.read_completed_checkpoint(
                thread_id=seal([project,version,packet['task_id'],packet['binding']]), checkpointer=saver,
                call_model=no_model, tools=(), system_prompt='')
            if not values or not values.get('messages'):
                return None
            final = values['messages'][-1]
            if not isinstance(final, AIMessage) or final.tool_calls:
                return None
            raw = json.loads(final.content)
            if not isinstance(raw, dict):
                raise ValueError('completed method checkpoint has no task JSON')
            step = copied.execute("SELECT MAX(step) FROM method_runtime_steps WHERE kind='model'").fetchone()[0]
        from app.research_lab import method_harness_transport as protocol
        review_path = Path(root) / ('team-review-' + version + '.sqlite')
        if review_path.is_symlink() or not review_path.is_file():
            raise ValueError('SDK completion lacks its original review journal')
        with specialist_rounds.read_snapshot(review_path) as journal:
            issued = protocol.require_request(journal,project,version,chain,packet,step)
        expected_repair = protocol.repair_context(project,repair_claim) if repair_claim is not None else None
        if issued['context'].get('repair') != expected_repair:
            return None  # A different stage's completed graph is not this claim's result.
        with specialist_rounds.read_snapshot(review_path) as journal:
            if repair_claim is None:
                producer = transport._confirm_method_harness_completion(journal,root,project,version,chain,packet,step,raw)
            else:
                producer = transport._confirm_method_harness_repair_completion(
                    journal,root,project,version,chain,packet,repair_claim,step,raw)
        return raw, producer
    except PlatformExecutionBlocked:
        raise
    except Exception as error:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error


def _run_method_sdk(root, project, version, provider, packet, *, repair_claim=None):
    if not callable(getattr(provider, 'method_harness_call', None)):
        raise PlatformExecutionBlocked('role_preflight_invalid')
    from langchain.tools import ToolRuntime, tool
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.sqlite import SqliteSaver
    from app.research_lab import method_harness, method_harness_transport
    from . import research_team_tools
    from .research_role_transport import confirm_method_harness_completion

    path = _method_sdk_path(root, project, version, packet)
    path.parent.mkdir(parents=True, exist_ok=True)
    thread = seal([project, version, packet['task_id'], packet['binding']])
    with closing(sqlite3.connect(path, check_same_thread=False)) as checkpoint_db:
        checkpoint_db.execute('CREATE TABLE IF NOT EXISTS method_task_binding (document TEXT NOT NULL)')
        checkpoint_db.execute('CREATE TABLE IF NOT EXISTS method_stage (tool_start INTEGER NOT NULL)')
        stage = checkpoint_db.execute('SELECT tool_start FROM method_stage').fetchall()
        if not stage:
            _, _, _, review_path = context(root, project)
            with closing(sqlite3.connect(review_path.as_uri() + '?mode=ro', uri=True)) as review_db:
                tool_rows = specialist_rounds.history(review_db,
                    ['role_local_tools', version, 'method', packet['binding']])
            if len(tool_rows) % 2:
                raise RoleReceiptPending('prior method execution requires reconciliation')
            tool_start = len(tool_rows) // 2
            from .research_role_transport import task_ticket
            tickets = [task_ticket(project, version, packet)] + [
                seal(['precompute_team_tool', project, version, 'method', packet['binding'], turn])
                for turn in range(tool_start + 1)]
            with dialogue.connection(root) as metadata:
                for ticket in tickets:
                    links = metadata.execute('SELECT l.grant_id,r.result FROM chain_model_links l '
                        'LEFT JOIN model_receipts r ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                        'WHERE l.project_id=? AND l.request_key=?', (project, ticket)).fetchall()
                    if any(result is None or json.loads(result)['status'] == 'unknown' for _, result in links):
                        raise RoleReceiptPending('prior method transport requires reconciliation')
            checkpoint_db.execute('INSERT INTO method_stage VALUES (?)', (tool_start,))
        else:
            tool_start, = stage[0]
        existing = checkpoint_db.execute('SELECT document FROM method_task_binding').fetchall()
        if existing and existing != [(canonical(packet),)]:
            raise ValueError('method SDK checkpoint belongs to another task')
        if not existing:
            checkpoint_db.execute('INSERT INTO method_task_binding VALUES (?)', (canonical(packet),))
        checkpoint_db.execute('CREATE TABLE IF NOT EXISTS method_runtime_steps '
            '(kind TEXT NOT NULL, identity TEXT NOT NULL, step INTEGER NOT NULL, document TEXT NOT NULL, '
            'PRIMARY KEY(kind, identity), UNIQUE(kind, step))')
        checkpoint_db.commit()
        saver = SqliteSaver(checkpoint_db)
        saver.setup()
        config = {'configurable': {'thread_id': thread}}

        def step_for(kind, identity, document):
            with checkpoint_db:
                known = checkpoint_db.execute('SELECT step, document FROM method_runtime_steps WHERE kind=? AND identity=?',
                    (kind, identity)).fetchone()
                if known:
                    if known[1] != canonical(document):
                        raise ValueError('method SDK step changed after reservation')
                    return known[0]
                step = checkpoint_db.execute('SELECT COUNT(*) FROM method_runtime_steps WHERE kind=?', (kind,)).fetchone()[0]
                checkpoint_db.execute('INSERT INTO method_runtime_steps VALUES (?,?,?,?)',
                    (kind, identity, step, canonical(document)))
                return step

        def workspace_result(call, entry):
            # SDK commits tool results before the next model node. Verify the
            # exact tool call and output against this task's persisted thread.
            state = method_harness.read_checkpoint(thread_id=thread, checkpointer=saver,
                call_model=call_model, tools=[research_method_tool], system_prompt=system_prompt)
            messages = state.get('messages', [])
            calls = [item for message in messages for item in getattr(message, 'tool_calls', [])]
            results = [message for message in messages if getattr(message, 'type', None) == 'tool']
            matches = any({key: item[key] for key in ('id', 'name', 'args')} == call for item in calls) and any(
                item.tool_call_id == entry['tool_call_id'] and item.content == entry['content'] for item in results)
            if not matches:
                raise ValueError('method SDK workspace result differs from persistent checkpoint')

        def call_model(messages, schemas):
            document = dict(messages=messages, tools=schemas)
            transcript = []
            for message in messages:
                if message['role'] == 'assistant':
                    calls = [dict(id=item['id'], name=item['function']['name'],
                                  args=json.loads(item['function']['arguments']))
                             for item in message.get('tool_calls', [])]
                    transcript.append(dict(role='assistant', content=message.get('content', ''), tool_calls=calls))
                elif message['role'] == 'tool':
                    transcript.append(message)
            tool_schemas = [deepcopy(item['function']) for item in schemas]
            from app.research_lab.specialist_pilot import sdk_method_tool_contract
            from app.research_lab import method_harness_transport as protocol
            while True:
                _, _, current_version, review_path = context(root, project)
                if current_version != version:
                    raise PlatformExecutionBlocked('role_preflight_invalid')
                with closing(sqlite3.connect(review_path.as_uri() + '?mode=ro', uri=True)) as review_db:
                    review_db.execute('BEGIN')
                    protocol_rows = protocol.history(review_db,project,version,provider.chain,packet)
                    sent = team_dispatch._sent(team_dispatch._history(review_db, version), packet['task_id'])
                    if sent['request'] != packet:
                        raise PlatformExecutionBlocked('role_preflight_invalid')
                    local_tools = specialist_rounds.history(review_db, ['role_local_tools', version, 'method', packet['binding']])
                    if len(local_tools) % 2:
                        raise RoleReceiptPending('method SDK model step has unfinished research execution')
                    menu_scope = {}
                    for index in range(tool_start * 2, len(local_tools), 2):
                        request, result = local_tools[index]['event'], local_tools[index + 1]
                        if request['op'] != 'request' or result['event']['op'] != 'result':
                            raise ValueError('method SDK tool projection has unpaired results')
                        ref = research_team_tools.source_ref(request['request']['intent'], result['binding'])
                        menu_scope[ref] = dict(value=canonical(result['event']['result']))
                    if menu_scope:
                        issued_contract = research_team_tools._completion_packet(review_db, version, sent, menu_scope)
                    else:
                        issued_contract = sent['peer_packet'] if packet['kind'] == 'assistance' else sent['method_packet']
                    contract = sdk_method_tool_contract(sent['task'], issued_contract)
                for schema in tool_schemas:
                    if schema['name'] == 'research_method_tool':
                        schema['description'] = contract['description']
                        schema['parameters']['properties']['request'] = contract['schema']
                        schema['parameters']['$defs'] = contract['definitions']
                failures = [row['binding'] for row in protocol_rows if row['event']['op'] == 'failure']
                same_node_steps = {row[0] for row in checkpoint_db.execute(
                    "SELECT step FROM method_runtime_steps WHERE kind='model' AND document=?", (canonical(document),))}
                current_projection_steps = {row['event']['step'] for row in protocol_rows
                    if row['event']['op'] == 'request'
                    and row['event']['request']['context'].get('task_projection', 1) == protocol.TASK_PROJECTION}
                diagnoses = [row['event']['code'] for row in protocol_rows
                    if row['event']['op'] == 'failure' and row['event']['step'] in same_node_steps & current_projection_steps]
                repeated = next((code for code in diagnoses if diagnoses.count(code) > 1), None)
                if repeated is not None:
                    raise MethodFormatStalled(repeated)
                identity = seal([document, failures]) if failures else seal(document)
                step = step_for('model', identity, document)
                try:
                    reply = provider.method_harness_call(packet, step, transcript, tool_schemas,
                        verify_workspace_result=workspace_result, repair_claim=repair_claim)
                except MethodFormatRejected:
                    with closing(sqlite3.connect(review_path.as_uri() + '?mode=ro', uri=True)) as review_db:
                        current = [row['binding'] for row in protocol.history(
                            review_db,project,version,provider.chain,packet) if row['event']['op'] == 'failure']
                    if current == failures:
                        raise ValueError('SDK format failure has no durable source')
                    continue
                return AIMessage(content=reply['content'], tool_calls=reply.get('tool_calls', []))

        @tool
        def research_method_tool(request: dict, runtime: ToolRuntime) -> dict:
            """Discover, define, or run a controlled synthetic research tool.

            request uses the task's prototype_capabilities, prototype_define,
            or prototype_run operation contract. Choose method and samples yourself.
            """
            model_step = checkpoint_db.execute(
                "SELECT MAX(step) FROM method_runtime_steps WHERE kind='model'").fetchone()[0]
            turn = tool_start + step_for('tool', seal([model_step, runtime.tool_call_id]), request)
            result = research_team_tools.accept(root, project, version, packet['task_id'], packet['binding'],
                provider.chain, 1, {'tool_request': request}, turn=turn)
            scope = dict(project=project, chain=provider.chain, round_number=1, review_version=version)
            _, _, _, review_path = context(root, project)
            with closing(sqlite3.connect(review_path.as_uri() + '?mode=ro', uri=True)) as db:
                history = research_team_tools.consumed_history(db, version, packet['task_id'], packet['binding'], turn)
                sent = team_dispatch._sent(team_dispatch._history(db, version), packet['task_id'])
                if (sent is None or sent['role'] != 'method'
                        or sent['request']['binding'] != packet['binding']):
                    raise ValueError('method tool result has no exact dispatched task scope')
                task_materials = dict(sent['task']['materials'])
            for item in history[tool_start:]:
                research_team_tools.require_current_result(root, scope, item['result'])
            actual = history[-1]
            receipt = dict(local_tool_receipt=result, source_ref=actual['ref'])
            if packet.get('role') == 'method':
                from app.research_lab import method_trial_selection
                materials = task_materials
                materials.update({item['ref']: canonical(item['result']) for item in history})
                choices = method_trial_selection.choices(materials)
                if choices:
                    receipt['tested_method_choices'] = choices
            return receipt

        system_prompt = ('Complete your assigned method task. '
            'Use controlled synthetic tools independently. Maintain notes and interpret actual results. '
            'When a tool result contains tested_method_choices, choose whether one supports your recommendation. '
            'For a selected choice, cite its trial_ref and method_version and keep research_design identical. '
            'If you change the design, continue the task and test that version before recommending it. '
            'Explain the tested behavior and limits in your finding. You may also report supported blockage. '
            'Return your task delivery as a JSON object in the final message.')
        saved = saver.get_tuple(config)
        if repair_claim is None:
            initial = None if saved is not None else [dict(role='user', content=canonical(packet))]
        else:
            if saved is None:
                raise ValueError('method repair has no original Deep Agents checkpoint')
            repair_context = method_harness_transport.repair_context(project, repair_claim)
            marker = 'METHOD_REPAIR_CLAIM:' + repair_claim['binding']
            current = method_harness.read_checkpoint(thread_id=thread, checkpointer=saver,
                call_model=call_model, tools=[research_method_tool], system_prompt=system_prompt)
            already_added = any(marker in str(getattr(message, 'content', ''))
                for message in current.get('messages', []))
            note = marker + '\n' + canonical(repair_context)
            initial = None if already_added else [dict(role='user', content=note)]
        result = method_harness.run(thread_id=thread, checkpointer=saver, call_model=call_model,
            tools=[research_method_tool], system_prompt=system_prompt, messages=initial)
        final = result['messages'][-1]
        raw = json.loads(final.content)
        if not isinstance(raw, dict):
            raise ValueError('method SDK final delivery must be a JSON object')
        step = checkpoint_db.execute("SELECT MAX(step) FROM method_runtime_steps WHERE kind='model'").fetchone()[0]
        if repair_claim is None:
            producer = confirm_method_harness_completion(root, project, version, provider.chain, packet, step, raw)
        else:
            from .research_role_transport import confirm_method_harness_repair_completion
            producer = confirm_method_harness_repair_completion(root, project, version, provider.chain,
                packet, repair_claim, step, raw)
        return raw, producer


def _resume_paid_tools(path, provider, packet, raw):
    """Prove every paid link before resuming at the first unfinished tool action."""
    from . import research_role_transport as transport, research_team_tools as tools

    project, version, chain, role = provider.project, provider.version, provider.chain, packet['role']
    try:
        with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
            subject = tools._target(db, version, packet['task_id'], packet['binding'])
            rows = specialist_rounds.history(db, subject)
            pairs = len(rows) // 2
            if not pairs:
                return 0, raw, None
            history = tools.consumed_history(db, version, packet['task_id'], packet['binding'], pairs - 1)
            sent = team_dispatch._sent(team_dispatch._history(db, version), packet['task_id'])
            for turn, item in enumerate(history):
                frozen = rows[turn * 2]['event']
                if not isinstance(raw, dict) or set(raw) != {'tool_request'}:
                    raise ValueError('committed tool has no preceding paid request')
                intent = raw['tool_request']
                if (frozen['intent_hash'] != seal(intent) or intent != frozen.get('input_intent', item['request']['intent'])
                        or ('effective_intent_hash' in frozen and frozen['effective_intent_hash'] != seal(item['request']['intent']))):
                    raise ValueError('committed tool differs from its paid input')
                if turn == pairs - 1:
                    # This full live projection verifies current task/peer authority,
                    # every preceding registered source, and their current versions.
                    following = provider.known_tool_reply(role, packet, turn, item['result'])
                    if following is None and len(rows) == pairs * 2:
                        # The ordinary turn handles missing/unknown transport on its original ticket.
                        return turn, raw, None
                    if following is not None:
                        if len(rows) % 2 and (not isinstance(following, dict) or set(following) != {'tool_request'}):
                            raise ValueError('pending local tool has no matching paid request')
                        producer = transport._confirm_tool_completion(db, provider.root, project, version, chain,
                            packet, turn, following)
                        return pairs, following, producer
                else:
                    ticket = seal(['precompute_team_tool', project, version, role, packet['binding'], turn])
                    try:
                        following = transport._known_reply(provider.root, project, 'tool_' + role, ticket, chain)
                    except transport.RoleReplyFormatRejected as error:
                        raise ValueError('an invalid earlier reply cannot produce a later tool request') from error
                if following is None:
                    raise ValueError('a later tool request lacks its original paid producer')
                raw = following
    except (transport.RoleReplyFormatRejected, transport.TeamModelAuthorizationRequired,
            transport.LegacyLeadIntakePending, transport.LegacySummaryIntakePending,
            RoleReceiptPending, PlatformExecutionBlocked):
        raise
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as error:
        raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error


def begin(root, project, expected, provider, *, resume_existing=False):
    from .research_role_transport import TeamModelAuthorizationRequired, RoleReplyFormatRejected
    question, materials, version, path = context(root, project)
    if expected != version:
        raise ValueError("changed review version")
    prior = panel(root, project, provider)
    if provider is None or project_closure.status(root, project)['closed']:
        raise ValueError('team review unavailable')
    if prior['phase'] != 'not_started' and not resume_existing:
        return prior
    from .research_role_transport import lead_start_context
    prepared = lead_start_context(root, project, version, provider.chain)
    if prior['phase'] == 'not_started' and not prior['can_start']:
        raise ValueError('team review unavailable')

    def tool_loop(role, packet, raw, *, recover_paid=False):
        continuation = getattr(provider, "tool_turn", None)
        if role not in team_dispatch.TARGET or not callable(continuation):
            return raw, None
        from . import research_team_tools
        from itertools import count
        from app.research_lab import chain_budget

        status = chain_budget.project_status(root, project)["chain"]
        team_authorized = bool(status and status.get("team_authorization"))

        def advance(reply, turn):
            result = research_team_tools.accept(root, project, version, packet["task_id"], packet["binding"],
                provider.chain, 1, reply, turn=turn)
            next_reply = continuation(role, packet, turn, result)
            from .research_role_transport import confirm_tool_completion
            producer = confirm_tool_completion(root, project, version, provider.chain, packet, turn, next_reply)
            scope = dict(project=project, chain=provider.chain, round_number=1, review_version=version)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as tool_db:
                history = research_team_tools.consumed_history(tool_db, version, packet["task_id"], packet["binding"], turn)
            for item in history:
                research_team_tools.require_current_result(root, scope, item['result'])
            return next_reply, producer

        start, producer = 0, None
        if recover_paid and team_authorized and isinstance(raw, dict) and set(raw) == {'tool_request'}:
            from .research_role_transport import _Provider
            if isinstance(provider, _Provider):
                start, raw, producer = _resume_paid_tools(path, provider, packet, raw)
        for turn in count(start) if team_authorized else range(4):
            if not isinstance(raw, dict) or set(raw) != {"tool_request"}:
                return raw, producer
            try:
                raw, producer = advance(raw, turn)
            except research_team_tools.RepeatedToolIntent:
                if producer is None:
                    raise
                return raw, producer
        if isinstance(raw, dict) and set(raw) == {"tool_request"}:
            raise ValueError("role tool turns exhausted")
        return raw, producer

    with closing(specialist_rounds.connect_writer(path)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = _saved(db, version)
            if existing:
                if not resume_existing:
                    return _with_summary(db, root, project, version, existing, False, provider)
            else:
                with project_closure._transaction(root) as meta:
                    project_closure.require_open(meta, project)
                    if context(root, project)[:3] != (question, materials, version):
                        raise ValueError('team review changed before preparation')
                    existing = team_dispatch.bootstrap(db, version, project=project, question=question, materials=materials,
                        lead_request_binding=prepared['lead_request_binding'], authorization_binding=prepared['authorization_binding'])
            if existing['phase'] == 'preparing':
                first = team_dispatch._history(db, version)[0]
                origin = dict(stage='lead', request_binding=first['event']['lead_request_binding'])
                activation = dict(stage='lead', prepare_binding=first['binding'])
                team_owner_work.ensure(db, version, project, origin, activation)
        known_reply = getattr(provider, "known_reply", None)
        resumed = []
        execution_errors = {}
        if resume_existing and callable(known_reply):
            _recover_unreserved_roles(db, root, project, version, provider)
            rows = team_dispatch._history(db,version)
            for task_id,job in team_dispatch.status(db,version)["tasks"].items():
                role = job["role"]
                if job["state"]!="dispatched":
                    continue
                request = team_dispatch._sent(rows,task_id)["request"]
                if role == 'method':
                    resumed.append((request, None))
                    continue
                from .research_role_transport import task_ticket
                ticket = task_ticket(project, version, request)
                try:
                    raw = known_reply(role,ticket,request)
                    available = (raw is not None or provider.role_unattempted(role, ticket, request)
                                 or provider.role_recovery_ready(role, ticket, request))
                except RoleReplyFormatRejected as error:
                    _receive_role_json_format(db,root,project,version,provider,request,error)
                    continue
                except PlatformExecutionBlocked as error:
                    execution_errors[task_id] = error.diagnostic()
                    continue
                if available:
                    resumed.append((request, raw))
        def run_role(packet, raw=None, *, newly_dispatched=False):
            role = packet["role"]
            if role == 'method':
                return _run_method_sdk(root, project, version, provider, packet)
            return tool_loop(role, packet, provider.role(role, packet) if raw is None else raw,
                recover_paid=not newly_dispatched and raw is not None)

        # One coordinator commits each result and discovers newly ready work
        # while other task transports remain in flight.
        task_slots = 4
        unavailable_coordination = set()
        stalled_errors = {}
        peer_update_errors = {}
        unavailable_owners, owner_errors = set(), {}
        role_errors = {}
        with ThreadPoolExecutor(max_workers=task_slots) as workers:
            jobs = {}
            while True:
                _reconcile_legacy_peer_receipts(db,root,project,version,provider,peer_update_errors)
                _reconcile_legacy_stalled_receipts(db,root,project,version,provider,stalled_errors)
                recovered = []
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if context(root, project)[2] != expected or project_closure.status(root, project)["closed"]:
                        raise ValueError("team review no longer current")
                    state = team_dispatch.status(db, version)
                    recovery_candidates = {packet['task_id']: ('recovered', (packet, raw))
                                           for packet, raw in resumed}
                    recovered = [item for _, _, item in _select_role_work(state, recovery_candidates,
                        busy_roles=_busy_roles(jobs), limit=max(0, task_slots - len(jobs)))]
                    from app.research_lab import team_stalled_work
                    for source in team_stalled_review.pending_sources(db,version):
                        gate=provider.legacy_stalled_handoff(source)
                        if gate['pending'] or gate['settled']:
                            continue
                        episode=team_stalled_work.select_episode(db,version,project,source,legacy_debt=gate['legacy_debt'])
                        if episode is not None:
                            team_owner_work.ensure(db,version,project,episode['stage_origin'],episode['activation'])
                    from app.research_lab import team_peer_update_work
                    for source in team_peer_update_review.pending_sources(db,version):
                        episode=team_peer_update_work.select_episode(db,version,project,source)
                        if episode is not None:
                            team_owner_work.ensure(db,version,project,episode['stage_origin'],episode['activation'])
                    from app.research_lab import team_supplement_review, team_supplement, team_supplement_work
                    from . import research_team_worker
                    from app.research_lab import team_contract_continuation
                    for permission in team_contract_continuation.pending_permissions(db, project, version):
                        actual = team_contract_continuation.require_authority(db, root, project, version, permission, current=True)
                        if actual['event']['scope']['chain_id'] != provider.chain:
                            raise ValueError('contract continuation runtime chain changed')
                        team_contract_continuation.register_source(db, root, project, version, permission)
                    for permission in team_supplement_review.pending_permissions(db, project, version):
                        jobs_for_review = [job for job in research_team_worker.jobs(root, project)
                                           if job.review_version == version]
                        if len(jobs_for_review) != 1:
                            raise ValueError('supplement requires its actual unique runtime job')
                        runtime_job, = jobs_for_review
                        chain = research_team_worker._binding(root, runtime_job.model_dump())
                        permit = team_supplement.require_permission(db, project, version, permission)['event']['document']
                        if permit['reviewed_by'] != chain['owner'] or runtime_job.chain_id != provider.chain:
                            raise ValueError('supplement owner or runtime chain changed')
                        source = team_supplement_review.capture(db, project, version, permission,
                            job_id=runtime_job.job_id, chain_id=runtime_job.chain_id, round_number=runtime_job.round_number)
                        episode = team_supplement_work.select_episode(db, version, project, source['binding'])
                        if episode is not None:
                            team_owner_work.ensure(db, version, project, episode['stage_origin'], episode['activation'])
                    supplement_active = any(record['stage_origin']['stage'] == 'supplement_review'
                        and record['state'] != 'completed' for record in team_owner_work.records(db, version))
                    from app.research_lab import team_platform_capability_reassessment, team_research_rounds
                    research_rounds = list(team_research_rounds.rounds(db, version, project).values())
                    round_ready = bool(research_rounds and not research_rounds[-1].get('interruption')
                        and (research_rounds[-1]['ready_binding'] or research_rounds[-1].get('resolution_ready'))
                        and ((research_rounds[-1].get('resolution_review') if research_rounds[-1].get('resolution_ready') else research_rounds[-1]['review']) is None
                             or (research_rounds[-1].get('resolution_review') if research_rounds[-1].get('resolution_ready') else research_rounds[-1]['review'])['phase'] != 'applied'
                             or team_dispatch_summary.pending_user_clarifications(db, version)
                             or team_platform_capability_reassessment.pending(db, version)))
                    if state['phase'] == 'primary_assigned' and not supplement_active and round_ready:
                        from app.research_lab import team_summary_work
                        from .research_role_transport import require_summary_start
                        require_summary_start(root, project, version, provider.chain)
                        # Selection and ensure prove the same historical anchor in
                        # this transaction. Reuse successful proofs only here;
                        # the existing scope invalidates them after any write.
                        with team_dispatch_summary.proof_scope(db):
                            episode = team_summary_work.select_episode(db, version, project)
                            if episode is not None:
                                team_owner_work.ensure(db, version, project,
                                    episode['stage_origin'], episode['activation'])
                    available = task_slots - len(jobs) - len(recovered)
                    from app.research_lab import team_summary_work
                    if _receive_known_coordination_receipt(db, root, project, version, provider):
                        continue
                    for case_id in team_coordination.pending(db, version):
                        record = team_coordination.replay(db, version, case_id)
                        if record.get('owner_start') is None and record['status'] in ('claimed', 'rejected'):
                            continue
                        episode = team_coordination.select_owner_episode(db, version, project, case_id)
                        if episode is not None:
                            team_owner_work.ensure(db, version, project, episode['stage_origin'], episode['activation'])
                    active_owners = {packet['owner_work_id'] for kind, packet in jobs.values() if kind == 'owner_work'}
                    owner_packets = []
                    reconciled_owner = False
                    for candidate in team_owner_work.pending(db, version, project):
                        if len(owner_packets) >= available:
                            break
                        if candidate['owner_work_id'] in active_owners | unavailable_owners:
                            continue
                        if candidate['packet'] is not None:
                            if (team_owner_work.needs_contract_refresh(candidate['packet'])
                                    or (candidate['stage_origin']['stage'] == 'summary'
                                        and candidate['packet']['current_business_request'].get('user_request_protocol')
                                        != team_dispatch_summary.USER_REQUEST_PROTOCOL)):
                                db.commit()
                                if team_owner_work.refresh_unreserved_contract(
                                        root, project, version, candidate['owner_work_id']):
                                    reconciled_owner = True
                                    break
                            known = provider.known_owner_work(candidate['packet'], candidate['ticket'])
                            if known is not None:
                                # Intake owns its journal/metadata transaction.
                                # Commit discovery before entering that boundary.
                                db.commit()
                                _receive_owner_work(db, root, project, version, candidate['packet'], known)
                                reconciled_owner = True
                                break
                            if (candidate['stage_origin']['stage'] == 'summary'
                                    and not team_summary_work.ready(db, version)):
                                continue
                        if candidate['stage_origin']['stage'] == 'task_review':
                            # Retained paid replies are handled above; this stage no longer starts work.
                            continue
                        if candidate['stage_origin']['stage'] == 'lead':
                            lead_start_context(root, project, version, provider.chain)
                        elif candidate['stage_origin']['stage'] == 'summary':
                            from .research_role_transport import require_summary_start
                            require_summary_start(root, project, version, provider.chain)
                        work_id = team_owner_work.ensure(db, version, project, candidate['stage_origin'], candidate['activation'])
                        owner_packets.append(team_owner_work.prepare(db, version, work_id))
                    if reconciled_owner:
                        continue
                    available -= len(owner_packets)
                    role_claims = []
                    role_candidates = {}
                    for task_id, family in _role_repairs(db, project, version, state):
                        if task_id in unavailable_coordination or family['status'] not in ('rejected','claimed'):
                            continue
                        if (family['stage'] == 'primary' and family['origin']['role'] == 'method'
                                and not callable(getattr(provider, 'method_harness_call', None))):
                            unavailable_coordination.add(task_id)
                            execution_errors[task_id] = PlatformExecutionBlocked('role_preflight_invalid').diagnostic()
                            continue
                        role_candidates[task_id] = ('repair', family)
                    for task_id, task in state['tasks'].items():
                        if task['state'] == 'ready' and not task.get('revision'):
                            role_candidates[task_id] = ('ready', None)
                    busy = _busy_roles(jobs) | {packet['role'] for packet, _ in recovered}
                    packets = []
                    for task_id, kind, family in _select_role_work(state, role_candidates,
                            busy_roles=busy, limit=available):
                        if kind == 'ready':
                            packets.append(team_dispatch.dispatch(db, version, task_id))
                        elif family['status'] == 'claimed':
                            role_claims.append(family['claim'])
                        else:
                            domain = _repair_domain(family['stage'])
                            base = domain.require_base(db, version, family['origin'], current=True)
                            role_claims.append(team_rejection.prepare(db, version, family['stage'],
                                family['request_binding'], base_request=base, project=project))
                # A recovered reply may immediately write a tool journal through
                # another connection. Start it only after discovery commits,
                # exactly like a newly dispatched role. Owner reconciliation
                # above can continue without consuming the recovery queue.
                for packet, raw in recovered:
                    jobs[workers.submit(run_role, packet, raw)] = ("role", packet)
                    resumed.remove((packet, raw))
                for packet in owner_packets:
                    jobs[workers.submit(provider.owner_work, packet,
                        team_owner_work.ticket(packet))] = ('owner_work', packet)
                for claim in role_claims:
                    role = claim['evidence']['role']
                    if role == 'method' and claim['stage'] == 'primary':
                        task_packet = _method_task_for_repair(db, version, claim)
                        jobs[workers.submit(_run_method_sdk, root, project, version, provider,
                            task_packet, repair_claim=claim)] = ('repair_role_sdk', claim)
                    else:
                        jobs[workers.submit(provider.repair_role, role, claim,
                            team_rejection.ticket(project, claim))] = ('repair_role', claim)
                for packet in packets:
                    jobs[workers.submit(run_role, packet, newly_dispatched=True)] = ("role", packet)
                if not jobs:
                    break
                completed, _ = wait(jobs, return_when=FIRST_COMPLETED)
                for job in completed:
                    kind, packet = jobs.pop(job)
                    if kind == 'owner_work':
                        try:
                            raw = job.result()
                        except RoleReceiptPending:
                            unavailable_owners.add(packet['owner_work_id'])
                        except RoleReplyFormatRejected as error:
                            try:
                                _receive_owner_json_format(db,root,project,version,provider,packet,error)
                            except PlatformExecutionBlocked as blocked:
                                unavailable_owners.add(packet['owner_work_id'])
                                execution_errors[packet['owner_work_id']] = blocked.diagnostic()
                        except TeamModelAuthorizationRequired:
                            raise
                        except PlatformExecutionBlocked as error:
                            unavailable_owners.add(packet['owner_work_id'])
                            execution_errors[packet['owner_work_id']] = error.diagnostic()
                        except Exception as error:
                            unavailable_owners.add(packet['owner_work_id'])
                            owner_errors[packet['owner_work_id']] = type(error).__name__
                        else:
                            try:
                                _receive_owner_work(db, root, project, version, packet, raw)
                            except PlatformExecutionBlocked as error:
                                unavailable_owners.add(packet['owner_work_id'])
                                execution_errors[packet['owner_work_id']] = error.diagnostic()
                        continue
                    if kind in ('repair_role', 'repair_role_sdk'):
                        from .research_role_transport import RoleReplyFormatRejected
                        task_id = packet['evidence']['task_id']
                        try:
                            raw = job.result()
                        except RoleReplyFormatRejected as error:
                            if kind == 'repair_role' and packet['stage'] in ('primary','assistance','task_action'):
                                _receive_role_format_rejection(db, root, project, version, provider, packet, error)
                            else:
                                unavailable_coordination.add(task_id)
                                role_errors[task_id] = type(error).__name__
                        except RoleReceiptPending:
                            unavailable_coordination.add(task_id)
                        except TeamModelAuthorizationRequired:
                            raise
                        except PlatformExecutionBlocked as error:
                            _LOGGER.exception('Role repair execution blocked kind=%s task_id=%s claim_binding=%s',
                                              kind, task_id, packet['binding'])
                            unavailable_coordination.add(task_id)
                            execution_errors[task_id] = error.diagnostic()
                        except Exception:
                            _LOGGER.exception('Role repair execution blocked kind=%s task_id=%s claim_binding=%s',
                                              kind, task_id, packet['binding'])
                            unavailable_coordination.add(task_id)
                            execution_errors[task_id] = PlatformExecutionBlocked('role_execution_failed').diagnostic()
                        else:
                            try:
                                if kind == 'repair_role_sdk':
                                    reply, producer = raw
                                    _receive_role_repair(db, root, project, version, packet, reply, producer=producer)
                                else:
                                    _receive_role_repair(db, root, project, version, packet, raw)
                            except PlatformExecutionBlocked as error:
                                _LOGGER.exception('Role repair receipt blocked kind=%s task_id=%s claim_binding=%s',
                                                  kind, task_id, packet['binding'])
                                unavailable_coordination.add(task_id)
                                execution_errors[task_id] = error.diagnostic()
                        continue
                    task_id = packet["task_id"]
                    role = packet["role"]
                    binding = packet["binding"]
                    try:
                        reply, producer = job.result()
                    except RoleReceiptPending:
                        # Keep the original dispatched task discoverable for
                        # receipt reconciliation. No failure reply was received.
                        continue
                    except RoleReplyFormatRejected as error:
                        try:
                            _receive_role_json_format(db,root,project,version,provider,packet,error)
                        except PlatformExecutionBlocked as blocked:
                            execution_errors[task_id] = blocked.diagnostic()
                    except MethodFormatStalled as error:
                        with db:
                            team_dispatch.collect(db, version, task_id, binding=binding,
                                error='SDK 格式补正受阻：同一任务证据与工具契约下重复诊断 ' + error.code
                                    + '。已保留原回件，停止相同补正，请负责人决定调整、改派或收窄。')
                    except TeamModelAuthorizationRequired:
                        raise
                    except PlatformExecutionBlocked as error:
                        execution_errors[task_id] = error.diagnostic()
                    except Exception:
                        _LOGGER.exception('Role execution blocked task_id=%s binding=%s', task_id, binding)
                        execution_errors[task_id] = PlatformExecutionBlocked('role_execution_failed').diagnostic()
                    else:
                        try:
                            _receive_project_role(db,root,project,version,role,packet,reply,producer=producer)
                        except PlatformExecutionBlocked as error:
                            execution_errors[task_id] = error.diagnostic()
                        except Exception:
                            _LOGGER.exception('Role receipt application blocked task_id=%s binding=%s', task_id, binding)
                            execution_errors[task_id] = PlatformExecutionBlocked('role_receipt_binding_invalid').diagnostic()
    result = panel(root, project, provider)
    if execution_errors:
        result["execution_errors"] = execution_errors
    if role_errors:
        result["role_transport_errors"] = role_errors
    if stalled_errors:
        result['stalled_transport_errors'] = stalled_errors
    if peer_update_errors:
        result['peer_update_transport_errors'] = peer_update_errors
    if owner_errors:
        result['owner_work_transport_errors'] = owner_errors
    return result


def summary_request(packet):
    supplement_guidance = (' 对照前版、获准补充和实际新工作审阅本题；合成声明不是正式观测。'
                           if packet.get('supplement_reviews') else '')
    role_design = (' 已返回 research_design 时，采纳同题设计可选 prepare_plan。只有数据和方法都达到可编译条件，'
                   '才分别填 plan_readiness=ready；缺执行能力的设计可只读交付。'
                   if any(item.get('reply',{}).get('research_design') for item in packet['items'] if item['state']=='returned') else '')
    role_design += supplement_guidance
    from app.research_lab import team_work_assignment
    if team_work_assignment.enabled(packet['materials']) or packet.get('contract_continuations'):
        role_design += (' 原题最低交付仍欠独立研究工作时，可用assign_work点名新任务、完成判据与依赖，'
                        '保留已有交件。候选方法需要验证时派validated_method，由专员自主造样例和试跑。'
                        '这不是逐次试跑审批。可留continuation说明负责人并行工作，否则等新任务后接回。'
                        'AskRole只用于协助，不能冒充新的独立primary交件；无进展交负责人收窄或停止。')
    association_guidance = (
        "已确认的关联规格：plan_readiness 只判这份角色回执能否支持编译待审计划，不判执行或最终答案。"
        "有证据表明当前范围、来源、材料准入或方法确实不能成计划，才填 blocked；未核实填 unknown。"
        "尚未执行时，交付所需样本数、均值和区间未知，请在 delivery.status 用 unknown，不要用 blocked 代替未计算。"
        "prepare_plan 须逐项给出 ready 并采纳该回执；即使两项 ready，计划仍待人工批准。"
        if team_dispatch_summary.confirmed_association_scope(packet) else "")
    fixed = ("description_spec 是程序已核登记、字段、许可和方法准入后生成的规格。"
             "尚无计算结果不否定既有准入，不把登记事实写成实际统计。"
             "新证据否定准入则停止并重审，不按旧规格建计划。"
             "对固定逐股计划，仅当数据准入依据、方法设计均被采纳且没有阻断项时才能建议准备计划。"
             if team_dispatch_summary.admitted_fixed_spec(packet) else "")
    local = (" local_read_evidence 是该工单核验过的本地读取摘要；只证明可用性和覆盖限制，"
             "不代表已完成研究计算，也不能把未知覆盖当作零。没有受支持的可编译规格时，"
             "可说明当前最低交付及缺口，不以旧日频方法替代日内计划。"
             "没有正式日内执行方法不等于没有描述性方案预检；核对方法是否查看了可用预检能力和实际输入。"
             "专用机械核查使用 internal_check 时，按候选定位来源和数据提交；只有数据限制候选适用 limit_index。"
             "方法 evidence_need 的候选不填 limit_index；已查到一个分钟点不是完成了收益窗口。"
             + ("method_reuse_windows 是方法尚未收到的同轮数据回件。若其中某个窗口能回应该补证需求，"
                "用 reuse_result_ref 原样选择它，优先复用而不再查；若不匹配则不填。覆盖摘要不保证方案可用。"
                if packet.get("method_reuse_windows") else "") +
             "仅需外部补料时才选 wait_material，不把未查当作数据不存在。"
             "recipe_prechecked 表示方法专员的操作组合已通过程序预检，不是已计算结果。"
             "仅当某份预检方案符合题意且相关专员意见均获采纳时，"
             "用 intraday_recipe_ref 原样引用该预览指纹，不重填参数。"
             if "intraday_catalogue" in packet["materials"] else "")
    incomplete_guidance = (' 本轮有负责人已明确停止而没有正式交件的主任务；这是不完整阶段裁决，不是齐件实审。说明已知、未交部分、停止依据及重开条件，只选ask_user/wait_material/stop_round；不准备计划、不把阶段停止当用户结项。' if packet.get('review_scope',{}).get('mode')=='incomplete_resolution' else '')
    return dict(evidence=packet, schema=team_dispatch_summary.output_schema(packet),
            instruction=incomplete_guidance + "对照题面、最低交付和负责人初判，逐份处置回执，保留有依据的部分及其限制。"
            "成功不等于采纳，失败不能当反证。指出采纳、维持原判或未决的依据和理由。"
            "若没有任何成功成果，只汇总已核尝试、合同拒因、负责人处置和未决项；不能由失败推断没有研究效应或没有数据。"
            "items 按 task_id 逐项处置 evidence.items 中已派工的任务，每项恰好一次，work_id 和 role 按该任务核对；"
            "准备计划时用 plan_selection 明确指定 data_task_id/data_work_id/method_task_id/method_work_id，"
            "独立意见可以由负责人汇合；若方法使用某数据任务的具体回件，须保留对应任务依赖和证据绑定。"
            "每项 delivery 绑定该项 work_id，对照最低交付标 scope(required/side/unknown) 和"
            " status(satisfied/blocked/unknown)。失败项两者均 unknown，不能凭派工或采用推断全题完成。"
            "stop_round 默认只停本轮；没有规律不是缺证，旁支未完不阻断主交付。"
            "仅当必需数据的具体限制阻断最低交付，且依赖它的方法回执明确 stop 并说明范围内替代办法为何不足，"
            "才填 exit_request：limit_index 为数据回执 limits 的零基索引，alternatives_insufficient 原样引用方法 reason。"
            "否则不提退出。不得补写未知发现、尝试、来源或授权。"
            "登记、准入和规格是证据，写进 basis 或理由，不作为角色。"
            "只推荐一个下一步并说明原因。用户意图影响交付才追问；数据缺口由团队核实。"
            "先区分两道检查：本轮只审计划准入；统计分布、有效数、排除数是获批计算后的复核对象。"
            "回执说本包未附原始行，不证明登记快照缺字段；事后研究的时点局限不等于计划不准入。"
            "建议 prepare_plan 时须采纳支持准备计划的设计意见，且不留阻止建计划的未决事项；"
            "准备计划不等于批准，本轮停止不等于问题解决。"
            + team_dispatch_summary.EVIDENCE_HANDOFF_GUIDANCE + fixed + association_guidance + local + role_design
            + ("user_clarifications 是用户对原范围问题的已确认答复。核对它改变了哪些设计，"
               "保留仍适用的原成果。需要方法复核时，先向相应角色求助并取得回信，"
               "再说明实际更新和仍需的证据。如更新了设计，在 design_revision 返回修订后的只读设计，"
               "clarification_binding 逐字引用最新确认，不提供 execution。不得把确认范围当作观测或计算许可。"
               if packet.get("user_clarifications") else "")
            + ('method_capability_reassessments 是本题原方法受阻报告之后新增的合成工具能力。'
               '对照上一版已采纳的方法与实际缺口，自行判断是否需派发独立验证任务。'
               '工具公告只说明可用能力，不证明方法已经试跑或正式数据已就绪。'
               if packet.get('method_capability_reassessments') else '')
            + ('internal_reviews 是原汇总后新完成的定向复查。说明新证据改变了哪项判断、前版仍适用的部分及剩余缺口。'
               '仅按已查范围采用，不能当作正式研究结果。' if packet.get('internal_reviews') else ''))


def verify_summary_tools(root, project, version, chain, evidence):
    from .research_role_transport import _require_tool_scope, verify_stalled_review_completion, verify_peer_update_completion, verify_owner_work_completion
    path = context(root, project)[3]
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        publication = team_dispatch.require_primary_publication(db, version)
        event = publication['event']
        receipt = team_owner_work.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        work = team_owner_work.replay(db, version, event['owner_work_id'])
        packet = next(step['packet'] for step in work['steps'] if step['packet']['binding'] == event['owner_step_binding'])
        lead_scope = team_owner_work.require_input_scope(db, version, packet)
        if (evidence['primary_publication'] != publication or evidence['lead_owner_receipt'] != receipt
                or evidence['lead_input_scope'] != lead_scope or event['input_scope_fingerprint'] != seal(lead_scope)
                or receipt['application'] != dict(kind='business_decision', binding=publication['binding'])
                or receipt['result_binding'] != event['owner_result_binding']):
            raise ValueError('summary first publication differs from its actual owner result and complete scope')
    verify_owner_work_completion(root, project, version, chain, receipt)
    for record in evidence['peer_update_reviews']:
        verify_peer_update_completion(root, project, version, chain, record)
    for record in evidence['stalled_reviews']:
        verify_stalled_review_completion(root, project, version, chain, record)
    for record in evidence.get('owner_assignments', []):
        verify_owner_work_completion(root, project, version, chain, record['receipt'])
    for record in evidence.get('supplement_reviews', []):
        from app.research_lab import team_supplement_work
        with specialist_rounds.read_snapshot(path) as db:
            actual = team_supplement_work.require_owner_review(db, version,
                record['source_binding'], record['owner_result_binding'])
            source = actual['source_snapshot']['event']['packet']
            if any(record[key] != value for key, value in dict(
                    previous_summary_receipt=source['previous_summary_receipt'],
                    task_id=source['task_id'], prior_work=source['prior_work'],
                    decision=actual['decision'], application=actual['application']).items()):
                raise ValueError('summary supplement differs from its original applied owner review')
        verify_owner_work_completion(root, project, version, chain, actual['receipt'])
    from .research_team_tools import require_current_result
    scope = dict(project=project, chain=chain, round_number=1, review_version=version)
    for action in evidence['action_repairs']:
        from .research_role_transport import verify_action_repair_completion
        verify_action_repair_completion(root, project, version, chain, action['receipt'], action['value'])
    for decision in evidence["coordination_decisions"]:
        from .research_role_transport import verify_coordination_completion
        path = context(root, project)[3]
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            record = team_coordination.replay(db, version, decision["case_id"])
            receipt = decision['owner_receipt']
            if receipt is not None:
                actual = team_owner_work.require_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
                owner = team_owner_work.replay(db, version, receipt['owner_work_id'])
                packet = next(step['packet'] for step in owner['steps'] if step['packet']['binding'] == receipt['step_binding'])
                owner_scope = team_owner_work.require_input_scope(db, version, packet)
                if (actual != receipt or record['continuation_binding'] != receipt['result_binding']
                        or decision['input_scope'] != owner_scope
                        or decision['input_scope_fingerprint'] != seal(dict(materials=owner_scope['materials'], source_versions=owner_scope['source_versions']))):
                    raise ValueError('summary owner continuation differs from its exact receipt and complete input scope')
            elif record['continuation_binding'] is not None:
                raise ValueError('summary omitted its actual owner continuation')
        if record["decision"] != decision["decision"] or record["claim"]["binding"] != decision["claim_binding"]:
            raise ValueError("summary coordination differs from its exact recorded decision")
        verify_coordination_completion(root, project, version, chain, record["claim"], record["effective_raw"])
    path = context(root, project)[3]
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        for item in evidence['peer_assistance']:
            if item['state'] != 'returned':
                continue
            request = team_consultation.view(db, version, item['request_id'])
            answer = request['answer'] if request else None
            if (answer is None or answer['task_id'] != item['task_id'] or answer['work_id'] != item['work_id']
                    or answer['reply'] != item['reply']):
                raise ValueError('summary peer differs from its exact answering task and work')
            _require_tool_scope(db, root, project, version, chain,
                {'peer:' + item['request_id']: canonical(answer['reply'])})
    for item in evidence["items"]:
        producer = item.get("producer")
        if producer is not None:
            if producer['slot'].startswith('repair_'):
                from .research_role_transport import verify_role_repair_completion
                verify_role_repair_completion(root, project, version, chain, item['task_id'],
                    item['request_binding'], item['reply'], producer)
                continue
            from .research_role_transport import confirm_tool_completion, confirm_method_harness_completion
            path = context(root, project)[3]
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                sent = next((row["event"] for row in team_dispatch._history(db, version)
                             if row["event"]["op"] == "dispatch" and row["event"]["task_id"] == item["task_id"]
                             and row["event"]["request"]["binding"] == item["request_binding"]), None)
            actual_producer = None
            if sent is not None:
                if producer['slot'] == 'method_harness':
                    actual_producer = confirm_method_harness_completion(root, project, version, chain,
                        sent['request'], producer['sdk_step'], item['reply'])
                else:
                    actual_producer = confirm_tool_completion(root, project, version, chain,
                        sent['request'], producer['tool_turn'], item['reply'])
            if actual_producer != producer:
                raise ValueError("summary tool-produced work differs from its actual model receipt")
        for ref, value in (item.get("material_scope") or {}).get("materials", {}).items():
            if ref.startswith(("tool:", "prototype:")):
                require_current_result(root, scope, json.loads(value))
        for result in item.get("local_read_evidence", ()):
            require_current_result(root, scope, result)


def summarize(root, project, expected, summary_version, provider):
    """Continue the same role/owner scheduler; summary has no second executor."""
    current = panel(root, project, provider)
    if current['review_version'] != expected or current['summary_version'] != summary_version:
        raise ValueError('changed specialist evidence; review again')
    if current['state'] == 'summarized':
        return current
    if not current['can_summarize']:
        raise ValueError('lead summary unavailable')
    return begin(root, project, expected, provider, resume_existing=True)
