"""Native official tool transport through the resident method/owner handoff."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_worker as worker, research_team_tools as tools, research_role_transport as transport
from app.research_lab import method_harness_transport as protocol, team_dispatch as dispatch, dialogue
from app.research_lab.planning import seal
from test_team_lead_owner_transport import accept
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample
from test_research_lab_dialogue_u2 import ROUTE


def test_native_sdk_executes_tool_and_owner_reviews_paid_final(initial_owner, monkeypatch):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    import sys
    from app.research_lab import team_dispatch_summary as summary
    require_request = protocol.require_request
    proof_checks = []
    def checked_request(db, *args, **kwargs):
        if sys._getframe(1).f_code.co_name == '_build_projection':
            scope = summary._summary_proof_call.get()
            assert scope is not None and scope['db'] is db
            proof_checks.append(1)
        return require_request(db, *args, **kwargs)
    monkeypatch.setattr(protocol, 'require_request', checked_request)
    render_task = transport._Provider._method_harness_messages
    def render_new_request(self, *args, **kwargs):
        assert sys._getframe(1).f_code.co_name != '_build_projection'
        return render_task(self, *args, **kwargs)
    monkeypatch.setattr(transport._Provider, '_method_harness_messages', render_new_request)
    for name in ('_verify_parent_dispositions', '_verify_successor_origin', '_verify_peer_revision_origin'):
        original = getattr(transport, name)
        def check_issuer(*args, _original=original, **kwargs):
            assert sys._getframe(1).f_code.co_name != '_confirm_method_harness_completion'
            return _original(*args, **kwargs)
        monkeypatch.setattr(transport, name, check_issuer)
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Trial a synthetic method.', completion_criteria='Explain trial limits.',
            refs=sorted(s['packet']['materials']), depends_on=[], method_delivery='candidate')])))
    from app.research_lab import team_research_rounds
    with closing(sqlite3.connect(s['path'])) as db, db:
        publication = dispatch.require_primary_publication(db, s['version'])
        team_research_rounds.publish(db, s['version'], s['project'], publication['binding'])
    method_reply = sample_reply('method', 'dataset')
    method_reply.update(disposition='design', research_design=dict(evidence_refs=['dataset'],
        steps=['Check subtraction on a controlled synthetic sample.'], output='A candidate subtraction method.',
        stop='No formal computation.', execution=None))
    s['outputs'].extend([
        dict(content=None, tool_calls=[dict(id='trial', name='research_method_tool',
            args=dict(request=dict(op='prototype_run', prototype=sample())))]),
        dict(content=json.dumps(method_reply), tool_calls=[]),
    ])
    packets = []
    actual_send = transport.model_channel.send_once
    def observe(route, packet, output, *, before_send, build_messages, native_request=False):
        if native_request:
            assert build_messages(packet) == packet
            assert set(packet) == {'messages', 'tools', 'tool_choice', 'extra_body', 'max_tokens'}
            assert packet['max_tokens'] == ROUTE['max_output']
            assert packet['extra_body'] == {'thinking': {'type': 'disabled'}}
            assert 'response_format' not in packet
            assert 'reasoning_content' not in str(packet)
            assert 'Return JSON with exactly content' not in str(packet)
            packets.append(deepcopy(packet))
        return actual_send(route, packet, output, before_send=before_send,
            build_messages=build_messages, native_request=native_request)
    monkeypatch.setattr(transport.model_channel, 'send_once', observe)
    actual_owner = s['provider'].owner_work
    reviewed = []
    def review(packet, ticket):
        evidence = packet['current_business_request']['evidence']
        item, = evidence['items']
        assert item['state'] == 'returned' and item['producer']['slot'] == 'method_harness'
        reviewed.append(item)
        s['outputs'].append(dict(business_decision=answer(evidence)))
        return actual_owner(packet, ticket)
    monkeypatch.setattr(s['provider'], 'owner_work', review)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: s['provider'])
    job = worker.enqueue(s['root'], s['project'], s['version'], lambda **kwargs: s['provider'])
    assert worker.consume_one(s['root'], job_id=job.job_id)
    final, = worker.jobs(s['root'], s['project'])
    assert final.state == 'completed', final.model_dump()
    assert len(packets) == 2 and len(reviewed) == 1
    assert proof_checks
    assistant = next(m for m in packets[1]['messages'] if m['role'] == 'assistant')
    assert assistant['content'] is None and assistant['tool_calls'][0]['type'] == 'function'
    result = next(m for m in packets[1]['messages'] if m['role'] == 'tool')
    assert result['tool_call_id'] == 'trial'
    with closing(sqlite3.connect(s['path'])) as db:
        sent = next(row['event'] for row in dispatch._history(db, s['version']) if row['event']['op'] == 'dispatch')
        events = protocol.history(db, s['project'], s['version'], s['chain'], sent['request'])
        assert [row['event']['op'] for row in events] == ['request', 'response', 'request', 'response']
        first = events[0]['event']['request']
        assert first['wire_hash'] == seal(packets[0])
        assert events[1]['event']['raw']['content'] is None
        assert isinstance(events[1]['event']['raw']['tool_calls'][0]['function']['arguments'], str)
        trial, = tools.consumed_history(db, s['version'], sent['task_id'], sent['request']['binding'], 0)
        assert trial['result']['execution']['kind'] == 'executed' and trial['result']['status'] == 'matched'
    with dialogue.connection(s['root']) as db:
        rows = db.execute('SELECT result,input_document FROM model_receipts WHERE request_key IN (?,?) ORDER BY rowid',
            (first['ticket'], events[2]['event']['request']['ticket'])).fetchall()
        receipts = [json.loads(row[0]) for row in rows]
        assert [r['finish_reason'] for r in receipts] == ['tool_calls', 'stop']
        assert receipts[0]['content'] is None
        assert receipts[0]['provider_message']['tool_calls'] == receipts[0]['tool_calls']
        assert receipts[0]['understanding'] == events[1]['event']['raw']
        assert json.loads(rows[0][1]) == packets[0]
