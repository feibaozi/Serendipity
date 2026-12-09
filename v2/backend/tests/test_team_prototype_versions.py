"""Real paid sample turns: scoped parents and output reuse, without another worker."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import prototype_runner, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_prototype_runner import sample


@pytest.mark.parametrize('revision', ['expectation', 'wording', 'unseen_parent'])
def test_paid_prototype_revision_reuses_output_and_requires_visible_parent(env, monkeypatch, revision):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核方法能力与限制。', env.d['dataset_id'])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    question, materials, version, path = rounds.context(root, project)
    first = compile_jobs(question, dict(initial_answer='先核方法能力。', minimum_delivery='可复核的设计边界。',
        assignments=[dict(task_ref='design', role='data', goal='自行核对合成样例。', completion_criteria='保留差异与限制。',
            refs=['dataset'], depends_on=[])]), review_version=version, allowed_refs=materials)
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        packet = dispatch.dispatch(db, version, first['assignments'][0]['task_id'])
    value = sample()
    value['expectation']['table']['rows'][0]['difference'] = 9.0
    state = dict(raw=dict(tool_request=dict(op='prototype_run', prototype=value)))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        return dict(content=json.dumps(state['raw']), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    paid = provider.role('data', packet)
    initial = tools.accept(root, project, version, packet['task_id'], packet['binding'], chain, 1, paid, turn=0)
    assert initial['status'] == 'mismatched'
    with closing(sqlite3.connect(path)) as db:
        source, = tools.consumed_sources(db, version, packet['task_id'], packet['binding'])
    modified = deepcopy(value)
    modified['purpose'] = 'A different explanation of the same sample.'
    if revision == 'expectation':
        modified['parent_prototype'] = source
        modified['revision_reason'] = 'Correct my expected value, without claiming independent validation.'
        modified['expectation']['table']['rows'][0]['difference'] = 2.0
    elif revision == 'unseen_parent':
        modified['parent_prototype'] = 'prototype:' + 'f' * 64
        modified['tables']['sample']['rows'][0]['left'] = 6.0
    state['raw'] = dict(tool_request=dict(op='prototype_run', prototype=modified))
    paid_revision = provider.tool_turn('data', packet, 0, initial)

    def forbidden(*args, **kwargs):
        raise AssertionError('A reused output or invisible parent must not launch another worker')

    monkeypatch.setattr(prototype_runner, 'run', forbidden)
    result = tools.accept(root, project, version, packet['task_id'], packet['binding'], chain, 1, paid_revision, turn=1)
    if revision == 'unseen_parent':
        assert result['status'] == 'rejected' and result['reason'] == 'Prototype parent was not visible to this task step.'
    else:
        assert result['execution'] == dict(kind='reused_output', source_ref=source,
            reuse_reason='expectation_only' if revision == 'expectation' else 'no_executable_change')
        assert result['status'] == ('matched' if revision == 'expectation' else 'mismatched')
        assert result['kernel_fingerprint'] == initial['kernel_fingerprint']
        assert result['actual_output'] == initial['actual_output']
        assert result['usage'] is None
        tools.require_current_result(root, dict(project=project, review_version=version), result)
    assert rounds.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
