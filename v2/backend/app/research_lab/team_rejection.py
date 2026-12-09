"""Local rejection originals and safe, one-ticket repair claims in the existing journal."""
from copy import deepcopy
import json
import re
from typing import Literal

from pydantic import Field

from . import specialist_rounds, team_dispatch
from .planning import Contract, canonical, seal
from .team_execution_errors import RoleContractRejected


RULES = {'repeated_tool_intent', 'provider_format_rejection', 'schema_validation', 'task_coverage', 'task_identity', 'role_identity', 'work_identity',
         'delivery_identity', 'contract_rule', 'material_references', 'task_definition', 'dependency_contract',
         'task_not_editable', 'dependency_cycle', 'material_scope', 'observation_basis',
         'challenge_citation', 'delivery_requires_supporting_work', 'method_trial_required',
         'method_version_mismatch', 'method_trial_not_matched', 'method_attempts_required',
         'design_disposition_required', 'publication_evidence_required'}


class Hold(Contract):
    hold: Literal[True]
    reason: str = Field(min_length=1, pattern=r'\S')
    reopen_when: str = Field(min_length=1, pattern=r'\S')


def schema_fields(schema):
    fields = set()
    if isinstance(schema, dict):
        fields.update(schema.get('properties', {}))
        for value in schema.values():
            fields.update(schema_fields(value))
    elif isinstance(schema, list):
        for value in schema:
            fields.update(schema_fields(value))
    return fields


