"""Actual ledger/resolver classifications, using fixed local recovery evidence."""
import json

import pytest

from app.research_lab import method_transport_recovery as method, owner_transport_recovery as owner
from app.research_lab import team_transport_state as transport
from app.research_lab.planning import canonical, seal
from test_owner_transport_recovery import fixture as owner_fixture, reserved_child


@pytest.fixture(params=['owner_work', 'method_harness'])
def attempt(request):
    db, wire, source = owner_fixture()
    channel = request.param
    if channel == 'method_harness':
        wire = dict(messages=wire, tools=[])
        grant = json.loads(db.execute('SELECT document FROM model_grants').fetchone()[0])
        grant.update(purpose='precompute_team:method_harness', protocol_id='precompute_team:method_harness', packet_hash=seal(wire))
        db.execute('UPDATE model_grants SET document=?', (canonical(grant),))
        db.execute('UPDATE model_receipts SET input_document=?', (canonical(wire),))
        db.commit()
    yield db, wire, source, channel
    db.close()


def update_result(db, **changes):
    result = json.loads(db.execute('SELECT result FROM model_receipts WHERE grant_id=?', ('old',)).fetchone()[0])
    result.update(changes)
    db.execute('UPDATE model_receipts SET result=? WHERE grant_id=?', (canonical(result), 'old'))
    return result


def observe(attempt, **kwargs):
    db, wire, _, channel = attempt
    before = db.total_changes
    value = transport.classify(db, 'p', 'ticket', channel=channel, chain='c', wire=wire, **kwargs)
    assert db.total_changes == before
    assert set(value) == {'state', 'channel', 'ticket', 'grant_id', 'pending_source', 'responsible', 'rule', 'resume_when'}
    assert not any(key in value for key in ('wire', 'result', 'raw', 'materials', 'usage'))
    return value


def test_proven_local_rejection_requires_explicit_recovery(attempt):
    value = observe(attempt)
    assert value['state'] == 'proven_local_rejection_needs_recovery'
    assert value['grant_id'] == 'old' and value['pending_source'] is None


@pytest.mark.parametrize('change', [
    dict(transport_phase='transport_authorized'), dict(transport_phase=None), dict(transport_phase='reserved'),
    dict(http_status=200), dict(elapsed_ms=0), dict(content='{}'), dict(request_id='supplier'),
    dict(usage={}), dict(model='supplier-model'), dict(understanding={}), dict(finish_reason='stop'),
])
def test_missing_usage_or_partial_provider_evidence_never_proves_non_send(attempt, change):
    db, _, _, _ = attempt
    update_result(db, **change)
    assert observe(attempt)['state'] == 'awaiting_original_receipt'


def test_known_reply_is_saved_envelope_not_research_acceptance(attempt):
    db, _, _, channel = attempt
    if channel == 'method_harness':
        content = 'Not necessarily a valid final role JSON.'
        understanding = dict(content=content, tool_calls=[])
    else:
        understanding = dict(arbitrary='not a valid role contract')
        content = canonical(understanding)
    update_result(db, status='returned', transport_phase='provider_returned', http_status=200,
                  content=content, understanding=understanding, budget_breach=False, usage=None)
    assert observe(attempt)['state'] == 'known_reply'


@pytest.mark.parametrize('status', ['returned', 'rejected'])
def test_paid_but_invalid_format_is_available_for_diagnosis_not_resending(attempt, status):
    db, _, _, _ = attempt
    update_result(db, status=status, transport_phase='provider_returned', content='{invalid',
                  understanding=None, budget_breach=False)
    value = observe(attempt)
    assert value['state'] == 'receipt_available'
    assert value['resume_when'] == 'diagnose_original_paid_response'


def pending_recovery(attempt):
    db, wire, source, channel = attempt
    if channel == 'owner_work':
        return owner.append_source(db, source)
    method._schema(db)
    result = json.loads(db.execute('SELECT result FROM model_receipts').fetchone()[0])
    doc = dict(project='p', version='v', chain_id='c', ticket='ticket', parent_grant='old',
               wire_hash=seal(wire), result_hash=seal(result), task_id='method-task', task_binding='task-binding',
               step=0, operator='engineering-fixture', reason='Proven local non-send',
               evidence=dict(before_send_called=False, upstream_send_called=False,
                             diagnosis='Local fixture', artifact_sha256='a'*64))
    binding = seal(doc)
    db.execute('INSERT INTO method_transport_recovery_sources VALUES (?,?,?,?,?)',
               (binding, 'p', 'ticket', 'old', canonical(doc)))
    return binding


