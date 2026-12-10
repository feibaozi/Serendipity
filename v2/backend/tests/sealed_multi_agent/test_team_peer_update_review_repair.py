"""An invalid peer-update decision returns to its actual author and keeps both receipts."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_peer_update_review as review, team_rejection as rejection, team_dispatch as dispatch
from test_team_peer_update_review_decision import late_update, producer
from test_team_dispatch import sample_reply


def rejected(db):
    tasks, request, source = late_update(db)
    original = review.prepare(db, 'v', source, 'fixture')
    bad = dict(action='request_revision', reason='PRIVATE_BAD_REASON', focus='PRIVATE_BAD_FOCUS',
               decision_use='PRIVATE_BAD_USE', refs=['PRIVATE_BAD_REF'])
    record = review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=producer(original))
    return tasks, source, original, bad, record


def claim(db, source, original, bad):
    base = review.repair_base(db, 'v', source, original['binding'])
    rejection.record(db, 'v', 'peer_update_review', original['binding'], raw=bad,
        errors=rejection.safe_peer_update_errors(base, bad, ValueError('revision focus requires its complete reviewed owner input scope')),
        producer=producer(original))
    packet = rejection.prepare(db, 'v', 'peer_update_review', original['binding'], base_request=base, project='fixture')
    return base, packet


def repair_producer(packet):
    return dict(slot='repair_peer_update_review', ticket=rejection.ticket('fixture', packet), wire_hash='e' * 64)


def test_repair_claim_keeps_phase_and_safe_scope_without_forwarding_bad_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, original, bad, record = rejected(db)
        base, packet = claim(db, source, original, bad)
        assert record['repair_binding'] is None and record['effective_raw'] == bad
        assert record['effective_producer'] == producer(original)
        assert base == dict({key: value for key, value in original.items() if key != 'binding'}, original_claim_binding=original['binding'])
        assert packet['evidence'] == base and packet['schema'] == original['schema']
        assert set(packet['schema']['discriminator']['mapping']) == {'maintain', 'request_revision', 'hold'}
        assert 'PRIVATE_' not in json.dumps(packet) and 'hold:true' not in packet['instruction']
        assert rejection.prepare(db, 'v', 'peer_update_review', original['binding'], base_request=base, project='fixture') == packet
        assert review.require_repair_base(db, 'v', base, current=False) == base


def test_repaired_maintain_keeps_original_and_applies_only_new_receipt(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, original, bad, record = rejected(db)
        independent = dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id']
        before = deepcopy(review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'])
        base, packet = claim(db, source, original, bad)
        good = dict(action='maintain', reason='实际回信只加强原有限制，原工作仍可维持。')
        result = review.receive_repair(db, 'v', source, packet=packet, raw=good, producer=repair_producer(packet))
        assert result['status'] == 'accepted' and result['repair_binding'] == packet['binding']
        assert result['raw'] == bad and result['producer'] == record['producer']
        assert result['effective_raw'] == result['decision'] == good
        assert result['effective_producer'] == repair_producer(packet)
        effective = review.require_result(db, 'v', source, original['binding'])
        assert set(effective) == {'packet', 'decision', 'producer', 'application', 'repair_binding', 'effective_base'}
        assert effective['effective_base'] == base and effective['producer'] == repair_producer(packet)
        assert result['application']['kind'] == 'peer_updates_maintained'
        assert review.pending_sources(db, 'v') == []
        assert review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'] == before
        assert dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id'] == independent
        assert review.receive_repair(db, 'v', source, packet=packet, raw=good, producer=repair_producer(packet)) == result
        with pytest.raises(ValueError, match='conflict'):
            review.receive_repair(db, 'v', source, packet=packet, raw={**good, 'reason': '另一份原票回件'}, producer=repair_producer(packet))


@pytest.mark.parametrize('outcome', ['hold', 'no_progress', 'malformed_hold'])
def test_repair_hold_or_wording_only_failure_has_no_application(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, original, bad, _ = rejected(db)
        base, packet = claim(db, source, original, bad)
        head = dispatch.status(db, 'v')['head']
        raw = (dict(action='hold', reason='暂缺区分性依据。', reopen_when='出现可核新证据。') if outcome == 'hold' else
               dict(action='hold', reason='暂留', reopen_when='   ') if outcome == 'malformed_hold' else
               dict(bad, reason='只换说法', focus='换个说法', decision_use='新的措辞', refs=['ANOTHER_PRIVATE_BAD_REF']))
        result = review.receive_repair(db, 'v', source, packet=packet, raw=raw, producer=repair_producer(packet))
        family = rejection.replay(db, 'v', 'peer_update_review', original['binding'])
        assert family['status'] == ('rejected' if outcome == 'malformed_hold' else outcome)
        assert result['status'] == 'rejected' and result['raw'] == bad and result['repair_binding'] is None
        assert result['application'] is None and dispatch.status(db, 'v')['head'] == head
        if outcome == 'malformed_hold':
            assert dict(path=['reopen_when'], rule='schema_validation') in family['result']['errors']['issues']
        else:
            assert rejection.prepare(db, 'v', 'peer_update_review', original['binding'], base_request=base, project='fixture') is None


def test_targeted_repair_has_its_own_family_and_rejects_initial_only_action(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        initial = review.prepare(db, 'v', source, 'fixture')
        request = dict(action='request_revision', reason='新回信需要原作者复核。', focus='核对范围限制。',
                       decision_use='决定可交付范围。', refs=sorted(initial['materials']))
        review.receive(db, 'v', source, binding=initial['binding'], raw=request, producer=producer(initial))
        sent = dispatch.dispatch(db, 'v', tasks['data'])
        dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], reply=sample_reply('data'))
        new_work = dispatch.status(db, 'v')['tasks'][tasks['data']]['work_id']
        original = review.prepare(db, 'v', source, 'fixture', phase='targeted', new_work_id=new_work)
        bad = dict(action='maintain', reason='PRIVATE_TARGETED_WRONG_ACTION')
        review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=producer(original))
        base, packet = claim(db, source, original, bad)
        assert base['phase'] == 'targeted' and base['new_work_id'] == new_work
        assert set(packet['schema']['discriminator']['mapping']) == {'accept_revision', 'request_revision', 'hold'}
        good = dict(action='accept_revision', reason='实际新工作已落实本次回信限制。')
        result = review.receive_repair(db, 'v', source, packet=packet, raw=good, producer=repair_producer(packet))
        assert result['application']['kind'] == 'peer_revision_accepted'
        assert result['raw'] == bad and result['effective_raw'] == good
        assert review.require_result(db, 'v', source, initial['binding'])['repair_binding'] is None
        assert review.require_result(db, 'v', source, original['binding'])['repair_binding'] == packet['binding']
        assert rejection.replay(db, 'v', 'peer_update_review', initial['binding']) is None
        assert review.require_repair_base(db, 'v', base, current=False) == base


def test_mismatched_frozen_base_or_phase_never_gets_a_repair_application(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, original, bad, _ = rejected(db)
        base, packet = claim(db, source, original, bad)
        for change in [dict(phase='targeted'), dict(new_work_id='OTHER_WORK'), dict(dispatch_binding='0' * 64),
                       dict(source_versions={key: '0' * 64 for key in base['source_versions']})]:
            with pytest.raises(ValueError):
                review.require_repair_base(db, 'v', dict(base, **change), current=False)
        assert rejection.replay(db, 'v', 'peer_update_review', original['binding'])['status'] == 'claimed'
        assert review.replay(db, 'v', source)['application'] is None


def test_repair_application_fault_rolls_back_family_and_both_application_journals(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, original, bad, _ = rejected(db)
        _, packet = claim(db, source, original, bad)
        before = (review.history(db, 'v', source), rejection.history(db, 'v', 'peer_update_review', original['binding']),
                  dispatch._history(db, 'v'))
        real = dispatch.ack_peer_updates
        def fail_after_apply(*args, **kwargs):
            real(*args, **kwargs)
            raise RuntimeError('local technical interruption after real apply')
        monkeypatch.setattr(dispatch, 'ack_peer_updates', fail_after_apply)
        with pytest.raises(RuntimeError):
            review.receive_repair(db, 'v', source, packet=packet,
                raw=dict(action='maintain', reason='维持明确限制。'), producer=repair_producer(packet))
        after = (review.history(db, 'v', source), rejection.history(db, 'v', 'peer_update_review', original['binding']),
                 dispatch._history(db, 'v'))
        assert after == before


def test_safe_errors_are_based_on_actual_contract_not_arbitrary_exception_wording(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, original, bad, _ = rejected(db)
        base, _ = claim(db, source, original, bad)
        first = rejection.safe_peer_update_errors(base, bad, ValueError('PRIVATE_EXCEPTION_ONE'))
        second = rejection.safe_peer_update_errors(base, dict(bad, reason='another description', refs=['DIFFERENT_INVALID_REF']), ValueError('PRIVATE_EXCEPTION_TWO'))
        assert first == second
        assert rejection._signature(bad, first, stage='peer_update_review') == rejection._signature(
            dict(bad, reason='another description', refs=['DIFFERENT_INVALID_REF']), second, stage='peer_update_review')
        assert 'PRIVATE_' not in json.dumps(first)


def test_malformed_action_value_remains_a_local_repairable_format_failure(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source = late_update(db)
        original = review.prepare(db, 'v', source, 'fixture')
        bad = dict(action=['PRIVATE_BAD_ACTION'], reason='PRIVATE_BAD_REASON')
        review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=producer(original))
        _, packet = claim(db, source, original, bad)
        review.receive_repair(db, 'v', source, packet=packet,
            raw=dict(action=['ANOTHER_PRIVATE_BAD_ACTION'], reason='changed prose'), producer=repair_producer(packet))
        family = rejection.replay(db, 'v', 'peer_update_review', original['binding'])
        assert family['status'] == 'no_progress' and family['result']['errors']['issues']
        assert review.replay(db, 'v', source)['raw'] == bad
