"""Real SDK preparation/callback and fixed Provider, with graph execution isolated."""
from contextlib import closing
import json
import sqlite3
import sys

import pytest

from app.api import research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_dispatch as team, specialist_pilot as pilot
from app.research_lab.planning import canonical
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
def test_sdk_callback_passes_actual_task_menu_to_fixed_provider(initial_owner, monkeypatch, kind):
    pytest.importorskip('deepagents')
    from app.research_lab import method_harness
    from langchain_core.utils.function_calling import convert_to_openai_tool
    s = initial_owner
    if kind == 'primary':
        decision = dict(business_decision=dict(initial_answer='Check a candidate.', minimum_delivery='Evidence and limits.',
            assignments=[dict(role='method', goal='Design a candidate.', completion_criteria='Cite evidence.',
                              refs=['dataset'], method_delivery='candidate')]))
        raw = sample_reply('method', 'dataset')
    else:
        decision = dict(ask_role=dict(role='method', question='Check the narrow question.', decision_use='Choose next check.',
                                      refs=[], continuation=None))
        raw = dict(status='unknown', finding='No method evidence was requested.', refs=[])
    accept(s, s['packet'], decision)
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = team.status(db, s['version'])['tasks'].values()
        packet = team.dispatch(db, s['version'], task['task_id'])
        task = team._sent(team._history(db, s['version']), task['task_id'])['task']
    allowed = pilot.method_trial_selection_allowed(task)
    if kind == 'assistance':
        assert not allowed
    observed = []
    menu_scopes, menu_proofs, actual_proofs = [], [], []
    in_menu = []
    actual = s['provider'].method_harness_call
    pure = tools._completion_packet
    source_proof, consumed = tools._prove_source, tools.consumed_sources

    def project(*args):
        menu = sys._getframe(1).f_code.co_name == 'call_model'
        if menu:
            in_menu.append(1)
            menu_scopes.append(args[3])
        try:
            return pure(*args)
        finally:
            if menu:
                in_menu.pop()

    def prove(*args, **kwargs):
        (menu_proofs if in_menu else actual_proofs).append('source')
        return source_proof(*args, **kwargs)

    def sources(*args, **kwargs):
        if in_menu:
            menu_proofs.append('consumed_sources')
        return consumed(*args, **kwargs)

    def call(packet, step, transcript, schemas, **kwargs):
        research = next(schema for schema in schemas if schema['name'] == 'research_method_tool')
        runs = [op for op in research['parameters']['properties']['request']['oneOf']
                if op['properties']['op'].get('const') == 'prototype_run']
        assert runs
        assert all(('method_design' in op['properties']) is allowed for op in runs)
        if allowed:
            assert all({'type': 'null'} in op['properties']['method_design']['anyOf'] for op in runs)
        observed.append(schemas)
        return actual(packet, step, transcript, schemas, **kwargs)

    def one_node(**kwargs):
        schemas = [convert_to_openai_tool(tool) for tool in kwargs['tools']]
        reply = kwargs['call_model'](kwargs['messages'], schemas)
        if kind == 'primary':
            from langchain_core.messages import convert_to_openai_messages
            request = reply.tool_calls[0]['args']['request']
            result = tools.accept(s['root'], s['project'], s['version'], packet['task_id'], packet['binding'],
                                  s['chain'], 1, dict(tool_request=request), turn=0)
            following = kwargs['messages'] + convert_to_openai_messages([reply]) + [dict(role='tool',
                name='research_method_tool', tool_call_id=reply.tool_calls[0]['id'], content=canonical(result))]
            reply = kwargs['call_model'](following, schemas)
        return dict(messages=[reply])

    monkeypatch.setattr(s['provider'], 'method_harness_call', call)
    monkeypatch.setattr(method_harness, 'run', one_node)
    monkeypatch.setattr(tools, '_completion_packet', project)
    monkeypatch.setattr(tools, '_prove_source', prove)
    monkeypatch.setattr(tools, 'consumed_sources', sources)
    if kind == 'primary':
        s['outputs'].append(dict(content='', tool_calls=[dict(id='capabilities', name='research_method_tool',
            args=dict(request=dict(op='prototype_capabilities')))]))
    s['outputs'].append(dict(content=json.dumps(raw), tool_calls=[]))
    answer, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    assert answer == raw and producer['slot'] == 'method_harness'
    assert len(observed) == (2 if kind == 'primary' else 1) and menu_proofs == []
    if kind == 'primary':
        assert actual_proofs and len(menu_scopes) == 1
        with closing(sqlite3.connect(s['path'])) as db:
            actual_scope = consumed(db, s['version'], packet['task_id'], packet['binding'])
        assert menu_scopes[0] == {ref: dict(value=item['value']) for ref, item in actual_scope.items()}
