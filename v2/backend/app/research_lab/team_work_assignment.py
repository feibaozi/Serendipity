"""Owner-authored primary work, bound to its actual frozen business input."""
from copy import deepcopy
from graphlib import TopologicalSorter
import json
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.api.research_metadata_jobs import MethodTaskJob, ReviewedMethodTaskJob, RESEARCH_CONTINUATION_POLICY, effective_dispatch_policy, reject_review_dependencies
from .planning import Contract, canonical, seal
from . import specialist_rounds, team_dispatch as team, team_workspace as ws


SCOPE_PROTOCOL = 'owner_assignment_scope_v1'
TASK_MATERIAL_PROTOCOL = 'owner_task_materials_v1'
SYSTEM_CONTEXT_REFS = frozenset(('_question', 'intent_confirmation', 'research_intent', 'team_capabilities'))
ASSIGNMENT_ACTION_PROTOCOL = 'owner_assign_work_v2'
ASSIGNMENT_EVENT = 'owner_tasks_assigned'
HISTORICAL_EVENT = 'owner_work_assigned'
ASSIGNMENT_STAGES = frozenset(('summary', 'coordination', 'peer_update_review', 'supplement_review', 'stalled_review'))


def normalize_task(task, *, successor=False, assistance=False):
    """Bind platform bookkeeping and the agreed role duty, never select research."""
    if not isinstance(task, dict):
        return task
    task = deepcopy(task)
    if task.get('refs') == []:
        task['refs'] = ['_question']
    task.setdefault('refs', ['_question'])
    task.setdefault('depends_on', [])
    delivery = None
    if task.get('role') == 'method':
        delivery = 'candidate' if assistance else 'validated_method'
    task.setdefault('method_delivery', delivery)
    if successor:
        task.setdefault('approach', None)
        task.setdefault('decision_use', None)
    return task


def normalize_tasks(tasks, packet):
    if not isinstance(tasks, list):
        return tasks
    occupied = set()

    def collect(value):
        if isinstance(value, dict):
            if isinstance(value.get('task_ref'), str):
                occupied.add(value['task_ref'])
            for field, child in value.items():
                if field not in ('materials', 'schema'):
                    collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(packet['current_business_request'])
    collect(tasks)
    result = []
    number = 1
    for value in tasks:
        task = normalize_task(value)
        if isinstance(task, dict) and 'task_ref' not in task:
            while 'task-' + str(number) in occupied:
                number += 1
            task['task_ref'] = 'task-' + str(number)
            occupied.add(task['task_ref'])
            number += 1
        result.append(task)
    return result


def normalize_action(packet, raw):
    if packet.get('task_material_protocol') != TASK_MATERIAL_PROTOCOL:
        return raw
    if not isinstance(raw, dict):
        return raw
    result = deepcopy(raw)
    stage = packet['stage_origin']['stage']
    if stage == 'lead' and isinstance(result.get('business_decision'), dict):
        body = result['business_decision']
        if isinstance(body.get('assignments'), list):
            body['assignments'] = normalize_tasks(body['assignments'], packet)
    elif isinstance(result.get('assign_work'), dict):
        body = result['assign_work']
        if isinstance(body.get('tasks'), list):
            body['tasks'] = normalize_tasks(body['tasks'], packet)
    elif stage == 'stalled_review' and isinstance(result.get('business_decision'), dict):
        body = result['business_decision']
        if body.get('action') == 'replace_task':
            body['new_task'] = normalize_task(body.get('new_task'), successor=True,
                assistance=packet['current_business_request']['task_kind'] == 'assistance')
            body.setdefault('redirects', [])
            if isinstance(body['redirects'], list):
                for redirect in body['redirects']:
                    if isinstance(redirect, dict) and 'refs' not in redirect:
                        target = next((task for task in packet['current_business_request']['tasks']
                                       if task['task_id'] == redirect.get('task_id')), None)
                        if target is not None:
                            redirect['refs'] = list(target['refs'])
    return result


def task_definition_schema(schema):
    """The actual new wire advertises the same defaults receive will bind."""
    for name in ('TaskJob','MethodTaskJob','SuccessorTask','MethodSuccessorTask'):
        definition=schema['$defs'].get(name)
        if definition is None:
            continue
        definition['required']=[key for key in definition.get('required',[]) if key in ('role','goal','completion_criteria')]
        properties=definition['properties']
        for key,value in [('refs',['_question']),('depends_on',[])]:
            properties[key]['default']=value
        properties['refs']['minItems'] = 0
        if 'task_ref' in properties:
            properties['task_ref']['description']='Optional readable task name, useful for distinguishing multiple tasks for the same role. Platform creates a stable name when omitted; never copy hashes or versions.'
        if 'method_delivery' in properties:
            properties['method_delivery']['description']='Main method task defaults to validated_method: design and controlled trial, or an evidenced blocker. Explicit candidate requests a candidate only. Other roles need not supply null; assistance remains PeerAnswer.'
        for key in ('approach','decision_use'):
            if key in properties:
                properties[key]=dict(anyOf=[dict(type='string',minLength=1,pattern=r'\S'),dict(type='null')],default=None,
                    description='Optional authored explanation when changing the research approach is itself the decision.')
    for name in ('ReplaceDecision','MethodReplaceDecision'):
        if name in schema['$defs']:
            definition=schema['$defs'][name]
            definition['required']=[key for key in definition['required'] if key!='redirects']
            definition['properties']['redirects']['default']=[]
    if 'Redirect' in schema['$defs']:
        definition=schema['$defs']['Redirect']
        definition['required']=[key for key in definition['required'] if key!='refs']
        definition['properties']['refs']['description']='Omit to retain this task\'s own attachments. Selecting a dependency does not grant its source-data permission.'
    return schema


