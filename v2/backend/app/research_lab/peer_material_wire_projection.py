"""New role wires carry source-bound peer/dependency opinions, not full replies."""
from copy import deepcopy
import json

from .planning import canonical, seal
from .owner_review_opinion_projection import _fields, _atoms, _summary_message, _summary_opinion, _progress

VERSION = 'peer_material_opinions_v1'
REPAIR_MATERIALS_REF = 'repair_materials_reference_v1'


def _peer(reply):
    return dict(opinion=_summary_opinion('peer', reply), evidence_refs=_atoms(reply.get('refs', [])),
        source_reply_hash=seal(reply), full_submission_included=False)


def materials(values):
    result = deepcopy(values)
    for ref, value in values.items():
        if ref.startswith('peer:'):
            reply = json.loads(value) if isinstance(value, str) else value
            result[ref] = canonical(_peer(reply))
    return result


def _message(value):
    if 'reply' in value or 'op' in value:
        return _summary_message(value)
    if 'status' in value and 'finding' in value:
        return _peer(value)
    raise ValueError('unsupported role peer message shape')


def _dependency(task_id, value):
    if value.get('opinion_scope') and 'reply' not in value:
        # The method dependency projector already selected this same frozen source.
        allowed = {'role', 'kind', 'source_task_id', 'source_work_id', 'status', 'opinion_scope',
            'full_submission_included', 'evidence_refs', 'material_content_hashes', 'opinion'}
        if set(value) - allowed or value.get('full_submission_included') is not False:
            raise ValueError('invalid projected method dependency opinion')
        opinion = value.get('opinion')
        if isinstance(opinion, dict) and 'data_batch_facts' in opinion:
            from .team_task_data_facts import review_batches, FACT_BASIS
            if (value.get('source_task_id') != task_id or not value.get('source_work_id')
                    or value.get('role') != 'data' or value.get('kind') != 'primary'
                    or opinion.get('data_fact_basis') != FACT_BASIS):
                raise ValueError('invalid projected batch dependency identity')
            facts = review_batches(opinion['data_batch_facts'])
            if any(item['task_id'] != task_id for item in facts):
                raise ValueError('batch facts belong to another task')
        return deepcopy(value)
    allowed = {'role', 'kind', 'state', 'work_id', 'reply', 'task_id', 'request_binding', 'binding', 'data_tool_counts', 'data_batch_facts'}
    if set(value) - allowed:
        raise ValueError('unsupported role dependency shape')
    result = dict(source_task_id=task_id, **_fields(value, ('role', 'kind', 'state', 'work_id')),
        full_submission_included=False, opinion_scope='selected_role_opinion')
    reply = value.get('reply')
    if 'data_tool_counts' in value:
        from .team_task_data_facts import review_counts
        if value['role'] != 'data' or value['kind'] != 'primary' or reply is None or not value.get('work_id'):
            raise ValueError('dependency counts require a submitted data assignment')
        result['data_tool_counts'] = review_counts(value['data_tool_counts'])
    if 'data_batch_facts' in value:
        from .team_task_data_facts import review_batches
        if value['role'] != 'data' or value['kind'] != 'primary' or reply is None or not value.get('work_id'):
            raise ValueError('batch facts require a submitted data assignment')
        result['data_batch_facts'] = review_batches(value['data_batch_facts'])
        from .team_task_data_facts import FACT_BASIS
        result['data_fact_basis'] = FACT_BASIS
        if any(item['task_id'] != task_id for item in result['data_batch_facts']):
            raise ValueError('batch facts belong to another task')
    if reply is not None:
        if not value.get('work_id'):
            raise ValueError('returned dependency requires its actual work identity')
        result.update(opinion=_summary_opinion(value['role'], reply), source_reply_hash=seal(reply),
            evidence_refs=_atoms(reply.get('refs', [])))
    return result


def _prior(value, role):
    reply = value.get('proposal', value.get('opinion'))
    if not isinstance(reply, dict) or not value.get('work_id'):
        raise ValueError('role revision requires its structured prior work')
    return dict(_fields(value, ('work_id', 'role', 'refs')), source_reply_hash=seal(reply),
        opinion=_summary_opinion(value.get('role', role), reply))


