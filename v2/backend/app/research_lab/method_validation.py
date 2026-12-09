"""Verify a method recommendation against the original task's executed trial."""
import json

from .planning import seal


METHOD_TASK_PROTOCOL = 'method_task_contract_v1'


def method_task_contract(delivery, materials):
    """Declare task capability from the owner's actual authorized contract."""
    from app.api.research_metadata_jobs import has_method_validation_policy
    if delivery not in ('candidate', 'validated_method') or not has_method_validation_policy(materials):
        raise ValueError('method task capability requires its owner delivery and policy')
    return dict(protocol=METHOD_TASK_PROTOCOL, method_delivery=delivery, design_allowed=True,
                formal_execution_authorized=False)


def require_contract(value):
    if (not isinstance(value, dict) or set(value)!={'protocol','method_delivery','design_allowed','formal_execution_authorized'}
            or value['protocol']!=METHOD_TASK_PROTOCOL or value['method_delivery'] not in ('candidate','validated_method')
            or value['design_allowed'] is not True or value['formal_execution_authorized'] is not False):
        raise ValueError('invalid platform method task contract')
    return dict(value)


def task_contract(task):
    """Read the frozen declaration; it never derives capability from selected refs."""
    assigned = json.loads(task['assignment'])
    if 'method_task_contract' not in assigned:
        return None  # Historical frozen task, not an alternate new runtime.
    value = require_contract(assigned['method_task_contract'])
    original = assigned.get('assignment')
    while isinstance(original, str):
        original = json.loads(original)
        if isinstance(original, dict) and 'original' in original:
            original = original['original']
        else:
            break
    if (task['role']!='method' or not isinstance(original, dict)
            or original.get('method_delivery')!=value['method_delivery']):
        raise ValueError('method task contract differs from its assigning owner delivery')
    return value


def owner_task_contract(db, version, task_id):
    """Resolve the method delivery from its actual publishing owner."""
    from . import team_dispatch as dispatch, team_work_assignment as assignment, team_owner_work as owner
    state = dispatch.status(db, version)
    job = state['tasks'][task_id]
    if job['role']!='method' or job['kind']!='primary':
        return None
    if job.get('predecessor_task_id') is not None:
        actual=dispatch.require_successor(db,version,task_id)['event']
        return method_task_contract(actual['decision']['new_task']['method_delivery'],actual['input_scope']['materials'])
    if job.get('owner_assignment'):
        actual = assignment.require_task(db, version, task_id, job['owner_assignment'])
        spec, = [item for item in actual['row']['event']['decision']['tasks'] if item['task_ref']==job['task_ref']]
        return method_task_contract(spec['method_delivery'], actual['scope']['materials'])
    if state['primary_publication'] is not None:
        publication = dispatch.require_primary_origin(db, version, task_id)
        event = publication['event']
        known = owner.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        scope = owner.require_input_scope(db, version, known['packet'])
        receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        spec, = [item for item in receipt['value']['assignments'] if item['task_ref']==job['task_ref']]
        if spec.get('method_delivery') is not None:
            return method_task_contract(spec['method_delivery'], scope['materials'])
    return None


class MethodEvidenceError(ValueError):
    def __init__(self, path, rule):
        self.path, self.rule = path, rule
        super().__init__(rule)


def require_recommendation(db, version, task_id, reply):
    from . import team_dispatch as dispatch
    from .specialist_pilot import ResearchDesign, MethodValidation, MethodBlocked
    from app.api import research_team_tools as tools
    from app.api.research_metadata_jobs import has_method_validation_policy

    sent = dispatch._sent(dispatch._history(db, version), task_id)
    if sent['role'] != 'method' or sent['request']['kind'] != 'primary':
        return
    materials = sent['task']['materials']
    contract = task_contract(sent['task'])
    if contract is None and not has_method_validation_policy(materials):
        return
    assignment = json.loads(json.loads(sent['task']['assignment'])['assignment']) if contract is None else {}
    delivery = contract['method_delivery'] if contract else assignment.get('method_delivery')
    if delivery not in ('candidate', 'validated_method'):
        raise MethodEvidenceError(['method_delivery'], 'task_definition')
    if delivery == 'candidate' and reply.get('validation') is None:
        return
    sources = tools.consumed_sources(db, version, task_id, sent['request']['binding'])
    visible = set(materials) | set(sources)
    if reply.get('disposition') != 'design':
        if reply.get('method_blocked') is None:
            raise MethodEvidenceError(['method_blocked'], 'method_attempts_required')
        blocked = MethodBlocked.model_validate(reply.get('method_blocked'))
        if reply.get('validation') is not None or not all(value.strip() for value in blocked.approaches):
            raise MethodEvidenceError(['method_blocked', 'approaches'], 'schema_validation')
        if (len(set(blocked.evidence_refs)) != len(blocked.evidence_refs)
                or set(blocked.evidence_refs) - visible):
            raise MethodEvidenceError(['method_blocked', 'evidence_refs'], 'material_references')
        tool_refs = [ref for ref in blocked.evidence_refs if ref not in materials]
        if not tool_refs:
            raise MethodEvidenceError(['method_blocked', 'evidence_refs'], 'method_attempts_required')
        for index, ref in enumerate(blocked.evidence_refs):
            if ref in materials:
                continue
            try:
                source = tools.validate_source(db, version, ref)
            except (ValueError, KeyError, TypeError) as error:
                raise MethodEvidenceError(['method_blocked', 'evidence_refs', index], 'material_references') from error
            if source['task_id'] != task_id or source['evidence_kind'] not in (
                    'synthetic_prototype', 'capability_diagnostic'):
                raise MethodEvidenceError(['method_blocked', 'evidence_refs', index], 'material_references')
        return
    if reply.get('method_blocked') is not None:
        raise MethodEvidenceError(['method_blocked'], 'schema_validation')
    if reply.get('validation') is None:
        raise MethodEvidenceError(['validation'], 'method_trial_required')
    validation = MethodValidation.model_validate(reply['validation'])
    design = ResearchDesign.model_validate(reply.get('research_design')).model_dump()
    if seal(design) != validation.method_version:
        raise MethodEvidenceError(['validation', 'method_version'], 'method_version_mismatch')
    if validation.trial_ref not in visible:
        raise MethodEvidenceError(['validation', 'trial_ref'], 'material_references')
    source = tools.validate_source(db, version, validation.trial_ref)
    history = tools.consumed_history(db, version, task_id, source['request_binding'], source['turn'])
    trial = history[-1]
    intent, result = trial['request']['intent'], trial['result']
    if (source['task_id'] != task_id or trial['ref'] != validation.trial_ref
            or intent.get('method_design') != design or result.get('operation') != 'prototype_run'
            or result.get('status') != 'matched' or result.get('actual_output') is None
            or not result.get('execution')):
        raise MethodEvidenceError(['validation', 'trial_ref'], 'method_trial_not_matched')
