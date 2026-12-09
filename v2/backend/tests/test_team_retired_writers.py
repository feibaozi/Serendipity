"""New-send contract gates leave exact paid readers separate."""
from copy import deepcopy
import json

import pytest

from app.api import research_role_transport as transport
from app.research_lab import dialogue
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data


@pytest.mark.parametrize('slot', ['coordination', 'repair_coordination', 'method', 'tool_method'])
def test_retired_sender_is_blocked_before_projection_or_grant(monkeypatch, slot):
    provider = transport._Provider(None, 'project', 'version', 'chain', 'owner', None, True)
    def forbidden(*args, **kwargs):
        pytest.fail('retired writer reached projection/new grant')
    monkeypatch.setattr(provider, '_projected', forbidden)
    with pytest.raises(PlatformExecutionBlocked):
        provider._call(slot, {})


def test_old_coordination_writers_are_removed_but_paid_readers_remain():
    assert not hasattr(transport._Provider, 'coordinate')
    assert not hasattr(transport._Provider, 'repair_coordination')
    assert callable(transport._Provider.known_coordination)
    assert callable(transport._Provider.known_coordination_repair)


def test_current_frozen_owner_and_role_pass_writer_gate_old_declarations_do_not(initial_owner, monkeypatch):
    s = initial_owner
    provider = s['provider']
    provider._require_current_writer('owner_work', s['packet'])
    old = deepcopy(s['packet'])
    old.pop('progress_protocol')
    with pytest.raises(PlatformExecutionBlocked):
        provider._require_current_writer('owner_work', old)
    task, packet = prepare_data(s)
    provider._require_current_writer('data', packet)
    provider._require_current_writer('tool_data', dict(packet=packet))
    provider._require_current_writer('repair_data', dict(evidence=dict(
        task_id=task['task_id'], request_binding=packet['binding'])))
    # Structural historical declaration negative: no forged journal or research
    # decision. The original immutable journal remains unchanged.
    original = transport.team_dispatch._history
    def old_history(*args):
        rows = deepcopy(original(*args))
        import json
        for row in rows:
            event = row['event']
            if event['op'] == 'dispatch' and event['task_id'] == task['task_id']:
                assignment = json.loads(event['task']['assignment'])
                assignment.pop('progress_protocol')
                event['task']['assignment'] = json.dumps(assignment)
        return rows
    with monkeypatch.context() as scoped:
        scoped.setattr(transport.team_dispatch, '_history', old_history)
        with pytest.raises(PlatformExecutionBlocked):
            provider._require_current_writer('data', packet)


@pytest.mark.parametrize('slot', ['owner_work', 'data'])
def test_structural_unpaid_old_writer_creates_no_model_grant(initial_owner, monkeypatch, slot):
    s = initial_owner
    packet = prepare_data(s)[1] if slot == 'data' else s['packet']
    ticket = transport.owner_work_ticket(s['project'], s['version'], packet) if slot == 'owner_work' else None
    projected = s['provider']._projected(slot, packet, ticket)
    def grants():
        with dialogue.connection(s['root']) as db:
            return [tuple(row) for row in db.execute('SELECT grant_id,document FROM model_grants')]
    before = grants()
    # Only the declaration under test is replaced in a read-only fixture.
    # No historical packet, source journal, or ledger is rewritten.
    if slot == 'owner_work':
        packet = deepcopy(packet)
        packet.pop('progress_protocol')
    else:
        history = transport.team_dispatch._history
        def old_history(*args):
            rows = deepcopy(history(*args))
            for row in rows:
                event = row['event']
                if event['op'] == 'dispatch' and event['request']['binding'] == packet['binding']:
                    assignment = json.loads(event['task']['assignment'])
                    assignment.pop('progress_protocol')
                    event['task']['assignment'] = json.dumps(assignment)
            return rows
        monkeypatch.setattr(transport.team_dispatch, '_history', old_history)
    monkeypatch.setattr(s['provider'], '_projected', lambda *args: projected)
    with pytest.raises(PlatformExecutionBlocked):
        s['provider']._call(slot, packet, claim=ticket)
    assert grants() == before


def test_native_current_frozen_method_uses_current_writer_declarations(initial_owner):
    from contextlib import closing
    import sqlite3
    from test_team_lead_owner_transport import accept
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped method evidence.', assignments=[dict(task_ref='method', role='method',
            goal='Inspect controlled tools.', completion_criteria='Explain scope.', refs=sorted(s['packet']['materials']),
            depends_on=[], method_delivery='candidate')])) )
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = transport.team_dispatch.status(db, s['version'])['tasks'].values()
        packet = transport.team_dispatch.dispatch(db, s['version'], task['task_id'])
    s['provider']._require_current_writer('method_harness', dict(packet=packet))
    assert s['calls'] == ['owner_work']  # No SDK rerun was performed.


@pytest.mark.parametrize('slot', ['owner_work', 'data'])
def test_exact_paid_cache_is_read_before_new_writer_gate(initial_owner, monkeypatch, slot):
    from test_team_owner_execution_boundaries import decision
    from test_team_dispatch import sample_reply
    s = initial_owner
    packet = prepare_data(s)[1] if slot == 'data' else s['packet']
    raw = sample_reply('data', 'dataset') if slot == 'data' else decision()
    s['outputs'].append(raw)
    ticket = (transport.task_ticket(s['project'], s['version'], packet) if slot == 'data'
              else transport.owner_work_ticket(s['project'], s['version'], packet))
    assert s['provider']._call(slot, packet, claim=ticket if slot == 'owner_work' else None) == raw
    def ledger_snapshot():
        with dialogue.connection(s['root']) as db:
            return [tuple(row) for row in db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts')]
    before, calls = ledger_snapshot(), list(s['calls'])
    def no_new_writer(*args):
        pytest.fail('paid cache must not invoke new-write contract gate')
    monkeypatch.setattr(s['provider'], '_require_current_writer', no_new_writer)
    assert s['provider']._call(slot, packet, claim=ticket if slot == 'owner_work' else None) == raw
    assert ledger_snapshot() == before and s['calls'] == calls


def test_unknown_original_is_not_reclassified_as_old_writer_or_resent(initial_owner, monkeypatch):
    s = initial_owner
    _, packet = prepare_data(s)
    s['unknown'] = True
    with pytest.raises(transport.research_team_round.RoleReceiptPending):
        s['provider'].role('data', packet)
    def no_new_writer(*args):
        pytest.fail('unknown original must stay pending before writer contract checks')
    monkeypatch.setattr(s['provider'], '_require_current_writer', no_new_writer)
    before = list(s['calls'])
    with pytest.raises(transport.research_team_round.RoleReceiptPending):
        s['provider'].role('data', packet)
    assert s['calls'] == before