def assignment(value, role):
    """Project each declared assignment container; unknown containers cannot pass."""
    scalar = ('task_id', 'goal', 'completion_criteria', 'progress_protocol', 'trial_binding_protocol',
        'peer_request_protocol', 'task_material_protocol', 'platform_context_refs', 'authorized_material_refs',
        'material_access', 'scope_application', 'input_scope_fingerprint', 'predecessor_task_id',
        'creator_application', 'kind', 'request_id', 'parent_task_id', 'progress_binding', 'wake_binding',
        'boundary', 'method_delivery')
    structured = ('assignment', 'pending_team_replies', 'peer_messages', 'peer_replies', 'peer_requests',
        'peer_revision', 'supplement_revision', 'progress', 'wake_receipt', 'coordination_decisions',
        'team_tasks', 'parent_origin', 'successor_spec', 'method_task_contract', 'confirmed_research_context',
        'dependency_bindings', 'assignment_scope_protocol', 'task_note_version', 'data_tool_counts','task_inbox_v1',
        'allow_note_changes', 'data_batch_facts', 'data_fact_basis')
    if not isinstance(value, dict) or set(value) - set((*scalar, *structured)):
        raise ValueError('unsupported role assignment container')
    result = _fields(value, scalar)
    if 'task_inbox_v1' in value:
        items=value['task_inbox_v1']
        if (not isinstance(items,dict) or not items
                or any(len(key)!=64 or any(ch not in '0123456789abcdef' for ch in key)
                       or state not in ('unread','read','handled') for key,state in items.items())):
            raise ValueError('invalid author task inbox')
        result['task_inbox_v1']=dict(items)
    if 'task_note_version' in value and value['task_note_version'] != value.get('progress_binding'):
        raise ValueError('invalid author task note version')
    if 'allow_note_changes' in value:
        if value['allow_note_changes'] is not True or not value.get('task_note_version') or not value.get('progress'):
            raise ValueError('partial note requires a frozen author version')
        result['allow_note_changes'] = True
    if 'data_tool_counts' in value:
        counts = value.get('data_tool_counts')
        if role != 'data' or 'task_note_version' not in value:
            raise ValueError('invalid data task facts')
        from .team_task_data_facts import review_counts
        result['data_tool_counts'] = review_counts(counts)
    if 'assignment_scope_protocol' in value:
        result['assignment_scope_protocol'] = _atoms(value['assignment_scope_protocol'])
    if 'data_batch_facts' in value:
        from .team_task_data_facts import review_batches
        if role != 'data' or 'task_note_version' not in value:
            raise ValueError('invalid author batch facts')
        result['data_batch_facts'] = review_batches(value['data_batch_facts'])
        if value.get('task_id') and any(item['task_id'] != value['task_id'] for item in result['data_batch_facts']):
            raise ValueError('batch facts belong to another task')
        from .team_task_data_facts import FACT_BASIS
        if 'data_fact_basis' in value and value['data_fact_basis'] != FACT_BASIS:
            raise ValueError('invalid data fact basis')
        result['data_fact_basis'] = FACT_BASIS
    if 'assignment' in value:
        result['assignment'] = _envelope(value['assignment'], role)
    if 'pending_team_replies' in value:
        result['pending_team_replies'] = {key: _dependency(key, item) for key, item in value['pending_team_replies'].items()}
    if 'peer_messages' in value:
        result['peer_messages'] = {key: [_message(item) for item in items] for key, items in value['peer_messages'].items()}
    if 'peer_replies' in value:
        result['peer_replies'] = {key: _message(item) for key, item in value['peer_replies'].items()}
    if 'peer_requests' in value:
        requests = value['peer_requests']
        if isinstance(requests, dict):
            from .owner_review_opinion_projection import _request
            result['peer_requests'] = {key: _request(item.get('request', item)) for key, item in requests.items()}
        else:
            result['peer_requests'] = _atoms(requests)
    if value.get('progress'):
        result['progress'] = _progress(value['progress'])
    if value.get('team_tasks'):
        result['team_tasks'] = [_fields(item, ('task_id', 'role', 'goal', 'state')) for item in value['team_tasks']]
    for key in ('peer_revision', 'supplement_revision'):
        revision = value.get(key)
        if revision:
            result[key] = _fields(revision, ('binding', 'focus', 'decision_use', 'reason', 'refs',
                'task_id', 'work_id', 'permission', 'previous_summary_receipt', 'supplement_ref', 'prior_work'))
            if revision.get('prior_submission'):
                result[key]['prior_opinion'] = _prior(revision['prior_submission'], role)
            if revision.get('decision'):
                result[key]['decision'] = _fields(revision['decision'], ('action', 'reason', 'focus', 'decision_use', 'refs'))
    # Identity and current typed task capabilities contain no role reply; select their public fields.
    if value.get('parent_origin'):
        parent = value['parent_origin']
        result['parent_origin'] = _fields(parent, ('kind', 'task_id', 'parent_binding', 'owner_work_id', 'step_binding'))
        if parent.get('stage_origin'):
            result['parent_origin']['stage_origin'] = _fields(parent['stage_origin'], ('stage', 'request_binding', 'case_id'))
    if value.get('successor_spec'):
        result['successor_spec'] = _fields(value['successor_spec'], ('goal', 'completion_criteria', 'method_delivery', 'refs'))
    if value.get('coordination_decisions'):
        result['coordination_decisions'] = [_fields(item, ('case_id', 'binding', 'request_binding', 'reason',
            'impact', 'task_id', 'state', 'source_task_id', 'decision_use')) for item in value['coordination_decisions']]
    if value.get('wake_receipt'):
        result['wake_receipt'] = _fields(value['wake_receipt'], ('kind', 'binding', 'reason', 'task_id', 'request_id', 'message_id'))
    if value.get('dependency_bindings'):
        result['dependency_bindings'] = {key: _fields(item, ('task_id', 'request_binding', 'work_id', 'binding', 'state'))
            for key, item in value['dependency_bindings'].items()}
    if value.get('method_task_contract'):
        from .method_validation import require_contract
        result['method_task_contract'] = require_contract(value['method_task_contract'])
    if value.get('confirmed_research_context'):
        result['confirmed_research_context'] = confirmed_context(value['confirmed_research_context'])
    return result