def scope_protocol(packet):
    protocol = packet.get('assignment_scope_protocol')
    if protocol is not None and (protocol != SCOPE_PROTOCOL
            or packet['stage_origin']['stage'] not in ASSIGNMENT_STAGES
            or not enabled(packet['materials'])):
        raise ValueError('invalid owner assignment scope protocol')
    return protocol



def context(db, version, packet, *, dispatch_binding=None):
    """Compile visible task identities from this business request, never all tasks."""
    business = packet['current_business_request']
    stage = packet['stage_origin']['stage']
    if stage not in ASSIGNMENT_STAGES or business.get('stage', 'coordination') != stage:
        raise ValueError('assignment requires an actual supported owner business stage')
    if stage == 'summary':
        visible = [item['task_id'] for item in business['evidence']['items']]
        anchor = business['evidence']['round_head']
    elif stage in ('coordination', 'stalled_review'):
        visible = [item['task_id'] for item in business['tasks']]
        anchor = business['dispatch_binding']
    elif stage == 'peer_update_review':
        visible = [business['source']['task_id']]
        anchor = business['dispatch_binding']
    else:
        visible = [business['task_id']]
        # Supplements expose one previously completed branch, not a global graph.
        anchor = dispatch_binding
    rows = team._history(db, version)
    if anchor is None:
        anchor = rows[-1]['binding']
    matches = [i for i, row in enumerate(rows) if row['binding'] == anchor]
    if len(matches) != 1:
        raise ValueError('assignment needs its exact dispatch prefix')
    state = team._state(rows[:matches[0] + 1])
    tasks = {}
    for task_id in sorted(set(visible)):
        task = state['tasks'].get(task_id)
        if task is None:
            raise ValueError('assignment business references an absent task')
        tasks[task_id] = {key: deepcopy(task.get(key)) for key in ('kind', 'role', 'refs', 'binding', 'work_id', 'state')}
    return dict(stage_origin=deepcopy(packet['stage_origin']), business_request_binding=business['binding'],
                dispatch_binding=anchor, visible_tasks=tasks)


def require_context(db, version, packet):
    actual = packet.get('assignment_context')
    if actual is None or actual != context(db, version, packet, dispatch_binding=actual.get('dispatch_binding')):
        raise ValueError('assignment context differs from its actual frozen business scope')
    return deepcopy(actual)


def _visible(packet, prefix):
    """Structural context proof; actual owner provenance is checked by apply."""
    actual = packet.get('assignment_context')
    if actual is None:
        # Historical records had only summary evidence. No new writer uses this path.
        if packet['stage_origin']['stage'] != 'summary':
            raise ValueError('assignment requires its actual frozen context')
        return {item['task_id'] for item in packet['current_business_request']['evidence']['items']}
    if (set(actual) != {'stage_origin', 'business_request_binding', 'dispatch_binding', 'visible_tasks'}
            or actual['stage_origin'] != packet['stage_origin']
            or actual['business_request_binding'] != packet['current_business_request']['binding']
            or not isinstance(actual['dispatch_binding'], str) or not actual['dispatch_binding']):
        raise ValueError('assignment context differs from its actual business identity')
    for task_id, visible in actual['visible_tasks'].items():
        task = prefix['tasks'].get(task_id)
        # Dispatch structural replay derives ready/blocked only after all events.
        # The full frozen state is proved by require_context against that prefix;
        # here compare stable identity and submission fields, not derived state.
        if (task is None or set(visible) != {'kind', 'role', 'refs', 'binding', 'work_id', 'state'}
                or any(task.get(key) != value for key, value in visible.items() if key != 'state')):
            raise ValueError('assignment visible task differs from its frozen dispatch prefix')
    return set(actual['visible_tasks'])

def bind_scope(decision, materials, *, task_material_protocol=None):
    """Resolve omitted scope from the owner's already verified complete input."""
    if task_material_protocol not in (None, TASK_MATERIAL_PROTOCOL):
        raise ValueError('unknown task material protocol')
    effective = deepcopy(decision)
    if isinstance(effective, dict) and isinstance(effective.get('tasks'), list):
        for task in effective['tasks']:
            if isinstance(task, dict) and 'refs' not in task:
                task['refs'] = ['_question'] if task_material_protocol else sorted(set(materials) - {'_question'})
    return effective


def bind_primary_scope(decision, materials, task_material_protocol):
    """Bind omitted new first-assignment refs to the question, without choosing evidence."""
    if task_material_protocol != TASK_MATERIAL_PROTOCOL:
        raise ValueError('unknown primary task material protocol')
    effective = deepcopy(decision)
    if isinstance(effective, dict) and isinstance(effective.get('assignments'), list):
        for task in effective['assignments']:
            if isinstance(task, dict) and 'refs' not in task:
                task['refs'] = ['_question']
    return effective


