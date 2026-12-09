"""A rejected lead stop decision returns to that author without replacing its original."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as review
from test_team_stalled_review import terminal, producer, decision
from test_team_dispatch import sample_reply


def rejected(db, *, finish_independent=True):
    tasks, source, independent = terminal(db, finish_independent=finish_independent)
    original = review.prepare(db, 'v', source, 'fixture')
    bad = dict(action='stop_affected', reason='PRIVATE_BAD_LEAD_TEXT', affected_task_ids=['PRIVATE_BAD_TASK'])
    record = review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=producer(original))
    return tasks, source, independent, original, bad, record


def claim(db, source, original, bad):
    base = review.repair_base(db, 'v', source)
    rejection.record(db, 'v', 'stalled_review', original['binding'], raw=bad,
        errors=rejection.safe_stalled_review_errors(base, bad, ValueError('PRIVATE_EXCEPTION')),
        producer=producer(original))
    packet = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
    return base, packet


def repair_producer(packet):
    return dict(slot='repair_stalled_review', ticket=rejection.ticket('fixture', packet), wire_hash='d' * 64)


def test_original_rejection_exposes_explicit_effective_identity(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, _, bad, record = rejected(db)
        assert record['repair_binding'] is None
        assert record['effective_raw'] == bad and record['effective_producer'] == record['producer']


def test_repaired_decision_keeps_original_and_applies_its_actual_new_producer(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, rejected_record = rejected(db)
        original_family = rejection.replay(db, 'v', 'primary', source['request_binding'])
        custodian = dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id']
        base, packet = claim(db, source, original, bad)
        assert 'PRIVATE_' not in json.dumps(packet)
        assert packet['evidence'] == base and base['original_claim_binding'] == original['binding']
        result = review.receive_repair(db, 'v', source, packet=packet, raw=decision(tasks), producer=repair_producer(packet))
        assert result['status'] == 'accepted' and result['repair_binding'] == packet['binding']
        assert result['raw'] == bad and result['producer'] == rejected_record['producer']
        assert result['effective_raw'] == result['decision'] == decision(tasks)
        assert result['effective_producer'] == repair_producer(packet)
        assert result['application']['kind'] == 'stalled_stop'
        assert dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id'] == custodian
        assert rejection.replay(db, 'v', 'primary', source['request_binding']) == original_family
        assert rejection.replay(db, 'v', 'stalled_review', original['binding'])['status'] == 'accepted'
        assert review.require_repair_base(db, 'v', base, current=False) == base
        assert review.receive_repair(db, 'v', source, packet=packet, raw=decision(tasks), producer=repair_producer(packet)) == result
        with pytest.raises(ValueError, match='conflict'):
            review.receive_repair(db, 'v', source, packet=packet, raw={**decision(tasks), 'reason': 'Different paid raw'}, producer=repair_producer(packet))


@pytest.mark.parametrize('outcome', ['hold', 'no_progress', 'malformed_hold'])
def test_owner_hold_or_unchanged_invalid_scope_never_applies_stop(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, _, original, bad, _ = rejected(db)
        base, packet = claim(db, source, original, bad)
        head = dispatch.status(db, 'v')['head']
        raw = (dict(hold=True, reason='缺少足够依据，保留负责人待办。', reopen_when='出现可核的不同办法。')
               if outcome == 'hold' else dict(hold=True, reason='待核', reopen_when='   ')
               if outcome == 'malformed_hold' else dict(bad, reason='只换措辞', affected_task_ids=['ANOTHER_PRIVATE_INVALID_ID']))
        result = review.receive_repair(db, 'v', source, packet=packet, raw=raw, producer=repair_producer(packet))
        family = rejection.replay(db, 'v', 'stalled_review', original['binding'])
        assert family['status'] == ('rejected' if outcome == 'malformed_hold' else outcome)
        assert family['result']['raw'] == raw and result['status'] == 'rejected'
        assert result['raw'] == bad and result['repair_binding'] is None and result['application'] is None
        assert dispatch.status(db, 'v')['head'] == head
        if outcome == 'malformed_hold':
            assert dict(path=['reopen_when'], rule='schema_validation') in family['result']['errors']['issues']
        else:
            assert rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture') is None
        assert 'PRIVATE_' not in json.dumps(packet)


def test_objective_correction_can_continue_before_owner_selects_valid_subset(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, _ = rejected(db)
        base, packet = claim(db, source, original, bad)
        partially_corrected = dict(action='stop_affected', reason=' ', affected_task_ids=[tasks['data']])
        review.receive_repair(db, 'v', source, packet=packet, raw=partially_corrected, producer=repair_producer(packet))
        family = rejection.replay(db, 'v', 'stalled_review', original['binding'])
        assert family['status'] == 'rejected'
        next_packet = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
        assert next_packet['binding'] != packet['binding'] and next_packet['parent_claim_binding'] == packet['binding']
        raw = dict(action='stop_affected', reason='先停原任务，依赖明确保留阻塞，不宣告完成。', affected_task_ids=[tasks['data']])
        result = review.receive_repair(db, 'v', source, packet=next_packet, raw=raw, producer=repair_producer(next_packet))
        assert result['effective_raw'] == raw and result['repair_binding'] == next_packet['binding']
        assert dispatch.status(db, 'v')['tasks'][tasks['method']]['state'] == 'blocked'
        assert family['rejections'][0]['raw'] == bad


def test_independent_work_does_not_change_frozen_claim_or_objective_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, independent, original, bad, _ = rejected(db, finish_independent=False)
        base, packet = claim(db, source, original, bad)
        errors = rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe'))
        signature = rejection._signature(bad, errors, stage='stalled_review')
        dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
        updated = review.repair_base(db, 'v', source)
        assert updated != base
        assert rejection._signature(bad, rejection.safe_stalled_review_errors(updated, bad, ValueError('unsafe')),
                                    stage='stalled_review') == signature
        assert rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=updated, project='fixture') == packet
        assert review.require_repair_base(db, 'v', base, current=True) == base
        assert review.require_repair_base(db, 'v', base, current=False) == base


def test_stale_scope_forgery_cannot_replace_exact_saved_evidence(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, _, original, bad, _ = rejected(db)
        base, _ = claim(db, source, original, bad)
        forged = deepcopy(base)
        forged['materials']['catalog'] = 'PRIVATE_UNAPPROVED_REPLACEMENT'
        with pytest.raises(ValueError):
            review.require_repair_base(db, 'v', forged, current=False)
        altered = deepcopy(base)
        altered['original_claim_binding'] = 'f' * 64
        with pytest.raises(ValueError):
            review.require_repair_base(db, 'v', altered, current=True)


def test_failure_after_family_acceptance_rolls_back_every_application_fact(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, _ = rejected(db)
        _, packet = claim(db, source, original, bad)
        family_before = rejection.replay(db, 'v', 'stalled_review', original['binding'])
        original_before = review.replay(db, 'v', source)
        dispatch_before = dispatch.status(db, 'v')
        real_stop = dispatch.stop_stalled

        def stop_then_crash(*args):
            real_stop(*args)
            raise RuntimeError('engineering fault before application publication')

        monkeypatch.setattr(dispatch, 'stop_stalled', stop_then_crash)
        with pytest.raises(RuntimeError):
            review.receive_repair(db, 'v', source, packet=packet, raw=decision(tasks), producer=repair_producer(packet))
        assert rejection.replay(db, 'v', 'stalled_review', original['binding']) == family_before
        assert review.replay(db, 'v', source) == original_before
        assert dispatch.status(db, 'v') == dispatch_before


def test_stalled_signature_preserves_real_choice_and_relevant_facts_not_illegal_ids(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, _ = rejected(db)
        base, _ = claim(db, source, original, bad)
        errors = rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe'))
        same = dict(bad, reason='New wording', affected_task_ids=['UNRELATED_ILLEGAL_ID'])
        assert rejection._signature(bad, errors, stage='stalled_review') == rejection._signature(same, errors, stage='stalled_review')
        root_only = dict(decision(tasks), affected_task_ids=[tasks['data']])
        assert rejection._signature(root_only, errors, stage='stalled_review') != rejection._signature(decision(tasks), errors, stage='stalled_review')
        changed_facts = deepcopy(errors)
        changed_facts['allowed_task_facts'][1]['depends_on'] = []
        assert rejection._signature(bad, errors, stage='stalled_review') != rejection._signature(bad, changed_facts, stage='stalled_review')


@pytest.mark.parametrize('changed', ['extra_field', 'schema'])
def test_saved_repair_evidence_cannot_smuggle_extra_payload_or_another_schema(tmp_path, changed):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, _, original, bad, _ = rejected(db)
        base = review.repair_base(db, 'v', source)
        rejection.record(db, 'v', 'stalled_review', original['binding'], raw=bad,
            errors=rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe')), producer=producer(original))
        forged = deepcopy(base)
        if changed == 'extra_field':
            forged['rejected_reply'] = bad
        else:
            forged['schema']['properties']['reason']['description'] = 'PRIVATE_UNTRUSTED_SCHEMA'
        rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=forged, project='fixture')
        with pytest.raises(ValueError):
            review.require_repair_base(db, 'v', forged, current=False)
