"""A genuinely new paid message reopens a held review without rewriting its parent."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_assistance_repair as assistance, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_peer_update_review as review
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def held_peer(scenario, monkeypatch):
    def create(*, phase='initial', repair_hold=False, unpaid_hold=False):
        s = scenario()
        first, second = s['failed_helper'](), s['failed_helper']()
        original_send = transport.model_channel.send_once
        s.update(owner_packets=[], reopen_unknown=False)
        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot not in ('data', 'review_peer_update', 'repair_peer_update_review'):
                return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
            before_send()
            s['calls'].append(slot)
            if slot == 'data':
                raw = sample_reply('data', 'dataset')
            elif slot == 'repair_peer_update_review':
                raw = dict(action='hold', reason='当前意见尚需另一条已发协助的真实回信。', reopen_when='原请求有可核新消息后再审。')
            else:
                body = json.loads(messages[1]['content'])
                s['owner_packets'].append(deepcopy(body))
                if body['reopen'] is not None:
                    assert body['held_decision']['action'] == 'hold' and body['held_decision']['reopen_when']
                    if s['reopen_unknown']:
                        raise OSError('Fixed unknown original reopened peer review send')
                    raw = (dict(action='maintain', reason='已审两份确切回信，旧稿覆盖未知限制可维持。') if body['phase'] == 'initial'
                           else dict(action='accept_revision', reason='结合两份确切回信审核该新稿，接受其保留限制。'))
                elif body['phase'] != phase:
                    raw = dict(action='request_revision', reason='须原作者核第一份晚到回信。', focus='核实际回信与旧稿覆盖限制。',
                               decision_use='决定旧稿需要怎样更新。', refs=[ref for ref in body['materials'] if ref != '_question'])
                elif repair_hold:
                    raw = dict(action='request_revision', reason='LOCAL_REJECTED_HELD_OWNER_REASON', focus='核当前回信。',
                               decision_use='决定应怎样继续。', refs=['LOCAL_UNAPPROVED_HELD_REF'])
                else:
                    raw = dict(action='hold', reason='当前意见尚需另一条已发协助的真实回信。', reopen_when='原请求有可核新消息后再审。')
            return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        with closing(sqlite3.connect(s['path'])) as db, db:
            parent = dispatch.dispatch(db, s['version'], s['parent'])
        raw = s['provider'].role('data', parent)
        with closing(sqlite3.connect(s['path'])) as db, db:
            state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw)
            old_work = state['tasks'][s['parent']]['work_id']
            claims = []
            for item in (first, second):
                base = assistance.base(db, s['version'], item['helper']['task_id'], project=s['project'])
                producer = {key: base['origin_producer'][key] for key in ('slot','ticket','wire_hash')}
                rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=item['raw'],
                    errors=rejection.safe_assistance_errors(base, item['raw'], item['error']), producer=producer, origin=base)
                claim = rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'], base_request=base, project=s['project'])
                claims.append(claim)
        def finish_helper(index):
            claim = claims[index]
            ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
            raw = s['provider'].repair_role('observer', claim, ticket)
            producer = dict(slot='repair_observer', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
            with closing(sqlite3.connect(s['path'])) as db, db:
                assistance.receive(db, s['version'], claim['evidence']['task_id'], packet=claim, raw=raw, producer=producer)
        finish_helper(0)
        with closing(sqlite3.connect(s['path'])) as db, db:
            initial_source, = review.pending_sources(db, s['version'])
            packet = review.prepare_pending(db, s['version'], initial_source, s['project'])
        if phase == 'targeted':
            ticket = review.ticket(packet)
            raw = s['provider'].review_peer_update(packet, ticket)
            producer = dict(slot='review_peer_update', ticket=ticket, wire_hash=seal(s['provider']._messages(packet)))
            with closing(sqlite3.connect(s['path'])) as db, db:
                review.receive(db, s['version'], initial_source, binding=packet['binding'], raw=raw, producer=producer)
                parent = dispatch.dispatch(db, s['version'], s['parent'])
            raw = s['provider'].role('data', parent)
            with closing(sqlite3.connect(s['path'])) as db, db:
                state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=raw)
                packet = review.prepare(db, s['version'], initial_source, s['project'], phase='targeted', new_work_id=state['tasks'][s['parent']]['work_id'])
        held_packet = packet
        ticket = review.ticket(packet)
        raw = (dict(action='hold', reason='当前尚待另一条已发协助的真实回信。', reopen_when='有可核新消息后继续。') if unpaid_hold
               else s['provider'].review_peer_update(packet, ticket))
        producer = dict(slot='review_peer_update', ticket=ticket, wire_hash=seal(s['provider']._messages(packet)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            review.receive(db, s['version'], initial_source, binding=packet['binding'], raw=raw, producer=producer)
            if repair_hold:
                base = review.repair_base(db, s['version'], initial_source, packet['binding'])
                rejection.record(db, s['version'], 'peer_update_review', packet['binding'], raw=raw,
                    errors=rejection.safe_peer_update_errors(base, raw, ValueError('outside held references')), producer=producer)
                repair = rejection.prepare(db, s['version'], 'peer_update_review', packet['binding'], base_request=base, project=s['project'])
        if repair_hold:
            repair_ticket = rejection.ticket(s['project'], repair)
            raw = s['provider'].repair_peer_update_review(repair, repair_ticket)
            producer = dict(slot='repair_peer_update_review', ticket=repair_ticket, wire_hash=seal(s['provider']._messages(repair)))
            with closing(sqlite3.connect(s['path'])) as db, db:
                review.receive_repair(db, s['version'], initial_source, packet=repair, raw=raw, producer=producer)
            s.update(parent_repair=repair, parent_repair_ticket=repair_ticket)
        before = list(s['calls'])
        with closing(sqlite3.connect(s['path'])) as db:
            assert not review.pending_sources(db, s['version'])
        assert s['calls'] == before
        finish_helper(1)
        with closing(sqlite3.connect(s['path'])) as db, db:
            expanded, = review.pending_sources(db, s['version'])
            assert expanded['updates'] != initial_source['updates'] and len(expanded['updates']) == 2
            reopened = review.prepare_pending(db, s['version'], expanded, s['project'])
            assert reopened['reopen'] is not None and reopened['phase'] == phase
        s.update(old_work=old_work, held_packet=held_packet, held_source=initial_source, reopened=reopened, source=expanded,
                 ticket=review.ticket(reopened), phase=phase)
        return s
    return create


def test_initial_hold_reopens_only_after_real_paid_new_message(held_peer):
    s = held_peer()
    raw = s['provider'].review_peer_update(s['reopened'], s['ticket'])
    producer = dict(slot='review_peer_update', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['reopened'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        review.receive(db, s['version'], s['source'], binding=s['reopened']['binding'], raw=raw, producer=producer)
        result = review.require_result(db, s['version'], s['source'], s['reopened']['binding'])
        assert not review.pending_sources(db, s['version'])
        assert dispatch.status(db, s['version'])['tasks'][s['parent']]['work_id'] == s['old_work']
    proof = dict(source=s['source'], phase='initial', claim_binding=s['reopened']['binding'], new_work_id=None,
        decision=raw, producer=producer, application=result['application'], repair_binding=None,
        reopen=s['reopened']['reopen'], revision_binding=None)
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['provider'].known_peer_update(s['held_packet'], review.ticket(s['held_packet']))['action'] == 'hold'


def test_repaired_action_hold_paid_parent_allows_real_new_message_review(held_peer):
    s = held_peer(repair_hold=True)
    assert s['reopened']['reopen']['from']['repair_binding'] == s['parent_repair']['binding']
    raw = s['provider'].review_peer_update(s['reopened'], s['ticket'])
    producer = dict(slot='review_peer_update', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['reopened'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        review.receive(db, s['version'], s['source'], binding=s['reopened']['binding'], raw=raw, producer=producer)
        result = review.require_result(db, s['version'], s['source'], s['reopened']['binding'])
    proof = dict(source=s['source'], phase='initial', claim_binding=s['reopened']['binding'], new_work_id=None,
        decision=raw, producer=producer, application=result['application'], repair_binding=None,
        reopen=s['reopened']['reopen'], revision_binding=None)
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['provider'].known_peer_update(s['held_packet'], review.ticket(s['held_packet']))['action'] == 'request_revision'
    assert s['provider'].known_peer_update_repair(s['parent_repair'], s['parent_repair_ticket'])['action'] == 'hold'


def test_reopen_targeted_hold_preserves_original_newwork_and_revision_ack(held_peer):
    s = held_peer(phase='targeted')
    assert s['reopened']['new_work_id'] == s['held_packet']['new_work_id']
    assert s['reopened']['revision_binding'] == s['held_packet']['revision_binding']
    assert s['reopened']['source'] != s['held_packet']['source']
    raw = s['provider'].review_peer_update(s['reopened'], s['ticket'])
    producer = dict(slot='review_peer_update', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['reopened'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        review.receive(db, s['version'], s['source'], binding=s['reopened']['binding'], raw=raw, producer=producer)
        result = review.require_result(db, s['version'], s['source'], s['reopened']['binding'])
        assert not review.pending_sources(db, s['version'])
        assert not dispatch.pending_peer_updates(db, s['version'])
        assert dispatch.status(db, s['version'])['tasks'][s['parent']]['work_id'] == s['held_packet']['new_work_id']
    proof = dict(source=s['source'], phase='targeted', claim_binding=s['reopened']['binding'], new_work_id=s['reopened']['new_work_id'],
        decision=raw, producer=producer, application=result['application'], repair_binding=None,
        reopen=s['reopened']['reopen'], revision_binding=s['reopened']['revision_binding'])
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)


def test_local_unpaid_hold_cannot_authorize_reopened_owner_send(held_peer):
    s = held_peer(unpaid_hold=True)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='peer reopen Hold lacks its exact paid owner reply'):
        s['provider'].review_peer_update(s['reopened'], s['ticket'])
    assert s['calls'] == before


@pytest.mark.parametrize('fault', ['parent', 'facts'])
def test_reopen_rejects_forged_parent_or_nonfresh_facts(held_peer, fault):
    s = held_peer()
    packet = deepcopy(s['reopened'])
    if fault == 'parent':
        packet['reopen']['from']['hold_result_binding'] = 'f' * 64
    else:
        packet['reopen']['facts']['updates'] = deepcopy(s['held_source']['updates'])
    packet['reopen']['facts']['binding'] = seal(['peer_hold_new_messages', s['version'], packet['reopen']['from'], packet['reopen']['facts']['updates']])
    packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_peer_update(packet, review.ticket(packet))
    assert s['calls'] == before


def test_unknown_reopened_ticket_is_reused_without_a_sibling_claim(held_peer):
    s = held_peer()
    s['reopen_unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_peer_update(s['reopened'], s['ticket'])
    assert s['provider'].known_peer_update(s['reopened'], s['ticket']) is None
    with closing(sqlite3.connect(s['path'])) as db, db:
        again = review.prepare_pending(db, s['version'], s['source'], s['project'])
        assert again == s['reopened']
        records = review.records(db, s['version'])
        assert len(records) == 2 and sum(len(item['claims']) for item in records) == 2
    before = list(s['calls'])
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_peer_update(again, s['ticket'])
    assert s['calls'] == before