def material_reference_issues(packet, decision):
    """Explain the existing material boundary using only reviewed reference IDs."""
    allowed = set(packet['materials'])
    parents = dict(packet.get('assignment_context', {}).get('visible_tasks', {}))
    parents.update({task['task_ref']: task for task in decision['tasks']})
    issues = []
    for index, task in enumerate(decision['tasks']):
        refs = set(task['refs'])
        path = ['assign_work', 'tasks', index, 'refs']
        if refs - allowed:
            issues.append(dict(path=path, rule='material_references'))
        elif packet.get('task_material_protocol') is None and allowed - {'_question'} - refs:
            issues.append(dict(path=path, rule='complete_material_references'))
        elif packet.get('task_material_protocol') is None:
            missing = set()
            for parent in task['depends_on']:
                if parent in parents:
                    missing.update(set(parents[parent]['refs']) - {'_question'} - refs)
            if missing:
                issue = dict(path=path, rule='dependency_material_scope')
                if missing & allowed:
                    issue['required_refs'] = sorted(missing & allowed)
                issues.append(issue)
    return issues


def schema_validation_issues(invalid, decision, fields):
    """Project known cross-field constraints without echoing rejected text."""
    issues = []
    for error in invalid.errors(include_input=False, include_url=False):
        location = list(error['loc'])
        path = ['assign_work', *[part if type(part) is int or part in fields else 'unknown_field' for part in location]]
        message = str(error.get('ctx', {}).get('error', ''))
        if (error['type'] == 'value_error' and message == 'method delivery is required exactly for method assignments'
                and len(location) == 2 and location[0] == 'tasks' and type(location[1]) is int):
            task = decision['tasks'][location[1]]
            issues.append(dict(path=[*path, 'method_delivery'], rule='method_delivery_role',
                expected=['candidate', 'validated_method'] if task['role'] == 'method' else None))
        else:
            issues.append(dict(path=path, rule='schema_validation'))
    return issues


def material_repair_guidance(packet, raw):
    """A new claim can explain an old rejection without changing that receipt."""
    if (packet.get('task_material_protocol') != TASK_MATERIAL_PROTOCOL
            or not isinstance(raw, dict) or set(raw) != {'assign_work'}):
        return ''
    try:
        decision = bind_scope(raw['assign_work'], packet['materials'], task_material_protocol=TASK_MATERIAL_PROTOCOL)
        decision = parse_decision(decision, action_protocol=packet.get('assignment_action_protocol'),
                                  progress_protocol=packet.get('progress_protocol'))
    except ValidationError as invalid:
        # Old receipts remain immutable; only the next actual claim explains them.
        from . import team_rejection
        fields = team_rejection.schema_fields(decision_model(packet.get('assignment_action_protocol'),
            packet.get('progress_protocol')).model_json_schema())
        issues = schema_validation_issues(invalid, decision, fields)
        specific = [issue for issue in issues if issue['rule'] != 'schema_validation']
        if specific:
            return (' 本次按现行派工契约复核上次提交，字段约束诊断：' + canonical(specific)
                    + '。请自行修正后提交完整动作。')
        return ''
    except (ValueError, KeyError, TypeError):
        return ''
    issues = material_reference_issues(packet, decision)
    if not issues:
        return ''
    return (' 本次按现行派工契约复核上次提交，材料边界诊断：' + canonical(issues)
            + '。refs只选择任务需要的已获准材料；depends_on所选父任务的材料范围也须在本任务refs内。'
              '由你决定补齐引用或调整依赖，再提交完整动作。')


class AssignmentContinuation(Contract):
    """An authored wait targets the children published by this assignment."""
    summary: str = Field(min_length=1)
    evidence_refs: list[str]
    unresolved: str = Field(min_length=1)
    next_action: Literal['continue','wait']
    wait_for: None = None

    @model_validator(mode='after')
    def concrete_progress(self):
        if not self.summary.strip() or not self.unresolved.strip():
            raise ValueError('assignment progress requires concrete authored work and unresolved scope')
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError('duplicate assignment progress evidence')
        return self


class AssignWork(Contract):
    reason: str = Field(min_length=1)
    tasks: list[MethodTaskJob] = Field(min_length=1)
    continuation: AssignmentContinuation | None = None

    @model_validator(mode='after')
    def concrete_work(self):
        if not self.reason.strip():
            raise ValueError('assigned work requires a concrete reason')
        refs = [task.task_ref for task in self.tasks]
        if len(refs) != len(set(refs)):
            raise ValueError('duplicate assigned task reference')
        for task in self.tasks:
            if (not all(value.strip() for value in (task.task_ref, task.goal, task.completion_criteria))
                    or len(task.refs) != len(set(task.refs)) or any(not ref.strip() for ref in task.refs)
                    or len(task.depends_on) != len(set(task.depends_on))):
                raise ValueError('assigned task requires a concrete unique contract')
        return self


class ReviewedAssignWork(AssignWork):
    tasks: list[ReviewedMethodTaskJob] = Field(min_length=1)


