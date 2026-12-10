import json

import pytest

from app.api import research_role_transport as transport
from app.research_lab.planning import seal


def receipt(**changes):
    return dict(status='rejected', transport_phase='provider_returned', finish_reason='stop',
                error_type='JSONDecodeError', content='{"broken":', budget_breach=False, **changes)


def test_exact_repair_syntax_failure_is_a_typed_local_outcome():
    result = receipt()
    with pytest.raises(transport.RoleReplyFormatRejected) as caught:
        transport._require_repair_json('repair_method', 'original', result)
    assert caught.value.ticket == 'original'
    assert caught.value.content == result['content']
    assert caught.value.content_hash == seal(result['content'])


@pytest.mark.parametrize('field,value', [
    ('status', 'unknown'), ('status', 'returned'), ('transport_phase', 'transport_authorized'),
    ('finish_reason', 'length'), ('error_type', 'ValueError'), ('budget_breach', True),
    ('content', '{}'),
])
def test_other_outcomes_cannot_become_a_format_rejection(field, value):
    result = receipt()
    result[field] = value
    assert transport._require_repair_json('repair_method', 'original', result) is None


@pytest.mark.parametrize('slot', ['owner_work', 'data', 'method', 'observer'])
def test_primary_and_owner_paid_syntax_failure_is_typed(slot):
    with pytest.raises(transport.RoleReplyFormatRejected):
        transport._require_repair_json(slot, 'original', receipt())


def test_format_recovery_does_not_reclassify_other_provider_slots():
    assert transport._require_repair_json('method_harness', 'original', receipt()) is None


@pytest.mark.parametrize('slot', ['tool_data', 'tool_method', 'tool_observer'])
def test_tool_continuation_paid_syntax_failure_is_typed(slot):
    with pytest.raises(transport.RoleReplyFormatRejected):
        transport._require_repair_json(slot, 'original', receipt())


@pytest.mark.parametrize('field,value', [
    ('status', 'unknown'), ('transport_phase', 'local_pre_send_rejected'),
    ('finish_reason', 'length'), ('budget_breach', True), ('budget_breach', None),
])
def test_tool_continuation_format_gate_preserves_transport_and_budget_boundaries(field, value):
    result = receipt()
    result[field] = value
    assert transport._require_repair_json('tool_data', 'original', result) is None


def test_missing_budget_outcome_is_not_proven_format_failure():
    value = receipt()
    value['budget_breach'] = None
    assert transport._require_repair_json('data', 'original', value) is None


@pytest.mark.parametrize('slot', ['owner_work', 'data'])
@pytest.mark.parametrize('content', ['null', '[]', '"text"', '0'])
def test_object_schema_value_error_is_a_proved_format_failure(slot, content):
    value = receipt()
    value.update(content=content, error_type='ValueError')
    with pytest.raises(transport.RoleReplyFormatRejected):
        transport._require_repair_json(slot, 'original', value)


@pytest.mark.parametrize('slot', ['data', 'owner_work'])
def test_format_diagnostic_is_proved_against_exact_paid_ledger(initial_owner, monkeypatch, slot):
    from copy import deepcopy
    from app.research_lab import dialogue
    from test_team_role_receipt_boundaries import prepare_data

    s = initial_owner
    packet = prepare_data(s)[1] if slot == 'data' else s['packet']
    ticket = (transport.task_ticket(s['project'], s['version'], packet) if slot == 'data'
              else transport.owner_work_ticket(s['project'], s['version'], packet))
    content = '{"not-a-research-answer":'
    sends = []
    wires = []

    def sender(route, messages, output, *, before_send, build_messages, **kwargs):
        before_send()
        sends.append(ticket)
        wires.append(deepcopy(messages))
        return dict(content=content, finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    with pytest.raises(transport.RoleReplyFormatRejected) as caught:
        if slot == 'data':
            s['provider'].role(slot, packet)
        else:
            s['provider'].owner_work(packet, ticket)
    assert caught.value.content_hash == seal(content)
    wire, = wires

    def ledger_snapshot():
        with dialogue.connection(s['root']) as db:
            return [tuple(row) for row in db.execute(
                'SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY grant_id,request_key')]

    before = ledger_snapshot()
    diagnostic = transport.verified_format_rejection(s['root'], s['project'], slot, ticket, wire, s['chain'])
    assert diagnostic == dict(provider_format_rejection=dict(protocol='paid_role_format_rejection_v1',
        slot=slot, ticket=ticket, content_hash=seal(content), wire_hash=seal(wire)))
    assert content not in json.dumps(diagnostic)
    assert transport.require_format_rejection(s['root'], s['project'], slot, ticket,
        wire, s['chain'], diagnostic) == diagnostic
    changed = deepcopy(diagnostic)
    changed['provider_format_rejection']['content_hash'] = 'f' * 64
    with pytest.raises(ValueError):
        transport.require_format_rejection(s['root'], s['project'], slot, ticket, wire, s['chain'], changed)
    with pytest.raises(ValueError):
        transport.verified_format_rejection(s['root'], s['project'], slot, ticket, wire, 'foreign-chain')
    with pytest.raises(ValueError):
        transport.verified_format_rejection(s['root'], s['project'], slot, ticket, wire + [dict(role='user',content='foreign')], s['chain'])
    with pytest.raises(ValueError):
        transport.verified_format_rejection(s['root'], s['project'], slot, 'foreign-ticket', wire, s['chain'])
    assert ledger_snapshot() == before
    assert sends == [ticket]


from test_team_task_material_scope import initial_owner, lead_start, env
