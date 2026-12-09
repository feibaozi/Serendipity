"""Repair a primary final while retaining its exact original role or tool producer."""
from copy import deepcopy
import json

from . import team_dispatch as dispatch, team_rejection as rejection, team_workspace as workspace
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
    if sent is None or state['tasks'][task_id]['kind'] != 'primary':
        raise ValueError('ordinary primary repair requires its exact primary dispatch')
    failure = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'collect'
                    and row['event']['task_id'] == task_id
                    and row['event'].get('binding') == sent['request']['binding']
                    and isinstance(row['event'].get('rejected_reply'), dict)), None)
    if failure is None or failure['error'] is None or failure['work_id'] is not None:
        raise ValueError('primary repair requires a retained rejected final')
    if failure.get('receipt_kind') != 'repeated_tool_intent' and len(failure['rejected_reply']) == 1 and (
            {'task_progress', 'ask_role', 'coordination_request', 'tool_request'} & failure['rejected_reply'].keys()):
        raise ValueError('control replies require their own rejection entry')
    return state, sent, failure


def _producer_scope(db, version, sent, failure, project):
    """Prove the retained actual producer; never guess a tool's latest turn."""
    from app.api import research_team_tools as tools
    from app.api.research_role_transport import task_ticket

    role, request = sent['role'], sent['request']
    retained = failure.get('rejected_producer')
    if isinstance(retained, dict) and retained.get('slot') == 'method_harness':
        from . import method_harness_transport as harness
        harness.require_producer(retained, project=project, version=version,
                                 task_id=sent['task_id'], binding=request['binding'])
        scope = tools.consumed_sources(db, version, sent['task_id'], request['binding'])
        if role != 'method' or retained['source_scope'] != scope:
            raise ValueError('retained SDK producer differs from its exact sources')
        return retained, scope, harness.reply_packet(db, version, sent)
    if retained is not None and isinstance(retained, dict) and set(retained) == {
            'slot', 'ticket', 'wire_hash', 'tool_turn', 'source_scope'}:
        turn = retained['tool_turn']
        if role not in tools.ALLOWED or type(turn) is not int or turn < 0:
            raise ValueError('invalid retained tool producer turn')
        scope = tools.consumed_sources(db, version, sent['task_id'], request['binding'], turn)
        if not scope:
            raise ValueError('retained tool producer has no exact consumed sources')
        history = tools.consumed_history(db, version, sent['task_id'], request['binding'], turn)
        packet = tools.completion_packet(db, version, sent, turn)
        messages = tools.messages(role, request, history, reply_packet=packet)
        expected = dict(slot='tool_' + role,
            ticket=seal(['precompute_team_tool', project, version, role, request['binding'], turn]),
            wire_hash=seal(messages), tool_turn=turn, source_scope=scope)
        if retained != expected:
            raise ValueError('retained tool producer differs from its exact turn, wire or source scope')
        return expected, scope, packet
    if tools.consumed_sources(db, version, sent['task_id'], request['binding']):
        raise ValueError('tool final requires its retained actual producer descriptor')
    messages = tools.messages(role, request) if role in tools.ALLOWED else request['messages']
    expected = dict(slot=role, ticket=task_ticket(project, version, request), wire_hash=seal(messages))
    if retained is not None and retained != expected:
        raise ValueError('ordinary final producer differs from its exact original wire')
    return expected, {}, None


def _require_current_notebook_materials(db, state, task, sent):
    """Keep the notebook value/version gate active for current and history reads."""
    notebook = workspace.view(db, state['notebook'])
    if (task['materials'] != {ref: notebook['sources'].get(ref) for ref in task['materials']}
            or sent['source_versions'] != {ref: notebook['source_versions'].get(ref) for ref in task['materials']}):
        raise ValueError('primary original task material changed')


