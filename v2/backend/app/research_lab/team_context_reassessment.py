"""Technical reassessment of confirmed intent omitted from a paid owner input.

The original answer and accepted result stay immutable. This marker is not a
new user answer, observation, model permission, or research decision.
"""
from copy import deepcopy
from contextlib import closing
import getpass
import json
import sqlite3

from . import team_dispatch as dispatch, team_dispatch_summary as summaries
from . import team_owner_work as owners, team_user_clarification as clarifications
from .planning import seal


REASON = 'confirmed_intent_omitted_from_paid_projection'


def _expected(db, project, version, receipt, wire):
    saved = summaries.require_owner_summary(db, version, receipt)
    event = saved['event']
    known = owners.require_known_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    packet = known['packet']
    producer = event['producer']
    if producer['slot'] != 'owner_work' or seal(wire) != producer['wire_hash']:
        raise ValueError('context reassessment requires the original paid owner wire')
    body = json.loads(wire[1]['content'])
    if (body['project'], body['version'], body['owner_work_id'], body['binding']) != (
            project, version, event['owner_work_id'], packet['binding']):
        raise ValueError('context reassessment wire belongs to another owner step')
    if event['summary']['next_step'] != 'ask_user':
        raise ValueError('context reassessment requires a material clarification inconsistency')
    sent = body['current_business_request']['evidence'].get('user_clarifications', [])
    sent_ids = {item['binding'] for item in sent}
    selected = {item['task_id']: item for item in event['summary']['items'] if item['outcome'] == 'adopt'}
    omitted = []
    for item in event['evidence'].get('user_clarifications', []):
        proof = clarifications.require_evidence(db, project, version, item['binding'])
        actual = clarifications.evidence(db, project, version, item['binding'])
        if actual != item:
            raise ValueError('context reassessment changed confirmed intent')
        scope = proof['scope']
        choice = selected.get(scope['task_id'])
        if item['binding'] not in sent_ids and choice and choice['work_id'] == scope['work_id']:
            omitted.append(item['binding'])
    if not omitted:
        raise ValueError('no adopted answered question was omitted from the paid projection')
    return dict(op='context_reassessment', project=project, review_version=version,
        previous_summary_receipt=receipt, clarification_bindings=sorted(omitted),
        source_producer=deepcopy(producer), paid_wire=deepcopy(wire), reason=REASON,
        authorized_to_execute=False)


def require_record(db, version, row):
    event = row['event']
    history = dispatch._history(db, version)
    positions = [index for index, actual in enumerate(history) if actual['binding'] == row['binding']]
    if len(positions) != 1 or history[positions[0]] != row:
        raise ValueError('context reassessment requires its actual dispatch record')
    prior = summaries._saved(db, version, receipt=event['previous_summary_receipt'])
    head = prior['event']['evidence']['round_head'] if prior else None
    heads = [index for index, actual in enumerate(history) if actual['binding'] == head]
    if len(heads) != 1 or heads[0] >= positions[0]:
        raise ValueError('context reassessment must follow its original summary evidence')
    project = history[0]['event']['project']
    expected = _expected(db, project, version, event['previous_summary_receipt'], event['paid_wire'])
    if event != expected:
        raise ValueError('context reassessment differs from its exact original facts')
    return dict(binding=row['binding'], previous_summary_receipt=event['previous_summary_receipt'],
        clarification_bindings=event['clarification_bindings'], reason=REASON)


def summary_records(db, version, rows):
    return [require_record(db, version, row) for row in rows if row['event']['op'] == 'context_reassessment']


def pending(db, version):
    saved = summaries._saved(db, version)
    if saved is None:
        return []
    return [item for item in summary_records(db, version, dispatch._history(db, version))
            if item['previous_summary_receipt'] == saved['binding']]


