"""One safe public view of an actual primary submission, separate from data rights."""
from copy import deepcopy
import json

from .planning import canonical, seal
from . import team_workspace as workspace

PREFIX = 'submission:'


def reference(work_id):
    return PREFIX + work_id


def _row(db, subject, binding):
    raw = db.execute('SELECT body FROM specialist_rounds WHERE subject=? AND binding=?',
                     (seal(subject), binding)).fetchone()
    if raw is None:
        raise ValueError('public submission has no exact original record')
    body = json.loads(raw[0])
    if body['decision']['subject'] != subject or seal(body) != binding:
        raise ValueError('public submission original record changed')
    return body['event']


def _summary(value):
    """Share authored formal content, not its private attachment reference domain."""
    if isinstance(value, dict):
        return {key: _summary(child) for key, child in value.items()
                if key not in ('ref', 'refs', 'tool_version')
                and not key.endswith(('_ref', '_refs'))}
    if isinstance(value, list):
        return [_summary(child) for child in value]
    return deepcopy(value)


def _origin(work, completion, sent, work_binding):
    raw = work['raw']
    receipt = raw.get('receipt', {})
    if (work['status'] != 'ok' or raw.get('schema') != 'team_role_work_v1'
            or receipt.get('hash') != seal(receipt.get('raw'))
            or raw.get('reply_hash') != receipt.get('hash')
            or not isinstance(raw.get('wire_hash'), str) or len(raw['wire_hash']) != 64
            or completion['event']['op'] not in ('collect', 'repair_success')
            or completion['event'].get('error') is not None
            or sent['event']['request']['kind'] != 'primary'):
        raise ValueError('public source requires a validated formal primary submission')
    producer = raw.get('producer')
    if producer is not None and producer.get('wire_hash') != raw['wire_hash']:
        raise ValueError('public submission producer differs from its accepted receipt')
    return dict(work_binding=work_binding, completion_binding=completion['binding'],
                dispatch_binding=sent['binding'], receipt_binding=receipt['binding'],
                receipt_hash=receipt['hash'], wire_hash=raw['wire_hash'], producer=deepcopy(producer))


def _value(task_id, role, work, completion):
    from .owner_review_opinion_projection import review_opinion
    from .team_task_data_facts import submitted_counts, submitted_batches, FACT_BASIS
    opinion = _summary(review_opinion(role, work['raw']['proposal']))
    counts = submitted_counts([dict(event=completion)]).get(work['id'])
    batches = submitted_batches([dict(event=completion)]).get(work['id'])
    if counts is not None:
        opinion['data_tool_counts'] = counts
    if batches is not None:
        opinion.update(data_batch_facts=batches, data_fact_basis=FACT_BASIS)
    return canonical(dict(source_task_id=task_id, source_work_id=work['id'], role=role,
        source_reply_hash=work['raw']['reply_hash'], opinion=opinion,
        scope='published_primary_submission', attachment_access_granted=False,
        current_data_access_granted=False, underlying_evidence_in_original_submission=True))


def require_source(db, version, ref, *, recipient_task_id=None, current=False):
    from . import team_dispatch as team
    if not isinstance(ref, str) or not ref.startswith(PREFIX):
        raise ValueError('not a public submission reference')
    state = team.status(db, version) if current else team._state(team._history(db, version))
    notebook = state['notebook']
    view = workspace.view(db, notebook)
    binding = view['source_versions'].get(ref)
    if binding is None:
        raise ValueError('public submission is not registered')
    event = _row(db, workspace._subject(notebook), binding)
    fields = {'op', 'ref', 'source_task_id', 'source_work_id', 'role', 'origin', 'value'}
    if set(event) != fields or event['op'] != 'submitted_source' or reference(event['source_work_id']) != ref:
        raise ValueError('public submission identity changed')
    if event['ref'] != ref or view['sources'].get(ref) != event['value']:
        raise ValueError('public submission content changed')
    if current:
        sender = state['tasks'].get(event['source_task_id'])
        if (sender is None or sender['kind'] != 'primary' or sender['role'] != event['role']
                or not team.applicable_submission(sender) or sender['work_id'] != event['source_work_id']):
            raise ValueError('public submission published version is no longer current')
        if recipient_task_id is not None:
            recipient = state['tasks'].get(recipient_task_id)
            if recipient is None:
                raise ValueError('public submission audience is not a real task')
            dependency = event['source_task_id'] in recipient['depends_on']
            shared = recipient['kind'] == 'assistance' and ref in recipient['refs']
            if not dependency and not shared:
                raise ValueError('public submission is outside this task audience')
            if recipient['state'] == 'stopped':
                raise ValueError('public submission audience is no longer current')
            if dependency and team.dependency_status(recipient, sender, event['source_task_id']) != 'returned':
                raise ValueError('public submission dependency is no longer current')
        return dict(event=event, binding=binding)
    origin = event['origin']
    work = _row(db, workspace._subject(notebook), origin['work_binding'])
    completion = _row(db, team._subject(version), origin['completion_binding'])
    sent = _row(db, team._subject(version), origin['dispatch_binding'])
    if (work.get('op') != 'work' or work.get('id') != event['source_work_id']
            or work.get('target') != 'task/' + event['source_task_id']
            or completion.get('task_id') != event['source_task_id']
            or completion.get('work_id') != event['source_work_id']
            or sent.get('op') != 'dispatch' or sent.get('task_id') != event['source_task_id']
            or sent['role'] != event['role'] or work['packet']['binding'] != sent['task']['binding']
            or completion['binding'] != sent['request']['binding']):
        raise ValueError('public submission has a different work, producer or task')
    expected = _origin(work, dict(event=completion, binding=origin['completion_binding']),
                       dict(event=sent, binding=origin['dispatch_binding']), origin['work_binding'])
    if (origin != expected or event['value'] != _value(event['source_task_id'], event['role'], work, completion)
            or view['sources'].get(ref) != event['value']):
        raise ValueError('public submission content or accepted provenance changed')
    if recipient_task_id is not None:
        recipient = state['tasks'].get(recipient_task_id)
        sender = state['tasks'].get(event['source_task_id'])
        if recipient is None or sender is None:
            raise ValueError('public submission audience is not a real task')
        dependency = event['source_task_id'] in recipient['depends_on'] and sender['kind'] == 'primary'
        shared = recipient['kind'] == 'assistance' and ref in recipient['refs']
        if not dependency and not shared:
            raise ValueError('public submission is outside this task audience')
        if current and (recipient['state'] == 'stopped' or sender['state'] != 'returned'
                        or sender['work_id'] != event['source_work_id']):
            raise ValueError('public submission audience or published version is no longer current')
    return dict(event=event, binding=binding)


