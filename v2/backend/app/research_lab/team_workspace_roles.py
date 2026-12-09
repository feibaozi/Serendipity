"""Local coordinator adapter. Prepare/verify only; the caller owns the transaction."""
import json
from copy import deepcopy
from . import specialist_advice, specialist_pilot, team_workspace as ws
from .planning import canonical, seal
from .specialist_skills import prepare_skill_messages, read_role_result
from .team_role_delta import adoption, project_result
from .team_execution_errors import RoleContractRejected, role_receipt_boundary


def trial_protocol(task):
    try:
        assignment = json.loads(task['assignment'])
    except ValueError:
        return None
    value = assignment.get('trial_binding_protocol') if isinstance(assignment, dict) else None
    if value is not None and value != specialist_pilot.TRIAL_BINDING_PROTOCOL:
        raise ValueError('unknown trial binding protocol')
    return value


def peer_protocol(task):
    from .team_consultation import require_protocol
    try:
        assignment = json.loads(task['assignment'])
    except ValueError:
        return None
    return require_protocol(assignment.get('peer_request_protocol') if isinstance(assignment, dict) else None)


def _delivery_contract(task):
    if task['item'].get('task_material_protocol'):
        from .team_work_assignment import TASK_MATERIAL_PROTOCOL
        assigned = json.loads(task['assignment'])
        if (task['item']['task_material_protocol'] != TASK_MATERIAL_PROTOCOL
                or assigned.get('task_material_protocol') != TASK_MATERIAL_PROTOCOL
                or not all(isinstance(assigned.get(key), str) and assigned[key].strip()
                           for key in ('goal', 'completion_criteria'))):
            raise ValueError('method task contract has no exact assigning owner brief')
        return dict(text=canonical(dict(goal=assigned['goal'], completion_criteria=assigned['completion_criteria'])),
                    source='lead_proposed')
    item = task['context'].get('delivery')
    sources = {'confirmed': 'user_confirmed', 'open': 'lead_proposed'}
    if not item or item['kind'] not in sources or item.get('needs_review'):
        raise ValueError('method requires a current confirmed or open delivery context item')
    return dict(text=item['text'], source=sources[item['kind']])


