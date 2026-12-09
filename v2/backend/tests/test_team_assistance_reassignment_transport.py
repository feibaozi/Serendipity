"""A reassigned helper needs both the paid original ask and paid owner creator."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.api import research_team_tools as tools
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_assistance_repair_transport import scenario
from test_team_assistance_stalled_transport import helper_stalled


@pytest.fixture
def reassigned(helper_stalled, monkeypatch):
    def create(*, unpaid_owner=False, owner_repair=False):
        s = helper_stalled()
        original_send = transport.model_channel.send_once
        decision = dict(action='replace_task', reason='保留原协助问题，改请复核职责按不同办法核材料边界。',
            new_task=dict(role='challenge', goal=s['packet']['peer_context']['question'],
                completion_criteria='引用原材料，说明可证部分和覆盖缺口。', refs=['dataset'], depends_on=[],
                approach='区分目录声明与覆盖实证，逐项检查可证范围。',
                decision_use=s['packet']['peer_context']['decision_use']), redirects=[])
        s.update(new_wires=[], helper_bad=False, helper_unknown=False, helper_tool=False, parent_final=False)
        def send(route, messages, output, *, before_send, build_messages):
            slot = build_messages.__self__.purpose.split(':')[1]
            if slot not in ('review_stalled', 'repair_stalled_review', 'challenge', 'tool_challenge', 'repair_challenge'):
                return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
            before_send()
            s['calls'].append(slot)
            if slot == 'review_stalled':
                raw = deepcopy(decision)
                if owner_repair:
                    raw['new_task']['refs'] = ['UNREGISTERED_OWNER_ASSIGNMENT_REF']
            elif slot == 'repair_stalled_review':
                raw = deepcopy(decision)
            elif slot == 'challenge':
                body = json.loads(messages[1]['content'])
                current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
                assert current['kind'] == 'assistance' and current['request_id'] == s['item']['request']['request_id']
                assert current['parent_task_id'] == s['parent']
                s['new_wires'].append(deepcopy(messages))
                if s['helper_unknown']:
                    raise OSError('Fixed unknown original replacement helper ticket')
                raw = (dict(tool_request=dict(op='prototype_capabilities')) if s['helper_tool'] else
                       dict(status='supported', finding='原目录仅证明声明口径，未证明实际覆盖。',
                            refs=['UNREGISTERED_NEW_HELPER_REF'] if s['helper_bad'] else ['dataset']))
            else:
                if slot == 'repair_challenge':
                    assert json.loads(messages[1]['content'])['stage'] == 'assistance'
                raw = dict(status='supported', finding='原目录仅证明声明口径，未证明实际覆盖。', refs=['dataset'])
            return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        raw = decision if unpaid_owner else s['provider'].review_stalled(s['packet'], s['ticket'])
        producer = dict(slot='review_stalled', ticket=s['ticket'], wire_hash=seal(s['provider']._messages(s['packet'])))
        with closing(sqlite3.connect(s['path'])) as db, db:
            stalled.receive(db, s['version'], s['source'], binding=s['packet']['binding'], raw=raw, producer=producer)
            if owner_repair:
                base = stalled.repair_base(db, s['version'], s['source'])
                rejection.record(db, s['version'], 'stalled_review', s['packet']['binding'], raw=raw,
                    errors=rejection.safe_stalled_review_errors(base, raw, ValueError('unregistered assignment scope')), producer=producer)
                repair = rejection.prepare(db, s['version'], 'stalled_review', s['packet']['binding'], base_request=base, project=s['project'])
        if owner_repair:
            repair_ticket = transport.stalled_review_repair_ticket(s['project'], s['version'], repair)
            repaired = s['provider'].repair_stalled_review(repair, repair_ticket)
            repair_producer = dict(slot='repair_stalled_review', ticket=repair_ticket, wire_hash=seal(s['provider']._messages(repair)))
            with closing(sqlite3.connect(s['path'])) as db, db:
                stalled.receive_repair(db, s['version'], s['source'], packet=repair, raw=repaired, producer=repair_producer)
        with closing(sqlite3.connect(s['path'])) as db:
            review = stalled.replay(db, s['version'], s['source'])
            state = dispatch.status(db, s['version'])
            successors = [task for task in state['tasks'].values() if task['kind'] == 'assistance'
                          and task['task_id'] != s['item']['helper']['task_id']]
            assert review['status'] == 'accepted' and review['application']['kind'] == 'assistance_replaced', review
            successor, = successors
        s.update(decision=decision, review=review, successor=successor)
        return s
    return create


def test_reassigned_helper_uses_paid_ask_owner_creator_and_peer_answer(reassigned):
    s = reassigned()
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', packet)
    assert raw['status'] == 'supported' and 'verdict' not in raw
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw)
        conversation = peer.view(db, s['version'], s['item']['request']['request_id'])
        assert state['tasks'][packet['task_id']]['state'] == 'returned'
        assert conversation['task_id'] == s['item']['helper']['task_id']
        assert conversation['active_task_id'] == packet['task_id']
        assert conversation['answer']['task_id'] == packet['task_id'] and conversation['answer']['reply'] == raw
        assert conversation['failure']['message_id'] == s['item']['failure']['message_id']
        assert peer.answer_scope(db, s['version'], conversation['request_id'])['materials']['dataset']
        old_family = rejection.replay(db, s['version'], 'assistance', s['base']['origin_ticket'])
        old_job = state['tasks'][s['item']['helper']['task_id']]
        transport.verify_peer_origin(db, s['root'], s['project'], s['version'], s['chain'], old_job, current=False)
        with pytest.raises(ValueError):
            transport.verify_peer_origin(db, s['root'], s['project'], s['version'], s['chain'], old_job, current=True)
    assert s['provider'].known_role_repair(s['role'], old_family['claim'], old_family['claim_ticket']) == old_family['result']['raw']
    assert s['calls'].count('review_stalled') == s['calls'].count('challenge') == 1


def test_locally_registered_reassignment_without_paid_owner_cannot_send(reassigned):
    s = reassigned(unpaid_owner=True)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role('challenge', packet)
    with pytest.raises(ValueError):
        s['provider'].known_reply('challenge', transport.task_ticket(s['project'], s['version'], packet), packet)
    assert s['calls'] == before


def test_reassigned_helper_accepts_actual_owner_repair_creator(reassigned):
    s = reassigned(owner_repair=True)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', packet)
    assert raw['status'] == 'supported'
    assert s['successor']['creator']['producer']['slot'] == 'repair_stalled_review'
    assert s['review']['raw'] != s['review']['effective_raw'] == s['decision']
    assert s['provider'].known_stalled_review(s['packet'], s['ticket']) == s['review']['raw']
    assert s['calls'].count('repair_stalled_review') == s['calls'].count('challenge') == 1


def test_reassigned_helper_tool_continuation_keeps_dual_paid_origin(reassigned):
    s = reassigned()
    s['helper_tool'] = True
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', packet)
    result = tools.accept(s['root'], s['project'], s['version'], packet['task_id'], packet['binding'], s['chain'], 1, raw, turn=0)
    raw = s['provider'].tool_turn('challenge', packet, 0, result)
    producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], packet, 0, raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw, producer=producer)
        assert state['tasks'][packet['task_id']]['state'] == 'returned'
    assert producer['slot'] == 'tool_challenge' and producer['source_scope']
    assert s['calls'].count('challenge') == s['calls'].count('tool_challenge') == 1


def test_reassigned_helper_own_rejection_returns_to_actual_new_actor(reassigned):
    s = reassigned()
    s['helper_bad'] = True
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        with pytest.raises(ValueError) as failed:
            dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw)
        dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'],
                         error='Actual replacement helper rejected refs', rejected_reply=raw)
        base = assistance.base(db, s['version'], packet['task_id'], project=s['project'])
        assert base['repair_of_failure'] != s['item']['failure']['message_id']
        producer = {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
        rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=raw,
            errors=rejection.safe_assistance_errors(base, raw, failed.value), producer=producer, origin=base)
        claim = rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'], base_request=base, project=s['project'])
    ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
    raw = s['provider'].repair_role('challenge', claim, ticket)
    producer = dict(slot='repair_challenge', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        assistance.receive(db, s['version'], packet['task_id'], packet=claim, raw=raw, producer=producer)
        answer = peer.view(db, s['version'], s['item']['request']['request_id'])['answer']
        assert answer['task_id'] == packet['task_id'] and answer['repair_of_failure'] == base['repair_of_failure']
    transport.verify_role_repair_completion(s['root'], s['project'], s['version'], s['chain'], packet['task_id'], packet['binding'], raw, producer)
    assert s['provider'].known_role_repair('challenge', claim, ticket) == raw
    assert s['calls'].count('repair_challenge') == 1


def test_unknown_reassigned_helper_keeps_same_ticket_and_assignee(reassigned):
    s = reassigned()
    s['helper_unknown'] = True
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].role('challenge', packet)
    assert s['provider'].known_reply('challenge', transport.task_ticket(s['project'], s['version'], packet), packet) is None
    with pytest.raises(ValueError, match='team slot already attempted'):
        s['provider'].role('challenge', packet)
    with closing(sqlite3.connect(s['path'])) as db:
        conversation = peer.view(db, s['version'], s['item']['request']['request_id'])
        assert conversation['active_task_id'] == packet['task_id'] and conversation['answer'] is None
        assert dispatch.status(db, s['version'])['tasks'][packet['task_id']]['state'] == 'dispatched'
    with s['workspace'].connection() as db:
        ticket = transport.task_ticket(s['project'], s['version'], packet)
        receipts = [json.loads(row[0]) for row in db.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,))]
    assert len(receipts) == 1 and receipts[0]['status'] == 'unknown'
    assert s['calls'].count('challenge') == 1


def test_parent_peer_source_resolves_actual_new_answer_actor(reassigned):
    s = reassigned()
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper_packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', helper_packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper_packet['task_id'], binding=helper_packet['binding'], reply=raw)
        parent = dispatch.dispatch(db, s['version'], s['parent'])
        materials = dispatch._sent(dispatch._history(db, s['version']), s['parent'])['task']['materials']
        ref = 'peer:' + s['item']['request']['request_id']
        assert ref in materials
        transport._require_tool_scope(db, s['root'], s['project'], s['version'], s['chain'], {ref: materials[ref]})
    s['provider'].role('data', parent)
    assert s['calls'].count('data') == 2 and s['calls'].count('challenge') == 1


def test_parent_peer_source_cannot_authorize_a_local_unpaid_owner_creator(reassigned):
    s = reassigned(unpaid_owner=True)
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
        dispatch.collect(db, s['version'], helper['task_id'], binding=helper['binding'],
                         reply=dict(status='supported', finding='Locally registered, unproven helper opinion', refs=['dataset']))
        parent = dispatch.dispatch(db, s['version'], s['parent'])
        sent = dispatch._sent(dispatch._history(db, s['version']), s['parent'])
        ref = 'peer:' + s['item']['request']['request_id']
        with pytest.raises(ValueError, match='stalled completion lacks its exact paid original reply'):
            transport._require_tool_scope(db, s['root'], s['project'], s['version'], s['chain'], {ref: sent['task']['materials'][ref]})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role('data', parent)
    assert s['calls'] == before


def test_parent_peer_source_rejects_unpaid_final_despite_paid_owner_creator(reassigned):
    s = reassigned()
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
        dispatch.collect(db, s['version'], helper['task_id'], binding=helper['binding'],
                         reply=dict(status='supported', finding='Local answer without this helper paid reply', refs=['dataset']))
        parent = dispatch.dispatch(db, s['version'], s['parent'])
        sent = dispatch._sent(dispatch._history(db, s['version']), s['parent'])
        ref = 'peer:' + s['item']['request']['request_id']
        before = list(s['calls'])
        with pytest.raises(ValueError, match='peer answer lacks its exact paid final reply'):
            transport._require_tool_scope(db, s['root'], s['project'], s['version'], s['chain'], {ref: sent['task']['materials'][ref]})
    assert s['calls'] == before and s['calls'].count('review_stalled') == 1 and 'challenge' not in s['calls']
    with pytest.raises(ValueError, match='peer answer lacks its exact paid final reply'):
        s['provider'].role('data', parent)
    assert s['calls'] == before


@pytest.mark.parametrize('producer_kind', ['ordinary', 'tool', 'repair'])
def test_peer_source_requires_actual_paid_final_for_each_producer(reassigned, producer_kind):
    s = reassigned()
    s['helper_tool'] = producer_kind == 'tool'
    s['helper_bad'] = producer_kind == 'repair'
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = dispatch.dispatch(db, s['version'], s['successor']['task_id'])
    raw = s['provider'].role('challenge', packet)
    producer = None
    if producer_kind == 'tool':
        result = tools.accept(s['root'], s['project'], s['version'], packet['task_id'], packet['binding'], s['chain'], 1, raw, turn=0)
        raw = s['provider'].tool_turn('challenge', packet, 0, result)
        producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], packet, 0, raw)
    if producer_kind == 'repair':
        with closing(sqlite3.connect(s['path'])) as db, db:
            with pytest.raises(ValueError) as failed:
                dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw)
            dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'],
                             error='Actual helper reply requires its own repair', rejected_reply=raw)
            base = assistance.base(db, s['version'], packet['task_id'], project=s['project'])
            origin = {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}
            rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=raw,
                errors=rejection.safe_assistance_errors(base, raw, failed.value), producer=origin, origin=base)
            claim = rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'], base_request=base, project=s['project'])
        ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
        raw = s['provider'].repair_role('challenge', claim, ticket)
        producer = dict(slot='repair_challenge', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            assistance.receive(db, s['version'], packet['task_id'], packet=claim, raw=raw, producer=producer)
    else:
        with closing(sqlite3.connect(s['path'])) as db, db:
            dispatch.collect(db, s['version'], packet['task_id'], binding=packet['binding'], reply=raw, producer=producer)
    before = list(s['calls'])
    with closing(sqlite3.connect(s['path'])) as db, db:
        parent = dispatch.dispatch(db, s['version'], s['parent'])
        sent = dispatch._sent(dispatch._history(db, s['version']), s['parent'])
        ref = 'peer:' + s['item']['request']['request_id']
        for _ in range(2):
            transport._require_tool_scope(db, s['root'], s['project'], s['version'], s['chain'], {ref: sent['task']['materials'][ref]})
    assert s['calls'] == before
    assert s['calls'].count('challenge') == 1
    assert s['calls'].count('tool_challenge') == int(producer_kind == 'tool')
    assert s['calls'].count('repair_challenge') == int(producer_kind == 'repair')