def safe_errors(packet, raw, exception):
    """Expose contract rules and trusted task keys without rejected values or exception text."""
    from pydantic import ValidationError
    from .team_dispatch_summary import Summary

    fields = schema_fields(Summary.model_json_schema()) | schema_fields(Hold.model_json_schema())
    issues = []
    if isinstance(exception, ValidationError):
        for error in exception.errors(include_input=False, include_url=False):
            path = [part if type(part) is int or part in fields else 'unknown_field' for part in error['loc']]
            issues.append(dict(path=path, rule='schema_validation'))
    expected = {item['task_id']: item for item in packet['items']}
    values = raw.get('items') if isinstance(raw, dict) else None
    if isinstance(values, list):
        keys = [item.get('task_id') if isinstance(item, dict) else None for item in values]
        valid_keys = [key for key in keys if isinstance(key, str)]
        if len(valid_keys) != len(keys) or len(set(valid_keys)) != len(keys) or set(valid_keys) != set(expected):
            issues.append(dict(path=['items'], rule='task_coverage'))
        for index, item in enumerate(values):
            if not isinstance(item, dict):
                continue
            key = item.get('task_id')
            current = expected.get(key) if isinstance(key, str) else None
            if current is None:
                issues.append(dict(path=['items', index, 'task_id'], rule='task_identity'))
                continue
            for field, rule in (('role', 'role_identity'), ('work_id', 'work_identity')):
                if item.get(field) != current[field]:
                    issues.append(dict(path=['items', index, field], rule=rule))
            if current['state'] != 'returned' and item.get('outcome') != 'unresolved':
                issues.append(dict(path=['items', index, 'outcome'], rule='contract_rule'))
            delivery = item.get('delivery')
            if isinstance(delivery, dict) and delivery.get('work_id') != current['work_id']:
                issues.append(dict(path=['items', index, 'delivery', 'work_id'], rule='delivery_identity'))
            if (isinstance(delivery, dict) and delivery.get('status') == 'satisfied'
                    and item.get('outcome') != 'adopt'):
                issues.append(dict(path=['items', index, 'delivery', 'status'], rule='delivery_requires_supporting_work'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    distinct = {canonical(issue): issue for issue in issues}
    return dict(issues=list(distinct.values()), allowed_task_work=[
        {key: item[key] for key in ('task_id', 'role', 'work_id')} for item in packet['items']])


def safe_lead_errors(base_request, raw, exception):
    """Diagnose the first assignment without forwarding its unapproved prose or refs."""
    from pydantic import ValidationError
    from app.api.research_metadata_jobs import MetadataDecision, MetadataDependencyCycle

    fields = schema_fields(base_request['schema']) | schema_fields(Hold.model_json_schema())
    issues = []
    if isinstance(exception, ValidationError):
        for error in exception.errors(include_input=False, include_url=False):
            path = [part if type(part) is int or part in fields else 'unknown_field' for part in error['loc']]
            issues.append(dict(path=path, rule='schema_validation'))
    allowed = set(base_request['materials']) | {'_question'}
    tasks = raw.get('assignments') if isinstance(raw, dict) else None
    if isinstance(tasks, list):
        task_refs = [task.get('task_ref') for task in tasks if isinstance(task, dict)]
        known = {ref for ref in task_refs if isinstance(ref, str)}
        by_ref = {task['task_ref']: task for task in tasks if isinstance(task, dict) and isinstance(task.get('task_ref'), str)}
        for index, task in enumerate(tasks):
            if not isinstance(task, dict):
                continue
            for field in ('task_ref', 'goal', 'completion_criteria'):
                value = task.get(field)
                if isinstance(value, str) and (not value.strip() or field == 'task_ref' and task_refs.count(value) > 1):
                    issues.append(dict(path=['assignments', index, field], rule='task_definition'))
            refs = task.get('refs')
            if isinstance(refs, list) and all(isinstance(ref, str) for ref in refs):
                if len(refs) != len(set(refs)) or any(not ref.strip() for ref in refs) or set(refs) - allowed:
                    issues.append(dict(path=['assignments', index, 'refs'], rule='material_references'))
            dependencies = task.get('depends_on')
            if isinstance(dependencies, list) and all(isinstance(ref, str) for ref in dependencies):
                invalid = (len(dependencies) != len(set(dependencies)) or task.get('task_ref') in dependencies
                           or set(dependencies) - known)
                if not invalid and isinstance(refs, list) and all(isinstance(ref, str) for ref in refs):
                    for parent in dependencies:
                        parent_refs = by_ref[parent].get('refs')
                        if isinstance(parent_refs, list) and all(isinstance(ref, str) for ref in parent_refs):
                            invalid = invalid or bool(set(parent_refs) - set(refs) - {'_question'})
                if invalid or isinstance(exception, MetadataDependencyCycle):
                    issues.append(dict(path=['assignments', index, 'depends_on'], rule='dependency_contract'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    return dict(issues=list({canonical(issue): issue for issue in issues}.values()), allowed_material_refs=sorted(allowed))


def _coordination_tasks(base_request):
    result = []
    tasks = {task['task_id']: task for task in base_request['tasks']}
    for key in base_request['task_order']:
        task = tasks[key]
        progress, returned = task['progress'], task['returned']
        result.append(dict(task_id=task['task_id'], role=task['role'], state=task['state'],
            editable=task['state'] in ('waiting', 'ready', 'awaiting_coordination'), depends_on=task['depends_on'],
            request_binding=task['request_binding'], work_id=returned['work_id'] if returned else None,
            progress_binding=progress['progress_binding'] if progress else None,
            source_versions={ref: source['version'] for ref, source in task['source_scope'].items()}))
    return result


def safe_coordination_errors(base_request, raw, exception):
    """Show the lead current scheduling facts and fixed rules, never rejected prose."""
    from graphlib import CycleError
    from pydantic import ValidationError
    from .team_coordination import Decision

    fields = schema_fields(Decision.model_json_schema()) | schema_fields(Hold.model_json_schema())
    issues = []
    if isinstance(exception, ValidationError):
        for error in exception.errors(include_input=False, include_url=False):
            path = [part if type(part) is int or part in fields else 'unknown_field' for part in error['loc']]
            issues.append(dict(path=path, rule='schema_validation'))
    tasks = {task['task_id']: task for task in base_request['tasks']}

    def edited(key, path):
        task = tasks.get(key) if isinstance(key, str) else None
        if task is None:
            issues.append(dict(path=path, rule='task_identity'))
        elif task['state'] not in ('waiting', 'ready', 'awaiting_coordination'):
            issues.append(dict(path=path, rule='task_not_editable'))
        return task

    if isinstance(raw, dict):
        dependencies = raw.get('dependencies')
        if isinstance(dependencies, list):
            for index, entry in enumerate(dependencies):
                if not isinstance(entry, dict):
                    continue
                task = edited(entry.get('task_id'), ['dependencies', index, 'task_id'])
                parents = entry.get('depends_on')
                if task is None or not isinstance(parents, list) or not all(isinstance(key, str) for key in parents):
                    continue
                if set(parents) - set(tasks) - set(task['depends_on']):
                    issues.append(dict(path=['dependencies', index, 'depends_on'], rule='dependency_contract'))
                if any(set(tasks[parent]['refs']) - set(task['refs']) - {'_question'} for parent in parents if parent in tasks):
                    issues.append(dict(path=['dependencies', index, 'depends_on'], rule='material_scope'))
        for field in ('task_order', 'stopped_task_ids'):
            if isinstance(raw.get(field), list):
                for index, key in enumerate(raw[field]):
                    edited(key, [field, index])
    if isinstance(exception, CycleError):
        issues.append(dict(path=['dependencies'], rule='dependency_cycle'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    return dict(issues=list({canonical(issue): issue for issue in issues}.values()), allowed_tasks=_coordination_tasks(base_request))


def _stalled_task_facts(base):
    tasks = {item['task_id']: item for item in base['tasks']}
    return [dict(task_id=key, state=tasks[key]['state'], request_binding=tasks[key]['request_binding'],
                 depends_on=tasks[key]['depends_on'],
                 source_versions={ref: value['version'] for ref, value in tasks[key]['source_scope'].items()})
            for key in base['affected_task_ids']]


def safe_stalled_review_errors(base_request, raw, exception):
    """Expose only the lead's verified editable scope and fixed decision rules."""
    from pydantic import ValidationError
    from .team_stalled_review import Decision, decision_options

    fields = schema_fields(base_request['schema']) | schema_fields(Hold.model_json_schema())
    issues = []
    if str(exception) == 'replacement prerequisites exceed its complete static material scope':
        issues.append(dict(path=['new_task', 'refs'], rule='cover_material_refs_of_each_selected_prerequisite'))
    if isinstance(exception, ValidationError):
        for error in exception.errors(include_input=False, include_url=False):
            location = error['loc']
            if location and location[0] in ('stop_affected', 'replace_task'):
                location = location[1:]
            issues.append(dict(path=[part if type(part) is int or part in fields else 'unknown_field'
                                     for part in location], rule='schema_validation'))
    if isinstance(raw, dict) and isinstance(raw.get('affected_task_ids'), list):
        root = next(item['task_id'] for item in base_request['tasks'] if item['source_task'])
        values = raw['affected_task_ids']
        if (root not in values or any(not isinstance(key, str) or key not in base_request['affected_task_ids'] for key in values)
                or len({key for key in values if isinstance(key, str)}) != len(values)):
            issues.append(dict(path=['affected_task_ids'], rule='task_identity'))
    options = decision_options(base_request)
    if isinstance(raw, dict) and raw.get('action') == 'replace_task':
        new_task = raw.get('new_task')
        if isinstance(new_task, dict):
            if new_task.get('role') not in options['allowed_roles']:
                issues.append(dict(path=['new_task', 'role'], rule='role_identity'))
            for key, allowed, rule in [('refs', options['allowed_refs'], 'material_references'),
                                       ('depends_on', options['allowed_dependency_task_ids'], 'dependency_contract')]:
                values = new_task.get(key)
                if isinstance(values, list) and any(not isinstance(value, str) or value not in allowed for value in values):
                    issues.append(dict(path=['new_task', key], rule=rule))
            if base_request['task_kind'] == 'assistance':
                shared = base_request['peer_share_scope']
                refs = new_task.get('refs')
                if (any(shared['materials'].get(ref) != value or shared['source_versions'].get(ref) != base_request['source_versions'][ref]
                        for ref, value in base_request['materials'].items())
                        or isinstance(refs, list) and set(base_request['materials']) - {'_question'} - {ref for ref in refs if isinstance(ref, str)}):
                    issues.append(dict(path=['new_task', 'refs'], rule='material_scope'))
                dependencies = new_task.get('depends_on')
                tasks = {item['task_id']: item for item in base_request['tasks']}
                if isinstance(dependencies, list) and isinstance(refs, list):
                    valid_refs = {ref for ref in refs if isinstance(ref, str)} | {'_question'}
                    if any(isinstance(key, str) and key in tasks and (set(tasks[key]['refs']) | set(tasks[key]['source_scope'])) - valid_refs
                           for key in dependencies):
                        issues.append(dict(path=['new_task', 'refs'], rule='material_scope'))
        redirects = raw.get('redirects')
        if base_request['task_kind'] == 'assistance' and isinstance(redirects, list) and redirects:
            issues.append(dict(path=['redirects'], rule='dependency_contract'))
        if isinstance(redirects, list):
            for index, item in enumerate(redirects):
                if not isinstance(item, dict):
                    continue
                if item.get('task_id') not in options['allowed_redirect_task_ids']:
                    issues.append(dict(path=['redirects', index, 'task_id'], rule='task_identity'))
                values = item.get('refs')
                if isinstance(values, list) and any(not isinstance(value, str) or value not in options['allowed_refs'] for value in values):
                    issues.append(dict(path=['redirects', index, 'refs'], rule='material_references'))
    from graphlib import CycleError
    if isinstance(exception, CycleError):
        issues.append(dict(path=['new_task', 'depends_on'], rule='dependency_cycle'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    return dict(issues=list({canonical(issue): issue for issue in issues}.values()),
                allowed_task_ids=list(base_request['affected_task_ids']), allowed_task_facts=_stalled_task_facts(base_request), **options)


def _safe_role_errors(base_request, raw, exception):
    """Diagnose only the original role contract and its trusted material keys."""
    from pydantic import ValidationError
    from .specialist_advice import ChallengeCitationRejected

    if isinstance(exception, RoleContractRejected) and isinstance(
            exception.__cause__, (ValidationError, ChallengeCitationRejected)):
        exception = exception.__cause__
    fields = schema_fields(base_request['schema']) | schema_fields(Hold.model_json_schema())
    issues = []
    if isinstance(exception, RoleContractRejected) and (exception.path or exception.rule != 'contract_rule'):
        path = [part if type(part) is int or isinstance(part, str) and part in fields else 'unknown_field'
                for part in exception.path[:8]]
        rule = exception.rule if isinstance(exception.rule, str) and exception.rule in RULES else 'contract_rule'
        issues.append(dict(path=path, rule=rule))
    if isinstance(exception, ValidationError):
        for error in exception.errors(include_input=False, include_url=False):
            path = [part if type(part) is int or part in fields else 'unknown_field' for part in error['loc']]
            issues.append(dict(path=path, rule='schema_validation'))
    allowed = set(base_request['materials'])

    def inspect(value, path=()):
        if isinstance(value, dict):
            for key, child in value.items():
                location = [*path, key if key in fields else 'unknown_field']
                if key in ('refs', 'evidence_refs') and isinstance(child, list) and all(isinstance(ref, str) for ref in child):
                    if len(child) != len(set(child)) or set(child) - allowed:
                        issues.append(dict(path=location, rule='material_references'))
                elif key in ('ref', 'asset_ref', 'claim_ref') and isinstance(child, str) and child not in allowed:
                    issues.append(dict(path=location, rule='material_references'))
                inspect(child, location)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                inspect(child, (*path, index))
    inspect(raw)
    if isinstance(exception, ChallengeCitationRejected):
        issues.append(dict(path=list(exception.path), rule='challenge_citation'))
    if isinstance(exception, team_dispatch.ObservationBasisRejected):
        issues.extend(dict(path=['refs', index], rule='observation_basis')
                      for index, ref in enumerate(raw['refs']) if ref in exception.refs and ref in allowed)
    elif (base_request['kind'] == 'primary' and base_request['role'] == 'data' and isinstance(raw, dict) and raw.get('observed') is not None
            and isinstance(raw.get('refs'), list) and {'_question', 'alignment'} & {ref for ref in raw['refs'] if isinstance(ref, str)}):
        issues.append(dict(path=['refs'], rule='observation_basis'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    return dict(issues=list({canonical(issue): issue for issue in issues}.values()), allowed_refs=sorted(allowed))


def safe_primary_errors(base_request, raw, exception):
    from .method_validation import MethodEvidenceError
    if isinstance(exception, MethodEvidenceError):
        allowed = (base_request['reply_packet']['inputs']['role_design_refs']
                   if exception.path[:2] == ['research_design', 'evidence_refs']
                   else base_request['materials'])
        return dict(issues=[dict(path=exception.path, rule=exception.rule)],
                    allowed_refs=sorted(allowed))
    return _safe_role_errors(base_request, raw, exception)


def safe_assistance_errors(base_request, raw, exception):
    return _safe_role_errors(base_request, raw, exception)


def _peer_review_context(base):
    return {key: deepcopy(base[key]) for key in ('phase', 'source', 'new_work_id', 'revision_binding', 'source_versions', 'reopen')}


def safe_peer_update_errors(base_request, raw, exception):
    """Use the actual phase and source facts without exposing rejected owner prose."""
    from .team_peer_update_review import _safe_errors, _decision
    try:
        _decision(base_request, raw)
    except (ValueError, KeyError, TypeError) as contract_error:
        exception = contract_error
    result = _safe_errors(base_request, exception)
    if isinstance(raw, dict) and isinstance(raw.get('refs'), list):
        if (any(not isinstance(ref, str) or ref not in base_request['materials'] for ref in raw['refs'])
                or set(base_request['materials']) - {'_question'} - {ref for ref in raw['refs'] if isinstance(ref, str)}):
            result['issues'] = [issue for issue in result['issues'] if issue['rule'] not in ('review_contract', 'revision_material_scope')]
            result['issues'].extend(_safe_errors(base_request, ValueError('revision focus requires its complete reviewed owner input scope'))['issues'])
            result['issues'].append(dict(path=['refs'], rule='material_scope'))
    result['review_context'] = _peer_review_context(base_request)
    return _errors(result, base_request['schema'], base_request, stage='peer_update_review')


def _action_peers(origin):
    peers = origin['existing_peer_requests']
    if (not isinstance(peers, list) or any(not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value) for value in peers)
            or len(peers) != len(set(peers))):
        raise ValueError('action repair requires its exact own peer request IDs')
    return sorted(peers)


def repair_progress(origin, value):
    """Resolve changes against the original role packet, even after redispatch."""
    from .specialist_pilot import frozen_note_assignment
    packet = origin['reply_packet']
    inputs = packet.get('inputs', {})
    delivery = inputs.get('task', inputs).get('minimum_delivery')
    effective = team_dispatch.authored_progress(value, frozen_note_assignment(delivery))
    return team_dispatch.progress_model(packet.get('progress_protocol'), specialist=True).model_validate(effective)


def _validate_action(origin, raw):
    kind = origin['action_kind']
    if kind != 'task_progress' and isinstance(raw, dict) and set(raw) == {'task_progress'}:
        return validate_task_continuation(origin, raw)
    if not isinstance(raw, dict) or set(raw) != {kind}:
        raise RoleContractRejected('action repair requires exactly its original action kind')
    if kind == 'ask_role':
        from .team_consultation import AskRole, ask_model, normalize_ask, require_issued_reply
        require_issued_reply(origin['reply_packet']['schema'], raw)
        action = ask_model(origin['reply_packet'].get('progress_protocol')).model_validate(normalize_ask(raw[kind], origin['materials'],
            origin['reply_packet'].get('peer_request_protocol'),progress_protocol=origin['reply_packet'].get('progress_protocol')))
        if set(action.refs) - set(origin['materials']):
            raise RoleContractRejected('ask repair exceeds its original material scope')
        progress = action.continuation
    elif kind == 'coordination_request':
        from .team_coordination import CoordinationRequest
        action = CoordinationRequest.model_validate(raw[kind])
        if set(action.refs) - set(origin['materials']):
            raise RoleContractRejected('coordination repair exceeds its original material scope')
        if set(action.related_task_ids) - {item['task_id'] for item in _action_tasks(origin)}:
            raise RoleContractRejected('coordination repair exceeds its original visible task inventory')
        progress = None
    else:
        action = progress = repair_progress(origin, raw[kind])
    if progress is not None:
        if set(progress.evidence_refs) - set(origin['materials']):
            raise RoleContractRejected('progress repair exceeds its original material scope')
        if isinstance(progress.wait_for, team_dispatch.TaskPeerWait) and progress.wait_for.request_id not in _action_peers(origin):
            raise RoleContractRejected('progress repair can wait only on its own visible peer requests')
    return action


def safe_action_errors(base_request, raw, exception):
    """Expose fixed action contract paths and trusted choices, never the bad action."""
    from pydantic import ValidationError

    holding = isinstance(raw, dict) and raw.get('hold') is True
    result = _safe_role_errors(base_request, raw, exception if holding else ValueError('contract'))
    issues = [issue for issue in result['issues'] if issue['rule'] != 'contract_rule']
    fields = schema_fields(base_request['schema']) | schema_fields(Hold.model_json_schema())
    if holding:
        issues = result['issues']
    elif isinstance(raw, dict) and set(raw) == {base_request['action_kind']}:
        kind = base_request['action_kind']
        try:
            if kind == 'ask_role':
                from .team_consultation import AskRole, ask_model, normalize_ask
                ask_model(base_request['reply_packet'].get('progress_protocol')).model_validate(normalize_ask(raw[kind], base_request['materials'],
                    base_request['reply_packet'].get('peer_request_protocol'),progress_protocol=base_request['reply_packet'].get('progress_protocol')))
            elif kind == 'coordination_request':
                from .team_coordination import CoordinationRequest
                CoordinationRequest.model_validate(raw[kind])
            else:
                repair_progress(base_request, raw[kind])
        except ValidationError as failed:
            for error in failed.errors(include_input=False, include_url=False):
                path = [kind, *[part if type(part) is int or part in fields else 'unknown_field'
                                          for part in error['loc']]]
                issues.append(dict(path=path, rule='schema_validation'))
        except ValueError:
            issues.append(dict(path=[kind, 'refs'], rule='material_references'))
        value = raw[kind]
        if kind == 'ask_role':
            if isinstance(value, dict) and (not isinstance(value.get('role'), str) or value['role'] not in team_dispatch.TARGET):
                issues.append(dict(path=['ask_role', 'role'], rule='role_identity'))
            progress = value.get('continuation') if isinstance(value, dict) else None
            location = ['ask_role', 'continuation']
        elif kind == 'coordination_request':
            known = {item['task_id'] for item in _action_tasks(base_request)}
            related = value.get('related_task_ids') if isinstance(value, dict) else None
            if isinstance(related, list) and any(not isinstance(key, str) or key not in known for key in related):
                issues.append(dict(path=[kind, 'related_task_ids'], rule='task_identity'))
            progress, location = None, []
        else:
            progress, location = value, ['task_progress']
        wait = progress.get('wait_for') if isinstance(progress, dict) else None
        if isinstance(wait, dict) and wait.get('kind') == 'peer' and wait.get('request_id') not in _action_peers(base_request):
            issues.append(dict(path=[*location, 'wait_for', 'request_id'], rule='dependency_contract'))
    else:
        issues.append(dict(path=[], rule='schema_validation'))
    if not issues:
        issues.append(dict(path=[], rule='contract_rule'))
    result = dict(issues=list({canonical(issue): issue for issue in issues}.values()),
                allowed_refs=sorted(base_request['materials']), allowed_peer_requests=_action_peers(base_request),
                allowed_roles=sorted(team_dispatch.TARGET))
    if base_request['action_kind'] == 'coordination_request':
        result['allowed_team_tasks'] = _action_tasks(base_request)
    return result


def _action_tasks(origin):
    tasks = origin['existing_team_tasks']
    if (not isinstance(tasks, list) or not tasks
            or any(not isinstance(item, dict) or set(item) != {'task_id', 'role', 'state'}
                   or not isinstance(item['task_id'], str) or not item['task_id']
                   or item['role'] not in team_dispatch.TARGET or not isinstance(item['state'], str) for item in tasks)
            or len({item['task_id'] for item in tasks}) != len(tasks)):
        raise ValueError('coordination repair requires its frozen visible task inventory')
    return tasks


def _action_signature(raw, errors, origin):
    """Keep real wait alternatives distinct while excluding progress prose changes."""
    from datetime import datetime, timezone

    if origin['action_kind'] == 'coordination_request':
        value = raw.get('coordination_request') if isinstance(raw, dict) else None
        related = value.get('related_task_ids') if isinstance(value, dict) else None
        known = {item['task_id'] for item in _action_tasks(origin)}
        choices = [key if isinstance(key, str) and key in known else 'invalid_task' for key in related] if isinstance(related, list) else None
        return seal([_primary_signature(raw, errors, origin), choices])
    if origin['action_kind'] == 'ask_role':
        value = raw.get('ask_role') if isinstance(raw, dict) else None
        role = value.get('role') if isinstance(value, dict) else None
        continuation = value.get('continuation') if isinstance(value, dict) else None
        continuation_choice = None
        if isinstance(continuation, dict):
            continuation_choice = dict(next_action='continue' if continuation.get('next_action') == 'continue' else 'invalid_action',
                                       wait_for=None if continuation.get('wait_for') is None else 'invalid_wait')
        return seal([_primary_signature(raw, errors, origin), role if isinstance(role, str) and role in team_dispatch.TARGET else 'invalid_role',
                     continuation_choice, _action_peers(origin)])
    value = raw.get('task_progress') if isinstance(raw, dict) else None
    wait = value.get('wait_for') if isinstance(value, dict) else None
    projected = None
    if isinstance(wait, dict):
        if wait.get('kind') == 'peer':
            request_id = wait.get('request_id')
            projected = dict(kind='peer', request_id=request_id if request_id in _action_peers(origin) else 'invalid_peer_request')
        elif wait.get('kind') == 'due':
            try:
                due = team_dispatch.TaskDueWait.model_validate(wait)
                at = datetime.fromisoformat(due.at.replace('Z', '+00:00')).astimezone(timezone.utc).isoformat()
                projected = dict(kind='due', at=at)
            except (ValueError, TypeError):
                projected = dict(kind='due', invalid=True)
        else:
            projected = dict(kind='invalid_wait')
    return seal([_primary_signature(raw, errors, origin), projected, _action_peers(origin)])


ROLE_ORIGIN_V1 = 'team_role_origin_v1'
ROLE_ORIGIN_V2 = 'team_role_origin_v2'


def continuation_schema(packet, original):
    """Reuse the role's issued progress contract for an immediate same-task step."""
    if set(original.get('properties', {})) == {'task_progress'}:
        return deepcopy(original)
    progress = deepcopy(next(option for option in packet['schema']['oneOf']
                             if set(option.get('properties', {})) == {'task_progress'}))
    progress['properties']['task_progress']['properties']['next_action'] = {'const': 'continue'}
    progress['properties']['task_progress']['properties']['wait_for'] = {'type': 'null'}
    return dict(oneOf=[{key: value for key, value in original.items() if key != '$defs'}, progress],
                **{'$defs': deepcopy(packet['schema'].get('$defs', {}))})


def allows_task_continuation(origin):
    schema = origin.get('schema', {}) if isinstance(origin, dict) else {}
    return any(set(branch.get('properties', {})) == {'task_progress'}
               for branch in schema.get('oneOf', [schema]))


def is_task_continuation(origin, raw):
    return (allows_task_continuation(origin) and isinstance(raw, dict)
            and set(raw) == {'task_progress'})


def validate_task_continuation(origin, raw):
    if not is_task_continuation(origin, raw):
        raise RoleContractRejected('task continuation requires its frozen repair contract')
    progress = repair_progress(origin, raw['task_progress'])
    if progress.next_action != 'continue' or progress.wait_for is not None:
        raise RoleContractRejected('task continuation requires an immediate original-task work step')
    if set(progress.evidence_refs) - set(origin['materials']):
        raise RoleContractRejected('task continuation exceeds its original material scope')
    return progress


def _role_origin(origin, version, request_binding, *, stage, protocol=ROLE_ORIGIN_V2):
    required = {'project', 'task_id', 'role', 'kind', 'version', 'origin_ticket', 'request_binding',
                'question', 'materials', 'source_versions', 'reply_packet', 'schema', 'instruction',
                'origin_producer', 'source_scope'}
    if stage == 'assistance':
        required |= {'request_id', 'parent_task_id', 'repair_of_failure'}
    elif stage == 'task_action':
        required |= {'action_kind', 'existing_peer_requests'}
    if (not isinstance(origin, dict) or not required <= origin.keys() or (origin['kind'] not in ('primary', 'assistance') if stage == 'task_action' else origin['kind'] != stage)
            or origin['version'] != version or origin['role'] not in team_dispatch.TARGET
            or origin['origin_ticket'] != request_binding
            or seal(['precompute_team_task', origin['project'], version, origin['task_id'], origin['request_binding']]) != request_binding):
        raise ValueError('role repair requires its trusted ordinary origin base')
    if protocol not in (ROLE_ORIGIN_V1,ROLE_ORIGIN_V2):
        raise ValueError('unrecognized stored role origin protocol')
    if 'method_resume' in origin:
        from app.api.research_metadata_jobs import has_method_validation_policy
        if (stage != 'primary' or protocol != ROLE_ORIGIN_V2 or origin['method_resume'] is not True
                or origin.get('action_kind') != 'task_progress' or origin['role'] != 'method'
                or not has_method_validation_policy(origin['materials'])):
            raise ValueError('method continuation has no explicit current primary contract')
    helper = origin['kind']=='assistance'
    if protocol==ROLE_ORIGIN_V2:
        if origin.get('protocol')!=ROLE_ORIGIN_V2:
            raise ValueError('new role family requires its explicit v2 origin')
        if helper:
            parent=origin.get('parent_origin')
            if not isinstance(parent,dict):raise ValueError('helper origin requires its exact parent origin')
            if parent.get('kind')=='task':
                if (set(parent)!={'kind','task_id','parent_binding'} or origin.get('parent_task_id')!=parent['task_id']
                        or any(not isinstance(parent[key],str) or not parent[key] for key in ('task_id','parent_binding'))):
                    raise ValueError('helper task parent differs from its exact origin')
            elif parent.get('kind')=='owner_stage':
                if (set(parent)!={'kind','owner_work_id','step_binding','stage_origin'} or origin.get('parent_task_id') is not None
                        or any(not isinstance(parent[key],str) or not parent[key] for key in ('owner_work_id','step_binding'))
                        or not isinstance(parent['stage_origin'],dict)):
                    raise ValueError('helper owner parent differs from its exact origin')
            else:raise ValueError('unrecognized helper parent origin')
        elif 'parent_origin' in origin:
            raise ValueError('primary role origin cannot claim a parent')
    elif 'protocol' in origin or 'parent_origin' in origin:
        raise ValueError('legacy role origin differs from its frozen protocol')
    if stage == 'assistance' and any(not isinstance(origin[key], str) or not origin[key].strip()
                                     for key in ('request_id', 'repair_of_failure')):
        raise ValueError('assistance origin requires its exact request and failure identity')
    if helper and protocol==ROLE_ORIGIN_V1 and (not isinstance(origin.get('parent_task_id'),str) or not origin['parent_task_id']):
        raise ValueError('legacy helper origin requires its actual task parent')
    if stage == 'task_action':
        _action_peers(origin)
        if origin['action_kind'] not in ('task_progress', 'ask_role', 'coordination_request'):
            raise ValueError('task action repair is not implemented for this action')
        if origin['action_kind'] == 'coordination_request':
            _action_tasks(origin)
        if origin['kind'] == 'assistance' and (not isinstance(origin.get('request_id'),str) or not origin['request_id']):
            raise ValueError('assistance action requires its exact peer request context')
    producer, scope = origin['origin_producer'], origin['source_scope']
    if not isinstance(producer, dict) or not isinstance(scope, dict):
        raise ValueError('role origin requires its exact producer and source scope')
    if set(producer) == {'slot', 'ticket', 'wire_hash'}:
        _producer(producer, origin['role'], request_binding)
        if scope:
            raise ValueError('ordinary origin cannot claim a consumed tool scope')
    elif set(producer) == {'slot', 'ticket', 'wire_hash', 'sdk_step', 'source_scope'}:
        from .method_harness_transport import require_producer
        require_producer(producer, project=origin['project'], version=version,
                         task_id=origin['task_id'], binding=origin['request_binding'])
        if origin['role'] != 'method' or producer['source_scope'] != scope:
            raise ValueError('method SDK origin differs from its exact consumed sources')
        for ref, source in scope.items():
            if (not isinstance(ref, str) or not re.fullmatch(r'(?:tool|prototype):[a-f0-9]{64}', ref)
                    or not isinstance(source, dict) or set(source) != {'value', 'version'}
                    or origin['materials'].get(ref) != source['value']
                    or origin['source_versions'].get(ref) != source['version']):
                raise ValueError('method SDK origin scope differs from safe role evidence')
    elif set(producer) == {'slot', 'ticket', 'wire_hash', 'tool_turn', 'source_scope'}:
        turn = producer['tool_turn']
        if type(turn) is not int or turn < 0 or not scope or producer['source_scope'] != scope:
            raise ValueError('tool origin requires its exact consumed turn and scope')
        expected = seal(['precompute_team_tool', origin['project'], version, origin['role'], origin['request_binding'], turn])
        _producer({key: producer[key] for key in ('slot', 'ticket', 'wire_hash')}, 'tool_' + origin['role'], expected)
        for ref, source in scope.items():
            if (not isinstance(ref, str) or not re.fullmatch(r'(?:tool|prototype):[a-f0-9]{64}', ref)
                    or not isinstance(source, dict) or set(source) != {'value', 'version'}
                    or not isinstance(source['value'], str) or not isinstance(source['version'], str)
                    or not re.fullmatch('[a-f0-9]{64}', source['version'])
                    or origin['materials'].get(ref) != source['value']
                    or origin['source_versions'].get(ref) != source['version']):
                raise ValueError('tool origin scope differs from its safe role evidence')
    else:
        raise ValueError('role origin producer descriptor is not implemented')
    packet = origin['reply_packet']
    if ((packet.get('kind') == 'assistance') != (origin['kind'] == 'assistance') or packet['role'] != origin['role'] or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
            or set(origin['materials']) != set(origin['source_versions'])):
        raise ValueError('primary origin reply packet changed')
    inputs = packet['inputs']['task'] if origin['kind'] == 'primary' and origin['role'] == 'method' else packet['inputs']
    if inputs['materials'] != origin['materials'] or inputs['question'] != origin['question']:
        raise ValueError('primary origin material scope changed')
    branch = (next((item for item in packet['schema'].get('oneOf', [])
                    if origin['action_kind'] in item.get('properties', {})), None)
              if stage == 'task_action' else packet['schema']['oneOf'][0])
    if branch is None:
        raise ValueError('repair has no exact original reply branch')
    expected = continuation_schema(packet, branch)
    allowed = expected.get('oneOf', [expected])
    branches = [{key:value for key,value in item.items() if key != '$defs'}
                for item in origin['schema'].get('oneOf', [origin['schema']])]
    if (origin['schema'].get('$defs', {}) != packet['schema'].get('$defs', {})
            or not branches or len(branches) != len({seal(item) for item in branches})
            or any(item not in allowed for item in branches)
            or {key:value for key,value in branch.items() if key != '$defs'} not in branches):
        raise ValueError('repair schema differs from its original reply and continuation branches')
    return origin


def _stage(stage):
    if stage not in ('summary', 'lead', 'coordination', 'primary', 'assistance', 'task_action', 'stalled_review', 'peer_update_review'):
        raise ValueError('rejection stage is not implemented')


def _subject(version, stage, request_binding):
    _stage(stage)
    if not version or not request_binding:
        raise ValueError('rejection requires a version and original request binding')
    return ['team_rejection_v1', version, stage, request_binding]


def history(db, version, stage, request_binding):
    subject = _subject(version, stage, request_binding)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, subject)


def _append(db, version, stage, request_binding, rows, event):
    subject = _subject(version, stage, request_binding)
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=subject), event=event)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)',
               (seal(subject), len(rows) + 1, seal(body), canonical(body)))


def _producer(producer, slot, expected_ticket=None):
    if (not isinstance(producer, dict) or set(producer) != {'slot', 'ticket', 'wire_hash'}
            or producer['slot'] != slot or any(not isinstance(producer[key], str)
                or not re.fullmatch('[a-f0-9]{64}', producer[key]) for key in ('ticket', 'wire_hash'))
            or (expected_ticket is not None and producer['ticket'] != expected_ticket)):
        raise ValueError('rejection producer is not the exact expected ticket')
    return producer


def _role_repair_producer(producer, stage, role, expected_ticket):
    if isinstance(producer, dict) and producer.get('slot') == 'repair_method_sdk':
        if stage != 'primary' or role != 'method':
            raise ValueError('Deep Agents repair producer is only valid for a primary method task')
        return _producer(producer, 'repair_method_sdk', expected_ticket)
    return _producer(producer, 'repair_' + role, expected_ticket)


def _origin_receipt(producer, origin):
    expected = {key: origin['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
    _producer(producer, expected['slot'], expected['ticket'])
    if producer != expected:
        raise ValueError('rejection producer differs from its exact original wire')
    return producer


def _errors(errors, schema=None, evidence=None, *, stage='summary'):
    from .team_dispatch_summary import Summary
    from app.api.research_metadata_jobs import MetadataDecision
    from .team_coordination import Decision

    if stage == 'peer_update_review':
        from .team_peer_update_review import Source, _schema
        if not isinstance(errors, dict) or set(errors) != {'issues', 'allowed_refs', 'review_context'}:
            raise ValueError('safe peer review errors require exact fields')
        context = _peer_review_context(evidence) if evidence is not None else errors['review_context']
        if (not isinstance(context, dict) or set(context) != {'phase', 'source', 'new_work_id', 'revision_binding', 'source_versions', 'reopen'}
                or context['phase'] not in ('initial', 'targeted')
                or (context['phase'] == 'initial') != (context['new_work_id'] is None)
                or (context['phase'] == 'initial') != (context['revision_binding'] is None)
                or not isinstance(context['source_versions'], dict)
                or any(not isinstance(value, str) or not value for value in context['source_versions'].values())):
            raise ValueError('invalid trusted peer review context')
        Source.model_validate(context['source'])
        allowed = sorted(evidence['materials']) if evidence is not None else errors['allowed_refs']
        if (not isinstance(allowed, list) or any(not isinstance(ref, str) or not ref.strip() for ref in allowed)
                or len(allowed) != len(set(allowed)) or set(allowed) != set(context['source_versions'])
                or errors['review_context'] != context or sorted(errors['allowed_refs']) != sorted(allowed)):
            raise ValueError('peer review errors differ from their trusted material scope')
        fields = schema_fields(_schema(context['phase'], allowed))
        messages = {
            'published_peer_answer_revision_unsupported': '已发布有效协助答复的新版本传播尚未接通，原答复与原件保留；可维持或暂留。',
            'revision_material_scope': '复核意见须显式覆盖负责人全部已审输入，不能借窄引用转交宽范围意见。'}
        issues = []
        if not isinstance(errors['issues'], list) or not errors['issues']:
            raise ValueError('safe peer review issues are required')
        for issue in errors['issues']:
            if (not isinstance(issue, dict) or set(issue) not in ({'path', 'rule'}, {'path', 'rule', 'message'})
                    or issue['rule'] not in RULES | {'review_contract', *messages}
                    or not isinstance(issue['path'], list)
                    or any(type(part) not in (str, int) or type(part) is int and part < 0 for part in issue['path'])
                    or 'message' in issue and issue['message'] != messages.get(issue['rule'])):
                raise ValueError('invalid safe peer review issue')
            safe = dict(path=[part if type(part) is int or part in fields else 'unknown_field' for part in issue['path']], rule=issue['rule'])
            if issue['rule'] in messages:
                safe['message'] = messages[issue['rule']]
            issues.append(safe)
        return dict(issues=list({canonical(issue): issue for issue in issues}.values()), allowed_refs=sorted(allowed), review_context=deepcopy(context))

    allowed_key = {'lead': 'allowed_material_refs', 'summary': 'allowed_task_work', 'coordination': 'allowed_tasks', 'primary': 'allowed_refs', 'assistance': 'allowed_refs', 'task_action': 'allowed_refs', 'stalled_review': 'allowed_task_ids'}[stage]
    expected_keys = {'issues', allowed_key} | ({'allowed_peer_requests', 'allowed_roles'} if stage == 'task_action' else set())
    if stage == 'stalled_review':
        expected_keys.update({'allowed_task_facts', 'allowed_roles', 'allowed_refs', 'allowed_dependency_task_ids', 'allowed_redirect_task_ids'})
    if stage == 'task_action' and evidence['action_kind'] == 'coordination_request':
        expected_keys.add('allowed_team_tasks')
    if (not isinstance(errors, dict) or set(errors) != expected_keys
            or not isinstance(errors['issues'], list) or not errors['issues']
            or not isinstance(errors[allowed_key], list)):
        raise ValueError('safe rejection errors are required')
    if stage == 'stalled_review':
        from .team_stalled_review import Decision as StalledDecision
        default_schema = StalledDecision.model_json_schema()
    elif stage in ('primary', 'assistance', 'task_action'):
        if evidence is None:
            raise ValueError('primary errors require their trusted origin base')
        default_schema = evidence['schema']
    else:
        default_schema = {'lead': MetadataDecision, 'summary': Summary, 'coordination': Decision}[stage].model_json_schema()
    fields = schema_fields(schema if schema is not None else default_schema) | schema_fields(Hold.model_json_schema())
    issues = []
    for issue in errors['issues']:
        if (not isinstance(issue, dict) or set(issue) != {'path', 'rule'} or issue['rule'] not in RULES
                or not isinstance(issue['path'], list)
                or any(type(part) not in (str, int) or (type(part) is int and part < 0) for part in issue['path'])):
            raise ValueError('invalid safe rejection error projection')
        path = [part if type(part) is int or part in fields else 'unknown_field' for part in issue['path']]
        issues.append(dict(path=path, rule=issue['rule']))
    if stage == 'lead':
        allowed = sorted(set(evidence['materials']) | {'_question'}) if evidence is not None else errors[allowed_key]
        if any(not isinstance(ref, str) or not ref.strip() for ref in allowed):
            raise ValueError('invalid allowed material reference keys')
        return dict(issues=issues, allowed_material_refs=sorted(set(allowed)))
    if stage == 'stalled_review':
        from .team_stalled_review import decision_options
        allowed = list(evidence['affected_task_ids']) if evidence is not None else errors['allowed_task_ids']
        facts = _stalled_task_facts(evidence) if evidence is not None else errors['allowed_task_facts']
        keys = ('allowed_roles', 'allowed_refs', 'allowed_dependency_task_ids', 'allowed_redirect_task_ids')
        options = decision_options(evidence) if evidence is not None else {key: errors[key] for key in keys}
        if (len(allowed) != len(set(allowed)) or any(not isinstance(key, str) or not re.fullmatch('[a-f0-9]{64}', key) for key in allowed)
                or not isinstance(facts, list) or [item.get('task_id') for item in facts if isinstance(item, dict)] != allowed
                or any(not isinstance(item, dict) or set(item) != {'task_id', 'state', 'request_binding', 'depends_on', 'source_versions'}
                       or item['state'] not in ('failed', 'blocked') or not isinstance(item['depends_on'], list)
                       or not isinstance(item['source_versions'], dict) for item in facts)
                or any(not isinstance(value, list) or any(not isinstance(key, str) or not key.strip() for key in value)
                       or len(value) != len(set(value)) for value in options.values())
                or options['allowed_roles'] not in ([], sorted(team_dispatch.TARGET))
                or (not options['allowed_roles'] and (options['allowed_dependency_task_ids'] or options['allowed_redirect_task_ids']))
                or any(not re.fullmatch('[a-f0-9]{64}', key) for field in ('allowed_dependency_task_ids', 'allowed_redirect_task_ids') for key in options[field])
                or set(options['allowed_redirect_task_ids']) - set(allowed)):
            raise ValueError('invalid allowed stalled task facts')
        return dict(issues=issues, allowed_task_ids=deepcopy(allowed), allowed_task_facts=deepcopy(facts), **deepcopy(options))
    if stage in ('primary', 'assistance', 'task_action'):
        allowed = errors['allowed_refs']
        if (any(not isinstance(ref, str) or ref not in evidence['materials'] for ref in allowed)
                or len(allowed) != len(set(allowed))):
            raise ValueError('safe role references exceed their frozen material domain')
        result = dict(issues=issues, allowed_refs=sorted(allowed))
        if stage == 'task_action':
            result['allowed_peer_requests'] = _action_peers(evidence)
            result['allowed_roles'] = sorted(team_dispatch.TARGET)
            if evidence['action_kind'] == 'coordination_request':
                result['allowed_team_tasks'] = _action_tasks(evidence)
        return result
    if stage == 'coordination':
        allowed = _coordination_tasks(evidence) if evidence is not None else errors['allowed_tasks']
        fields = {'task_id', 'role', 'state', 'editable', 'depends_on', 'request_binding', 'work_id',
                  'progress_binding', 'source_versions'}
        if any(not isinstance(task, dict) or set(task) != fields
               or type(task['editable']) is not bool or not isinstance(task['depends_on'], list)
               or not isinstance(task['source_versions'], dict) for task in allowed):
            raise ValueError('invalid allowed coordination task facts')
        return dict(issues=issues, allowed_tasks=deepcopy(allowed))
    allowed = ([{key: item[key] for key in ('task_id', 'role', 'work_id')} for item in evidence['items']]
               if evidence is not None else errors['allowed_task_work'])
    if any(not isinstance(item, dict) or set(item) != {'task_id', 'role', 'work_id'} for item in allowed):
        raise ValueError('invalid allowed task and work keys')
    return dict(issues=issues, allowed_task_work=deepcopy(allowed))


def _lead_signature(raw, errors):
    """Track valid reference/role/graph changes, not prose or renamed local labels."""
    allowed = set(errors['allowed_material_refs'])
    tasks = raw.get('assignments') if isinstance(raw, dict) else None
    tasks = tasks if isinstance(tasks, list) else []
    labels = {task['task_ref']: index for index, task in enumerate(tasks)
              if isinstance(task, dict) and isinstance(task.get('task_ref'), str)}
    present = lambda value: isinstance(value, str) and bool(value.strip())
    values = []
    for task in tasks:
        if not isinstance(task, dict):
            values.append({'invalid_task': True})
            continue
        refs, dependencies = task.get('refs'), task.get('depends_on')
        values.append(dict(role=task.get('role') if isinstance(task.get('role'), str) and task['role'] in team_dispatch.TARGET else 'invalid_role',
            refs=sorted({ref if isinstance(ref, str) and ref in allowed else 'invalid_ref' for ref in refs})
                 if isinstance(refs, list) else 'invalid_refs',
            depends_on=sorted({labels.get(ref, -1) if isinstance(ref, str) else -1 for ref in dependencies})
                       if isinstance(dependencies, list) else 'invalid_dependencies',
            valid_task_ref=present(task.get('task_ref')), valid_goal=present(task.get('goal')),
            valid_completion_criteria=present(task.get('completion_criteria'))))
    issues = sorted({canonical(issue) for issue in errors['issues']})
    return seal([dict(assignments=values, initial_answer_present=present(raw.get('initial_answer')) if isinstance(raw, dict) else False,
                      minimum_delivery_present=present(raw.get('minimum_delivery')) if isinstance(raw, dict) else False), issues, sorted(allowed)])


def _coordination_signature(raw, errors):
    tasks = {task['task_id']: task for task in errors['allowed_tasks']}
    raw = raw if isinstance(raw, dict) else {}
    dependencies = raw.get('dependencies')

    def known(value):
        return value if isinstance(value, str) and value in tasks else 'invalid_task'

    def selected(values, *, ordered=False):
        values = list(dict.fromkeys(known(value) for value in values)) if isinstance(values, list) else ['invalid_list']
        return values if ordered else sorted(values)

    edges = []
    for item in dependencies if isinstance(dependencies, list) else []:
        if not isinstance(item, dict):
            edges.append(canonical({'invalid_dependency': True}))
            continue
        key = known(item.get('task_id'))
        if key == 'invalid_task':
            edges.append(canonical({'invalid_task': True}))
            continue
        allowed = set(tasks) | set(tasks[key]['depends_on'])
        parents = item.get('depends_on')
        values = sorted({value if isinstance(value, str) and value in allowed else 'invalid_task' for value in parents}) \
                 if isinstance(parents, list) else ['invalid_list']
        edges.append(canonical(dict(task_id=key, depends_on=values)))
    issues = set()
    for issue in errors['issues']:
        path = list(issue['path'])
        if len(path) > 1 and type(path[1]) is int:
            if path[0] == 'dependencies' and isinstance(dependencies, list):
                item = dependencies[path[1]] if path[1] < len(dependencies) else None
                path[1] = known(item.get('task_id')) if isinstance(item, dict) else 'invalid_task'
            elif path[0] in ('task_order', 'stopped_task_ids') and isinstance(raw.get(path[0]), list):
                values = raw[path[0]]
                path[1] = known(values[path[1]]) if path[1] < len(values) else 'invalid_task'
        issues.add(canonical(dict(path=path, rule=issue['rule'])))
    facts = [dict(task, depends_on=sorted(task['depends_on'])) for task in tasks.values()]
    action = raw.get('action')
    structure = dict(action=action if action in ('revise_dependencies', 'set_order', 'stop_affected') else 'invalid_action',
                     dependencies=sorted(set(edges)), task_order=selected(raw.get('task_order'), ordered=True),
                     stopped_task_ids=selected(raw.get('stopped_task_ids')))
    return seal([structure, sorted(issues), facts])


def _observation_references(raw, errors):
    if not isinstance(raw, dict) or not isinstance(raw.get('refs'), list):
        return []
    refs = raw['refs']
    blocked = set()
    for issue in errors['issues']:
        path = issue['path']
        if issue['rule'] != 'observation_basis' or len(path) != 2 or path[0] != 'refs':
            continue
        index = path[1]
        if type(index) is int and 0 <= index < len(refs) and isinstance(refs[index], str) and refs[index] in errors['allowed_refs']:
            blocked.add(refs[index])
    return sorted(blocked)


def _primary_signature(raw, errors, origin):
    """Use source/format choices, not new prose, as evidence of repair progress."""
    schema, allowed = origin['schema'], set(errors['allowed_refs'])
    failures = {tuple(issue['path']) for issue in errors['issues'] if issue['path']}
    blocked_observations = _observation_references(raw, errors)
    if blocked_observations and all(issue['rule'] == 'observation_basis' for issue in errors['issues']):
        return seal(['observation_basis', blocked_observations, sorted(allowed)])
    if isinstance(raw, dict) and errors['issues'] == [dict(path=['quote'], rule='challenge_citation')]:
        return seal(['challenge_citation', 'quote', raw['claim_ref'], sorted(allowed)])

    def project(value, node, path=()):
        if '$ref' in node:
            node = schema['$defs'][node['$ref'].rsplit('/', 1)[1]]
        if 'oneOf' in node:
            selected = next((part for part in node['oneOf'] if isinstance(value, dict)
                             and set(value) & part.get('properties', {}).keys()), {})
            return project(value, selected, path)
        if value is None:
            return None
        if 'anyOf' in node:
            return project(value, next((part for part in node['anyOf'] if part.get('type') != 'null'), {}), path)
        if isinstance(value, dict):
            return {key: project(value.get(key, child.get('default')), child, (*path, key))
                    for key, child in node.get('properties', {}).items() if key in value or 'default' in child}
        if isinstance(value, list):
            if path and path[-1] in ('refs', 'evidence_refs'):
                return sorted({ref if isinstance(ref, str) and ref in allowed else 'invalid_ref' for ref in value})
            return [project(item, node.get('items', {}), (*path, index)) for index, item in enumerate(value)]
        if path in failures:
            return {'invalid': True}
        key = path[-1] if path else None
        if key in ('ref', 'asset_ref', 'claim_ref'):
            return value if isinstance(value, str) and value in allowed else 'invalid_ref'
        if 'enum' in node:
            return value if value in node['enum'] else 'invalid_choice'
        if isinstance(value, str):
            if key == 'quote':
                return value if value and any(value in text for text in origin['materials'].values()) else 'invalid_quote'
            return {'text_present': bool(value.strip())}
        return value

    return seal([project(raw, schema), sorted({canonical(issue) for issue in errors['issues']}), sorted(allowed)])


def _signature(raw, errors, *, stage='summary', origin=None):
    """Recognize objective contract changes; wording is not research progress."""
    if stage == 'peer_update_review':
        phase = errors['review_context']['phase']
        actions = {'request_revision', 'hold', 'maintain' if phase == 'initial' else 'accept_revision'}
        if isinstance(raw, dict):
            action = raw.get('action') if isinstance(raw.get('action'), str) and raw['action'] in actions else '<invalid_action>'
            value = dict(action=action)
            if action == 'request_revision':
                refs = raw.get('refs')
                value['refs'] = (sorted({ref if isinstance(ref, str) and ref in errors['allowed_refs'] else '<invalid_ref>' for ref in refs})
                                 if isinstance(refs, list) else dict(invalid_type=type(refs).__name__))
        else:
            value = dict(invalid_type=type(raw).__name__)
        return seal([value, sorted({canonical({key: issue[key] for key in ('path', 'rule')}) for issue in errors['issues']}),
                     errors['allowed_refs'], errors['review_context']])
    if stage == 'lead':
        return _lead_signature(raw, errors)
    if stage == 'coordination':
        return _coordination_signature(raw, errors)
    if stage == 'stalled_review':
        allowed = set(errors['allowed_task_ids'])
        if isinstance(raw, dict) and raw.get('action') == 'replace_task':
            new_task = raw.get('new_task')
            def refs(values, permitted):
                if not isinstance(values, list):
                    return {'invalid_type': type(values).__name__}
                return sorted({key if isinstance(key, str) and key in permitted else '<invalid_ref>' for key in values})
            if isinstance(new_task, dict):
                # This signature concerns a still-rejected contract. New prose alone
                # cannot repair its unchanged illegal scope; accepted plans keep all prose.
                task = {}
                task['role'] = new_task.get('role') if new_task.get('role') in errors['allowed_roles'] else '<invalid_role>'
                task['refs'] = refs(new_task.get('refs'), errors['allowed_refs'])
                task['depends_on'] = refs(new_task.get('depends_on'), errors['allowed_dependency_task_ids'])
            else:
                task = {'invalid_type': type(new_task).__name__}
            redirects = raw.get('redirects')
            if isinstance(redirects, list):
                redirects = sorted({canonical(dict(task_id=item.get('task_id') if item.get('task_id') in errors['allowed_redirect_task_ids'] else '<invalid_task>',
                                      refs=refs(item.get('refs'), errors['allowed_refs']))) if isinstance(item, dict)
                                    else canonical({'invalid_type': type(item).__name__}) for item in redirects})
            else:
                redirects = {'invalid_type': type(redirects).__name__}
            value = dict(action='replace_task', new_task=task, redirects=redirects)
        elif isinstance(raw, dict):
            targets = raw.get('affected_task_ids')
            if isinstance(targets, list):
                targets = sorted({key if isinstance(key, str) and key in allowed else '<invalid_task>' for key in targets})
            else:
                targets = {'invalid_type': type(targets).__name__}
            value = dict(action='stop_affected' if raw.get('action') == 'stop_affected' else '<invalid_action>', targets=targets)
        else:
            value = dict(invalid_type=type(raw).__name__)
        return seal([value, sorted(canonical(issue) for issue in errors['issues']), errors['allowed_task_facts']])
    if stage == 'task_action':
        return _action_signature(raw, errors, origin)
    if stage in ('primary', 'assistance'):
        return _primary_signature(raw, errors, origin)
    from .team_dispatch_summary import Summary

    schema = Summary.model_json_schema()
    allowed = {item['task_id']: item for item in errors['allowed_task_work']}
    works = {item['work_id'] for item in allowed.values()}
    items = raw.get('items', []) if isinstance(raw, dict) else []

    def stable_path(path):
        path = list(path)
        if len(path) > 1 and path[0] == 'items' and type(path[1]) is int:
            item = items[path[1]] if isinstance(items, list) and path[1] < len(items) else None
            key = item.get('task_id') if isinstance(item, dict) else None
            path[1] = key if isinstance(key, str) and key in allowed else 'unknown_task'
        return tuple(path)

    failures = {stable_path(issue['path']) for issue in errors['issues'] if issue['path']}
    issue_keys = {canonical(dict(path=stable_path(issue['path']), rule=issue['rule'])) for issue in errors['issues']}

    def project(value, node, path=()):
        if '$ref' in node:
            node = schema['$defs'][node['$ref'].rsplit('/', 1)[1]]
        if value is None:
            return None
        if 'anyOf' in node:
            node = next((option for option in node['anyOf'] if option.get('type') != 'null'), {})
            return project(value, node, path)
        if isinstance(value, dict):
            if len(path) == 2 and path[0] == 'items':
                key = value.get('task_id')
                if not isinstance(key, str) or key not in allowed:
                    return {'invalid_task': True}
            result = {}
            for key, child in node.get('properties', {}).items():
                if key in ('reason', 'basis'):
                    continue
                if key in value or 'default' in child:
                    result[key] = project(value.get(key, child.get('default')), child, (*path, key))
            return result
        if isinstance(value, list):
            values = [project(item, node.get('items', {}), (*path, index)) for index, item in enumerate(value)]
            return sorted({canonical(item) for item in values}) if path == ('items',) else values
        if stable_path(path) in failures:
            return {'invalid': True}
        key = path[-1] if path else None
        if (key == 'task_id' or isinstance(key, str) and key.endswith('_task_id')) and value not in allowed:
            return {'invalid_task': True}
        if (key == 'work_id' or isinstance(key, str) and key.endswith('_work_id')) and value not in works:
            return {'invalid_work': True}
        if 'enum' in node and value not in node['enum']:
            return {'invalid': True}
        return value

    return seal([project(raw, schema), sorted(issue_keys), sorted(allowed.values(), key=lambda item: item['task_id'])])


def ticket(project, packet):
    return seal(['precompute_team_repair', project, packet['version'], packet['stage'],
                 packet['request_binding'], packet['binding']])


def _recorded_rejection_basis(errors):
    """Compare frozen diagnostics without reclassifying their original replies."""
    return dict(errors, issues=sorted({canonical(issue) for issue in errors['issues']}))


def replay(db, version, stage, request_binding):
    rows = history(db, version, stage, request_binding)
    if not rows:
        return None
    state = dict(version=version, stage=stage, request_binding=request_binding, status=None, rejections=[], claims=[],
                 claim=None, claim_ticket=None, result=None, head=rows[-1]['binding'], authorized_to_execute=False)
    if stage in ('task_action', 'primary', 'assistance'):
        state['application'] = None
    for row in rows:
        event = row['event']
        if event['op'] == 'rejected' and state['status'] is None:
            if stage in ('primary', 'assistance', 'task_action'):
                legacy={'op','raw','errors','producer','origin'}
                if set(event)==legacy:
                    protocol=ROLE_ORIGIN_V1
                elif set(event)==legacy|{'origin_protocol'} and event['origin_protocol']==ROLE_ORIGIN_V2:
                    protocol=ROLE_ORIGIN_V2
                else:raise ValueError('role rejection has no exact stored origin protocol')
                state['origin_protocol']=protocol
                state['origin'] = _role_origin(event['origin'], version, request_binding, stage=stage,protocol=protocol)
            if stage in ('primary', 'assistance', 'task_action'):
                _origin_receipt(event['producer'], state['origin'])
            else:
                _producer(event['producer'], {'stalled_review': 'review_stalled', 'peer_update_review': 'review_peer_update'}.get(stage, stage))
            state['rejections'].append(dict(binding=row['binding'], raw=event['raw'], errors=event['errors'],
                                             producer=event['producer'], claim_binding=None))
            state['status'] = 'rejected'
        elif event['op'] == 'claim' and state['status'] == 'rejected':
            packet = event['packet']
            if (packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
                    or packet['version'] != version or packet['stage'] != stage
                    or packet['request_binding'] != request_binding
                    or (stage in ('primary', 'assistance', 'task_action') and packet['evidence'] != state['origin'])
                    or packet['rejection_binding'] != state['rejections'][-1]['binding']
                    or event['ticket'] != ticket(packet['project'], packet)):
                raise ValueError('invalid rejection repair claim')
            state['claims'].append(dict(packet=packet, ticket=event['ticket'],
                                        rejection_binding=packet['rejection_binding'], receipt_binding=row['binding']))
            state.update(status='claimed', claim=packet, claim_ticket=event['ticket'], result=None)
        elif event['op'] == 'result' and state['status'] == 'claimed':
            if event['claim_binding'] != state['claim']['binding']:
                raise ValueError('repair result does not match its claim')
            if stage in ('primary', 'assistance', 'task_action'):
                _role_repair_producer(event['producer'], stage, state['origin']['role'], state['claim_ticket'])
            else:
                _producer(event['producer'], 'repair_' + stage, state['claim_ticket'])
            status = event['status']
            if status not in ('accepted', 'hold', 'rejected', 'no_progress'):
                raise ValueError('invalid repair result status')
            if status in ('rejected', 'no_progress'):
                if status == 'no_progress' and not any(
                        _recorded_rejection_basis(prior['errors']) == _recorded_rejection_basis(event['errors'])
                        for prior in state['rejections']):
                    raise ValueError('repair no-progress result differs from prior rejection evidence')
                state['rejections'].append(dict(binding=row['binding'], raw=event['raw'], errors=event['errors'],
                                                 producer=event['producer'], claim_binding=event['claim_binding']))
            state.update(status=status, result=dict(event, binding=row['binding']))
        elif (event['op'] == 'application' and state['status'] == 'accepted'
              and (stage == 'task_action' or stage in ('primary', 'assistance')
                   and is_task_continuation(state.get('origin'), state['result']['raw']))):
            if event['claim_binding'] != state['claim']['binding'] or state['application'] is not None:
                raise ValueError('action application does not match its unique accepted repair')
            if stage in ('primary', 'assistance'):
                validate_task_continuation(state['origin'], state['result']['raw'])
            _application(event['application'], action_kind=next(iter(state['result']['raw'])), raw=state['result']['raw'])
            state['application'] = dict(claim_binding=event['claim_binding'], application=event['application'], binding=row['binding'])
        else:
            raise ValueError('invalid rejection journal sequence')
    return state


def record(db, version, stage, request_binding, *, raw, errors, producer, origin=None):
    _stage(stage)
    if stage in ('primary', 'assistance', 'task_action'):
        existing=replay(db,version,stage,request_binding)
        protocol=existing['origin_protocol'] if existing else ROLE_ORIGIN_V2
        origin = _role_origin(origin, version, request_binding, stage=stage,protocol=protocol)
        if existing is None:
            from . import team_primary_repair,team_assistance_repair,team_action_repair
            domain={'primary':team_primary_repair,'assistance':team_assistance_repair,'task_action':team_action_repair}[stage]
            if domain.base(db,version,origin['task_id'],project=origin['project'])!=origin:
                raise ValueError('new role rejection differs from its actual dispatched source')
    elif origin is not None:
        raise ValueError('this rejection stage does not accept a primary origin')
    errors = _errors(errors, evidence=origin, stage=stage)
    if stage in ('primary', 'assistance', 'task_action'):
        _origin_receipt(producer, origin)
    else:
        _producer(producer, {'stalled_review': 'review_stalled', 'peer_update_review': 'review_peer_update'}.get(stage, stage))
    with team_dispatch._write(db):
        specialist_rounds.initialize(db)
        previous = replay(db, version, stage, request_binding)
        if previous is not None:
            original = previous['rejections'][0]
            if any(original[key] != value for key, value in dict(raw=raw, errors=errors, producer=producer).items()):
                raise ValueError('conflicting original rejection notification')
            if stage in ('primary', 'assistance', 'task_action') and previous['origin'] != origin:
                raise ValueError('conflicting primary origin notification')
            return previous
        event = dict(op='rejected', raw=raw, errors=errors, producer=producer)
        if stage in ('primary', 'assistance', 'task_action'):
            event['origin'] = origin
            event['origin_protocol'] = ROLE_ORIGIN_V2
        _append(db, version, stage, request_binding, [], event)
        return replay(db, version, stage, request_binding)


def _current_role_assignment(value):
    """Remove platform provenance only from declared role assignment containers."""
    text = isinstance(value, str)
    if text:
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if not isinstance(value, dict):
        return value
    result = deepcopy(value)
    for key in ('scope_application', 'input_scope_fingerprint', 'creator_application',
                'progress_binding', 'wake_binding', 'task_note_version', 'predecessor_task_id', 'dependency_bindings',
                'parent_origin', 'source_reply_hash', 'source_value_hash', 'material_content_hashes'):
        result.pop(key, None)
    if 'assignment' in result:
        result['assignment'] = _current_role_assignment(result['assignment'])
    if isinstance(result.get('item'), dict) and 'text' in result['item']:
        result['item']['text'] = _current_role_assignment(result['item']['text'])
    for key in ('peer_replies', 'pending_team_replies', 'dependency_opinions'):
        if isinstance(result.get(key), dict):
            result[key] = {name: _current_role_opinion(item) for name, item in result[key].items()}
    if isinstance(result.get('peer_messages'), dict):
        result['peer_messages'] = {name: [_current_role_opinion(item) for item in items]
                                   for name, items in result['peer_messages'].items()}
    for key in ('peer_revision', 'supplement_revision', 'progress', 'previous', 'upstream', 'wake_receipt'):
        if isinstance(result.get(key), dict):
            result[key] = _current_role_opinion(result[key])
    if isinstance(result.get('coordination_decisions'), list):
        result['coordination_decisions'] = [_current_role_opinion(item)
                                            for item in result['coordination_decisions']]
    return canonical(result) if text else result


def _current_role_opinion(value):
    result = deepcopy(value)
    if not isinstance(result, dict):
        return result
    for key in ('binding', 'request_binding', 'work_id', 'source_work_id', 'source_reply_hash',
                'source_value_hash', 'material_content_hashes', 'permission', 'previous_summary_receipt'):
        result.pop(key, None)
    return result


def _current_role_context(current):
    result = deepcopy(current)
    inputs = result.get('role_inputs', {})
    task = inputs.get('task', inputs)
    if 'materials_ref' in task:
        task['materials_ref'] = dict(source='current.materials')
    if 'minimum_delivery' in task:
        task['minimum_delivery'] = _current_role_assignment(task['minimum_delivery'])
    for key in ('pending_data', 'dependency_opinions'):
        if isinstance(inputs.get(key), dict):
            inputs[key] = {name: _current_role_opinion(item) for name, item in inputs[key].items()}
    if isinstance(inputs.get('data_opinion'), dict):
        inputs['data_opinion'] = _current_role_opinion(inputs['data_opinion'])
    for materials in (result.get('materials', {}), task.get('materials', {})):
        for ref, value in materials.items():
            if ref.startswith(('peer:', 'submission:')):
                opinion = json.loads(value) if isinstance(value, str) else value
                cleaned = _current_role_opinion(opinion)
                materials[ref] = canonical(cleaned) if isinstance(value, str) else cleaned
    for context in (result.get('confirmed_research_context'), inputs.get('confirmed_research_context')):
        if isinstance(context, dict):
            for key in ('clarifications', 'delivery_intents'):
                if isinstance(context.get(key), list):
                    context[key] = [_current_role_opinion(item) for item in context[key]]
    return result


def _claim_body(project, version, stage, request_binding, rejection, attempt, base_request, *,
                origin_protocol=ROLE_ORIGIN_V2, share_materials=False, role_context=False):
    if stage == 'peer_update_review':
        required = {'original_claim_binding', 'project', 'version', 'phase', 'source', 'new_work_id', 'revision_binding',
                    'dispatch_binding', 'reopen', 'held_decision', 'revision_decision', 'task', 'question', 'minimum_delivery', 'old_work', 'new_work',
                    'selected_updates', 'materials', 'source_versions', 'instruction', 'schema'}
        if (not isinstance(base_request, dict) or set(base_request) != required
                or base_request['original_claim_binding'] != request_binding or base_request['version'] != version
                or base_request['project'] != project):
            raise ValueError('repair base does not match its original peer update review')
        evidence = base_request
        instruction = (base_request['instruction'] + '\n这是同一批更新、同一阶段的负责人本人返修。根据原工作件、实际更新和safe_errors自主修订。'
                       '保留本阶段schema：initial可维持/请求局部复核/暂留，targeted可接受修订/再次请求局部复核/暂留。'
                       '暂留必须输出action:hold及reason/reopen_when。'
                       'request_revision的refs须显式覆盖全部已审输入；可改变原判断，不能把换措辞当合同进展。'
                       '不复述原坏回件，不代用户批准计算、启动或结项。')
    elif stage == 'task_action':
        evidence = _role_origin(base_request, version, request_binding, stage=stage,protocol=origin_protocol)
        if base_request['action_kind'] == 'ask_role':
            instruction = base_request['instruction'] + '\n这是同一任务中本人协助请求动作的返修。只按当前已审材料、已登记职责及 safe_errors 自主修订。'
            instruction += ('输出完整 {ask_role:{role,question,decision_use,refs,continuation}}，由你选择谁能核查具体问题以及回信怎样改变下一步。'
                            'continuation 可为 null 或本人可独立继续的合法进度；不借修订扩大材料权限，不自造同事请求ID。'
                            '不重发原成功票，不改写同事回件；后续请求的真实原点是这张本人新修订票。'
                            '也可输出 {hold:true,reason,reopen_when} 暂留本人和负责人处理。'
                            '不复述旧错误原文，不代用户批准计算、启动或结项。')
        elif base_request['action_kind'] == 'coordination_request':
            instruction = base_request['instruction'] + '\n这是同一任务中本人协调请求动作的返修。只按原已审材料及 safe_errors 中的已登记任务自主修订。'
            instruction += ('输出完整 {coordination_request:{kind,requirement,impact,related_task_ids,refs}}，具体说明需要负责人裁决什么以及如何影响下一步。'
                            '你只提出协调需求，任务优先级、依赖和停止仍由负责人决定，不自造任务ID。'
                            '也可输出 {hold:true,reason,reopen_when} 暂留本人和负责人处理。'
                            '不复述旧错误原文，不代用户批准计算、启动或结项。')
        else:
            instruction = base_request['instruction'] + '\n这是同一任务中本人进度动作的返修。只按当前已审材料、本人已发协助请求及 safe_errors 自主修订。'
            instruction += ('输出完整 {task_progress:{...}}，由你说明未决问题、新办法与结果如何改变下一步。'
                            '只有 continue 或有具体接回条件的 wait；不能自造同事请求ID。'
                            '不重发原成功票，不改写同事回件；这一步形成进度记录而不是最终研究成果。'
                            '也可输出 {hold:true,reason,reopen_when} 暂留本人和负责人处理。'
                            '不复述旧错误原文，不代用户批准计算、启动或结项。')
        if base_request['action_kind'] != 'task_progress' and allows_task_continuation(evidence):
            instruction += ('也可输出 task_progress，next_action=continue、wait_for=null，说明未决问题、新办法与决策用途，'
                            '回到原任务使用原有工具补证；原失败动作不会因此执行或计作成功。')
    elif stage in ('primary', 'assistance'):
        evidence = _role_origin(base_request, version, request_binding, stage=stage,protocol=origin_protocol)
        instruction = base_request['instruction'] + ('\n这是同一具体任务的原角色本人返工。按当前已审材料和 safe_errors '
            '修订终态意见，或选择 task_progress 继续原任务补证。'
            if allows_task_continuation(evidence) else '\n这是同一具体任务的原角色本人返工。只按当前已审材料和 safe_errors 修订原普通终态回件。')
        if stage == 'assistance':
            instruction += '这是原协助请求的 PeerAnswer 返修，保留原请求与失败消息，以本人有效答复补充同事所需依据。'
        if any(issue['rule'] == 'repeated_tool_intent' for issue in rejection['errors']['issues']):
            instruction += '本次请求与已返回工具结果的请求相同，未重复执行。请根据既有结果说明尝试、可确认的范围与缺口；需要调整方法、改派或获得新依据时可提交 hold 交负责人处置。'
        blocked_observations = _observation_references(rejection['raw'], rejection['errors'])
        if blocked_observations:
            instruction += ('这些引用不能填入 observed 的顶层 refs：' + canonical(blocked_observations)
                            + '。可在 limits 中据实说明材料、工具或证据的限制。若没有可支撑观测的材料，填 observed=null、refs=[]。')
        if any(issue['rule'] == 'challenge_citation' for issue in rejection['errors']['issues']):
            instruction += ('质疑回件的 quote 必须逐字出现在 claim_ref 对应的当前材料中，basis.quote 必须逐字出现在 '
                            'basis.ref 对应的材料中，两键均须列入 refs。证据不足时可保留未知判断。')
        instruction += ('不重问已成功返回的原票，不代同事改答案；由你判断原研究意见应怎样改变。'
                        '引用只能使用当前材料键，题意不能当观测，不输出未获准工具或计算动作。'
                        '也可输出 {hold:true,reason,reopen_when} 暂留原角色和负责人处理；暂挂或无进展不是研究结项。'
                        '不复述旧错误原文，不代用户批准计算、启动或结项。')
    elif stage == 'stalled_review':
        if (not isinstance(base_request, dict)
                or not {'original_claim_binding', 'project', 'version', 'source', 'dispatch_binding', 'task_kind', 'action_kind', 'peer_context', 'peer_share_scope', 'question', 'minimum_delivery',
                        'materials', 'source_versions', 'tasks', 'affected_task_ids', 'schema', 'instruction'} <= base_request.keys()
                or base_request['original_claim_binding'] != request_binding or base_request['version'] != version
                or base_request['project'] != project):
            raise ValueError('repair base does not match its original stalled review')
        evidence = base_request
        instruction = base_request['instruction'] + '\n这是同一停滞处置的负责人本人返修。根据实际任务、阶段来源和 safe_errors 自主决定。'
        if base_request['task_kind'] == 'assistance':
            instruction += ('按当前 schema 给恰好停止原helper的 stop_affected 或同一请求的 replace_task；redirects必须为空。'
                            'new_task七字段由你给，approach/decision_use说明不同办法与用途，不改父任务原票。'
                            '必须核完整owner输入在peer_share_scope内，除_question外由新refs显式覆盖；'
                            '具体共享缺项可直接比较evidence.materials与peer_share_scope，不截断finding或默扩权限。')
        else:
            instruction += ('按当前 schema 给完整 stop_affected 或 replace_task 决定，可改变原实质安排。'
                            '替换时由你填完整 new_task 和明确 redirects，在 approach/decision_use 说明不同办法及结果用途，在 reason 说明纠正依据。')
        instruction += ('不编辑独立、在途或已提交任务。可输出 {hold:true,reason,reopen_when} 暂留本人处置。'
                        '不复述旧拒件原文，不把合同无进展当研究方法穷尽，不代用户批准计算、启动或结项。')
    elif stage == 'coordination':
        if (not isinstance(base_request, dict)
                or not {'original_claim_binding', 'case_id', 'version', 'question', 'materials', 'source_versions',
                        'tasks', 'task_order', 'schema', 'instruction'} <= base_request.keys()
                or base_request['original_claim_binding'] != request_binding or base_request['version'] != version):
            raise ValueError('repair base does not match the original coordination claim')
        evidence = base_request
        instruction = base_request['instruction'] + '\n这是同一协调案件的负责人本人返工。根据当前参与任务的真实状态、阶段来源及 safe_errors 自主决定。'
        instruction += ('给完整 Decision，可以改变原安排；在 reason 说明纠正依据、新办法及其怎样改变下一步。'
                        '在途或已提交任务不能被编辑，成为依赖目标不等于需要编辑；不扩大专员的材料权限。'
                        '也可输出 {hold:true,reason,reopen_when} 暂留负责人处理。'
                        '不复述旧错误原文，不把返工或无进展当研究结项，不代用户批准计算、启动或结项。')
    elif stage == 'lead':
        if (not isinstance(base_request, dict)
                or not {'question', 'materials', 'review_version', 'schema', 'instruction'} <= base_request.keys()
                or seal(base_request) != request_binding or base_request['review_version'] != version):
            raise ValueError('repair base does not match the original lead request')
        evidence = base_request
        instruction = base_request['instruction'] + '\n这是同一首答派工请求的返工。只按当前已审原题、材料和 safe_errors 自主修订。'
        instruction += ('重新给出完整首答和派工，不把材料内容中的名称、指纹或数据集编号当作 refs。'
                        '由你自己说明纠正依据及新安排怎样改变下一步；可以改变原实质判断。'
                        '也可输出 {hold:true,reason,reopen_when} 暂留负责人处置，不把返工或无进展当研究结项。'
                        '不复述旧错误原文，不代用户批准计算、启动或结项。')
    else:
        if (not isinstance(base_request, dict) or not {'evidence', 'schema', 'instruction'} <= base_request.keys()
                or base_request['evidence'].get('binding') != request_binding):
            raise ValueError('repair base does not match the original evidence request')
        evidence = base_request['evidence']
        instruction = base_request['instruction'] + '\n这是同一汇总请求的返工。根据当前有效成果和 safe_errors 自主修订。'
        instruction += ('在你自己的 Summary.reason 中说明纠正依据、采用的不同办法及修订怎样改变下一步；可以改变原实质判断。'
                        '输出完整正常 Summary，或 {hold:true,reason,reopen_when} 明确暂留负责人处理及重开条件。'
                        '不复述旧错误原文，不把返工当研究停止，不代用户批准计算、启动或结项。')
    schema = deepcopy(base_request['schema'])
    if stage != 'peer_update_review':
        definitions = schema.pop('$defs', {})
        schema = dict(oneOf=[schema, Hold.model_json_schema()])
        if definitions:
            schema['$defs'] = definitions
    body = dict(project=project, version=version, stage=stage, request_binding=request_binding,
        rejection_binding=rejection['binding'], parent_claim_binding=rejection['claim_binding'], attempt=attempt,
        base_binding=seal(base_request), evidence=deepcopy(evidence), schema=schema,
        safe_errors=_errors(rejection['errors'], base_request['schema'], evidence, stage=stage), instruction=instruction)
    if share_materials and stage in ('primary', 'assistance', 'task_action'):
        from .peer_material_wire_projection import REPAIR_MATERIALS_REF, has_shared_repair_materials
        if has_shared_repair_materials(evidence):
            body['repair_materials_protocol'] = REPAIR_MATERIALS_REF
    if role_context and stage in ('primary', 'assistance', 'task_action'):
        from app.api.research_role_transport import _Provider
        projected = json.loads(_Provider._messages(body)[1]['content'])['evidence']
        current = {key: deepcopy(projected[key]) for key in (
            'question', 'role', 'materials', 'role_inputs', 'reply_schema', 'confirmed_research_context',
            'reference_purposes', 'action_kind', 'existing_peer_requests', 'existing_team_tasks', 'method_resume')
            if key in projected}
        if 'role_inputs' not in current:
            current['role_inputs'] = deepcopy(projected['reply_packet']['inputs'])
        current = _current_role_context(current)
        body['role_context'] = dict(current=current, problems=deepcopy(body['safe_errors']))
    return body


def prepare(db, version, stage, request_binding, *, base_request, project):
    _stage(stage)
    with team_dispatch._write(db):
        state = replay(db, version, stage, request_binding)
        if state is None:
            raise ValueError('repair requires an existing rejection')
        if stage in ('primary', 'assistance', 'task_action') and base_request != state['origin']:
            raise ValueError('primary repair base differs from its frozen origin')
        if stage == 'coordination' and state['claim'] is not None:
            if base_request['case_id'] != state['claim']['evidence']['case_id']:
                raise ValueError('coordination repair base changed case')
        if stage == 'stalled_review' and state['claim'] is not None and base_request['source'] != state['claim']['evidence']['source']:
            raise ValueError('stalled repair base changed its original source')
        if state['status'] == 'claimed':
            frozen = state['claim']['evidence'] if stage in ('coordination', 'stalled_review', 'peer_update_review') else base_request
            return require_current_claim(db, version, stage, request_binding, state['claim'], frozen)
        if state['status'] in ('accepted', 'hold', 'no_progress'):
            return None
        body = _claim_body(project, version, stage, request_binding, state['rejections'][-1],
                           len(state['claims']) + 1, base_request, origin_protocol=state.get('origin_protocol',ROLE_ORIGIN_V2),
                           share_materials=True, role_context=True)
        if stage == 'primary':
            from . import method_repair_trial_context
            body = method_repair_trial_context.apply(
                body, method_repair_trial_context.build(db, version, base_request))
        packet = dict(body, binding=seal(body))
        rows = history(db, version, stage, request_binding)
        _append(db, version, stage, request_binding, rows, dict(op='claim', packet=packet, ticket=ticket(project, packet)))
        return packet


def require_current_claim(db, version, stage, request_binding, packet, base_request):
    state = replay(db, version, stage, request_binding)
    saved = next((claim for claim in state['claims'] if claim['packet']['binding'] == packet['binding']), None) if state else None
    if saved is None or saved['packet'] != packet:
        raise ValueError('repair packet differs from its exact recorded claim')
    rejection = next(item for item in state['rejections'] if item['binding'] == packet['rejection_binding'])
    body = _claim_body(packet['project'], version, stage, request_binding, rejection, packet['attempt'], base_request,
                       origin_protocol=state.get('origin_protocol',ROLE_ORIGIN_V2),
                       share_materials='repair_materials_protocol' in packet)
    if 'method_trial_context' in packet:
        from . import method_repair_trial_context
        if stage != 'primary':
            raise ValueError('method trial context requires an original primary repair')
        body = method_repair_trial_context.apply(
            body, method_repair_trial_context.build(db, version, base_request))
    # The exact stored claim already seals its role-facing presentation. Recheck
    # actionable inputs without re-rendering that immutable presentation.
    expected = {key: value for key, value in packet.items() if key not in ('binding', 'role_context')}
    if body != expected:
        raise ValueError('repair base or safe claim inputs changed')
    return packet


def receive(db, version, stage, request_binding, *, binding, raw, producer, status, errors=None):
    _stage(stage)
    if status not in ('accepted', 'rejected', 'hold'):
        raise ValueError('invalid repair reception status')
    with team_dispatch._write(db):
        state = replay(db, version, stage, request_binding)
        saved_claim = next((claim for claim in state['claims'] if claim['packet']['binding'] == binding), None) if state else None
        if saved_claim is None:
            raise ValueError('repair result has no exact claim')
        origin = (state['origin'] if stage in ('primary', 'assistance', 'task_action') else
                  saved_claim['packet']['evidence'] if stage in ('stalled_review', 'peer_update_review') else None)
        if stage in ('primary', 'assistance', 'task_action'):
            _role_repair_producer(producer, stage, origin['role'], saved_claim['ticket'])
        else:
            _producer(producer, 'repair_' + stage, saved_claim['ticket'])
        rows = history(db, version, stage, request_binding)
        previous = next((row['event'] for row in rows if row['event']['op'] == 'result'
                         and row['event']['claim_binding'] == binding), None)
        if previous is not None:
            received = dict(op='result', claim_binding=binding, raw=raw, producer=producer, status=status)
            if status == 'rejected':
                received['errors'] = _errors(errors, evidence=origin, stage=stage)
            recorded = dict(previous)
            if recorded['status'] == 'no_progress':
                recorded['status'] = 'rejected'
            if received != recorded:
                raise ValueError('conflicting repair result for the same claim')
            return state
        if state['status'] != 'claimed' or state['claim']['binding'] != binding:
            raise ValueError('repair result has no outstanding exact claim')
        if status == 'hold':
            if stage == 'peer_update_review':
                from .team_peer_update_review import Hold as PeerHold
                PeerHold.model_validate(raw)
            else:
                Hold.model_validate(raw)
        elif status == 'accepted':
            if stage == 'peer_update_review':
                from .team_peer_update_review import _decision
                if _decision(origin, raw)['action'] == 'hold':
                    raise ValueError('peer review hold is not an accepted application')
            elif stage == 'task_action':
                _validate_action(origin, raw)
            elif stage in ('primary', 'assistance'):
                if is_task_continuation(origin, raw):
                    validate_task_continuation(origin, raw)
                elif stage == 'assistance':
                    from .team_consultation import PeerAnswer
                    answer = PeerAnswer.model_validate(raw)
                    if set(answer.refs) - set(origin['materials']):
                        raise ValueError('peer repair exceeds its original material scope')
                else:
                    from .specialist_skills import read_role_result
                    if (origin['role'] == 'data' and isinstance(raw, dict) and raw.get('observed') is not None
                            and isinstance(raw.get('refs'), list) and {'_question', 'alignment'} & {ref for ref in raw['refs'] if isinstance(ref, str)}):
                        raise ValueError('research intent is not observational evidence')
                    read_role_result(origin['reply_packet'], raw, issued_packet=origin['reply_packet'])
            elif stage == 'coordination':
                from .team_coordination import Decision
                Decision.model_validate(raw)
            elif stage == 'stalled_review':
                from .team_stalled_review import require_decision
                require_decision(origin, raw)
            elif stage == 'lead':
                from app.api.research_metadata_jobs import compile_jobs
                base = saved_claim['packet']['evidence']
                compile_jobs(base['question'], raw, review_version=base['review_version'], allowed_refs=base['materials'])
            else:
                from .team_dispatch_summary import Summary
                Summary.model_validate(raw)
        event = dict(op='result', claim_binding=binding, raw=raw, producer=producer, status=status)
        if status == 'rejected':
            errors = _errors(errors, evidence=origin, stage=stage)
            event['errors'] = errors
            if any(prior['claim_binding'] != binding and _signature(prior['raw'], prior['errors'], stage=stage, origin=origin) == _signature(raw, errors, stage=stage, origin=origin)
                   for prior in state['rejections']):
                event['status'] = 'no_progress'
        _append(db, version, stage, request_binding, rows, event)
        return replay(db, version, stage, request_binding)


def _application(value, *, action_kind, raw):
    if not isinstance(value, dict):
        raise ValueError('action application requires its exact action records')
    if action_kind == 'task_progress':
        if set(value) != {'kind', 'binding', 'progress_binding'} or value['kind'] != 'checkpoint':
            raise ValueError('progress application requires its exact checkpoint records')
        hashes = ('binding', 'progress_binding')
    elif action_kind == 'ask_role':
        required = {'kind', 'binding', 'request_id', 'assistance_task_id', 'dispatch_binding', 'checkpoint_binding', 'progress_binding'}
        if set(value) != required or value['kind'] != 'ask_role':
            raise ValueError('ask application requires its exact peer request records')
        hashes = ('binding', 'request_id', 'assistance_task_id', 'dispatch_binding')
        continuation = raw['ask_role']['continuation'] is not None
        if (value['checkpoint_binding'] is not None) != continuation or (value['progress_binding'] is not None) != continuation:
            raise ValueError('ask continuation application differs from its actual checkpoint records')
        if continuation:
            hashes += ('checkpoint_binding', 'progress_binding')
    elif action_kind == 'coordination_request':
        if set(value) != {'kind', 'binding', 'case_id'} or value['kind'] != 'coordination_request':
            raise ValueError('coordination action requires its exact request and case records')
        hashes = ('binding', 'case_id')
    else:
        raise ValueError('action application kind is not implemented')
    if any(not isinstance(value[key], str) or not re.fullmatch('[a-f0-9]{64}', value[key]) for key in hashes):
        raise ValueError('action application records require exact bindings')
    return value


def record_application(db, version, stage, request_binding, *, binding, application):
    """Bind a successful action to its records in the caller's atomic transaction."""
    if stage not in ('task_action', 'primary', 'assistance'):
        raise ValueError('application recording is not implemented for this rejection stage')
    with team_dispatch._write(db):
        state = replay(db, version, stage, request_binding)
        if state is None or state['status'] != 'accepted' or state['claim']['binding'] != binding:
            raise ValueError('action application requires its exact accepted repair')
        if stage in ('primary', 'assistance'):
            validate_task_continuation(state['origin'], state['result']['raw'])
        _application(application, action_kind=next(iter(state['result']['raw'])), raw=state['result']['raw'])
        if state['application'] is not None:
            if state['application']['claim_binding'] != binding or state['application']['application'] != application:
                raise ValueError('conflicting application for the same action repair')
            return state
        _append(db, version, stage, request_binding, history(db, version, stage, request_binding),
                dict(op='application', claim_binding=binding, application=application))
        return replay(db, version, stage, request_binding)
