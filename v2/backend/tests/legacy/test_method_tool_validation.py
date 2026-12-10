"""Invalid synthetic input reaches its author with bounded field diagnostics."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_dispatch as dispatch
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_team_dispatch import sample_reply
from test_team_prototype_runner import sample


def test_pure_validation_diagnostic_omits_arbitrary_input_and_paths():
    spec = sample()
    spec['output'] = 'C:/PRIVATE_INPUT_SECRET'
    result = tools._prototype_result(None, None, None, None, None, None, 0, spec)
    assert result['status'] == 'invalid_spec'
    assert result['safe_errors'] == [dict(path=['output'], code='schema_validation', type='string_pattern_mismatch')]
    assert 'PRIVATE_INPUT_SECRET' not in json.dumps(result)


def test_actual_sdk_role_receives_validation_error_then_corrects_and_executes(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Inspect a synthetic method.',
        minimum_delivery='Method evidence and limits.', assignments=[dict(task_ref='method', role='method',
            goal='Trial a synthetic method.', completion_criteria='Explain actual trial evidence.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    invalid = deepcopy(sample())
    invalid['output'] = 'undefined_output'
    s['outputs'].extend([
        dict(content='', tool_calls=[dict(id='first', name='research_method_tool',
            args=dict(request=dict(op='prototype_run', prototype=invalid)))]),
        dict(content='', tool_calls=[dict(id='corrected', name='research_method_tool',
            args=dict(request=dict(op='prototype_run', prototype=sample())))]),
        dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[]),
    ])
    original_send = transport.model_channel.send_once
    shown = []
    def send(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose == 'precompute_team:method_harness':
            body = json.loads(messages[-1]['content'])
            if body['history']:
                result = json.loads(body['history'][-1]['value'])['local_tool_receipt']
                if result['status'] == 'invalid_spec':
                    assert result['safe_errors'][0]['message'] == 'output must identify a declared table or step'
                    assert not list((s['root'] / 'prototype-attempts').glob('*/attempt.json'))
                    shown.append('validation')
                else:
                    assert result['status'] == 'matched' and result['execution']['kind'] == 'executed'
                    shown.append('execution')
        return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    raw, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    assert shown == ['validation', 'execution']
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, raw, producer=producer)
        assert dispatch.status(db, s['version'])['tasks'][task['task_id']]['state'] == 'returned'
