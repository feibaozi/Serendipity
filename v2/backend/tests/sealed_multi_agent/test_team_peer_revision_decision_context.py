"""A targeted reviewer receives the actual request it is judging, with its full scope."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_peer_update_review as review, team_dispatch as dispatch, team_rejection as rejection
from test_team_peer_update_review_decision import late_update, producer
from test_team_peer_update_review_repair import repair_producer
from test_team_dispatch import sample_reply


def request(packet, *, step='first'):
    return dict(action='request_revision', reason='原角色需核对本次具体更新：' + step,
                focus='分别核对目录范围与覆盖边界：' + step, decision_use='决定可交付的准确限制：' + step,
                refs=sorted(packet['materials']))


def submit(db, task_id):
    sent = dispatch.dispatch(db, 'v', task_id)
    dispatch.collect(db, 'v', task_id, binding=sent['binding'], reply=sample_reply('data'))
    return dispatch.status(db, 'v')['tasks'][task_id]['work_id']


def test_initial_none_and_targeted_actual_request_decision_are_explicit(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        initial = review.prepare_pending(db, 'v', source, 'fixture')
        assert initial['revision_decision'] is None and review.revision_decision(db, 'v', initial) is None
        expected = request(initial)
        review.receive(db, 'v', source, binding=initial['binding'], raw=expected, producer=producer(initial))
        submit(db, tasks['data'])
        targeted = review.prepare_pending(db, 'v', source, 'fixture')
        assert targeted['revision_decision'] == expected == review.revision_decision(db, 'v', targeted)
        assert set(targeted['revision_decision']) == {'action', 'reason', 'focus', 'decision_use', 'refs'}
        for ref, value in initial['materials'].items():
            assert targeted['materials'][ref] == value and targeted['source_versions'][ref] == initial['source_versions'][ref]
        review.receive(db, 'v', source, binding=targeted['binding'],
            raw=dict(action='hold', reason='等待另一依据。', reopen_when='出现真实新消息。'), producer=producer(targeted))
        assert review.revision_decision(db, 'v', targeted) == expected


def test_targeted_requirement_comes_from_actual_repaired_owner_not_original_bad_raw(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        original = review.prepare_pending(db, 'v', source, 'fixture')
        bad = dict(action='request_revision', reason='PRIVATE_BAD_OWNER_REASON', focus='PRIVATE_BAD_OWNER_FOCUS',
                   decision_use='PRIVATE_BAD_OWNER_USE', refs=['PRIVATE_BAD_REF'])
        review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=producer(original))
        base = review.repair_base(db, 'v', source, original['binding'])
        rejection.record(db, 'v', 'peer_update_review', original['binding'], raw=bad,
            errors=rejection.safe_peer_update_errors(base, bad, ValueError('local rejected')), producer=producer(original))
        repair = rejection.prepare(db, 'v', 'peer_update_review', original['binding'], base_request=base, project='fixture')
        expected = request(original, step='真实本人修订要求')
        applied = review.receive_repair(db, 'v', source, packet=repair, raw=expected, producer=repair_producer(repair))
        submit(db, tasks['data'])
        targeted = review.prepare_pending(db, 'v', source, 'fixture')
        assert targeted['revision_binding'] == applied['application']['binding']
        assert targeted['revision_decision'] == expected == review.revision_decision(db, 'v', targeted)
        assert 'PRIVATE_' not in json.dumps(targeted)
        result = review.require_result(db, 'v', source, original['binding'])
        assert result['repair_binding'] == repair['binding']
        for ref, value in result['effective_base']['materials'].items():
            assert targeted['materials'][ref] == value
            assert targeted['source_versions'][ref] == result['effective_base']['source_versions'][ref]
        assert review.replay(db, 'v', source)['results'][0]['raw'] == bad


def test_each_new_work_gets_its_own_actual_request_and_latest_prior_submission(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        initial = review.prepare_pending(db, 'v', source, 'fixture')
        first = request(initial, step='第一轮')
        review.receive(db, 'v', source, binding=initial['binding'], raw=first, producer=producer(initial))
        first_work = submit(db, tasks['data'])
        targeted = review.prepare_pending(db, 'v', source, 'fixture')
        second = request(targeted, step='第二轮具体要求')
        review.receive(db, 'v', source, binding=targeted['binding'], raw=second, producer=producer(targeted))
        next_step = dispatch.dispatch(db, 'v', tasks['data'])
        sent = next(row['event'] for row in dispatch._history(db, 'v')
                    if row['event']['op'] == 'dispatch' and row['event']['request']['binding'] == next_step['binding'])
        assignment = json.loads(sent['task']['assignment'])
        assert assignment['peer_revision']['prior_submission']['work_id'] == first_work
        assert assignment['peer_revision']['decision'] == second
        dispatch.collect(db, 'v', tasks['data'], binding=next_step['binding'], reply=sample_reply('data'))
        latest = review.prepare_pending(db, 'v', source, 'fixture')
        assert latest['revision_decision'] == second and latest['revision_binding'] != targeted['revision_binding']
        assert latest['new_work_id'] != first_work and latest['old_work']['work_id'] == source['old_work_id']
        assert review.revision_decision(db, 'v', targeted) == first
        assert review.require_claim(db, 'v', targeted, current=False) == targeted
        with pytest.raises(ValueError):
            review.revision_decision(db, 'v', dict(latest, revision_binding=targeted['revision_binding']))


def test_targeted_requirement_and_full_scope_are_frozen_in_its_own_repair_base(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        initial = review.prepare_pending(db, 'v', source, 'fixture')
        expected = request(initial)
        review.receive(db, 'v', source, binding=initial['binding'], raw=expected, producer=producer(initial))
        submit(db, tasks['data'])
        targeted = review.prepare_pending(db, 'v', source, 'fixture')
        bad = dict(action='maintain', reason='PRIVATE_WRONG_PHASE')
        review.receive(db, 'v', source, binding=targeted['binding'], raw=bad, producer=producer(targeted))
        base = review.repair_base(db, 'v', source, targeted['binding'])
        rejection.record(db, 'v', 'peer_update_review', targeted['binding'], raw=bad,
            errors=rejection.safe_peer_update_errors(base, bad, ValueError('local phase rejection')), producer=producer(targeted))
        repair = rejection.prepare(db, 'v', 'peer_update_review', targeted['binding'], base_request=base, project='fixture')
        assert repair['evidence']['revision_decision'] == expected
        assert repair['evidence']['materials'] == targeted['materials']
        assert repair['evidence']['source_versions'] == targeted['source_versions']
        for changed in [dict(revision_decision={**expected, 'focus': 'forged earlier requirement'}),
                        dict(materials={key: value for key, value in base['materials'].items() if key != 'catalog'}),
                        dict(source_versions={**base['source_versions'], 'catalog': '0' * 64})]:
            with pytest.raises(ValueError):
                review.require_repair_base(db, 'v', dict(base, **changed), current=False)
        assert 'PRIVATE_' not in json.dumps(repair)