def _packet(db, task, methods, basis_item):
    if task['binding'] != seal({k: v for k, v in task.items() if k != 'binding'}):
        raise ValueError('changed workspace assignment')
    role = task['role']
    try:
        assigned = json.loads(task['assignment'])
    except ValueError:
        assigned = {}
    context = assigned.get('confirmed_research_context') if isinstance(assigned, dict) else None
    progress_protocol = assigned.get('progress_protocol') if isinstance(assigned,dict) else None
    brief = {k: task[k] for k in ('assignment', 'target', 'item', 'context', 'previous') if task[k]}
    # New data assignments already carry the author's bound checkpoint in the
    # brief. Its local evidence map and action receipt belong in the journal.
    if task.get('progress') and not (isinstance(assigned, dict) and 'task_note_version' in assigned):
        brief['progress'] = task['progress']
    if role == 'method':
        contract = _delivery_contract(task)
        if 'delivery' in task['context']:
            metadata = {k: v for k, v in task['context']['delivery'].items() if k != 'text'}
            brief['context'] = dict(task['context'], delivery=metadata)
            if task['target'] == 'delivery':
                brief['item'] = metadata
    data = dict(observed=None, refs=[], limits=[])
    data_binding = None
    manual_refs = []
    if task['upstream']:
        state = ws.view(db, task['project'])
        uid = task['upstream']['id']
        work, decision = state['work'][uid], state['decisions'][uid]
        brief['upstream'] = dict(task['upstream'], outcome=decision['outcome'], adopted_text=decision['text'])
        if role == 'method' and work['role'] == 'data' and decision['outcome'] == 'adopt':
            # Only the reviewed wording is adopted. Carry forward all original limitations.
            stored = work['raw']
            if isinstance(stored, dict) and stored.get('schema') == 'team_role_work_v1' and stored.get('role') == 'data':
                original = specialist_pilot.DataReply.model_validate(stored['proposal']).model_dump()
                refs = set(original['refs']).union(*(limit['refs'] for limit in original['limits']))
                if (refs != set(work['refs']) or stored.get('reply_hash') != seal(original)
                        or stored.get('reply_hash') != seal(stored.get('receipt', {}).get('raw'))):
                    raise ValueError('inconsistent upstream evidence')
                projection = ws.work_basis(work)
                expected_kind = 'finding' if projection['category'] == 'observation' else 'open'
                if (projection != adoption(stored) or decision['text'] != projection['independent_text']
                        or decision['kind'] != expected_kind):
                    raise ValueError('upstream decision differs from verified role projection')
                data = original
                data_binding = uid
    if basis_item is not None:
        item = task['item'] if basis_item == task['target'] else task['context'].get(basis_item)
        if (role != 'method' or not item or item['kind'] != 'confirmed' or not item['refs']
                or not set(item['refs']) <= task['materials'].keys()):
            raise ValueError('method basis requires a selected confirmed item and its sources')
        manual_refs = sorted(set(item['refs']))
        brief['human_confirmed_basis'] = dict(item=basis_item, refs=manual_refs)
    inputs = dict(question_version=task['binding'], question=task['question'],
                  minimum_delivery=canonical(brief), materials=task['materials'])
    if role == 'method':
        from .method_validation import task_contract
        capability = task_contract(task)
        extra = (dict(method_task_contract=capability,
                      role_design_refs=sorted(set(task['materials'])-{'_question','alignment'})) if capability else {})
        p = specialist_pilot.packet(role, dict(task=inputs, data=data, data_binding=data_binding,
            methods=list(methods), method_scope=specialist_pilot.method_scope(methods),
            delivery_contract=contract, **extra), trial_binding_protocol=trial_protocol(task), confirmed_research_context=context,
            peer_request_protocol=peer_protocol(task),progress_protocol=progress_protocol)
    elif methods:
        raise ValueError('method catalogue only applies to method assignments')
    elif role == 'data':
        p = specialist_pilot.packet(role, inputs, trial_binding_protocol=trial_protocol(task), confirmed_research_context=context,
                                   peer_request_protocol=peer_protocol(task),progress_protocol=progress_protocol)
    else:
        p = specialist_advice.prepare(role, inputs, peer_request_protocol=peer_protocol(task),progress_protocol=progress_protocol)
    return p, manual_refs


def _issued_packet(task, candidate, sent):
    """Recover one exact contract from its actual task dispatch and reserved wire."""
    assigned = json.loads(task['assignment'])
    if (sent['task'] != task or sent['role'] != task['role']
            or sent['task_id'] != assigned['task_id'] or sent['request']['task_id'] != sent['task_id']
            or sent['request']['role'] != task['role'] or sent['request']['kind'] != assigned['kind']):
        raise ValueError('issued role contract has a different actual task')
    if sent['request']['kind'] == 'assistance':
        issued = sent['peer_packet']
    elif sent['role'] == 'method':
        issued = sent['method_packet']
    else:
        marker = '\n严格按 JSON Schema 只返回一个 JSON 对象：'
        system = sent['request']['messages'][0]['content']
        if marker not in system:
            raise ValueError('issued role contract unavailable')
        instruction, encoded = system.split(marker, 1)
        schema = json.JSONDecoder().raw_decode(encoded)[0]
        visible = json.loads(sent['request']['messages'][1]['content'])
        if visible['question_version'] != task['binding'] or visible['question'] != task['question']:
            raise ValueError('issued role inputs differ from their actual task')
        issued = dict(candidate, instruction=instruction, schema=schema)
        issued['binding'] = seal({k: v for k, v in issued.items() if k != 'binding'})
    inputs = issued['inputs']['task'] if task['role'] == 'method' and issued.get('kind') != 'assistance' else issued['inputs']
    if (issued['role'] != task['role'] or inputs['question_version'] != task['binding']
            or inputs['question'] != task['question'] or inputs['materials'] != task['materials']):
        raise ValueError('issued role parser differs from its exact task inputs')
    from .specialist_skills import require_skill_request
    require_skill_request(issued, sent['request']['manifest']['skills'],
        reserved_binding=sent['request']['binding'], sent_messages=sent['request']['messages'])
    return deepcopy(issued)


