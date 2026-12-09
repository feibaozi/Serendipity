"""Immutable source for lead review of an explicitly permitted supplement.

This is distinct from peer messages and from local-only followup callbacks.
Capturing a source does not wake a job, send a request, or change old evidence.
"""
from copy import deepcopy

from . import specialist_rounds, team_dispatch as dispatch, team_dispatch_summary as summary
from . import team_disposition, team_supplement
from .planning import canonical, seal
from .team_peer_update_review import work_record, work_scope


def _subject(project, version):
    return ['team_supplement_review_sources', project, version]


def _body(db, project, version, permission):
    row = team_supplement.require_permission(db, project, version, permission)
    scope = row['event']['document']['scope']
    rows = dispatch._history(db, version)
    if not rows or rows[0]['event']['project'] != project:
        raise ValueError('supplement source belongs to another prepared project')
    saved = summary.require_owner_summary(db, version, scope['previous_summary'])
    work = work_record(db, version, scope['branch'], scope['prior_work'])['work']
    original = work_scope(db, version, scope['prior_work'])
    ref = 'supplement/' + permission
    if ref in original['materials']:
        raise ValueError('supplement source cannot replace original material')
    projected = team_supplement.projection(db, project, version, permission)
    return dict(project=project, review_version=version, permission=permission,
        job_id=scope['job_id'], chain_id=scope['chain_id'], round_number=scope['round_number'],
        previous_summary_receipt=scope['previous_summary'], decision=scope['decision'],
        task_id=scope['branch'], prior_work=scope['prior_work'], supplement_ref=ref,
        question=saved['event']['evidence']['question'],
        minimum_delivery=saved['event']['evidence']['first_reply']['minimum_delivery'],
        old_work=dict(work_id=scope['prior_work'], role=work['role'], refs=deepcopy(work['refs']),
                      opinion=work['proposal']),
        supplement=projected,
        materials=dict(deepcopy(original['materials']), **{ref: canonical(projected)}),
        source_versions=dict(deepcopy(original['source_versions']), **{ref: permission}),
        authorized_to_execute=False)


def _require_current(db, project, version, body):
    saved = summary._saved(db, version)
    if saved is None or saved['binding'] != body['previous_summary_receipt']:
        raise ValueError('supplement source no longer follows the current summary')
    state = dispatch.status(db, version)
    task = state['tasks'].get(body['task_id'])
    if (task is None or task['state'] != 'returned'
            or task.get('work_id') != body['prior_work']):
        raise ValueError('supplement source no longer identifies the current returned work')
    resumes = specialist_rounds.history(db, team_supplement.pending_subject(db, project, version, body['permission']))
    if len(resumes) != 1 or resumes[0]['binding'] != body['supplement']['resume']:
        raise ValueError('supplement pending was already consumed by another workflow')


def require_source(db, project, version, binding, *, current=False):
    rows = specialist_rounds.history(db, _subject(project, version))
    matches = [row for row in rows if row['binding'] == binding]
    if len(matches) != 1:
        raise ValueError('exact persisted supplement source required')
    row, = matches
    event = row['event']
    if set(event) != {'op', 'episode_binding', 'packet'} or event['op'] != 'source':
        raise ValueError('invalid supplement source record')
    body = _body(db, project, version, event['packet']['permission'])
    if (event['packet'] != dict(body, binding=seal(body))
            or event['episode_binding'] != seal(['supplement_review', project, version, seal(body)])):
        raise ValueError('supplement source differs from its actual permission and original work')
    if current:
        _require_current(db, project, version, body)
    return deepcopy(row)


def capture(db, project, version, permission, *, job_id, chain_id, round_number):
    """Internal consumer API; caller must prove the supplied runtime job ownership."""
    with dispatch._write(db):
        body = _body(db, project, version, permission)
        if (body['job_id'], body['chain_id'], body['round_number']) != (job_id, chain_id, round_number):
            raise ValueError('supplement source differs from the consuming job')
        rows = specialist_rounds.history(db, _subject(project, version))
        existing = [row for row in rows if row['event']['packet']['permission'] == permission]
        if len(existing) > 1:
            raise ValueError('supplement permission has duplicate source snapshots')
        if existing:
            return require_source(db, project, version, existing[0]['binding'], current=True)
        _require_current(db, project, version, body)
        packet = dict(body, binding=seal(body))
        binding = team_disposition._append(db, _subject(project, version), rows,
            dict(op='source', packet=packet,
                 episode_binding=seal(['supplement_review', project, version, packet['binding']])))
        return require_source(db, project, version, binding, current=True)


def pending_permissions(db, project, version):
    """Read-only discovery; runtime ownership is separately checked before wake/send."""
    saved = summary._saved(db, version)
    if saved is None:
        return []
    pending = []
    for permission in team_supplement.permissions(db, project, version):
        row = team_supplement.require_permission(db, project, version, permission)
        if row['event']['document']['scope']['previous_summary'] != saved['binding']:
            continue
        snapshots = [source for source in specialist_rounds.history(db, _subject(project, version))
                     if source['event']['packet']['permission'] == permission]
        if any(any(item['event']['op'] == 'owner_result' for item in specialist_rounds.history(db,
                   ['team_supplement_owner', version, source['binding']])) for source in snapshots):
            continue
        try:
            _require_current(db, project, version, _body(db, project, version, permission))
        except ValueError:
            continue
        pending.append(permission)
    return pending