def decision_model(action_protocol=None, progress_protocol=None, *, reviewed=False):
    if action_protocol not in (None, ASSIGNMENT_ACTION_PROTOCOL):
        raise ValueError('unknown owner assignment action protocol')
    if progress_protocol not in (None,team.TASK_PROGRESS_PROTOCOL):
        raise ValueError('unknown task progress protocol')
    from . import team_assignment_history as historical
    if action_protocol is None:
        models = (historical.AssignWork,historical.ReviewedAssignWork)
    elif progress_protocol is None:
        models = (historical.SlimAssignWork,historical.ReviewedSlimAssignWork)
    else:
        models = (AssignWork,ReviewedAssignWork)
    return models[1] if reviewed else models[0]


def parse_decision(decision, *, action_protocol=None, progress_protocol=None, historical=False):
    if not historical:
        reject_review_dependencies(decision, 'tasks')
    reviewed = any('review_dependencies' in task for task in decision.get('tasks', []) if isinstance(task, dict))
    return decision_model(action_protocol,progress_protocol,reviewed=reviewed).model_validate(decision).model_dump()


def enabled(materials):
    return effective_dispatch_policy(materials) == RESEARCH_CONTINUATION_POLICY


def plan(version, packet, decision, scope, prefix, *, historical=False):
    """Pure compilation using the original dispatch prefix, never current states."""
    if scope_protocol(packet) == SCOPE_PROTOCOL:
        decision = bind_scope(decision, scope['materials'], task_material_protocol=packet.get('task_material_protocol'))
    action_protocol = packet.get('assignment_action_protocol')
    decision = parse_decision(decision, action_protocol=action_protocol,progress_protocol=packet.get('progress_protocol'),
                              historical=historical and 'intent_confirmation' not in scope['materials'])
    business = packet['current_business_request']
    if (packet['stage_origin']['stage'] not in ASSIGNMENT_STAGES
            or business.get('stage', 'coordination') != packet['stage_origin']['stage']
            or not enabled(scope['materials']) or set(scope) != {'materials', 'source_versions', 'input_origins'}
            or set(scope['materials']) != set(scope['source_versions'])
            or any(packet[key] != scope[key] for key in scope)):
        raise ValueError('assigned work requires its full actual continuation summary input')
    by_ref = {task['task_ref']: task for task in decision['tasks']}
    if decision['continuation'] is not None and set(decision['continuation']['evidence_refs']) - set(scope['materials']):
        raise ValueError('assigned work continuation exceeds the actual owner input')
    existing = _visible(packet, prefix)
    identities = {ref: seal(['owner_assigned_task', version, packet['owner_work_id'], packet['binding'], ref])
                  for ref in by_ref}
    if set(by_ref) & existing or set(identities.values()) & set(prefix['tasks']):
        raise ValueError('assigned task identity conflicts with an actual task')
    graph, assignments = {}, []
    material_protocol = packet.get('task_material_protocol')
    if material_protocol not in (None, TASK_MATERIAL_PROTOCOL):
        raise ValueError('unknown task material protocol')
    complete = set(scope['materials']) - {'_question'}
    for task in decision['tasks']:
        if ((material_protocol is None and not complete <= set(task['refs']))
                or set(task['refs']) - set(scope['materials'])):
            raise ValueError('assigned task must cover the complete actual owner input')
        if (task['task_ref'] in task['depends_on']
                or set(task['depends_on']) - set(by_ref) - existing):
            raise ValueError('assigned task dependencies require actual summary tasks or this batch')
        parents = []
        for parent in task['depends_on']:
            if parent in by_ref:
                if material_protocol is None and set(by_ref[parent]['refs']) - {'_question'} - set(task['refs']):
                    raise ValueError('assigned dependency exceeds task material scope')
                parents.append(identities[parent])
            else:
                job = prefix['tasks'].get(parent)
                if (job is None or job['kind'] != 'primary' or job['state'] == 'stopped'
                        or (material_protocol is None and set(job['refs']) - {'_question'} - set(task['refs']))):
                    raise ValueError('assigned dependency is not a visible actual primary task')
                parents.append(parent)
        identity = identities[task['task_ref']]
        graph[identity] = parents
        body = dict(task_id=identity, goal=task['goal'], completion_criteria=task['completion_criteria'],
            boundary='仅在获准材料与角色职责内独立研究；方法角色自行决定方法、合成检验及失败判据，不执行正式研究计算。',
            method_delivery=task['method_delivery'])
        if action_protocol is None:
            from .team_assignment_history import task_body
            body = task_body(decision, identity, task)
        review_dependencies = []
        for parent in task.get('review_dependencies', []):
            review_dependencies.append(identities[parent] if parent in by_ref else parent)
        assignments.append(dict(task_id=identity, task_ref=task['task_ref'], role=task['role'], goal=task['goal'],
            completion_criteria=task['completion_criteria'], assignment=canonical(body), refs=list(task['refs']), depends_on=parents,
            **(dict(review_dependencies=review_dependencies) if 'review_dependencies' in task else {})))
    tuple(TopologicalSorter(graph).static_order())
    # Task labels and prose reasons cannot create another copy of identical work.
    signatures = {}
    def signature(ref):
        if ref not in signatures:
            task = by_ref[ref]
            contract = {key: value for key, value in task.items() if key not in ('task_ref', 'depends_on', 'refs')}
            contract.update(refs=sorted(task['refs']), depends_on=sorted(
                signature(parent) if parent in by_ref else seal(['existing', parent]) for parent in task['depends_on']))
            signatures[ref] = seal(contract)
        return signatures[ref]
    task_signatures = [signature(ref) for ref in by_ref]
    if action_protocol is None:
        from .team_assignment_history import fingerprint as historical_fingerprint
        fingerprint = historical_fingerprint(scope, decision, task_signatures)
    else:
        fingerprint = seal(dict(input_scope={key:scope[key] for key in ('materials','source_versions')}, tasks=sorted(task_signatures)))
    return assignments, fingerprint


