"""Legacy model budgets do not grant the new synthetic execution capability.

The current team-authorized positive is already exercised by
test_team_prototype_api[run_sample]; this slice does not rerun it.
"""
from contextlib import closing
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as review, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import chain_budget, prototype_runner, team_dispatch as dispatch
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_prototype_runner import sample


BOUNDED = dict(model_calls=8, tokens=4_100_000, cost_micros=26_000_000, compute_attempts=0, rounds=1)


def chain_document(env, chain):
    with env.ws.connection(readonly=True) as db:
        return json.loads(db.execute('SELECT document FROM research_chains WHERE chain_id=?', (chain,)).fetchone()[0])


def test_legacy_bounded_paid_role_request_cannot_start_synthetic_worker(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核目录和方法能力边界。', env.d['dataset_id'])
    chain = chain_budget.ResearchChain(env.ws).create(project, BOUNDED, confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live')
    original_authorization = chain_document(env, chain)
    assert 'team_authorization' not in original_authorization and 'prototype_authorization' not in original_authorization
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    question, materials, version, path = review.context(root, project)
    assert set(materials) == {'dataset'}
    first = compile_jobs(question, dict(initial_answer='核对本职责能力。', minimum_delivery='有依据的能力和限制。',
        assignments=[dict(task_ref='design', role='data', goal='核查方法样例能力。', completion_criteria='保留依据及限制。',
                          refs=['dataset'], depends_on=[])]), review_version=version, allowed_refs=materials)
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        task_id, = state['tasks']
        request = dispatch.dispatch(db, version, task_id)
    raw = dict(tool_request=dict(op='prototype_run', prototype=sample()))
    sends = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        sends.append(build_messages.__self__.purpose)
        assert str(root) not in json.dumps(messages)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    assert provider is not None
    actual_request = provider.role('data', request)
    assert actual_request == raw and sends == ['precompute_team:data']
    with env.ws.connection(readonly=True) as db:
        paid, = db.execute('SELECT request_key,result FROM model_receipts').fetchall()
    receipt = json.loads(paid[1])
    assert paid[0] == transport.task_ticket(project, version, request)
    assert receipt['status'] == 'returned' and receipt['understanding'] == raw
    launches = []
    actual_launch = prototype_runner.subprocess.Popen

    def launch(*args, **kwargs):
        child = actual_launch(*args, **kwargs)
        launches.append(child)
        return child

    monkeypatch.setattr(prototype_runner.subprocess, 'Popen', launch)
    result = tools.accept(root, project, version, task_id, request['binding'], chain, 1, actual_request, turn=0)
    assert chain_document(env, chain) == original_authorization
    assert chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
    assert all(child.poll() is not None for child in launches)
    # Permission must be checked before the controlled runner is invoked.
    assert launches == [], (result['status'], result.get('execution'), [child.pid for child in launches])
    assert result['status'] == 'rejected' and not result.get('actual_output')
    assert result.get('formal_execution_authorized') is False


@pytest.mark.parametrize('authorization', ['bounded', 'team'])
def test_chain_documents_keep_execution_permission_distinct_from_legacy_budget(env, authorization):
    project = env.f.create('银行与科技盘中联动：核对当前已审范围。', env.d['dataset_id'])
    policy = {} if authorization == 'bounded' else dict(team_authorization='a' * 64)
    limits = BOUNDED if authorization == 'bounded' else chain_budget.TEAM_OBSERVATION_LIMITS
    chain = chain_budget.ResearchChain(env.ws).create(project, limits, confirmed_by=getpass.getuser(), ttl_seconds=600,
                                                    mode='live', **policy)
    document = chain_document(env, chain)
    assert document['limits'] == limits
    if authorization == 'bounded':
        assert 'team_authorization' not in document
    else:
        assert document['team_authorization'] == 'a' * 64 and document['limits']['model_calls'] is None
    assert document['limits']['compute_attempts'] == 0
    # Document contrast only: reuse the already passed current-team normal chain
    # for execution evidence, rather than starting another successful worker.
