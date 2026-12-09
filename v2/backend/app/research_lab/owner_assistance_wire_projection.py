"""Explicit opinions for new non-summary owner wires; originals stay local."""
from copy import deepcopy

from .planning import seal
from .owner_review_opinion_projection import (
    _atoms, _fields, _material, _summary_message, _summary_opinion,
    _capabilities, _progress, _request, _safe_errors,
)

VERSION = 'owner_assistance_opinions_v1'
STAGES = frozenset(('lead', 'coordination', 'peer_update_review', 'stalled_review', 'supplement_review'))


def _known(value, names, label):
    if not isinstance(value, dict) or set(value) - set(names):
        raise ValueError('unsupported owner assistance ' + label + ' shape')


def _directory(materials):
    return {ref: _material(ref, value) for ref, value in materials.items()}


def _identity(value):
    result = _fields(value, ('stage', 'task_id', 'work_id', 'request_id', 'request_binding', 'binding',
        'owner_work_id', 'step_binding', 'message_id', 'result_binding', 'claim_binding', 'role',
        'kind', 'case_id', 'terminal_status', 'parent_task_id'))
    if value.get('updates'):
        result['updates'] = [_fields(item, ('request_id', 'message_id')) for item in value['updates']]
    return result


def _decision(value):
    if value is None:
        return None
    _known(value, ('action', 'reason', 'focus', 'decision_use', 'refs', 'hold', 'reopen_when',
        'acknowledged_message_ids', 'accepted_work_id', 'request_id', 'role', 'question', 'impact'), 'decision')
    return _fields(value, tuple(value))


def _work(value):
    if value is None:
        return None
    _known(value, ('work_id', 'role', 'proposal', 'rendered_text', 'refs', 'seen_messages', 'source_scope', 'opinion'), 'work')
    proposal = value.get('proposal', value.get('opinion'))
    if not isinstance(proposal, dict) or not value.get('work_id'):
        raise ValueError('owner assistance work requires its structured source opinion')
    return dict(_fields(value, ('work_id', 'role', 'refs')), source_proposal_hash=seal(proposal),
        review_opinion=_summary_opinion(value['role'], proposal))


def _task(value):
    selected = ('task_id', 'role', 'kind', 'goal', 'state', 'depends_on', 'refs', 'request_binding',
        'completion_criteria', 'source_task', 'evidence_visibility', 'evidence_scope_hash', 'work_id',
        'predecessor_task_id', 'creator', 'creator_application', 'successor_spec')
    _known(value, (*selected, 'progress', 'returned', 'source_scope', 'hold_opinion'), 'task')
    result = _fields(value, tuple(k for k in selected if k not in ('creator', 'creator_application', 'successor_spec')))
    if value.get('progress'):
        result['progress'] = _progress(value['progress'])
    if value.get('hold_opinion'):
        result['hold_opinion'] = _fields(value['hold_opinion'], ('reason', 'reopen_when'))
    if value.get('returned'):
        returned = value['returned']
        _known(returned, ('work_id', 'proposal', 'limits', 'evidence_refs'), 'returned task')
        result['returned_work'] = dict(_fields(returned, ('work_id', 'evidence_refs')),
            source_rendering_hash=seal(returned.get('proposal')),
            limitations=[_fields(item, ('kind', 'text', 'refs', 'recheck')) for item in returned.get('limits', [])])
    return result


def _peer_message(value):
    if 'message' not in value:
        return _summary_message(value)
    _known(value, ('message', 'message_id', 'owner_step_binding', 'request_id', 'source_scope',
        'task_id', 'work_id', 'kind', 'producer_scope', 'producer', 'control', 'request'), 'peer message')
    return dict(_fields(value, ('message_id', 'owner_step_binding', 'request_id', 'kind')),
        message=_summary_message(value['message']))