def replay(jobs, order, event, row, version):
    """Dispatch's structural replay; database origin proof is checked separately."""
    required = {'op', 'owner_work_id', 'owner_step_binding', 'owner_result_binding', 'producer', 'decision',
                'input_scope', 'assignments', 'item_bindings', 'signature'}
    new = event.get('op') == ASSIGNMENT_EVENT
    if new:
        required.add('assignment_context')
    if 'task_material_protocol' in event:
        if event['task_material_protocol'] != TASK_MATERIAL_PROTOCOL or not new:
            raise ValueError('invalid task material protocol')
        required.add('task_material_protocol')
    if 'assignment_action_protocol' in event:
        if event['assignment_action_protocol'] != ASSIGNMENT_ACTION_PROTOCOL or not new:
            raise ValueError('invalid current assignment action protocol')
        required.add('assignment_action_protocol')
    if 'progress_protocol' in event:
        if event['progress_protocol']!=team.TASK_PROGRESS_PROTOCOL or event.get('assignment_action_protocol')!=ASSIGNMENT_ACTION_PROTOCOL:
            raise ValueError('invalid assignment progress protocol')
        required.add('progress_protocol')
    if (set(event) != required or event['op'] not in (ASSIGNMENT_EVENT, HISTORICAL_EVENT)
            or not enabled(event['input_scope']['materials'])
            or set(event['input_scope']) != {'materials', 'source_versions', 'input_origins'}
            or set(event['input_scope']['materials']) != set(event['input_scope']['source_versions'])):
        raise ValueError('invalid owner primary assignment event')
    decision = parse_decision(event['decision'], action_protocol=event.get('assignment_action_protocol'),
        progress_protocol=event.get('progress_protocol'), historical='intent_confirmation' not in event['input_scope']['materials'])
    if new:
        origin = event['assignment_context']
        packet = dict(owner_work_id=event['owner_work_id'], binding=event['owner_step_binding'],
            stage_origin=origin['stage_origin'], assignment_context=origin,
            current_business_request=dict(stage=origin['stage_origin']['stage'], binding=origin['business_request_binding']),
            **event['input_scope'])
    else:
        packet = dict(owner_work_id=event['owner_work_id'], binding=event['owner_step_binding'],
            stage_origin=dict(stage='summary'), current_business_request=dict(stage='summary',
            evidence=dict(items=[dict(task_id=key) for key in jobs])), **event['input_scope'])
    if 'task_material_protocol' in event:
        packet['task_material_protocol'] = event['task_material_protocol']
    if 'assignment_action_protocol' in event:
        packet['assignment_action_protocol'] = event['assignment_action_protocol']
    if 'progress_protocol' in event:
        packet['progress_protocol'] = event['progress_protocol']
    assignments, fingerprint = plan(version, packet, decision, event['input_scope'], dict(tasks=jobs),
                                    historical=True)
    if (event['assignments'] != assignments or event['signature'] != fingerprint
            or any(job.get('owner_assignment_signature') == fingerprint for job in jobs.values())):
        raise ValueError('owner assignment changed or repeated its task contract')
    if (len(event['assignments']) != len(decision['tasks'])
            or set(event['item_bindings']) != {task['task_id'] for task in event['assignments']}):
        raise ValueError('owner assignment lost its exact task and workspace identities')
    for assignment, spec in zip(event['assignments'], decision['tasks'], strict=True):
        team.assignment_model(assignment).model_validate(assignment)
        identity = seal(['owner_assigned_task', version, event['owner_work_id'], event['owner_step_binding'], spec['task_ref']])
        if identity != assignment['task_id'] or identity in jobs:
            raise ValueError('duplicate or changed owner task identity')
        jobs[identity] = dict(assignment, kind='primary', state='waiting', peer_requests={}, peer_replies={}, peer_messages={},
            parent_origin=None, predecessor_task_id=None, creator=None, creator_application=None, successor_spec=None,
            owner_assignment=row['binding'], owner_assignment_signature=fingerprint,
            input_scope=deepcopy(event['input_scope']), scope_application=row['binding'],
            **(dict(task_material_protocol=event['task_material_protocol']) if 'task_material_protocol' in event else {}))
        order.append(identity)


