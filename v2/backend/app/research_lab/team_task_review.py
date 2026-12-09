"""Durable owner review of one applicable parent submission before downstream work."""
from copy import deepcopy

from . import specialist_rounds, team_dispatch as dispatch, team_dispatch_summary as summary
from . import team_coordination as coordination, team_disposition
from .planning import seal


def _subject(version):
    return ['team-task-review-source', version]


def _dependents(state, parent_id):
    return [key for key in state['task_order'] if state['tasks'][key]['state'] == 'waiting'
            and parent_id in state['tasks'][key].get('review_dependencies', [])]


def select_episode(db, version, project):
    from . import team_owner_work as owner
    with dispatch._write(db):
        rows = dispatch._history(db, version)
        if not rows or rows[0]['event']['project'] != project:
            raise ValueError('task review requires its actual project')
        state = dispatch.status(db, version)
        sources = specialist_rounds.history(db, _subject(version))
        for parent_id in state['task_order']:
            parent = state['tasks'][parent_id]
            children = _dependents(state, parent_id)
            reviewed = parent.get('work_reviews', {}).get(parent.get('work_id'))
            if not children or not dispatch.applicable_submission(parent) or reviewed and reviewed['outcome'] == 'adopt':
                continue
            existing = [row for row in sources if row['event']['packet']['task_id'] == parent_id
                        and row['event']['packet']['work_id'] == parent['work_id']]
            if existing:
                row, = existing
            else:
                issued = summary.capture(db, version)
                packet = dict(project=project, version=version, task_id=parent_id, work_id=parent['work_id'],
                    request_binding=parent['binding'], dispatch_binding=state['head'], issued_binding=issued['binding'],
                    dependent_task_ids=children)
                binding = team_disposition._append(db, _subject(version), sources, dict(op='task_review_source', packet=packet))
                row = next(item for item in specialist_rounds.history(db, _subject(version)) if item['binding'] == binding)
            origin = dict(stage='task_review', request_binding=row['binding'])
            activation = dict(stage='task_review', source_binding=row['binding'])
            work_id = seal([project, version, origin])
            actual = owner.replay(db, version, work_id)
            if actual is not None and actual['state'] == 'completed':
                continue
            require_origin(db, version, origin, activation)
            return dict(stage_origin=origin, activation=activation, owner_work_id=work_id)
        return None


def require_origin(db, version, origin, activation=None):
    if (set(origin) != {'stage','request_binding'} or origin['stage'] != 'task_review'
            or activation is not None and activation != dict(stage='task_review', source_binding=origin['request_binding'])):
        raise ValueError('task review requires its exact source activation')
    found = [row for row in specialist_rounds.history(db, _subject(version)) if row['binding'] == origin['request_binding']]
    if len(found) != 1:
        raise ValueError('task review has no unique source')
    row, = found
    packet = row['event']['packet']
    issued = summary.require_issued(db, version, packet['issued_binding'], current=False)
    evidence = issued['event']['evidence']
    rows = dispatch._history(db, version)
    positions = [i for i, entry in enumerate(rows) if entry['binding'] == packet['dispatch_binding']]
    if len(positions) != 1 or evidence['round_head'] != packet['dispatch_binding']:
        raise ValueError('task review source lost its frozen dispatch prefix')
    state = dispatch._state(rows[:positions[0]+1])
    parent = state['tasks'][packet['task_id']]
    if (row['event']['op'] != 'task_review_source' or packet['project'] != rows[0]['event']['project']
            or packet['version'] != version or not dispatch.applicable_submission(parent)
            or parent['work_id'] != packet['work_id'] or parent['binding'] != packet['request_binding']
            or _dependents(state, packet['task_id']) != packet['dependent_task_ids']):
        raise ValueError('task review does not identify an actual applicable submission and dependents')
    return row


def business_request(db, version, origin):
    row = require_origin(db, version, origin)
    source = row['event']['packet']
    issued = summary.require_issued(db, version, source['issued_binding'], current=False)
    evidence = issued['event']['evidence']
    scope = summary.input_scope(db, version, issued['binding'])
    schema = coordination.Decision.model_json_schema()
    targets = source['dependent_task_ids']
    schema['properties']['action']['enum'] = ['revise_dependencies', 'stop_affected']
    schema['properties']['task_order']['items'] = dict(type='string', enum=[])
    schema['properties']['stopped_task_ids']['items'] = dict(type='string', enum=targets)
    schema['$defs']['Dependency']['properties']['task_id']['enum'] = targets
    schema['$defs']['Dependency']['properties']['depends_on']['items'] = dict(type='string', enum=[source['task_id'], *targets])
    body = dict(stage='task_review', project=source['project'], review_version=version,
        source_binding=row['binding'], issued_binding=issued['binding'], dispatch_binding=source['dispatch_binding'],
        question=evidence['question'], minimum_delivery=evidence['first_reply']['minimum_delivery'],
        materials=deepcopy(scope['materials']), source_versions=deepcopy(scope['source_versions']),
        evidence=dict(evidence, items=[item for item in evidence['items'] if item['task_id'] == source['task_id']]),
        dependent_task_ids=deepcopy(targets), schema=schema,
        instruction='审阅指定父任务的当前交件；review_work按证据判断采纳或未决。未采纳时继续求助、明确等待，或调整/停止受影响下游。不得结束整题或批准计算。')
    return dict(body, binding=seal(body))


