"""Confirmed normalized research intent, never raw clarification export."""
from copy import deepcopy
import json

import pytest

from app.research_lab import intent_alignment
from test_research_lab_dialogue_u2 import env
from test_round_intent_confirmation import understood, confirm


def confirmed(e, delivery=None):
    project, body = understood(e)
    if delivery is not None:
        body['minimum_delivery'] = delivery
    result = confirm(e, project, body)
    assert result.status_code == 200, result.text
    return project, result.json()


def test_projection_keeps_typed_values_origins_and_only_necessary_fields(env):
    env.p['signal']['origin'] = 'suggested'
    env.p['narrative']['mechanism_hypothesis'] = 'PRIVATE_MECHANISM'
    env.p['issues'] = [dict(target='data.fields', question='核查所需字段是否存在。')]
    project, fact = confirmed(env)
    calls = len(env.calls)
    raw = intent_alignment.research_projection(env.ws.root, project, fact)
    result = json.loads(raw)
    assert result['origin'] == 'user_confirmed_understanding'
    assert result['confirmation_binding'] == fact['binding']
    assert result['proposal_hash'] == fact['proposal_hash']
    assert result['definitions']['signal'] == dict(origin='suggested', value=env.p['signal']['value'])
    assert result['definitions']['population']['value'] == ['X']
    assert result['issues'] == env.p['issues']
    assert result['execution_authorized'] is False
    assert result['research_observations'] is False
    assert 'PRIVATE_MECHANISM' not in raw and 'quote' not in raw and 'evidence' not in raw
    assert env.p['original_text'] not in raw
    assert intent_alignment.research_projection(env.ws.root, project, fact) == raw
    assert len(env.calls) == calls
    with env.ws.connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0


@pytest.mark.parametrize('value', ['C:\\private\\series.csv', '1,2,3,4', 'day,value\n2025-01-01,12'])
def test_confirming_delivery_does_not_authorize_private_material(env, value):
    project, fact = confirmed(env, value)
    with pytest.raises(ValueError, match='unsafe research intent: minimum_delivery'):
        intent_alignment.research_projection(env.ws.root, project, fact)


def test_definition_and_issue_free_text_are_checked(env):
    env.p['signal']['value'] = dict(kind='other', description='C:\\private\\data.parquet')
    project, fact = confirmed(env)
    with pytest.raises(ValueError, match='unsafe research intent: definitions.signal.value.description'):
        intent_alignment.research_projection(env.ws.root, project, fact)


def test_unresolved_fields_remain_unresolved_without_fabricated_definition(env):
    env.p['decision_time'] = dict(origin='unresolved', value=None, evidence=[])
    project, fact = confirmed(env)
    result = json.loads(intent_alignment.research_projection(env.ws.root, project, fact))
    assert result['definitions']['decision_time'] == dict(origin='unresolved', value=None)


def test_current_confirmation_and_proposal_are_required(env):
    project, fact = confirmed(env)
    forged = deepcopy(fact)
    forged['minimum_delivery'] = 'Changed'
    with pytest.raises(ValueError, match='current intent confirmation required'):
        intent_alignment.research_projection(env.ws.root, project, forged)
    assert env.client.post('/projects/' + project + '/answers', json={
        'expected_epoch': 0, 'text': '仅调整对象范围。', 'targets': ['population']}).status_code == 200
    with pytest.raises(ValueError, match='current intent confirmation required'):
        intent_alignment.research_projection(env.ws.root, project, fact)


def test_confirmed_description_metric_is_not_coerced_to_association(env):
    env.p['narrative']['purpose'] = 'description'
    env.p['metric'] = dict(origin='user_explicit', value=dict(kind='other', description='比较每日方向。'),
                          evidence=env.p['population']['evidence'])
    for key in ('signal', 'outcome', 'decision_time'):
        env.p.pop(key)
    project, fact = confirmed(env)
    result = json.loads(intent_alignment.research_projection(env.ws.root, project, fact))
    assert set(result['definitions']) == {'population', 'metric'}
    assert result['definitions']['metric']['value']['description'] == '比较每日方向。'


def test_answer_then_reconfirmed_current_proposal_projects_without_raw_answer(env):
    project, old_fact = confirmed(env)
    answer = '对象改为Y；PRIVATE_SIDE_DETAIL 保留本地。'
    response = env.client.post('/projects/' + project + '/answers', json={
        'expected_epoch': 0, 'text': answer, 'targets': ['population']})
    assert response.status_code == 200, response.text
    env.p['population'] = dict(origin='user_explicit', value=['Y'],
                               evidence=[dict(turn_id='t1', quote=answer)])
    preview = env.client.post('/projects/' + project + '/understanding-preview',
                              json={'expected_epoch': 1})
    assert preview.status_code == 200, preview.text
    grant = env.client.post('/projects/' + project + '/understanding-grants', json={
        'expected_epoch': 1, 'preview_hash': preview.json()['preview_hash'],
        'confirm_external': True, 'confirm_cost': True})
    assert grant.status_code == 200, grant.text
    received = env.client.post('/projects/' + project + '/understanding', json={
        'expected_epoch': 1, 'grant_id': grant.json()['grant_id'], 'request_key': 'b' * 32})
    assert received.status_code == 200, received.text
    state = env.client.get('/projects/' + project + '/intent-alignment').json()
    result = confirm(env, project, dict(expected_epoch=1, **state['proposal'],
        minimum_delivery='提交对象Y的研究设计与限制。', confirm_intent=True))
    assert result.status_code == 200, result.text
    projected = intent_alignment.research_projection(env.ws.root, project, result.json())
    assert json.loads(projected)['definitions']['population']['value'] == ['Y']
    assert 'PRIVATE_SIDE_DETAIL' not in projected and answer not in projected
    with pytest.raises(ValueError, match='current intent confirmation required'):
        intent_alignment.research_projection(env.ws.root, project, old_fact)


def test_issue_text_cannot_export_private_path(env):
    env.p['issues'] = [dict(target='data.fields', question='请读取 C:\\private\\data.csv')]
    project, fact = confirmed(env)
    with pytest.raises(ValueError, match='unsafe research intent: issues.0.question'):
        intent_alignment.research_projection(env.ws.root, project, fact)


def test_changed_current_proposal_cannot_reuse_old_confirmation(env):
    project, fact = confirmed(env)
    with env.ws.connection() as db:
        row = db.execute('SELECT document FROM flow_proposals WHERE proposal_id=?',
                         (fact['proposal_id'],)).fetchone()
        document = json.loads(row['document'])
        document['understanding']['population']['value'] = ['Y']
        db.execute('UPDATE flow_proposals SET document=? WHERE proposal_id=?',
                   (json.dumps(document), fact['proposal_id']))
    with pytest.raises(ValueError, match='current intent confirmation required'):
        intent_alignment.research_projection(env.ws.root, project, fact)