def _owner(db, version, receipt, *, current):
    from . import team_owner_work as owner
    actual = owner.require_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
    if (actual['output_kind'] != 'assign_work'
            or any(actual[key] != receipt[key] for key in actual if key != 'application')):
        raise ValueError('assignment requires its exact accepted owner result')
    state = owner.replay(db, version, actual['owner_work_id'])
    packet = next(step['packet'] for step in state['steps'] if step['packet']['binding'] == actual['step_binding'])
    owner.require_step(db, version, packet, current=current)
    scope = owner.require_input_scope(db, version, packet)
    if current and (packet.get('assignment_action_protocol') != ASSIGNMENT_ACTION_PROTOCOL
                    or packet.get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL):
        raise ValueError('historical assignment action cannot be newly applied')
    if packet['stage_origin']['stage'] not in ASSIGNMENT_STAGES or not enabled(scope['materials']):
        raise ValueError('assignment requires an authorized owner business stage')
    if 'assignment_context' in packet:
        require_context(db, version, packet)
    return actual, packet, scope


def _origin(event):
    return {key: event[key] for key in ('owner_work_id', 'owner_step_binding', 'owner_result_binding', 'producer')}


def _item(event, assignment):
    identity = assignment['task_id']
    minimal = event.get('task_material_protocol') == TASK_MATERIAL_PROTOCOL
    return dict(op='add_item', target='task/' + identity, task_id=identity, creator=_origin(event),
        input_scope=deepcopy(event['input_scope']), item=dict(kind='open', text=assignment['goal'],
        refs=assignment['refs'], scope_refs=sorted(set(assignment['refs']) | {'_question'}) if minimal else sorted(event['input_scope']['materials']),
        **(dict(task_material_protocol=TASK_MATERIAL_PROTOCOL) if minimal else {})))


def apply(db, version, owner_receipt):
    with team._write(db):
        rows = team._history(db, version)
        prior = [row for row in rows if row['event']['op'] in (ASSIGNMENT_EVENT, HISTORICAL_EVENT)
                 and row['event']['owner_work_id'] == owner_receipt['owner_work_id']
                 and row['event']['owner_step_binding'] == owner_receipt['step_binding']]
        if prior:
            if len(prior) != 1:
                raise ValueError('owner result has multiple assignment applications')
            if (prior[0]['event'].get('assignment_action_protocol')!=ASSIGNMENT_ACTION_PROTOCOL
                    or prior[0]['event'].get('progress_protocol')!=team.TASK_PROGRESS_PROTOCOL):
                raise ValueError('historical assignment application is read-only')
            return require_application(db, version, owner_receipt, prior[0]['binding'])['binding']
        actual, packet, scope = _owner(db, version, owner_receipt, current=True)
        if actual['application'] is not None:
            raise ValueError('owner assignment already has another application')
        prefix = team._state(rows)
        assignments, signature = plan(version, packet, actual['value'], scope, prefix)
        if any(row['event']['op'] in (ASSIGNMENT_EVENT, HISTORICAL_EVENT) and row['event']['signature'] == signature for row in rows):
            raise ValueError('owner assignment repeats an unchanged task contract and input')
        event = dict(op=ASSIGNMENT_EVENT, owner_work_id=actual['owner_work_id'], owner_step_binding=actual['step_binding'],
            owner_result_binding=actual['result_binding'], producer=actual['producer'], decision=actual['value'],
            input_scope=scope, assignments=assignments, item_bindings={}, signature=signature,
            assignment_context=require_context(db, version, packet))
        event['assignment_action_protocol'] = packet['assignment_action_protocol']
        event['progress_protocol'] = packet['progress_protocol']
        if 'task_material_protocol' in packet:
            event['task_material_protocol'] = packet['task_material_protocol']
        for assignment in assignments:
            workspace = ws.view(db, prefix['notebook'])
            if 'task/' + assignment['task_id'] in workspace['items']:
                raise ValueError('owner task workspace target already exists')
            event['item_bindings'][assignment['task_id']] = ws._append(db, workspace, _item(event, assignment))
        team._append(db, version, rows, event)
        binding = team._history(db, version)[-1]['binding']
        require_application(db, version, actual, binding)
        return binding


def require_application(db, version, owner_receipt, binding):
    # A completed journal fact can be shared by one caller-owned proof operation.
    # It carries neither current admission nor an in-progress application.
    from . import team_owner_work as owner, team_dispatch_summary as summary
    with owner._read_snapshot(db), summary.proof_scope(db) as scope:
        if scope['changes'] != db.total_changes:
            scope['memo'].clear()
            scope['changes'] = db.total_changes
        proofs = scope['memo']
        key = ('owner_assignment_application', version, binding, seal(owner_receipt))
        if key in proofs:
            original, row = proofs[key]
            if original != owner_receipt:
                raise ValueError('cached assignment differs from its exact owner receipt')
            return deepcopy(row)
        changes = db.total_changes
        row = _require_application(db, version, owner_receipt, binding)
        if not db.in_transaction or db.total_changes != changes:
            proofs.clear()
            raise ValueError('assignment proof snapshot changed during verification')
        expected = dict(kind='assign_work', binding=binding)
        if (owner_receipt.get('application') == expected and owner.require_result(
                db, version, owner_receipt['owner_work_id'], owner_receipt['step_binding'])['application'] == expected):
            proofs[key] = (deepcopy(owner_receipt), deepcopy(row))
        return deepcopy(row)


