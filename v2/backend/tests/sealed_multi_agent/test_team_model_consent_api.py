"""The authenticated team chain request and its consent commit together."""
import json

import pytest
from fastapi import HTTPException

from app.api import research_lab as api
from app.research_lab import chain_budget, team_model_authorization
from test_research_lab_dialogue_u2 import env


def test_team_observation_create_records_the_owner_request_and_bounded_consent(env, monkeypatch):
    project = env.f.create('核对目录范围和研究方法。', env.d['dataset_id'])
    scope = chain_budget.project_status(env.ws.root, project)
    request = api.ChainCreate(scope_hash=scope['scope_hash'], limits=chain_budget.TeamObservationLimits(
        **chain_budget.TEAM_OBSERVATION_LIMITS), ttl_seconds=600, confirm_limits=True)
    record = team_model_authorization.record_owner_consent

    def refuse(*args, **kwargs):
        raise ValueError('forced consent write failure')

    monkeypatch.setattr(team_model_authorization, 'record_owner_consent', refuse)
    with pytest.raises(HTTPException) as failure:
        api.create_chain(project, request)
    assert failure.value.status_code == 409
    assert chain_budget.project_status(env.ws.root, project)['chain'] is None

    monkeypatch.setattr(team_model_authorization, 'record_owner_consent', record)
    chain = api.create_chain(project, request)['chain']
    with env.ws.connection(readonly=True) as db:
        source, consent = [json.loads(row[0]) for row in db.execute(
            'SELECT event FROM team_model_authorizations WHERE chain_id=? ORDER BY rowid', (chain['chain_id'],))]
        assert db.execute('SELECT count(*) FROM model_grants').fetchone()[0] == 0
    assert source['source_facts']['request'] == request.model_dump()
    assert consent['consent']['mode'] == 'bounded'
    assert consent['consent']['user_valid_until'] == chain['expires_at']