def request(root, project, *, expected_version, expected_summary):
    from app.api import research_team_actions as actions, research_team_worker as worker
    from app.api import research_role_transport as transport, research_team_round as review
    from . import dialogue, project_closure, team_model_authorization as authorization
    dialogue.read_dialogue(root, project)
    if project_closure.status(root, project)['closed']:
        raise ValueError('project is closed')
    _, _, version, path = review.context(root, project)
    if version != expected_version or not path.is_file():
        raise ValueError('current original review required for context reassessment')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        existing = [row for row in dispatch._history(db, version)
                    if row['event']['op'] == 'context_reassessment'
                    and row['event']['previous_summary_receipt'] == expected_summary]
        if existing:
            if len(existing) != 1:
                raise ValueError('duplicate context reassessment markers')
            require_record(db, version, existing[0])
            return dict(binding=existing[0]['binding'], state='recorded', authorized_to_execute=False)
    with actions._current(root, project, expected_version, expected_summary) as (db, saved):
        jobs = [job for job in worker.jobs(root, project) if job.review_version == expected_version]
        if len(jobs) != 1:
            raise ValueError('context reassessment requires one original job')
        job, = jobs
        if (job.state != 'completed' or job.round_number != 1
                or (job.decision or {}).get('summary_receipt') != expected_summary
                or (job.decision or {}).get('action') != 'ask_user'):
            raise ValueError('context reassessment requires its current completed clarification')
        producer = summaries.require_owner_summary(db, expected_version, expected_summary)['event']['producer']
        with dialogue.connection(root) as metadata:
            chain, _ = authorization._scope(metadata, job.chain_id, project, current=True)
            if chain['owner'] != getpass.getuser():
                raise PermissionError('original context owner required')
            rows = metadata.execute('SELECT input_document FROM model_receipts WHERE request_key=?',
                                    (producer['ticket'],)).fetchall()
            outstanding = metadata.execute('SELECT r.result FROM chain_model_links l JOIN model_receipts r '
                'ON r.grant_id=l.grant_id AND r.request_key=l.request_key '
                'WHERE l.project_id=? AND l.chain_id=?', (project, job.chain_id)).fetchall()
            if any(json.loads(item[0])['status'] == 'unknown' for item in outstanding):
                raise ValueError('original model transport must be reconciled before context reassessment')
        if len(rows) != 1:
            raise ValueError('context reassessment requires one original model receipt')
        wire = json.loads(rows[0][0])
        actual = summaries.require_owner_summary(db, expected_version, expected_summary)['event']
        known = owners.require_known_result(db, expected_version, actual['owner_work_id'], actual['owner_step_binding'])
        if transport._known_reply(root, project, 'owner_work', producer['ticket'], job.chain_id, expected_wire_hash=producer['wire_hash']) != known['raw']:
            raise ValueError('context reassessment has no exact paid owner return')
        event = _expected(db, project, expected_version, expected_summary, wire)
        history = dispatch._history(db, expected_version)
        existing = [row for row in history if row['event']['op'] == 'context_reassessment'
                    and row['event']['previous_summary_receipt'] == expected_summary]
        if existing:
            if len(existing) != 1 or existing[0]['event'] != event:
                raise ValueError('conflicting context reassessment')
            return dict(binding=existing[0]['binding'], state='recorded', authorized_to_execute=False)
        dispatch._append(db, expected_version, history, event)
        row = dispatch._history(db, expected_version)[-1]
        require_record(db, expected_version, row)
        return dict(binding=row['binding'], state='recorded', authorized_to_execute=False)


def require_new_question(db, version, evidence, summary):
    from .team_confirmed_intent import require_new_question as validate
    project = dispatch._history(db, version)[0]['event']['project']
    answered = []
    for item in evidence.get('user_clarifications', []):
        proof = clarifications.require_evidence(db, project, version, item['binding'])
        scope = proof['scope']
        if 'request_id' in scope:
            answered.append(dict(binding=item['binding'],**{key:scope[key] for key in (
                'owner_work_id','owner_step_binding','request_id','question','request_kind','request_scope')}))
        else:
            answered.append(dict(binding=item['binding'], task_id=scope['task_id'],
                work_id=scope['work_id'], question=scope['question']))
    validate(evidence, summary, answered=answered)
