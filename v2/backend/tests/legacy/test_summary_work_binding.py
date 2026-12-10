"""Lead choices remain explicit while current submission identities are bound."""
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner
from test_owner_assignment_scope_protocol import packet_and_raw


def evidence():
    return dict(materials={}, pending_peer_updates=[], items=[dict(task_id=role + '-task', role=role,
        state='returned', work_id=role + '-work', reply=dict(observed='合成依据'), refs=[], depends_on=[])
        for role in ('data', 'method')])


def raw_review():
    return dict(items=[dict(task_id=role + '-task', outcome='adopt', reason='按原题核对范围',
        basis='负责人实审依据', delivery=dict(scope='required', status='unknown')) for role in ('data', 'method')],
        next_step='wait_material', reason='保留缺项，等待已有材料')


def test_new_owner_parser_binds_current_summary_fields():
    packet, _ = packet_and_raw()
    packet['current_business_request']['evidence'] = evidence()
    packet['summary_binding_protocol'] = summary.SUMMARY_BINDING_PROTOCOL
    raw = dict(business_decision=raw_review())
    original = deepcopy(raw)
    kind, value = owner._parse(packet, raw)
    assert kind == 'business_decision'
    assert value['items'][0]['role'] == 'data'
    assert value['items'][0]['work_id'] == value['items'][0]['delivery']['work_id'] == 'data-work'
    assert value['items'][0]['basis'] == original['business_decision']['items'][0]['basis']
    assert raw == original


def test_old_summary_requires_full_binding_fields():
    with pytest.raises(ValueError):
        summary.normalize(evidence(), raw_review())


def test_bound_summary_keeps_review_choices_and_checks_current_item():
    raw = raw_review()
    bound = summary.bind_summary(evidence(), raw, summary.SUMMARY_BINDING_PROTOCOL)
    accepted = summary.normalize(evidence(), bound)
    assert accepted['items'][0]['reason'] == raw['items'][0]['reason']
    assert accepted['items'][0]['basis'] == raw['items'][0]['basis']
    raw['items'][0]['work_id'] = 'stale-work'
    with pytest.raises(ValueError, match='exact task role and submission'):
        summary.normalize(evidence(), summary.bind_summary(evidence(), raw, summary.SUMMARY_BINDING_PROTOCOL))


@pytest.mark.parametrize('fault', ['missing_work', 'multiple_work', 'explicit_task_conflict'])
def test_selected_work_needs_unique_current_role_match(fault):
    packet = evidence()
    raw = raw_review()
    raw['plan_selection'] = dict(data_work_id='data-work', method_work_id='method-work')
    if fault == 'missing_work':
        raw['plan_selection']['data_work_id'] = 'stale-work'
    elif fault == 'multiple_work':
        packet['items'].append(dict(packet['items'][0], task_id='other-data-task'))
    else:
        raw['plan_selection']['data_task_id'] = 'other-data-task'
    with pytest.raises(ValueError):
        summary.bind_summary(packet, raw, summary.SUMMARY_BINDING_PROTOCOL)


def test_selected_work_pairs_without_selecting_another_method():
    raw = raw_review()
    raw['plan_selection'] = dict(data_work_id='data-work', method_work_id='method-work')
    bound = summary.bind_summary(evidence(), raw, summary.SUMMARY_BINDING_PROTOCOL)
    assert bound['plan_selection'] == dict(data_work_id='data-work', data_task_id='data-task',
        method_work_id='method-work', method_task_id='method-task')
    with pytest.raises(ValueError, match='unknown summary binding protocol'):
        summary.bind_summary(evidence(), raw, 'forged')


def test_new_schema_relaxes_only_platform_identity_fields():
    packet, _ = packet_and_raw()
    raw = dict(business_decision=raw_review())
    old = owner._schema(packet['current_business_request'], packet['materials'])
    new = owner._schema(packet['current_business_request'], packet['materials'],
        summary_binding_protocol=summary.SUMMARY_BINDING_PROTOCOL)
    assert not Draft202012Validator(old).is_valid(raw)
    assert Draft202012Validator(new).is_valid(raw)
    for field in ('task_id', 'outcome', 'reason', 'basis'):
        missing = deepcopy(raw)
        del missing['business_decision']['items'][0][field]
        assert not Draft202012Validator(new).is_valid(missing)
    for field in ('scope', 'status'):
        missing = deepcopy(raw)
        del missing['business_decision']['items'][0]['delivery'][field]
        assert not Draft202012Validator(new).is_valid(missing)


@pytest.mark.parametrize('field', ['role', 'work_id', 'delivery_work'])
def test_explicit_binding_conflicts_are_rejected(field):
    raw = raw_review()
    if field == 'delivery_work':
        raw['items'][0]['delivery']['work_id'] = 'other-work'
    else:
        raw['items'][0][field] = 'other-value'
    with pytest.raises(ValueError):
        summary.bind_summary(evidence(), raw, summary.SUMMARY_BINDING_PROTOCOL)


def test_blocked_task_cannot_become_adopted_by_identity_binding():
    packet = evidence()
    packet['items'][0].update(state='blocked', work_id=None)
    with pytest.raises(ValueError, match='requires unresolved'):
        summary.normalize(packet, summary.bind_summary(packet, raw_review(), summary.SUMMARY_BINDING_PROTOCOL))