def _submission_record(db, version, state, sender, view):
    from . import team_dispatch as team
    task_id, work_id = sender['task_id'], sender['work_id']
    work_rows = db.execute("SELECT binding FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='work' AND json_extract(body,'$.event.id')=? LIMIT 2",
        (seal(workspace._subject(state['notebook'])), work_id)).fetchall()
    completions = db.execute("SELECT binding,seq FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op') IN ('collect','repair_success') "
        "AND json_extract(body,'$.event.work_id')=? LIMIT 2", (seal(team._subject(version)), work_id)).fetchall()
    dispatches = db.execute("SELECT binding,seq FROM specialist_rounds WHERE subject=? "
        "AND json_extract(body,'$.event.op')='dispatch' "
        "AND json_extract(body,'$.event.request.binding')=? LIMIT 2",
        (seal(team._subject(version)), sender['binding'])).fetchall()
    if len(work_rows) != 1 or len(completions) != 1 or len(dispatches) != 1:
        raise ValueError('public primary work has no exact accepted originals')
    work = _row(db, workspace._subject(state['notebook']), work_rows[0][0])
    completion = _row(db, team._subject(version), completions[0][0])
    sent = _row(db, team._subject(version), dispatches[0][0])
    if (work != view['work'].get(work_id) or work.get('id') != work_id
            or work.get('target') != 'task/' + task_id or work.get('role') != sender['role']
            or completion.get('task_id') != task_id or completion.get('work_id') != work_id
            or sent.get('task_id') != task_id or sent.get('role') != sender['role']
            or work['packet']['binding'] != sent['task']['binding']
            or completion.get('binding') != sender['binding'] or sent['request']['binding'] != sender['binding']
            or completions[0][1] <= dispatches[0][1]
            or work['raw']['receipt']['raw'] != completion.get('reply')
            or work['raw'].get('producer') != completion.get('producer')):
        raise ValueError('public primary work differs from its accepted author and producing step')
    return dict(work=work, completion=dict(event=completion, binding=completions[0][0]),
                sent=dict(event=sent, binding=dispatches[0][0]), work_binding=work_rows[0][0])


def publish(db, version, recipient_task_id, parent_task_id):
    from . import team_dispatch as team
    with team._write(db):
        return _publish(db, version, recipient_task_id, parent_task_id)


def _publish(db, version, recipient_task_id, parent_task_id):
    from . import team_dispatch as team
    state = team.status(db, version)
    recipient = state['tasks'].get(recipient_task_id)
    sender = state['tasks'].get(parent_task_id)
    if (recipient is None or sender is None or recipient['state'] == 'stopped'
            or parent_task_id not in recipient['depends_on'] or sender['kind'] != 'primary'
            or not team.applicable_submission(sender)
            or team.dependency_status(recipient, sender, parent_task_id) != 'returned'):
        raise ValueError('only an exact formal primary dependency can be published')
    ref = reference(sender['work_id'])
    view = workspace.view(db, state['notebook'])
    if ref in view['sources']:
        return require_source(db, version, ref, recipient_task_id=recipient_task_id, current=True)
    original = _submission_record(db, version, state, sender, view)
    origin = _origin(original['work'], original['completion'], original['sent'], original['work_binding'])
    event = dict(op='submitted_source', ref=ref, source_task_id=parent_task_id,
                 source_work_id=sender['work_id'], role=sender['role'], origin=origin,
                 value=_value(parent_task_id, sender['role'], original['work'], original['completion']['event']))
    workspace._append(db, view, event)
    return require_source(db, version, ref, recipient_task_id=recipient_task_id, current=True)


def envelope(source):
    event = source['event']
    value = json.loads(event['value'])
    return dict(role=event['role'], kind='primary', source_task_id=event['source_task_id'],
        source_work_id=event['source_work_id'], status='returned', opinion_scope='published_submission_summary',
        full_submission_included=False, evidence_refs=[event['ref']],
        material_content_hashes={event['ref']: seal(event['value'])}, opinion=value['opinion'])


def require_current_materials(db, version, task_id, materials):
    for ref, value in materials.items():
        if ref.startswith(PREFIX):
            source = require_source(db, version, ref, recipient_task_id=task_id, current=True)
            if source['event']['value'] != value:
                raise ValueError('public submission task material changed')
