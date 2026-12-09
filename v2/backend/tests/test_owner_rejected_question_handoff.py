"""A rejected owner can ask a colleague and continue its own original work."""
from contextlib import closing
import json
import sqlite3

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.planning import seal
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import env, initial_owner, accept, prepare
from test_peer_question_attachments import helper_packet, question


def test_rejected_owner_asks_without_attachments_then_resumes_same_work(initial_owner):
    s = initial_owner
    original = s['packet']
    bad = dict(task_progress=dict(summary='LOCAL_REJECTED_SUMMARY', unresolved='A scope question remains.',
        evidence_refs=[], next_action='INVALID_NEXT_ACTION'))
    s['outputs'].append(bad)
    ticket = transport.owner_work_ticket(s['project'], s['version'], original)
    raw = s['provider'].owner_work(original, ticket)
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(s['provider']._messages(original)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = owner.receive(db, s['version'], s['wid'], step_binding=original['binding'], raw=raw, producer=producer)
        assert state['state'] == 'rejected'
        known = owner.require_known_result(db, s['version'], s['wid'], original['binding'])
    repaired = prepare(s)
    assert repaired['owner_work_id'] == original['owner_work_id']
    assert repaired['parent_step_binding'] == known['result_binding']
    assert 'LOCAL_REJECTED_SUMMARY' not in json.dumps(repaired)
    accept(s, repaired, question([]))
    helper, packet, sent = helper_packet(s)
    assert set(sent['task']['materials']) == {'_question'}
    reply = dict(status='unknown', finding='No shared evidence supports a factual conclusion.', refs=[])
    s['outputs'].append(reply)
    assert s['provider'].role('observer', packet) == reply
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=packet['binding'], reply=reply)
    following = prepare(s)
    assert following['owner_work_id'] == original['owner_work_id']
    assert reply['finding'] in json.dumps(following)
    receipt = accept(s, following, dict(task_progress=dict(summary='Retain the known evidence gap.',
        unresolved='Choose the next supported research action.', evidence_refs=[], next_action='continue')))
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        assert owner.require_known_result(db, s['version'], s['wid'], original['binding']) == known
    assert s['calls'] == ['owner_work', 'owner_work', 'observer', 'owner_work']