def _require_current(db, task):
    up = task['upstream']
    current = ws.task(db, task['project'], task['role'], task['target'], task['materials'],
                      task['assignment'], after=up['id'] if up else None, context=task['context'])
    if current != task:
        raise ValueError('stale workspace assignment')


def prepare(db, task, selected=(), *, methods=(), basis_item=None):
    """Build a local skill request for a current team_workspace.task; no transport."""
    _require_current(db, task)
    if task['existing_work_id']:
        if task['role'] == 'method':
            _delivery_contract(task)
        return dict(state='reuse', existing_work_id=task['existing_work_id'],
                    external_allowed=False, authorized_to_execute=False)
    packet, _ = _packet(db, task, methods, basis_item)
    return dict(prepare_skill_messages(packet, selected), external_allowed=False, authorized_to_execute=False)


def submit(db, task, selected=(), *, receipt, sent_messages, methods=(), basis_item=None, issued_dispatch=None):
    """Append one pending suggestion, never a decision, authorization or public edit."""
    if task['role'] == 'method':
        _require_current(db, task)
    packet, manual_refs = _packet(db, task, methods, basis_item)
    return _submit_packet(db, task, packet, manual_refs, selected, receipt, sent_messages, basis_item,
                          issued_dispatch=issued_dispatch)


def _read_model_result(packet, raw, *, issued_packet=None):
    """Separate the proven platform parser from the role-authored response."""
    role = packet['role']
    if role in ('data','method'):
        specialist_pilot._check(packet, role, packet['binding'], issued_packet=issued_packet)
    elif issued_packet is not None:
        specialist_pilot.require_issued_packet(packet, role, packet['binding'], issued_packet)
    elif packet != specialist_advice.prepare(role, packet['inputs'], peer_request_protocol=packet.get('peer_request_protocol'),progress_protocol=packet.get('progress_protocol')):
        raise ValueError('specialist reply contract changed')
    from .method_validation import MethodEvidenceError
    try:
        return read_role_result(packet, raw, issued_packet=issued_packet)
    except (RoleContractRejected, MethodEvidenceError):
        raise
    except ValueError as error:
        raise RoleContractRejected('role response violates its issued contract') from error


def _read_peer_answer(raw):
    from .team_consultation import PeerAnswer
    try:
        return PeerAnswer.model_validate(raw).model_dump()
    except ValueError as error:
        raise RoleContractRejected('peer response violates its issued contract') from error


def _submit_packet(db, task, packet, manual_refs, selected, receipt, sent_messages, basis_item, *, issued_dispatch=None):
    """Verify and record a locally prepared packet with its original wire contract."""
    issued = _issued_packet(task, packet, issued_dispatch) if issued_dispatch is not None else None
    if issued is not None:
        packet = issued
    from .specialist_skills import require_skill_request
    require_skill_request(packet, selected, reserved_binding=receipt['binding'], sent_messages=sent_messages)
    if receipt['hash']!=seal(receipt['raw']):
        raise ValueError('role receipt differs from its reserved wire')
    result = _read_model_result(packet, receipt['raw'], issued_packet=issued)
    delta = project_result(packet, result, request_binding=receipt['binding'], reply_hash=receipt['hash'])
    refs = sorted(set(delta['basis']) | set(manual_refs))
    if not refs:
        raise RoleContractRejected('no cited evidence or explicit human-confirmed basis',
            rule='publication_evidence_required')
    projection = adoption(delta, scope_refs=manual_refs)
    raw = dict(delta, schema='team_role_work_v1', adoption=projection,
               receipt={k: receipt[k] for k in ('binding', 'raw', 'hash')},
               wire_hash=seal(sent_messages), human_basis_item=basis_item,
               human_basis_refs=manual_refs, external_allowed=False)
    return ws.submit(db, task, raw, refs=refs, proposal=projection['independent_text'])


