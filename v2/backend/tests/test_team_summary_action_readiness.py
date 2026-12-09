"""A pending dependency must not sign a new summary owner step."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_owner_work as owner, team_summary_work as adapter
from test_team_summary_owner_work import opened, paid, progress


def test_pending_helper_waits_then_original_summary_owner_resumes_once(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        work_id, _, initial = opened(db)
        raw = dict(ask_role=dict(role='observer', question='Review the existing candidate.',
            decision_use='Use the returned evidence in the summary.', refs=['catalog'],
            continuation=progress()['task_progress']))
        owner.receive(db, 'p', work_id, step_binding=initial['binding'], raw=raw, producer=paid(initial))
        helper, = [task for task in dispatch.status(db, 'p')['tasks'].values() if task['kind'] == 'assistance']
        before = deepcopy(owner.history(db, 'p', work_id))
        assert not adapter.ready(db, 'p')
        assert not owner.pending(db, 'p', 'local-domain-fixture')
        with pytest.raises(ValueError, match='waiting for reviewable evidence'):
            owner.prepare(db, 'p', work_id)
        assert owner.history(db, 'p', work_id) == before
        # The primary owner lane is waiting while its helper can still work.
        request = dispatch.dispatch(db, 'p', helper['task_id'])
        assert not owner.pending(db, 'p', 'local-domain-fixture')
        dispatch.collect(db, 'p', helper['task_id'], binding=request['binding'], reply=dict(status='supported', finding='Review completed with the existing scope.', refs=['catalog']))
        assert adapter.ready(db, 'p')
        pending, = owner.pending(db, 'p', 'local-domain-fixture')
        assert pending['owner_work_id'] == work_id
        resumed = owner.prepare(db, 'p', work_id)
        assert owner.prepare(db, 'p', work_id) == resumed
        assert len(owner.replay(db, 'p', work_id)['steps']) == 2
        assert owner.require_step(db, 'p', resumed, current=True) == resumed
        assert owner.require_step(db, 'p', initial, current=False) == initial
        with pytest.raises(ValueError, match='current and eligible'):
            adapter.require_business_request(db, 'p', initial['stage_origin'],
                initial['current_business_request'], current=True)


@pytest.mark.parametrize('state_name', ['ready', 'rejected', 'waiting'])
def test_summary_readiness_does_not_change_independent_owner_lanes(monkeypatch, state_name):
    """State predicate test only; the persisted lifecycle is covered above."""
    monkeypatch.setattr(adapter, 'ready', lambda *_: False)
    assert not owner._runnable(None, 'v', dict(stage_origin=dict(stage='summary'), state=state_name))
    if state_name in ('ready', 'rejected'):
        assert owner._runnable(None, 'v', dict(stage_origin=dict(stage='lead'), state=state_name))


def test_claimed_summary_remains_discoverable_for_original_ticket_reconciliation(monkeypatch):
    monkeypatch.setattr(adapter, 'ready', lambda *_: False)
    assert owner._runnable(None, 'v', dict(stage_origin=dict(stage='summary'), state='claimed'))