def _require_application(db, version, owner_receipt, binding):
    from . import team_owner_work as owner
    state = owner.replay(db, version, owner_receipt['owner_work_id'])
    step = next((step for step in state['steps'] if step['packet']['binding'] == owner_receipt['step_binding']), None) if state else None
    if step is None or step['status'] != 'accepted' or step['receipt']['output_kind'] != 'assign_work':
        raise ValueError('assignment requires its exact accepted owner result')
    actual, packet = step['receipt'], step['packet']
    if any(actual[key] != owner_receipt.get(key) for key in actual if key != 'application'):
        raise ValueError('assignment differs from its actual accepted owner receipt')
    scope = {key: deepcopy(packet[key]) for key in ('materials', 'source_versions', 'input_origins')}
    row = team._record(db, team._subject(version), binding)
    if row['event']['op'] not in (ASSIGNMENT_EVENT, HISTORICAL_EVENT):
        raise ValueError('owner assignment has no exact dispatch application')
    event = row['event']
    expected = dict(op=event['op'], owner_work_id=actual['owner_work_id'], owner_step_binding=actual['step_binding'],
        owner_result_binding=actual['result_binding'], producer=actual['producer'], decision=actual['value'], input_scope=scope,
        assignments=event['assignments'], item_bindings=event['item_bindings'], signature=event['signature'])
    if event['op'] == ASSIGNMENT_EVENT:
        expected['assignment_context'] = packet.get('assignment_context')
    if 'task_material_protocol' in packet:
        expected['task_material_protocol'] = packet['task_material_protocol']
    if 'assignment_action_protocol' in packet:
        expected['assignment_action_protocol'] = packet['assignment_action_protocol']
    if 'progress_protocol' in packet:
        expected['progress_protocol'] = packet['progress_protocol']
    assignments = event['assignments']
    if (event != expected or not assignments or len(assignments) != len(actual['value']['tasks'])
            or set(event['item_bindings']) != {task['task_id'] for task in assignments}
            or len(event['item_bindings']) != len(assignments)):
        raise ValueError('owner assignment changed its exact result, full input or task contracts')
    if actual['application'] is None:
        if state['state'] != 'applying' or state['claim'] != packet:
            raise ValueError('unrecorded owner assignment requires its actual applying step')
    elif actual['application'] != dict(kind='assign_work', binding=binding):
        raise ValueError('owner assignment differs from its actual recorded application')
    current = team.status(db, version)
    for assignment, spec in zip(assignments, actual['value']['tasks'], strict=True):
        task_id = assignment['task_id']
        identity = seal(['owner_assigned_task', version, actual['owner_work_id'], actual['step_binding'], spec['task_ref']])
        job = current['tasks'].get(task_id)
        if (task_id != identity or job is None or job.get('kind') != 'primary'
                or job.get('owner_assignment') != binding or job.get('owner_assignment_signature') != event['signature']
                or any(assignment[key] != spec[key] for key in ('task_ref', 'role', 'goal', 'completion_criteria'))
                or any(job.get(key) != assignment[key] for key in ('task_id', 'task_ref', 'role'))):
            raise ValueError('owner assignment differs from its applied task creation')
        item = team._record(db, ws._subject(current['notebook']), event['item_bindings'][task_id])
        if item['event'] != _item(event, assignment):
            raise ValueError('owner assignment lost its exact workspace item and full scope')
    return row


def require_task(db, version, task_id, binding=None):
    rows = team._history(db, version)
    matches = [row for row in rows if row['event']['op'] in (ASSIGNMENT_EVENT, HISTORICAL_EVENT)
               and any(task['task_id'] == task_id for task in row['event']['assignments'])
               and (binding is None or binding == row['binding'])]
    if len(matches) != 1:
        raise ValueError('task has no unique actual owner assignment')
    row, = matches
    from . import team_owner_work as owner
    event = row['event']
    receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    require_application(db, version, receipt, row['binding'])
    return dict(row=row, scope=deepcopy(event['input_scope']))


def selected_scope(db, version, task_id, binding=None, *, request_binding=None, scope_memo=None, visiting=frozenset()):
    """Prove task-selected materials without changing its owner's full source proof."""
    # Use dispatch's proof operation memo when supplied by transport.
    full = (team.require_input_scope(db, version, task_id, request_binding=request_binding)
            if scope_memo is None else team._require_input_scope(db, version, task_id,
                request_binding=request_binding, scope_memo=scope_memo, visiting=visiting))
    if full is None or (binding is not None and full['row']['binding'] != binding):
        raise ValueError('selected materials require the exact owner scope application')
    return _selected_scope(db, version, task_id, full, request_binding=request_binding)


def platform_context_refs(scope):
    """Only server context already proved within this owner's actual input."""
    return SYSTEM_CONTEXT_REFS.intersection(scope['materials'])


