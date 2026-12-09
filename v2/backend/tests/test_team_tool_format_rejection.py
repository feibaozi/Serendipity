"""Paid tool format failures retain the complete original tool producer."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
from pathlib import Path

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools, research_team_round as rounds
from app.research_lab import dialogue, specialist_rounds, team_dispatch as dispatch, team_rejection
from app.research_lab.planning import seal
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data


def test_paid_tool_format_proof_uses_exact_consumed_sources_and_wire(initial_owner, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    intent = dict(tool_request=dict(op='material_lookup', ref='dataset'))
    s['outputs'].append(intent)
    assert s['provider'].role('data', packet) == intent
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
        s['chain'], 1, intent, turn=0)
    assert result['status'] == 'available'
    content, wires = '{"broken-tool-final":', []

    def sender(route, messages, output, *, before_send, build_messages, **kwargs):
        before_send()
        wires.append(deepcopy(messages))
        return dict(content=content, finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    with pytest.raises(transport.RoleReplyFormatRejected) as failure:
        s['provider'].tool_turn('data', packet, 0, result)
    wire, = wires
    ticket = failure.value.ticket
    diagnostic = transport.verified_format_rejection(s['root'], s['project'], 'tool_data', ticket, wire, s['chain'])

    def ledger_snapshot():
        with dialogue.connection(s['root']) as db:
            return [tuple(row) for row in db.execute(
                'SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY grant_id,request_key')]

    before = ledger_snapshot()
    producer = transport.confirm_tool_format_rejection(s['root'], s['project'], s['version'],
        s['chain'], packet, 0, diagnostic)
    assert set(producer) == {'slot', 'ticket', 'wire_hash', 'tool_turn', 'source_scope'}
    assert producer['slot'] == 'tool_data' and producer['ticket'] == ticket
    assert producer['wire_hash'] == seal(wire) and producer['tool_turn'] == 0
    assert len(producer['source_scope']) == 1
    ref, = producer['source_scope']
    assert ref.startswith('tool:')
    with specialist_rounds.read_snapshot(s['path']) as db:
        assert transport._confirm_tool_format_rejection(db, s['root'], s['project'], s['version'],
            s['chain'], packet, 0, diagnostic, producer=producer) == producer
        for field, value in [('tool_turn', 1), ('source_scope', {}), ('ticket', 'foreign'), ('wire_hash', 'f' * 64)]:
            changed = dict(producer, **{field: value})
            with pytest.raises(ValueError):
                transport._confirm_tool_format_rejection(db, s['root'], s['project'], s['version'],
                    s['chain'], packet, 0, diagnostic, producer=changed)
        changed_packet = dict(packet, binding='foreign-task-request')
        with pytest.raises(ValueError):
            transport._confirm_tool_format_rejection(db, s['root'], s['project'], s['version'],
                s['chain'], changed_packet, 0, diagnostic)
        with pytest.raises(ValueError):
            transport._confirm_tool_format_rejection(db, s['root'], s['project'], s['version'],
                s['chain'], packet, 1, diagnostic)
    assert ledger_snapshot() == before and len(wires) == 1
    # Local intake/source-contract verification; the normal service chain is
    # separately accepted without using this direct domain call as its proof.
    with pytest.raises(transport.RoleReplyFormatRejected) as discovered:
        rounds.known_role_completion(s['root'],s['project'],s['version'],s['chain'],packet)
    assert discovered.value.ticket == ticket
    assert ledger_snapshot() == before and len(wires) == 1
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_json_format(db,s['root'],s['project'],s['version'],
            s['provider'],packet,discovered.value)
    with specialist_rounds.read_snapshot(s['path']) as db:
        family = team_rejection.replay(db, s['version'], 'primary',
            transport.task_ticket(s['project'], s['version'], packet))
        base = family['origin']
        assert base['origin_producer'] == producer
        sent, failure, actual_wire, _, _ = transport._role_origin(db, s['root'], s['project'],
            s['version'], s['chain'], base, stage='primary')
        assert actual_wire == wire and failure['receipt_kind'] == 'provider_format'
        transport._verify_rejection_producer(db, s['root'], s['project'], s['version'],
            s['chain'], family, family['rejections'][0], base, stage='primary',
            request_binding=base['origin_ticket'])
    assert ledger_snapshot() == before and len(wires) == 1


def test_readonly_completion_waits_for_tool_final_and_reuses_exact_paid_producer(initial_owner, monkeypatch):
    s=initial_owner
    task,packet=prepare_data(s)
    intent=dict(tool_request=dict(op='material_lookup',ref='dataset'))
    s['outputs'].append(intent)
    assert s['provider'].role('data',packet)==intent
    assert rounds.known_role_completion(s['root'],s['project'],s['version'],s['chain'],packet) is None
    result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,intent,turn=0)
    assert rounds.known_role_completion(s['root'],s['project'],s['version'],s['chain'],packet) is None
    final={'paid_final':'exact original tool response'}
    s['outputs'].append(final)
    assert s['provider'].tool_turn('data',packet,0,result)==final
    # After payment, discovery has neither model nor local-tool capabilities.
    def forbidden(*args,**kwargs):
        raise AssertionError('Read-only completion attempted execution')
    monkeypatch.setattr(transport.model_channel,'send_once',forbidden)
    monkeypatch.setattr(tools,'accept',forbidden)
    dbpaths=list(s['root'].glob('*.sqlite'))
    import hashlib
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in dbpaths}
    for _ in range(2):
        raw,producer=rounds.known_role_completion(s['root'],s['project'],s['version'],s['chain'],packet)
        assert raw==final and producer['slot']=='tool_data' and producer['tool_turn']==0
        assert producer==transport.confirm_tool_completion(s['root'],s['project'],s['version'],s['chain'],packet,0,final)
    assert {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in dbpaths}==before


@pytest.mark.parametrize('error',[ValueError('private-source'),KeyError('private-source'),sqlite3.DatabaseError('private-source')])
def test_readonly_completion_source_failure_is_platform_not_role_rejection(monkeypatch,error):
    from app.research_lab.team_execution_errors import PlatformExecutionBlocked
    def broken(*args,**kwargs):
        raise error
    monkeypatch.setattr(transport._Provider,'known_reply',broken)
    with pytest.raises(PlatformExecutionBlocked) as caught:
        rounds.known_role_completion(Path('.'),'project','version','chain',{'role':'data','task_id':'task','binding':'binding'})
    assert caught.value.code=='role_receipt_binding_invalid'
    assert 'private-source' not in json.dumps(caught.value.diagnostic())


def test_current_tool_followup_preserves_slim_progress_contract(initial_owner):
    s=initial_owner
    task,packet=prepare_data(s)
    intent=dict(tool_request=dict(op='material_lookup',ref='dataset'))
    s['outputs'].append(intent)
    assert s['provider'].role('data',packet)==intent
    tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,intent,turn=0)
    with specialist_rounds.read_snapshot(s['path']) as db:
        sent=dispatch._sent(dispatch._history(db,s['version']),task['task_id'])
        reply=tools.completion_packet(db,s['version'],sent,0)
        consumed=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)
    assert reply['progress_protocol']==dispatch.TASK_PROGRESS_PROTOCOL
    schema=reply['schema']
    def resolve(node):
        return schema['$defs'][node['$ref'].split('/')[-1]] if '$ref' in node else node
    action=next(resolve(branch) for branch in schema.get('oneOf',schema.get('anyOf',[]))
                if 'task_progress' in resolve(branch).get('properties',{}))
    progress=resolve(action['properties']['task_progress'])
    assert set(progress['properties'])=={'summary','unresolved','evidence_refs','next_action','wait_for'}
    wire=tools.messages('data',packet,consumed,reply_packet=reply)
    header='\n严格按 JSON Schema 只返回一个 JSON 对象：'
    actual,_=json.JSONDecoder().raw_decode(wire[0]['content'].split(header,1)[1])
    assert actual==schema