def confirmed_context(value):
    return dict(_fields(value, ('protocol', 'project', 'version', 'authorized_to_execute')),
        clarifications=[_fields(item, ('binding', 'question', 'answer', 'request_kind', 'request_scope', 'kind'))
            for item in value.get('clarifications', [])],
        delivery_intents=[_fields(item, ('binding', 'minimum_delivery', 'reason', 'authorized_to_execute'))
            for item in value.get('delivery_intents', [])])


def _envelope(value, role):
    if not isinstance(value, str):
        raise ValueError('role assignment envelope must be text')
    try:
        parsed = json.loads(value)
    except ValueError:
        return _atoms(value)
    if not isinstance(parsed, dict):
        raise ValueError('role assignment envelope must be an object')
    if 'approach' in parsed or 'decision_use' in parsed:
        from .team_stalled_review import MethodSuccessorTask,SuccessorTask
        chosen={key:value for key,value in parsed.items() if key!='reason'}
        model=MethodSuccessorTask if 'method_delivery' in chosen else SuccessorTask
        model.model_validate(chosen)
        return canonical(_fields(parsed,('role','goal','completion_criteria','refs','depends_on','approach','decision_use','method_delivery','reason')))
    if ('assignment' in parsed or 'peer_request' in parsed) and set(parsed) <= {'assignment', 'peer_request', 'context', 'scope', 'delivery', 'item', 'target', 'progress', 'previous', 'upstream', 'human_confirmed_basis'}:
        result = {}
        if 'assignment' in parsed:
            result['assignment'] = _envelope(parsed['assignment'], role)
        if parsed.get('peer_request'):
            from .owner_review_opinion_projection import _request
            result['peer_request'] = _request(parsed['peer_request'])
        if parsed.get('context'):
            result['context'] = {key: _fields(item, ('kind', 'refs', 'scope_refs', 'needs_review'))
                for key, item in parsed['context'].items()}
        for key in ('scope', 'delivery'):
            if parsed.get(key):
                result[key] = _atoms(parsed[key])
        if parsed.get('item'):
            result['item'] = _fields(parsed['item'], ('kind', 'refs', 'scope_refs', 'task_material_protocol'))
            if parsed['item'].get('text'):
                result['item']['task_brief'] = _envelope(parsed['item']['text'], role)
        if 'target' in parsed:
            result['target'] = _atoms(parsed['target'])
        if parsed.get('progress'):
            progress = parsed['progress']
            result['progress'] = dict(_fields(progress, ('binding', 'task_id', 'request_binding', 'role', 'target')),
                current_progress=_progress(progress.get('progress', progress)))
        for key in ('previous', 'upstream'):
            if parsed.get(key):
                prior = parsed[key]
                result[key] = dict(_fields(prior, ('id', 'work_id', 'role', 'status', 'outcome', 'refs')),
                    source_value_hash=seal(prior))
        if parsed.get('human_confirmed_basis'):
            result['human_confirmed_basis'] = _fields(parsed['human_confirmed_basis'], ('item', 'refs'))
        return canonical(result)
    return canonical(assignment(parsed, role))