def require_business_request(db, version, origin, packet, *, current, **kwargs):
    expected = business_request(db, version, origin)
    if packet != expected:
        raise ValueError('task review business changed its frozen evidence')
    if current:
        source = require_origin(db, version, origin)['event']['packet']
        state = dispatch.status(db, version)
        parent = state['tasks'][source['task_id']]
        if (not dispatch.applicable_submission(parent) or parent['work_id'] != source['work_id']
                or parent['binding'] != source['request_binding']):
            raise ValueError('task review submission was revised or invalidated')
    return expected


def _effect(source, receipt):
    return dict(op='task_review_coordination', source=deepcopy(source), owner_work_id=receipt['owner_work_id'],
                owner_step_binding=receipt['step_binding'], owner_result_binding=receipt['result_binding'],
                producer=receipt['producer'], decision=deepcopy(receipt['value']))


def replay_decision(jobs, order, event, row):
    source, decision = event['source'], coordination.Decision.model_validate(event['decision']).model_dump()
    parent = jobs.get(source['task_id'])
    if parent is None or parent.get('work_id') != source['work_id'] or parent.get('binding') != source['request_binding']:
        raise ValueError('task review coordination lost its exact parent submission')
    edited = {item['task_id'] for item in decision['dependencies']} | set(decision['stopped_task_ids'])
    if decision['action'] == 'set_order' or not edited or edited - set(source['dependent_task_ids']):
        raise ValueError('task review can only adjust or stop its affected downstream work')
    request = dict(task_id=source['task_id'], request=dict(related_task_ids=source['dependent_task_ids']))
    coordination.apply_decision(jobs, order, request, decision)
    for item in decision['dependencies']:
        job = jobs[item['task_id']]
        # The owner explicitly changed this same graph; removed edges lose annotations.
        job['review_dependencies'] = [key for key in job.get('review_dependencies', []) if key in item['depends_on']]
    for key in source['dependent_task_ids']:
        job = jobs[key]
        if job['state'] != 'stopped' and source['task_id'] in job.get('review_dependencies', []):
            raise ValueError('unadopted submission requires an explicit remaining wait or downstream disposition')


def apply_decision(db, version, receipt):
    from . import team_owner_work as owner
    with dispatch._write(db):
        actual = owner.require_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
        if actual != receipt or receipt['output_kind'] != 'business_decision':
            raise ValueError('task review coordination requires its exact owner decision')
        packet = owner.require_known_result(db, version, receipt['owner_work_id'], receipt['step_binding'])['packet']
        owner.require_step(db, version, packet, current=True)
        require_business_request(db, version, packet['stage_origin'], packet['current_business_request'], current=True)
        source = require_origin(db, version, packet['stage_origin'])['event']['packet']
        event = _effect(source, receipt)
        rows = dispatch._history(db, version)
        previous = [row for row in rows if row['event']['op'] == 'task_review_coordination'
                    and row['event']['owner_result_binding'] == receipt['result_binding']]
        if previous:
            if len(previous) != 1 or previous[0]['event'] != event:
                raise ValueError('conflicting task review coordination')
            return previous[0]['binding']
        state = dispatch._state(rows)
        replay_decision(deepcopy(state['tasks']), list(state['task_order']), event, None)
        dispatch._append(db, version, rows, event)
        return dispatch._history(db, version)[-1]['binding']


def require_decision_application(db, version, receipt, binding):
    from . import team_owner_work as owner
    actual = owner.require_result(db, version, receipt['owner_work_id'], receipt['step_binding'])
    if actual != receipt or receipt['output_kind'] != 'business_decision':
        raise ValueError('task review effect requires its actual owner result')
    packet = owner.require_known_result(db, version, receipt['owner_work_id'], receipt['step_binding'])['packet']
    owner.require_step(db, version, packet, current=False)
    source = require_origin(db, version, packet['stage_origin'])['event']['packet']
    found = [row for row in dispatch._history(db, version) if row['binding'] == binding]
    if len(found) != 1 or found[0]['event'] != _effect(source, receipt):
        raise ValueError('task review effect has no exact applied decision')
    return deepcopy(found[0])
