"""Intent confirmation is versioned, explicit and separate from computation."""
import json

import pytest

from test_research_lab_dialogue_u2 import env, quote, grant, invoke


def understood(e):
    result = e.client.post('/projects', json={'original_text': e.p['original_text']})
    project = result.json()['project_id']
    authorization = grant(e, project, quote(e, project))
    assert invoke(e, project, authorization).status_code == 200
    state = e.client.get('/projects/' + project + '/intent-alignment').json()
    assert not state['confirmed']
    body = dict(expected_epoch=state['epoch'], **state['proposal'],
                minimum_delivery='提供每日方向对照、各类天数和可核查例日。', confirm_intent=True)
    return project, body


def confirm(e, project, body):
    return e.client.post('/projects/' + project + '/intent-confirmations', json=body)


def test_explicit_confirmation_is_persistent_idempotent_and_model_free(env):
    e = env
    project, body = understood(e)
    calls_before = len(e.calls)
    result = confirm(e, project, body)
    assert result.status_code == 200, result.text
    fact = result.json()
    assert fact['minimum_delivery_origin'] == 'user_confirmed'
    assert fact['original_text'] == e.p['original_text']
    assert fact['minimum_delivery'] == body['minimum_delivery']
    assert confirm(e, project, body).json() == fact
    assert e.client.get('/projects/' + project + '/intent-alignment').json()['confirmation'] == fact
    detail = e.client.get('/projects/' + project).json()
    assert detail['intent_confirmations'] == [fact]
    assert detail['plan'] is None
    assert len(e.calls) == calls_before
    with e.ws.connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0
    assert not list(e.ws.root.glob('team-review-*.sqlite'))


@pytest.mark.parametrize('change', [
    {'expected_epoch': 1}, {'proposal_id': 'f' * 32}, {'proposal_hash': 'e' * 64},
    {'minimum_delivery': '   '},
])
def test_stale_or_invalid_confirmation_does_not_record_fact(env, change):
    project, body = understood(env)
    result = confirm(env, project, dict(body, **change))
    assert result.status_code == 409, result.text
    assert not env.client.get('/projects/' + project + '/intent-alignment').json()['confirmed']


def test_conflicting_delivery_cannot_overwrite_confirmation(env):
    project, body = understood(env)
    first = confirm(env, project, body).json()
    assert confirm(env, project, dict(body, minimum_delivery='改成预测任务。')).status_code == 409
    assert env.client.get('/projects/' + project + '/intent-alignment').json()['confirmation'] == first


def test_answer_invalidates_confirmation_preserving_original_fact(env):
    project, body = understood(env)
    first = confirm(env, project, body).json()
    answer = env.client.post('/projects/' + project + '/answers', json={
        'expected_epoch': 0, 'text': '改为另一段时期。', 'targets': ['population']})
    assert answer.status_code == 200, answer.text
    current = env.client.get('/projects/' + project + '/intent-alignment').json()
    assert not current['confirmed'] and current['proposal'] is None
    assert confirm(env, project, body).status_code == 409
    assert env.client.get('/projects/' + project).json()['intent_confirmations'] == [first]


@pytest.mark.parametrize('value', [False, 1, 'true'])
def test_confirmation_requires_literal_user_action(env, value):
    project, body = understood(env)
    assert confirm(env, project, dict(body, confirm_intent=value)).status_code == 422


def test_changed_displayed_proposal_invalidates_old_confirmation_hash(env):
    project, body = understood(env)
    with env.ws.connection() as db:
        row = db.execute('SELECT document FROM flow_proposals WHERE proposal_id=?', (body['proposal_id'],)).fetchone()
        document = json.loads(row['document'])
        document['understanding']['original_text'] += '修订展示版本'
        db.execute('UPDATE flow_proposals SET document=? WHERE proposal_id=?', (json.dumps(document), body['proposal_id']))
    assert confirm(env, project, body).status_code == 409


def test_corrupt_saved_fact_is_rejected_on_refresh_and_duplicate(env):
    project, body = understood(env)
    assert confirm(env, project, body).status_code == 200
    with env.ws.connection() as db:
        row = db.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        document = json.loads(row['document'])
        document['intent_confirmations'][0]['minimum_delivery'] = '被改写的目标'
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?', (json.dumps(document), project))
    assert env.client.get('/projects/' + project + '/intent-alignment').status_code == 409
    assert confirm(env, project, body).status_code == 409
