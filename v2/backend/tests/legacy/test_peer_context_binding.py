"""New peer contracts fill only facts already determined by the frozen source."""
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import team_consultation as peer, specialist_pilot as pilot
from app.research_lab import team_owner_work as owner, team_rejection as rejection
from test_owner_assignment_scope_protocol import packet_and_raw


def question():
    return dict(role='observer', question='核查已给依据的适用限制', decision_use='决定保留哪些结论')


def test_unique_source_and_absent_continuation_are_bound_without_mutating_raw():
    raw = question()
    original = deepcopy(raw)
    effective = peer.normalize_ask(raw, {'_question': '原题'}, peer.PEER_PROTOCOL)
    assert effective == dict(raw, refs=['_question'], continuation=None)
    assert raw == original
    assert peer.normalize_ask(effective, {'_question': '原题'}, peer.PEER_PROTOCOL) == effective


def test_multiple_sources_require_role_choice_including_question():
    materials = dict(_question='原题', dataset='合成说明')
    with pytest.raises(ValueError, match='explicit evidence choice'):
        peer.normalize_ask(question(), materials, peer.PEER_PROTOCOL)
    effective = peer.normalize_ask(dict(question(), refs=['dataset']), materials, peer.PEER_PROTOCOL)
    assert effective['refs'] == ['dataset'] and effective['continuation'] is None


@pytest.mark.parametrize('protocol', [None, 'forged'])
def test_omitted_fields_need_the_new_frozen_protocol(protocol):
    with pytest.raises(ValueError):
        peer.normalize_ask(question(), {'dataset': '说明'}, protocol)


@pytest.mark.parametrize('refs', [[], ['outside'], ['dataset', 'dataset']])
def test_invalid_explicit_references_are_not_replaced(refs):
    with pytest.raises(ValueError):
        peer.normalize_ask(dict(question(), refs=refs), {'dataset': '说明'}, peer.PEER_PROTOCOL)


def test_schema_freezes_legacy_required_fields_and_new_unique_scope():
    raw = dict(ask_role=question())
    direct = dict(type='object', properties={})
    old = pilot.progress_schema(direct, ['dataset'])
    new = pilot.progress_schema(direct, ['dataset'], peer_request_protocol=peer.PEER_PROTOCOL)
    multiple = pilot.progress_schema(direct, ['dataset', '_question'], peer_request_protocol=peer.PEER_PROTOCOL)
    assert not Draft202012Validator(old['oneOf'][2]).is_valid(raw)
    assert Draft202012Validator(new['oneOf'][2]).is_valid(raw)
    assert not Draft202012Validator(multiple['oneOf'][2]).is_valid(raw)


def test_owner_parser_uses_its_frozen_peer_protocol():
    packet, _ = packet_and_raw()
    raw = dict(ask_role=question())
    with pytest.raises(ValueError):
        owner._parse(packet, raw)
    packet['peer_request_protocol'] = peer.PEER_PROTOCOL
    packet['schema'] = owner._schema(packet['current_business_request'], packet['materials'],
        peer_request_protocol=peer.PEER_PROTOCOL)
    kind, result = owner._parse(packet, raw)
    assert kind == 'ask_role' and result['refs'] == ['dataset'] and result['continuation'] is None
    assert raw == dict(ask_role=question())


def test_action_repair_consumer_normalizes_only_the_frozen_new_contract():
    origin = dict(action_kind='ask_role', materials={'dataset': '说明'},
        reply_packet=dict(peer_request_protocol=peer.PEER_PROTOCOL,
            schema=pilot.progress_schema(dict(type='object', properties={}, additionalProperties=False), ['dataset'],
                                        peer_request_protocol=peer.PEER_PROTOCOL)))
    raw = dict(ask_role=question())
    action = rejection._validate_action(origin, raw)
    assert action.refs == ['dataset'] and action.continuation is None
    assert raw == dict(ask_role=question())
    origin['reply_packet'] = dict(schema=pilot.progress_schema(dict(type='object', properties={}, additionalProperties=False), ['dataset']))
    with pytest.raises(ValueError):
        rejection._validate_action(origin, raw)