def _peer_context(value):
    if value is None:
        return None
    result = _fields(value, ('protocol', 'request_id', 'parent_task_id', 'helper_task_id', 'question',
        'decision_use', 'failure_message_id', 'parent_state', 'parent_request_binding', 'seen_failure_message_id'))
    if value.get('parent_origin'):
        result['parent_origin'] = _identity(value['parent_origin'])
    if value.get('parent_ask'):
        parent = value['parent_ask']
        result['parent_ask'] = dict(_fields(parent, ('step_binding', 'result_binding', 'application_binding')),
            ask_role=_request(parent['ask_role']))
    if value.get('terminal'):
        terminal = value['terminal']
        result['terminal'] = _fields(terminal, ('message_id', 'claim_binding', 'result_binding', 'status'))
        if terminal.get('hold_opinion'):
            result['terminal']['hold_opinion'] = _fields(terminal['hold_opinion'], ('reason', 'reopen_when'))
        if terminal.get('safe_errors'):
            result['terminal']['safe_errors'] = _safe_errors(terminal['safe_errors'])
    return result


def _business(value, stage):
    scalar = ('stage', 'binding', 'project', 'version', 'review_version', 'question', 'minimum_delivery',
        'case_id', 'phase', 'new_work_id', 'revision_binding', 'source_binding', 'episode_binding',
        'origin_kind', 'task_kind', 'action_kind', 'task_order', 'affected_task_ids', 'origin_tool_turn',
        'origin_request_binding', 'permission', 'job_id', 'chain_id', 'round_number',
        'previous_summary_receipt', 'task_id', 'prior_work', 'supplement_ref', 'authorized_to_execute')
    local = ('instruction', 'schema', 'materials', 'source_versions', 'prepare_binding',
        'lead_request_binding', 'authorization_binding', 'dispatch_binding', 'workspace_binding')
    structured = ('requester', 'request', 'tasks', 'source', 'task', 'old_work', 'new_work',
        'selected_updates', 'reopen', 'held_decision', 'revision_decision', 'decision', 'supplement',
        'safe_errors', 'peer_context', 'peer_share_scope')
    if stage == 'stalled_review':
        local += ('legacy_debt',)  # Ledger reconciliation is local to the stalled source proof.
    _known(value, (*scalar, *local, *structured), 'business')
    if value.get('stage', stage) != stage:
        raise ValueError('owner assistance business stage mismatch')
    result = _fields(value, scalar)
    result['material_directory'] = _directory(value.get('materials', {}))
    for key in ('requester', 'source'):
        if value.get(key):
            result[key] = _identity(value[key])
    if value.get('request'):
        result['request'] = _fields(value['request'], ('kind', 'requirement', 'impact', 'related_task_ids', 'refs'))
    if 'tasks' in value:
        result['tasks'] = [_task(task) for task in value['tasks']]
    if value.get('task'):
        result['task'] = _task(value['task'])
    for key in ('old_work', 'new_work'):
        if key in value:
            result[key] = _work(value[key])
    for key in ('held_decision', 'revision_decision', 'decision'):
        if value.get(key):
            result[key] = _decision(value[key]) if isinstance(value[key], dict) else _atoms(value[key])
    if value.get('selected_updates'):
        result['selected_updates'] = [_peer_message(item) for item in value['selected_updates']]
    if value.get('reopen'):
        # Reopen sources carry full previous reviews locally; the causal identity is sufficient on wire.
        result['reopen'] = _fields(value['reopen'], ('source_binding', 'result_binding', 'claim_binding',
            'source_work_id', 'work_id', 'reason', 'phase', 'binding'))
    if value.get('supplement'):
        supplement = value['supplement']
        result['supplement'] = _fields(supplement, ('kind', 'binding', 'status', 'origin',
            'authorized_to_execute', 'execution_authorized', 'reason', 'text', 'declaration', 'refs'))
    if value.get('safe_errors'):
        result['safe_errors'] = _safe_errors(value['safe_errors'])
    if value.get('peer_context'):
        result['peer_context'] = _peer_context(value['peer_context'])
    if value.get('peer_share_scope'):
        result['peer_share_directory'] = _directory(value['peer_share_scope'].get('materials', {}))
    return result


