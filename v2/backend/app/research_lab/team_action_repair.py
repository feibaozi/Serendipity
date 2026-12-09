"""Apply a repaired role action through its original transactional domain guard."""
from copy import deepcopy
import json

from . import specialist_rounds, team_dispatch as dispatch, team_rejection as rejection, team_workspace as workspace
from .planning import seal
from .team_primary_repair import _producer_scope, _new_role_origin, _require_frozen_origin


from pydantic import ValidationError
from .team_execution_errors import RoleContractRejected, PlatformExecutionBlocked, role_receipt_boundary
from .method_validation import MethodEvidenceError


def _origin(db, version, task_id, request_binding=None):
    rows = dispatch._history(db, version)
    state = dispatch._state(rows)
    sent = (dispatch._sent(rows, task_id) if request_binding is None else next((row['event'] for row in reversed(rows)
        if row['event']['op'] == 'dispatch' and row['event']['task_id'] == task_id
        and row['event']['request']['binding'] == request_binding), None))
    if sent is None or state['tasks'][task_id]['kind'] not in ('primary', 'assistance'):
        raise ValueError('progress repair requires its exact original dispatched task')
    failure = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
        and row['event']['task_id'] == task_id and row['event'].get('binding') == sent['request']['binding']
        and isinstance(row['event'].get('rejected_reply'), dict)), None)
    if (failure is None or set(failure['rejected_reply']) not in ({'task_progress'}, {'ask_role'}, {'coordination_request'})
            or failure['error'] is None or failure['work_id'] is not None):
        raise ValueError('progress repair requires its retained rejected progress action')
    return state, sent, failure


def _base(db, version, task_id, project, state, sent, failure):
    from app.api.research_role_transport import task_ticket

    task, job = sent['task'], state['tasks'][task_id]
    notebook = workspace.view(db, state['notebook'])
    if any(notebook['sources'].get(ref) != value or notebook['source_versions'].get(ref) != sent['source_versions'][ref]
           for ref, value in task['materials'].items()):
        raise ValueError('progress original task materials changed')
    origin, scope, packet = _producer_scope(db, version, sent, failure, project)
    if packet is None:
        if job['kind'] == 'assistance':
            packet = sent['peer_packet']
        elif job['role'] == 'method':
            packet = sent['method_packet']
        else:
            packet, _ = dispatch.roles._packet(db, task, (), None)
    action_kind = next(iter(failure['rejected_reply']))
    schema = deepcopy(next(option for option in packet['schema']['oneOf']
                           if set(option.get('properties', {})) == {action_kind}))
    schema['$defs'] = deepcopy(packet['schema']['$defs'])
    body = dict(project=project, version=version, task_id=task_id, kind=job['kind'], role=job['role'],
        action_kind=action_kind, origin_ticket=task_ticket(project, version, sent['request']),
        request_binding=sent['request']['binding'], question=task['question'], origin_producer=origin, source_scope=scope,
        materials=dict(task['materials'], **{ref: source['value'] for ref, source in scope.items()}),
        source_versions=dict(sent['source_versions'], **{ref: source['version'] for ref, source in scope.items()}),
        existing_peer_requests=sorted(json.loads(task['assignment'])['peer_requests']),
        reply_packet=deepcopy(packet), schema=rejection.continuation_schema(packet, schema),
        instruction=packet['instruction'] + '\n本次修订同一步骤的 ' + action_kind + ' 动作，或输出 task_progress，'
            'next_action=continue、wait_for=null，说明未决问题、新办法与决策用途，接回原任务自行补证。'
            '选择继续不会执行原失败动作。不提交终态成果或直接输出工具动作。')
    if job['kind'] == 'assistance':
        body.update(request_id=job['request_id'], parent_task_id=job['parent_task_id'])
    if action_kind == 'coordination_request':
        body['existing_team_tasks'] = [{key: item[key] for key in ('task_id', 'role', 'state')}
                                      for item in json.loads(task['assignment'])['team_tasks']]
    return body


def base(db, version, task_id, *, project):
    state, sent, failure = _origin(db, version, task_id)
    if state['tasks'][task_id]['state'] != 'failed' or state['tasks'][task_id]['binding'] != sent['request']['binding']:
        raise ValueError('progress action is no longer awaiting repair')
    from .team_dispatch_summary import _saved
    from .team_primary_repair import continues_current_summary
    if _saved(db, version) is not None and not continues_current_summary(db, version, task_id, sent['request']['binding']):
        raise ValueError('summarized progress cannot be repaired')
    dispatch.roles._require_current(db, sent['task'])
    return _new_role_origin(db,version,sent,_base(db, version, task_id, project, state, sent, failure))


def require_base(db, version, evidence, *, current=True):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_base(db,version,evidence,current=current)


