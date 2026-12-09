"""A paid owner ask keeps its raw reply while registering an effective request."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_owner_work as owner
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import env, initial_owner, accept, prepare


def test_paid_owner_ask_omits_null_then_helper_returns_to_original_owner(initial_owner):
    s = initial_owner
    with s['workspace'].connection(readonly=True) as db:
        prior_receipts = db.execute('SELECT count(*) FROM model_receipts').fetchone()[0]
    packet = s['packet']
    assert packet['peer_request_protocol'] == peer.PEER_PROTOCOL
    raw = dict(ask_role=dict(role='observer', question='目录是否证明实际覆盖？',
        decision_use='决定后续派工保留哪些覆盖限制。', refs=['dataset']))
    receipt = accept(s, packet, raw)
    assert receipt['value'] == dict(raw['ask_role'], continuation=None)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper, = dispatch.status(db, s['version'])['tasks'].values()
        request = peer.view(db, s['version'], helper['request_id'])
        assert request['request'] == receipt['value']
        assert peer.submit_owner(db, s['version'], s['wid'], packet['binding'], raw)['task_id'] == helper['task_id']
        step = owner.require_known_result(db, s['version'], s['wid'], packet['binding'])
        assert step['raw'] == raw and 'continuation' not in step['raw']['ask_role']
        helper_packet = dispatch.dispatch(db, s['version'], helper['task_id'])
    answer = dict(status='unknown', finding='资料目录不足以证明实际覆盖。', refs=['dataset'])
    s['outputs'].append(answer)
    assert s['provider'].role('observer', helper_packet) == answer
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=helper_packet['binding'], reply=answer)
        message = peer.view(db, s['version'], helper['request_id'])['answer']
        actual = peer.require_owner_message(db, s['version'], s['wid'], helper['request_id'], message['message_id'])
        assert actual['message']['reply'] == answer
    next_packet = prepare(s)
    assert len(next_packet['peer_messages']) == 1
    assert answer['finding'] in json.dumps(next_packet, ensure_ascii=False)
    assert s['provider'].known_owner_work(packet, transport.owner_work_ticket(s['project'], s['version'], packet)) == raw
    assert s['calls'] == ['owner_work', 'observer']
    with s['workspace'].connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0] == prior_receipts + 2
        for ticket, expected in (
                (transport.owner_work_ticket(s['project'], s['version'], packet), raw),
                (transport.task_ticket(s['project'], s['version'], helper_packet), answer)):
            rows = db.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,)).fetchall()
            assert len(rows) == 1
            assert json.loads(rows[0][0])['understanding'] == expected
        for table in ('flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0


def test_unpaid_owner_ask_cannot_send_helper(initial_owner):
    s = initial_owner
    raw = dict(ask_role=dict(role='observer', question='目录是否证明实际覆盖？',
        decision_use='决定后续派工保留哪些覆盖限制。', refs=['dataset']))
    accept(s, s['packet'], raw, paid=False)
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], helper['task_id'])
    from app.research_lab.team_execution_errors import PlatformExecutionBlocked
    with pytest.raises(PlatformExecutionBlocked, match='role_preflight_invalid') as blocked:
        s['provider'].role('observer', packet)
    assert isinstance(blocked.value.__cause__, ValueError) and 'paid' in str(blocked.value.__cause__)
    assert s['calls'] == []