def _base(db, version, task_id, project, state, sent, failure):
    from app.api.research_role_transport import task_ticket

    task = sent['task']
    _require_current_notebook_materials(db, state, task, sent)
    origin_producer, source_scope, tool_packet = _producer_scope(db, version, sent, failure, project)
    if tool_packet is not None:
        packet = tool_packet
    elif task['role'] == 'method':
        packet = sent['method_packet']
    else:
        packet, _ = dispatch.roles._packet(db, task, (), None)
        packet = dispatch.roles._issued_packet(task, packet, sent)
    schema = deepcopy(packet['schema']['oneOf'][0])
    schema['$defs'] = deepcopy(packet['schema']['$defs'])
    body = dict(project=project, version=version, task_id=task_id, role=task['role'], kind='primary',
        origin_ticket=task_ticket(project, version, sent['request']), request_binding=sent['request']['binding'],
        question=task['question'], origin_producer=origin_producer, source_scope=source_scope,
        materials=dict(task['materials'], **{ref: source['value'] for ref, source in source_scope.items()}),
        source_versions=dict(sent['source_versions'], **{ref: source['version'] for ref, source in source_scope.items()}),
        reply_packet=deepcopy(packet), schema=rejection.continuation_schema(packet, schema),
        instruction=packet['instruction'] + '\n本次修订同一任务。可以提交有效终态回件，或输出 task_progress，'
            'next_action=continue、wait_for=null，说明未决问题、新办法及其决策用途。选择继续后接回原任务，'
            '自行调用原已获准工具补证。本次不直接输出工具或派工动作。也可提交hold说明接回条件。')
    from .role_opinion_projection import VERSION
    if json.loads(sent['request']['messages'][1]['content']).get('projection_version') == VERSION:
        body['outbound_protocol'] = VERSION
    return body


def base(db, version, task_id, *, project):
    from . import team_owner_work as owner, team_dispatch_summary as summary
    with owner._read_snapshot(db), summary.proof_scope(db):
        return _current_base(db, version, task_id, project=project)



def continues_current_summary(db,version,task_id,request_binding):
    from . import team_supplement_dispatch,team_work_assignment,team_stalled_work
    return (team_supplement_dispatch.continues_current_summary(db,version,task_id,request_binding)
        or team_work_assignment.continues_current_summary(db,version,task_id,request_binding)
        or team_stalled_work.continues_current_summary(db,version,task_id,request_binding))

def _current_base(db, version, task_id, *, project):
    state, sent, failure = _origin(db, version, task_id)
    job = state['tasks'][task_id]
    if job['state'] != 'failed' or job['binding'] != sent['request']['binding']:
        raise ValueError('primary final is no longer awaiting repair')
    from .team_dispatch_summary import _saved
    if (_saved(db, version) is not None
            and not continues_current_summary(db, version, task_id, sent['request']['binding'])):
        raise ValueError('summarized primary final cannot be repaired')
    dispatch.roles._require_current(db, sent['task'])
    return _new_role_origin(db,version,sent,_base(db, version, task_id, project, state, sent, failure))


def _new_role_origin(db,version,sent,evidence,*,capture_context=True):
    from . import team_consultation as peer
    parent=peer.require_parent_origin(db,version,sent['task_id'],sent['request']['binding'])
    result=dict(evidence,protocol=rejection.ROLE_ORIGIN_V2)
    if capture_context and sent['request'].get('peer_material_wire_protocol'):
        from .peer_material_wire_projection import VERSION
        if sent['request']['peer_material_wire_protocol'] != VERSION:
            raise ValueError('unsupported role origin peer material protocol')
        result['peer_material_wire_protocol'] = VERSION
    if evidence['kind']=='assistance':result['parent_origin']=parent
    elif parent is not None:raise ValueError('primary rejection cannot claim a helper parent')
    if capture_context:
        if evidence['role'] == 'data' and evidence['kind'] == 'primary':
            from .data_reference_purposes import capture
            result['reference_purposes'] = capture(db, version, evidence['materials'],
                prior=sent['request'].get('reference_purposes'), sources=evidence['source_scope'])
        from . import team_research_context
        context=team_research_context.capture(db,evidence['project'],version)
        if context is not None:
            result['confirmed_research_context']=context
            result['instruction']+=team_research_context.INSTRUCTION
    return result