def _require_base(db, version, evidence, *, current):
    if not db.in_transaction:raise ValueError('role base proof requires an existing database snapshot')
    if evidence.get('version') != version or evidence.get('action_kind') not in ('task_progress', 'ask_role', 'coordination_request'):
        raise ValueError('progress repair belongs to another action or version')
    state,sent,failure=_origin(db,version,evidence['task_id'],evidence['request_binding'])
    return _require_frozen_origin(db,version,evidence,'task_action',state,sent,failure,_base,current=current)


def _require_checkpoint(db, version, receipt, progress, evidence, checkpoint_binding, progress_binding):
    checkpoint = next((row for row in dispatch._history(db, version) if row['binding'] == checkpoint_binding), None)
    state = dispatch.status(db, version)
    record = next((row for row in specialist_rounds.history(db, workspace._subject(state['notebook']))
                   if row['binding'] == progress_binding), None)
    sent = next((row['event'] for row in dispatch._history(db, version) if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == receipt['task_id']
                 and row['event']['request']['binding'] == receipt['origin_request_binding']), None)
    if (checkpoint is None or record is None or sent is None or checkpoint['event']['op'] != 'checkpoint'
            or record['event']['op'] != 'progress' or checkpoint['event']['progress_binding'] != record['binding']
            or any(row['event']['task_id'] != receipt['task_id'] or row['event']['action_receipt'] != receipt
                   or row['event']['progress'] != progress or row['event']['role'] != evidence['role']
                   for row in (checkpoint, record))
            or checkpoint['event']['binding'] != receipt['origin_request_binding']
            or record['event']['request_binding'] != receipt['origin_request_binding']
            or record['event']['source_versions'] != sent['source_versions']
            or record['event']['target'] != 'task/' + receipt['task_id']
            or checkpoint['event']['source_scope'] != evidence['source_scope']
            or record['event']['source_scope'] != evidence['source_scope']):
        raise ValueError('action application differs from its actual checkpoint and workspace records')


def require_application(db, version, receipt, value):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_application(db,version,receipt,value)


def action_family(db, version, receipt):
    required = {'task_id', 'action_kind', 'origin_request_binding', 'origin_ticket', 'repair_binding', 'producer'}
    stage = receipt.get('origin_stage', 'task_action')
    if stage not in ('primary', 'assistance', 'task_action') or set(receipt) != (required | {'origin_stage'} if stage != 'task_action' else required):
        raise ValueError('invalid action receipt')
    family = rejection.replay(db, version, stage, receipt['origin_ticket'])
    if stage != 'task_action' and (family is None or not rejection.allows_task_continuation(family['origin'])
                    or receipt['action_kind'] != 'task_progress'):
        raise ValueError('task continuation has no exact author repair family')
    return family


def proven_progress(evidence, raw, value):
    """Callers cite either the exact authored result or its applied checkpoint."""
    effective = rejection.repair_progress(evidence, raw).model_dump()
    if value != raw and value != effective:
        raise ValueError('progress differs from its author and its effective checkpoint')
    return effective


