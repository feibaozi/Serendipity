"""Regression for the two role projection branches losing shared proof dictionaries.

Leaf validators are stubbed here. Complete source rejection is exercised by the
isolated original-method projection profile, not claimed by these wiring tests.
"""
from contextlib import contextmanager
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab.planning import seal


@pytest.mark.parametrize('tool', [False, True])
def test_successor_keeps_projection_memos_and_propagates_rejection(monkeypatch, tool):
    packet = dict(task_id='task', role='data', binding='bound')
    task = dict(task_id='task', role='data', state='dispatched', kind='primary')
    sent = dict(task=dict(materials={}, assignment='{}'), request=packet)
    @contextmanager
    def snapshot(path):
        with sqlite3.connect(':memory:') as db:
            db.execute('BEGIN')
            yield db
    monkeypatch.setattr(transport, '_scope', lambda *args: ('question', {}, 'version', 'isolated'))
    monkeypatch.setattr(transport.specialist_rounds, 'read_snapshot', snapshot)
    monkeypatch.setattr(transport.team_dispatch, '_history', lambda *args: [])
    monkeypatch.setattr(transport.team_dispatch, '_state', lambda *args: dict(tasks={'task': task}))
    monkeypatch.setattr(transport.team_dispatch, '_sent', lambda *args: sent)
    monkeypatch.setattr(transport.team_dispatch.roles, '_require_current', lambda *args: None)
    successors = []
    def successor(*args, owner_memo, scope_memo):
        successors.append((owner_memo, scope_memo))
        owner_memo['verified_successor'] = True
        scope_memo['verified_successor_scope'] = True
    monkeypatch.setattr(transport, '_verify_successor_origin', successor)
    monkeypatch.setattr(transport, '_require_tool_scope', lambda *args, **kwargs: None)
    pairs = []
    def parent_proof(*args, owner_memo, scope_memo):
        assert owner_memo is successors[-1][0] and scope_memo is successors[-1][1]
        assert owner_memo['verified_successor'] and scope_memo['verified_successor_scope']
        pairs.append((owner_memo, scope_memo))
        owner_memo['verified_parent'] = True
        scope_memo['verified_scope'] = True
    def peer_proof(*args, owner_memo=None, scope_memo=None):
        assert owner_memo is pairs[-1][0] and scope_memo is pairs[-1][1]
        assert owner_memo['verified_parent'] and scope_memo['verified_scope']
    monkeypatch.setattr(transport, '_verify_parent_dispositions', parent_proof)
    monkeypatch.setattr(transport, '_verify_peer_revision_origin', peer_proof)
    monkeypatch.setattr(tools, 'messages', lambda *args, **kwargs: [dict(role='user', content='fixed')])
    slot, body, ticket = 'data', packet, None
    if tool:
        result = dict(kind='isolated_result')
        monkeypatch.setattr(tools, 'consumed_history', lambda *args: [dict(result=result, ref='tool.fixed')])
        monkeypatch.setattr(tools, 'validate_source', lambda *args: None)
        monkeypatch.setattr(tools, 'require_current_result', lambda *args: None)
        monkeypatch.setattr(tools, 'completion_packet', lambda *args: {})
        slot, body = 'tool_data', dict(packet=packet, turn=0, result=result)
        ticket = seal(['precompute_team_tool', 'project', 'version', 'data', 'bound', 0])
    provider = transport._Provider('isolated', 'project', 'version', 'chain', 'owner', None, True)
    assert provider._projected(slot, body, ticket)['messages']
    assert provider._projected(slot, body, ticket)['messages']
    assert len(pairs) == 2
    assert pairs[0][0] is not pairs[1][0] and pairs[0][1] is not pairs[1][1]

    def reject(*args, **kwargs):
        raise ValueError('changed exact successor source')
    monkeypatch.setattr(transport, '_verify_successor_origin', reject)
    with pytest.raises(ValueError, match='changed exact successor source'):
        provider._projected(slot, body, ticket)
