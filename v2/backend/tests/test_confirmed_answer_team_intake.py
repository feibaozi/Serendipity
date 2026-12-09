"""A confirmed revised understanding must not wait for a second local LLM."""
from copy import deepcopy
import json

from app.api import research_role_transport as transport, research_team_round as review
from app.research_lab import team_alignment
from app.research_lab.understanding_v2_channel import PROTOCOL
from test_research_lab_dialogue_u2 import env


def test_confirmed_answer_enters_normal_queue_without_local_alignment(env, monkeypatch):
    e = env
    project = e.f.create(e.p['original_text'])
    base = '/projects/' + project
    answer = 'Keep retrospective association; inspect source availability as a team.'
    response = e.client.post(base + '/answers', json=dict(expected_epoch=0, text=answer,
                                                       targets=['narrative.purpose']))
    assert response.status_code == 200, response.text
    proposal = deepcopy(e.p)
    proposal['narrative']['evidence']['purpose'] = [dict(turn_id='t1', quote=answer)]
    def sender(route, packet, output, *, before_send):
        before_send()
        return dict(content=json.dumps(proposal), finish_reason='stop', usage=None)
    monkeypatch.setattr(PROTOCOL, 'send', sender)
    preview = e.client.post(base + '/understanding-preview', json=dict(expected_epoch=1))
    assert preview.status_code == 200, preview.text
    grant = e.client.post(base + '/understanding-grants', json=dict(expected_epoch=1,
        preview_hash=preview.json()['preview_hash'], confirm_external=True, confirm_cost=True))
    assert grant.status_code == 200, grant.text
    received = e.client.post(base + '/understanding', json=dict(expected_epoch=1,
        grant_id=grant.json()['grant_id'], request_key='b' * 32))
    assert received.status_code == 200 and received.json()['status'] == 'returned', received.text
    current = e.client.get(base + '/intent-alignment').json()['proposal']
    confirmed = e.client.post(base + '/intent-confirmations', json=dict(expected_epoch=1, confirm_intent=True,
        **current, minimum_delivery='Check the original association question; keep unavailable inputs explicit.'))
    assert confirmed.status_code == 200, confirmed.text
    scope = e.client.get(base + '/chain').json()['scope_hash']
    chain = e.client.post(base + '/chain', json=dict(scope_hash=scope, confirm_limits=True,
        limits=dict(model_calls=None, tokens=None, cost_micros=None, compute_attempts=0, rounds=None),
        ttl_seconds=600))
    assert chain.status_code == 200, chain.text
    monkeypatch.setattr(team_alignment, 'projection', lambda *a, **k: None)
    monkeypatch.setattr(transport.model_channel, 'send_once',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('Queue cannot send a model')))
    panel = e.client.get(base + '/team-review')
    assert panel.status_code == 200 and panel.json()['can_start'], panel.text
    question, materials, version, _ = review.context(e.ws.root, project)
    assert 'alignment_pending' not in materials
    assert 'research_intent' in materials
    assert answer not in materials['research_intent']
    assert 'evidence' not in json.loads(materials['research_intent'])
    queued = e.client.post(base + '/team-review/jobs', json=dict(review_version=version, allow_role_projection=True))
    assert queued.status_code == 202 and queued.json()['state'] == 'queued', queued.text
    assert e.f.read(project)['dataset_id'] is None
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0


def test_unconfirmed_intent_cannot_queue_or_send_even_with_team_chain(env, monkeypatch):
    e = env
    project = e.f.create(e.p['original_text'])
    base = '/projects/' + project
    scope = e.client.get(base + '/chain').json()['scope_hash']
    chain = e.client.post(base + '/chain', json=dict(scope_hash=scope, confirm_limits=True,
        limits=dict(model_calls=None, tokens=None, cost_micros=None, compute_attempts=0, rounds=None),
        ttl_seconds=600))
    assert chain.status_code == 200, chain.text
    monkeypatch.setattr(transport.model_channel, 'send_once',
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError('Unconfirmed intent sent a model')))
    panel = e.client.get(base + '/team-review')
    assert panel.status_code == 200 and not panel.json()['can_start'], panel.text
    queued = e.client.post(base + '/team-review/jobs', json=dict(review_version=panel.json()['review_version'], allow_role_projection=True))
    assert queued.status_code == 409, queued.text
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0] == 0
