"""P0 carries actual repair facts locally, without changing sent material."""
from contextlib import closing
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.research_lab import team_dispatch_summary as summary
from app.research_lab import method_harness_transport as protocol
from app.research_lab.native_method_channel import NativeMethodProtocol
from app.research_lab import dialogue, team_dispatch as team, team_rejection as rejection
from app.research_lab.planning import canonical, seal
from test_method_repair_proof_scope import repair_boundary
from test_role_repair_recipient_scope import repair_case
from test_team_lead_owner_transport import initial_owner, env, accept
from test_assistance_tool_format_repair import lead_start
from test_team_dispatch import sample_reply


def native_payload(messages):
    return dict(messages=messages, tools=[dict(type='function', function=dict(
        name='fixed_review', parameters=dict(type='object', properties={})))],
        tool_choice='auto', extra_body=dict(thinking=dict(type='disabled')), max_tokens=128)


def test_carrier_copies_actual_facts_after_scope_exit(repair_boundary):
    path, prepare, project, _, _ = repair_boundary
    packet = prepare()
    with closing(sqlite3.connect(path)) as db:
        result = project(db, packet, True)
        assert not db.in_transaction
    assert isinstance(result, transport._RoleRepairProjection)
    assert summary._summary_proof_call.get() is None
    assert result.sent == {'private_sent': 'original'}
    assert result.failure == {'private_failure': 'original'}
    assert result.origin_messages == [{'role': 'user', 'content': 'private original wire'}]
    assert result.consumed_sources == {'private_tool': 'actual'}
    packet['evidence']['role'] = 'changed after validation'
    assert result.packet['evidence']['role'] == 'data'
    with pytest.raises(FrozenInstanceError):
        result.packet = {}


def test_messages_excludes_both_carriers_private_facts():
    packet = dict(instruction='Public repair.', schema={}, evidence={}, visible='public')
    private = {'private_sentinel': 'PRIVATE_RAW_MATERIAL_123'}
    repair = transport._RoleRepairProjection(packet, private, private, [private], private, private, 'test', ())
    expected = transport._Provider._messages(packet)
    assert transport._Provider._messages(repair) == expected
    native_wire = {'native_payload': native_payload(expected)}
    native = transport._NativeMethodProjection(native_wire, repair, {}, None)
    assert transport._Provider._messages(native) == native_wire['native_payload']
    wire = NativeMethodProtocol(transport._Provider._messages(native))
    assert wire.messages(transport._Provider._messages(native)) == native_wire['native_payload']
    assert 'PRIVATE_RAW_MATERIAL_123' not in canonical(transport._Provider._messages(native))
    assert 'PRIVATE_RAW_MATERIAL_123' not in canonical(transport._Provider._messages(repair))


@pytest.mark.parametrize('has_repair', [True, False])
def test_native_p0_retains_same_snapshot_full_repair_result(repair_boundary, monkeypatch, has_repair):
    path, prepare, _, _, _ = repair_boundary
    claim = prepare(role='method')
    claim['binding'] = 'claim'
    packet = dict(task_id='task', binding='bound')
    context = dict(claim_binding='claim', claim_ticket='ticket')
    initial = [{'role': 'user', 'content': 'Frozen original method request.'}]
    issued = dict(ticket='sdk-ticket', context=dict(repair=context if has_repair else None, tool_turn=None), messages=initial,
                  initial_messages=initial, native_payload=native_payload(initial))
    def require_request(*args):
        if args[-1] == 0:
            return dict(context=dict(repair=None), initial_messages=initial)
        return issued

    monkeypatch.setattr(protocol, 'require_request', require_request)
    row = dict(binding='issued', event=dict(op='request', step=1, request=issued))
    monkeypatch.setattr(protocol, 'history', lambda *args: [row])
    monkeypatch.setattr(transport, 'task_ticket', lambda *args: 'origin')

    def repair_context(project, value):
        assert value == claim and isinstance(value, dict)
        return context

    monkeypatch.setattr(protocol, 'repair_context', repair_context)
    provider = transport._Provider(path.parent, 'project', 'version', 'chain', 'owner', {}, True)
    monkeypatch.setattr(provider, '_method_harness_messages', lambda *args, **kwargs: initial)
    actual = transport._role_repair_projection
    verified = []

    def checked(db, *args, **kwargs):
        assert db.in_transaction
        result = actual(db, *args, **kwargs)
        verified.append(result)
        return result

    monkeypatch.setattr(transport, '_role_repair_projection', checked)
    result = provider._build_projection('method_harness', dict(packet=packet, step=1), 'sdk-ticket')
    assert isinstance(result, transport._NativeMethodProjection)
    if has_repair:
        assert len(verified) == 1 and result.repair is verified[0]
    else:
        assert verified == [] and result.repair is None
    assert result.wire_projection == dict(native_payload=issued['native_payload'])
    assert provider._messages(result) == issued['native_payload']
    wire = NativeMethodProtocol(provider._messages(result))
    assert wire.packet_hash(provider._messages(result)) == seal(issued['native_payload'])
    assert summary._summary_proof_call.get() is None


