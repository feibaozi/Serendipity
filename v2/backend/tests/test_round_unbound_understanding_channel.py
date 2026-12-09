"""The intent channel can receive an explicit unbound-data packet."""
from copy import deepcopy
import json

import pytest

from app.research_lab.understanding_v2_channel import PacketV2, PROTOCOL, messages
from app.research_lab.understanding_v2 import ProposalV2
from test_research_lab_understanding_v2 import fixture


def packet_and_proposal():
    proposal, context, _ = fixture()
    return dict(protocol_version='understanding_v2', original_text=proposal['original_text'],
                data_catalog=None, capability_ref=None, context=context,
                previous_understanding=None), proposal


def test_unselected_data_is_explicit_and_preserves_intent_evidence():
    packet, proposal = packet_and_proposal()
    parsed = PacketV2.model_validate(packet)
    assert parsed.data_catalog is None and parsed.capability_ref is None
    wire = messages(packet)
    assert json.loads(wire[1]['content']) == packet
    assert '最低交付' in wire[0]['content']
    assert PROTOCOL.parse_response(json.dumps(proposal), packet) == ProposalV2.model_validate(proposal).model_dump()


@pytest.mark.parametrize('selected', ['catalog', 'reference'])
def test_unpaired_data_binding_is_rejected(selected):
    packet, _ = packet_and_proposal()
    if selected == 'catalog':
        packet['data_catalog'] = dict(fields=['close'], availability='unknown', units={},
                                      coverage={}, limitations=[])
    else:
        packet['capability_ref'] = 'a' * 64
    with pytest.raises(ValueError, match='must be present together'):
        PROTOCOL.packet_hash(packet)


def test_bound_catalog_retains_schema_and_reference_validation():
    packet, proposal = packet_and_proposal()
    packet.update(data_catalog=dict(fields=['close'], availability='unknown', units={},
                                   coverage={}, limitations=[]), capability_ref='a' * 64)
    assert PROTOCOL.parse_response(json.dumps(proposal), packet) == ProposalV2.model_validate(proposal).model_dump()
    packet['capability_ref'] = 'invalid'
    with pytest.raises(ValueError):
        PROTOCOL.packet_hash(packet)


@pytest.mark.parametrize('change', ['quote', 'turn', 'original', 'context'])
def test_unbound_intent_still_rejects_invented_user_evidence(change):
    packet, proposal = packet_and_proposal()
    proposal = deepcopy(proposal)
    if change == 'quote':
        proposal['narrative']['evidence']['purpose'][0]['quote'] = 'invented statement'
    elif change == 'turn':
        proposal['narrative']['evidence']['purpose'][0]['turn_id'] = 'missing'
    elif change == 'original':
        proposal['original_text'] = 'replacement question'
    else:
        packet['context']['turns'][0]['text'] = 'another question'
    with pytest.raises(ValueError):
        PROTOCOL.parse_response(json.dumps(proposal), packet)
