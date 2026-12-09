"""A tool continuation proves old provenance only if it has a receipt to read."""
from contextlib import nullcontext
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab.planning import seal


@pytest.mark.parametrize('status', [None, 'returned', 'unknown'])
def test_tool_continuation_routes_by_original_receipt(monkeypatch, status):
    provider = transport._Provider(None, 'p', 'v', 'chain', 'owner', {}, {})
    packet = {'binding': 'work'}
    ticket = seal(['precompute_team_tool', 'p', 'v', 'data', 'work', 0])
    db = sqlite3.connect(':memory:')
    try:
        db.execute('create table chain_model_links(project_id, request_key, grant_id)')
        db.execute('create table model_receipts(request_key, grant_id, result)')
        if status:
            db.execute('insert into chain_model_links values(?,?,?)', ('p', ticket, 'grant'))
            db.execute('insert into model_receipts values(?,?,?)', (ticket, 'grant', json.dumps({'status': status})))
        monkeypatch.setattr(transport.dialogue, 'connection', lambda _: nullcontext(db))
        calls = []
        def recover(*args):
            calls.append('recover')
            return 'paid reply' if status == 'returned' else None
        def send(slot, request, *, claim):
            assert slot == 'tool_data' and request['packet'] == packet and claim == ticket
            calls.append('guarded call')
            return 'next reply'
        monkeypatch.setattr(provider, 'known_tool_reply', recover)
        monkeypatch.setattr(provider, '_call', send)
        if status == 'unknown':
            with pytest.raises(transport.research_team_round.RoleReceiptPending):
                provider.tool_turn('data', packet, 0, {})
            assert calls == ['recover']
        else:
            reply = provider.tool_turn('data', packet, 0, {})
            assert (reply, calls) == (('next reply', ['guarded call']) if status is None else ('paid reply', ['recover']))
    finally:
        db.close()
