"""Only newly signed summary assignment contracts inherit complete scope."""
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import team_owner_work as owner, team_dispatch_summary as summary
from app.research_lab import team_work_assignment as assignment
from test_team_work_assignment_contract import contract


def packet_and_raw(protocol=None):
    packet, decision, _ = contract()
    packet['current_business_request']['materials'] = deepcopy(packet['materials'])
    packet['current_business_request']['schema'] = summary.Summary.model_json_schema()
    if protocol is not None:
        packet['assignment_scope_protocol'] = protocol
    packet['schema'] = owner._schema(packet['current_business_request'], packet['materials'],
        assignment_scope_protocol=protocol)
    del decision['tasks'][0]['refs']
    return packet, dict(assign_work=decision)


def test_only_new_scope_protocol_advertises_and_accepts_omitted_refs():
    legacy, raw = packet_and_raw()
    fresh, _ = packet_and_raw(assignment.SCOPE_PROTOCOL)
    assert not Draft202012Validator(legacy['schema']).is_valid(raw)
    assert Draft202012Validator(fresh['schema']).is_valid(raw)
    with pytest.raises(ValueError):
        owner._parse(legacy, raw)
    original = deepcopy(raw)
    kind, effective = owner._parse(fresh, raw)
    assert kind == 'assign_work' and effective['tasks'][0]['refs'] == sorted(fresh['materials'])
    assert raw == original and 'refs' not in raw['assign_work']['tasks'][0]
    _, old_explicit = owner._parse(legacy, dict(assign_work=effective))
    assert old_explicit == effective


@pytest.mark.parametrize('refs', [[], ['unapproved'], ['dataset', 'unapproved']])
def test_explicit_invalid_refs_never_turn_into_automatic_scope(refs):
    packet, raw = packet_and_raw(assignment.SCOPE_PROTOCOL)
    raw['assign_work']['tasks'][0]['refs'] = refs
    _, decision, scope = contract()
    with pytest.raises(ValueError):
        _, effective = owner._parse(packet, raw)
        assignment.plan('v', packet, effective, scope, dict(tasks={}))


def test_forged_scope_protocol_is_rejected():
    packet, raw = packet_and_raw()
    packet['assignment_scope_protocol'] = 'forged'
    with pytest.raises(ValueError, match='invalid owner assignment scope protocol'):
        owner._parse(packet, raw)
    with pytest.raises(ValueError, match='invalid owner assignment scope protocol'):
        owner._schema(packet['current_business_request'], packet['materials'], assignment_scope_protocol='forged')


def test_changed_scope_cannot_bind_a_new_assignment():
    packet, raw = packet_and_raw(assignment.SCOPE_PROTOCOL)
    _, _, scope = contract()
    scope['source_versions']['dataset'] = 'changed-version'
    with pytest.raises(ValueError, match='full actual continuation summary input'):
        assignment.plan('v', packet, raw['assign_work'], scope, dict(tasks={}))
