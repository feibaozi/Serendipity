"""Apply proven lead supplement decisions without reopening older protocols."""
from copy import deepcopy
from graphlib import TopologicalSorter

from . import specialist_rounds, team_dispatch as team, team_disposition, team_supplement
from . import team_supplement_review as review, team_workspace as workspace
from .planning import seal


def _project(db, version):
    return team._history(db, version)[0]['event']['project']


def require_registered_source(db, version, ref):
    project = _project(db, version)
    state = team.status(db, version)
    notebook = workspace.view(db, state['notebook'])
    rows = [row for row in specialist_rounds.history(db, workspace._subject(state['notebook']))
            if row['event']['op'] == 'supplement_source' and row['event']['ref'] == ref]
    if len(rows) != 1:
        raise ValueError('supplement requires one actual workspace source registration')
    row, = rows
    source = review.require_source(db, project, version, row['event']['source_binding'])
    packet = source['event']['packet']
    expected = dict(op='supplement_source', source_binding=source['binding'],
        permission=packet['permission'], ref=packet['supplement_ref'], value=packet['materials'][ref])
    if (row['event'] != expected or notebook['sources'].get(ref) != expected['value']
            or notebook['source_versions'].get(ref) != row['binding']):
        raise ValueError('supplement registration differs from its exact approved source')
    return dict(ref=ref, value=expected['value'], version=row['binding'], source_binding=source['binding'])


def register_source(db, version, source_binding):
    with team._write(db):
        project = _project(db, version)
        source = review.require_source(db, project, version, source_binding)
        packet = source['event']['packet']
        notebook = workspace.view(db, team.status(db, version)['notebook'])
        ref = packet['supplement_ref']
        if ref in notebook['sources']:
            return require_registered_source(db, version, ref)
        review.require_source(db, project, version, source_binding, current=True)
        workspace._append(db, notebook, dict(op='supplement_source', source_binding=source_binding,
            permission=packet['permission'], ref=ref, value=packet['materials'][ref]))
        return require_registered_source(db, version, ref)


def registered_refs(db, version):
    notebook = workspace.view(db, team.status(db, version)['notebook'])
    refs = {ref for ref in notebook['sources'] if ref.startswith('supplement/')}
    for ref in refs:
        require_registered_source(db, version, ref)
    return refs


def apply_owner(db, version, source_binding, result_binding):
    from . import team_supplement_work as owner
    with team._write(db):
        value = owner.require_result(db, version, source_binding, result_binding)
        receipt, decision = value['receipt'], value['decision']
        if receipt['application'] is not None or value['application'] is not None:
            raise ValueError('supplement owner decision is already applied')
        packet = value['source_snapshot']['event']['packet']
        review.require_source(db, _project(db, version), version, source_binding, current=True)
        if decision['action'] not in ('maintain', 'request_revision'):
            raise ValueError('held supplement cannot request a role revision')
        state = team.status(db, version)
        task_id = packet['task_id']
        task = state['tasks'][task_id]
        if task['kind'] != 'primary':
            raise ValueError('supplement requires the original primary branch')
        scope = value['input_scope']
        notebook = workspace.view(db, state['notebook'])
        if any(notebook['sources'].get(ref) != content
               or notebook['source_versions'].get(ref) != scope['source_versions'][ref]
               for ref, content in scope['materials'].items()):
            raise ValueError('supplement owner scope changed before application')
        if decision['action'] == 'request_revision':
            if set(decision['refs']) | {'_question'} != set(scope['materials']):
                raise ValueError('supplement revision requires the complete actual owner input scope')
            affected = {task_id}
            for key in TopologicalSorter({key: item['depends_on'] for key, item in state['tasks'].items()}).static_order():
                if affected.intersection(state['tasks'][key]['depends_on']):
                    affected.add(key)
            if any(state['tasks'][key]['state'] in ('dispatched', 'returned') for key in affected - {task_id}):
                raise ValueError('supplement revision conflicts with an in-flight or submitted dependent task')
        subject = team_supplement.pending_subject(db, _project(db, version), version, packet['permission'])
        resumes = specialist_rounds.history(db, subject)
        consumed = team_disposition._append(db, subject, resumes,
            dict(op='consume', resume=packet['supplement']['resume']))
        operation = 'supplement_revision_requested' if decision['action'] == 'request_revision' else 'supplement_maintained'
        event = dict(op=operation, task_id=task_id, prior_work=packet['prior_work'],
            source_binding=source_binding, owner_result_binding=result_binding,
            producer=receipt['producer'], decision=decision, input_scope=deepcopy(scope),
            previous_summary_receipt=packet['previous_summary_receipt'], resume_consumption=consumed)
        rows = team._history(db, version)
        team._append(db, version, rows, event)
        team._state(team._history(db, version))
        return dict(kind=operation, binding=team._history(db, version)[-1]['binding'])


def require_update(db, version, row, *, scope_memo=None, visiting=frozenset()):
    from . import team_supplement_work as owner
    event = row['event']
    value = owner.require_result(db, version, event['source_binding'], event['owner_result_binding'],
        scope_memo={} if scope_memo is None else scope_memo, visiting=visiting)
    packet = value['source_snapshot']['event']['packet']
    decision, receipt = value['decision'], value['receipt']
    operation = {'maintain': 'supplement_maintained', 'request_revision': 'supplement_revision_requested'}.get(decision['action'])
    expected = dict(op=operation, task_id=packet['task_id'], prior_work=packet['prior_work'],
        source_binding=value['source_snapshot']['binding'], owner_result_binding=value['result_binding'],
        producer=receipt['producer'], decision=decision, input_scope=value['input_scope'],
        previous_summary_receipt=packet['previous_summary_receipt'], resume_consumption=event['resume_consumption'])
    resumes = specialist_rounds.history(db, team_supplement.pending_subject(
        db, _project(db, version), version, packet['permission']))
    if (event != expected or operation is None or len(resumes) != 2
            or resumes[1]['binding'] != event['resume_consumption']
            or resumes[1]['event'] != dict(op='consume', resume=packet['supplement']['resume'])
            or value['application'] != dict(kind=operation, binding=row['binding'])):
        raise ValueError('supplement application differs from its exact accepted owner decision')
    return row


def require_revision(db, version, task_id, binding):
    rows = [row for row in team._history(db, version) if row['binding'] == binding
            and row['event']['op'] == 'supplement_revision_requested' and row['event']['task_id'] == task_id]
    if len(rows) != 1:
        raise ValueError('supplement revision requires an exact original owner application')
    return require_update(db, version, rows[0])


def continues_current_summary(db, version, task_id, request_binding):
    """Permit repair only for the actual new step under this saved predecessor."""
    from . import team_dispatch_summary as summary
    rows = team._history(db, version)
    sent = [row['event'] for row in rows if row['event']['op'] == 'dispatch'
            and row['event']['task_id'] == task_id and row['event']['request']['binding'] == request_binding]
    if len(sent) != 1:
        return False
    import json
    revision = json.loads(sent[0]['task']['assignment']).get('supplement_revision')
    if revision is None:
        return False
    actual = require_revision(db, version, task_id, revision['binding'])
    saved = summary._saved(db, version)
    state = team.status(db, version)['tasks'][task_id]
    return (saved is not None and actual['event']['previous_summary_receipt'] == saved['binding']
            and state.get('binding') == request_binding and state.get('supplement_revision') == revision)