def inputs(value, *, role, source_inputs=None):
    allowed = {'task', 'question_version', 'question', 'minimum_delivery', 'materials', 'pending_data',
        'data', 'data_binding', 'methods', 'method_scope', 'delivery_contract', 'role_design_refs',
        'intraday_recipe_review', 'method_task_contract', 'catalogue_is_admission', 'confirmed_research_context',
        'dependency_opinions', 'projection_version', 'peer_material_wire_protocol'}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError('unsupported role input container')
    result = deepcopy(value)
    task = result.get('task', result)
    if 'task' in result and (not isinstance(task, dict) or set(task) - {'question_version', 'question', 'minimum_delivery', 'materials'}):
        raise ValueError('unsupported role task input container')
    if 'materials' in task:
        task['materials'] = materials(task['materials'])
    if 'minimum_delivery' in task and task['minimum_delivery'] is not None:
        task['minimum_delivery'] = _envelope(task['minimum_delivery'], role)
    if 'pending_data' in result:
        result['pending_data'] = {key: _dependency(key, item) for key, item in result['pending_data'].items()}
    if result.get('data') is not None:
        data = result.pop('data')
        # The task builder uses this exact unbound value before any data work
        # is adopted. It is absence of an opinion, not a DataReply or finding.
        origin = source_inputs if source_inputs is not None else value
        if source_inputs is not None and origin.get('data') != data:
            raise ValueError('method data differs from its frozen source packet')
        if (role == 'method' and 'data_binding' in origin and origin['data_binding'] is None
                and data == dict(observed=None, refs=[], limits=[])):
            result['data_opinion'] = None
        else:
            result['data_opinion'] = dict(opinion=_summary_opinion('data', data),
                evidence_refs=_atoms(data.get('refs', [])), source_reply_hash=seal(data))
    if result.get('confirmed_research_context'):
        result['confirmed_research_context'] = confirmed_context(result['confirmed_research_context'])
    result['peer_material_wire_protocol'] = VERSION
    return result


def has_shared_repair_materials(evidence):
    """Only complete, identical material maps may share a pointer in a new claim."""
    if evidence.get('peer_material_wire_protocol') != VERSION:
        return False
    role_inputs = evidence['reply_packet']['inputs']
    if not isinstance(role_inputs, dict) or ('task' in role_inputs and 'materials' in role_inputs):
        return False
    task_inputs = role_inputs.get('task', role_inputs)
    role_materials = task_inputs.get('materials') if isinstance(task_inputs, dict) else None
    if not isinstance(role_materials, dict) or not role_materials:
        return False
    evidence_materials = evidence['materials']
    for ref in role_materials.keys() & evidence_materials.keys():
        if canonical(role_materials[ref]) != canonical(evidence_materials[ref]):
            raise ValueError('repair material differs from its bound evidence')
    return role_materials.keys() == evidence_materials.keys()


