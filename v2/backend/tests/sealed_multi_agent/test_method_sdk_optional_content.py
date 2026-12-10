"""SDK tool-only text adaptation preserves paid decisions and actual execution."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_worker as worker, research_team_tools as tools
from app.research_lab import method_harness_transport as protocol, team_dispatch as dispatch, dialogue
from test_team_lead_owner_transport import initial_owner, accept, lead_start, env
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample
from test_research_lab_dialogue_u2 import ROUTE


@pytest.mark.parametrize('null_content', [False, True])
def test_tool_only_response_executes_and_reaches_owner_with_original_raw(initial_owner, monkeypatch, null_content):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Trial a synthetic method.', completion_criteria='Explain trial limits.',
            refs=sorted(s['packet']['materials']), depends_on=[])])))
    raw_tool = dict(tool_calls=[dict(id='trial', name='research_method_tool',
        args=dict(request=dict(op='prototype_run', prototype=sample())))])
    if null_content:
        raw_tool['content'] = None
    s['outputs'].extend([raw_tool, dict(content=json.dumps(sample_reply('method', 'dataset')), tool_calls=[])])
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
    assert len(reviewed) == 1
    with closing(sqlite3.connect(s['path'])) as db:
        sent = next(row['event'] for row in dispatch._history(db, s['version'])
            if row['event']['op'] == 'dispatch')
        history = protocol.history(db, s['project'], s['version'], s['chain'], sent['request'])
        assert [row['event']['op'] for row in history] == ['request', 'response', 'request', 'response']
        assert history[1]['event']['raw'] == raw_tool
        issued = history[0]['event']['request']
        assert issued['context']['reply_protocol'] == protocol.REPLY_PROTOCOL
        trial, = tools.consumed_history(db, s['version'], sent['task_id'], sent['request']['binding'], 0)
        assert trial['result']['status'] == 'matched'
        assert trial['result']['execution']['kind'] == 'executed'
    with dialogue.connection(s['root']) as db:
        receipt = json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',
            (issued['ticket'],)).fetchone()[0])
        assert receipt['understanding'] == raw_tool
        assert json.loads(receipt['content']) == raw_tool
    assert protocol.normalize_reply(raw_tool, issued['context']['tools'],
        reply_protocol=protocol.REPLY_PROTOCOL)['content'] == ''


@pytest.mark.parametrize('raw', [
    dict(tool_calls=[]), dict(content=None, tool_calls=[]), dict(content='', tool_calls=[]),
    dict(tool_calls=[dict(id='x', name='unknown', args={})]),
    dict(tool_calls=[dict(id='x', name='trial', args=[])]),
    dict(tool_calls=[dict(id='x', name='trial', args={}), dict(id='x', name='trial', args={})]),
])
def test_optional_content_does_not_admit_invalid_calls_or_textless_final(raw):
    with pytest.raises(ValueError):
        protocol.normalize_reply(raw, [dict(name='trial')], reply_protocol=protocol.REPLY_PROTOCOL)


def test_old_response_protocol_keeps_original_content_requirement():
    with pytest.raises(ValueError):
        protocol.normalize_reply(dict(tool_calls=[dict(id='x', name='trial', args={})]), [dict(name='trial')])