def _require_application(db, version, receipt, value):
    if not db.in_transaction:raise ValueError('action application proof requires an existing database snapshot')
    family = action_family(db, version, receipt)
    from .team_consultation import normalize_reply
    effective_raw = (normalize_reply(family['result']['raw'], family['claim']['evidence']['materials'],
        family['claim']['evidence']['reply_packet'].get('peer_request_protocol')) if family is not None else None)
    if family and family['status']=='accepted' and receipt['action_kind']=='task_progress':
        value = proven_progress(family['claim']['evidence'], effective_raw['task_progress'], value)
        effective_raw = {'task_progress': value}
    if (family is None or family['status'] != 'accepted' or family['claim']['binding'] != receipt['repair_binding']
            or effective_raw != {receipt['action_kind']: value} or family['result']['producer'] != receipt['producer']
            or family.get('application') is None):
        raise ValueError('action has no exact accepted application')
    evidence, application = family['claim']['evidence'], family['application']
    if (receipt['task_id'] != evidence['task_id'] or receipt['action_kind'] != next(iter(effective_raw))
            or receipt['origin_request_binding'] != evidence['request_binding']
            or application['claim_binding'] != receipt['repair_binding']):
        raise ValueError('action application belongs to another original task')
    if receipt.get('origin_stage') in ('primary', 'assistance'):
        from . import team_primary_repair, team_assistance_repair
        domain = team_primary_repair if receipt['origin_stage'] == 'primary' else team_assistance_repair
        domain.require_base(db, version, evidence, current=False)
        rejection.validate_task_continuation(evidence, {receipt['action_kind']: value})
    else:
        require_base(db, version, evidence, current=False)
    applied = application['application']
    if receipt['action_kind'] == 'task_progress':
        if applied['kind'] != 'checkpoint':
            raise ValueError('progress action has another application kind')
        _require_checkpoint(db, version, receipt, value, evidence, applied['binding'], applied['progress_binding'])
    elif receipt['action_kind'] == 'ask_role':
        from . import team_consultation as consultation
        request = consultation.view(db, version, applied['request_id'])
        rows = dispatch._history(db, version)
        outgoing = next((row['event'] for row in rows if row['binding'] == applied['dispatch_binding']), None)
        additions = [row['event'] for row in rows if row['event']['op'] == 'add_assistance'
                     and row['event']['task_id'] == applied['assistance_task_id']]
        if (applied['kind'] != 'ask_role' or request is None or request['request_binding'] != applied['binding']
                or request['parent_task_id'] != receipt['task_id'] or request['parent_binding'] != receipt['origin_request_binding']
                or request['task_id'] != applied['assistance_task_id'] or request['request'] != value
                or request['action_receipt'] != receipt or request['materials'] != evidence['materials']
                or request['material_versions'] != evidence['source_versions']
                or outgoing is None or outgoing['op'] != 'ask_role' or outgoing['action_receipt'] != receipt
                or outgoing['task_id'] != receipt['task_id'] or outgoing['binding'] != receipt['origin_request_binding']
                or outgoing['request_id'] != applied['request_id'] or outgoing['assistance_task_id'] != applied['assistance_task_id']
                or outgoing['continuation'] != value['continuation'] or len(additions) != 1
                or additions[0]['assignment']['request_id'] != applied['request_id']
                or additions[0]['assignment']['parent_task_id'] != receipt['task_id']
                or additions[0]['assignment']['kind'] != 'assistance'
                or additions[0]['assignment']['task_id'] != seal([applied['request_id'], 'assistance'])
                or additions[0]['assignment']['role'] != value['role']
                or additions[0]['assignment']['goal'] != value['question']
                or additions[0]['assignment']['completion_criteria'] != value['decision_use']
                or additions[0]['assignment']['refs'] != sorted(set(evidence['materials']) - {'_question'})
                or additions[0]['assignment']['depends_on'] != []):
            raise ValueError('ask action differs from its actual request and generated assistance task')
        if value['continuation'] is None:
            if applied['checkpoint_binding'] is not None or applied['progress_binding'] is not None:
                raise ValueError('ask without continuation cannot claim an extra checkpoint')
        else:
            _require_checkpoint(db, version, receipt, value['continuation'], evidence,
                                applied['checkpoint_binding'], applied['progress_binding'])
    elif receipt['action_kind'] == 'coordination_request':
        from . import team_coordination as coordination
        from app.api import research_team_tools as tools
        expected_turn = max((tools.validate_source(db, version, ref)['turn']
                             for ref in evidence['source_scope']), default=None)
        rows = dispatch._history(db, version)
        outgoing = next((row['event'] for row in rows if row['binding'] == applied['binding']), None)
        record = coordination.replay(db, version, applied['case_id'])
        if (applied['kind'] != 'coordination_request' or outgoing is None or record is None
                or outgoing['op'] != 'coordination_request' or record['request'] != outgoing
                or record['request_binding'] != applied['binding'] or outgoing['case_id'] != applied['case_id']
                or outgoing['task_id'] != receipt['task_id'] or outgoing['binding'] != receipt['origin_request_binding']
                or outgoing['request'] != value or outgoing['action_receipt'] != receipt
                or outgoing['materials'] != evidence['materials'] or outgoing['source_versions'] != evidence['source_versions']
                or outgoing['origin_tool_turn'] != expected_turn):
            raise ValueError('coordination action differs from its actual original request and scope')
    else:
        raise ValueError('action application kind is not implemented')
    return application


def apply_continuation(db, version, task_id, *, packet, raw, producer):
    """One checkpoint handles the failed step, without claiming its old action ran."""
    evidence = packet['evidence']
    rejection.validate_task_continuation(evidence, raw)
    receipt = dict(task_id=task_id, action_kind='task_progress',
        origin_request_binding=evidence['request_binding'], origin_ticket=evidence['origin_ticket'],
        repair_binding=packet['binding'], producer=producer)
    if packet['stage'] != 'task_action':
        receipt['origin_stage'] = packet['stage']
    with dispatch._write(db):
        dispatch._append(db, version, dispatch._history(db, version), dict(op='action_repair_begin',
            task_id=task_id, role=evidence['role'], binding=evidence['request_binding'], action_receipt=receipt))
        dispatch.checkpoint(db, version, task_id, binding=evidence['request_binding'],
                            progress=raw['task_progress'], action_receipt=receipt)
        checkpoint = dispatch._history(db, version)[-1]
        return dict(kind='checkpoint', binding=checkpoint['binding'],
                    progress_binding=checkpoint['event']['progress_binding'])


