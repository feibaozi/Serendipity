"""Repair a helper final while retaining its exact original role or tool producer."""
from copy import deepcopy

from . import team_dispatch as dispatch, team_rejection as rejection, team_workspace as workspace
from . import team_consultation as consultation
from .team_primary_repair import _producer_scope, _new_role_origin, _require_frozen_origin
from .planning import seal


from pydantic import ValidationError
from .team_execution_errors import RoleContractRejected, PlatformExecutionBlocked, role_receipt_boundary
from .method_validation import MethodEvidenceError


def _origin(db, version, task_id, request_binding=None):
    rows = dispatch._history(db, version)
    state = dispatch._state(rows)
    if request_binding is None:
        sent = dispatch._sent(rows, task_id)
    else:
        sent = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'dispatch'
                     and row['event']['task_id'] == task_id
                     and row['event']['request']['binding'] == request_binding), None)
    if sent is None or state['tasks'][task_id]['kind'] != 'assistance':
        raise ValueError('ordinary assistance repair requires its exact assistance dispatch')
    failure = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
                    and row['event']['task_id'] == task_id
                    and row['event'].get('binding') == sent['request']['binding']
                    and isinstance(row['event'].get('rejected_reply'), dict)), None)
    if failure is None or failure['error'] is None or failure['work_id'] is not None:
        raise ValueError('assistance repair requires a retained rejected final')
    if failure.get('receipt_kind') != 'repeated_tool_intent' and len(failure['rejected_reply']) == 1 and (
            {'task_progress', 'ask_role', 'coordination_request', 'tool_request'} & failure['rejected_reply'].keys()):
        raise ValueError('control replies require their own rejection entry')
    return state, sent, failure


def _base(db, version, task_id, project, state, sent, failure):
    from app.api.research_role_transport import task_ticket

    task = sent['task']
    notebook = workspace.view(db, state['notebook'])
    if (task['materials'] != {ref: notebook['sources'].get(ref) for ref in task['materials']}
            or sent['source_versions'] != {ref: notebook['source_versions'].get(ref) for ref in task['materials']}):
        raise ValueError('assistance original task material changed')
    origin_producer, source_scope, tool_packet = _producer_scope(db, version, sent, failure, project)
    packet = tool_packet if tool_packet is not None else sent['peer_packet']
    request = consultation.view(db, version, state['tasks'][task_id]['request_id'])
    failure_message = (next((item for item in request['messages'] if item['op'] == 'failure'
                            and item['task_id'] == task_id and item['binding'] == sent['request']['binding']), None) if request else None)
    if request is None or failure_message is None:
        raise ValueError('assistance repair has no original published failure')
    consultation.require_assignee(db, version, request['request_id'], task_id, current=False)
    schema = deepcopy(packet['schema']['oneOf'][0])
    schema['$defs'] = deepcopy(packet['schema']['$defs'])
    return dict(project=project, version=version, task_id=task_id, role=task['role'], kind='assistance',
        origin_ticket=task_ticket(project, version, sent['request']), request_binding=sent['request']['binding'],
        request_id=request['request_id'], parent_task_id=request['parent_task_id'],
        repair_of_failure=failure_message['message_id'], question=task['question'],
        origin_producer=origin_producer, source_scope=source_scope,
        materials=dict(task['materials'], **{ref: source['value'] for ref, source in source_scope.items()}),
        source_versions=dict(sent['source_versions'], **{ref: source['version'] for ref, source in source_scope.items()}),
        reply_packet=deepcopy(packet), schema=rejection.continuation_schema(packet, schema),
        instruction=packet['instruction'] + '\n本次修订同一协助任务。可以提交有效答复，或输出 task_progress，'
            'next_action=continue、wait_for=null，说明未决问题、新办法与决策用途，接回原任务自行补证。'
            '本次不直接输出工具或派工动作。也可提交hold说明接回条件。')


def base(db, version, task_id, *, project):
    state, sent, failure = _origin(db, version, task_id)
    job = state['tasks'][task_id]
    consultation.require_assignee(db, version, job['request_id'], task_id)
    if job['state'] != 'failed' or job['binding'] != sent['request']['binding']:
        raise ValueError('assistance final is no longer awaiting repair')
    from .team_dispatch_summary import _saved
    if _saved(db, version) is not None:
        raise ValueError('summarized assistance final cannot be repaired')
    dispatch.roles._require_current(db, sent['task'])
    return _new_role_origin(db,version,sent,_base(db, version, task_id, project, state, sent, failure))