def _require_current_repair_state(db, version, evidence, state, sent):
    """Check the existing failed-step, summary, assignee and role gates."""
    from . import team_consultation as peer
    job=state['tasks'][evidence['task_id']]
    if job['state']!='failed' or job.get('binding')!=evidence['request_binding']:
        raise ValueError('role repair is no longer awaiting its original failed step')
    if evidence['kind']=='assistance':peer.require_assignee(db,version,evidence['request_id'],evidence['task_id'])
    from .team_dispatch_summary import _saved
    if (_saved(db,version) is not None
            and not continues_current_summary(db, version, evidence['task_id'], evidence['request_binding'])):
        raise ValueError('summarized role cannot be repaired')
    dispatch.roles._require_current(db,sent['task'])


def _require_frozen_origin(db,version,evidence,stage,state,sent,failure,rebuild,*,current):
    """Read the actual initial protocol; the new builder never rewrites old evidence."""
    from . import team_consultation as peer
    family=rejection.replay(db,version,stage,evidence['origin_ticket'])
    if family is None or family['origin']!=evidence:
        raise ValueError('role base has no exact frozen rejection origin')
    expected=rebuild(db,version,evidence['task_id'],evidence['project'],state,sent,failure)
    parent=peer.require_parent_origin(db,version,evidence['task_id'],evidence['request_binding'])
    if family['origin_protocol']==rejection.ROLE_ORIGIN_V2:
        expected=_new_role_origin(db,version,sent,expected,capture_context=False)
        if 'reference_purposes' in evidence:
            from .data_reference_purposes import require_snapshot
            if evidence['role'] != 'data' or evidence['kind'] != 'primary':
                raise ValueError('data reference purposes require their data primary origin')
            expected['reference_purposes'] = require_snapshot(evidence['reference_purposes'], evidence['materials'])
        if 'peer_material_wire_protocol' in evidence:
            from .peer_material_wire_projection import VERSION
            if evidence['peer_material_wire_protocol'] != VERSION or sent['request'].get('peer_material_wire_protocol') != VERSION:
                raise ValueError('role repair peer material protocol differs from its actual dispatch')
            expected['peer_material_wire_protocol'] = VERSION
        if 'confirmed_research_context' in evidence:
            from . import team_research_context
            context=evidence['confirmed_research_context']
            team_research_context.require_context(db,evidence['project'],version,context)
            expected['confirmed_research_context']=deepcopy(context)
            expected['instruction']+=team_research_context.INSTRUCTION
    elif evidence['kind']=='assistance' and (parent is None or parent['kind']!='task' or parent['task_id']!=evidence['parent_task_id']):
        raise ValueError('legacy helper base has no actual original task parent')
    # Frozen presentation remains the claim's original contract, never re-rendered.
    presentation = {'schema', 'instruction', 'method_resume'}
    if stage in ('primary', 'assistance'):
        presentation.add('action_kind')
    if ({key:value for key,value in evidence.items() if key not in presentation}
            != {key:value for key,value in expected.items() if key not in presentation}):
        raise ValueError('role repair base differs from its frozen protocol and actual source')
    if current:
        _require_current_repair_state(db, version, evidence, state, sent)
    return evidence


def require_base(db, version, evidence, *, current=True):
    from . import team_owner_work as owner, team_dispatch_summary as summary
    with owner._read_snapshot(db), summary.proof_scope(db) as scope:
        if current:
            return _require_base(db,version,evidence,current=current)
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        proofs = scope['memo']
        key = ('primary_frozen_origin', version, seal(evidence))
        if key in proofs:
            original, result = proofs[key]
            if original != evidence:
                raise ValueError('cached primary origin differs from its exact frozen evidence')
            return deepcopy(result)
        changes = db.total_changes
        result = _require_base(db,version,evidence,current=False)
        if not db.in_transaction or db.total_changes != changes:
            proofs.clear()
            raise ValueError('primary proof snapshot changed during verification')
        proofs[key] = (deepcopy(evidence), deepcopy(result))
        return deepcopy(result)