def submit_peer(db, task, packet, selected, *, receipt, sent_messages, issued_dispatch):
    from .team_consultation import PeerAnswer

    _require_current(db, task)
    issued = _issued_packet(task, packet, issued_dispatch)
    specialist_pilot.require_issued_packet(packet, task['role'], packet['binding'], issued)
    from .specialist_skills import require_skill_request
    require_skill_request(packet, selected, reserved_binding=receipt['binding'], sent_messages=sent_messages)
    if receipt['hash'] != seal(receipt['raw']):
        raise ValueError('peer reply does not match its dispatched request')
    from .team_consultation import require_issued_reply
    require_issued_reply(issued['schema'], receipt['raw'])
    answer = _read_peer_answer(receipt['raw'])
    if set(answer['refs']) - task['materials'].keys():
        raise RoleContractRejected('peer reply cites outside its task scope')
    raw = dict(schema='team_peer_work_v1', role=task['role'], question_version=task['binding'],
               request_binding=receipt['binding'], reply_hash=seal(receipt['raw']),
               receipt=dict(receipt), proposal=answer, wire_hash=seal(sent_messages),
               external_allowed=False, authorized_to_execute=False)
    # Work references describe the input scope; answer.refs alone are the cited evidence.
    return ws.submit(db, task, raw, refs=sorted(task['materials']), proposal=answer['finding'])


@role_receipt_boundary
def submit_repair(db, task, packet, manual_refs, *, receipt, producer, origin_request_binding,
                  origin_producer, source_scope, issued_packet, basis_item=None):
    """Parse the original role contract while recording the actual new producing wire."""
    _require_current(db, task)
    valid_producer = isinstance(producer, dict) and producer.get('slot') == 'repair_' + task['role']
    valid_method_sdk = task['role'] == 'method' and isinstance(producer, dict) \
        and producer.get('slot') == 'repair_method_sdk'
    if (receipt['hash'] != seal(receipt['raw']) or set(producer) != {'slot', 'ticket', 'wire_hash'}
            or not valid_producer and not valid_method_sdk):
        raise ValueError('invalid primary repair producer')
    inputs = packet['inputs']['task'] if task['role'] == 'method' else packet['inputs']
    expected_materials = dict(task['materials'], **{ref: source['value'] for ref, source in source_scope.items()})
    if inputs['question_version'] != task['binding'] or inputs['materials'] != expected_materials:
        raise ValueError('repaired role parser differs from its original task and consumed sources')
    result = _read_model_result(packet, receipt['raw'], issued_packet=issued_packet)
    delta = project_result(packet, result, request_binding=receipt['binding'], reply_hash=receipt['hash'])
    refs = sorted(set(delta['basis']) | set(manual_refs))
    if not refs:
        raise RoleContractRejected('primary repair requires cited evidence or explicit human-confirmed basis',
            rule='publication_evidence_required')
    projection = adoption(delta, scope_refs=manual_refs)
    raw = dict(delta, schema='team_role_work_v1', adoption=projection, receipt=dict(receipt),
        producer=producer, wire_hash=producer['wire_hash'], repair_binding=receipt['binding'],
        origin_request_binding=origin_request_binding, human_basis_item=basis_item,
        human_basis_refs=manual_refs, origin_producer=origin_producer, external_allowed=False)
    return ws.submit(db, task, raw, refs=refs, proposal=projection['independent_text'], source_scope=source_scope)


