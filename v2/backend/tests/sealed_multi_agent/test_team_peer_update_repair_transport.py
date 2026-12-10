"""Peer-update owner repair keeps the rejected original and proves its effective paid wire."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_peer_update_review_transport import late_peer


@pytest.fixture
def rejected_owner(late_peer, monkeypatch):
    def create(*, phase='initial', unpaid_original=False):
        s = late_peer()
        original_send = transport.model_channel.send_once
        s.update(repair_unknown=False, repair_unmetered=False, repaired_raw=None)
        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot != 'repair_peer_update_review':
                result = original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
                if slot == 'review_peer_update' and json.loads(messages[1]['content'])['phase'] == phase:
                    raw = json.loads(result['content'])
                    raw.update(reason='LOCAL_REJECTED_PEER_OWNER_REASON', refs=['LOCAL_UNAPPROVED_OWNER_REF'])
                    result['content'] = json.dumps(raw)
                return result
            before_send()
            s['calls'].append(slot)
            body = json.loads(messages[1]['content'])
            assert body['stage'] == 'peer_update_review'
            assert 'LOCAL_REJECTED_PEER_OWNER_REASON' not in json.dumps(messages)
            assert 'LOCAL_UNAPPROVED_OWNER_REF' not in json.dumps(messages)
            if s['repair_unknown']:
                raise OSError('Fixed unknown original peer owner repair ticket')
            raw = dict(action='request_revision', reason='已纠正引用范围，仍须原作者核晚到回信。',
                focus='核新回信支持的口径及仍未知的覆盖。', decision_use='决定旧稿哪些限制维持或更新。',
                refs=[ref for ref in body['evidence']['materials'] if ref != '_question'])
            if body['evidence']['phase'] == 'targeted':
                raw = dict(action='accept_revision', reason='已纠正本次审阅合同，接受这份具体新稿及其限制。')
            s['repaired_raw'] = deepcopy(raw)
            return dict(content=json.dumps(raw), finish_reason='stop',
                        usage=None if s['repair_unmetered'] else dict(prompt_tokens=10, completion_tokens=20))
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        if phase == 'targeted':
            initial_raw = s['provider'].review_peer_update(s['packet'], s['owner_ticket'])
            initial_producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
            with closing(sqlite3.connect(s['path'])) as db, db:
                s['domain'].receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=initial_raw, producer=initial_producer)
                parent = dispatch.dispatch(db, s['version'], s['parent'])
            author_raw = s['provider'].role('data', parent)
            with closing(sqlite3.connect(s['path'])) as db, db:
                state = dispatch.collect(db, s['version'], s['parent'], binding=parent['binding'], reply=author_raw)
                new_work = state['tasks'][s['parent']]['work_id']
                packet = s['domain'].prepare(db, s['version'], s['source'], s['project'], phase='targeted', new_work_id=new_work)
            s.update(packet=packet, owner_ticket=s['domain'].ticket(packet), new_work_id=new_work)
        bad = (dict(action='request_revision', reason='LOCAL_REJECTED_PEER_OWNER_REASON', focus='待核晚到意见。',
                    decision_use='核是否需更新。', refs=['LOCAL_UNAPPROVED_OWNER_REF']) if unpaid_original
               else s['provider'].review_peer_update(s['packet'], s['owner_ticket']))
        producer = dict(slot='review_peer_update', ticket=s['owner_ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
        with closing(sqlite3.connect(s['path'])) as db, db:
            s['domain'].receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=bad, producer=producer)
            assert s['domain'].replay(db, s['version'], s['source'])['status'] == 'rejected'
            base = s['domain'].repair_base(db, s['version'], s['source'], s['packet']['binding'])
            rejection.record(db, s['version'], 'peer_update_review', s['packet']['binding'], raw=bad,
                errors=rejection.safe_peer_update_errors(base, bad, ValueError('outside owner references')), producer=producer)
            claim = rejection.prepare(db, s['version'], 'peer_update_review', s['packet']['binding'], base_request=base, project=s['project'])
        s.update(bad=bad, repair_base=base, repair_claim=claim, repair_ticket=rejection.ticket(s['project'], claim))
        return s
    return create


def test_peer_owner_repair_has_actual_paid_effective_wire_and_same_role_revision(rejected_owner):
    s = rejected_owner()
    s['repair_unmetered'] = True
    raw = s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    producer = dict(slot='repair_peer_update_review', ticket=s['repair_ticket'], wire_hash=seal(s['provider']._messages(s['repair_claim'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive_repair(db, s['version'], s['source'], packet=s['repair_claim'], raw=raw, producer=producer)
        record = s['domain'].replay(db, s['version'], s['source'])
        effective = s['domain'].require_result(db, s['version'], s['source'], s['packet']['binding'])
        packet = dispatch.dispatch(db, s['version'], s['parent'])
    assert s['provider'].known_peer_update(s['packet'], s['owner_ticket']) == s['bad']
    assert s['provider'].known_peer_update_repair(s['repair_claim'], s['repair_ticket']) == raw
    assert effective['repair_binding'] == s['repair_claim']['binding'] and effective['producer'] == producer
    proof = dict(source=s['source'], phase='initial', claim_binding=s['packet']['binding'], new_work_id=None,
                 decision=raw, producer=producer, application=effective['application'], repair_binding=s['repair_claim']['binding'],
                 reopen=None, revision_binding=None)
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    s['provider'].role('data', packet)
    assert s['calls'].count('review_peer_update') == s['calls'].count('repair_peer_update_review') == 1


def test_targeted_peer_owner_repair_proves_new_work_and_distinct_original_phase(rejected_owner):
    s = rejected_owner(phase='targeted')
    raw = s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    producer = dict(slot='repair_peer_update_review', ticket=s['repair_ticket'], wire_hash=seal(s['provider']._messages(s['repair_claim'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive_repair(db, s['version'], s['source'], packet=s['repair_claim'], raw=raw, producer=producer)
        effective = s['domain'].require_result(db, s['version'], s['source'], s['packet']['binding'])
    assert effective['application']['kind'] == 'peer_revision_accepted'
    proof = dict(source=s['source'], phase='targeted', claim_binding=s['packet']['binding'], new_work_id=s['new_work_id'],
                 decision=raw, producer=producer, application=effective['application'], repair_binding=s['repair_claim']['binding'],
                 reopen=None, revision_binding=s['packet']['revision_binding'])
    transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['provider'].known_peer_update(s['packet'], s['owner_ticket']) == s['bad']
    assert s['provider'].known_peer_update_repair(s['repair_claim'], s['repair_ticket']) == raw
    assert s['calls'].count('review_peer_update') == 2 and s['calls'].count('repair_peer_update_review') == 1


def test_peer_owner_repair_refuses_local_rejection_without_original_paid_reply(rejected_owner):
    s = rejected_owner(unpaid_original=True)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='rejection lacks its actual paid original reply'):
        s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    assert s['calls'] == before and 'review_peer_update' not in s['calls']


def test_unknown_peer_owner_repair_keeps_original_claim_and_ticket(rejected_owner):
    s = rejected_owner()
    s['repair_unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    assert s['provider'].known_peer_update_repair(s['repair_claim'], s['repair_ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_peer_update_review(s['repair_claim'], s['repair_ticket'])
    assert s['calls'].count('repair_peer_update_review') == 1


def test_local_accepted_peer_owner_repair_has_no_role_or_completion_authority(rejected_owner):
    s = rejected_owner()
    raw = dict(action='request_revision', reason='Local unproven repaired owner decision', focus='核实际回信及旧稿限制。',
               decision_use='决定当前修订范围。', refs=[ref for ref in s['repair_base']['materials'] if ref != '_question'])
    producer = dict(slot='repair_peer_update_review', ticket=s['repair_ticket'], wire_hash=seal(s['provider']._messages(s['repair_claim'])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['domain'].receive_repair(db, s['version'], s['source'], packet=s['repair_claim'], raw=raw, producer=producer)
        effective = s['domain'].require_result(db, s['version'], s['source'], s['packet']['binding'])
        parent = dispatch.dispatch(db, s['version'], s['parent'])
    proof = dict(source=s['source'], phase='initial', claim_binding=s['packet']['binding'], new_work_id=None,
                 decision=raw, producer=producer, application=effective['application'], repair_binding=s['repair_claim']['binding'],
                 reopen=None, revision_binding=None)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='peer update decision lacks its exact paid owner reply'):
        s['provider'].role('data', parent)
    with pytest.raises(ValueError, match='peer update decision lacks its exact paid owner reply'):
        transport.verify_peer_update_completion(s['root'], s['project'], s['version'], s['chain'], proof)
    assert s['calls'] == before


def test_peer_owner_repair_cannot_switch_its_frozen_phase_or_work(rejected_owner):
    s = rejected_owner()
    packet = deepcopy(s['repair_claim'])
    packet['evidence'].update(phase='targeted', new_work_id='f' * 64)
    packet['binding'] = seal({key: value for key, value in packet.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_peer_update_review(packet, rejection.ticket(s['project'], packet))
    assert s['calls'] == before
