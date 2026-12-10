"""SDK role actions retain the platform's collaboration and repair entry points."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import specialist_rounds, team_dispatch as dispatch
from app.research_lab import team_consultation as peer, team_coordination as coordination
from app.research_lab import team_action_repair as action, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env


def setup(s):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Inspect synthetic evidence.',
        minimum_delivery='Supported method and limitations.', assignments=[dict(
            task_ref=role, role=role, goal='Inspect synthetic evidence.',
            completion_criteria='Explain supported scope.', refs=sorted(s['packet']['materials']), depends_on=[])
            for role in ('method', 'custodian')])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        tasks = dispatch.status(db, s['version'])['tasks']
        task = next(t for t in tasks.values() if t['role'] == 'method')
        target = next(t for t in tasks.values() if t['role'] == 'custodian')
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
    return packet, target['task_id']


def progress():
    return dict(summary='Reviewed synthetic evidence.', evidence_refs=['dataset'], unresolved='Coverage needs review.',
        next_action='continue', approach='Inspect evidence definitions.', decision_use='Determine limitations.', wait_for=None)


@pytest.mark.parametrize('kind', ['ask_role', 'coordination_request', 'task_progress'])
@pytest.mark.parametrize('with_tools', [False, True])
def test_sdk_action_has_paid_origin_and_platform_application(initial_owner, kind, with_tools):
    s = initial_owner
    packet, target = setup(s)
    values = dict(ask_role=dict(role='custodian', question='Which evidence is retained?',
        decision_use='Determine method limitations.', refs=['dataset'], continuation=None),
        coordination_request=dict(kind='dependency', requirement='Coordinate evidence definitions.',
            impact='Method depends on evidence definitions.', related_task_ids=[target], refs=['dataset']),
        task_progress=progress())
    expected = {kind: values[kind]}
    if with_tools:
        s['outputs'].append(dict(content='', tool_calls=[dict(id='capabilities', name='research_method_tool',
            args=dict(request=dict(op='prototype_capabilities')))]))
    s['outputs'].append(dict(content=json.dumps(expected), tool_calls=[]))
    raw, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    with closing(sqlite3.connect(s['root'] / 'metadata.sqlite')) as ledger:
        wires = [json.loads(row[0]) for row in ledger.execute('SELECT input_document FROM model_receipts')]
    sdk_wires = [wire for wire in wires if json.loads(wire[-1]['content']).get('protocol') == 'method_harness_v1']
    assert sdk_wires
    assert all('首次试跑提交完整 method_design' not in json.dumps(wire, ensure_ascii=False) for wire in sdk_wires)
    assert all('方法试跑须同时提交 method_design 和 prototype' not in json.dumps(wire, ensure_ascii=False) for wire in sdk_wires)
    if with_tools:
        assert json.loads(sdk_wires[-1][-1]['content'])['tool_turn'] == 0
        assert 'local_tool_receipt' in json.dumps(sdk_wires[-1][:-1])
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, raw, producer=producer)
    if kind == 'ask_role':
        with closing(sqlite3.connect(s['path'])) as db, db:
            added = next(r['event'] for r in dispatch._history(db, s['version']) if r['event']['op'] == 'ask_role')
            dispatch.dispatch(db, s['version'], added['assistance_task_id'])
    with specialist_rounds.read_snapshot(s['path']) as db:
        rows = dispatch._history(db, s['version'])
        sent = next(r['event'] for r in rows if r['event']['op'] == 'dispatch' and r['event']['request'] == packet)
        proven = transport._method_harness_action_producer(db, s['root'], s['project'], s['version'], s['chain'], sent, expected)
        assert proven == producer
        state = dispatch.status(db, s['version'])
        assert state['tasks'][packet['task_id']]['state'] != 'failed'
        if kind == 'ask_role':
            added = next(r['event'] for r in rows if r['event']['op'] == 'ask_role')
            helper = state['tasks'][added['assistance_task_id']]
            request = peer.view(db, s['version'], added['request_id'])
            assert request['request'] == values[kind]
            transport._verify_helper_action_origin(db, s['root'], s['project'], s['version'], s['chain'],
                dispatch._sent(rows, helper['task_id']))
        elif kind == 'coordination_request':
            outgoing = next(r['event'] for r in rows if r['event']['op'] == 'coordination_request')
            record = coordination.replay(db, s['version'], outgoing['case_id'])
            transport._verify_coordination_origin(db, s['root'], s['project'], s['version'], s['chain'], record)


@pytest.mark.parametrize('with_tools', [False, True])
def test_sdk_rejected_progress_returns_to_original_role_and_applies_repair(initial_owner, with_tools):
    s = initial_owner
    packet, _ = setup(s)
    bad = dict(task_progress=dict(progress(), next_action='invalid'))
    if with_tools:
        s['outputs'].append(dict(content='', tool_calls=[dict(id='capabilities', name='research_method_tool',
            args=dict(request=dict(op='prototype_capabilities')))]))
    s['outputs'].append(dict(content=json.dumps(bad), tool_calls=[]))
    raw, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, raw, producer=producer)
    with closing(sqlite3.connect(s['path'])) as db, db:
        base = action.base(db, s['version'], packet['task_id'], project=s['project'])
        assert base['origin_producer'] == producer
        claim = rejection.prepare(db, s['version'], 'task_action', base['origin_ticket'],
                                   base_request=base, project=s['project'])
    s['outputs'].append(dict(task_progress=progress()))
    ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
    corrected = s['provider'].repair_role('method', claim, ticket)
    paid = dict(slot='repair_method', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = action.receive(db, s['version'], packet['task_id'], packet=claim, raw=corrected, producer=paid)
        assert state['tasks'][packet['task_id']]['state'] == 'ready'