def _selected_scope(db, version, task_id, full, *, request_binding=None):
    """Select from an already proved owner scope; dispatch shares this proof."""
    rows = team._history(db, version)
    frozen_context = None
    if request_binding is not None:
        matches = [i for i,row in enumerate(rows) if row['event']['op']=='dispatch'
                   and row['event']['task_id']==task_id and row['event']['request']['binding']==request_binding]
        if len(matches) != 1:
            raise ValueError('selected materials have no exact sent task prefix')
        encoded = json.loads(rows[matches[0]]['event']['task']['assignment'])
        # Historical originals use their issued list, never today's defaults.
        frozen_context = encoded.get('platform_context_refs', [])
        rows = rows[:matches[0]+1]
    job = team._state(rows)['tasks'][task_id]
    if job.get('task_material_protocol') != TASK_MATERIAL_PROTOCOL:
        raise ValueError('selected materials require their issued task protocol')
    scope = full['scope']
    context = platform_context_refs(scope)
    if frozen_context is not None:
        if (not isinstance(frozen_context, list) or any(not isinstance(ref, str) for ref in frozen_context)
                or frozen_context != sorted(set(frozen_context)) or set(frozen_context) - context):
            raise ValueError('issued platform context exceeds the frozen owner permission')
        context = set(frozen_context)
    refs = set(job['refs']) | {'_question'} | context
    if not refs <= scope['materials'].keys():
        raise ValueError('selected materials exceed the frozen owner permission')
    values = {ref:scope['materials'][ref] for ref in sorted(refs)}
    versions = {ref:scope['source_versions'][ref] for ref in sorted(refs)}
    if job.get('revision_sources'):
        revisions = [row for row in rows if row['binding']==job.get('revision')]
        if (len(revisions)!=1 or revisions[0]['event']['op']!='feedback'
                or revisions[0]['event']['task_id']!=task_id
                or revisions[0]['event']['action'] not in ('correct','continue','redispatch')
                or revisions[0]['event']['source_binding']!=job['revision_sources']):
            raise ValueError('selected material revision has no applied feedback source')
        notebook = team._state(rows)['notebook']
        for ref in sorted(set(job['refs']) | {'_question'}):
            revision = job['revision_sources'].get(ref)
            if revision is None:
                raise ValueError('selected material revision omits its actual source version')
            source = ws.view_at(db, notebook, revision)
            if source['source_versions'].get(ref)!=revision:
                raise ValueError('selected material revision differs from its workspace source')
            values[ref], versions[ref] = source['sources'][ref], revision
    return dict(row=full['row'], scope=dict(materials=values, source_versions=versions,
        input_origins=deepcopy(scope['input_origins'])))


def continues_current_summary(db, version, task_id, request_binding):
    """Identify an unfinished actual owner assignment after the saved predecessor."""
    from . import team_dispatch_summary as summary, team_owner_work as owner
    rows = team._history(db, version)
    state = team._state(rows)
    job = state['tasks'].get(task_id)
    if job is None or not job.get('owner_assignment') or job.get('binding') != request_binding:
        return False
    sent = [row for row in rows if row['event']['op'] == 'dispatch'
            and row['event']['task_id'] == task_id and row['event']['request']['binding'] == request_binding]
    if len(sent) != 1:
        return False
    assignment = require_task(db, version, task_id, job['owner_assignment'])['row']
    event = assignment['event']
    known = owner.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    packet = known['packet']
    saved = summary._saved(db, version)
    if saved is None:
        return False
    summary.require_owner_summary(db, version, saved['binding'])
    items = saved['event']['evidence']['items'] + saved['event']['evidence']['peer_assistance']
    if (packet['current_business_request'].get('previous_summary_receipt') != saved['binding']
            or any(item['task_id'] == task_id for item in items)):
        return False
    heads = [index for index, row in enumerate(rows)
             if row['binding'] == saved['event']['evidence']['round_head']]
    return (len(heads) == 1 and heads[0] < rows.index(assignment) < rows.index(sent[0])
            and job.get('scope_application') == assignment['binding'])


def summary_records(db, version, rows):
    from . import team_owner_work as owner
    records = []
    for row in rows:
        event = row['event']
        if event['op'] not in (ASSIGNMENT_EVENT, HISTORICAL_EVENT):
            continue
        receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
        require_application(db, version, receipt, row['binding'])
        applications = [entry for entry in owner.history(db, version, event['owner_work_id'])
                        if entry['event']['op'] == 'application' and entry['event']['step_binding'] == event['owner_step_binding']]
        if len(applications) != 1 or receipt['application'] != dict(kind='assign_work', binding=row['binding']):
            raise ValueError('summary assignment requires its completed original owner application')
        records.append(dict(binding=row['binding'], receipt=deepcopy(receipt),
            owner_application_binding=applications[0]['binding'], task_ids=[task['task_id'] for task in event['assignments']]))
    return records


def results_ready(db, version, receipt):
    """Wait on this accepted assignment's exact children, not unrelated tasks."""
    application = receipt.get('application')
    if application is None or application.get('kind') != 'assign_work':
        return False
    row = require_application(db, version, receipt, application['binding'])
    tasks = team.status(db, version)['tasks']
    terminal = {'returned', 'failed', 'blocked', 'stopped'}
    return all(tasks[item['task_id']]['state'] in terminal for item in row['event']['assignments'])
