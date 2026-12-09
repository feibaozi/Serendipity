"""Paid tool-format intake owns one bounded historical proof operation."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools, research_team_round as rounds
from app.research_lab import specialist_rounds, team_dispatch_summary as summary, team_rejection
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data


@pytest.fixture
def paid_format(initial_owner, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    intent = dict(tool_request=dict(op='material_lookup', ref='dataset'))
    s['outputs'].append(intent)
    assert s['provider'].role('data', packet) == intent
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                          s['chain'], 1, intent, turn=0)
    wires = []
    def sender(route, messages, output, *, before_send, build_messages, **kwargs):
        before_send()
        wires.append(messages)
        return dict(content='{"invalid":', finish_reason='stop', usage=None)
    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    with pytest.raises(transport.RoleReplyFormatRejected) as failure:
        s['provider'].tool_turn('data', packet, 0, result)
    diagnostic = transport.verified_format_rejection(s['root'], s['project'], 'tool_data',
        failure.value.ticket, wires[0], s['chain'])
    return s, packet, failure.value, diagnostic, wires


@pytest.mark.parametrize('entry', ['confirm', 'intake'])
def test_complete_tool_format_proof_runs_in_the_owned_operation(paid_format, monkeypatch, entry):
    s, packet, failure, diagnostic, wires = paid_format
    original = transport._tool_completion_source
    calls = []
    def checked(db, *args, **kwargs):
        active = summary._summary_proof_call.get()
        assert active is not None and active['db'] is db, 'tool format proof lost its operation scope'
        assert db.in_transaction and db.execute('PRAGMA query_only').fetchone()[0] == 1
        calls.append(1)
        return original(db, *args, **kwargs)
    monkeypatch.setattr(transport, '_tool_completion_source', checked)
    if entry == 'confirm':
        producer = transport.confirm_tool_format_rejection(s['root'], s['project'], s['version'],
            s['chain'], packet, 0, diagnostic)
        assert producer['ticket'] == failure.ticket
    else:
        with closing(sqlite3.connect(s['path'])) as db:
            rounds._receive_role_json_format(db, s['root'], s['project'], s['version'],
                s['provider'], packet, failure)
            ticket = transport.task_ticket(s['project'], s['version'], packet)
            family = team_rejection.replay(db, s['version'], 'primary', ticket)
            claim = team_rejection.prepare(db, s['version'], 'primary', ticket,
                base_request=family['origin'], project=s['project'])
            team_rejection.require_current_claim(db, s['version'], 'primary', ticket,
                claim, base_request=family['origin'])
            import json
            context = json.loads(transport._Provider._messages(claim)[1]['content'])
            assert set(context) == {'current', 'problems'}
            assert not {'attempt', 'origin_ticket', 'request_binding', 'rejection_binding',
                'parent_claim_binding', 'base_binding', 'source_scope'} & context['current'].keys()
            assert context['problems']['issues'] == [dict(path=[], rule='provider_format_rejection')]
    assert calls and len(wires) == 1
    assert summary._summary_proof_call.get() is None


def test_known_role_receipt_does_not_reenter_send_preflight(initial_owner, monkeypatch):
    s = initial_owner
    _, packet = prepare_data(s)
    raw = dict(tool_request=dict(op='material_lookup', ref='dataset'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    monkeypatch.setattr(s['provider'], '_projected', lambda *a, **k: pytest.fail('receipt lookup rebuilt send provenance'))
    ticket = transport.task_ticket(s['project'], s['version'], packet)
    assert s['provider'].known_reply('data', ticket, packet) == raw
    changed = dict(packet, unexpected='tampered')
    with pytest.raises(ValueError):
        s['provider'].known_reply('data', ticket, changed)
