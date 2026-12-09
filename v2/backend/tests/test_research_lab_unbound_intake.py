"""Normal intake can persist a question before a research source is selected."""
import json

import pytest

from test_research_lab_dialogue_u2 import env


@pytest.mark.parametrize('source_field', [{}, {'dataset_id': None}])
def test_empty_catalogue_question_survives_reload_and_local_answer(env, source_field):
    e = env
    with e.ws.connection() as db:
        db.execute('DELETE FROM flow_sources')
        db.execute('DELETE FROM flow_v2_facts')
    assert e.client.get('/datasets').json()['items'] == []
    result = e.client.post('/projects', json={'original_text': '解释两个对象的每日方向。', **source_field})
    assert result.status_code == 200, result.text
    project = result.json()['project_id']
    first = e.client.get('/projects/' + project).json()
    assert first['original_text'] == '解释两个对象的每日方向。'
    assert first['dataset_id'] is None
    assert first['epoch'] == 0
    assert first['plan'] is None
    assert e.f.read(project)['dataset_id'] is None
    answer = e.client.post('/projects/' + project + '/answers', json={
        'text': '只比较所问月份。', 'expected_epoch': 0, 'targets': ['population']})
    assert answer.status_code == 200, answer.text
    refreshed = e.client.get('/projects/' + project).json()
    assert refreshed['epoch'] == 1
    assert refreshed['answers'] == ['只比较所问月份。']
    assert refreshed['dataset_id'] is None
    assert e.client.get('/projects/' + project + '/plan').json()['plan'] is None
    with e.ws.connection(readonly=True) as db:
        for table in ('flow_sources', 'flow_v2_facts', 'model_grants', 'model_receipts',
                      'flow_grants', 'flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0
    assert not e.calls


@pytest.mark.parametrize('dataset_id', ['', 'unregistered-source'])
def test_explicit_invalid_source_does_not_create_project(env, dataset_id):
    result = env.client.post('/projects', json={'original_text': '核对资料。', 'dataset_id': dataset_id})
    assert result.status_code == (422 if dataset_id == '' else 409)
    with env.ws.connection(readonly=True) as db:
        assert db.execute('SELECT COUNT(*) FROM flow_sessions').fetchone()[0] == 0
    assert not env.calls


def test_explicit_denied_source_stays_denied(env):
    with env.ws.connection() as db:
        row = db.execute('SELECT dataset_id,document FROM flow_sources').fetchone()
        document = json.loads(row['document'])
        document['research_allowed'] = False
        db.execute('UPDATE flow_sources SET document=? WHERE dataset_id=?',
                   (json.dumps(document), row['dataset_id']))
    result = env.client.post('/projects', json={'original_text': '核对资料。', 'dataset_id': row['dataset_id']})
    assert result.status_code == 409
    with env.ws.connection(readonly=True) as db:
        assert db.execute('SELECT COUNT(*) FROM flow_sessions').fetchone()[0] == 0


def test_unbound_source_dependent_action_has_explicit_error(env):
    project = env.f.create('先确认原意。')
    with pytest.raises(ValueError, match='no selected research source'):
        env.f._source(env.f.read(project)['dataset_id'])
    assert not env.calls


@pytest.mark.parametrize('operation,body', [
    ('plan-preview', {'expected_epoch': 0, 'proposal_id': 'a' * 32}),
    ('plan-confirmations', {'expected_epoch': 0, 'plan_hash': 'b' * 64, 'confirm': True}),
    ('start', {'approval_id': 'c' * 32, 'confirm_start': True}),
])
def test_formal_operations_without_source_are_state_errors_without_execution(env, operation, body):
    project = env.f.create('先确认原意。')
    result = env.client.post('/projects/' + project + '/' + operation, json=body)
    assert result.status_code == 409, result.text
    with env.ws.connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts', 'model_receipts'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0
    assert not env.calls