@role_receipt_boundary
def receive(db, version, task_id, *, packet, raw, producer):
    with dispatch._write(db):
        evidence = packet.get('evidence', {})
        if (packet.get('stage') != 'task_action' or packet.get('version') != version
                or evidence.get('task_id') != task_id or packet.get('request_binding') != evidence.get('origin_ticket')):
            raise ValueError('progress repair has no exact original task family')
        origin = evidence['origin_ticket']
        family = rejection.replay(db, version, 'task_action', origin)
        if family is None or not any(item['packet'] == packet for item in family['claims']):
            raise ValueError('progress repair differs from its saved claim')
        rejection._producer(producer, 'repair_' + evidence['role'], rejection.ticket(packet['project'], packet))
        previous = next((row['event'] for row in rejection.history(db, version, 'task_action', origin)
                         if row['event']['op'] == 'result' and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            rejection.receive(db, version, 'task_action', origin, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected' if previous['status'] == 'no_progress' else previous['status'], errors=previous.get('errors'))
            from . import team_consultation
            team_consultation.publish_repair_terminal(db,version,'task_action',origin)
            return dispatch.status(db, version)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('progress repair is not the outstanding claim')
        holding = isinstance(raw, dict) and raw.get('hold') is True
        continuing = (evidence['action_kind'] != 'task_progress'
                      and rejection.is_task_continuation(evidence, raw))
        receipt = dict(task_id=task_id, action_kind=evidence['action_kind'], origin_request_binding=evidence['request_binding'],
            origin_ticket=origin, repair_binding=packet['binding'], producer=producer)
        try:
            require_base(db, version, evidence)
        except Exception as error:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error
        try:
            if holding:
                rejection.Hold.model_validate(raw)
            elif continuing:
                applied = apply_continuation(db, version, task_id, packet=packet, raw=raw, producer=producer)
            else:
                if not isinstance(raw, dict) or set(raw) != {evidence['action_kind']}:
                    raise RoleContractRejected('progress repair requires exactly its progress action')
                with dispatch._write(db):
                    dispatch._append(db, version, dispatch._history(db, version), dict(op='action_repair_begin',
                        task_id=task_id, role=evidence['role'], binding=evidence['request_binding'], action_receipt=receipt))
                    if evidence['action_kind'] == 'task_progress':
                        dispatch.checkpoint(db, version, task_id, binding=evidence['request_binding'],
                                            progress=raw['task_progress'], action_receipt=receipt)
                        checkpoint = dispatch._history(db, version)[-1]
                        applied = dict(kind='checkpoint', binding=checkpoint['binding'],
                                       progress_binding=checkpoint['event']['progress_binding'])
                    elif evidence['action_kind'] == 'ask_role':
                        from . import team_consultation as consultation
                        result = consultation.submit_task(db, version, evidence['request_binding'], raw['ask_role'], action_receipt=receipt)
                        request = consultation.view(db, version, result['request_id'])
                        rows = dispatch._history(db, version)
                        outgoing = next(row for row in rows if row['event']['op'] == 'ask_role'
                                        and row['event']['request_id'] == result['request_id'])
                        checkpoint = (next(row for row in rows if row['event']['op'] == 'checkpoint'
                                      and row['event']['task_id'] == task_id
                                      and row['event']['binding'] == evidence['request_binding'])
                                      if request['request']['continuation'] is not None else None)
                        applied = dict(kind='ask_role', binding=request['request_binding'], request_id=result['request_id'],
                            assistance_task_id=result['task_id'], dispatch_binding=outgoing['binding'],
                            checkpoint_binding=checkpoint['binding'] if checkpoint else None,
                            progress_binding=checkpoint['event']['progress_binding'] if checkpoint else None)
                    else:
                        from . import team_coordination as coordination
                        rejection._validate_action(evidence, raw)
                        result = coordination.submit(db, version, task_id, binding=evidence['request_binding'],
                            request=raw['coordination_request'], action_receipt=receipt)
                        record = coordination.replay(db, version, result['case_id'])
                        applied = dict(kind='coordination_request', binding=record['request_binding'], case_id=result['case_id'])
        except (RoleContractRejected, MethodEvidenceError, ValidationError) as exc:
            rejection.receive(db, version, 'task_action', origin, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected', errors=rejection.safe_action_errors(evidence, raw, exc))
        else:
            rejection.receive(db, version, 'task_action', origin, binding=packet['binding'], raw=raw, producer=producer,
                status='hold' if holding else 'accepted')
            if not holding:
                rejection.record_application(db, version, 'task_action', origin, binding=packet['binding'],
                    application=applied)
        from . import team_consultation
        team_consultation.publish_repair_terminal(db,version,'task_action',origin)
        return dispatch.status(db, version)