def _require_base(db, version, evidence, *, current):
    if not db.in_transaction:raise ValueError('role base proof requires an existing database snapshot')
    if evidence.get('version') != version or evidence.get('kind') != 'primary':
        raise ValueError('primary repair belongs to another task version')
    state,sent,failure=_origin(db,version,evidence['task_id'],evidence['request_binding'])
    return _require_frozen_origin(db,version,evidence,'primary',state,sent,failure,_base,current=current)


@role_receipt_boundary
def receive(db, version, task_id, *, packet, raw, producer):
    """Commit role work, accepted repair, and the existing task's result atomically."""
    with dispatch._write(db):
        evidence = packet.get('evidence', {})
        if (packet.get('stage') != 'primary' or packet.get('version') != version
                or evidence.get('task_id') != task_id or packet.get('request_binding') != evidence.get('origin_ticket')):
            raise ValueError('primary repair has no exact original task family')
        origin_ticket = evidence['origin_ticket']
        family = rejection.replay(db, version, 'primary', origin_ticket)
        if family is None or not any(item['packet'] == packet for item in family['claims']):
            raise ValueError('primary repair differs from its saved claim')
        rejection._role_repair_producer(producer, 'primary', evidence['role'],
                                        rejection.ticket(packet['project'], packet))
        history = rejection.history(db, version, 'primary', origin_ticket)
        previous = next((row['event'] for row in history if row['event']['op'] == 'result'
                         and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            rejection.receive(db, version, 'primary', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected' if previous['status'] == 'no_progress' else previous['status'], errors=previous.get('errors'))
            return dispatch.status(db, version)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('primary repair is not the outstanding claim')
        holding = isinstance(raw, dict) and raw.get('hold') is True
        resuming = rejection.is_task_continuation(evidence, raw)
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
            elif resuming:
                from .team_action_repair import apply_continuation
                applied = apply_continuation(db, version, task_id, packet=packet, raw=raw, producer=producer)
                work = None
            else:
                if not isinstance(raw, dict):
                    raise RoleContractRejected('role response must be a JSON object')
                dispatch.require_observation_basis(db, version, task_id, raw)
                from .method_validation import require_recommendation
                require_recommendation(db, version, task_id, raw)
                # A rejected parse cannot leave a partially submitted work event.
                with dispatch._write(db):
                    work = dispatch.roles.submit_repair(db, sent['task'], evidence['reply_packet'],
                        sent.get('scope_refs', []), receipt=dict(binding=packet['binding'], raw=raw, hash=seal(raw)),
                        producer=producer, origin_request_binding=evidence['request_binding'],
                        origin_producer=evidence['origin_producer'], source_scope=evidence['source_scope'],
                        issued_packet=evidence['reply_packet'],
                        basis_item='scope' if evidence['role'] == 'method' else None)
        except (RoleContractRejected, MethodEvidenceError, ValidationError) as exc:
            rejection.receive(db, version, 'primary', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected', errors=rejection.safe_primary_errors(evidence, raw, exc))
        else:
            rejection.receive(db, version, 'primary', origin_ticket, binding=packet['binding'], raw=raw, producer=producer,
                status='hold' if holding else 'accepted')
            if work is not None:
                dispatch._append(db, version, dispatch._history(db, version), dict(op='repair_success', task_id=task_id,
                    role=evidence['role'], binding=evidence['request_binding'], origin_ticket=origin_ticket,
                    repair_binding=packet['binding'], reply=raw, error=None, work_id=work['id'], producer=producer))
            elif applied is not None:
                rejection.record_application(db, version, 'primary', origin_ticket,
                    binding=packet['binding'], application=applied)
        return dispatch.status(db, version)