@role_receipt_boundary
def submit_peer_repair(db, task, packet, *, receipt, producer, origin_request_binding, origin_producer, source_scope, issued_packet):
    from .team_consultation import PeerAnswer

    _require_current(db, task)
    specialist_pilot.require_issued_packet(packet, task['role'], packet['binding'], issued_packet)
    if (receipt['hash'] != seal(receipt['raw']) or set(producer) != {'slot', 'ticket', 'wire_hash'}
            or producer['slot'] != 'repair_' + task['role']):
        raise ValueError('peer repair parser or producing wire differs from its actual claim')
    from .team_consultation import require_issued_reply
    require_issued_reply(issued_packet['schema'], receipt['raw'])
    answer = _read_peer_answer(receipt['raw'])
    expected_materials = dict(task['materials'], **{ref: source['value'] for ref, source in source_scope.items()})
    if (packet['inputs']['question_version'] != task['binding'] or packet['inputs']['materials'] != expected_materials
):
        raise ValueError('peer repair parser differs from its original material scope')
    if set(answer['refs']) - expected_materials.keys():
        raise RoleContractRejected('peer repair cites outside its original material scope')
    raw = dict(schema='team_peer_work_v1', role=task['role'], question_version=task['binding'],
        request_binding=receipt['binding'], reply_hash=receipt['hash'], receipt=dict(receipt), proposal=answer,
        wire_hash=producer['wire_hash'], producer=producer, source_binding=packet['binding'],
        repair_binding=receipt['binding'], origin_request_binding=origin_request_binding,
        origin_producer=origin_producer, external_allowed=False, authorized_to_execute=False)
    return ws.submit(db, task, raw, refs=sorted(expected_materials), proposal=answer['finding'], source_scope=source_scope)


@role_receipt_boundary
def submit_tool(db, task, packet, manual_refs, *, receipt, producer, issued_packet, basis_item=None):
    """Parse a proven tool wire while preserving the original workspace assignment."""
    from .team_consultation import PeerAnswer

    _require_current(db, task)
    if isinstance(producer, dict) and producer.get('slot') == 'method_harness':
        from .method_harness_transport import require_producer
        require_producer(producer)
        if task['role'] != 'method' or receipt['hash'] != seal(receipt['raw']):
            raise ValueError('invalid method SDK producer receipt')
    elif (set(producer) != {'slot', 'ticket', 'wire_hash', 'tool_turn', 'source_scope'}
            or producer['slot'] != 'tool_' + task['role'] or type(producer['tool_turn']) is not int
            or producer['tool_turn'] < 0 or receipt['hash'] != seal(receipt['raw'])):
        raise ValueError('invalid tool producer receipt')
    scope = producer['source_scope']
    inputs = packet['inputs']['task'] if task['role'] == 'method' and packet.get('kind') != 'assistance' else packet['inputs']
    expected_materials = dict(task['materials'], **{ref: value['value'] for ref, value in scope.items()})
    if (inputs['question_version'] != task['binding'] or inputs['materials'] != expected_materials
            or packet['role'] != task['role']):
        raise ValueError('tool reply parser differs from the original task and consumed sources')
    if packet.get('kind') == 'assistance':
        specialist_pilot.require_issued_packet(packet, task['role'], packet['binding'], issued_packet)
        from .team_consultation import require_issued_reply
        require_issued_reply(issued_packet['schema'], receipt['raw'])
        answer = _read_peer_answer(receipt['raw'])
        if set(answer['refs']) - expected_materials.keys():
            raise RoleContractRejected('tool peer reply cites outside its actual scope')
        raw = dict(schema='team_peer_work_v1', role=task['role'], question_version=task['binding'],
                   request_binding=receipt['binding'], reply_hash=receipt['hash'], receipt=dict(receipt),
                   proposal=answer, wire_hash=producer['wire_hash'], producer=producer,
                   external_allowed=False, authorized_to_execute=False)
        return ws.submit(db, task, raw, refs=sorted(expected_materials), proposal=answer['finding'], source_scope=scope)
    result = _read_model_result(packet, receipt['raw'], issued_packet=issued_packet)
    delta = project_result(packet, result, request_binding=receipt['binding'], reply_hash=receipt['hash'])
    refs = sorted(set(delta['basis']) | set(manual_refs))
    if not refs:
        raise RoleContractRejected('tool role reply requires cited evidence or explicit human-confirmed basis',
            rule='publication_evidence_required')
    projection = adoption(delta, scope_refs=manual_refs)
    raw = dict(delta, schema='team_role_work_v1', adoption=projection, receipt=dict(receipt),
               wire_hash=producer['wire_hash'], producer=producer, human_basis_item=basis_item,
               human_basis_refs=manual_refs, external_allowed=False)
    return ws.submit(db, task, raw, refs=refs, proposal=projection['independent_text'], source_scope=scope)