def project(packet):
    stage = packet.get('stage_origin', {}).get('stage')
    if packet.get('owner_assistance_wire_protocol') != VERSION or stage not in STAGES:
        raise ValueError('explicit supported owner assistance wire protocol required')
    selected = ('project', 'version', 'owner_work_id', 'binding', 'question', 'minimum_delivery',
        'peer_request_protocol', 'progress_protocol', 'assignment_scope_protocol', 'task_material_protocol',
        'assignment_action_protocol', 'owner_assistance_wire_protocol', 'allow_note_changes')
    known = (*selected, 'instruction', 'schema', 'stage_origin', 'activation', 'parent_step_binding',
        'current_business_request', 'business_request_binding', 'context_binding', 'input_origins',
        'materials', 'source_versions', 'peer_messages', 'prior_progress', 'prior_requests', 'repair_context',
        'terminal_context', 'work_resume_context', 'stall_context', 'platform_capabilities',
        'confirmed_research_context', 'assignment_context', 'wire_action_schema_only')
    _known(packet, known, 'packet')
    result = _fields(packet, selected)
    result.update(instruction=packet['instruction'], schema=deepcopy(packet['schema']),
        stage_origin=_identity(packet['stage_origin']), source_owner_packet_binding=packet['binding'],
        outbound_projection_version=VERSION, material_directory=_directory(packet.get('materials', {})),
        current_business_request=_business(packet['current_business_request'], stage),
        peer_messages=[_peer_message(item) for item in packet.get('peer_messages', [])],
        prior_progress=[_progress(item) for item in packet.get('prior_progress', [])],
        prior_requests=[dict(_fields(item, ('step_binding',)), ask_role=_request(item['ask_role']))
            for item in packet.get('prior_requests', [])])
    if packet.get('platform_capabilities'):
        result['platform_capabilities'] = _capabilities(packet['platform_capabilities'])
    if packet.get('assignment_context'):
        result['assignment_context'] = dict(visible_tasks={key: _fields(item, ('role', 'kind', 'state', 'work_id', 'refs'))
            for key, item in packet['assignment_context'].get('visible_tasks', {}).items()})
    for key in ('terminal_context', 'repair_context'):
        value = packet.get(key)
        if value:
            result[key] = _fields(value, ('step_binding', 'result_binding', 'status', 'kind', 'reason'))
            if value.get('safe_errors'):
                result[key]['safe_errors'] = _safe_errors(value['safe_errors'])
            if value.get('hold_opinion'):
                result[key]['hold_opinion'] = _fields(value['hold_opinion'], ('reason', 'reopen_when'))
    if packet.get('work_resume_context'):
        value = packet['work_resume_context']
        works = []
        for fact in value.get('works', []):
            works.append(dict(_fields(fact, ('task_id', 'role', 'work_id', 'completion_binding')),
                work=_work(fact['work'])))
        result['work_resume_context'] = dict(works=works,
            purpose=_fields(value.get('purpose', {}), ('requirement', 'impact')))
    if packet.get('stall_context'):
        value = packet['stall_context']
        result['stall_context'] = dict(_fields(value, ('case_id',)),
            wait_requests=[_fields(item, ('request_id', 'role', 'question')) for item in value.get('wait_requests', [])],
            known_steps=[_fields(item, ('step_binding', 'status', 'output_kind')) for item in value.get('known_steps', [])])
    if packet.get('confirmed_research_context'):
        value = packet['confirmed_research_context']
        result['confirmed_research_context'] = dict(_fields(value, ('protocol', 'project', 'version', 'authorized_to_execute')),
            clarifications=[_fields(item, ('binding', 'question', 'answer', 'request_kind', 'request_scope', 'kind'))
                for item in value.get('clarifications', [])],
            delivery_intents=[_fields(item, ('binding', 'minimum_delivery', 'reason', 'authorized_to_execute'))
                for item in value.get('delivery_intents', [])])
    return result