def test_normal_fixed_repair_keeps_three_full_projections_and_wire(repair_case, monkeypatch):
    case, s = repair_case, repair_case['s']
    actual_projected = s['provider']._projected
    actual_origin = transport._role_origin
    origins, projections = [], []

    def origin(db, *args, **kwargs):
        value = actual_origin(db, *args, **kwargs)
        assert db.in_transaction and summary._summary_proof_call.get()['db'] is db
        assert len(value) == 5
        origins.append(deepcopy(value))
        return value

    def projected(*args, **kwargs):
        result = actual_projected(*args, **kwargs)
        assert isinstance(result, transport._RoleRepairProjection)
        projections.append(result)
        # Different private evidence must not change the original public comparison.
        return result if len(projections) == 1 else replace(result, failure={'private_difference': len(projections)})

    monkeypatch.setattr(transport, '_role_origin', origin)
    monkeypatch.setattr(s['provider'], '_projected', projected)
    expected = transport._Provider._messages(case['claim'])
    reply = sample_reply('data', case['ref'])
    s['outputs'].append(reply)
    before = list(s['calls'])
    assert s['provider'].repair_role('data', case['claim'], case['ticket']) == reply
    assert s['calls'] == before + ['repair_data']
    assert len(projections) == 3
    assert all(item.packet == case['claim'] for item in projections)
    assert all(item.sent == case['sent'] and item.failure['rejected_reply'] == case['bad'] for item in projections)
    assert all(item.consumed_sources == {} for item in projections)
    assert origins and all(len(item) == 5 for item in origins)
    assert all(seal(transport._Provider._messages(item)) == seal(expected) for item in projections)
    with dialogue.connection(s['root']) as db:
        saved, = db.execute('SELECT input_document FROM model_receipts WHERE request_key=?',
                           (case['ticket'],)).fetchall()
    assert json.loads(saved[0]) == expected


def test_real_consumed_tool_sources_are_carried_from_the_proven_origin(initial_owner, monkeypatch):
    s = initial_owner
    accept(s, s['packet'], dict(ask_role=dict(role='data', question='Check the registered catalogue.',
        decision_use='Determine available evidence.', refs=['dataset'], continuation=None)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = team.status(db, s['version'])['tasks'].values()
        packet = team.dispatch(db, s['version'], task['task_id'])
    intent = dict(tool_request=dict(op='catalogue_discover'))
    s['outputs'].append(intent)
    assert s['provider'].role('data', packet) == intent
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                          s['chain'], 1, intent, turn=0)
    assert result['status'] == 'available'

    def malformed(route, messages, output, *, before_send, **kwargs):
        before_send()
        return dict(content=' \n ', finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', malformed)
    with pytest.raises(transport.RoleReplyFormatRejected) as failed:
        s['provider'].tool_turn('data', packet, 0, result)
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_role_json_format(db, s['root'], s['project'], s['version'],
                                        s['provider'], packet, failed.value)
        origin_ticket = transport.task_ticket(s['project'], s['version'], packet)
        family = rejection.replay(db, s['version'], 'assistance', origin_ticket)
        claim = rejection.prepare(db, s['version'], 'assistance', origin_ticket,
                                  base_request=family['origin'], project=s['project'])
    with closing(sqlite3.connect(s['path'])) as db:
        projected = transport._role_repair_projection(db, s['root'], s['project'], s['version'],
            s['chain'], 'data', claim, rejection.ticket(s['project'], claim), for_send=True)
        expected = tools.consumed_sources(db, s['version'], task['task_id'], packet['binding'])
        assert not db.in_transaction
    assert expected and projected.consumed_sources == expected == claim['evidence']['source_scope']
    assert projected.sent['request'] == packet
    assert projected.failure['error'] is not None
    assert projected.failure['rejected_reply'] == family['rejections'][0]['raw']
    assert transport._Provider._messages(projected) == transport._Provider._messages(claim)
