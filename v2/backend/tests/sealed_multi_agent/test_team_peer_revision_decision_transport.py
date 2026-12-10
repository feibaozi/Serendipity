"""Targeted reviewers read the exact original paid request and its complete input scope."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, team_peer_update_review as review
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_peer_update_review_transport import late_peer
from test_team_peer_update_repair_transport import rejected_owner
from test_team_peer_hold_reopen_transport import held_peer
from test_team_dispatch import sample_reply


@pytest.fixture
def target_request(late_peer, rejected_owner):
    def create(*, repair_request=False, unpaid_request=False):
        s = rejected_owner() if repair_request else late_peer()
        if repair_request:
            raw = s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
            producer = dict(slot='repair_peer_update_review', ticket=s['repair_ticket'], wire_hash=seal(s['provider']._messages(s['repair_claim'])))
            with closing(sqlite3.connect(s['path'])) as db, db:
                review.receive_repair(db, s['version'], s['source'], packet=s['repair_claim'], raw=raw, producer=producer)
        else:
            raw = (dict(action='request_revision', reason='Local request with no paid owner', focus='核具体回信与旧稿限制。',
                        decision_use='决定哪些意见须修订。', refs=sorted(s['packet']['materials'])) if unpaid_request
                   else s['provider'].review_peer_update(s['packet'], s['owner_ticket']))
            producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
            with closing(sqlite3.connect(s['path'])) as db, db:
                review.receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
        with closing(sqlite3.connect(s['path'])) as db, db:
            parent = dispatch.dispatch(db, s['version'], s['parent'])
        raw = sample_reply('data', 'dataset') if unpaid_request else s['provider'].role('data', parent)
        with closing(sqlite3.connect(s['path'])) as db, db:
            state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw)
            target = review.prepare(db, s['version'], s['source'], s['project'], phase='targeted', new_work_id=state['tasks'][s['parent']]['work_id'])
            revision = review.require_revision_source(db, s['version'], target, target['revision_binding'])
            requested = review.require_result(db, s['version'], revision['event']['source'], revision['event']['claim_binding'])
        s.update(target=target, requested=requested)
        return s
    return create


def check_target_wire(monkeypatch, s, packet, requested):
    original_send = transport.model_channel.send_once
    seen = []
    def send(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose == 'precompute_team:review_peer_update':
            body = json.loads(messages[1]['content'])
            if body['phase'] == 'targeted':
                assert body['revision_decision'] == requested['decision']
                assert set(body['revision_decision']) == {'action','reason','focus','decision_use','refs'}
                assert body['revision_decision']['action'] == 'request_revision'
                for ref, value in requested['effective_base']['materials'].items():
                    assert body['materials'][ref] == value
                    assert body['source_versions'][ref] == requested['effective_base']['source_versions'][ref]
                seen.append(deepcopy(body))
        return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    ticket = review.ticket(packet)
    raw = s['provider'].review_peer_update(packet, ticket)
    assert len(seen) == 1 and raw['action'] == 'accept_revision'
    return raw


@pytest.mark.parametrize('repair_request', [False, True])
def test_targeted_wire_contains_actual_original_request_and_complete_scope(target_request, monkeypatch, repair_request):
    s = target_request(repair_request=repair_request)
    assert s['target']['revision_decision'] == s['requested']['decision']
    assert s['packet']['revision_decision'] is None
    if repair_request:
        assert s['requested']['repair_binding'] == s['repair_claim']['binding']
    check_target_wire(monkeypatch, s, s['target'], s['requested'])


def test_targeted_reopen_keeps_original_request_instead_of_hold_or_new_decision(held_peer, monkeypatch):
    s = held_peer(phase='targeted')
    with closing(sqlite3.connect(s['path'])) as db:
        revision = review.require_revision_source(db, s['version'], s['reopened'], s['reopened']['revision_binding'])
        requested = review.require_result(db, s['version'], revision['event']['source'], revision['event']['claim_binding'])
    assert s['reopened']['held_decision']['action'] == 'hold'
    assert s['reopened']['revision_decision'] == requested['decision']
    check_target_wire(monkeypatch, s, s['reopened'], requested)


def test_targeted_owner_repair_wire_preserves_original_request_context(rejected_owner, monkeypatch):
    s = rejected_owner(phase='targeted')
    with closing(sqlite3.connect(s['path'])) as db:
        revision = review.require_revision_source(db, s['version'], s['packet'], s['packet']['revision_binding'])
        requested = review.require_result(db, s['version'], revision['event']['source'], revision['event']['claim_binding'])
    assert s['repair_base']['revision_decision'] == requested['decision']
    original_send = transport.model_channel.send_once
    seen = []
    def send(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose == 'precompute_team:repair_peer_update_review':
            body = json.loads(messages[1]['content'])['evidence']
            assert body['revision_decision'] == requested['decision']
            for ref, value in requested['effective_base']['materials'].items():
                assert body['materials'][ref] == value and body['source_versions'][ref] == requested['effective_base']['source_versions'][ref]
            seen.append(True)
        return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    raw = s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    assert seen == [True] and raw['action'] == 'accept_revision'


def test_targeted_revision_decision_cannot_be_replaced_by_later_local_focus(target_request):
    s = target_request()
    packet = deepcopy(s['target'])
    packet['revision_decision']['focus'] = 'LOCAL_UNPAID_LATER_FOCUS'
    packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_peer_update(packet, review.ticket(packet))
    assert s['calls'] == before


def test_targeted_revision_decision_requires_the_original_paid_request(target_request):
    s = target_request(unpaid_request=True)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='peer update decision lacks its exact paid owner reply'):
        s['provider'].review_peer_update(s['target'], review.ticket(s['target']))
    assert s['calls'] == before and not s['owner_calls']
