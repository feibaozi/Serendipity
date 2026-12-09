"""Intent-only understanding uses normal HTTP grants without a fabricated source."""
import pytest

from test_research_lab_dialogue_u2 import env, quote, grant, invoke


def test_empty_catalogue_understanding_round_trip(env):
    e = env
    with e.ws.connection() as db:
        db.execute('DELETE FROM flow_sources')
        db.execute('DELETE FROM flow_v2_facts')
    created = e.client.post('/projects', json={'original_text': e.p['original_text']})
    assert created.status_code == 200, created.text
    project = created.json()['project_id']
    preview = quote(e, project)
    assert preview['external_payload']['data_catalog'] is None
    assert preview['external_payload']['capability_ref'] is None
    assert preview['authorization_available']
    assert not e.calls
    authorization = grant(e, project, preview)
    response = invoke(e, project, authorization)
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'returned'
    assert len(e.calls) == 1
    detail = e.client.get('/projects/' + project).json()
    assert detail['dataset_id'] is None
    assert detail['proposal']['is_current']
    assert detail['plan'] is None
    with e.ws.connection(readonly=True) as db:
        for table in ('flow_sources', 'flow_v2_facts', 'flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] == 0


def test_intent_grant_rejects_later_source_binding(env):
    e = env
    project = e.f.create(e.p['original_text'])
    preview = quote(e, project)
    authorization = grant(e, project, preview)
    session = e.f.read(project)
    session['dataset_id'] = e.d['dataset_id']
    e.f._save(session)
    response = invoke(e, project, authorization)
    assert response.status_code == 409, response.text
    assert not e.calls


def test_unbound_team_scope_is_question_only_and_still_rejects_other_material(env, monkeypatch):
    from app.api import research_role_transport as transport

    project = env.f.create(env.p['original_text'])
    question, materials, version, path = transport._scope(env.ws.root, project)
    assert question == env.p['original_text']
    assert materials == {}
    assert not path.exists()
    monkeypatch.setattr(transport.research_team_round, 'context',
                        lambda *args: (question, dict(materials, arbitrary='private'), version, path))
    with pytest.raises(ValueError, match='materials outside team release'):
        transport._scope(env.ws.root, project)
    assert not env.calls


def test_understanding_returned_does_not_implicitly_confirm_first_assignment(env):
    from app.api import research_role_transport as transport

    e = env
    project = e.f.create(e.p['original_text'])
    authorization = grant(e, project, quote(e, project))
    assert invoke(e, project, authorization).json()['status'] == 'returned'
    _, _, version, path = transport._scope(e.ws.root, project)
    with pytest.raises(ValueError, match='confirm the current research intent'):
        transport.lead_start_context(e.ws.root, project, version, 'not-an-authorized-chain')
    assert not path.exists()
    assert len(e.calls) == 1


def test_confirmed_unbound_intent_can_prepare_lead_under_real_chain_checks(env, monkeypatch):
    from copy import deepcopy
    import getpass
    from app.api import research_role_transport as transport
    from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
    from test_research_lab_dialogue_u2 import ROUTE

    e = env
    project = e.f.create(e.p['original_text'])
    assert invoke(e, project, grant(e, project, quote(e, project))).json()['status'] == 'returned'
    state = e.client.get('/projects/' + project + '/intent-alignment').json()
    confirmed = e.client.post('/projects/' + project + '/intent-confirmations', json={
        'expected_epoch': state['epoch'], **state['proposal'],
        'minimum_delivery': '说明可验证的范围，并给出后续研究计划。', 'confirm_intent': True})
    assert confirmed.status_code == 200, confirmed.text
    chain = ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live',
        team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    _, materials, version, path = transport._scope(e.ws.root, project)
    prepared = transport.lead_start_context(e.ws.root, project, version, chain)
    assert prepared['materials'] == materials
    assert 'dataset' not in materials
    assert not path.exists()
    assert len(e.calls) == 1
    # Exercise the local container contract after the real permission checks.
    import sqlite3
    from contextlib import closing
    from app.research_lab import team_dispatch, team_lead_work
    with closing(sqlite3.connect(path)) as db, db:
        team_dispatch.bootstrap(db, version, project=project,
            question=prepared['question'], materials=prepared['materials'],
            lead_request_binding=prepared['lead_request_binding'],
            authorization_binding=prepared['authorization_binding'])
        business = team_lead_work.business_request(db, version,
            dict(stage='lead', request_binding=prepared['lead_request_binding']))
        assert business['minimum_delivery'] == confirmed.json()['minimum_delivery']
