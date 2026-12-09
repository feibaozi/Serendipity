"""Coordination repair families keep their owner and each attempt's actual task basis."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_coordination as coordination, team_rejection as rejection
from app.research_lab.planning import seal


ORIGIN = 'c' * 64


def base():
    task = lambda task_id, state: dict(task_id=task_id, role='data', goal='核查目录边界', state=state,
        depends_on=[], refs=['catalog'], request_binding='d' * 64 if task_id == 'a' else None,
        progress=None, returned=None, source_scope={}, evidence_visibility='visible')
    return dict(original_claim_binding=ORIGIN, case_id='case', version='v', question='核对已审目录边界',
        minimum_delivery='已核依据与未知', requester=dict(task_id='a', role='data', binding='d' * 64),
        origin_request_binding='e' * 64,
        request=dict(kind='dependency', requirement='核对先后依赖', impact='影响当前步骤', related_task_ids=['b'], refs=['catalog']),
        materials=dict(catalog='Approved synthetic metadata'), source_versions=dict(catalog='f' * 64),
        origin_tool_turn=None, tasks=[task('a', 'awaiting_coordination'), task('b', 'ready')],
        task_order=['a', 'b'], schema=coordination.Decision.model_json_schema(), instruction='协调既有任务，不批准计算。')


def answer(*, valid=False):
    return dict(action='revise_dependencies', reason='LOCAL_BAD_REASON' if not valid else '先接同事已登记成果',
        dependencies=[dict(task_id='a' if valid else 'LOCAL_BAD_TASK', depends_on=['b'])],
        task_order=[], stopped_task_ids=[])


def producer(slot='coordination', ticket='a' * 64):
    return dict(slot=slot, ticket=ticket, wire_hash='b' * 64)


def actual_error(packet, raw):
    jobs = {item['task_id']: dict(item) for item in packet['tasks']}
    request = dict(task_id='a', request=packet['request'])
    with pytest.raises(ValueError) as failed:
        coordination.apply_decision(jobs, list(packet['task_order']), request, raw)
    return failed.value


def record(db):
    packet, raw = base(), answer()
    errors = rejection.safe_coordination_errors(packet, raw, actual_error(packet, raw))
    return rejection.record(db, 'v', 'coordination', ORIGIN, raw=raw, errors=errors, producer=producer())


def prepare(db, packet=None):
    return rejection.prepare(db, 'v', 'coordination', ORIGIN, base_request=packet or base(), project='p')


def receive(db, claim, raw, status, errors=None):
    return rejection.receive(db, 'v', 'coordination', ORIGIN, binding=claim['binding'], raw=raw,
        producer=producer('repair_coordination', rejection.ticket('p', claim)), status=status, errors=errors)


def test_coordination_rejection_has_safe_paths_and_trusted_task_facts():
    packet, raw = base(), answer()
    errors = rejection.safe_coordination_errors(packet, raw, actual_error(packet, raw))
    assert dict(path=['dependencies', 0, 'task_id'], rule='task_identity') in errors['issues']
    assert [item['task_id'] for item in errors['allowed_tasks']] == ['a', 'b']
    assert errors['allowed_tasks'][0]['request_binding'] == 'd' * 64
    assert 'LOCAL_BAD' not in json.dumps(errors)


def test_coordination_family_keeps_raw_local_and_binds_the_original_case_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        state = record(db)
        claim = prepare(db)
        assert claim['request_binding'] == ORIGIN and claim['evidence'] == base()
        assert claim['base_binding'] == seal(base()) and 'LOCAL_BAD' not in json.dumps(claim)
        assert state['rejections'][0]['producer']['slot'] == 'coordination'
        assert prepare(db) == claim
        assert rejection.require_current_claim(db, 'v', 'coordination', ORIGIN, claim, claim['evidence']) == claim


def test_unchanged_coordination_failure_cannot_progress_by_rewording_or_another_unknown_task(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        record(db)
        claim = prepare(db)
        raw = answer()
        raw['reason'] = '换一种表述'
        raw['dependencies'][0]['task_id'] = 'ANOTHER_UNKNOWN_TASK'
        errors = rejection.safe_coordination_errors(base(), raw, actual_error(base(), raw))
        assert receive(db, claim, raw, 'rejected', errors)['status'] == 'no_progress'
        assert prepare(db) is None


def test_new_actual_participant_step_allows_a_new_basis_while_old_claim_remains_frozen(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        record(db)
        old = prepare(db)
        current = deepcopy(base())
        current['tasks'][1].update(state='returned', request_binding='9' * 64,
                                   returned=dict(work_id='8' * 64, proposal='目录依据已核', limits=[], evidence_refs=['catalog']))
        raw = answer()
        errors = rejection.safe_coordination_errors(current, raw, actual_error(current, raw))
        assert receive(db, old, raw, 'rejected', errors)['status'] == 'rejected'
        new = prepare(db, current)
        assert new['binding'] != old['binding'] and new['base_binding'] == seal(current)
        assert new['parent_claim_binding'] == old['binding']
        assert rejection.require_current_claim(db, 'v', 'coordination', ORIGIN, old, old['evidence']) == old
        with pytest.raises(ValueError, match='base'):
            rejection.require_current_claim(db, 'v', 'coordination', ORIGIN, old, current)


def test_outstanding_coordination_ticket_is_not_replaced_when_tasks_change(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        record(db)
        old = prepare(db)
        current = deepcopy(base())
        current['tasks'][1]['state'] = 'dispatched'
        assert prepare(db, current) == old
        assert len(rejection.replay(db, 'v', 'coordination', ORIGIN)['claims']) == 1


def test_new_real_participant_priority_is_a_new_basis_for_the_same_failure(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        record(db)
        old = prepare(db)
        current = deepcopy(base())
        current['task_order'] = ['b', 'a']
        current['tasks'].reverse()
        raw = answer()
        errors = rejection.safe_coordination_errors(current, raw, actual_error(current, raw))
        assert receive(db, old, raw, 'rejected', errors)['status'] == 'rejected'
        new = prepare(db, current)
        assert [task['task_id'] for task in new['safe_errors']['allowed_tasks']] == ['b', 'a']
        assert new['base_binding'] == seal(current)


@pytest.mark.parametrize('status', ['accepted', 'hold'])
def test_coordination_result_contract_does_not_apply_scheduling_or_authorize_compute(tmp_path, status):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        record(db)
        claim = prepare(db)
        raw = answer(valid=True) if status == 'accepted' else dict(hold=True, reason='负责人继续核对', reopen_when='出现新事实')
        state = receive(db, claim, raw, status)
        assert state['status'] == status and not state['authorized_to_execute']
        assert prepare(db) is None