def test_only_actual_validated_pending_source_makes_recovery_ready(attempt):
    binding = pending_recovery(attempt)
    value = observe(attempt)
    assert value['state'] == 'recovery_ready'
    assert value['pending_source'] == binding and value['grant_id'] == 'old'


def test_tampered_recovery_source_is_invalid_binding(attempt):
    db, _, _, channel = attempt
    pending_recovery(attempt)
    table = 'owner_transport_recovery_sources' if channel == 'owner_work' else 'method_transport_recovery_sources'
    doc = json.loads(db.execute('SELECT document FROM ' + table).fetchone()[0])
    doc['wire_hash'] = 'wrong-wire'
    db.execute('UPDATE ' + table + ' SET document=?', (canonical(doc),))
    assert observe(attempt)['state'] == 'invalid_binding'


def test_used_source_selects_latest_attempt_and_does_not_enable_old_recovery(attempt):
    db, wire, _, channel = attempt
    pending_recovery(attempt)
    child = reserved_child(db, wire)
    (owner if channel == 'owner_work' else method).bind(db, 'p', 'ticket', child, wire)
    value = observe(attempt)
    assert value['state'] == 'awaiting_original_receipt'
    assert value['grant_id'] == 'new' and value['pending_source'] is None


def test_wrong_chain_or_wire_is_invalid_without_leaking_inputs(attempt):
    db, _, _, channel = attempt
    value = transport.classify(db, 'p', 'ticket', channel=channel, chain='wrong-chain')
    assert value['state'] == 'invalid_binding'
    value = transport.classify(db, 'p', 'ticket', channel=channel, wire=['private material'])
    assert value['state'] == 'invalid_binding'
    assert 'private' not in str(value)


def test_unlinked_receipt_is_not_mistaken_for_new_unreserved_send(attempt):
    db, _, _, _ = attempt
    db.execute('DELETE FROM chain_model_links')
    assert observe(attempt)['state'] == 'invalid_binding'


def test_unreserved_ticket_is_read_only(attempt):
    db, _, _, channel = attempt
    before = db.total_changes
    assert transport.classify(db, 'p', 'new-ticket', channel=channel)['state'] == 'unreserved'
    assert db.total_changes == before


def test_project_projection_uses_read_only_ledger_and_filters_other_roles(attempt, tmp_path, monkeypatch):
    import sqlite3
    db, _, _, channel = attempt
    unrelated = dict(grant_id='other-role', project_id='p', purpose='precompute_team:data',
                     protocol_id='precompute_team:data')
    db.execute('INSERT INTO model_grants VALUES (?,?,0)', ('other-role', canonical(unrelated)))
    db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,1)', ('c', 'other-role', 'other-ticket', 'p'))
    db.commit()
    with sqlite3.connect(tmp_path / 'metadata.sqlite') as copy:
        db.backup(copy)
    calls = []
    monkeypatch.setattr(transport.dialogue, 'read_dialogue', lambda root, project: calls.append(project))
    before = (tmp_path / 'metadata.sqlite').read_bytes()
    values = transport.project_status(tmp_path, 'p')
    assert calls == ['p']
    assert len(values) == 1 and values[0]['channel'] == channel
    assert values[0]['state'] == 'proven_local_rejection_needs_recovery'
    assert (tmp_path / 'metadata.sqlite').read_bytes() == before


def test_unreadable_project_grant_is_reported_not_silently_omitted(attempt, tmp_path, monkeypatch):
    import sqlite3
    db, _, _, _ = attempt
    db.execute('UPDATE model_grants SET document=?', ('{invalid-grant',))
    db.commit()
    with sqlite3.connect(tmp_path / 'metadata.sqlite') as copy:
        db.backup(copy)
    monkeypatch.setattr(transport.dialogue, 'read_dialogue', lambda *args: None)
    row, = transport.project_status(tmp_path, 'p')
    assert row['state'] == 'invalid_binding'
    assert row['ticket'] == 'ticket' and row['grant_id'] == 'old'
    assert row['rule'] == 'transport_grant_unreadable'
    assert 'invalid-grant' not in str(row)