def repair_messages(packet):
    evidence = packet['evidence']
    if evidence.get('peer_material_wire_protocol') != VERSION or packet.get('stage') not in ('primary', 'assistance', 'task_action'):
        raise ValueError('explicit current peer material repair wire protocol required')
    if set(packet) - {'project', 'version', 'stage', 'request_binding', 'rejection_binding', 'parent_claim_binding',
            'attempt', 'base_binding', 'binding', 'evidence', 'instruction', 'schema', 'safe_errors', 'method_trial_context',
            'repair_materials_protocol'}:
        raise ValueError('unsupported role repair packet container')
    if set(evidence) - {'project', 'version', 'task_id', 'role', 'kind', 'origin_ticket', 'request_binding',
            'question', 'origin_producer', 'source_scope', 'materials', 'source_versions', 'reply_packet',
            'schema', 'instruction', 'outbound_protocol', 'protocol', 'parent_origin', 'request_id', 'parent_task_id',
            'repair_of_failure', 'action_kind', 'existing_peer_requests', 'existing_team_tasks', 'method_resume',
            'confirmed_research_context', 'peer_material_wire_protocol', 'reference_purposes'}:
        raise ValueError('unsupported role repair evidence container')
    role = evidence['role']
    body = _fields(packet, ('project', 'version', 'stage', 'request_binding', 'rejection_binding',
        'parent_claim_binding', 'attempt', 'base_binding', 'binding', 'repair_materials_protocol'))
    view = _fields(evidence, ('project', 'version', 'task_id', 'role', 'kind', 'origin_ticket',
        'request_binding', 'question', 'request_id', 'parent_task_id', 'repair_of_failure',
        'action_kind', 'existing_peer_requests', 'method_resume', 'peer_material_wire_protocol'))
    view['materials'] = materials(evidence['materials'])
    view['role_inputs'] = inputs(evidence['reply_packet']['inputs'], role=role)
    purpose_instruction = ''
    if 'reference_purposes' in evidence:
        from .data_reference_purposes import require_snapshot, INSTRUCTION
        view['reference_purposes'] = require_snapshot(evidence['reference_purposes'], evidence['materials'])
        purpose_instruction = INSTRUCTION
    if 'repair_materials_protocol' in packet:
        if packet['repair_materials_protocol'] != REPAIR_MATERIALS_REF or not has_shared_repair_materials(evidence):
            raise ValueError('repair material reference has no exact shared evidence')
        role_inputs = view['role_inputs']
        task_inputs = role_inputs.get('task', role_inputs)
        if canonical(task_inputs['materials']) != canonical(view['materials']):
            raise ValueError('projected repair materials differ from shared evidence')
        del task_inputs['materials']
        task_inputs['materials_ref'] = dict(source='evidence.materials', sha256=seal(view['materials']))
    view['reply_schema'] = deepcopy(evidence['reply_packet']['schema'])
    if evidence.get('confirmed_research_context'):
        view['confirmed_research_context'] = confirmed_context(evidence['confirmed_research_context'])
    if evidence.get('existing_team_tasks'):
        view['existing_team_tasks'] = [_fields(item, ('task_id', 'role', 'state')) for item in evidence['existing_team_tasks']]
    body['evidence'] = view
    from .owner_review_opinion_projection import _safe_errors
    body['safe_errors'] = _safe_errors(packet.get('safe_errors'))
    if packet.get('method_trial_context'):
        from .specialist_pilot import ResearchDesign
        context = packet['method_trial_context']
        body['method_trial_context'] = dict(_fields(context, ('protocol', 'task_id', 'request_binding', 'source_tool_turn')),
            tested_trials=[dict(_fields(item, ('trial_ref', 'method_version')),
                method_design=ResearchDesign.model_validate(item['method_design']).model_dump()) for item in context['tested_trials']])
    body['outbound_projection_version'] = VERSION
    return [dict(role='system', content=packet['instruction'] + purpose_instruction + '\nJSON Schema: ' + canonical(packet['schema'])),
        dict(role='user', content=canonical(body))]
