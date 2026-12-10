"""Only actual unreviewed peer messages reopen a paid Hold, keeping phase and work."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_peer_update_review as review, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as stalled, team_consultation as peer
from test_team_assistance_stalled_decision import terminal
from test_team_assistance_reassignment_decision import replacement
from test_team_dispatch import sample_reply
from test_team_peer_update_review_decision import producer


def waiting_helper(db):
    tasks, old_helper, request, source, sent, _ = terminal(db, parent_mode='inflight')
    dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], reply=sample_reply('data'))
    owner = stalled.prepare(db, 'v', source, 'fixture')
    stalled.receive(db, 'v', source, binding=owner['binding'], raw=replacement(),
        producer=dict(slot='review_stalled', ticket=stalled.ticket(owner), wire_hash='c' * 64))
    update, = review.pending_sources(db, 'v')
    helper = dispatch.status(db, 'v')['tasks'][old_helper]['replaced_by']
    return tasks, request, update, helper


def answer(db, helper):
    sent = dispatch.dispatch(db, 'v', helper)
    dispatch.collect(db, 'v', helper, binding=sent['binding'],
        reply=dict(status='supported', finding='真实新意见：目录口径不能证明实际覆盖。', refs=['catalog']))


def hold(db, packet):
    return review.receive(db, 'v', packet['source'], binding=packet['binding'],
        raw=dict(action='hold', reason='需待本次承办的实际意见。', reopen_when='出现本次请求真实新回信。'), producer=producer(packet))


def test_real_new_message_reopens_hold_once_with_frozen_union_and_original_receipt(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, source, helper = waiting_helper(db)
        original = review.prepare_pending(db, 'v', source, 'fixture')
        held = hold(db, original)
        assert original['reopen'] is None and review.pending_sources(db, 'v') == []
        answer(db, helper)
        expanded, = review.pending_sources(db, 'v')
        packet = review.prepare_pending(db, 'v', expanded, 'fixture')
        new_message = peer.view(db, 'v', request['request_id'])['answer']['message_id']
        assert packet['phase'] == 'initial' and packet['new_work_id'] is None
        assert expanded['updates'] == [*source['updates'], dict(request_id=request['request_id'], message_id=new_message)]
        assert packet['reopen']['facts']['updates'] == [dict(request_id=request['request_id'], message_id=new_message)]
        locator = packet['reopen']['from']
        assert locator == dict(source=source, claim_binding=original['binding'], hold_result_binding=held['results'][-1]['result_binding'], repair_binding=None)
        assert review.require_hold(db, 'v', locator)['decision']['action'] == 'hold'
        assert review.replay(db, 'v', source) == held
        assert review.prepare_pending(db, 'v', expanded, 'fixture') == packet
        assert review.pending_sources(db, 'v') == [expanded]
        assert review.require_claim(db, 'v', original, current=False) == original


def test_targeted_hold_reopen_keeps_actual_revision_and_acks_the_new_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source, helper = waiting_helper(db)
        original = review.prepare_pending(db, 'v', source, 'fixture')
        review.receive(db, 'v', source, binding=original['binding'], producer=producer(original),
            raw=dict(action='request_revision', reason='需原角色核改派意见。', focus='核原限制。', decision_use='决定范围。', refs=sorted(original['materials'])))
        sent = dispatch.dispatch(db, 'v', tasks['data'])
        dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], reply=sample_reply('data'))
        targeted = review.prepare_pending(db, 'v', source, 'fixture')
        assert targeted['phase'] == 'targeted'
        hold(db, targeted)
        before = deepcopy(review.work_record(db, 'v', tasks['data'], targeted['new_work_id'])['work'])
        answer(db, helper)
        expanded, = review.pending_sources(db, 'v')
        packet = review.prepare_pending(db, 'v', expanded, 'fixture')
        assert packet['phase'] == 'targeted' and packet['new_work_id'] == targeted['new_work_id']
        assert packet['revision_binding'] == targeted['revision_binding']
        assert review.require_revision_source(db, 'v', packet, packet['revision_binding'])['binding'] == targeted['revision_binding']
        accepted = review.receive(db, 'v', expanded, binding=packet['binding'],
            raw=dict(action='accept_revision', reason='已对照新意见接受本次工作。'), producer=producer(packet))
        assert accepted['status'] == 'accepted' and review.pending_sources(db, 'v') == []
        assert dispatch.pending_peer_updates(db, 'v') == []
        assert review.work_record(db, 'v', tasks['data'], targeted['new_work_id'])['work'] == before


@pytest.mark.parametrize('phase', ['initial', 'targeted'])
def test_actual_repair_hold_is_a_distinct_paid_parent_not_the_rejected_original(tmp_path, phase):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source, helper = waiting_helper(db)
        packet = review.prepare_pending(db, 'v', source, 'fixture')
        if phase == 'targeted':
            review.receive(db, 'v', source, binding=packet['binding'], producer=producer(packet),
                raw=dict(action='request_revision', reason='核改派依据。', focus='核限制。', decision_use='决定范围。', refs=sorted(packet['materials'])))
            sent = dispatch.dispatch(db, 'v', tasks['data'])
            dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], reply=sample_reply('data'))
            packet = review.prepare_pending(db, 'v', source, 'fixture')
        bad = dict(action='request_revision', reason='PRIVATE_BAD_OWNER_TEXT', focus='PRIVATE_BAD_FOCUS', decision_use='核范围。', refs=['PRIVATE_BAD_REF'])
        review.receive(db, 'v', source, binding=packet['binding'], raw=bad, producer=producer(packet))
        base = review.repair_base(db, 'v', source, packet['binding'])
        rejection.record(db, 'v', 'peer_update_review', packet['binding'], raw=bad,
            errors=rejection.safe_peer_update_errors(base, bad, ValueError('local technical detail')), producer=producer(packet))
        repaired = rejection.prepare(db, 'v', 'peer_update_review', packet['binding'], base_request=base, project='fixture')
        paid = dict(slot='repair_peer_update_review', ticket=rejection.ticket('fixture', repaired), wire_hash='e' * 64)
        held = dict(action='hold', reason='还需真实承办意见。', reopen_when='出现本请求的新回信。')
        review.receive_repair(db, 'v', source, packet=repaired, raw=held, producer=paid)
        family = deepcopy(rejection.replay(db, 'v', 'peer_update_review', packet['binding']))
        assert review.pending_sources(db, 'v') == []
        answer(db, helper)
        expanded, = review.pending_sources(db, 'v')
        new = review.prepare_pending(db, 'v', expanded, 'fixture')
        locator = new['reopen']['from']
        assert locator['repair_binding'] == repaired['binding'] and locator['hold_result_binding'] == family['result']['binding']
        actual = review.require_hold(db, 'v', locator)
        assert set(actual) == {'packet', 'decision', 'producer', 'repair_binding', 'hold_result_binding', 'effective_base'}
        assert actual['producer'] == paid and actual['decision'] == held and actual['effective_base'] == base
        assert new['phase'] == phase and new['new_work_id'] == packet['new_work_id']
        assert 'PRIVATE_' not in __import__('json').dumps(new)
        assert rejection.replay(db, 'v', 'peer_update_review', packet['binding']) == family
        assert review.replay(db, 'v', source)['raw'] == bad


@pytest.mark.parametrize('intermediate', ['claimed', 'hold'])
def test_later_third_fact_waits_for_exact_claim_or_reopens_the_actual_child_hold(tmp_path, intermediate):
    from app.research_lab import team_assistance_repair as assistance
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source, helper = waiting_helper(db)
        original = review.prepare_pending(db, 'v', source, 'fixture')
        hold(db, original)
        sent = dispatch.dispatch(db, 'v', helper)
        bad = dict(status='supported', finding='PRIVATE_HELPER_BAD', refs=['PRIVATE_HELPER_REF'])
        dispatch.collect(db, 'v', helper, binding=sent['binding'], error='fixed format rejection', rejected_reply=bad)
        expanded, = review.pending_sources(db, 'v')
        child = review.prepare_pending(db, 'v', expanded, 'fixture')
        if intermediate == 'hold':
            hold(db, child)
        base = assistance.base(db, 'v', helper, project='fixture')
        rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad,
            errors=rejection.safe_assistance_errors(base, bad, ValueError('known')), producer=base['origin_producer'], origin=base)
        repair = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
        assistance.receive(db, 'v', helper, packet=repair,
            raw=dict(status='supported', finding='实际修订回信仍区分目录与覆盖。', refs=['catalog']),
            producer=dict(slot='repair_challenge', ticket=rejection.ticket('fixture', repair), wire_hash='a' * 64))
        following, = review.pending_sources(db, 'v')
        if intermediate == 'claimed':
            assert following == expanded and review.prepare_pending(db, 'v', following, 'fixture') == child
            maintained = review.receive(db, 'v', expanded, binding=child['binding'],
                raw=dict(action='maintain', reason='只对已冻结两条消息维持限制。'), producer=producer(child))
            assert maintained['status'] == 'accepted'
            remaining, = review.pending_sources(db, 'v')
            assert len(remaining['updates']) == 1 and remaining['updates'][0] not in expanded['updates']
        else:
            grandchild = review.prepare_pending(db, 'v', following, 'fixture')
            assert len(following['updates']) == 3 and grandchild['reopen']['from']['claim_binding'] == child['binding']
            assert grandchild['reopen']['from']['source'] == expanded
            assert len(grandchild['reopen']['facts']['updates']) == 1
            assert review.require_claim(db, 'v', grandchild, current=True) == grandchild


def test_fake_parent_fact_or_phase_cannot_replace_the_exact_saved_proof(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source, helper = waiting_helper(db)
        original = review.prepare_pending(db, 'v', source, 'fixture')
        hold(db, original)
        answer(db, helper)
        expanded, = review.pending_sources(db, 'v')
        packet = review.prepare_pending(db, 'v', expanded, 'fixture')
        for field in ('hold_result_binding', 'claim_binding', 'repair_binding'):
            wrong = deepcopy(packet['reopen']['from'])
            wrong[field] = '0' * 64
            with pytest.raises(ValueError):
                review.require_hold(db, 'v', wrong)
        for change in [dict(reopen=None), dict(phase='targeted'), dict(new_work_id='0' * 64)]:
            with pytest.raises(ValueError):
                review.require_claim(db, 'v', dict(packet, **change), current=False)
        wrong = deepcopy(packet)
        wrong['reopen']['facts']['updates'] = source['updates']
        with pytest.raises(ValueError):
            review._require_reopen(db, 'v', wrong)
        assert review.pending_sources(db, 'v') == [expanded]


def test_reopening_wire_carries_only_the_actual_valid_hold_conditions(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source, helper = waiting_helper(db)
        packet = review.prepare_pending(db, 'v', source, 'fixture')
        assert packet['held_decision'] is None
        held = hold(db, packet)
        answer(db, helper)
        expanded, = review.pending_sources(db, 'v')
        reopened = review.prepare_pending(db, 'v', expanded, 'fixture')
        assert reopened['held_decision'] == held['decision']
        assert set(reopened['held_decision']) == {'action', 'reason', 'reopen_when'}
        wrong = dict(reopened, held_decision={**held['decision'], 'reason': 'forged former lead decision'})
        with pytest.raises(ValueError):
            review.require_claim(db, 'v', wrong, current=False)
        bad = dict(action='request_revision', reason='PRIVATE_BAD', focus='PRIVATE_BAD', decision_use='核范围。', refs=['PRIVATE_REF'])
        review.receive(db, 'v', expanded, binding=reopened['binding'], raw=bad, producer=producer(reopened))
        base = review.repair_base(db, 'v', expanded, reopened['binding'])
        assert base['held_decision'] == held['decision'] and base['reopen'] == reopened['reopen']
        rejection.record(db, 'v', 'peer_update_review', reopened['binding'], raw=bad,
            errors=rejection.safe_peer_update_errors(base, bad, ValueError('local rejection')), producer=producer(reopened))
        repaired = rejection.prepare(db, 'v', 'peer_update_review', reopened['binding'], base_request=base, project='fixture')
        assert repaired['evidence']['held_decision'] == held['decision']
        assert 'PRIVATE_' not in __import__('json').dumps(repaired)