def require_base(db, version, evidence, *, current=True):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_base(db,version,evidence,current=current)


def _require_base(db, version, evidence, *, current):
    if not db.in_transaction:raise ValueError('role base proof requires an existing database snapshot')
    if evidence.get('version') != version or evidence.get('kind') != 'assistance':
        raise ValueError('assistance repair belongs to another task version')
    state,sent,failure=_origin(db,version,evidence['task_id'],evidence['request_binding'])
    return _require_frozen_origin(db,version,evidence,'assistance',state,sent,failure,_base,current=current)


@role_receipt_boundary
def receive(db, version, task_id, *, packet, raw, producer):
    """Commit role work, accepted repair, and the existing task's result atomically."""
    with dispatch._write(db):
        evidence = packet.get('evidence', {})
        if (packet.get('stage') != 'assistance' or packet.get('version') != version
                or evidence.get('task_id') != task_id or packet.get('request_binding') != evidence.get('origin_ticket')):
            raise ValueError('assistance repair has no exact original task family')
        origin_ticket = evidence['origin_ticket']
        family = rejection.replay(db, version, 'assistance', origin_ticket)
        if family is None or not any(item['packet'] == packet for item in family['claims']):
            raise ValueError('assistance repair differs from its saved claim')
        rejection._producer(producer, 'repair_' + evidence['role'], rejection.ticket(packet['project'], packet))
        history = rejection.history(db, version, 'assistance', origin_ticket)
        previous = next((row['event'] for row in history if row['event']['op'] == 'result'
                         and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            rejection.receive(db, version, 'assistance', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected' if previous['status'] == 'no_progress' else previous['status'], errors=previous.get('errors'))
            consultation.publish_repair_terminal(db,version,'assistance',origin_ticket)
            return dispatch.status(db, version)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('assistance repair is not the outstanding claim')
        holding = isinstance(raw, dict) and raw.get('hold') is True
        continuing = rejection.is_task_continuation(evidence, raw)
        applied = None
        try:
            require_base(db, version, evidence)
            _, sent, _ = _origin(db, version, task_id)
        except Exception as error:
            raise PlatformExecutionBlocked('role_receipt_binding_invalid') from error
        try:
            if holding:
                rejection.Hold.model_validate(raw)
                work = None
            elif continuing:
                from .team_action_repair import apply_continuation
                applied = apply_continuation(db, version, task_id, packet=packet, raw=raw, producer=producer)
                work = None
            else:
                # A rejected parse cannot leave a partially submitted work event.
                with dispatch._write(db):
                    work = dispatch.roles.submit_peer_repair(db, sent['task'], evidence['reply_packet'],
                        receipt=dict(binding=packet['binding'], raw=raw, hash=seal(raw)),
                        producer=producer, origin_request_binding=evidence['request_binding'],
                        origin_producer=evidence['origin_producer'], source_scope=evidence['source_scope'],
                        issued_packet=evidence['reply_packet'])
        except (RoleContractRejected, MethodEvidenceError, ValidationError) as exc:
            rejection.receive(db, version, 'assistance', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected', errors=rejection.safe_assistance_errors(evidence, raw, exc))
        else:
            rejection.receive(db, version, 'assistance', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='hold' if holding else 'accepted')
            if work is not None:
                dispatch._append(db, version, dispatch._history(db, version), dict(op='assistance_repair_success', task_id=task_id,
                    role=evidence['role'], binding=evidence['request_binding'], origin_ticket=origin_ticket,
                    repair_binding=packet['binding'], reply=raw, error=None, work_id=work['id'], producer=producer,
                    request_id=evidence['request_id'], parent_task_id=evidence['parent_task_id']))
                consultation.publish_repair_answer(db, version, task_id, repair_binding=packet['binding'],
                    producer=producer, repair_of_failure=evidence['repair_of_failure'])
            elif applied is not None:
                rejection.record_application(db, version, 'assistance', origin_ticket,
                    binding=packet['binding'], application=applied)
        consultation.publish_repair_terminal(db,version,'assistance',origin_ticket)
        return dispatch.status(db, version)
